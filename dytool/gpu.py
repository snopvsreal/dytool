"""Hai app nhường nhau card đồ hoạ (người dùng 2026-12-14, nhóm 2). dytool và dytool Edit là 2 tiến trình riêng, chung 1 card 4 GB: cùng chạy
thì tràn sang RAM chung, chậm gấp 3–10 lần. `hold()` = khoá file, 1 bước nặng / lần trên cả máy; tiến trình chết thì Windows tự nhả.

Giữ khoá theo TỪNG BƯỚC (tách giọng, 1 câu đọc, xoá chữ, phóng to), không giữ cả video: dytool đang edit thì việc người dùng bấm trong
dytool Edit (`urgent`) chen được vào giữa 2 bước. Chỉ thư viện chuẩn + progress."""
from __future__ import annotations

import json
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DIR = Path(os.environ.get("DYTOOL_GPU_LOCK") or Path(__file__).resolve().parent.parent / "data" / "edit")
NAME, URGENT = "dytool", False          # edit_ai.py đổi thành ("dytool Edit", True)
on_wait = None                          # hàm (chữ) báo đang chờ; None = bảng tiến trình của dytool
_in = threading.RLock()
_depth = 0


def me(name: str, urgent: bool, wait=None) -> None:
    global NAME, URGENT, on_wait
    NAME, URGENT, on_wait = name, urgent, wait


def _try(f) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def holder() -> str:
    """Ai đang giữ, làm gì: "dytool Edit: đọc giọng"."""
    try:
        d = json.loads((DIR / "gpu.json").read_text("utf-8"))
        return f"{d['who']}: {d['what']}"
    except (OSError, ValueError, KeyError):
        return "app kia"


def _wanted() -> bool:
    try:
        return time.time() - (DIR / "gpu.want").stat().st_mtime < 1.5
    except OSError:
        return False


@contextmanager
def hold(what: str):
    """with gpu.hold("đọc giọng"): … — chờ tới lượt, bấm Dừng vẫn có tác dụng trong lúc chờ. Lồng nhau trong cùng luồng được."""
    global _depth
    from . import progress
    while not _in.acquire(timeout=0.5):
        progress.check()
    try:
        if _depth:
            _depth += 1
            try:
                yield
            finally:
                _depth -= 1
            return
        DIR.mkdir(parents=True, exist_ok=True)
        with open(DIR / "gpu.lock", "a+b") as f:
            said = 0.0
            while True:
                if URGENT:
                    (DIR / "gpu.want").write_text("", "utf-8")
                if (URGENT or not _wanted()) and _try(f):
                    break
                if time.time() - said > 2:
                    said = time.time()
                    (on_wait or progress.detail)(f"Đang chờ card đồ hoạ ({holder()})")
                progress.check()
                time.sleep(0.3)
            if URGENT:
                (DIR / "gpu.want").unlink(missing_ok=True)
            (DIR / "gpu.json").write_text(json.dumps({"who": NAME, "what": what}, ensure_ascii=False), "utf-8")
            _depth = 1
            try:
                yield
            finally:
                _depth = 0          # đóng file = nhả khoá
    finally:
        _in.release()
