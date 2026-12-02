"""Tạo giọng theo mô tả (trang Giọng nói › Tạo theo mô tả).

Mô tả giọng bằng lời (ngôn ngữ / vùng giọng, âm sắc, cách đọc, điểm cần tránh) -> những tham số OmniVoice THẬT SỰ có:
- thiết kế giọng (`instruct`): chỉ nhận giới tính, tuổi (5 mức), cao độ (5 mức), thì thầm, giọng tiếng Anh theo nước,
  vùng miền tiếng Trung — KHÔNG có vùng miền tiếng Việt, "ấm", "rõ chữ", kiểu nói;
- khi đọc: `speed`, `seed`, `num_step`, `guidance_scale`… (vs_api.ADVANCED), hiệu ứng (vs_api.EFFECTS), và
  `[pause Nms]` trong văn bản (máy chủ đọc từng đoạn rồi chèn lặng thật).
Phần nào không có tham số thì `analyze` ghi rõ "không có" — không giả vờ. Vùng miền đi theo giọng nền: chọn giọng đã
lưu nhân bản từ người đọc vùng đó.

Giọng thiết kế: đọc 1 câu mẫu (instruct + seed) làm GIỌNG NỀN rồi nhân bản câu đó cho cả 3 bản nghe thử -> 3 bản cùng
1 giọng, chỉ khác cách đọc (đọc từng đoạn theo [pause] bằng instruct thì mỗi đoạn có thể ra giọng hơi khác).

Cấu hình yêu thích lưu ở data/voice_styles.json, gắn với 1 giọng đã lưu (tên giọng). Dùng lại ở:
- Tạo giọng nói (ô "Dùng kiểu đọc đã lưu của giọng này"),
- lồng tiếng video (`dub.VoiceStudio.speak`, `for_dub`: thời lượng câu bị ép theo video nên bớt chỗ nghỉ).
"""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLES = ROOT / "data" / "voice_styles.json"

FIELDS = (
    ("lang", "Ngôn ngữ và vùng giọng", "Tiếng Việt, giọng Bắc"),
    ("timbre", "Âm sắc", "Nam trưởng thành, tông trung trầm, ấm, rõ chữ"),
    ("style", "Cách đọc", "Tốc độ vừa, như đang giải thích cho một người nghe, ngắt nhẹ trước ý quan trọng, "
                          "cuối câu hạ giọng tự nhiên"),
    ("avoid", "Điểm cần tránh", "Lên giọng quảng cáo, kéo dài âm cuối, nhấn đều mọi từ"),
)
DEFAULT_BRIEF = {k: d for k, _l, d in FIELDS}
SAMPLE_TEXT = ("Hôm nay mình muốn giải thích một chuyện nhỏ nhưng rất hay gặp. Khi mèo cứ cào ghế sofa, đó không phải "
               "vì nó hư. Điều quan trọng là: mèo cần một chỗ để mài móng và đánh dấu lãnh thổ. Vì vậy, thay vì la "
               "mắng, bạn hãy đặt một trụ cào ngay cạnh ghế.")
SENT_MS = 150            # = phrasing.SENT_GAP_MS: nghỉ thêm sau mỗi câu (model tự để ~0,3 s cuối câu)
NUM_STEP_CLEAR = 40      # mặc định OmniVoice 32
VARIANT_KEYS = ("dung", "cham", "nhan")
ID_RE = re.compile(r"^[0-9a-f]{8}$")

# từ nối mở ra ý quan trọng -> ngắt nhẹ trước nó (khi không ở đầu câu)
KEY_WORDS = ("điều quan trọng", "quan trọng nhất", "quan trọng là", "nhưng", "tuy nhiên", "vì vậy", "vì thế",
             "do đó", "thực ra", "thật ra", "chính là", "lưu ý", "đặc biệt", "nghĩa là", "tức là", "thay vì",
             "cuối cùng", "thứ nhất", "thứ hai", "thứ ba")
_KEY_RE = re.compile(r"(?<=[\w,])(?<!điều)\s+(?=(?:" + "|".join(re.escape(w) for w in KEY_WORDS) + r")\b)", re.I)
_PAUSE_RUN_RE = re.compile(r"(?:\[pause (\d+)ms\]\s*)+")


def _low(s: str) -> str:
    return unicodedata.normalize("NFC", str(s or "")).lower()


def _items(s: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,;\n]+", str(s or "")) if x.strip()][:12]


# ---------------------------------------------------------------- phân tích mô tả

def analyze(brief: dict) -> dict:
    """Mô tả -> kế hoạch đọc: {instruct, language, region, effect, speed, sent_ms, emph_ms, calm, adv, rows}.
    rows = [{field, item, how, level}] — level: ok (có tham số), approx (gần đúng), none (không có tham số)."""
    from . import vs_api
    p = {"language": "vi", "region": "", "gender": "", "age": "", "pitch": "", "style": "", "effect": "broadcast",
         "speed": 1.0, "sent_ms": SENT_MS, "emph_ms": 0, "calm": False, "adv": {}, "rows": []}
    fx_set = ""

    def row(field, item, how, level):
        p["rows"].append({"field": field, "item": item, "how": how, "level": level})

    for field, label, _d in FIELDS:
        for item in _items(brief.get(field, "")):
            s = _low(item)
            hit = False

            def has(pat):
                return re.search(pat, s) is not None
            if field == "lang":
                for code, pat in (("en", r"tiếng anh|english"), ("zh", r"tiếng trung|tiếng hoa|quan thoại"),
                                  ("ja", r"tiếng nhật"), ("ko", r"tiếng hàn"), ("vi", r"tiếng việt|vietnam")):
                    if has(pat):
                        p["language"] = code
                        row(label, item, f"Ngôn ngữ đọc = {vs_api.LANG_NAMES.get(code, code)} (language={code})", "ok")
                        hit = True
                        break
            if field in ("lang", "timbre"):
                m = re.search(r"(?:giọng|miền)\s+(bắc|nam|trung)\b|(hà nội|bắc bộ|sài gòn|nam bộ|miền tây|huế|nghệ an)",
                              s)
                if m:
                    w = m.group(1) or m.group(2)
                    p["region"] = ("Bắc" if w in ("bắc", "hà nội", "bắc bộ") else
                                   "Trung" if w in ("trung", "huế", "nghệ an") else "Nam")
                    row(label, item, "OmniVoice không có tham số vùng miền tiếng Việt khi thiết kế theo mô tả — "
                                     f"vùng giọng đi theo giọng nền. Muốn chắc giọng {p['region']}: chọn Giọng nền là "
                                     f"1 giọng đã lưu nhân bản từ người đọc giọng {p['region']}.", "none")
                    hit = True
                    s = s.replace(m.group(0), " ")
            if field == "timbre":
                if has(r"\b(nữ|phụ nữ|cô gái|female|woman)\b"):
                    p["gender"] = "female"
                elif has(r"(?<!giọng )(?<!miền )\b(nam|đàn ông|chàng trai|male|man)\b"):
                    p["gender"] = "male"
                if p["gender"] and has(r"\b(nữ|phụ nữ|cô gái|female|woman|nam|đàn ông|chàng trai|male|man)\b"):
                    row(label, item, f"Giới tính = {dict(vs_api.GENDERS)[p['gender']]} (instruct: {p['gender']})", "ok")
                    hit = True
                for age, pat, lvl in (("child", r"trẻ em|em bé|bé gái|bé trai", "ok"),
                                      ("teenager", r"thiếu niên|tuổi teen|học sinh", "ok"),
                                      ("elderly", r"\bgià\b|cao tuổi|lớn tuổi|ông cụ|bà cụ", "ok"),
                                      ("middle-aged", r"trung niên|đứng tuổi", "ok"),
                                      ("middle-aged", r"trưởng thành|chín chắn|[34]\d tuổi", "approx"),
                                      ("young adult", r"thanh niên|trẻ trung|\btrẻ\b|sinh viên|2\d tuổi", "ok")):
                    if has(pat):
                        p["age"] = age
                        row(label, item, f"Tuổi = {dict(vs_api.AGES)[age]} (instruct: {age})"
                            + ("; OmniVoice chỉ có 5 mức tuổi, gần nhất là Trung niên" if lvl == "approx" else ""), lvl)
                        hit = True
                        break
                for pitch, pat, lvl in (("very low pitch", r"rất trầm|trầm sâu|trầm đục", "ok"),
                                        ("low pitch", r"trung trầm|hơi trầm|trầm vừa|trầm nhẹ", "approx"),
                                        ("very high pitch", r"rất cao|the thé|\bchua\b", "ok"),
                                        ("low pitch", r"\btrầm\b", "ok"),
                                        ("high pitch", r"\bcao\b|trong trẻo|\bthanh\b(?!\s*niên)", "ok"),
                                        ("moderate pitch", r"trung bình|\bvừa\b|\btrung\b(?!\s*niên)", "ok")):
                    if has(pat):
                        p["pitch"] = pitch
                        row(label, item, f"Cao độ = {dict(vs_api.PITCHES)[pitch]} (instruct: {pitch})"
                            + ("; chỉ có 5 mức, 'trung trầm' lấy mức Trầm — nghe chưa đủ trầm thì đổi seed"
                               if lvl == "approx" else ""), lvl)
                        hit = True
                        break
                if has(r"thì thầm|thì thào"):
                    p["style"] = "whisper"
                    row(label, item, "Kiểu nói = Thì thầm (instruct: whisper)", "ok")
                    hit = True
                for fx, pat in (("warm", r"\bấm\b|\bdày\b"), ("bright", r"trong trẻo|\bsáng\b|tươi"),
                                ("podcast", r"podcast|gần mic|thủ thỉ"),
                                ("broadcast", r"phát thanh|bản tin|radio|thời sự")):
                    if has(pat) and not fx_set:
                        fx_set = p["effect"] = fx
                        row(label, item, f"Không có tham số âm sắc trong model — dùng hiệu ứng sau khi đọc: "
                                         f"{dict(vs_api.EFFECTS)[fx]}", "approx")
                        hit = True
                        break
                if has(r"rõ chữ|rõ ràng|rõ lời|tròn vành|rõ từng"):
                    p["adv"]["num_step"] = NUM_STEP_CLEAR
                    row(label, item, f"Số bước khử nhiễu 32 → {NUM_STEP_CLEAR} (kỹ hơn, chậm hơn ~25%) + từ điển "
                                     "phát âm. Độ rõ chữ chủ yếu do giọng nền.", "approx")
                    hit = True
            if field == "style":
                for sp, pat in ((0.85, r"rất chậm"), (1.2, r"rất nhanh"),
                                (0.92, r"chậm|thong thả|từ từ|khoan thai|từ tốn|ung dung"),
                                (1.1, r"\bnhanh\b|hoạt bát|sôi nổi"), (1.0, r"tốc độ vừa|vừa phải|bình thường")):
                    if has(pat):
                        p["speed"] = sp
                        row(label, item, f"Tốc độ đọc = {sp:g}× (speed)", "ok")
                        hit = True
                        break
                if has(r"ngắt|nghỉ|dừng") and has(r"ý|từ khoá|từ khóa|quan trọng|chính"):
                    p["emph_ms"] = 300 if has(r"ngắt rõ|nghỉ lâu|dừng hẳn|dứt khoát") else 150
                    row(label, item, f"Chèn [pause {p['emph_ms']}ms] trước từ mở ý quan trọng (nhưng, vì vậy, điều "
                                     "quan trọng…), sau dấu hai chấm, và trước chữ bạn đánh dấu *như thế này*", "ok")
                    hit = True
                elif has(r"ngắt|nghỉ") and has(r"câu"):
                    p["sent_ms"] = 300 if has(r"rõ|lâu|dài") else SENT_MS
                    row(label, item, f"Nghỉ thêm {p['sent_ms']} ms sau mỗi câu ([pause])", "ok")
                    hit = True
                if has(r"giải thích|trò chuyện|kể chuyện|tâm sự|nói chuyện|như đang nói|người nghe"):
                    p["calm"] = True
                    row(label, item, "Không có tham số 'kiểu nói'. dytool đọc từng câu riêng rồi nghỉ (giữ nhịp kể), "
                                     "bỏ dấu ! / chữ VIẾT HOA; ngữ điệu do model và giọng nền quyết định.", "approx")
                    hit = True
                if has(r"cuối câu|hạ giọng|xuống giọng"):
                    p["calm"] = True
                    row(label, item, "Mỗi câu đọc riêng, câu trần thuật OmniVoice tự hạ giọng ở cuối; dấu ! đổi thành "
                                     "dấu chấm. Không có tham số ngữ điệu cuối câu.", "approx")
                    hit = True
            if field == "avoid":
                if has(r"quảng cáo|hào hứng|lên giọng|cường điệu|bán hàng|livestream|kịch"):
                    p["calm"] = True
                    if p["effect"] == "podcast":
                        p["effect"] = "broadcast"
                    row(label, item, "Đổi ! thành dấu chấm, bỏ chữ VIẾT HOA / biểu tượng cảm xúc, không dùng hiệu ứng "
                                     "Podcast (nén mạnh). Model không có tham số cảm xúc.", "approx")
                    hit = True
                if has(r"kéo dài|ngân|luyến|lê thê"):
                    p["calm"] = True
                    row(label, item, "Đổi … / ... thành dấu chấm, gộp chữ gõ lặp (quáaa → quá). Không có tham số độ "
                                     "dài âm cuối.", "approx")
                    hit = True
                if has(r"nhấn đều|nhấn mọi|đều đều|robot|máy móc"):
                    row(label, item, "Chỉ ngắt trước ý quan trọng, không ngắt ở mọi dấu phẩy (bản Nhấn ý rõ hơn cũng "
                                     "chỉ nghỉ ở các ý đó).", "approx")
                    hit = True
                if has(r"dồn|vội|nhanh quá|nhanh"):
                    p["speed"] = min(p["speed"], 0.95)
                    row(label, item, f"Tốc độ tối đa {p['speed']:g}×", "ok")
                    hit = True
            if not hit:
                row(label, item, "Chưa có tham số tương ứng — để model / giọng nền tự quyết.", "none")
    p["instruct"] = vs_api.instruct_of(gender=p["gender"], age=p["age"], pitch=p["pitch"], style=p["style"])
    return p


def variants(plan: dict) -> list[dict]:
    """3 bản nghe thử trên cùng giọng + cùng seed: đúng mô tả / đọc chậm hơn / nhấn ý rõ hơn."""
    base = {"speed": plan["speed"], "sent_ms": plan["sent_ms"], "comma_ms": 0, "emph_ms": plan["emph_ms"],
            "calm": plan["calm"], "effect": plan["effect"], "adv": dict(plan["adv"])}
    slow = dict(base, speed=max(0.7, round(plan["speed"] * 0.88, 2)), sent_ms=plan["sent_ms"] + 150, comma_ms=120,
                emph_ms=max(plan["emph_ms"], 150))
    strong = dict(base, sent_ms=plan["sent_ms"] + 50, emph_ms=max(plan["emph_ms"], 150) + 150)
    out = []
    for key, label, v in (("dung", "Theo đúng mô tả", base), ("cham", "Đọc chậm hơn", slow),
                          ("nhan", "Nhấn ý rõ hơn", strong)):
        out.append(dict(v, key=key, label=label, adv=dict(v["adv"])))
    return out


def summary(v: dict) -> str:
    from . import vs_api
    parts = [f"tốc độ {v['speed']:g}×", f"nghỉ sau câu {v['sent_ms']} ms"]
    if v.get("comma_ms"):
        parts.append(f"nghỉ ở dấu phẩy {v['comma_ms']} ms")
    if v.get("emph_ms"):
        parts.append(f"ngắt trước ý quan trọng {v['emph_ms']} ms")
    parts.append(dict(vs_api.EFFECTS).get(v.get("effect"), "").split(" — ")[0])
    if (v.get("adv") or {}).get("num_step"):
        parts.append(f"{v['adv']['num_step']} bước")
    return " · ".join(x for x in parts if x)


# ---------------------------------------------------------------- văn bản gửi máy chủ

def calm_text(t: str) -> str:
    """Bớt "giọng quảng cáo": ! -> . ; … -> . ; chữ gõ lặp; VIẾT HOA (>= 3 chữ cái) -> thường; bỏ emoji."""
    t = "".join(ch for ch in t if unicodedata.category(ch) != "So")
    t = re.sub(r"\?\s*!+|!+\s*\?", "?", t)
    t = re.sub(r"!+", ".", t)
    t = re.sub(r"…|\.{2,}", ".", t)
    t = re.sub(r"([^\W\d_])\1{2,}", r"\1", t)
    t = re.sub(r"\b[^\W\d_]{3,}\b", lambda m: m.group(0).lower() if m.group(0).isupper() else m.group(0), t)
    return re.sub(r"\.(\s*\.)+", ".", t)


def prepare(text: str, v: dict) -> str:
    """Văn bản + cách đọc -> văn bản có [pause Nms] (máy chủ đọc từng đoạn rồi chèn lặng thật)."""
    t = " ".join(str(text or "").split())
    if v.get("calm"):
        t = calm_text(t)
    emph, comma, sent = int(v.get("emph_ms") or 0), int(v.get("comma_ms") or 0), int(v.get("sent_ms") or 0)
    t = re.sub(r"\*([^*]{1,80})\*", (lambda m: f" [pause {emph}ms] {m.group(1)}") if emph else (lambda m: m.group(1)), t)
    if emph:
        t = _KEY_RE.sub(f" [pause {emph}ms] ", t)
        t = re.sub(r":\s*(?=\S)", f": [pause {emph}ms] ", t)
    if comma:
        t = re.sub(r",\s*(?=\S)", f", [pause {comma}ms] ", t)
    if sent:
        t = re.sub(r"([.!?…]+)\s+(?=\S)", rf"\1 [pause {sent}ms] ", t)
    # chỗ nghỉ liền nhau (phẩy + ý quan trọng…) -> 1 chỗ, lấy dài nhất
    t = _PAUSE_RUN_RE.sub(lambda m: f"[pause {max(int(x) for x in re.findall(r'(\d+)ms', m.group(0)))}ms] ", t)
    return re.sub(r"^\s*\[pause \d+ms\]\s*", "", " ".join(t.split()))


def for_dub(st: dict) -> dict:
    """Lồng tiếng: mỗi câu bị ép vừa thời lượng câu gốc trong video -> chỗ nghỉ thêm làm phần đọc nhanh lên. Giữ cách
    xử lý chữ + ngắt ý quan trọng nhưng ngắn lại, bỏ nghỉ ở dấu phẩy. Tốc độ do Cài đặt kênh › Tốc độ đọc quyết định."""
    return {"calm": st.get("calm"), "comma_ms": 0, "emph_ms": min(int(st.get("emph_ms") or 0), 200),
            "sent_ms": min(int(st.get("sent_ms") or SENT_MS), SENT_MS + 100)}


def gen_params(st: dict) -> dict:
    """Tham số đọc nâng cao đã lưu (chỉ khoá vs_api.ADVANCED)."""
    from . import vs_api
    keys = {k for k, *_ in vs_api.ADVANCED}
    return {k: v for k, v in (st.get("adv") or {}).items() if k in keys and v not in (None, "")}


# ---------------------------------------------------------------- cấu hình đã lưu

_lock = threading.Lock()


def load_styles() -> list[dict]:
    try:
        d = json.loads(STYLES.read_text("utf-8-sig"))
        return [x for x in d if isinstance(x, dict) and ID_RE.match(str(x.get("id", "")))] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _write(items: list[dict]) -> None:
    STYLES.parent.mkdir(parents=True, exist_ok=True)
    tmp = STYLES.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(STYLES)


def save_style(entry: dict) -> dict:
    """Lưu cấu hình cho 1 giọng (thay cấu hình cũ của cùng giọng)."""
    keep = ("profile_id", "name", "variant", "label", "speed", "sent_ms", "comma_ms", "emph_ms", "calm", "effect",
            "adv", "brief", "instruct", "seed", "region", "language", "text")
    e = {k: entry.get(k) for k in keep}
    e["id"] = uuid.uuid4().hex[:8]
    e["created_at"] = time.time()
    with _lock:
        items = [x for x in load_styles() if (x.get("name") or "").lower() != (e["name"] or "").lower()
                 and not (e["profile_id"] and x.get("profile_id") == e["profile_id"])]
        items.insert(0, e)
        _write(items)
    return e


def delete_style(sid: str) -> bool:
    with _lock:
        items = load_styles()
        rest = [x for x in items if x.get("id") != sid]
        if len(rest) == len(items):
            return False
        _write(rest)
        return True


def style_for(voice: str) -> dict | None:
    """Cấu hình đã lưu của 1 giọng (mã hoặc tên giọng đã lưu)."""
    v = (voice or "").strip().lower()
    if not v:
        return None
    return next((x for x in load_styles()
                 if (x.get("profile_id") or "").lower() == v or (x.get("name") or "").lower() == v), None)
