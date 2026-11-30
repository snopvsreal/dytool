"""Tra Voice ID ElevenLabs (tab Theo Voice ID) — CHỈ đọc thông tin giọng + bản thu gốc người dùng tự tải lên.

- `lookup(cfg, vid)` = GET /v1/voices/{voice_id} đúng ID đó (API key: nhập ở Cài đặt › Dịch & lồng tiếng -> data/elevenlabs.json;
  không có thì config.yaml `elevenlabs.api_key`, rồi biến môi trường ELEVENLABS_API_KEY) -> tên giọng, loại, có phải giọng của chính tài khoản không.
- Mẫu được phép đưa sang OmniVoice: **chỉ** bản thu gốc (`samples`) của giọng nhân bản do CHÍNH tài khoản tạo
  (`is_owner` = true, loại cloned / professional) — đó là ghi âm người dùng tự tải lên ElevenLabs. Giọng có sẵn (premade),
  giọng thư viện / người khác chia sẻ, giọng thiết kế (generated): KHÔNG lấy mẫu, kể cả `preview_url` (âm thanh ElevenLabs
  tạo ra bằng giọng của người lồng tiếng, điều khoản chỉ cho dùng trên ElevenLabs) -> hiện tên, xin bản thu được phép.
  Không bao giờ tự thay bằng giọng khác.
- KHÔNG gửi văn bản cần đọc sang ElevenLabs, KHÔNG gọi endpoint TTS — đọc luôn bằng OmniVoice trên máy.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / "data" / "elevenlabs.json"
KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{20,128}$")   # key ElevenLabs: sk_ + hex (bản cũ: 32 hex)
API = "https://api.elevenlabs.io"
EL_ID_RE = re.compile(r"^[A-Za-z0-9]{20}$")      # Voice ID ElevenLabs: 20 ký tự chữ + số
OWN_KINDS = ("cloned", "professional")
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


class ELError(Exception):
    pass


class NotFound(ELError):
    """Voice ID không có trong tài khoản của key (có thể là giọng thư viện của người khác)."""


class AuthError(ELError):
    """Key sai / hết hạn (authentication_error)."""


class PermissionMissing(ELError):
    """Key đúng nhưng thiếu quyền (status missing_permissions)."""


def looks_like_id(vid: str) -> bool:
    return bool(EL_ID_RE.match(vid or ""))


def _conf(cfg: dict) -> dict:
    c = (cfg or {}).get("elevenlabs") or {}
    return c if isinstance(c, dict) else {}


def saved_key() -> str:
    """Key nhập ở trang Cài đặt (data/elevenlabs.json — data/ không lên git, không phục vụ tĩnh)."""
    try:
        return str(json.loads(KEY_FILE.read_text(encoding="utf-8-sig")).get("api_key") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def saved_account() -> str:
    """Email tài khoản ElevenLabs của key lấy bằng Đăng nhập ("" = key dán tay)."""
    try:
        return str(json.loads(KEY_FILE.read_text(encoding="utf-8-sig")).get("account") or "")[:200]
    except (OSError, ValueError, AttributeError):
        return ""


def set_key(key: str, account: str = "") -> None:
    """Lưu key ("" = xoá). Đổi key -> bỏ kết quả tra cứu cũ (giọng thấy được tuỳ tài khoản)."""
    key = (key or "").strip()
    if key and not KEY_RE.match(key):
        raise ELError("API key không đúng dạng — chép lại nguyên key từ ElevenLabs (Developers › API Keys), thường bắt đầu bằng sk_")
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if key:
        d = {"api_key": key}
        if account:
            d["account"] = account[:200]
        KEY_FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    else:
        KEY_FILE.unlink(missing_ok=True)
    with _lock:
        _cache.clear()


def key_source(cfg: dict) -> str:
    """Key đang dùng lấy từ đâu: app / config / env / "" (chưa có)."""
    if saved_key():
        return "app"
    if str(_conf(cfg).get("api_key") or "").strip():
        return "config"
    return "env" if os.environ.get("ELEVENLABS_API_KEY", "").strip() else ""


def masked(key: str) -> str:
    return (key[:3] + "…" + key[-4:]) if len(key) > 10 else "…"


def api_key(cfg: dict) -> str:
    return (saved_key() or str(_conf(cfg).get("api_key") or "")
            or os.environ.get("ELEVENLABS_API_KEY", "")).strip()


def check_key(cfg: dict) -> str:
    """Thử key: GET /v1/voices (chỉ đọc danh sách giọng, quyền voices_read). Trả câu kết quả, lỗi -> ELError."""
    d = _get(cfg, "/v1/voices").json()
    n = len(d.get("voices") or []) if isinstance(d, dict) else 0
    return f"Key dùng được — tài khoản thấy {n} giọng"


def _base(cfg: dict) -> str:
    return str(_conf(cfg).get("api_base") or API).rstrip("/")


def _get(cfg: dict, path: str, timeout: float = 15.0) -> httpx.Response:
    key = api_key(cfg)
    if not key:
        raise ELError("Chưa có API key ElevenLabs — nhập ở Cài đặt › Dịch & lồng tiếng › ElevenLabs, rồi thử lại")
    try:
        r = httpx.get(_base(cfg) + path, headers={"xi-api-key": key}, timeout=timeout)
    except httpx.TimeoutException as e:
        raise ELError("ElevenLabs trả lời quá lâu — kiểm tra mạng rồi thử lại") from e
    except httpx.HTTPError as e:
        raise ELError(f"Không kết nối được ElevenLabs: {e}") from e
    if r.status_code >= 400:
        _raise(r, path)
    return r


_SECRET_RE = re.compile(r"(sk_[A-Za-z0-9]{6})[A-Za-z0-9]+|([?&](?:key|api_key|xi-api-key)=)[^&\s]+")


def _redact(t: str) -> str:
    return _SECRET_RE.sub(lambda m: (m.group(1) + "…") if m.group(1) else (m.group(2) + "***"), t or "")


def _raise(r: httpx.Response, path: str) -> None:
    """Lỗi ElevenLabs -> ELError có endpoint, mã HTTP, mã lỗi + thông báo thật (đã che key). Phân biệt: lỗi xác thực
    (key sai / hết hạn), thiếu quyền (key thiếu quyền cho endpoint đó), không thấy (NotFound)."""
    ep = "GET " + path.split("?")[0]
    typ = code = status = msg = ""
    try:
        d = r.json().get("detail")
        if isinstance(d, dict):
            typ, code, status = str(d.get("type") or ""), str(d.get("code") or ""), str(d.get("status") or "")
            msg = str(d.get("message") or "")
        else:
            msg = str(d or "")
    except ValueError:
        msg = r.text[:200]
    tech = _redact(f"{ep} → HTTP {r.status_code}{' ' + (status or code) if (status or code) else ''}"
                   f"{': ' + msg if msg else ''}")
    if status == "missing_permissions" or "permission" in msg.lower():
        raise PermissionMissing(f"Thiếu quyền — API key không có quyền cho thao tác này ({tech})")
    if typ == "authentication_error" or r.status_code == 401:
        raise AuthError(f"Lỗi xác thực — API key sai, hết hạn hoặc bị thu hồi ({tech})")
    if code == "voice_not_found" or status == "voice_not_found" or r.status_code == 404:
        raise NotFound(f"ElevenLabs không tìm thấy Voice ID này trong tài khoản của API key ({tech})")
    raise ELError(f"ElevenLabs lỗi ({tech})")


LIB_REASON = ("Giọng trong Voice Library do người khác chia sẻ, không thuộc tài khoản của bạn — chỉ nghe thử được; "
              "giấy phép chỉ cho dùng trên ElevenLabs nên dytool không lấy bản nghe thử làm mẫu cho OmniVoice. "
              "Muốn đọc bằng OmniVoice: tải lên bản thu bạn có quyền dùng")


def _preview(u) -> str:
    """Chỉ nhận link nghe thử https của ElevenLabs / Google Storage (trình phát nạp thẳng, dytool không tải về)."""
    u = str(u or "")
    m = re.match(r"^https://([A-Za-z0-9.-]+)/", u)
    if m and (m.group(1).endswith(".googleapis.com") or m.group(1).endswith("elevenlabs.io")) and '"' not in u:
        return u
    return ""


def _item(v: dict, source: str) -> dict:
    """1 giọng trong kết quả tìm (Giọng của tôi / Thư viện cộng đồng)."""
    lab = v.get("labels") if isinstance(v.get("labels"), dict) else {}
    g = lambda k: str(v.get(k) or lab.get(k) or "")
    cat = str(v.get("category") or "")
    return {"id": str(v.get("voice_id") or ""), "name": str(v.get("name") or v.get("voice_id") or ""),
            "source": source, "category": cat, "language": g("language"), "accent": g("accent"),
            "gender": g("gender"), "age": g("age"), "use_case": g("use_case"),
            "desc": str(v.get("description") or "")[:240], "preview_url": _preview(v.get("preview_url")),
            "is_owner": v.get("is_owner") is True,
            "added": bool(v.get("is_added_by_user")) if source == "library" else True,
            "own_clone": source == "mine" and cat in OWN_KINDS and v.get("is_owner") is not False}


def _library(cfg: dict, vid: str) -> dict | None:
    """Tìm đúng Voice ID trong Voice Library (GET /v1/shared-voices?search=<id>, đối chiếu chính xác voice_id).
    Chỉ lấy thông tin + link nghe thử để hiện — KHÔNG lấy mẫu sang OmniVoice."""
    d = _get(cfg, "/v1/shared-voices?" + urlencode({"search": vid, "page_size": 30})).json()
    for v in (d.get("voices") or []) if isinstance(d, dict) else []:
        if isinstance(v, dict) and v.get("voice_id") == vid:
            it = _item(v, "library")
            return {"id": vid, "name": it["name"], "category": "thư viện ElevenLabs", "is_owner": False,
                    "samples": [], "usable": False, "reason": LIB_REASON, "preview_url": it["preview_url"],
                    "library": True, "item": it}
    return None


def parse_ref(text: str) -> tuple[str, str]:
    """Voice ID (+ public_owner_id nếu có) từ ID dán vào hoặc link ElevenLabs:
    …/voice-library?voiceId=<id>, …/voice-lab/share/<owner 64 hex>/<id>, …/voices/<id>…
    Không nhận ra -> ("", "")."""
    t = (text or "").strip().strip("<>\"'")
    if EL_ID_RE.match(t):
        return t, ""
    if not re.match(r"^(https?://)?([a-z0-9-]+\.)*elevenlabs\.io(/|\?|#|$)", t, re.I):
        return "", ""
    u = urlsplit(t if "://" in t else "https://" + t)
    q = parse_qs(u.query)
    owner = ""
    segs = [x for x in u.path.split("/") if x]
    for x in segs:
        if re.fullmatch(r"[0-9a-f]{64}", x):
            owner = x
    for k in ("voiceId", "voice_id", "voice", "id"):
        for val in q.get(k, []):
            if EL_ID_RE.match(val):
                return val, owner
    ids = [x for x in segs if EL_ID_RE.match(x)]
    return (ids[-1], owner) if ids else ("", owner)


PAGE = 12
_mine: list = [0.0, []]


def _my_voices(cfg: dict, fresh: bool = False) -> list[dict]:
    """GET /v1/voices (giọng trong tài khoản: tự tạo + đã thêm từ thư viện + có sẵn), nhớ 2 phút."""
    with _lock:
        if not fresh and _mine[1] and time.time() - _mine[0] < 120:
            return _mine[1]
    d = _get(cfg, "/v1/voices").json()
    vs = [_item(v, "mine") for v in (d.get("voices") or []) if isinstance(v, dict) and v.get("voice_id")]
    with _lock:
        _mine[0], _mine[1] = time.time(), vs
    return vs


def search(cfg: dict, q: str, source: str = "library", page: int = 0) -> dict:
    """Tìm giọng theo tên. source: "mine" (GET /v1/voices, lọc theo tên ở dytool) hoặc "library"
    (GET /v1/shared-voices?search=&page=&page_size= — giọng công khai, kể cả chưa thêm vào tài khoản).
    Trả {items, page, has_more, total}."""
    q = (q or "").strip()
    page = max(0, int(page or 0))
    if source == "mine":
        ql = q.lower()
        vs = [v for v in _my_voices(cfg) if not ql or ql in v["name"].lower() or ql == v["id"].lower()]
        return {"items": vs[page * PAGE:(page + 1) * PAGE], "page": page,
                "has_more": len(vs) > (page + 1) * PAGE, "total": len(vs)}
    params = {"page_size": PAGE, "page": page}
    if q:
        params["search"] = q
    d = _get(cfg, "/v1/shared-voices?" + urlencode(params)).json()
    vs = [_item(v, "library") for v in (d.get("voices") or []) if isinstance(v, dict) and v.get("voice_id")]
    return {"items": vs, "page": page, "has_more": bool(d.get("has_more")), "total": d.get("total_count")}


def find_id(cfg: dict, vid: str) -> dict:
    """Đối chiếu CHÍNH XÁC voice_id ở cả 2 nguồn. Trả {items, errors {nguồn: câu lỗi}}; lỗi 1 nguồn không chặn nguồn kia."""
    items, errors = [], {}
    try:
        items += [v for v in _my_voices(cfg) if v["id"] == vid]
    except ELError as e:
        errors["mine"] = str(e)
    try:
        lib = _library(cfg, vid)
        if lib and not any(x["id"] == vid for x in items):
            items.append(lib["item"])
    except ELError as e:
        errors["library"] = str(e)
    return {"items": items, "errors": errors}


def lookup(cfg: dict, vid: str, fresh: bool = False) -> dict:
    """Thông tin 1 Voice ID (nhớ 10 phút). Trả {id, name, category, is_owner, samples, usable, reason}."""
    with _lock:
        hit = _cache.get(vid)
    if hit and not fresh and time.time() - hit[0] < 600:
        return hit[1]
    try:
        d = _get(cfg, f"/v1/voices/{vid}").json()
    except NotFound as nf:
        try:
            info = _library(cfg, vid)   # không có trong tài khoản -> có phải giọng thư viện chia sẻ?
        except ELError:
            info = None
        if not info:
            raise NotFound(f"{nf} — cũng không có trong Voice Library công khai (giọng có thể ở chế độ riêng tư, "
                           "đã bị gỡ, hoặc thuộc tài khoản khác)") from nf
        with _lock:
            _cache[vid] = (time.time(), info)
        return info
    if not isinstance(d, dict) or d.get("voice_id") not in (None, vid):
        raise ELError("ElevenLabs trả về giọng khác ID đã hỏi — không dùng")
    cat = str(d.get("category") or "")
    owner = d.get("is_owner") is True
    samples = [s for s in (d.get("samples") or []) if isinstance(s, dict) and s.get("sample_id")]
    if owner and cat in OWN_KINDS and samples:
        usable, reason = True, f"Giọng nhân bản của chính tài khoản bạn — dùng {len(samples)} bản thu gốc bạn đã tải lên"
    elif owner and cat in OWN_KINDS:
        usable, reason = False, "Giọng của bạn nhưng ElevenLabs không trả bản thu gốc nào"
    elif cat == "premade":
        usable, reason = False, "Giọng có sẵn của ElevenLabs — chỉ được dùng trên ElevenLabs, không lấy mẫu sang model khác"
    elif cat == "generated":
        usable, reason = False, "Giọng thiết kế trên ElevenLabs — âm thanh do ElevenLabs tạo, không lấy làm mẫu cho model khác"
    else:
        usable, reason = False, ("Giọng thư viện / người khác chia sẻ — giấy phép chỉ cho dùng trên ElevenLabs, "
                                 "không lấy mẫu (kể cả preview) sang model khác")
    info = {"id": vid, "name": str(d.get("name") or vid), "category": cat or "?", "is_owner": owner,
            "samples": samples, "usable": usable, "reason": reason, "preview_url": _preview(d.get("preview_url"))}
    with _lock:
        _cache[vid] = (time.time(), info)
    return info


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _cut_point(p: Path, lo: float = 6.0, hi: float = 12.0) -> float:
    """Chỗ lặng gần nhất trong [lo, hi] giây để cắt mẫu không đứt giữa chữ (không có thì hi)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-t", str(hi + 2),
                        "-af", "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"], capture_output=True, text=True)
    best = 0.0
    for m in re.finditer(r"silence_start: ([0-9.]+)", r.stderr):
        t = float(m.group(1))
        if lo <= t <= hi:
            best = t
    return best + 0.15 if best else hi


def fetch_sample(cfg: dict, info: dict) -> tuple[bytes, str]:
    """Bản thu gốc (chỉ khi info['usable']) -> wav mono 24 kHz ≤ 12 giây cho OmniVoice. Trả (wav, tên file).
    Mẫu dài hơn làm card 4 GB tràn VRAM (đo: mẫu 22 s -> 7 GB, rơi sang CPU ~10 phút / câu) mà không giống hơn."""
    if not info.get("usable"):
        raise ELError(info.get("reason") or "Giọng này không có mẫu được phép dùng")
    # bản dài nhất đủ dùng: đoạn đầu của nó là đủ (OmniVoice cần 5–30 s)
    s = max(info["samples"], key=lambda x: x.get("size_bytes") or 0)
    raw = _get(cfg, f"/v1/voices/{info['id']}/samples/{s['sample_id']}/audio", timeout=60).content
    if not raw:
        raise ELError("Bản thu gốc trên ElevenLabs trống")
    return to_ref_wav(raw, info["id"])


def to_ref_wav(raw: bytes, name: str) -> tuple[bytes, str]:
    """Audio bất kỳ -> wav mono 24 kHz ≤ ~12 giây (cắt ở chỗ lặng), chuẩn hoá âm lượng — mẫu tham chiếu OmniVoice."""
    with tempfile.TemporaryDirectory() as td:
        src, wav = Path(td) / "src.bin", Path(td) / "ref.wav"
        src.write_bytes(raw)
        cut = _cut_point(src) if _dur(src) > 13 else 13
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{cut:.2f}", "-ac", "1",
                            "-ar", "24000", "-af", "loudnorm=I=-20:TP=-2", str(wav)], capture_output=True, text=True)
        if r.returncode or not wav.exists():
            raise ELError(f"Không đọc được audio mẫu (không phải file âm thanh?): {r.stderr[-200:]}")
        if _dur(wav) < 3:
            raise ELError("Audio mẫu quá ngắn (< 3 giây) — dùng bản thu dài hơn")
        return wav.read_bytes(), f"{name}.wav"


MAX_SAMPLE = 25 * 1024 * 1024


def eleven_hosted(url: str) -> bool:
    """Âm thanh ElevenLabs lưu (preview_url của giọng, bản đọc, mẫu trên máy chủ của họ): KHÔNG nhận làm mẫu OmniVoice —
    đó là âm thanh ElevenLabs tạo / phục vụ bằng giọng của người lồng tiếng, điều khoản chỉ cho dùng trên ElevenLabs."""
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    return ("elevenlabs" in host or "eleven-public" in u.path.lower() or "eleven-" in u.path.lower()[:16]
            or (host.endswith("googleapis.com") and "/voices/" in u.path and "eleven" in u.path.lower()))


def fetch_url(url: str) -> bytes:
    """Tải bản thu do chủ giọng cung cấp (URL http/https, ≤ 25 MB). Chặn link ElevenLabs (xem eleven_hosted), máy nội bộ."""
    import ipaddress
    url = (url or "").strip()
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ELError("URL mẫu phải bắt đầu bằng http:// hoặc https://")
    if eleven_hosted(url):
        raise ELError("Đây là âm thanh ElevenLabs lưu (bản nghe thử / bản đọc của giọng trên ElevenLabs) — chỉ được "
                      "dùng trên ElevenLabs, dytool không lấy làm mẫu cho OmniVoice. Dùng URL bản thu gốc do chủ giọng "
                      "cung cấp (Google Drive / Dropbox… link tải thẳng)")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            raise ELError("URL mẫu trỏ vào máy trong mạng nội bộ — không tải")
    except ValueError:
        if host == "localhost" or host.endswith(".local"):
            raise ELError("URL mẫu trỏ vào máy trong mạng nội bộ — không tải")
    try:
        with httpx.stream("GET", url, timeout=60, follow_redirects=True,
                          headers={"User-Agent": "Mozilla/5.0 dytool"}) as r:
            if eleven_hosted(str(r.url)):
                raise ELError("URL chuyển hướng sang âm thanh ElevenLabs lưu — không dùng làm mẫu cho OmniVoice")
            if r.status_code >= 400:
                raise ELError(f"Không tải được URL mẫu (GET → HTTP {r.status_code})")
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > MAX_SAMPLE:
                    raise ELError("File mẫu quá lớn (> 25 MB) — dùng đoạn 5–30 giây")
    except httpx.HTTPError as e:
        raise ELError(f"Không tải được URL mẫu: {e}") from e
    if not buf:
        raise ELError("URL mẫu trả về file trống")
    return bytes(buf)


# ---------------- Đăng nhập ElevenLabs -> tool tự tạo + lấy API key ----------------
# Người dùng TỰ đăng nhập trong cửa sổ trình duyệt (hồ sơ ShardX riêng `data/elevenlabs/browser.json`) — dytool không
# nhận / không lưu mật khẩu (như đăng nhập Douyin / Facebook). Đăng nhập xong: mở Developers › API Keys, bấm Create API
# Key, đặt tên "dytool <ngày>", bấm Create; key đầy đủ chỉ hiện 1 lần -> đọc từ phản hồi mạng của trang (hoặc chữ trong
# hộp vừa hiện). Giao diện ElevenLabs đổi mà tool không tự bấm được thì người dùng bấm Create API Key, tool vẫn tự lấy.
# Chạy bằng `dytool elevenlabs-login` (tiến trình riêng, như douyin-login); trạng thái ở data/elevenlabs_login.json.

SITE = "https://elevenlabs.io"
KEYS_URL = SITE + "/app/developers/api-keys"
SK_RE = re.compile(r"\bsk_[A-Za-z0-9]{32,128}\b")

# Chỉ đọc email của người đang đăng nhập — không đọc token. Firebase lưu phiên ở localStorage
# (`firebase:authUser:<apiKey>:[DEFAULT]` — ElevenLabs dùng cách này từ 2026-11, trước đây đăng nhập rồi vẫn "chờ đăng
# nhập") hoặc IndexedDB `firebaseLocalStorageDb` (cách cũ). Hỏi indexedDB.databases() trước: open() một CSDL chưa có
# sẽ tạo CSDL rỗng làm Firebase của trang lỗi. Còn CSDL `cache/user/<uid>` = đã đăng nhập (không biết email).
_USER_JS = """async () => {
  try {
    for (const k of Object.keys(localStorage)) {
      if (!k.startsWith('firebase:authUser:')) continue;
      try { const u = JSON.parse(localStorage.getItem(k)); if (u && u.uid) return {email: String(u.email || '')}; }
      catch (e) {}
    }
    const dbs = indexedDB.databases ? await indexedDB.databases() : [];
    const cached = dbs.some(d => String(d.name || '').startsWith('cache/user/')) ? {email: ''} : null;
    if (!dbs.some(d => d.name === 'firebaseLocalStorageDb')) return cached;
    return await new Promise(res => {
      const r = indexedDB.open('firebaseLocalStorageDb');
      r.onerror = () => res(null);
      r.onsuccess = () => { try {
        const db = r.result;
        if (!db.objectStoreNames.contains('firebaseLocalStorage')) { db.close(); return res(null); }
        const q = db.transaction('firebaseLocalStorage', 'readonly').objectStore('firebaseLocalStorage').getAll();
        q.onsuccess = () => {
          const u = (q.result || []).map(x => x && x.value).find(v => v && v.uid);
          db.close(); res(u ? {email: String(u.email || '')} : cached);
        };
        q.onerror = () => { db.close(); res(cached); };
      } catch (e) { res(cached); } };
    });
  } catch (e) { return null; }
}"""

_TEXT_JS = """() => {
  const a = [];
  document.querySelectorAll('input, textarea').forEach(e => a.push(e.value || ''));
  document.querySelectorAll('[role=dialog]').forEach(e => a.push(e.innerText || ''));
  return a.join('\\n');
}"""


def _live_page(ctx):
    pages = [p for p in ctx.pages if not p.is_closed()]
    if not pages:
        raise ELError("Cửa sổ ElevenLabs đã bị đóng trước khi lấy được key — bấm Đăng nhập ElevenLabs để thử lại")
    own = [p for p in pages if p.url.startswith(SITE)]
    return (own or pages)[-1]


def _pause(ctx, page, ms: int) -> None:
    """Chờ ms mili giây mà vẫn xử lý sự kiện Playwright (không time.sleep). Tab đang chờ bị đóng giữa chừng (đăng nhập
    Google mở / đóng cửa sổ phụ, trang tự thay tab) -> chờ trên tab khác còn mở; không còn tab nào thì thôi, vòng sau
    `_live_page` báo cửa sổ đã đóng. Trước (2026-11-30): TargetClosedError làm dừng cả lần đăng nhập."""
    for p in [page] + [x for x in ctx.pages if x is not page]:
        try:
            if not p.is_closed():
                p.wait_for_timeout(ms)
                return
        except Exception:
            continue
    time.sleep(min(ms, 1000) / 1000)


def _signed_in(page) -> dict | None:
    if not page.url.startswith(SITE + "/app") or "/sign-" in page.url:
        return None
    try:
        return page.evaluate(_USER_JS)
    except Exception:       # trang đang chuyển -> hỏi lại lần sau
        return None


def _key_from(resps: list, page) -> str:
    """Key mới tạo: đọc ô "API Key" (chỉ đọc) trong hộp ElevenLabs hiện ra TRƯỚC, rồi mới tới phản hồi tạo key.
    Trước (2026-11-30): đọc phản hồi trước -> gặp phản hồi dạng luồng thì r.text() chờ mãi, key hiện mà không lưu."""
    try:
        m = SK_RE.search(page.evaluate(_TEXT_JS) or "")
        if m:
            return m.group(0)
    except Exception:
        pass
    while resps:
        r = resps.pop(0)
        try:
            m = SK_RE.search(r.text())
        except Exception:   # phản hồi không còn nội dung (chuyển trang) / không phải chữ
            continue
        if m:
            return m.group(0)
    return ""


# Hộp Create API Key (ElevenLabs 2026-11): mặc định "Restrict Key", mọi quyền "No Access" -> bấm Create thì hỏi
# "No Permissions Selected" và key tạo ra không dùng được. dytool chỉ gọi /v1/voices… -> chọn đúng 1 quyền Voices: Read.
_VOICES_READ = ("xpath=.//*[normalize-space(text())='Voices']"
                "/ancestor::*[.//button[normalize-space()='Read']][1]//button[normalize-space()='Read']")


def _auto_create(page) -> bool:
    """Bấm Create API Key -> đặt tên -> quyền Voices: Read -> Create Key. Trả True nếu đã bấm được nút Create cuối."""
    try:
        btn = page.get_by_role("button", name=re.compile(r"create\s+(an\s+)?(api\s+)?key", re.I)).first
        btn.wait_for(state="visible", timeout=25_000)
        btn.click()
        dlg = page.get_by_role("dialog").filter(has_text=re.compile(r"create\s+api\s+key", re.I)).last
        dlg.wait_for(state="visible", timeout=10_000)
        box = dlg.get_by_role("textbox").first
        if box.count():
            box.fill(f"dytool {time.strftime('%d-%m-%Y %H:%M')}")
        read = dlg.locator(_VOICES_READ).first
        if read.count():
            read.scroll_into_view_if_needed(timeout=5_000)
            read.click(timeout=5_000)       # bấm chuột thật: nút của ElevenLabs không nhận .click() bằng JS
            page.wait_for_timeout(400)
        dlg.get_by_role("button", name=re.compile(r"^\s*create", re.I)).last.click(timeout=10_000)
        page.wait_for_timeout(1200)
        warn = page.get_by_role("dialog").filter(has_text=re.compile(r"no permissions selected", re.I))
        if warn.count() and warn.last.is_visible():
            # vẫn chưa chọn được quyền -> không tạo key vô dụng, để người dùng tự chọn Voices: Read
            warn.last.get_by_role("button", name=re.compile(r"^\s*cancel", re.I)).click(timeout=5_000)
            print("ElevenLabs báo key chưa có quyền — chọn Voices: Read trong hộp rồi bấm Create Key", flush=True)
            return False
        print("Đã bấm Create API Key", flush=True)
        return True
    except Exception as e:
        print(f"Không tự tạo được key ({type(e).__name__}: {str(e)[:150]}) — chờ bạn bấm Create API Key", flush=True)
        return False


def browser_login(data_dir: Path, cfg: dict, timeout_min: int = 10) -> str:
    """Mở cửa sổ ElevenLabs để người dùng tự đăng nhập, rồi tạo + lưu API key. Trả câu kết quả; lỗi -> ELError."""
    from playwright.sync_api import sync_playwright

    from . import browsers
    from . import loginstate as ls
    st = data_dir / "elevenlabs_login.json"
    steps = ls.EL_STEPS

    def fail(msg: str):
        ls.fail(st, msg)
        raise ELError(msg)

    ls.write(st, steps, steps[0])
    with sync_playwright() as pw:
        try:
            ctx = browsers.attach(pw, data_dir / "elevenlabs", headless=False)
        except browsers.BrowserError as e:
            fail(str(e))
        resps: list = []

        def on_resp(r):     # key đầy đủ có trong phản hồi lúc tạo -> giữ phản hồi tạo key (JSON), đọc ở vòng chờ.
            try:            # chỉ POST có "key" trong địa chỉ: phản hồi khác có thể là luồng, r.text() chờ mãi
                if ("elevenlabs.io" in r.url and r.request.method == "POST" and "key" in r.url.lower()
                        and "json" in (r.headers.get("content-type") or "")):
                    resps.append(r)
                    del resps[:-40]
            except Exception:
                pass

        try:
            ctx.on("response", on_resp)
            # cửa sổ còn mở từ lần trước và đang hiện key vừa tạo (hộp "API Key", chỉ hiện 1 lần) -> lưu luôn, KHÔNG tải
            # lại trang (tải lại = hộp đóng, key mất, phải tạo key khác)
            shown, page = "", None
            for p in ctx.pages:
                if not p.is_closed() and p.url.startswith(SITE):
                    shown = _key_from([], p)
                    if shown:
                        page = p
                        break
            page = page or (ctx.pages[0] if ctx.pages else ctx.new_page())
            deadline = time.time() + timeout_min * 60
            user = (_signed_in(page) or {}) if shown else None
            if not shown:
                ls.write(st, steps, "Tải elevenlabs.io", wait_sec=90)
                try:    # chưa đăng nhập -> ElevenLabs tự chuyển sang trang đăng nhập
                    page.goto(KEYS_URL, wait_until="domcontentloaded", timeout=90_000)
                except Exception as e:
                    print(f"Trang ElevenLabs tải chậm ({type(e).__name__}) — cứ đăng nhập trong cửa sổ đang mở", flush=True)
                deadline = time.time() + timeout_min * 60
                ls.write(st, steps, "Chờ bạn đăng nhập ElevenLabs", wait_sec=timeout_min * 60)
                print("Hãy đăng nhập ElevenLabs trong cửa sổ vừa mở...", flush=True)
            while user is None and time.time() < deadline:
                try:
                    page = _live_page(ctx)
                except ELError as e:
                    fail(str(e))
                user = _signed_in(page)
                if user is not None:
                    break
                _pause(ctx, page, 2000)         # không time.sleep: chặn xử lý sự kiện của Playwright
            if user is None:
                fail(f"Hết {timeout_min} phút chờ mà chưa đăng nhập ElevenLabs — bấm Đăng nhập ElevenLabs để thử lại")

            ls.write(st, steps, "Tạo API key", wait_sec=max(60, int(deadline - time.time())))
            tries, last_nav, key = 0, 0.0, shown
            while not key and time.time() < deadline:
                try:
                    page = _live_page(ctx)
                except ELError as e:
                    fail(str(e))
                key = _key_from(resps, page)
                if key:
                    break
                url = page.url
                if "/developers/api-keys" in url or "/settings/api-keys" in url:
                    if tries < 2:
                        tries += 1
                        _auto_create(page)
                elif "onboarding" not in url and time.time() - last_nav > 20:
                    last_nav = time.time()      # đang ở trang khác (trang chủ sau đăng nhập) -> sang trang API Keys
                    try:
                        page.goto(KEYS_URL, wait_until="domcontentloaded", timeout=60_000)
                    except Exception:
                        pass
                _pause(ctx, page, 1500)
            if not key:
                fail("Hết giờ mà chưa lấy được API key — bấm Đăng nhập ElevenLabs để thử lại, "
                     "hoặc tự tạo key ở Developers › API Keys rồi dán vào ô")

            ls.write(st, steps, "Lưu key")
            email = str((user or {}).get("email") or "")
            set_key(key, account=email)
            who = f" của {email}" if email else ""
            try:
                msg = f"Đã lấy và lưu API key{who}. " + check_key(cfg)
            except ELError as e:
                msg = (f"Đã lưu API key{who}, nhưng thử key lỗi: {e}. Trên ElevenLabs › Developers › API Keys, "
                       "sửa key “dytool…” cho quyền Voices: Read rồi bấm Thử key")
                ls.write(st, steps, "Lưu key", state="error", msg=msg)
                return msg
            ls.write(st, steps, "Lưu key", state="done", msg=msg)
            return msg
        finally:
            try:
                ctx.close()
            except Exception:
                pass
