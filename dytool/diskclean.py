"""Cài đặt › Dung lượng: đo thư mục cài + dọn những thứ xoá được mà không mất gì quan trọng (người dùng 2026-12-04).

Chỉ dọn thứ tải / tạo lại được hoặc không dùng tới:
- model Whisper KHÔNG phải bản lồng tiếng dùng (small + `whisper_model` trong config) — chỉ tab Giọng → chữ dùng
  medium, chọn lại thì tự tải lại;
- bộ nhớ đệm của hồ sơ trình duyệt (Cache, Code Cache, GPUCache…) — cookie / đăng nhập giữ nguyên; hồ sơ đang mở bỏ qua;
- thùng rác hồ sơ trình duyệt (xoá hẳn, không khôi phục được);
- ffplay.exe + tài liệu HTML của FFmpeg (dytool không dùng);
- bộ nhớ tạm npm (cài AI CLI);
- bản sao dữ liệu cũ `data.bak*` ở thư mục cài.
Đo + dọn chạy ở luồng nền; trang chỉ đọc `snapshot()`.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# thư mục đệm trong hồ sơ Chromium — xoá được, trình duyệt tự tạo lại (đường dẫn tương đối kiểu "Default/Cache")
BROWSER_CACHE = ("Cache", "Code Cache", "GPUCache", "GrShaderCache", "GraphiteDawnCache", "ShaderCache",
                 "DawnGraphiteCache", "DawnWebGPUCache")
SW_CACHE = ("CacheStorage", "ScriptCache")     # nằm trong "Service Worker"

_lock = threading.Lock()
_state: dict = {"state": "idle", "items": [], "total": None, "at": 0, "msg": "", "err": False}


def _size(p: Path) -> int:
    if p.is_file():
        try:
            return p.stat().st_size
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(p):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def _hf_hub() -> Path:
    home = os.environ.get("HF_HOME")
    return (Path(home) if home else Path.home() / ".cache" / "huggingface") / "hub"


def _whisper_keep(cfg: dict | None) -> set[str]:
    keep = {"small"}
    try:
        m = (cfg or {}).get("edit", {}).get("subtitles", {}).get("whisper_model")
        if m:
            keep.add(str(m))
    except AttributeError:
        pass
    return keep


def _browser_caches() -> list[Path]:
    from . import browsers
    out: list[Path] = []
    prof = browsers.PROFILES_DIR
    if not prof.is_dir():
        return out
    for d in prof.iterdir():
        if not d.is_dir() or browsers.is_running(d.name):
            continue
        for root, dirs, _files in os.walk(d):
            r = Path(root)
            for name in list(dirs):
                if name in BROWSER_CACHE or (name in SW_CACHE and r.name == "Service Worker"):
                    out.append(r / name)
                    dirs.remove(name)       # không đi vào trong
    return out


def _items(cfg: dict | None) -> list[dict]:
    """Danh sách thứ dọn được: {key, label, paths}. Chỉ những thứ đang có trên máy."""
    items: list[dict] = []
    hub = _hf_hub()
    if hub.is_dir():
        keep = _whisper_keep(cfg)
        for d in sorted(hub.glob("models--Systran--faster-whisper-*")):
            name = d.name.rsplit("faster-whisper-", 1)[1]
            if name not in keep:
                items.append({"key": f"whisper-{name}", "label": f"Model Whisper {name} (tab Giọng → chữ)",
                              "paths": [d]})
    caches = _browser_caches()
    if caches:
        items.append({"key": "browser-cache", "label": "Bộ nhớ đệm của hồ sơ trình duyệt", "paths": caches})
    from . import browser_mgr
    if browser_mgr.TRASH.is_dir() and any(browser_mgr.TRASH.iterdir()):
        items.append({"key": "browser-trash", "label": "Thùng rác hồ sơ trình duyệt", "paths": [browser_mgr.TRASH]})
    ff = ROOT / "tools" / "ffmpeg"
    extra = [p for p in (ff / "bin" / "ffplay.exe", ff / "doc") if p.exists()]
    if extra:
        items.append({"key": "ffplay", "label": "ffplay + tài liệu FFmpeg (không dùng)", "paths": extra})
    npm = ROOT / ".cache" / "npm"      # chỉ thư mục portable.py đặt — biến môi trường có thể trỏ vào nơi khác
    if npm.is_dir():
        items.append({"key": "npm-cache", "label": "Bộ nhớ tạm npm", "paths": [npm]})
    baks = sorted(p for p in ROOT.glob("data.bak*") if p.is_dir())
    if baks:
        items.append({"key": "data-bak", "label": "Bản sao dữ liệu cũ (" + ", ".join(p.name for p in baks) + ")",
                      "paths": baks})
    return items


UNCHECKED = ("data-bak", "browser-trash")      # mặc định không tick (giao diện + số trên nút Dọn)


def _under(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _scan(cfg: dict | None) -> None:
    items = _items(cfg)
    for it in items:
        it["size"] = sum(_size(p) for p in it["paths"])
    items = [it for it in items if it["size"] > 0]
    with _lock:
        _state.update(items=[{k: it[k] for k in ("key", "label", "size")} for it in items], at=time.time())
    total = _size(ROOT)
    with _lock:
        _state.update(total=total)


def _run(fn, *args) -> None:
    try:
        fn(*args)
    except Exception as e:      # noqa: BLE001 — hiện lỗi trên trang
        with _lock:
            _state.update(msg=f"Lỗi: {type(e).__name__}: {e}", err=True)
    finally:
        with _lock:
            _state["state"] = "idle"


def scan(cfg: dict | None) -> None:
    """Đo lại ở nền (đang đo / đang dọn thì thôi)."""
    with _lock:
        if _state["state"] != "idle":
            return
        _state.update(state="scanning", total=None, msg="", err=False)
    threading.Thread(target=_run, args=(_scan, cfg), name="diskclean", daemon=True).start()


def _rm(p: Path) -> None:
    if not _under(p, ROOT) and not _under(p, _hf_hub()):
        return                  # chốt chặn: chỉ xoá trong thư mục cài / bộ nhớ model
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        try:
            p.unlink()
        except OSError:
            pass


def _clean(keys: set[str], cfg: dict | None) -> None:
    items = [it for it in _items(cfg) if it["key"] in keys]
    before = sum(_size(p) for it in items for p in it["paths"])
    for it in items:
        for p in it["paths"]:
            _rm(p)
    after = sum(_size(p) for it in items for p in it["paths"])
    freed = before - after
    msg = f"Đã giải phóng {fmt(freed)}"
    if after > 1024 * 1024:
        msg += f" · còn {fmt(after)} đang được dùng, chưa xoá được"
    with _lock:
        _state.update(msg=msg, err=False)
    _scan(cfg)


def clean(keys: list[str], cfg: dict | None) -> bool:
    with _lock:
        if _state["state"] != "idle":
            return False
        _state.update(state="cleaning", msg="", err=False)
    threading.Thread(target=_run, args=(_clean, set(keys), cfg), name="diskclean", daemon=True).start()
    return True


def snapshot() -> dict:
    with _lock:
        s = dict(_state)
        s["items"] = [dict(i) for i in _state["items"]]
    s["rows"] = s["items"]
    s["unchecked"] = UNCHECKED
    s["freeable"] = sum(i["size"] for i in s["items"] if i["key"] not in UNCHECKED)
    return s


def fmt(n: int | None) -> str:
    if n is None:
        return "…"
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB".replace(".", ",")
    return f"{max(n, 0) / 1024 ** 2:.0f} MB"
