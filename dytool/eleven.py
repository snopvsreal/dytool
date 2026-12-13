"""ElevenLabs — chỉ NGHE và LƯU bản nghe thử (preview) trong trang Giọng nói (người dùng 2026-12-05).

Không gọi API tạo giọng đọc (TTS), không gửi văn bản, không nối với OmniVoice / nhân bản giọng.

Được tải hay chỉ được nghe — theo điều khoản ElevenLabs (Terms of Use non-EEA cập nhật 09/10/2026 + Voice Library
Addendum https://elevenlabs.io/vla cập nhật 06/03/2026, đọc 2026-12-05):
- Giọng CỦA CHÍNH tài khoản (category cloned / professional, do tài khoản tạo): mục 4(c) "you retain all rights in and
  to your Input" (bản ghi giọng của bạn) và Output -> nút Tải MP3 / WAV (preview + bản ghi mẫu đã tải lên).
- Giọng thư viện cộng đồng (shared), giọng có sẵn (premade), giọng thiết kế (generated): điều khoản không cho phép tải
  preview ở chỗ nào; mục 5(b) cấm dùng "other than as specifically authorized" -> CHỈ nghe thử, máy chủ chặn tải.
API key: data/elevenlabs.json (data/ không lên git, không phục vụ tĩnh) hoặc biến môi trường ELEVENLABS_API_KEY.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / "data" / "elevenlabs.json"
API = "https://api.elevenlabs.io"
KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{20,128}$")
ID_RE = re.compile(r"^[A-Za-z0-9]{8,40}$")
OWN_KINDS = ("cloned", "professional")
# preview_url của ElevenLabs nằm trên Google Cloud Storage / CDN của họ — chỉ tải từ các máy này (chống SSRF)
PREVIEW_HOSTS = ("storage.googleapis.com", "elevenlabs.io", "api.elevenlabs.io", "cdn.elevenlabs.io")
MAX_AUDIO = 20 * 1024 * 1024

_voices: dict[str, dict] = {}            # voice_id -> giọng (lần liệt kê / tìm gần nhất)
_audio: dict[str, tuple[float, bytes, str]] = {}   # khoá -> (lúc lấy, dữ liệu, loại) — tối đa 24 bản
_lock = threading.Lock()


class ELError(Exception):
    pass


def saved_key() -> str:
    try:
        return str(json.loads(KEY_FILE.read_text(encoding="utf-8-sig")).get("api_key") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def api_key() -> str:
    return saved_key() or os.environ.get("ELEVENLABS_API_KEY", "").strip()


def saved_account() -> str:
    try:
        return str(json.loads(KEY_FILE.read_text(encoding="utf-8-sig")).get("account") or "")[:120]
    except (OSError, ValueError, AttributeError):
        return ""


def set_key(key: str, account: str = "") -> None:
    key = (key or "").strip()
    if key and not KEY_RE.match(key):
        raise ELError("API key không đúng dạng — chép lại nguyên key ở ElevenLabs › Developers › API Keys (thường bắt đầu bằng sk_)")
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if key:
        KEY_FILE.write_text(json.dumps({"api_key": key, "account": account[:120]}), encoding="utf-8")
    else:
        KEY_FILE.unlink(missing_ok=True)
    with _lock:
        _voices.clear()
        _audio.clear()


def check_key() -> str:
    """Thử key bằng đúng lệnh tab ElevenLabs dùng (liệt kê giọng) — lỗi -> ELError."""
    n = len(_get("/v1/voices").json().get("voices") or [])
    return f"Key dùng được — tài khoản có {n} giọng."


def masked(key: str) -> str:
    return (key[:3] + "…" + key[-4:]) if len(key) > 10 else "…"


def _get(path: str, params: dict | None = None) -> httpx.Response:
    key = api_key()
    if not key:
        raise ELError("Chưa có API key ElevenLabs")
    try:
        r = httpx.get(API + path, params=params, headers={"xi-api-key": key}, timeout=20)
    except httpx.HTTPError as e:
        raise ELError(f"Không kết nối được ElevenLabs ({type(e).__name__}) — kiểm tra mạng rồi thử lại")
    if r.status_code == 401:
        msg = ""
        try:
            msg = (r.json().get("detail") or {}).get("status", "")
        except (ValueError, AttributeError):
            pass
        if msg == "missing_permissions":
            raise ELError("Key thiếu quyền đọc giọng — tạo key có quyền Voices: Read")
        raise ELError("API key sai hoặc đã hết hạn")
    if r.status_code == 429:
        raise ELError("ElevenLabs đang giới hạn lượt gọi — đợi 1 lúc rồi thử lại")
    if r.status_code >= 400:
        raise ELError(f"ElevenLabs trả lỗi {r.status_code}")
    return r


def _norm(v: dict, shared: bool) -> dict:
    cat = str(v.get("category") or "")
    # giọng thư viện đã "Add to my voices" cũng mang category professional / cloned -> phải xem chủ sở hữu:
    # is_owner của API; thiếu trường đó thì coi là của người khác nếu sharing trỏ về giọng gốc / chủ khác
    sh = v.get("sharing") or {}
    orig = str(sh.get("original_voice_id") or "")
    foreign = bool(orig and orig != v.get("voice_id")) or bool(v.get("public_owner_id"))
    owner = v.get("is_owner")
    own = (not shared) and cat in OWN_KINDS and (owner is True or (owner is None and not foreign))
    labels = v.get("labels") or {}
    if shared:
        labels = {k: v.get(k) for k in ("gender", "age", "accent", "language", "use_case") if v.get(k)}
    samples = [s.get("sample_id") for s in (v.get("samples") or []) if s.get("sample_id")] if own else []
    return {"id": str(v.get("voice_id") or ""), "name": str(v.get("name") or "Không tên")[:100], "category": cat,
            "shared": shared, "own": own, "downloadable": own,
            "preview_url": str(v.get("preview_url") or ""), "samples": samples[:10],
            "labels": ", ".join(str(x) for x in labels.values() if x)[:120],
            "tags": [(str(x).upper() if k == "language" else str(x).replace("_", " "))[:30] for k, x in labels.items() if x and k != "descriptive"][:5],
            "gender": str(labels.get("gender") or "").lower(),
            # cột kiểu Voice Library: ngôn ngữ + giọng vùng (+ số ngôn ngữ đã xác minh), số người dùng, mục đích
            "lang": str(v.get("language") or labels.get("language") or "").lower()[:10],
            "accent": str(v.get("accent") or labels.get("accent") or "").lower()[:40],
            "uc": str(v.get("use_case") or labels.get("use_case") or "").lower()[:40],
            "age": str(v.get("age") or labels.get("age") or "").lower()[:20],
            "users": int(v.get("cloned_by_count") or 0) if str(v.get("cloned_by_count") or "0").isdigit() else 0,
            "more_langs": max(0, len(v.get("verified_languages") or []) - 1),
            "created": int(v.get("created_at_unix") or v.get("date_unix") or 0) if str(v.get("created_at_unix") or v.get("date_unix") or "0").isdigit() else 0,
            "desc": str(v.get("description") or labels.get("descriptive") or "")[:200]}


def _remember(rows: list[dict]) -> list[dict]:
    with _lock:
        for v in rows:
            if v["id"]:
                _voices[v["id"]] = v
    return rows


def my_voices(q: str = "") -> list[dict]:
    """Giọng trong tài khoản (của tôi + có sẵn + đã thêm từ thư viện)."""
    rows = [_norm(v, False) for v in (_get("/v1/voices").json().get("voices") or [])]
    q = q.strip().lower()
    if q:
        rows = [v for v in rows if q in v["name"].lower() or q in v["labels"].lower()]
    rows.sort(key=lambda v: (not v["own"], v["name"].lower()))
    return _remember(rows)


_public: dict = {}


def default_voices(q: str = "") -> list[dict]:
    """Giọng mặc định của ElevenLabs khi CHƯA đăng nhập: GET /v1/voices không kèm key trả ~21 giọng có sẵn (premade,
    có preview). Chỉ nghe — không tải, không Dùng làm mẫu (own False). Nhớ 1 giờ."""
    with _lock:
        hit = _public.get("v")
    if not hit or time.time() - hit[0] > 3600:
        try:
            r = httpx.get(API + "/v1/voices", timeout=20)
        except httpx.HTTPError as e:
            raise ELError(f"Không kết nối được ElevenLabs ({type(e).__name__}) — kiểm tra mạng rồi thử lại")
        if r.status_code >= 400:
            raise ELError(f"ElevenLabs trả lỗi {r.status_code}")
        rows = []
        for v in r.json().get("voices") or []:
            x = _norm(v, False)
            x.update(own=False, downloadable=False, samples=[])
            rows.append(x)
        hit = (time.time(), rows)
        with _lock:
            _public["v"] = hit
    rows = list(hit[1])
    q = q.strip().lower()
    if q:
        rows = [v for v in rows if q in v["name"].lower() or q in v["labels"].lower() or q in v["desc"].lower()]
    rows.sort(key=lambda v: v["name"].lower())
    return _remember(rows)


SORTS = ("trending", "usage_character_count_1y", "cloned_by_count", "created_date")
USE_CASES = ("conversational", "narrative_story", "characters_animation", "social_media", "informative_educational",
             "advertisement", "entertainment_tv")
LANGS = ("vi", "en", "zh", "ja", "ko", "th", "id", "es", "fr", "de", "pt", "ru", "hi", "ar", "it")


def shared_voices(q: str = "", page: int = 0, size: int = 30, sort: str = "", lang: str = "", gender: str = "",
                  age: str = "", uc: str = "") -> tuple[list[dict], bool, int]:
    """Thư viện cộng đồng (GET /v1/shared-voices) — chỉ nghe thử. Lọc / sắp xếp như trang Voice Library.
    Trả (giọng, còn trang sau, tổng số)."""
    params: dict = {"page_size": size, "page": max(0, page)}
    if q.strip():
        params["search"] = q.strip()[:100]
    if sort in SORTS:
        params["sort"] = sort
    if lang in LANGS:
        params["language"] = lang
    if gender in ("male", "female", "neutral"):
        params["gender"] = gender
    if age in ("young", "middle_aged", "old"):
        params["age"] = age
    if uc in USE_CASES:
        params["use_cases"] = uc
    d = _get("/v1/shared-voices", params).json()
    total = d.get("total_count")
    return (_remember([_norm(v, True) for v in (d.get("voices") or [])]), bool(d.get("has_more")),
            int(total) if isinstance(total, int) else -1)


def voice(vid: str) -> dict | None:
    with _lock:
        return _voices.get(vid)


def confirm_own(vid: str) -> dict:
    """Trước khi cho tải: hỏi lại ElevenLabs đúng giọng này (không tin danh sách cũ / dữ liệu trình duyệt gửi)."""
    if not ID_RE.match(vid or ""):
        raise ELError("Mã giọng không hợp lệ")
    NOT_OWN = ("Chỉ nghe được giọng này: dytool chỉ cho tải bản nghe thử của giọng do chính tài khoản bạn tạo "
               "(nhân bản / professional).")
    try:
        v = _norm(_get(f"/v1/voices/{vid}").json(), False)
    except ELError as e:
        if "400" in str(e) or "404" in str(e):      # voice_not_found: giọng thư viện không nằm trong tài khoản
            raise ELError(NOT_OWN)
        raise
    _remember([v])
    if not v["downloadable"]:
        raise ELError(NOT_OWN)
    return v


def shared_preview(vid: str) -> tuple[bytes, dict]:
    """Lưu preview giọng Thư viện cộng đồng theo thao tác của người dùng (người dùng 2026-12-05). Xác định giọng qua kết
    quả /v1/shared-voices khớp ĐÚNG voice_id (giọng chưa có trong My Voices là bình thường — không hỏi /v1/voices),
    lấy preview_url mới nhất API trả cho giọng đó. 1 giọng / lần bấm, không tải hàng loạt."""
    if not ID_RE.match(vid or ""):
        raise ELError("Mã giọng không hợp lệ")
    known = voice(vid)
    if not known or not known["shared"]:
        raise ELError("Không thấy giọng này trong kết quả Thư viện cộng đồng — tìm lại rồi thử")
    found = None
    for q in (known["name"], known["name"].split(" - ")[0]):
        d = _get("/v1/shared-voices", {"search": q[:100], "page_size": 100}).json()
        found = next((x for x in (d.get("voices") or []) if x.get("voice_id") == vid), None)
        if found:
            break
    if not found:
        raise ELError("Thư viện cộng đồng không còn trả giọng này — tìm lại rồi thử")
    v = _norm(found, True)
    _remember([v])
    if not v["preview_url"]:
        raise ELError("Giọng này chưa có bản nghe thử")
    return preview(vid)[0], v


def own_reference(vid: str) -> tuple[bytes, dict]:
    """Nút "Dùng làm mẫu" (người dùng 2026-12-06): âm thanh của ĐÚNG giọng vid làm giọng mẫu OmniVoice — CHỈ giọng do
    chính tài khoản tạo (confirm_own hỏi lại ElevenLabs). Dùng lại bản nghe thử đã nhớ (preview); giọng chưa có bản nghe
    thử thì lấy bản ghi mẫu đầu tiên người dùng tự tải lên. Không bao giờ dùng giọng thư viện / có sẵn."""
    v = confirm_own(vid)
    if v["preview_url"]:
        return preview(vid)[0], v
    if v["samples"]:
        return sample(vid, v["samples"][0]), v
    raise ELError("Giọng này chưa có bản nghe thử hay bản ghi mẫu nào")


def _fetch_url(url: str) -> tuple[bytes, str]:
    u = urlsplit(url)
    if u.scheme != "https" or not any(u.hostname == h or (u.hostname or "").endswith("." + h) for h in PREVIEW_HOSTS):
        raise ELError("Link bản nghe thử không phải của ElevenLabs")
    try:
        with httpx.stream("GET", url, timeout=30, follow_redirects=False) as r:
            if r.status_code >= 400:
                raise ELError(f"Không lấy được bản nghe thử (lỗi {r.status_code})")
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > MAX_AUDIO:
                    raise ELError("Bản nghe thử quá lớn")
            return bytes(buf), r.headers.get("content-type", "")
    except httpx.HTTPError as e:
        raise ELError(f"Không tải được bản nghe thử ({type(e).__name__}) — kiểm tra mạng rồi thử lại")


def preview(vid: str, url: str = "") -> tuple[bytes, str]:
    """Bản nghe thử của 1 giọng — đúng preview_url mà trình phát dùng. Nhớ 24 bản gần nhất (bấm nghe rồi tải không
    lấy lại). url = preview_url trang gửi kèm, CHỈ để NGHE khi máy chủ không còn nhớ giọng (dytool vừa khởi động lại,
    trang vẫn hiện danh sách cũ — người dùng 2026-12-12 "không phát được nghe thử"); _fetch_url chỉ nhận máy ElevenLabs."""
    v = voice(vid)
    if not v and url:
        v = {"preview_url": url}
    if not v:
        raise ELError("Không thấy giọng này — tải lại danh sách")
    if not v["preview_url"]:
        raise ELError("Giọng này chưa có bản nghe thử")
    key = "p:" + vid
    with _lock:
        hit = _audio.get(key)
    if hit and time.time() - hit[0] < 1800:
        return hit[1], hit[2]
    data, ctype = _fetch_url(v["preview_url"])
    with _lock:
        _audio[key] = (time.time(), data, ctype)
        while len(_audio) > 24:
            _audio.pop(min(_audio, key=lambda k: _audio[k][0]))
    return data, ctype


def sample(vid: str, sid: str) -> bytes:
    """Bản ghi mẫu người dùng tự tải lên cho giọng của chính họ (GET /v1/voices/{id}/samples/{sid}/audio)."""
    if not ID_RE.match(sid or ""):
        raise ELError("Mã bản ghi không hợp lệ")
    r = _get(f"/v1/voices/{vid}/samples/{sid}/audio")
    if len(r.content) > MAX_AUDIO * 3:
        raise ELError("Bản ghi quá lớn")
    return r.content


def is_mp3(b: bytes) -> bool:
    return b[:3] == b"ID3" or (len(b) > 1 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)


def safe_name(name: str) -> str:
    """Tên giọng -> tên file hợp lệ trên Windows."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name or "")
    n = " ".join(n.split()).strip(" .")[:80] or "ElevenLabs"
    if n.upper() in {"CON", "PRN", "AUX", "NUL", *{f"COM{i}" for i in range(10)}, *{f"LPT{i}" for i in range(10)}}:
        n += "_"
    return n


def convert(data: bytes, fmt: str, work: Path) -> bytes:
    """Đổi định dạng thật bằng FFmpeg (không chỉ đổi đuôi): mp3 -> giữ nguyên nếu nguồn đã là MP3;
    wav -> PCM 16 bit. Lỗi -> ELError, file tạm luôn bị xoá."""
    import subprocess
    import tempfile
    if fmt == "mp3" and is_mp3(data):
        return data
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        src, dst = Path(tmp) / "src.bin", Path(tmp) / f"out.{fmt}"
        src.write_bytes(data)
        codec = ["-c:a", "pcm_s16le"] if fmt == "wav" else ["-c:a", "libmp3lame", "-b:a", "192k"]
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", *codec, str(dst)],
                           capture_output=True)
        if r.returncode or not dst.is_file() or dst.stat().st_size < 100:
            raise ELError("Không chuyển được định dạng âm thanh")
        return dst.read_bytes()


# ---------------- Đăng nhập ElevenLabs -> tool tự tạo + lấy API key ----------------
# Người dùng TỰ đăng nhập trong cửa sổ trình duyệt (hồ sơ no1tdBrowser riêng `data/elevenlabs/browser.json`) — dytool không
# nhận / không lưu mật khẩu (như đăng nhập Douyin / Facebook). Đăng nhập xong: mở Developers › API Keys, bấm Create API
# Key, đặt tên "dytool <ngày>", bấm Create; key đầy đủ chỉ hiện 1 lần -> đọc từ phản hồi mạng của trang (hoặc chữ trong
# hộp vừa hiện). Giao diện ElevenLabs đổi mà tool không tự bấm được thì người dùng bấm Create API Key, tool vẫn tự lấy.
# Chạy bằng `dytool elevenlabs-login` (tiến trình riêng, như douyin-login); trạng thái ở data/elevenlabs_login.json.
# Lấy lại 2026-12-05 (người dùng: "lấy lại tính năng login để tự động lấy key") từ commit efa56b9^ — key chỉ dùng cho
# tab nghe / lưu bản nghe thử (quyền Voices: Read).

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


def browser_login(data_dir: Path, timeout_min: int = 10) -> str:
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
                msg = f"Đã lấy và lưu API key{who}. " + check_key()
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
