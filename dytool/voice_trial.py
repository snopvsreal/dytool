"""Lượt thử mẫu cho 1 Voice ID (tab Theo Voice ID): bản thu người dùng đưa (file / URL) -> chuẩn hoá -> nghe ĐÚNG file sẽ
vào ref_audio -> OmniVoice (voice cloning) đọc TRY_TEXT -> nghe 2 bản cạnh nhau -> CHỈ khi bấm chọn mới thành giọng đã
lưu + gắn vào Voice ID (giọng cũ của ID vẫn nằm trong Giọng đã lưu). File tạm: data/work/vs_trial/<voice_id>/.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "data" / "work" / "vs_trial"
TRY_TEXT = "Chiều thứ bảy mình ghé chợ mua ít trái cây, rồi về nhà ăn cơm với cả nhà nha."


def _dir(vid: str) -> Path:
    from . import voice_ids
    return WORK / voice_ids.clean(vid)      # VID_RE: chỉ chữ / số / - / _ -> an toàn làm tên thư mục


def prepare(vid: str, raw: bytes, ref_text: str, src: str) -> dict:
    from . import voice_sample
    d = _dir(vid)
    d.mkdir(parents=True, exist_ok=True)
    wav, _name = voice_sample.to_ref_wav(raw, "ref")
    (d / "ref.wav").write_bytes(wav)
    (d / "out.wav").unlink(missing_ok=True)
    m = {"ref_text": (ref_text or "").strip()[:1000], "src": src[:300], "dur": round(voice_sample.dur(d / "ref.wav"), 1)}
    (d / "trial.json").write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    return m


def meta(vid: str) -> dict | None:
    try:
        return json.loads((_dir(vid) / "trial.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None


def file(vid: str, which: str) -> Path | None:
    if which not in ("ref", "out"):
        return None
    p = _dir(vid) / f"{which}.wav"
    return p if p.is_file() else None


def speak(cfg: dict, vid: str) -> dict:
    """OmniVoice nhân bản từ đúng ref.wav, đọc TRY_TEXT. Lời trong mẫu trống -> Whisper nghe (model cần lời mẫu)."""
    from . import vs_api
    m, ref = meta(vid), file(vid, "ref")
    if not m or not ref:
        raise vs_api.VSError("Chưa có mẫu — chọn file / URL rồi bấm Chuẩn hoá mẫu")
    audio = ref.read_bytes()
    if not m.get("ref_text"):
        m["ref_text"] = vs_api.transcribe(cfg, audio, "ref.wav", "vi")
        m["ref_text_by"] = "whisper"
    wav, _m = vs_api.generate(cfg, TRY_TEXT, ref_audio=audio, ref_name="ref.wav", ref_text=m["ref_text"],
                              language="vi", record=False)
    (_dir(vid) / "out.wav").write_bytes(wav)
    (_dir(vid) / "trial.json").write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    return m


def adopt(cfg: dict, vid: str, name: str) -> dict:
    from . import voice_ids, vs_api
    m, ref = meta(vid), file(vid, "ref")
    if not m or not ref or not file(vid, "out"):
        raise vs_api.VSError("Nghe mẫu đầu vào và câu mới trước khi chọn")
    name = (name or "").strip()[:40] or vid[:40]
    prof = vs_api.clone(cfg, name, ref.read_bytes(), "ref.wav", m.get("ref_text", ""), "vi")
    voice_ids.register(vid, prof["id"], source="trial", name=prof.get("name", name), sample_src=m.get("src", ""),
                       review="")
    return prof
