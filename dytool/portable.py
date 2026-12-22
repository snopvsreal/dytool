"""Gói gọn dytool trong 1 thư mục (người dùng 2026-12-04: "trong 1 thư mục phải bao gồm hết tất cả").

Bản ĐÃ CÀI (thư mục có dytool.exe — không áp cho thư mục mã nguồn khi phát triển) đặt mọi thứ dytool tự tải vào thư
mục cài, không rải ra AppData / ~\\.cache:
- Python 3.12 (uv)           -> .python\\           (UV_PYTHON_INSTALL_DIR)
- uv                         -> tools\\uv\\uv.exe    (UV_INSTALL_DIR)
- bộ nhớ tạm uv / npm         -> .cache\\uv, .cache\\npm
- model HuggingFace / torch  -> .cache\\huggingface, .cache\\torch (Whisper, Demucs, nhận giọng nam / nữ)
Biến môi trường đặt ngay lúc nạp gói dytool (dytool/__init__.py) -> mọi tiến trình con (máy chủ giọng nói, Demucs,
backend tải Douyin, uv) dùng theo. `migrate()` (chạy nền lúc mở app) chép những thứ bản cài cũ đã để ngoài vào thư mục
cài: Python mà các .venv đang dùng (rồi sửa pyvenv.cfg — lần mở sau chạy bằng Python trong thư mục), uv.exe, model
HuggingFace dytool dùng. Bản ngoài KHÔNG bị xoá (có thể chương trình khác đang dùng).
Không gói được: WebView2 / Visual C++ Runtime (thành phần Windows), phiên đăng nhập của Claude / Codex / Antigravity CLI
(~\\.claude, ~\\.codex, ~\\.gemini — dùng chung với chính các CLI đó).
"""
from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
UV_DIR = ROOT / "tools" / "uv"
PY_DIR = ROOT / ".python"
# model HuggingFace dytool dùng (tên thư mục trong hub/) — chỉ chép những thứ này từ bộ nhớ chung
HF_MODELS = ("models--Systran--faster-whisper-", "models--adefossez--HTDemucs", "models--JaesungHuh--voice-gender-classifier")

_orig: dict[str, str | None] = {}


def installed() -> bool:
    return (ROOT / "dytool.exe").is_file()


def apply() -> None:
    """Đặt biến môi trường cho bản đã cài (gọi 1 lần lúc nạp gói)."""
    if not installed() and not _orig:
        # chạy từ mã nguồn: setup_app.ps1 đã để model ở .cache\huggingface của thư mục này -> dùng, đừng tải lại sang ổ C
        if (CACHE / "huggingface").is_dir():
            os.environ.setdefault("HF_HOME", str(CACHE / "huggingface"))
        return
    if _orig:
        return
    env = {
        "UV_PYTHON_INSTALL_DIR": str(PY_DIR), "UV_PYTHON_INSTALL_BIN": "0", "UV_INSTALL_DIR": str(UV_DIR),
        "UV_NO_MODIFY_PATH": "1", "UV_CACHE_DIR": str(CACHE / "uv"),
        "HF_HOME": str(CACHE / "huggingface"), "TORCH_HOME": str(CACHE / "torch"),
        "npm_config_cache": str(CACHE / "npm"),
    }
    for k, v in env.items():
        _orig[k] = os.environ.get(k)
        os.environ[k] = v
    os.environ["PATH"] = str(UV_DIR) + os.pathsep + os.environ.get("PATH", "")


def uv_exe() -> str | None:
    p = UV_DIR / "uv.exe"
    if p.is_file():
        return str(p)
    for c in (shutil.which("uv"), str(Path.home() / ".local" / "bin" / "uv.exe")):
        if c and Path(c).is_file():
            return c
    return None


def _copy_dir(src: Path, dest: Path) -> bool:
    """Chép cả thư mục vào chỗ tạm rồi đổi tên (đứt giữa chừng không để lại bản dở)."""
    if dest.exists():
        return False
    tmp = dest.with_name(dest.name + ".copying")
    dest.parent.mkdir(parents=True, exist_ok=True)     # bản cài mới có thể chưa có .python / .cache\huggingface\hub
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp, symlinks=False)
    tmp.rename(dest)
    return True


def _under(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def _move_python(log) -> None:
    for venv in (ROOT / ".venv", ROOT / "vendor" / "TikTokDownloader" / ".venv"):
        cfg = venv / "pyvenv.cfg"
        if not cfg.is_file():
            continue
        lines = cfg.read_text(encoding="utf-8").splitlines()
        home = next((ln.split("=", 1)[1].strip() for ln in lines if ln.split("=", 1)[0].strip() == "home"), "")
        if not home or _under(Path(home), ROOT):
            continue
        src = Path(home)
        # uv đặt Python ở <thư mục cài python>\cpython-3.12.x-…\ (home có thể là thư mục đó hoặc Scripts / bin con)
        top = next((p for p in [src, *src.parents] if p.name.lower().startswith("cpython-")), None)
        if top is None or not top.is_dir():
            continue
        dest_top = PY_DIR / top.name
        if _copy_dir(top, dest_top):
            log(f"Đã chép Python {top.name} vào thư mục cài")
        new_home = dest_top / src.relative_to(top)
        out = [f"home = {new_home}" if ln.split("=", 1)[0].strip() == "home" else ln for ln in lines]
        cfg.write_text("\n".join(out) + "\n", encoding="utf-8")
        log(f"{venv.relative_to(ROOT)} dùng Python trong thư mục cài từ lần mở sau")


def _move_uv(log) -> None:
    if (UV_DIR / "uv.exe").is_file():
        return
    src = next((Path(c) for c in (shutil.which("uv"), str(Path.home() / ".local" / "bin" / "uv.exe"))
                if c and Path(c).is_file() and not _under(Path(c), ROOT)), None)
    if src is None:
        return
    UV_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("uv.exe", "uvx.exe", "uvw.exe"):
        if (src.parent / name).is_file():
            shutil.copy2(src.parent / name, UV_DIR / (name + ".copying"))
            os.replace(UV_DIR / (name + ".copying"), UV_DIR / name)
    log("Đã chép uv vào thư mục cài")


def _move_hf(log) -> None:
    old = _orig.get("HF_HOME")
    src_hub = (Path(old) if old else Path.home() / ".cache" / "huggingface") / "hub"
    dst_hub = CACHE / "huggingface" / "hub"
    if not src_hub.is_dir() or _under(src_hub, ROOT):
        return
    for d in src_hub.iterdir():
        if d.is_dir() and d.name.startswith(HF_MODELS) and _copy_dir(d, dst_hub / d.name):
            log(f"Đã chép model {d.name.split('--', 1)[1]} vào thư mục cài")


def migrate(log=print) -> None:
    """Chép thứ bản cài cũ để ngoài thư mục cài vào trong (chạy nền, mỗi phần lỗi thì bỏ qua lần này)."""
    if not installed():
        return
    for fn in (_move_uv, _move_python, _move_hf):
        try:
            fn(log)
        except Exception as e:      # noqa: BLE001 — lần mở sau thử lại
            log(f"Gói gọn thư mục cài: {fn.__name__} lỗi ({type(e).__name__}: {e})")


def migrate_background(log=print) -> None:
    if installed():
        threading.Thread(target=migrate, args=(log,), name="portable", daemon=True).start()
