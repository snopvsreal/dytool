"""Trình duyệt của dytool (tên hiển thị: no1tdBrowser) = nhân ShardX của ShardBrowser, chạy NHÚNG qua SDK Python chính thức `shardx`
(github.com/ProxyShard/ShardBrowser/tree/main/sdks/python, MIT). Không cần cài / mở app ShardBrowser nữa.

- Nhân trình duyệt + thư viện dấu vân tay: SDK tự tải từ CDN của ShardBrowser về data/no1tdbrowser (lần đầu ~200 MB, sau
  đó tự cập nhật). Đặt ở C:\\dytool\\data chứ không phải AppData: máy người dùng chặn chạy exe trong AppData.
- Mỗi tài khoản Facebook / TikTok (và đăng nhập Douyin) có 1 hồ sơ riêng: data/no1tdbrowser/profiles/<id>/ (dấu vân tay
  cố định + cookie). dytool chỉ gọi SDK (create_profile / launch), không tự viết logic giả dấu vân tay.
- Mở hồ sơ: SDK chạy nhân với cổng CDP -> Playwright connect_over_cdp. Hồ sơ đang mở sẵn (cửa sổ đăng nhập chưa
  đóng) -> nối vào phiên đó, không mở lần 2.

Hồ sơ của tài khoản: data/accounts/<id>/browser.json   {"engine": "sdk", "profile_id": "...", "profile_name": "..."}
Hồ sơ cho đăng nhập Douyin: data/browser.json
(browser.json kiểu cũ — hồ sơ của app ShardBrowser, không có "engine" — coi như chưa có: bấm Đăng nhập tạo hồ sơ mới.)
"""

import contextlib
import json
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = "browser.json"
ENGINE = "sdk"
ENGINE_NAME = "no1tdBrowser"      # chữ shardx / ShardX còn lại trong code = tên thật của SDK và file nó tải


def _data_dir() -> Path:
    """data/no1tdbrowser. Bản trước để ở data/shardx -> đổi tên cả thư mục 1 lần (giữ hồ sơ, đăng nhập, proxy). Đang có
    trình duyệt mở trong đó thì Windows không cho đổi -> dùng tạm chỗ cũ, lần mở app sau đổi tiếp."""
    new, old = ROOT / "data" / "no1tdbrowser", ROOT / "data" / "shardx"
    if not new.exists() and old.is_dir():
        try:
            old.rename(new)
        except OSError:
            if not new.exists():          # tiến trình khác vừa đổi xong thì new đã có
                return old
    return new


SDK_DIR = _data_dir()
PROFILES_DIR = SDK_DIR / "profiles"
META = "dytool.json"          # tên hồ sơ do dytool đặt, nằm cạnh profile.json của SDK


class BrowserError(RuntimeError):
    pass


_sdk = None
_sdk_lock = threading.Lock()


_stdout_fixed = False


@contextlib.contextmanager
def _quiet():
    """SDK in tiến trình ra stdout (có ký tự '→'): stdout ghi file log theo bảng mã cp1252 -> UnicodeEncodeError.
    Chuyển stdout / stderr sang UTF-8 (ký tự lạ thì thay thế) 1 lần. KHÔNG dùng contextlib.redirect_stdout: nó đổi
    sys.stdout của CẢ tiến trình (không theo luồng) -> luồng tải nhân chạy nền nuốt mất log của luồng khác, 2 lần gọi
    chồng nhau có thể để stdout kẹt ở bộ nhớ. pythonw: stdout = None -> print không làm gì, không lỗi."""
    global _stdout_fixed
    if not _stdout_fixed:
        import sys
        for s in (sys.stdout, sys.stderr):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
        _stdout_fixed = True
    yield


def sdk():
    global _sdk
    with _sdk_lock:
        if _sdk is None:
            try:
                from shardx import ShardX
            except ImportError as e:
                raise BrowserError(f"Thiếu thư viện {ENGINE_NAME} — bấm Cài lại thư viện ở trang Cài đặt ({e})") from e
            _sdk = ShardX(cache_dir=str(SDK_DIR), profiles_dir=str(PROFILES_DIR))
            _use_mirror(_sdk.runtime)
        return _sdk


# ---------------- nguồn tải nhân: bản sao trên GitHub của mình ----------------
# SDK mặc định tải runtime.json từ GitHub ProxyShard + file zip từ kho R2 của họ, không kiểm tra mã băm. dytool thay
# 3 chỗ tải (_fetch_manifest / _download / _install_fingerprints) để lấy từ bản phát hành (TAG_PREFIXES) của
# MIRROR_REPO (GitHub Actions trong kho đó tự tạo khi ShardBrowser ra nhân mới), BẮT BUỘC khớp SHA256 GitHub công bố (asset.digest). Phần giải nén,
# thay nhân an toàn, ghi phiên bản vẫn là của SDK. runtime.json chép nguyên -> nhân đã có trên máy không tải lại.
MIRROR_REPO = "snopvsreal/no1tdBrowser-engine"
TAG_PREFIXES = ("no1tdbrowser-", "shardx-")       # tag bản phát hành: kiểu mới, kiểu cũ


def asset_name(assets: dict, key: str) -> str:
    """Tên file trong bản phát hành cho file `key` của SDK: kho đặt "no1tdBrowser-Windows.zip", bản phát hành cũ giữ
    "ShardX-Windows.zip"."""
    new = key.replace("ShardX-", f"{ENGINE_NAME}-", 1)
    return new if new in assets else key


def latest_release(rels: list) -> tuple[dict, str] | None:
    """(bản phát hành nhân mới nhất, phiên bản lấy từ tag) trong danh sách GitHub trả về."""
    found = [(x, str(x.get("tag_name", ""))[len(p):]) for x in rels for p in TAG_PREFIXES
             if str(x.get("tag_name", "")).startswith(p) and not x.get("draft")]
    return max(found, key=lambda t: t[0].get("published_at") or "") if found else None


def _mirror_assets() -> dict:
    """{tên file: asset} của bản phát hành nhân mới nhất trong MIRROR_REPO."""
    import httpx
    r = httpx.get(f"https://api.github.com/repos/{MIRROR_REPO}/releases?per_page=30", follow_redirects=True,
                  headers={"Accept": "application/vnd.github+json"}, timeout=httpx.Timeout(20, connect=10))
    r.raise_for_status()
    hit = latest_release(r.json())
    if not hit:
        raise BrowserError(f"Chưa có bản sao nhân trình duyệt nào trên github.com/{MIRROR_REPO}")
    return {a["name"]: a for a in hit[0].get("assets", [])}


def _fetch_verified(asset: dict, dest: Path) -> Path:
    """Tải 1 file của bản phát hành, so SHA256 với asset.digest. Không có mã / không khớp -> xoá, báo lỗi."""
    import hashlib
    import os
    import httpx
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise BrowserError(f"{asset.get('name')}: GitHub không công bố mã SHA256 — không dùng")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    try:
        with httpx.stream("GET", asset["browser_download_url"], follow_redirects=True,
                          timeout=httpx.Timeout(60, connect=15)) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
                    h.update(chunk)
        if h.hexdigest() != digest[7:].lower():
            raise BrowserError(f"{asset.get('name')}: mã SHA256 không khớp — file bị hỏng hoặc bị thay, không dùng")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def _use_mirror(rt) -> None:
    import shutil
    import zipfile
    state: dict = {}

    def assets() -> dict:
        if "assets" not in state:
            state["assets"] = _mirror_assets()
        return state["assets"]

    def fetch_manifest() -> dict:
        # lỗi (mất mạng, GitHub giới hạn lượt hỏi) -> {} như SDK: giữ nhân đang có, không tải lại
        try:
            a = assets().get("runtime.json")
            if not a:
                return {}
            p = _fetch_verified(a, rt.root / ".mirror-runtime.json")
            state["manifest"] = json.loads(p.read_text("utf-8"))
            p.unlink(missing_ok=True)
            return state["manifest"]
        except Exception as e:
            print(f"Không đọc được danh sách phiên bản nhân trên GitHub: {e}", flush=True)
            return {}

    def download(arch, dest: Path, unpacks: bool = False):
        a = assets().get(asset_name(assets(), arch.key))
        if not a:
            raise BrowserError(f"Bản sao trên github.com/{MIRROR_REPO} thiếu {arch.key}")
        tmp = _fetch_verified(a, dest / f".{arch.key}.tmp")
        etag = ((state.get("manifest") or {}).get("archives") or {}).get(arch.key, "")
        return tmp, etag

    def install_fingerprints() -> None:
        # như Runtime._install_fingerprints của SDK, chỉ khác nguồn tải
        from shardx.runtime import FINGERPRINTS_ARCHIVE, FINGERPRINTS_TOP_DIR, RETIRED_TEMPLATES
        a = assets().get(asset_name(assets(), FINGERPRINTS_ARCHIVE.key))
        if not a:
            raise BrowserError(f"Bản sao trên github.com/{MIRROR_REPO} thiếu {FINGERPRINTS_ARCHIVE.key}")
        staging = rt.fingerprints_dir / ".staging"
        shutil.rmtree(staging, ignore_errors=True)
        tmp = _fetch_verified(a, staging / "bundle.zip")
        with zipfile.ZipFile(tmp) as z:
            z.extractall(staging)
        src = staging / FINGERPRINTS_TOP_DIR
        for p in (src if src.exists() else staging).iterdir():
            if p.suffix == ".json":
                shutil.copy(p, rt.fingerprints_dir / p.name)
        for old in RETIRED_TEMPLATES:
            (rt.fingerprints_dir / f"{old}.json").unlink(missing_ok=True)
        shutil.rmtree(staging, ignore_errors=True)

    rt._fetch_manifest = fetch_manifest
    rt._download = download
    rt._install_fingerprints = install_fingerprints
    sdk_install = rt.install

    def install(force: bool = False) -> None:      # SDK cũng gọi hàm này mỗi lần mở hồ sơ
        sdk_install(force)
        _brand(rt.binary_path.parent)
    rt.install = install


_brand_lock = threading.Lock()
_brand_retry = 0.0


def _brand(tree: Path) -> None:
    """Đặt tên no1tdBrowser cho nhân vừa cài (engine_brand.py). Không đặt được (nhân đang chạy) thì vẫn dùng bình
    thường, 10 phút sau thử lại."""
    global _brand_retry
    from . import engine_brand
    with _brand_lock:
        if engine_brand.done(tree) or time.time() < _brand_retry:
            return
        try:
            engine_brand.apply(tree)
        except Exception as e:
            _brand_retry = time.time() + 600
            print(f"Chưa đặt được tên {ENGINE_NAME} cho nhân trình duyệt: {e}", flush=True)


def engine_installed() -> bool:
    return any(SDK_DIR.glob("ShardX-*/chrome.exe")) or any(SDK_DIR.glob("ShardX-*/*/Contents/MacOS/*"))


def install_engine() -> None:
    """Tải / cập nhật nhân trình duyệt + thư viện dấu vân tay (không làm gì nếu đã mới nhất)."""
    s = sdk()
    try:
        with _quiet():
            s.runtime.install()
    except Exception as e:
        raise BrowserError(f"Không tải được nhân trình duyệt {ENGINE_NAME}: {e}") from e


_install_thread: threading.Thread | None = None     # luồng tải nhân lúc mở app (màn hình khởi động chờ luồng này)


def install_engine_background() -> threading.Thread:
    """Gọi khi mở app: tải sẵn nhân lần đầu để bấm Đăng nhập không phải chờ ~1 phút. Đang tải rồi thì trả luồng cũ."""
    global _install_thread
    if _install_thread is not None and _install_thread.is_alive():
        return _install_thread
    def run():
        try:
            install_engine()
        except BrowserError as e:
            print(e, flush=True)
            return
        try:                          # đọc sẵn 220 mẫu dấu vân tay -> lần đầu mở trang chi tiết hồ sơ không chờ ~0.5 s
            from . import browser_mgr
            browser_mgr.templates()
        except Exception:
            pass
    _install_thread = threading.Thread(target=run, daemon=True, name="browser-install")
    _install_thread.start()
    return _install_thread


def wait_install(timeout: float = 900) -> None:
    """Đang tải / cập nhật nhân ở nền (màn hình khởi động không còn chờ bước này) -> chờ xong rồi mới mở hồ sơ,
    không mở nhân đang chép dở."""
    t = _install_thread
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout)


# ---------------- hồ sơ ----------------

def get_choice(acc_dir: Path) -> dict:
    """Hồ sơ đã gắn: {'profile_id', 'profile_name'} hoặc {} nếu chưa có (kể cả hồ sơ cũ của app ShardBrowser)."""
    try:
        c = json.loads((acc_dir / FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if c.get("engine") != ENGINE or not _valid_id(c.get("profile_id")) or not (PROFILES_DIR / c["profile_id"]).is_dir():
        return {}
    return c


def _valid_id(pid) -> bool:
    """Mã hồ sơ SDK = uuid4().hex. Kiểm tra chặt trước khi ghép vào đường dẫn."""
    import re
    return isinstance(pid, str) and re.fullmatch(r"[0-9a-f]{32}", pid) is not None


def set_choice(acc_dir: Path, profile_id: str, profile_name: str = "") -> None:
    if not profile_id:
        (acc_dir / FILE).unlink(missing_ok=True)
        return
    if not _valid_id(profile_id):
        raise BrowserError("Mã hồ sơ trình duyệt không hợp lệ")
    acc_dir.mkdir(parents=True, exist_ok=True)       # thư mục chưa có lúc bấm Đăng nhập lần đầu -> lỗi 500
    (acc_dir / FILE).write_text(json.dumps({"engine": ENGINE, "profile_id": profile_id, "profile_name": profile_name},
                                           ensure_ascii=False), "utf-8")


def missing_profile(acc_dir: Path) -> bool:
    return not get_choice(acc_dir)


def had_old_profile(acc_dir: Path) -> bool:
    """Đang gắn hồ sơ của app ShardBrowser cũ (trước khi nhúng SDK) -> cần đăng nhập lại 1 lần."""
    try:
        c = json.loads((acc_dir / FILE).read_text("utf-8"))
        return bool(c.get("profile_id")) and c.get("engine") != ENGINE
    except (OSError, ValueError):
        return False


def list_profiles() -> list[dict]:
    """Hồ sơ dytool đã tạo: [{id, name, running}] — để đổi hồ sơ trên giao diện. Chỉ đọc file, không chạm mạng."""
    out = []
    if not PROFILES_DIR.is_dir():
        return out
    for d in PROFILES_DIR.iterdir():
        if not _valid_id(d.name) or not (d / "profile.json").exists():
            continue
        try:
            name = json.loads((d / META).read_text("utf-8")).get("name") or d.name
        except (OSError, ValueError):
            name = d.name
        out.append({"id": d.name, "name": name, "running": _running_cdp(d) is not None})
    return sorted(out, key=lambda p: p["name"].lower())


# hệ điều hành của mẫu dấu vân tay (thư viện 220 mẫu máy thật của ShardX) — lọc theo navigator.platform
PLATFORMS = (("Windows", "Windows"), ("macOS", "macOS"), ("Linux", "Linux"), ("Android", "Android (điện thoại)"))


def create_profile(name: str, english: bool = False, platform: str = "Windows", template: str = "",
                   refresh_rate: int | None = None) -> dict:
    """Hồ sơ mới y như nút "New profile" của ShardBrowser (SDK create_profile: mẫu dấu vân tay Windows thật + phần
    cứng ngẫu nhiên phù hợp máy). Múi giờ / ngôn ngữ để "auto" — SDK lấy theo IP mỗi lần mở (máy ở VN -> giờ VN,
    tiếng Việt), không giữ của mẫu (vd. Ba Lan). english=True (TikTok): giao diện tiếng Anh vì bộ chọn của
    tiktok-uploader viết theo tiếng Anh."""
    s = sdk()
    try:
        with _quiet():
            if template:
                p = s.create_profile(template, refresh_rate=refresh_rate)
            else:
                p = s.create_profile(platform=platform if platform in dict(PLATFORMS) else "Windows",
                                     refresh_rate=refresh_rate)
    except Exception as e:
        raise BrowserError(f"Không tạo được hồ sơ trình duyệt: {e}") from e
    cfg = p.config
    cfg["timezone"] = "auto"
    nav = cfg.setdefault("navigator", {})
    if english:
        nav.update(language="en-US", accept_language="en-US,en;q=0.9", languages=["en-US", "en"])
        cfg["icu_locale"] = "en-US"
    else:
        nav["language"] = "auto"
    with _quiet():
        s.save_profile(p)
    write_meta(p.id, name=name, created=int(time.time()))
    return {"profile_id": p.id, "profile_name": name}


def ensure_profile(acc_dir: Path, name: str, english: bool = False) -> tuple[dict, bool]:
    """Hồ sơ đã gắn, hoặc tạo hồ sơ mới tên `name` rồi gắn luôn. Trả (lựa chọn, có_tạo_mới)."""
    c = get_choice(acc_dir)
    if c:
        return c, False
    c = create_profile(name, english=english)
    set_choice(acc_dir, c["profile_id"], c["profile_name"])
    return c, True


# ---------------- cài đặt dytool của hồ sơ (dytool.json) ----------------
# {name, created, notes, tags[], proxy_id, webrtc, extensions[], bookmarks[{title,url}], extra_args, deleted_at}

def read_meta(pid: str) -> dict:
    for base in (PROFILES_DIR, SDK_DIR / "trash"):
        try:
            m = json.loads((base / pid / META).read_text("utf-8"))
            return m if isinstance(m, dict) else {}
        except (OSError, ValueError):
            continue
    return {}


def write_meta(pid: str, **upd) -> dict:
    """Gộp trường mới vào dytool.json (None = xoá trường). Ghi nguyên tử."""
    if not _valid_id(pid):
        raise BrowserError("Mã hồ sơ không hợp lệ")
    d = PROFILES_DIR / pid
    m = read_meta(pid)
    for k, v in upd.items():
        if v is None:
            m.pop(k, None)
        else:
            m[k] = v
    tmp = d / (META + ".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(d / META)
    return m


# tham số tự thêm không được đè lên cái SDK / dytool tự đặt (hồ sơ, cổng điều khiển, proxy, tiện ích)
_BLOCKED_ARGS = ("--user-data-dir", "--fingerprint-profile", "--remote-debugging", "--remote-allow-origins",
                 "--proxy-server", "--load-extension", "--disable-extensions-except", "--headless", "--shardx-")


def parse_extra_args(text: str) -> list[str]:
    import shlex
    try:
        args = shlex.split(text or "", posix=True)
    except ValueError as e:
        why = "thiếu dấu ngoặc kép đóng" if "quotation" in str(e) else "dấu \\ ở cuối dòng" if "escape" in str(e) else str(e)
        raise BrowserError(f"Tham số khởi động sai cú pháp: {why}") from e
    for a in args:
        if not a.startswith("--"):
            raise BrowserError(f"Tham số phải bắt đầu bằng -- : {a}")
        if a.lower().startswith(_BLOCKED_ARGS):
            raise BrowserError(f"Tham số {a.split('=')[0]} do dytool tự đặt — không tự thêm được")
    return args


def _proxy_url(meta: dict) -> str | None:
    pid = meta.get("proxy_id")
    if not pid:
        return None
    from . import browser_mgr
    p = browser_mgr.get_proxy(pid)
    if not p:
        raise BrowserError("Proxy gắn với hồ sơ đã bị xoá — chọn proxy khác ở trang Hồ sơ trình duyệt")
    return browser_mgr.resolve(pid)          # proxy xoay: proxy hiện tại của nhà cung cấp


def _proxy_reachable(url: str) -> None:
    """Proxy chết thì báo rõ ngay (không thì trình duyệt mở lên mà trang nào cũng lỗi, đăng bài lỗi khó hiểu)."""
    import socket
    from urllib.parse import urlsplit
    u = urlsplit(url)
    try:
        with socket.create_connection((u.hostname, u.port), timeout=6):
            return
    except OSError as e:
        raise BrowserError(f"Không kết nối được proxy {u.hostname}:{u.port} ({e}) — kiểm tra proxy ở trang Hồ sơ "
                           "trình duyệt") from e


def _write_bookmarks(udd: Path, items: list[dict]) -> None:
    """Bookmark của hồ sơ = thư mục "dytool" trên thanh dấu trang (ghi lại mỗi lần mở; bookmark người dùng tự thêm
    ngoài thư mục đó giữ nguyên). Chỉ ghi khi hồ sơ đang tắt."""
    import uuid as _uuid
    f = udd / "Default" / "Bookmarks"
    try:
        data = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        data = {}
    roots = data.setdefault("roots", {})
    bar = roots.setdefault("bookmark_bar", {"children": [], "name": "Bookmarks bar", "type": "folder"})
    kids = [k for k in bar.get("children", []) if not (k.get("type") == "folder" and k.get("name") == "dytool")]
    if not items and len(kids) == len(bar.get("children", [])):
        return                                             # không có gì để ghi / xoá
    if items:
        now = str((int(time.time()) + 11644473600) * 1000000)   # giờ kiểu Chrome (micro giây từ 1601)
        kids.insert(0, {"type": "folder", "name": "dytool", "guid": str(_uuid.uuid4()), "date_added": now,
                        "date_modified": now, "children": [
                            {"type": "url", "name": b["title"], "url": b["url"], "guid": str(_uuid.uuid4()),
                             "date_added": now} for b in items]})
    bar["children"] = kids
    # id: đánh lại tuần tự (Chrome đọc file không có checksum vẫn được, tự sửa id trùng)
    n = [0]

    def renum(node):
        n[0] += 1
        node["id"] = str(n[0])
        for ch in node.get("children", []) or []:
            renum(ch)
    for k in ("bookmark_bar", "other", "synced"):
        if k in roots:
            renum(roots[k])
    data.pop("checksum", None)
    data.setdefault("version", 1)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    if items:                                              # hiện thanh dấu trang
        pf = udd / "Default" / "Preferences"
        try:
            prefs = json.loads(pf.read_text("utf-8"))
        except (OSError, ValueError):
            prefs = {}
        prefs.setdefault("bookmark_bar", {})["show_on_all_tabs"] = True
        pf.write_text(json.dumps(prefs, ensure_ascii=False), "utf-8")


SCREEN_MODES = {"profile": "Đúng màn hình của mẫu máy", "cap_to_host": "Theo mẫu, thu nhỏ nếu lớn hơn màn hình thật",
                "use_host": "Màn hình thật của máy này"}


def _launch_kwargs(pid: str) -> dict:
    """Cài đặt riêng của hồ sơ -> tham số sdk.launch: proxy, WebRTC, tiện ích, tham số thêm; ghi bookmark."""
    meta = read_meta(pid)
    # hide_profile_name: không thì nhân ghi "ShardX (<tên mẫu máy>) — " vào đầu tiêu đề cửa sổ
    kw: dict = {"webrtc": meta.get("webrtc") or "auto", "hide_profile_name": True}
    url = _proxy_url(meta)
    if url:
        try:
            _proxy_reachable(url)
        except BrowserError:
            # proxy xoay kiểu API: proxy đã lưu có thể đã hết hạn sớm -> lấy lại 1 lần rồi thử tiếp
            from . import browser_mgr
            p = browser_mgr.get_proxy(meta.get("proxy_id") or "")
            if not ((p or {}).get("rot") or {}).get("kind") == "api":
                raise
            url = browser_mgr.resolve(p["id"], force=True)
            _proxy_reachable(url)
        kw["proxy"] = url
    args = parse_extra_args(meta.get("extra_args") or "")
    from . import browser_mgr
    exts = [str(browser_mgr.EXT_DIR / e) for e in meta.get("extensions") or []
            if (browser_mgr.EXT_DIR / e / "manifest.json").exists()]
    if exts:
        args.append("--load-extension=" + ",".join(exts))
    if args:
        kw["extra_args"] = args
    # tuỳ chọn khởi động của nhân (trang hồ sơ › Khởi động)
    if meta.get("screen_mode") in SCREEN_MODES:
        kw["screen_mode"] = meta["screen_mode"]
    if meta.get("quic") in ("on", "off"):
        kw["quic"] = meta["quic"] == "on"
    if meta.get("android_media"):
        kw["android_media"] = True
    if meta.get("webrtc_ip") and kw["webrtc"] != "block":
        kw["webrtc_public_ip"] = meta["webrtc_ip"]
    try:
        _write_bookmarks(PROFILES_DIR / pid, meta.get("bookmarks") or [])
    except OSError:
        pass
    return kw


# ---------------- quản lý hồ sơ (trang Hồ sơ trình duyệt) ----------------

_opened: dict = {}            # hồ sơ mở bằng nút "Mở" trên trang quản lý: id -> BrowserSession (để nút Đóng tắt được)


def profile_dir(pid: str) -> Path:
    if not _valid_id(pid) or not (PROFILES_DIR / pid / "profile.json").exists():
        raise BrowserError("Không có hồ sơ này")
    return PROFILES_DIR / pid


_profile_dir = profile_dir


def is_running(pid: str) -> bool:
    return _valid_id(pid) and _running_cdp(PROFILES_DIR / pid) is not None


def _dir_size(d: Path) -> int:
    import os
    total = 0
    for root, _dirs, files in os.walk(d):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


_sizes: dict = {}             # id -> (lúc tính, MB); tính ở luồng nền
_sizing: set = set()
SIZE_TTL = 300


def profile_size_mb(pid: str) -> float | None:
    """Dung lượng hồ sơ (MB), nhớ 5 phút. Chưa có -> None và tính ở luồng nền: hồ sơ dùng lâu có hàng nghìn file
    cache, duyệt hết mỗi lần mở trang làm trang chậm cả giây."""
    hit = _sizes.get(pid)
    if hit and time.time() - hit[0] < SIZE_TTL:
        return hit[1]
    if pid not in _sizing:
        _sizing.add(pid)

        def run():
            try:
                _sizes[pid] = (time.time(), round(_dir_size(PROFILES_DIR / pid) / 1e6, 1))
            finally:
                _sizing.discard(pid)
        threading.Thread(target=run, daemon=True, name="profile-size").start()
    return hit[1] if hit else None


def profile_details(only: str | None = None) -> list[dict]:
    """Hồ sơ kèm thông tin để hiện trên trang quản lý (chỉ đọc file). only = chỉ 1 hồ sơ (trang chi tiết)."""
    import re
    out = []
    for p in list_profiles():
        if only and p["id"] != only:
            continue
        d = PROFILES_DIR / p["id"]
        try:
            cfg = json.loads((d / "profile.json").read_text("utf-8"))
        except (OSError, ValueError):
            cfg = {}
        nav, scr, gl = cfg.get("navigator") or {}, cfg.get("screen") or {}, cfg.get("webgl") or {}
        # "ANGLE (NVIDIA, NVIDIA Quadro P2000 (0x00001C30) Direct3D11 …)" -> "NVIDIA Quadro P2000"
        m = re.match(r"ANGLE \([^,]*, ([^,(]+)", str(gl.get("renderer") or ""))
        gpu = (m.group(1) if m else str(gl.get("renderer") or "")).strip()
        lang = nav.get("language") or ""
        meta = read_meta(p["id"])
        s = _opened.get(p["id"])
        if s is not None and s.process.poll() is not None:     # người dùng tự đóng cửa sổ
            _opened.pop(p["id"], None)
            s = None
        out.append({**p, "gpu": gpu, "screen": f"{scr.get('width', '?')}×{scr.get('height', '?')}",
                    "cores": nav.get("hardware_concurrency"), "ram": nav.get("device_memory"),
                    "os": nav.get("platform") or "", "lang": lang, "english": lang.startswith("en"),
                    "template": cfg.get("name") or "",
                    "created": meta.get("created") or int((d / "profile.json").stat().st_mtime),
                    "notes": meta.get("notes") or "", "tags": meta.get("tags") or [],
                    "proxy_id": meta.get("proxy_id") or "", "webrtc": meta.get("webrtc") or "auto",
                    "extensions": meta.get("extensions") or [], "bookmarks": meta.get("bookmarks") or [],
                    "extra_args": meta.get("extra_args") or "", "pinned": bool(meta.get("pinned")),
                    "size_mb": profile_size_mb(p["id"]), "opened_here": s is not None,
                    "platform_version": (cfg.get("client_hints") or {}).get("platform_version") or "",
                    "mobile": _claims_mobile(cfg), "touch": nav.get("max_touch_points") or 0,
                    "timezone": cfg.get("timezone") or "", "webgpu": bool((cfg.get("webgpu") or {}).get("limits")),
                    "refresh_rate": scr.get("refresh_rate") or 0, "dpr": scr.get("device_pixel_ratio") or 1,
                    "screen_mode": meta.get("screen_mode") or "", "quic": meta.get("quic") or "auto",
                    "android_media": bool(meta.get("android_media")),
                    "webrtc_ip": meta.get("webrtc_ip") or ""})
    return out


def _claims_mobile(cfg: dict) -> bool:
    from shardx import Profile
    try:
        return Profile(cfg).claims_mobile
    except Exception:
        return False


NEW_TABS = ("chrome://newtab/", "chrome://new-tab-page/")
_home: tuple[float, str] = (0.0, "")


def home_url() -> str:
    """Địa chỉ trang chủ của nhân đang cài; nhân chưa đổi được địa chỉ -> ""."""
    global _home
    dll = SDK_DIR / "ShardX-Windows" / "chrome.dll"
    try:
        at = dll.stat().st_mtime
        if _home[0] != at:
            import mmap

            from . import engine_brand
            with dll.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                _home = at, engine_brand.HOME_URL if engine_brand.has_new_address(m) else ""
    except OSError:
        return ""
    return _home[1]


def _go_home(pid: str) -> None:
    """Cửa sổ vừa mở còn ở tab trống -> vào trang chủ. Nhân chỉ tự vào trang chủ lần đầu của hồ sơ; địa chỉ chrome:// qua
    dòng lệnh bị bỏ qua, còn trang khởi động trong Preferences được Chromium bảo vệ nên ghi tay không ăn."""
    import time as _t
    import urllib.parse
    import urllib.request

    from websockets.sync.client import connect
    try:
        url = home_url()
        for _ in range(30 if url else 0):
            ws = _running_cdp(_profile_dir(pid))
            if ws:
                port = urllib.parse.urlparse(ws).port
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as r:
                    pages = [t for t in json.load(r) if t.get("type") == "page"]
                if pages:
                    for t in pages[:1]:
                        if t["url"] in NEW_TABS:
                            with connect(t["webSocketDebuggerUrl"], open_timeout=5, close_timeout=2) as c:
                                c.send(json.dumps({"id": 1, "method": "Page.navigate", "params": {"url": url}}))
                                c.recv(timeout=5)
                    return
            _t.sleep(0.3)
    except Exception as e:                       # chỉ là trang mở đầu — không được làm hỏng việc mở hồ sơ
        print("Không mở được trang chủ:", e, flush=True)


def open_window(pid: str) -> None:
    """Mở cửa sổ hồ sơ để người dùng tự xem / đăng nhập / chỉnh trang (không gắn Playwright). Đang mở rồi -> thôi."""
    d = _profile_dir(pid)
    if _running_cdp(d):
        return
    if not engine_installed():
        raise BrowserError("Nhân trình duyệt đang tải — đợi tải xong rồi mở")
    s = sdk()
    fresh_session(pid)          # phiên mới, không khôi phục tab cũ
    try:
        with _quiet():
            _opened[pid] = s.launch(s.open_profile(pid), cdp=True, headless=False, **_launch_kwargs(pid))
    except BrowserError:
        raise
    except Exception as e:
        raise BrowserError(f"Không mở được hồ sơ: {e}") from e
    threading.Thread(target=_go_home, args=(pid,), daemon=True, name="browser-home").start()


def close_window(pid: str) -> None:
    """Đóng hồ sơ như ShardBrowser đóng (CDP Browser.close -> lưu cookie rồi thoát)."""
    d = _profile_dir(pid)
    s = _opened.pop(pid, None)
    if s is not None:
        s.stop()
        return
    ws = _running_cdp(d)
    if ws:
        from shardx.browser import _close_over_cdp
        _close_over_cdp(ws)


# trang kiểm tra dấu vân tay / IP mở được từ trang quản lý (chỉ các địa chỉ này — không nhận URL tuỳ ý từ form)
CHECK_SITES = {
    "browserscan": ("BrowserScan — độ thật của dấu vân tay", "https://www.browserscan.net/"),
    "pixelscan": ("Pixelscan — dấu vân tay có nhất quán", "https://pixelscan.net/"),
    "ip": ("IP / vị trí đang dùng", "https://ipinfo.io/"),
    "webrtc": ("Rò rỉ WebRTC", "https://browserleaks.com/webrtc"),
}


def open_url(pid: str, url: str) -> None:
    """Mở hồ sơ (chưa mở thì mở) rồi mở thêm 1 tab tới `url` qua cổng điều khiển của chính phiên đó."""
    import time as _t
    import urllib.parse
    import urllib.request
    d = _profile_dir(pid)
    open_window(pid)
    ws = None
    for _ in range(40):                          # cửa sổ vừa bật: chờ cổng điều khiển (tối đa ~20 s)
        ws = _running_cdp(d)
        if ws:
            break
        _t.sleep(0.5)
    if not ws:
        raise BrowserError("Hồ sơ chưa mở xong — thử lại sau vài giây")
    port = urllib.parse.urlparse(ws).port
    req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote(url, safe=':/?=&')}",
                                 method="PUT")
    try:
        urllib.request.urlopen(req, timeout=5).close()
    except OSError as e:
        raise BrowserError(f"Không mở được trang trong hồ sơ: {e}") from e


def rename_profile(pid: str, name: str) -> None:
    name = " ".join(name.split())[:80]
    if not name:
        raise BrowserError("Tên hồ sơ trống")
    profile_dir(pid)
    write_meta(pid, name=name)


VI_NAV = {"language": "vi-VN", "accept_language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
          "languages": ["vi-VN", "vi", "en-US", "en"]}


def set_language(pid: str, english: bool, vietnamese: bool = False) -> None:
    """Ngôn ngữ giao diện: theo IP (như tạo mới), tiếng Anh (hồ sơ TikTok) hoặc tiếng Việt cứng (hồ sơ Facebook —
    bộ dò nút đăng bài viết theo chữ tiếng Việt). Áp dụng từ lần mở sau."""
    _profile_dir(pid)
    s = sdk()
    p = s.open_profile(pid)
    nav = p.config.setdefault("navigator", {})
    if english:
        nav.update(language="en-US", accept_language="en-US,en;q=0.9", languages=["en-US", "en"])
        p.config["icu_locale"] = "en-US"
    elif vietnamese:
        nav.update(VI_NAV)
        p.config["icu_locale"] = "vi-VN"
    else:
        nav["language"] = "auto"
    with _quiet():
        s.save_profile(p)


def ensure_vietnamese(acc_dir: Path) -> bool:
    """Hồ sơ của tài khoản Facebook phải báo tiếng Việt (người dùng 2026-11-30: đăng lỗi timeout — hồ sơ tạo từ mẫu
    dấu vân tay ngẫu nhiên giữ danh sách ngôn ngữ của mẫu, vd. pl-PL / en-US -> Business Suite có thể không hiện tiếng
    Việt, dytool không thấy nút "Thêm video"). Đổi 1 lần nếu chưa đúng; hồ sơ đang mở thì áp dụng từ lần mở sau.
    True = vừa đổi."""
    ch = get_choice(acc_dir)
    if not ch or ch.get("engine") != "sdk" or not ch.get("profile_id"):
        return False
    try:
        cfg = json.loads((_profile_dir(ch["profile_id"]) / "profile.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, BrowserError):
        cfg = {}
    nav = cfg.get("navigator") or {}
    if nav.get("language") == "vi-VN" and (nav.get("languages") or [""])[0] == "vi-VN":
        return False
    try:
        set_language(ch["profile_id"], english=False, vietnamese=True)
    except Exception as e:      # noqa: BLE001 — không chặn việc đăng
        print("Không đặt được tiếng Việt cho hồ sơ:", e, flush=True)
        return False
    return True


# ---------------- mở hồ sơ ----------------

_SESSION_FILES = ("Current Session", "Current Tabs", "Last Session", "Last Tabs")


def fresh_session(pid: str) -> None:
    """Mở hồ sơ là PHIÊN MỚI, không khôi phục tab của lần trước (người dùng 2026-11-30: "trình duyệt vẫn lưu tab cũ,
    mỗi phiên mở cái mới"). Gọi ngay trước khi dytool tự mở nhân (hồ sơ chưa chạy): xoá file phiên Chromium
    (Default/Sessions/Session_*, Tabs_* + tên cũ Current/Last Session|Tabs) và đặt Preferences: khởi động = trang tab mới
    (session.restore_on_startup = 5), thoát bình thường (không hiện "Khôi phục trang?"). Cookie / đăng nhập GIỮ nguyên.
    Lỗi gì cũng bỏ qua — không chặn việc mở hồ sơ."""
    d = _profile_dir(pid) / "Default"
    if not d.is_dir():
        return
    sess = d / "Sessions"
    try:
        if sess.is_dir():
            for f in sess.iterdir():
                if f.is_file() and (f.name.startswith(("Session_", "Tabs_")) or f.name in _SESSION_FILES):
                    f.unlink(missing_ok=True)
        for name in _SESSION_FILES:
            (d / name).unlink(missing_ok=True)
    except OSError as e:
        print("Không xoá được phiên cũ của hồ sơ:", e, flush=True)
    pref = d / "Preferences"
    try:
        prefs = json.loads(pref.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    sess_p = prefs.setdefault("session", {})
    prof = prefs.setdefault("profile", {})
    if sess_p.get("restore_on_startup") == 5 and prof.get("exit_type") == "Normal" and prof.get("exited_cleanly") is True:
        return
    sess_p["restore_on_startup"] = 5          # 5 = mở trang tab mới (1 = mở lại tab cũ)
    prof["exit_type"] = "Normal"
    prof["exited_cleanly"] = True
    try:
        tmp = pref.with_suffix(".dytool.tmp")
        tmp.write_text(json.dumps(prefs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(pref)
    except OSError as e:
        print("Không ghi được Preferences của hồ sơ:", e, flush=True)

def _running_cdp(udd: Path) -> str | None:
    """Hồ sơ đang mở (vd. cửa sổ đăng nhập chưa đóng) -> địa chỉ CDP của phiên đó, không thì None."""
    import urllib.request
    # Chrome giữ khoá file `lockfile` trong thư mục hồ sơ khi đang chạy. Kiểm tra cái này trước: DevToolsActivePort còn
    # sót lại sau khi đóng, gọi vào cổng đã đóng thì Windows chờ ~2 s mỗi hồ sơ (trang Cài đặt / Tài khoản bị chậm)
    try:
        with open(udd / "lockfile", "rb"):
            return None                      # mở được = không ai giữ khoá = không chạy
    except FileNotFoundError:
        return None
    except PermissionError:
        pass                                 # đang chạy
    except OSError:
        return None
    try:
        port = int((udd / "DevToolsActivePort").read_text("utf-8").splitlines()[0].strip())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.0) as r:
            return json.loads(r.read()).get("webSocketDebuggerUrl")
    except (OSError, ValueError, IndexError):
        return None


_MUTE_JS = """(() => {
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () { this.muted = true; return play.apply(this, arguments); };
})();"""


_plocks: dict = {}
_plocks_guard = threading.Lock()


_inuse: dict[str, int] = {}      # hồ sơ đang được phiên tự động (attach) dùng: khung trình duyệt không tắt nó


def _idle_hook(pid: str) -> None:
    """Phiên tự động thôi dùng hồ sơ mà nó KHÔNG mở -> browser_view thay hàm này để tắt hồ sơ khung trình duyệt mở
    ẩn khi khung cũng đã đóng (không thì hồ sơ ẩn chạy mãi)."""


def _viewing(pid: str) -> bool:
    """Khung trình duyệt trong app đang xem hồ sơ này (browser_view thay hàm)."""
    return False


def in_use(pid: str) -> bool:
    return _inuse.get(pid, 0) > 0


def _profile_lock(pid: str) -> threading.Lock:
    with _plocks_guard:
        return _plocks.setdefault(pid, threading.Lock())


def _attach_ws(s, pid: str, choice: dict, headless: bool):
    """(địa chỉ CDP, phiên SDK nếu lần này mở hồ sơ). Gọi trong _profile_lock: kiểm tra 'đang mở' rồi mới launch."""
    ws = _running_cdp(PROFILES_DIR / pid)
    if ws:
        return ws, None
    wait_install()
    fresh_session(pid)      # phiên mới, không khôi phục tab cũ
    try:
        with _quiet():
            kw = _launch_kwargs(pid)
            # phiên tự động (đăng / quét) không phát tiếng: bản xem trước video trên Business Suite / TikTok
            # Studio tự chạy kèm âm thanh
            kw["extra_args"] = [*kw.get("extra_args", []), "--mute-audio"]
            sess = s.launch(s.open_profile(pid), cdp=True, headless=bool(headless), **kw)
    except BrowserError:
        raise
    except Exception as e:
        raise BrowserError(f"Không mở được hồ sơ '{choice.get('profile_name') or pid}': {e}") from e
    if not sess.cdp_url and sess.process and sess.process.poll() is None and sess.user_data_dir:
        # SDK chỉ chờ cổng điều khiển 15 s; hồ sơ MỚI mở lần đầu có cửa sổ, máy đang bận -> lâu hơn (2026-12-05: đăng
        # nhập ElevenLabs lần đầu báo lỗi trong khi cửa sổ vẫn đang mở). Trình duyệt còn chạy -> chờ thêm.
        try:
            from shardx.browser import _read_cdp_endpoint
            sess.cdp_url = _read_cdp_endpoint(Path(sess.user_data_dir), timeout=45.0)
        except Exception:
            pass
    if not sess.cdp_url:
        sess.stop()
        raise BrowserError(f"Nhân trình duyệt {ENGINE_NAME} không mở cổng điều khiển (CDP) — thử lại, hoặc Cài lại thư viện")
    return sess.cdp_url, sess


def attach(pw, acc_dir: Path, headless: bool):
    """Mở hồ sơ của tài khoản, gắn Playwright, trả về BrowserContext. ctx.close() đóng luôn hồ sơ (nếu chính
    lần này mở nó)."""
    choice = get_choice(acc_dir)
    if not choice:
        raise BrowserError("Chưa có hồ sơ trình duyệt cho tài khoản này — vào Tài khoản & kênh, bấm Đăng nhập")
    pid = choice["profile_id"]
    from . import debugmode
    if debugmode.show_browser():
        headless = False        # Cài đặt › Gỡ lỗi bật: mọi phiên tự động đều hiện cửa sổ để thấy kẹt ở đâu
    s = sdk()
    sess = None
    with _profile_lock(pid):    # 2 luồng cùng mở 1 hồ sơ (đăng + lấy link + đăng nhập…) -> chỉ 1 luồng launch
        ws, sess = _attach_ws(s, pid, choice, headless)
        _inuse[pid] = _inuse.get(pid, 0) + 1     # giữ chỗ TRƯỚC khi nối: khung trình duyệt đóng lúc này không tắt hồ sơ
    try:
        browser = pw.chromium.connect_over_cdp(ws)   # chỉ dùng giao thức CDP của Playwright, không chạy Chromium riêng
    except Exception:
        with _profile_lock(pid):
            _inuse[pid] = max(0, _inuse.get(pid, 1) - 1)
            if sess is not None and not in_use(pid):    # lần này mở nhân mà nối không được: tắt, không để chạy ngầm
                try:
                    sess.stop()
                except Exception:
                    pass
        raise
    ctx = browser.contexts[0] if browser.contexts else browser.new_context()
    # hồ sơ đang mở sẵn (cửa sổ người dùng / khung trình duyệt trong app): trang đầu tiên là của người dùng ->
    # việc tự động mở tab riêng (shared_page)
    ctx._dy_shared = sess is None
    made: list = []              # tab phiên này mở trong hồ sơ dùng chung -> đóng khi xong (không để lại tab rác)
    if not sess:
        _new_page = ctx.new_page

        def new_page():
            pg = (_side_page(browser, ctx) if _native_pane(pid) and not debugmode.show_browser() else None) or _new_page()
            made.append(pg)
            # hồ sơ người dùng đang mở sẵn (không có --mute-audio): chỉ tắt tiếng trang dytool mở, không đụng trang người dùng xem
            try:
                pg.add_init_script(_MUTE_JS)
            except Exception:
                pass
            return pg
        ctx.new_page = new_page
        # Playwright tự bấm Huỷ mọi hộp alert / confirm của CẢ hồ sơ: chỉ để nó làm vậy với trang dytool mở
        ctx.on("dialog", lambda d: d.dismiss() if d.page is None or d.page in made else None)

    def close(keep_open: bool = False):
        """keep_open: chỉ ngắt Playwright, để cửa sổ lại cho người dùng (vd. Douyin hiện captcha cần giải tay)."""
        # keep_open: để tab lại cho người dùng giải captcha — trừ khi nó nằm ở cửa sổ làm việc ngoài màn hình (không ai thấy): khung
        # bên phải tự mở tab Douyin riêng cho người dùng
        for pg in ([] if keep_open and not _native_pane(pid) else made):
            try:
                if not pg.is_closed():
                    pg.close()
            except Exception:
                pass
        _inuse[pid] = max(0, _inuse.get(pid, 1) - 1)
        try:
            browser.close()          # chỉ ngắt kết nối Playwright
        except Exception:
            pass
        if sess is not None and not keep_open:
            with _profile_lock(pid):
                if _viewing(pid) or in_use(pid):
                    # còn phiên tự động khác đang nối vào (vd. đang đăng bài) -> không tắt giữa chừng;
                    # người dùng đang xem hồ sơ này trong khung trình duyệt -> không tắt; giao cho khung (đóng khung
                    # cuối cùng thì browser_view._release tắt — cùng khoá nên không lọt giữa 2 bên)
                    sess._dy_embed = True
                    _opened[pid] = sess
                    return
            try:
                sess.stop()          # đóng nhân như ShardBrowser đóng hồ sơ (CDP Browser.close -> lưu cookie)
            except Exception:
                pass
        elif sess is None and not keep_open:
            try:
                _idle_hook(pid)
            except Exception:
                pass
    ctx.close = close                # nơi gọi vẫn dùng ctx.close() như trước
    return ctx


def work_page(ctx):
    """Trang để việc tự động làm: tab đầu tiên khi chính phiên này mở hồ sơ; hồ sơ đang mở sẵn (người dùng đang xem
    trong khung / cửa sổ) -> tab mới, không giành trang người dùng đang dùng."""
    if getattr(ctx, "_dy_shared", False) or not ctx.pages:
        return ctx.new_page()
    return ctx.pages[0]


def login_page(ctx):
    """Trang để người dùng tự đăng nhập: hồ sơ đang mở sẵn nhiều tab -> đúng tab người dùng đang nhìn thấy trong khung."""
    if not ctx.pages:
        return ctx.new_page()
    # khung vừa mở: chờ nó đưa tab lên (trang tải lúc cửa sổ còn ở ngoài màn hình thì đọc được vị trí / cỡ lạ)
    end = time.time() + (8 if getattr(ctx, "_dy_shared", False) else 0)
    while time.time() < end:
        for pg in list(ctx.pages):
            try:
                if pg.evaluate("document.visibilityState === 'visible' && screenX > -5000"):
                    return pg
            except Exception:       # noqa: BLE001 — tab vừa đóng / đang chuyển trang
                pass
        ctx.pages[0].wait_for_timeout(400)
    return ctx.pages[0]


def _native_pane(pid: str) -> bool:
    """Hồ sơ đang chạy bằng cửa sổ thật ghim trong khung của dytool (native_pane.py). Tiến trình con (đọc tên + ảnh kênh) không có
    _opened -> app báo qua biến môi trường."""
    return os.environ.get("DYTOOL_SIDE") == pid or bool(getattr(_opened.get(pid), "_dy_native", False))


def _side_page(browser, ctx):
    """Trang cho việc tự động khi người dùng đang xem hồ sơ trong khung: 1 cửa sổ riêng ngoài màn hình. Mở tab như thường thì tab đó
    nhảy ra ngay chỗ người dùng đang xem. None = không mở được -> nơi gọi mở tab như thường."""
    from . import native_pane
    try:
        ses = browser.new_browser_cdp_session()
        tid = ses.send("Target.createTarget", {"url": "about:blank", "newWindow": True, "background": True, "width": 1360, "height": 900,
                                               "left": native_pane.SIDE, "top": native_pane.SIDE})["targetId"]
        for _ in range(60):
            for pg in reversed(ctx.pages):
                one = ctx.new_cdp_session(pg)
                same = one.send("Target.getTargetInfo")["targetInfo"]["targetId"] == tid
                one.detach()
                if same:
                    native_pane.hide_side()
                    return pg
            ctx.pages[0].wait_for_timeout(100)
        ses.send("Target.closeTarget", {"targetId": tid})
    except Exception as e:      # noqa: BLE001
        print(f"Không mở được cửa sổ làm việc riêng: {type(e).__name__}: {e}", flush=True)
    return None


# ---------- đưa file vào ô chọn file (input[type=file]) ----------
# Trình duyệt được điều khiển qua CDP (connect_over_cdp) -> Playwright coi là "trình duyệt ở máy khác" và GỬI CẢ
# NỘI DUNG file qua kết nối, giới hạn 50 MB: video dài (người dùng 2026-12-02, video 1:16) lỗi "Cannot transfer files
# larger than 50Mb to a browser not co-located with the server". Trình duyệt chạy CÙNG máy -> chỉ cần đưa ĐƯỜNG DẪN:
# lệnh CDP DOM.setFileInputFiles (trình duyệt tự đọc file, không giới hạn dung lượng, vẫn phát sự kiện input / change).
_DIRECT_MAX = 40 * 1024 * 1024
_FIND_JS = """(m) => { const find = (d) => {
  const e = d.querySelector('[data-dy-file="' + m + '"]'); if (e) return e;
  for (const f of d.querySelectorAll('iframe')) { try { const r = f.contentDocument && find(f.contentDocument);
    if (r) return r; } catch (_) {} }
  return null; }; return find(document); }"""


def set_files(page, target, path, timeout: float = 600_000) -> None:
    """Đưa 1 file vào input[type=file]. target = Locator / ElementHandle của ô đó (hoặc FileChooser.element).
    File nhỏ: cách thường của Playwright; file lớn: qua CDP bằng đường dẫn (xem chú thích trên)."""
    import uuid
    p = Path(path).resolve()
    if p.stat().st_size <= _DIRECT_MAX:
        target.set_input_files(str(p), timeout=timeout)
        return
    el = target.element_handle(timeout=timeout) if hasattr(target, "element_handle") else target
    mark = uuid.uuid4().hex
    el.evaluate("(e, m) => e.setAttribute('data-dy-file', m)", mark)
    frame = el.owner_frame()
    sessions = [page] + ([frame] if frame is not None and frame != page.main_frame else [])
    last = "không thấy ô chọn file"
    for owner in sessions:          # trang chính (cả iframe cùng nguồn), rồi iframe khác tiến trình (nếu có)
        try:
            cdp = page.context.new_cdp_session(owner)
        except Exception as e:      # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
            continue
        try:
            r = cdp.send("Runtime.evaluate", {"expression": f"({_FIND_JS})({json.dumps(mark)})"})
            oid = (r.get("result") or {}).get("objectId")
            if not oid:
                continue
            cdp.send("DOM.setFileInputFiles", {"files": [str(p)], "objectId": oid})
            return
        except Exception as e:      # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
        finally:
            with contextlib.suppress(Exception):
                cdp.detach()
    raise RuntimeError(f"Không đưa được file {p.name} ({p.stat().st_size / 1048576:.0f} MB) vào trình duyệt: {last}")
