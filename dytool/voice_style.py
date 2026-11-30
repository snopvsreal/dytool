"""Tạo giọng local cùng phong cách với 1 giọng ElevenLabs (tab Theo Voice ID › kết quả tìm).

KHÔNG dùng âm thanh của giọng ElevenLabs (preview chỉ để người dùng nghe đối chiếu). Chỉ lấy THUỘC TÍNH CÔNG KHAI của
giọng (ngôn ngữ, vùng giọng, giới tính, tuổi, mục đích đọc, mô tả) -> mô tả tiếng Việt người dùng sửa được ->
`voice_brief.analyze` (chỉ phần OmniVoice có tham số thật: giới tính, tuổi, cao độ, thì thầm; vùng miền tiếng Việt
KHÔNG có tham số) -> 3 phương án = cùng mô tả, 3 seed khác nhau (`vs_api.design_preview`, cùng đọc REF_TEXT) ->
người dùng chọn + đặt tên -> `vs_api.save_design_ref` lưu ĐÚNG file vừa nghe thành giọng đã lưu (nhân bản) +
`voice_ids.register(vid, …, source="design")` + `voice_brief.save_style` (cách đọc). Voice ID ElevenLabs chỉ là khoá
để tìm lại giọng local đã gắn. File tạm: data/work/vs_style/<voice_id>/ (meta.json + <seed>.wav).
"""
from __future__ import annotations

import json
import random
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "work" / "vs_style"
SEED_RE = re.compile(r"^\d{1,10}$")

LANG_VI = {"vi": "Tiếng Việt", "en": "Tiếng Anh", "zh": "Tiếng Trung", "ja": "Tiếng Nhật", "ko": "Tiếng Hàn",
           "fr": "Tiếng Pháp", "de": "Tiếng Đức", "es": "Tiếng Tây Ban Nha", "th": "Tiếng Thái"}
ACCENT_VI = {"southern": "giọng Nam (Sài Gòn)", "northern": "giọng Bắc (Hà Nội)", "central": "giọng Trung (Huế)",
             "standard": "", "american": "giọng Mỹ", "british": "giọng Anh", "australian": "giọng Úc"}
GENDER_VI = {"female": "Nữ", "male": "Nam", "neutral": ""}
AGE_VI = {"young": "thanh niên", "middle_aged": "trung niên", "middle aged": "trung niên",
          "old": "lớn tuổi", "elderly": "lớn tuổi", "child": "trẻ em", "teen": "thiếu niên"}
USE_VI = {"conversational": "Trò chuyện tự nhiên, gần gũi", "narrative_story": "Kể chuyện, nhịp vừa phải",
          "narration": "Dẫn chuyện, nhịp vừa phải", "characters_animation": "Lồng tiếng nhân vật, biểu cảm",
          "social_media": "Mạng xã hội, năng động", "entertainment_tv": "Giải trí, sôi nổi",
          "advertisement": "Quảng cáo, rõ ràng", "informative_educational": "Giảng giải, rõ chữ",
          "news": "Đọc tin tức, rõ chữ, nghiêm túc", "meditation": "Thư giãn, chậm rãi, nhẹ nhàng"}


def _dir(vid: str) -> Path:
    from .eleven import EL_ID_RE
    if not EL_ID_RE.match(vid or ""):
        raise ValueError("Voice ID ElevenLabs không hợp lệ")
    return WORK / vid


def _to_vi(text: str) -> str:
    """Mô tả tiếng Anh của giọng -> tiếng Việt (Google, lỗi thì giữ nguyên)."""
    text = (text or "").strip()
    if not text:
        return ""
    try:
        from .keywords import _google
        return _google(text, sl="auto", tl="vi") or text
    except Exception:
        return text


def _cut(t: str, n: int) -> str:
    """Cắt ≤ n ký tự ở cuối câu gần nhất (không đứt giữa câu)."""
    if len(t) <= n:
        return t
    t = t[:n]
    i = max(t.rfind(". "), t.rfind("! "), t.rfind("? "))
    return t[:i + 1] if i > n // 3 else t.rsplit(" ", 1)[0]


def brief_from(item: dict) -> tuple[dict, list[str]]:
    """Thuộc tính công khai -> mô tả theo các ô của voice_brief.FIELDS. Trả (brief, các thuộc tính còn thiếu)."""
    g = lambda k: str(item.get(k) or "").strip().lower()
    missing = []
    lang = LANG_VI.get(g("language"), g("language").upper() if g("language") else "")
    acc = ACCENT_VI.get(g("accent"), g("accent"))
    if not lang:
        missing.append("ngôn ngữ")
    if not g("accent"):
        missing.append("vùng giọng")
    gender = GENDER_VI.get(g("gender"), "")
    age = AGE_VI.get(g("age"), g("age").replace("_", " "))
    if not gender:
        missing.append("giới tính")
    if not age:
        missing.append("độ tuổi")
    use = USE_VI.get(g("use_case"), g("use_case").replace("_", " "))
    if not use:
        missing.append("mục đích đọc")
    desc = _to_vi(str(item.get("desc") or ""))
    brief = {"lang": ", ".join(x for x in (lang, acc) if x),
             "timbre": ", ".join(x for x in (gender, age) if x),
             "style": _cut(". ".join(x for x in (use, desc) if x), 300),
             "avoid": ""}
    return brief, missing


TRY_TEXT = "Chiều thứ bảy mình ghé chợ mua ít trái cây, rồi về nhà ăn cơm với cả nhà nha."


def region_of(brief: dict) -> str:
    """Vùng giọng tiếng Việt trong mô tả ("Bắc" / "Trung" / "Nam" / ""). OmniVoice 0.2.1 KHÔNG điều khiển được vùng
    giọng bằng mô tả (đã nghe 2026-11-30: 3 phương án 'female, young adult' cho Saigon Lily đều ra giọng Bắc) -> có vùng
    thì phải chọn bản thu tham chiếu của người đọc vùng đó."""
    from . import voice_brief
    p = voice_brief.analyze(brief)
    return p.get("region", "") if p.get("language") == "vi" else ""


def references(region: str, gender: str = "") -> tuple[list[dict], list[dict]]:
    """Bản thu tham chiếu có sẵn (VieNeu, Apache-2.0, người đọc đã đồng ý) đúng vùng: (đúng giới tính, giới tính khác)."""
    from . import voice_presets
    rs = [v for v in voice_presets.catalog() if v["region"].lower() == region.lower()]
    same = [v for v in rs if not gender or v["gender"] == gender]
    return same, [v for v in rs if v not in same]


def try_reference(cfg: dict, vid: str, key: str) -> Path:
    """OmniVoice đọc TRY_TEXT bằng bản thu tham chiếu `key` (chưa lưu giọng) -> work/vs_style/<vid>/try_<key>.wav."""
    from . import voice_presets, vs_api
    v = voice_presets.get(key)
    if not v:
        raise vs_api.VSError("Không có bản thu này")
    d = _dir(vid)
    d.mkdir(parents=True, exist_ok=True)
    wav, _meta = vs_api.generate(cfg, TRY_TEXT, ref_audio=v["file"].read_bytes(), ref_name=v["file"].name,
                                 ref_text=voice_presets.ref_text(), language="vi", record=False)
    out = d / f"try_{key}.wav"
    out.write_bytes(wav)
    return out


def try_file(vid: str, key: str) -> Path | None:
    from . import voice_presets
    if not voice_presets.KEY_RE.match(key or ""):
        return None
    p = _dir(vid) / f"try_{key}.wav"
    return p if p.is_file() else None


def adopt_reference(cfg: dict, vid: str, key: str, el_name: str = "") -> dict:
    """Người dùng đã nghe và chọn: bản thu tham chiếu -> giọng đã lưu (dùng lại giọng VieNeu đã thêm nếu có) -> gắn ID."""
    from . import voice_ids, voice_presets, vs_api
    v = voice_presets.get(key)
    if not v:
        raise vs_api.VSError("Không có bản thu này")
    prof = next((p for p in vs_api.profiles(cfg) if (p.get("name") or "").lower() == v["name"].lower()), None)
    if not prof:
        voice_presets.import_voices(cfg, [key])
        prof = next((p for p in vs_api.profiles(cfg) if (p.get("name") or "").lower() == v["name"].lower()), None)
    if not prof:
        raise vs_api.VSError("Không tạo được giọng từ bản thu này")
    voice_ids.register(vid, prof["id"], source="preset", preset=key, el_name=el_name, name=prof.get("name", ""),
                       review="", reader=v["id"], region=v["region"])
    return prof


def render(cfg: dict, vid: str, el_name: str, brief: dict, n: int = 3) -> dict:
    """3 phương án local: cùng mô tả, khác seed, cùng đọc REF_TEXT. Trả meta {vid, el_name, brief, instruct,
    language, region, options: [{seed, file}]} (ghi meta.json)."""
    from . import voice_brief, vs_api
    plan = voice_brief.analyze(brief)
    if plan.get("language") == "vi" and plan.get("region"):
        raise vs_api.VSError(f"OmniVoice không điều khiển được vùng giọng tiếng Việt bằng mô tả — tạo theo mô tả sẽ ra "
                             f"giọng khác giọng {plan['region']}. Chọn bản thu tham chiếu giọng {plan['region']} ở "
                             "danh sách bên dưới (hoặc bỏ vùng giọng khỏi mô tả)")
    if not plan["instruct"]:
        raise vs_api.VSError("Mô tả chưa có giới tính / tuổi / cao độ nào để thiết kế giọng — bổ sung ở ô Âm sắc "
                             "(vd. nữ, trẻ trung, tông cao vừa)")
    d = _dir(vid)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True, exist_ok=True)
    seeds = random.sample(range(1, 99999), n)
    opts = []
    for sd in seeds:
        wav = vs_api.design_preview(cfg, plan["instruct"], sd, vs_api.REF_TEXT, plan["language"])
        (d / f"{sd}.wav").write_bytes(wav)
        opts.append({"seed": sd, "file": f"{sd}.wav"})
    meta = {"vid": vid, "el_name": el_name, "brief": brief, "instruct": plan["instruct"],
            "language": plan["language"], "region": plan.get("region", ""), "options": opts,
            "text": vs_api.REF_TEXT, "rows": plan["rows"]}
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    return meta


def load(vid: str) -> dict | None:
    try:
        return json.loads((_dir(vid) / "meta.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


def option_file(vid: str, seed: str) -> Path | None:
    if not SEED_RE.match(str(seed)):
        return None
    p = _dir(vid) / f"{int(seed)}.wav"
    return p if p.is_file() else None


def save(cfg: dict, vid: str, seed: str, name: str) -> dict:
    """Lưu phương án đã chọn: đúng file vừa nghe -> giọng đã lưu; gắn Voice ID; lưu cách đọc theo mô tả."""
    from . import voice_brief, voice_ids, vs_api
    meta = load(vid)
    f = option_file(vid, seed)
    if not meta or not f or not any(str(o["seed"]) == str(seed) for o in meta["options"]):
        raise vs_api.VSError("Phương án này không còn — bấm Tạo 3 phương án lại")
    name = (name or "").strip()[:40] or f"{meta['el_name'][:28]} (local)"
    prof = vs_api.save_design_ref(cfg, name, f.read_bytes(), meta["instruct"], int(seed), meta["language"])
    pid = prof.get("id", "")
    voice_ids.register(vid, pid, source="design", el_name=meta["el_name"], instruct=meta["instruct"],
                       seed=int(seed), brief=meta["brief"], name=prof.get("name", name))
    plan = voice_brief.analyze(meta["brief"])
    base = voice_brief.variants(plan)[0]
    voice_brief.save_style(dict(base, profile_id=pid, name=prof.get("name", name), variant=base["key"],
                                brief=meta["brief"], instruct=meta["instruct"], seed=int(seed),
                                region=plan.get("region", ""), language=meta["language"], text=meta["text"]))
    return prof


# ---------------- Lượt thử mẫu do người dùng đưa (file / URL bản thu chủ giọng gửi) ----------------
# Chuẩn hoá -> nghe đúng file sẽ vào ref_audio -> OmniVoice (voice cloning) đọc TRY_TEXT -> nghe 2 bản cạnh nhau ->
# CHỈ khi bấm chọn mới thành giọng đã lưu + gắn vào Voice ID (giọng cũ của ID vẫn nằm trong Giọng đã lưu).

def trial_prepare(vid: str, raw: bytes, ref_text: str, src: str) -> dict:
    from . import eleven
    d = _dir(vid)
    d.mkdir(parents=True, exist_ok=True)
    wav, _name = eleven.to_ref_wav(raw, vid)
    (d / "trial_ref.wav").write_bytes(wav)
    (d / "trial_out.wav").unlink(missing_ok=True)
    meta = {"ref_text": (ref_text or "").strip()[:1000], "src": src[:300], "dur": round(eleven._dur(d / "trial_ref.wav"), 1)}
    (d / "trial.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    return meta


def trial_meta(vid: str) -> dict | None:
    try:
        return json.loads((_dir(vid) / "trial.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


def trial_file(vid: str, which: str) -> Path | None:
    if which not in ("ref", "out"):
        return None
    p = _dir(vid) / f"trial_{which}.wav"
    return p if p.is_file() else None


def trial_speak(cfg: dict, vid: str) -> dict:
    """OmniVoice nhân bản từ đúng trial_ref.wav, đọc TRY_TEXT. Lời trong mẫu trống -> Whisper nghe (model cần lời mẫu)."""
    from . import vs_api
    meta, ref = trial_meta(vid), trial_file(vid, "ref")
    if not meta or not ref:
        raise vs_api.VSError("Chưa có mẫu — chọn file / URL rồi bấm Chuẩn hoá mẫu")
    audio = ref.read_bytes()
    if not meta.get("ref_text"):
        meta["ref_text"] = vs_api.transcribe(cfg, audio, "trial_ref.wav", "vi")
        meta["ref_text_by"] = "whisper"
    wav, _m = vs_api.generate(cfg, TRY_TEXT, ref_audio=audio, ref_name="trial_ref.wav", ref_text=meta["ref_text"],
                              language="vi", record=False)
    (_dir(vid) / "trial_out.wav").write_bytes(wav)
    (_dir(vid) / "trial.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
    return meta


def trial_adopt(cfg: dict, vid: str, name: str, el_name: str = "") -> dict:
    from . import voice_ids, vs_api
    meta, ref = trial_meta(vid), trial_file(vid, "ref")
    if not meta or not ref or not trial_file(vid, "out"):
        raise vs_api.VSError("Nghe mẫu đầu vào và câu mới trước khi chọn")
    name = (name or "").strip()[:40] or (el_name or vid)[:40]
    prof = vs_api.clone(cfg, name, ref.read_bytes(), "trial_ref.wav", meta.get("ref_text", ""), "vi")
    voice_ids.register(vid, prof["id"], source="trial", el_name=el_name, name=prof.get("name", name),
                       sample_src=meta.get("src", ""), review="")
    return prof
