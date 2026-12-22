"""Trang Cập nhật: cập nhật dytool và các thành phần đi kèm NGAY TRONG APP, không phải chạy lại trình cài.

Thành phần (`PARTS`):
- dytool (mã nguồn app): bản phát hành GitHub có `dytool-app-<ver>.zip` (build.ps1 đóng gói dytool/, scripts/,
  pyproject.toml, uv.lock, dytool.exe…) -> **cập nhật nhanh**: tải, BẮT BUỘC khớp SHA256 (asset.digest), giải nén vào
  data/updates/stage, kiểm tra đúng phiên bản, rồi chạy `scripts/apply_update.ps1` (bản trong gói mới, chép ra
  data/updates) ở tiến trình tách riêng và app tự thoát. Script chờ app thoát hẳn, chuyển bản cũ vào
  data/updates/backup, đặt bản mới, `uv sync --frozen --extra <cpu|gpu>` (thư viện đổi thì tải thêm, không đổi thì vài
  giây), lỗi thì trả lại bản cũ, ghi data/updates/result.json rồi mở lại dytool. Bản phát hành cũ không có gói zip ->
  dùng trình cài như trước (`/SILENT /RELAUNCH`).
- Backend tải Douyin (vendor/TikTokDownloader): commit mới nhất nhánh master (cùng nguồn với setup_app.ps1), giữ
  Volume/ (cài đặt, cookie) + .venv cũ, `uv sync` lại; lỗi thì giữ bản cũ. Bản đang có ghi ở `.dytool-rev.json`.
- Nhân trình duyệt no1tdBrowser: `browsers.install_engine` (bản sao GitHub, SHA256).
- FFmpeg (tools/ffmpeg, bản BtbN): tải lại bản `latest`, SHA256.
- AI CLI (Claude / Codex / Antigravity dytool tự cài): npm @latest, Antigravity = bản phát hành GitHub (`ai.install`).
- Model giọng nói: ghim bản (voice_model.py) — chỉ hiện trạng thái / tải nếu thiếu.
Việc nặng (backend tải, FFmpeg, nhân trình duyệt) giữ khoá `_busy` của worker -> không chạy song song với tải / edit
/ đăng. App beta (instance.py) không cập nhật gì: beta dùng chung .venv / vendor / tools với app chính.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
UPD_DIR = ROOT / "data" / "updates"
STAGE = UPD_DIR / "stage"
RESULT = UPD_DIR / "result.json"
CHECK_EVERY = 6 * 3600
UA = {"User-Agent": "dytool-updater", "Accept": "application/vnd.github+json"}

REPO = "snopvsreal/dytool"
# Trạm hỏi bản mới DỰ PHÒNG (Cloudflare Worker, cloudflare/update-worker): hỏi thẳng GitHub trước (người dùng
# 2026-12-04); phần nào GitHub giới hạn 60 lần / giờ / máy hoặc lỗi -> 1 lần gọi Worker (Worker hỏi GitHub bằng token,
# lưu 5 phút) lấy các phần đó.
UPDATE_API = "https://dytool.no1td.app/latest"
SETUP_ASSET = r"^dytool-Setup-[\d.]+\.exe$"
APP_ASSET = r"^dytool-app-[\d.]+\.zip$"
VENDOR = ROOT / "vendor" / "TikTokDownloader"
TDL_REPO = "JoeanAmier/TikTokDownloader"
TDL_REV = VENDOR / ".dytool-rev.json"
FFMPEG_DIR = ROOT / "tools" / "ffmpeg"
FFMPEG_REV = FFMPEG_DIR / ".dytool-rev.json"
FFMPEG_ASSET = r"^ffmpeg-master-latest-win64-gpl\.zip$"
FFMPEG_STALE_DAYS = 30          # BtbN build mỗi ngày -> chỉ báo "có bản mới" khi bản đang dùng cũ hơn ngần này

# thứ tự hiện trên trang; dytool cuối cùng khi "Cập nhật tất cả" (app khởi động lại)
PARTS = {
    "dytool": {"name": "dytool", "desc": "Ứng dụng chính"},
    "tdl": {"name": "douyinDownloader", "desc": "Tìm và tải video Douyin"},
    "browser": {"name": "Nhân trình duyệt", "desc": "no1tdBrowser"},
    "ffmpeg": {"name": "FFmpeg", "desc": "Xử lý video"},
    "ai-claude": {"name": "Claude CLI", "desc": "AI"},
    "ai-codex": {"name": "Codex CLI", "desc": "AI"},
    "ai-gemini": {"name": "Antigravity CLI", "desc": "AI"},
    "voice": {"name": "Model giọng nói", "desc": "OmniVoice"},
    "libs": {"name": "Thư viện Python", "desc": "torch, whisper, demucs…"},
}
# giữ tên cũ cho code gọi updates.APPS
APPS = {"dytool": {"name": "dytool"}}

_lock = threading.Lock()
_latest: dict[str, dict] = {}            # part -> thông tin bản mới nhất
_checked = {"at": 0.0, "error": None}
_job: dict[str, dict] = {}               # part -> {state: downloading|installing|done|error, msg, pct, at}
_all = {"running": False}
quit_hook = None                         # web app: thoát app (app.state.quit_app của desktop.py) để áp bản dytool mới
log_hook = None                          # web app: store.log


def _ver(s: str | None) -> tuple:
    nums = re.findall(r"\d+", (s or "").lstrip("vV").split("-")[0])
    return tuple(int(n) for n in nums[:4])


class RateLimited(RuntimeError):
    """GitHub giới hạn 60 lần hỏi / giờ cho máy chưa đăng nhập (tính chung cả nhân trình duyệt hỏi lúc mở app)."""

    def __init__(self, until: float):
        super().__init__("rate limit")
        self.until = until


_limited = {"until": 0.0}
MIN_FORCE_GAP = 60            # "Kiểm tra lại" bấm dồn: tối đa 1 lần hỏi thật / phút


def _gh(url: str, **kw) -> httpx.Response:
    if time.time() < _limited["until"]:
        raise RateLimited(_limited["until"])
    r = httpx.get(url, headers=UA, timeout=httpx.Timeout(20, connect=10), follow_redirects=True, **kw)
    if r.status_code in (403, 429) and (r.headers.get("x-ratelimit-remaining") == "0" or "rate limit" in r.text.lower()):
        try:
            until = float(r.headers.get("x-ratelimit-reset") or 0)
        except ValueError:
            until = 0
        if until <= time.time():
            until = time.time() + float(r.headers.get("retry-after") or 600)
        _limited["until"] = until
        raise RateLimited(until)
    r.raise_for_status()
    return r


def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {}


def _write_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, p)


def _set(part: str, state: str, msg: str = "", pct: int | None = None) -> None:
    _job[part] = {"state": state, "msg": msg, "pct": pct, "at": time.time()}
    if state in ("done", "error"):
        from . import notices
        notices.push(f"{PARTS.get(part, {}).get('name', part)}: {'đã cập nhật' if state == 'done' else 'cập nhật lỗi'}",
                     "" if state == "done" else msg, "ok" if state == "done" else "err", key=f"upd:{part}")


def _beta() -> bool:
    from .instance import IS_BETA
    return IS_BETA


# ================= bản đang cài =================
_inst_cache: dict[str, tuple[float, str | None]] = {}


def installed(app: str = "dytool") -> str | None:
    """Bản dytool đang chạy. Đọc pyproject.toml trước (cập nhật nhanh thay file, metadata gói có thể còn số cũ tới
    lúc uv sync), nhớ 60 giây (thanh trạng thái hỏi 5 s / lần)."""
    hit = _inst_cache.get(app)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    v = None
    try:
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text("utf-8"))
        v = m.group(1) if m else None
    except OSError:
        pass
    if not v:
        try:
            from importlib.metadata import version
            v = version("dytool")
        except Exception:
            v = None
    _inst_cache[app] = (time.time(), v)
    return v


def _tdl_installed() -> dict:
    if not (VENDOR / "main.py").exists():
        return {}
    return _read_json(TDL_REV) or {"sha": "", "date": ""}


def _browser_installed() -> str | None:
    from .browsers import SDK_DIR
    m = _read_json(SDK_DIR / "manifest.json")
    v = m.get("installed_chromium_version")
    return f"{v}-b{m.get('installed_engine_build')}" if v else None


_ff_cache: dict = {"at": 0.0, "v": None}
_bg_lock = threading.Lock()


def _ffmpeg_installed() -> dict:
    """{version, managed (tools/ffmpeg), date (bản BtbN đã tải)}. `ffmpeg -version` chạy ở LUỒNG NỀN, nhớ 5 phút: ffmpeg
    chạy ưu tiên thấp (dytool/__init__) -> lúc máy bận (mới mở app: bật backend, nạp model) lệnh này mất tới 10 s, mà
    pending() nằm trên đường vẽ MỌI trang -> bấm tab nào cũng chờ (đo 2026-12-07: 0,08 s lúc rảnh, 10 s khi CPU bận).
    Chưa có kết quả -> {"checking": True}."""
    v = _ff_cache["v"]
    with _bg_lock:              # kiểm tra + đánh dấu cùng lúc: 2 luồng hỏi cùng lúc không bật 2 lần kiểm tra
        start = (v is None or time.time() - _ff_cache["at"] >= 300) and not _ff_cache.get("busy")
        if start:
            _ff_cache["busy"] = True
    if start:
        threading.Thread(target=_ffmpeg_check, daemon=True, name="dytool-ffver").start()
    return v if v is not None else {"version": None, "managed": FFMPEG_DIR.exists(), "date": "", "path": None, "checking": True}


def _ffmpeg_check() -> None:
    try:
        exe = shutil.which("ffmpeg")
        out = {"version": None, "managed": FFMPEG_DIR.exists(), "date": _read_json(FFMPEG_REV).get("date", ""),
               "path": exe}
        if exe:
            try:
                line = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True,
                                      timeout=30).stdout.splitlines()[0]
                m = re.search(r"version\s+(\S+)", line)
                out["version"] = m.group(1) if m else line[:40]
            except Exception:
                pass
        _ff_cache.update(at=time.time(), v=out)
    finally:
        _ff_cache["busy"] = False


def _ai_pkg_version(provider: str) -> str | None:
    from . import ai
    return ai.installed_version(provider)


def _torch_variant() -> str:
    sp = ROOT / ".venv" / "Lib" / "site-packages"
    return "gpu" if any(sp.glob("torch-*+cu*.dist-info")) else "cpu"


# ================= bản mới nhất =================
def _fetch_dytool() -> dict | None:
    rel = _gh(f"https://api.github.com/repos/{REPO}/releases/latest").json()

    def asset(pat):
        a = next((x for x in rel.get("assets", []) if re.search(pat, x["name"])), None)
        if not a:
            return None
        d = a.get("digest") or ""
        return {"url": a["browser_download_url"], "file": a["name"], "size": a.get("size") or 0,
                "sha256": d[7:].lower() if d.startswith("sha256:") else ""}
    return {"version": rel["tag_name"].lstrip("vV"), "page": rel.get("html_url"),
            "notes": (rel.get("body") or "")[:4000], "app": asset(APP_ASSET), "setup": asset(SETUP_ASSET)}


def _fetch_tdl() -> dict:
    c = _gh(f"https://api.github.com/repos/{TDL_REPO}/commits/master").json()
    return {"sha": c["sha"], "date": (c.get("commit", {}).get("committer") or {}).get("date", ""),
            "msg": (c.get("commit", {}).get("message") or "").splitlines()[0][:120] if c.get("commit") else "",
            "page": f"https://github.com/{TDL_REPO}/commits/master"}


def _fetch_browser() -> dict:
    from .browsers import MIRROR_REPO, latest_release
    rels = _gh(f"https://api.github.com/repos/{MIRROR_REPO}/releases?per_page=30").json()
    hit = latest_release(rels)
    return {"version": hit[1], "page": hit[0].get("html_url")} if hit else {}


def _fetch_ffmpeg() -> dict:
    rel = _gh("https://api.github.com/repos/FFmpeg-Builds/FFmpeg-Builds/releases/tags/latest").json()
    a = next((x for x in rel.get("assets", []) if re.search(FFMPEG_ASSET, x["name"])), None)
    if not a:
        return {}
    d = a.get("digest") or ""
    return {"date": (a.get("updated_at") or rel.get("published_at") or "")[:10], "url": a["browser_download_url"],
            "size": a.get("size") or 0, "sha256": d[7:].lower() if d.startswith("sha256:") else "",
            "page": rel.get("html_url")}


def _fetch_ai(provider: str) -> dict:
    from . import ai
    if repo := ai.PROVIDERS[provider].get("github"):
        rel = _gh(f"https://api.github.com/repos/{repo}/releases/latest").json()
        return {"version": rel["tag_name"].lstrip("vV"), "page": rel.get("html_url")}
    pkg = ai.PROVIDERS[provider]["npm"]
    r = httpx.get(f"https://registry.npmjs.org/{pkg}/latest", timeout=20, follow_redirects=True)
    r.raise_for_status()
    return {"version": r.json().get("version"), "page": f"https://www.npmjs.com/package/{pkg}"}


def _from_worker(keys: set[str]) -> set[str]:
    """Hỏi Worker Cloudflare (UPDATE_API) bản mới của các phần GitHub không trả lời được (giới hạn 60 lần / giờ / máy,
    lỗi mạng). Trả các phần đã lấy được."""
    got: set[str] = set()
    if not keys:
        return got
    try:
        r = httpx.get(UPDATE_API, timeout=httpx.Timeout(10, connect=5), headers={"User-Agent": "dytool-updater"})
        r.raise_for_status()
        parts = r.json().get("parts") or {}
        if not isinstance(parts, dict):
            return got
    except Exception:       # noqa: BLE001 — Worker cũng lỗi: giữ kết quả cũ
        return got
    for key in keys:
        info = parts.get(key) or (parts.get("shardx") if key == "browser" else None)   # Worker bản cũ gọi là shardx
        try:
            ok = isinstance(info, dict) and bool(info) and (bool(info.get("version")) if key in ("dytool", "browser") else True)
            if key == "dytool" and ok:
                ok = all(re.fullmatch(r"[0-9a-f]{64}|", (info.get(a) or {}).get("sha256", ""))
                         for a in ("app", "setup"))
        except (AttributeError, TypeError):      # Worker trả sai cấu trúc -> coi như không lấy được
            ok = False
        if ok:
            with _lock:
                _latest[key] = info
            got.add(key)
    return got


def check(force: bool = False) -> None:
    """Hỏi bản mới của mọi thành phần (tối đa 1 lần / 6 giờ trừ khi force), song song. Lỗi mạng -> giữ kết quả cũ."""
    if not force and time.time() - _checked["at"] < CHECK_EVERY:
        return
    if force and time.time() - _checked["at"] < MIN_FORCE_GAP:
        return
    # hỏi thẳng GitHub trước (người dùng 2026-12-04); phần nào GitHub giới hạn lượt hỏi / lỗi -> hỏi Worker Cloudflare
    jobs = {"dytool": _fetch_dytool, "tdl": _fetch_tdl, "browser": _fetch_browser, "ffmpeg": _fetch_ffmpeg}
    for p in ("claude", "codex", "gemini"):
        if _ai_pkg_version(p):
            jobs[f"ai-{p}"] = (lambda p=p: _fetch_ai(p))
    errs: dict[str, str] = {}
    failed: set[str] = set()

    def one(key, fn):
        try:
            info = fn()
            with _lock:
                if info:
                    _latest[key] = info
        except RateLimited:
            failed.add(key)
        except Exception as e:
            failed.add(key)
            errs[key] = f"{PARTS[key]['name']}: {str(e)[:120]}"
    ts = [threading.Thread(target=one, args=kv, daemon=True) for kv in jobs.items()]
    for t in ts:
        t.start()
    for t in ts:
        t.join(40)
    via_worker = _from_worker(failed & {"dytool", "tdl", "browser", "ffmpeg"})
    for key in via_worker:
        failed.discard(key)
        errs.pop(key, None)
    limited = bool(failed - set(errs))          # còn phần bị giới hạn mà Worker cũng không trả lời được
    _checked["at"] = time.time()
    if limited and _limited["until"] > time.time():
        from .store import vn_fmt
        errs["_limit"] = ("GitHub tạm giới hạn lượt hỏi (60 lần / giờ) — tự hỏi lại sau "
                          + vn_fmt(_limited["until"], "%H:%M"))
        if not _limited.get("timer"):
            _limited["timer"] = True

            def again():
                _limited["timer"] = False
                _checked["at"] = 0
                check(force=True)
            t = threading.Timer(_limited["until"] - time.time() + 5, again)
            t.daemon = True
            t.start()
    _checked["error"] = "; ".join(([errs.pop("_limit")] if "_limit" in errs else []) + list(errs.values())) or None


def _cleanup() -> None:
    """Mở app: xoá file tải về đã dùng xong trong data/updates (người dùng 2026-11-30: 13 trình cài cũ = 87 MB nằm lại).
    Trình cài / gói cập nhật bản <= bản đang chạy = đã cài xong (hoặc đã cũ), file tải dở (.part) và zip tạm của backend
    tải / FFmpeg. Giữ backup/ (quay về bản trước) và nhật ký. File đang mở (trình cài còn chạy) thì bỏ qua."""
    cur = _ver(installed())
    if not cur or not UPD_DIR.is_dir():
        return
    for f in UPD_DIR.iterdir():
        m = re.fullmatch(r"dytool-(?:Setup|app)-([\d.]+)\.(?:exe|zip)", f.name)
        old = bool(m) and _ver(m.group(1)) <= cur
        if old or f.suffix == ".part" or f.name in ("tdl.zip", "ffmpeg.zip"):
            try:
                f.unlink()
            except OSError:
                pass


def _drop_elevenlabs() -> None:
    """ElevenLabs đã gỡ khỏi dytool (0.6.13): xoá API key + trạng thái đăng nhập còn lại từ 0.6.12, hồ sơ trình duyệt
    đã đăng nhập ElevenLabs chuyển vào Thùng rác (khôi phục được 30 ngày ở trang Trình duyệt)."""
    data = ROOT / "data"
    for f in ("elevenlabs.json", "elevenlabs_login.json", "elevenlabs_login.log"):
        try:
            (data / f).unlink()
        except OSError:
            pass
    d = data / "elevenlabs"
    if not d.is_dir():
        return
    try:
        pid = str(json.loads((d / "browser.json").read_text("utf-8-sig")).get("profile_id") or "")
    except (OSError, ValueError):
        pid = ""
    if pid:
        try:
            from . import browser_mgr, browsers
            if (browsers.PROFILES_DIR / pid / "profile.json").exists() and browsers._valid_id(pid):
                browser_mgr.trash(pid)
        except Exception:
            return          # hồ sơ đang mở / mã lạ: để lần mở app sau
    shutil.rmtree(d, ignore_errors=True)


def start_background_checks() -> None:
    if _beta():
        return          # app beta: không tự cập nhật (dùng chung .venv / vendor / tools với app chính)
    _pick_up_result()
    _cleanup()
    threading.Thread(target=_drop_elevenlabs, daemon=True).start()
    if _checked.get("loop"):
        return
    _checked["loop"] = True

    def loop():
        while True:
            try:
                check()
            except Exception:
                pass
            time.sleep(600)
    threading.Thread(target=loop, daemon=True, name="dytool-updates").start()


def check_soon() -> None:
    """Chưa kiểm tra lần nào -> kiểm tra ở thread nền, không chặn trang."""
    if not _checked["at"] and not _checked.get("running") and not _beta():
        _checked["running"] = True

        def run():
            try:
                check(force=True)
            finally:
                _checked["running"] = False
        threading.Thread(target=run, daemon=True).start()


def checked_at() -> float:
    return _checked["at"]


def check_error() -> str | None:
    return _checked["error"]


# ================= kết quả lần cập nhật nhanh trước =================
_RESULT_MSG = {
    "timeout": "dytool cũ không thoát kịp",
    "move_failed": "không thay được file (đang bị khoá)",
    "sync_failed": "cài thư viện mới lỗi",
    "missing": "gói cập nhật thiếu file",
    "error": "lỗi bất ngờ khi áp bản mới",
}
_last_result: dict = {}


def _pick_up_result() -> None:
    """Mở app sau khi script áp bản mới chạy xong: ghi nhật ký 1 lần, dọn thư mục tạm."""
    r = _read_json(RESULT)
    if not r:
        return
    _last_result.clear()
    _last_result.update(r)
    try:
        RESULT.replace(UPD_DIR / "result.seen.json")
    except OSError:
        pass
    shutil.rmtree(STAGE, ignore_errors=True)
    try:
        st = type("L", (), {"log": staticmethod(log_hook or (lambda *a, **k: None))})
        if r.get("ok"):
            st.log(f"Đã cập nhật dytool {r.get('from')} → {r.get('version')} (cập nhật nhanh, không qua trình cài)")
        else:
            st.log(f"Cập nhật dytool lên {r.get('version')} không thành công: "
                   f"{_RESULT_MSG.get(r.get('code'), r.get('code'))} — đã giữ bản {r.get('from')}. "
                   "Chi tiết: data/updates/apply.log", "error")
    except Exception:
        pass


def last_result() -> dict:
    if not _last_result:
        r = _read_json(UPD_DIR / "result.seen.json")
        if r and time.time() - float(r.get("at") or 0) < 3 * 86400:
            _last_result.update(r)
    if _last_result:
        return {**_last_result, "text": _RESULT_MSG.get(_last_result.get("code"), _last_result.get("code") or "")}
    return {}


# ================= trạng thái cho trang =================
def _short_date(s: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else ""


def status() -> list[dict]:
    """Mỗi thành phần 1 dòng: {key, name, desc, cur, new, has_update, can, action, note, page, job}."""
    rows = []
    beta = _beta()

    def row(key, **kw):
        r = {"key": key, **PARTS[key], "cur": None, "new": None, "has_update": False, "can": False,
             "action": "Cập nhật", "note": "", "page": None, "job": _job.get(key), "confirm": ""}
        r.update(kw)
        if beta:
            r["can"] = False
            r["has_update"] = False
        rows.append(r)

    # dytool
    cur, new = installed(), _latest.get("dytool")
    j = _job.get("dytool")
    if j and j["state"] == "installing" and time.time() - j["at"] > 15 * 60:
        _set("dytool", "error", "bản mới chưa được áp sau 15 phút — xem data/updates/apply.log rồi thử lại")
    has = bool(cur and new and _ver(new["version"]) > _ver(cur))
    fast = bool(new and new.get("app") and new["app"]["sha256"])
    size = (new["app"] if fast else (new or {}).get("setup") or {}).get("size", 0) if new else 0
    row("dytool", cur=cur, new=new and new["version"], has_update=has, can=has, page=new and new["page"],
        note=("Cập nhật nhanh" if fast else "Qua trình cài") if has else "",
        notes=new and new.get("notes"), size_mb=round(size / 1048576, 1) if size else None,
        confirm=(f"dytool sẽ đóng, áp bản {new['version']} rồi tự mở lại (khoảng 1 phút). Việc đang làm dở sẽ làm lại "
                 "sau. Cập nhật ngay?") if has else "")

    # backend tải Douyin
    cur_t, new_t = _tdl_installed(), _latest.get("tdl")
    if not cur_t:
        row("tdl", note="Chưa cài", page=new_t and new_t["page"])
    else:
        known = bool(cur_t.get("sha"))
        has = bool(new_t and known and new_t["sha"] != cur_t["sha"])
        row("tdl", cur=(cur_t["sha"][:7] + (" · " + _short_date(cur_t.get("date")) if cur_t.get("date") else ""))
            if known else "không rõ bản", new=new_t and f"{new_t['sha'][:7]} · {_short_date(new_t['date'])}",
            has_update=has, can=bool(new_t) and (has or not known), page=new_t and new_t["page"],
            note=(new_t or {}).get("msg", "") if has else "",
            action="Cập nhật" if has else "Tải lại bản mới nhất",
            confirm="douyinDownloader sẽ tắt vài phút trong lúc cập nhật. Tiếp tục?")

    # nhân trình duyệt
    try:
        cur_s = _browser_installed()
    except Exception:
        cur_s = None
    new_s = _latest.get("browser")
    has = bool(cur_s and new_s and new_s.get("version") and new_s["version"] != cur_s)
    row("browser", cur=cur_s, new=new_s and new_s.get("version"), has_update=has, can=has or not cur_s,
        page=new_s and new_s.get("page"), action="Cập nhật" if cur_s else "Tải nhân",
        note="" if cur_s else "Chưa có trên máy")

    # FFmpeg
    ff, new_f = _ffmpeg_installed(), _latest.get("ffmpeg")
    stale = False
    if new_f and ff["managed"]:
        try:
            stale = not ff["date"] or (time.mktime(time.strptime(new_f["date"], "%Y-%m-%d"))
                                       - time.mktime(time.strptime(ff["date"], "%Y-%m-%d"))) > FFMPEG_STALE_DAYS * 86400
        except ValueError:
            stale = False
    row("ffmpeg", cur=("đang kiểm tra…" if ff.get("checking") else ff["version"] or "chưa có") + (f" · {_short_date(ff['date'])}" if ff["date"] else ""),
        new=new_f and f"bản {_short_date(new_f['date'])}", has_update=stale and bool(ff["date"]),
        can=bool(new_f and new_f.get("sha256")) and sys.platform == "win32", page=new_f and new_f.get("page"),
        action="Cập nhật" if stale else "Tải lại bản mới nhất",
        note="" if ff["managed"] else ("Đang dùng bản ngoài dytool"
                                        if ff["version"] else ""),
        confirm="Tải FFmpeg mới (~200 MB) vào tools\\ffmpeg?")

    # AI CLI (chỉ CLI dytool tự cài)
    from . import ai
    for p in ("claude", "codex", "gemini"):
        v = _ai_pkg_version(p)
        if not v:
            continue
        aj = ai._jobs.get(p)
        job = None
        if aj:
            job = {"state": {"installing": "installing"}.get(aj["state"], aj["state"]), "msg": aj["msg"],
                   "pct": None, "at": aj["at"]}
        n = _latest.get(f"ai-{p}")
        has = bool(n and n.get("version") and _ver(n["version"]) > _ver(v))
        row(f"ai-{p}", cur=v, new=n and n.get("version"), has_update=has, can=has, page=n and n.get("page"), job=job)

    # model giọng nói (ghim bản)
    try:
        from . import voice_model
        vs = voice_model.state()
        ph = vs.get("phase")
        txt = {"ready": "đã có", "missing": "chưa tải", "error": "tải lỗi"}.get(ph, "đang tải")
        pct = int(vs.get("done", 0) * 100 / max(1, vs.get("total", 1))) if ph in ("downloading", "verifying") else None
        row("voice", cur=txt, new="bản cố định", can=ph in ("missing", "error"), action="Tải model",
            job={"state": "downloading", "msg": f"Đang tải model {pct}%", "pct": pct, "at": time.time()}
            if pct is not None else None)
    except Exception:
        pass

    # thư viện Python
    row("libs", cur="GPU (CUDA)" if _torch_variant() == "gpu" else "CPU", new="theo dytool",
        can=sys.platform == "win32", action="Cài đặt lại thư viện",
        confirm="Mở cửa sổ cài đặt lại thư viện? dytool sẽ đóng trong lúc cài rồi tự mở lại.")
    return rows


_pend: dict = {"at": 0.0, "n": 0, "busy": False}


def pending() -> int:
    """Số thành phần có bản mới — trả số đã nhớ NGAY, tính lại ở luồng nền ≤ 1 lần / 20 s (nằm trên đường vẽ mọi trang +
    thanh Chạy tự động 3 s / lần; status() đọc nhiều file + manifest, không được chờ lúc máy bận)."""
    with _bg_lock:
        start = time.time() - _pend["at"] >= 20 and not _pend["busy"]
        if start:
            _pend["busy"] = True
    if start:
        def bg():
            try:
                _pend["n"] = sum(1 for r in status() if r["has_update"])
            except Exception:
                pass
            finally:
                _pend.update(at=time.time(), busy=False)
        threading.Thread(target=bg, daemon=True, name="dytool-upd-pending").start()
    return _pend["n"]


def busy() -> bool:
    return _all["running"] or any(j and j["state"] in ("downloading", "installing") for j in _job.values())


# ================= việc nặng: giữ khoá worker =================
class _Hold:
    """Giữ khoá `_busy` của worker (không chạy song song tải / edit / đăng). Đang bận thì chờ tối đa `wait` giây."""

    def __init__(self, worker, wait: float = 5):
        self.w, self.wait, self.ok = worker, wait, False

    def __enter__(self):
        lk = getattr(self.w, "_busy", None)
        if lk is None:
            self.ok = True
            return self
        self.ok = lk.acquire(timeout=self.wait)
        if not self.ok:
            raise RuntimeError("dytool đang tải / edit / đăng video — đợi xong việc đó rồi cập nhật")
        return self

    def __exit__(self, *a):
        lk = getattr(self.w, "_busy", None)
        if lk is not None and self.ok:
            lk.release()


# Link tải chỉ được trỏ vào đúng kho GitHub của từng thành phần: link + mã SHA256 có thể cùng đến từ Worker
# (dytool.no1td.app) -> Worker / tên miền bị chiếm cũng không đưa được file của kho khác (review 2026-12-02)
ALLOWED_DL = (f"https://github.com/{REPO}/releases/download/",
              "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/",
              f"https://codeload.github.com/{TDL_REPO}/zip/")


def _download(part: str, url: str, sha256: str, dest: Path, label: str, size: int = 0) -> Path:
    """Tải có tiến độ. sha256 rỗng = không có mã để đối chiếu (chỉ dùng cho mã nguồn codeload của GitHub)."""
    if not url.startswith(ALLOWED_DL) or ".." in url:
        raise RuntimeError(f"Link tải {label} không thuộc kho GitHub của nó — không tải ({url[:120]})")
    if not sha256 and not url.startswith(f"https://codeload.github.com/{TDL_REPO}/zip/"):
        raise RuntimeError(f"Bản phát hành không có mã SHA256 cho {label} — không cài")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    t0 = time.time()
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=httpx.Timeout(60, connect=15),
                          headers={"User-Agent": "dytool-updater"}) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or size or 0)
            got = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    speed = got / max(0.5, time.time() - t0) / 1048576
                    _set(part, "downloading",
                         f"Đang tải {label} {got / 1048576:.1f}" + (f"/{total / 1048576:.0f}" if total else "")
                         + f" MB · {speed:.1f} MB/s", got * 100 // total if total else None)
        if sha256 and h.hexdigest() != sha256:
            raise RuntimeError(f"{label} tải về không khớp mã SHA256 GitHub công bố — đã xoá, không cài")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def _safe_extract(zf: zipfile.ZipFile, dest: Path) -> None:
    base = dest.resolve()
    for n in zf.namelist():
        t = (dest / n).resolve()
        if t != base and base not in t.parents:
            raise RuntimeError(f"gói có đường dẫn lạ: {n}")
    zf.extractall(dest)


def _uv() -> str:
    from . import portable
    c = portable.uv_exe()
    if c:
        return c
    raise RuntimeError("không thấy uv (công cụ cài thư viện) — chạy Cài đặt lại thư viện")


def _uv_env() -> dict:
    env = dict(os.environ)
    env["UV_PYTHON_INSTALL_DIR"] = str(ROOT / ".python")
    env["UV_PYTHON_INSTALL_BIN"] = "0"
    env.pop("VIRTUAL_ENV", None)
    return env


# ---------- dytool ----------
def busy_reason(app: str = "dytool") -> str | None:
    from . import progress
    task = progress.STATE.get("task")
    if task and task.get("kind") == "upload":
        return "đang đăng 1 video — cập nhật lúc này (đóng app) có thể làm bài bị đăng dở / đăng trùng, đợi xong"
    from . import edit_app              # không tắt ngang lúc dytool Edit đang xuất video
    if why := edit_app.busy():
        return f"{why} — chờ xong rồi cập nhật"
    return None


def _lock_norm(text: str) -> str:
    """uv.lock bỏ dòng phiên bản của chính dytool (đổi mỗi bản) -> so được thư viện có đổi không."""
    return re.sub(r'(name = "dytool"\r?\nversion = )"[^"]*"', r'\1""', text)


def _apply_dytool_fast(info: dict, worker=None) -> None:
    a = info["app"]
    if not re.fullmatch(r"[0-9a-f]{64}", a["sha256"] or ""):
        raise RuntimeError("bản phát hành không công bố mã SHA256 cho gói cập nhật — không cài")
    if not re.match(APP_ASSET, a.get("file") or ""):      # tên lấy từ Worker dự phòng: chặn đường dẫn lạ
        raise RuntimeError(f"tên gói cập nhật lạ: {a.get('file')!r} — không cài")
    z = _download("dytool", a["url"], a["sha256"], UPD_DIR / a["file"], "gói cập nhật", a["size"])
    _set("dytool", "installing", "Đang kiểm tra gói cập nhật…")
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)
    with zipfile.ZipFile(z) as zf:
        _safe_extract(zf, STAGE)
    z.unlink(missing_ok=True)
    pp = STAGE / "pyproject.toml"
    if not (STAGE / "dytool" / "__init__.py").exists() or not pp.exists():
        raise RuntimeError("gói cập nhật thiếu file — không cài")
    m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pp.read_text("utf-8"))
    if not m or m.group(1) != info["version"]:
        raise RuntimeError(f"gói cập nhật ghi phiên bản {m and m.group(1)}, khác {info['version']} — không cài")
    try:
        libs_changed = _lock_norm((STAGE / "uv.lock").read_text("utf-8")) != _lock_norm((ROOT / "uv.lock").read_text("utf-8"))
    except OSError:
        libs_changed = True
    script = STAGE / "scripts" / "apply_update.ps1"
    if not script.exists():
        script = ROOT / "scripts" / "apply_update.ps1"
    run = UPD_DIR / "apply_update.ps1"          # chạy bản chép: scripts/ sắp bị thay
    shutil.copy(script, run)
    release = _hold_for_quit(worker)
    try:
        _launch_fast(info, run, libs_changed)
    except Exception:
        release()
        raise


def _launch_fast(info: dict, run: Path, libs_changed: bool) -> None:
    plan = {"root": str(ROOT), "stage": str(STAGE), "version": info["version"], "from": installed(),
            "pid": os.getpid(), "uv": _uv(), "variant": _torch_variant(),
            "relaunch": (ROOT / "dytool.exe").exists() and sys.platform == "win32"}
    _write_json(UPD_DIR / "apply.json", plan)
    RESULT.unlink(missing_ok=True)
    _set("dytool", "installing", "Đang khởi động lại để áp bản mới" + (" (cài thêm thư viện mới, có thể mất vài phút)"
                                                                       if libs_changed else "") + "…")
    args = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", str(run), "-Plan", str(UPD_DIR / "apply.json")]
    if sys.platform == "win32":
        # qua `cmd /c start`: cmd thoát ngay -> script KHÔNG còn là con của app. Lúc thoát app tắt cả cây tiến trình con
        # (services.kill_children theo PID cha) -> mở thẳng thì script bị tắt theo, bản mới không bao giờ được áp
        subprocess.Popen(["cmd.exe", "/c", "start", "", "/min", *args], cwd=str(UPD_DIR),
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP, close_fds=True)
    else:
        subprocess.Popen(args, cwd=str(UPD_DIR), close_fds=True)
    time.sleep(1.5)                       # trang kịp nhận "đang khởi động lại"
    hook = quit_hook
    if hook:
        try:
            hook()
            return
        except Exception:
            pass
    # không có cửa sổ app (chạy `dytool ui`): script tự đóng tiến trình còn lại sau khi chờ


def _apply_dytool_installer(info: dict, worker=None) -> None:
    a = info.get("setup")
    if not a or not re.fullmatch(r"[0-9a-f]{64}", a["sha256"] or ""):
        raise RuntimeError("bản phát hành không có file cài kèm mã SHA256 — không cài")
    if not re.match(SETUP_ASSET, a.get("file") or ""):
        raise RuntimeError(f"tên file cài lạ: {a.get('file')!r} — không cài")
    exe = _download("dytool", a["url"], a["sha256"], UPD_DIR / a["file"], "trình cài", a["size"])
    release = _hold_for_quit(worker)    # app sắp bị trình cài đóng: giữ khoá tới lúc thoát
    _set("dytool", "installing", "Đang mở trình cài — dytool sẽ tự đóng rồi mở lại khi cài xong")
    args = [str(exe), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH",
            f"/LOG={UPD_DIR / 'dytool-update.log'}"]
    try:
        if sys.platform == "win32":
            # qua `cmd /c start`: trình cài không còn là con của app -> không bị đóng theo cây tiến trình của app
            subprocess.Popen(["cmd.exe", "/c", "start", "", *args],
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                             close_fds=True)
        else:
            subprocess.Popen(args, close_fds=True)
    except Exception:
        release()
        raise
    # trình cài không đóng được dytool (bị huỷ, lỗi quyền…): sau 15 phút nhả khoá để worker làm việc lại
    t = threading.Timer(900, release)
    t.daemon = True
    t.start()


def _do_dytool(worker) -> None:
    info = _latest["dytool"]
    if info.get("app") and info["app"].get("sha256"):
        _apply_dytool_fast(info, worker)
    else:
        _apply_dytool_installer(info, worker)


def _hold_for_quit(worker):
    """Ngay trước khi đóng app để áp bản mới: giữ khoá `_busy` (không việc đăng nào bắt đầu được nữa) và kiểm tra lại
    không có bài đang đăng — lúc bấm Cập nhật thì rảnh, nhưng tải gói mất vài phút, trong lúc đó worker có thể đã nhận
    1 bài (review 2026-12-02). Chờ bài đang đăng xong tối đa 15 phút. Trả hàm nhả khoá (gọi khi áp bản mới lỗi)."""
    lk = getattr(worker, "_busy", None)
    if lk is not None:
        _set("dytool", "installing", "Chờ việc đang làm xong rồi khởi động lại…")
        if not lk.acquire(timeout=900):
            raise RuntimeError("dytool vẫn đang tải / edit / đăng video sau 15 phút — cập nhật lại sau")
    why = busy_reason()
    if why:
        if lk is not None:
            lk.release()
        raise RuntimeError(why)
    return (lambda: lk.release()) if lk is not None else (lambda: None)


# ---------- backend tải Douyin ----------
def _do_tdl(worker) -> None:
    from . import services
    info = _latest.get("tdl") or _fetch_tdl()
    sha = info["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("mã commit lạ")
    z = _download("tdl", f"https://codeload.github.com/{TDL_REPO}/zip/{sha}", "",
                  UPD_DIR / "tdl.zip", "douyinDownloader")
    with _Hold(worker, wait=120):
        _set("tdl", "installing", "Đang giải nén…")
        new = VENDOR.with_name("TikTokDownloader.new")
        old = VENDOR.with_name("TikTokDownloader.old")
        unz = UPD_DIR / "tdl-unzip"
        for d in (new, unz):
            shutil.rmtree(d, ignore_errors=True)
        with zipfile.ZipFile(z) as zf:
            _safe_extract(zf, unz)
        z.unlink(missing_ok=True)
        top = next((p for p in unz.iterdir() if p.is_dir() and (p / "main.py").exists()), None)
        if not top:
            raise RuntimeError("mã nguồn tải về không có main.py")
        shutil.move(str(top), str(new))
        shutil.rmtree(unz, ignore_errors=True)
        if (new / "uv.lock").exists():      # uv.lock của dự án trỏ mirror Trung Quốc (403) -> giải lại bằng PyPI
            (new / "uv.lock").replace(new / "uv.lock.mirror-bak")
        if (VENDOR / "Volume").exists():
            shutil.copytree(VENDOR / "Volume", new / "Volume", dirs_exist_ok=True)
        _set("tdl", "installing", "Đang tắt douyinDownloader…")
        if services._proc is not None and services._proc.poll() is None:
            try:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(services._proc.pid)], capture_output=True, timeout=15)
            except Exception:
                pass
        services.kill_port_owner(5555)
        time.sleep(2)
        shutil.rmtree(old, ignore_errors=True)
        venv_moved = False
        if (VENDOR / ".venv").exists():
            (VENDOR / ".venv").replace(new / ".venv")
            venv_moved = True
        VENDOR.replace(old)
        try:
            new.replace(VENDOR)
        except OSError:             # đổi tên bản mới lỗi (file bị khoá): trả bản cũ + .venv về chỗ
            old.replace(VENDOR)
            if venv_moved and (new / ".venv").exists() and not (VENDOR / ".venv").exists():
                (new / ".venv").replace(VENDOR / ".venv")
            raise
        _set("tdl", "installing", "Đang cài thư viện của douyinDownloader…")
        try:
            p = subprocess.run([_uv(), "sync", "--python", "3.12", "--default-index", "https://pypi.org/simple"],
                               cwd=str(VENDOR), env=_uv_env(), capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=1800)
            err = "" if p.returncode == 0 else (" | ".join((p.stderr or p.stdout or "").strip().splitlines()[-2:])
                                                or f"uv sync thoát mã {p.returncode}")
        except Exception as e:      # hết giờ / không chạy được / không tìm thấy uv: vẫn phải trả bản cũ
            err = f"{type(e).__name__}: {e}"
        if err:
            # trả bản cũ (kèm .venv cũ) về chỗ
            VENDOR.replace(new)
            old.replace(VENDOR)
            if venv_moved and (new / ".venv").exists() and not (VENDOR / ".venv").exists():
                (new / ".venv").replace(VENDOR / ".venv")
            shutil.rmtree(new, ignore_errors=True)
            raise RuntimeError(f"cài thư viện backend lỗi, đã giữ bản cũ: {err[:200]}")
        _write_json(TDL_REV, {"sha": sha, "date": info.get("date", ""), "at": time.time()})
        shutil.rmtree(old, ignore_errors=True)
    _set("tdl", "done", f"Đã cập nhật lên {sha[:7]} — backend tự bật lại khi cần")


# ---------- nhân trình duyệt ----------
def _do_browser(worker) -> None:
    from . import browsers
    if getattr(browsers, "_opened", None):
        raise RuntimeError("đang mở trình duyệt từ trang Trình duyệt — đóng hết rồi cập nhật")
    with _Hold(worker, wait=120):
        _set("browser", "downloading", "Đang tải nhân trình duyệt (~200 MB)…")
        browsers.install_engine()
    _set("browser", "done", f"Nhân trình duyệt: {_browser_installed() or 'xong'}")


# ---------- FFmpeg ----------
def _do_ffmpeg(worker) -> None:
    info = _latest.get("ffmpeg") or _fetch_ffmpeg()
    if not re.fullmatch(r"[0-9a-f]{64}", info.get("sha256") or ""):
        raise RuntimeError("bản FFmpeg không công bố mã SHA256 — không cài")
    z = _download("ffmpeg", info["url"], info["sha256"], UPD_DIR / "ffmpeg.zip", "FFmpeg", info.get("size", 0))
    with _Hold(worker, wait=120):
        _set("ffmpeg", "installing", "Đang giải nén…")
        unz = ROOT / "tools" / "ffmpeg-tmp"
        shutil.rmtree(unz, ignore_errors=True)
        with zipfile.ZipFile(z) as zf:
            _safe_extract(zf, unz)
        z.unlink(missing_ok=True)
        exe = next(unz.rglob("ffmpeg.exe"), None)
        if not exe:
            raise RuntimeError("gói FFmpeg không có ffmpeg.exe")
        top = exe.parent.parent
        old = ROOT / "tools" / "ffmpeg.old"
        shutil.rmtree(old, ignore_errors=True)
        if FFMPEG_DIR.exists():
            FFMPEG_DIR.replace(old)
        try:
            top.replace(FFMPEG_DIR)
        except OSError:
            if old.exists():
                old.replace(FFMPEG_DIR)
            raise
        _write_json(FFMPEG_REV, {"date": info["date"], "at": time.time()})
        shutil.rmtree(unz, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        bin_ = str(FFMPEG_DIR / "bin")
        if bin_.lower() not in os.environ.get("PATH", "").lower():
            os.environ["PATH"] = bin_ + os.pathsep + os.environ.get("PATH", "")
    _ff_cache["at"] = 0
    _set("ffmpeg", "done", f"Đã cập nhật FFmpeg bản {_short_date(info['date'])}")


# ---------- AI CLI ----------
def _do_ai(provider: str) -> None:
    from . import ai
    ai.install(provider)
    while True:                               # chạy tuần tự khi "Cập nhật tất cả"
        j = ai._jobs.get(provider)
        if not j or j["state"] != "installing":
            break
        time.sleep(1)
    j = ai._jobs.get(provider) or {}
    if j.get("state") == "error":
        raise RuntimeError(j.get("msg") or "npm lỗi")


# ================= bắt đầu =================
def _runner(key: str, worker):
    if key == "dytool":
        return lambda: _do_dytool(worker)
    if key == "tdl":
        return lambda: _do_tdl(worker)
    if key == "browser":
        return lambda: _do_browser(worker)
    if key == "ffmpeg":
        return lambda: _do_ffmpeg(worker)
    if key.startswith("ai-"):
        return lambda: _do_ai(key[3:])
    if key == "voice":
        def v():
            from . import voice_model
            voice_model.ensure_background()
        return v
    return None


def _refuse(key: str) -> str | None:
    if _beta():
        return "App beta không tự cập nhật — cập nhật bằng scripts\\beta.ps1"
    if key not in PARTS:
        return "không rõ thành phần"
    if key == "dytool":
        info = _latest.get("dytool")
        cur = installed()
        if not info:
            return "chưa kiểm tra được bản mới — bấm Kiểm tra lại"
        if cur and _ver(info["version"]) <= _ver(cur):
            return f"đang dùng bản mới nhất ({cur})"
        return busy_reason()
    if key == "ffmpeg" and sys.platform != "win32":
        return "chỉ cập nhật FFmpeg trên Windows"
    return None


def start(key: str, worker=None) -> str | None:
    """Bắt đầu cập nhật 1 thành phần ở thread nền. Trả về lý do từ chối (None = đã bắt đầu)."""
    why = _refuse(key)
    if why:
        return why
    fn = _runner(key, worker)
    if not fn:
        return "thành phần này không cập nhật trong app"
    with _lock:      # nhận việc nguyên tử: 2 lần bấm sát nhau không chạy 2 lượt
        j = _job.get(key)
        if j and j["state"] in ("downloading", "installing"):
            return "đang cập nhật rồi"
        if _all["running"]:     # "Cập nhật tất cả" đang chạy: không chạy chồng cùng thành phần / cùng thư mục
            return "đang cập nhật tất cả — chờ xong rồi thử lại"
        _set(key, "downloading", "Đang chuẩn bị…", None)

    def run():
        try:
            fn()
            if key.startswith("ai-") or key == "voice":
                _job.pop(key, None)
        except Exception as e:
            _set(key, "error", str(e)[:300])
    threading.Thread(target=run, daemon=True, name=f"update-{key}").start()
    return None


def start_all(worker=None) -> str | None:
    """Cập nhật lần lượt mọi thành phần có bản mới; dytool (khởi động lại app) để cuối."""
    if _beta():
        return "App beta không tự cập nhật"
    rows = [r for r in status() if r["has_update"] and r["can"]]
    if not rows:
        return "mọi thành phần đã là bản mới nhất"
    keys = [r["key"] for r in rows if r["key"] != "dytool"] + [r["key"] for r in rows if r["key"] == "dytool"]
    if "dytool" in keys and busy_reason():
        return busy_reason()
    with _lock:         # nhận việc nguyên tử: bấm "Cập nhật tất cả" 2 lần sát nhau không chạy 2 lượt
        if _all["running"] or busy():
            return "đang cập nhật rồi"
        _all["running"] = True

    def run():
        try:
            for k in keys:
                if _refuse(k):
                    continue
                fn = _runner(k, worker)
                _set(k, "downloading", "Đang chuẩn bị…", None)
                try:
                    fn()
                    if k.startswith("ai-"):
                        _job.pop(k, None)
                except Exception as e:
                    _set(k, "error", str(e)[:300])
        finally:
            _all["running"] = False
    threading.Thread(target=run, daemon=True, name="update-all").start()
    return None
