"""Từ khoá tìm Douyin: người dùng gõ tiếng Việt (hoặc tiếng Trung) -> cụm từ khoá tiếng Trung (giản thể) TỐI ƯU để ra
nhiều video hot mà vẫn đúng ý (người dùng 2026-11-30): ngắn 2–4 từ, từ phổ biến / từ lóng người Douyin hay dùng, không
câu dài, không dấu câu — Douyin xếp theo nhiều like nên cụm phổ biến ra nhiều video hot hơn cụm dài kiểu câu (nhật ký:
câu dịch máy 15+ chữ chỉ ra 11–34 video, nửa bị lọc).

AI (Claude / Codex / Antigravity CLI, ai.py) viết cụm chính + 2 gợi ý (1 cụm rộng hơn = nhiều video hơn, 1 cụm sát ý hơn);
gõ sẵn tiếng Trung thì AI rút gọn / sửa cho phổ biến và GIỮ chữ người dùng gõ làm 1 gợi ý (bấm để dùng nguyên văn).
Chưa có AI / lỗi -> dịch máy Google, rồi MyMemory; mọi cụm qua `tidy` (bỏ dấu câu, hashtag). Nghĩa tiếng Việt của cụm
tiếng Trung: `to_vi`. Nhớ kết quả trong bộ nhớ: xem trước lúc gõ và lúc bấm Thêm nguồn dùng chung 1 lần."""

import json
import re
import threading

CJK = re.compile(r"[㐀-鿿豈-﫿]")
_cache: dict[str, dict] = {}
_lock = threading.Lock()


def is_chinese(text: str) -> bool:
    return bool(CJK.search(text or ""))


def _norm(text: str) -> str:
    return " ".join((text or "").split()).strip()[:120]


def tidy(zh: str) -> str:
    """Cụm tiếng Trung gọn để tìm: dấu câu / # / emoji -> khoảng trắng (chỉ giữ chữ, số), gộp khoảng trắng."""
    return _norm("".join(ch if ch.isalnum() else " " for ch in (zh or "")))


def translate(text: str, cfg: dict) -> dict:
    """-> {"zh": "…", "alt": ["…", …], "by": "ai"|"google"|"mymemory"|"", "error": "…"}. Tiếng Trung sẵn -> AI tối ưu,
    chữ gốc nằm trong alt (chưa có AI -> chỉ `tidy`)."""
    q = _norm(text)
    if not q:
        return {"zh": "", "alt": [], "by": "", "error": ""}
    if is_chinese(q):
        return _optimize_zh(q, cfg)
    key = q.lower()
    with _lock:
        if key in _cache:
            return _cache[key]
    out = None
    err = ""
    try:
        out = _claude(q, cfg)
    except Exception as e:                      # không có key / mạng / trả sai định dạng -> Google
        err = str(e)
    # dịch máy dự phòng: Google (cổng gtx — deep-translator hay bị Google chặn "too many requests"), rồi MyMemory
    for name, fn in (("google", _google), ("mymemory", _mymemory)):
        if out:
            break
        try:
            zh = tidy(fn(q))
            if is_chinese(zh):
                out = {"zh": zh, "alt": [], "by": name, "error": ""}
        except Exception as e:
            err = err or f"{name}: {e}"
    if not out:
        return {"zh": "", "alt": [], "by": "", "error": err or "không dịch được"}
    with _lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = out
    return out


def _optimize_zh(q: str, cfg: dict) -> dict:
    """Từ khoá người dùng gõ sẵn bằng tiếng Trung: AI rút gọn thành cụm phổ biến; chữ gốc (đã bỏ dấu câu) luôn là 1
    lựa chọn trong alt. Chưa có AI / lỗi -> chữ gốc đã `tidy`."""
    own = tidy(q) or q
    key = "zh:" + q
    with _lock:
        if key in _cache:
            return _cache[key]
    try:
        out = _claude(q, cfg, zh_input=True)
    except Exception:       # noqa: BLE001 — AI lỗi: dùng chữ người dùng gõ
        out = None
    if out and out["zh"] != own:
        out = {**out, "alt": ([own] + [a for a in out["alt"] if a != own])[:3]}
    elif out:
        out = {**out, "alt": [a for a in out["alt"] if a != own][:2]}
    else:
        out = {"zh": own, "alt": [], "by": "", "error": ""}
    with _lock:
        _cache[key] = out
    return out


_vi_cache: dict[str, dict] = {}


def to_vi(text: str, cfg: dict) -> dict:
    """Chiều ngược lại (người dùng 2026-11-30): từ khoá tiếng Trung -> nghĩa tiếng Việt để hiện cạnh nguồn (giống câu
    gốc tiếng Việt của nguồn gõ bằng tiếng Việt). Không đổi từ khoá tìm trên Douyin.
    -> {"vi": "…", "by": "ai"|"google"|"mymemory"|"", "error": "…"}; không phải tiếng Trung -> vi rỗng."""
    q = _norm(text)
    if not q or not is_chinese(q):
        return {"vi": "", "by": "", "error": ""}
    with _lock:
        if q in _vi_cache:
            return _vi_cache[q]
    out, err = None, ""
    try:
        out = _claude_vi(q, cfg)
    except Exception as e:                      # AI lỗi / trả sai định dạng -> dịch máy
        err = str(e)
    for name, fn in (("google", lambda s: _google(s, "zh-CN", "vi")), ("mymemory", lambda s: _mymemory(s, "zh-CN|vi"))):
        if out:
            break
        try:
            vi = _norm(fn(q))
            if vi and not is_chinese(vi):
                out = {"vi": vi, "by": name, "error": ""}
        except Exception as e:
            err = err or f"{name}: {e}"
    if not out:
        return {"vi": "", "by": "", "error": err or "không dịch được"}
    with _lock:
        if len(_vi_cache) > 500:
            _vi_cache.clear()
        _vi_cache[q] = out
    return out


def _claude_vi(q: str, cfg: dict) -> dict | None:
    from . import ai
    if not ai.ready():
        return None
    from .subtitles import _claude as ask
    prompt = (
        "Đây là cụm từ khoá người dùng gõ để tìm video trên Douyin (TikTok Trung Quốc):\n"
        f"«{q}»\n\n"
        "Viết nghĩa của cụm đó bằng TIẾNG VIỆT tự nhiên, ngắn gọn (2–8 từ), như người Việt sẽ gõ để tìm loại video "
        "này — dịch theo ý (từ lóng mạng Trung thì ghi nghĩa thật), không giải thích, không dấu ngoặc.\n"
        'Chỉ trả về JSON: {"vi": "…"}'
    )
    text = ask(cfg, prompt)
    data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    vi = _norm(str(data.get("vi", "")))
    if not vi or is_chinese(vi):
        return None
    return {"vi": vi, "by": "ai", "error": ""}


def _google(q: str, sl: str = "vi", tl: str = "zh-CN") -> str:
    import httpx
    r = httpx.get("https://translate.googleapis.com/translate_a/single",
                  params={"client": "gtx", "sl": sl, "tl": tl, "dt": "t", "q": q}, timeout=10)
    r.raise_for_status()
    return "".join(part[0] for part in r.json()[0] if part and part[0])


def _mymemory(q: str, pair: str = "vi|zh-CN") -> str:
    import httpx
    r = httpx.get("https://api.mymemory.translated.net/get", params={"q": q, "langpair": pair}, timeout=10)
    r.raise_for_status()
    return str(r.json()["responseData"]["translatedText"])


_RULES = (
    "Mục tiêu: tìm kiếm Douyin xếp theo NHIỀU LIKE nhất phải ra THẬT NHIỀU video hot mà vẫn đúng chủ đề người dùng "
    "muốn.\n"
    "Quy tắc cho cụm từ khoá:\n"
    "- Tiếng Trung giản thể, 2–4 từ (tối đa khoảng 8 chữ Hán), các từ cách nhau bằng dấu cách.\n"
    "- Dùng từ phổ biến / từ lóng mà rất nhiều video hot trên Douyin dùng trong tiêu đề và hashtag "
    "(vd. 萌宠, 猫咪, 搞笑, 日常, 治愈, 名场面, 沙雕, 学霸, 高考…), không dịch máy từng chữ.\n"
    "- Giữ đúng chủ thể và ý chính; bỏ chi tiết phụ, từ thừa, hư từ (的、了、在、正在、们…) làm kết quả bị hẹp.\n"
    "- Không phải câu văn, không dấu câu, không hashtag #, không emoji.\n"
    "- alt: đúng 2 cụm khác — cụm 1 RỘNG hơn (nhiều video hơn, vẫn đúng chủ đề), cụm 2 SÁT ý người dùng hơn.\n"
)


def _claude(q: str, cfg: dict, zh_input: bool = False) -> dict | None:
    from . import ai
    if not ai.ready():                     # chưa cài / đăng nhập CLI AI nào -> dịch máy
        return None
    from .subtitles import _claude as ask
    if zh_input:
        head = ("Người dùng Việt gõ từ khoá tiếng Trung này để tìm video trên Douyin (TikTok Trung Quốc):\n"
                f"«{q}»\n\nTối ưu lại thành cụm tìm kiếm tốt hơn (đã tốt thì giữ nguyên).\n")
    else:
        head = ("Người dùng Việt muốn tìm video trên Douyin (TikTok Trung Quốc) theo ý sau:\n"
                f"«{q}»\n\nViết cụm từ khoá tìm kiếm mà người dùng Douyin thật sẽ gõ.\n")
    prompt = head + _RULES + 'Chỉ trả về JSON: {"zh": "…", "alt": ["…", "…"]}'
    text = ask(cfg, prompt)
    data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    zh = tidy(str(data.get("zh", "")))
    if not is_chinese(zh):
        return None
    alt = []
    for a in data.get("alt", []):
        a = tidy(str(a))
        if is_chinese(a) and a != zh and a not in alt:
            alt.append(a)
    return {"zh": zh, "alt": alt[:2], "by": "ai", "error": ""}
