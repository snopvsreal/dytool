"""Dự án của dytool Edit: sao lưu (backup.py) và chuyển từ cửa sổ riêng cũ vào dytool.

Dự án + video của trình edit nằm trong IndexedDB của hồ sơ WebView dytool: chỉ trang Edit đọc đúng được. Nên:
- sao lưu: mở trang Edit trong 1 cửa sổ ẩn ở /edit-app?dump=1 (`open_hidden`, desktop.py gán) ghi mọi dự án ra data/edit/dump/ (index.json +
  b0, b1… = video / ảnh / tiếng), dytool gom vào .zip rồi xoá;
- khôi phục: dytool giải nén ra data/edit/restore/, lần mở Edit kế tiếp trang tự nhập vào rồi bỏ thư mục đó;
- `move_old` (1 lần): bản trước Edit là cửa sổ riêng, hồ sơ data/edit/webview -> `edit_app --dump` rồi để vào restore/. Hồ sơ cũ giữ nguyên.
Mẫu của kênh (data/edit/templates) là file thường, backup.py chép thẳng. Chỉ dùng thư viện chuẩn."""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from . import edit_app

DUMP = edit_app.DATA / "dump"
RESTORE = edit_app.DATA / "restore"
NAME_RE = re.compile(r"index\.json|b\d{1,6}")
MAX_FILE = 200_000_000                 # file lớn hơn: dự án vẫn vào bản sao lưu, chỉ file đó phải chọn lại
MAX_ALL = 3_000_000_000
OLD = edit_app.DATA / "webview"        # hồ sơ của cửa sổ riêng cũ
MOVED = edit_app.DATA / "inside.json"  # có file này = đã chuyển xong / máy mới (từ đây dự án nằm trong hồ sơ của dytool)
OLD_OPEN = "Cửa sổ dytool Edit của bản cũ còn đang mở. Đóng cửa sổ đó rồi bấm Thử lại."
open_hidden = None                     # desktop.py: (đường dẫn) -> hàm đóng cửa sổ ẩn đó
_lock = threading.RLock()


class StoreError(RuntimeError):
    pass


def state() -> dict:
    try:
        return json.loads((DUMP / "state.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def finish(b: dict) -> None:
    """Trang Edit báo xong / lỗi. Ghi sau cùng: có state.json = các file kia đã đủ."""
    out = {"error": str(b.get("error") or "")[:300], "projects": int(b.get("projects") or 0), "skipped": [str(x)[:120] for x in b.get("skipped") or []][:50]}
    tmp = DUMP / "state.tmp"
    tmp.write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    os.replace(tmp, DUMP / "state.json")


def has_projects() -> bool:
    return edit_app.dist_dir() is not None and (MOVED.is_file() or OLD.is_dir())


def _wait(idle: float) -> dict:
    last = time.time()
    seen = None
    while True:                         # còn ghi file thì còn chờ: dự án nhiều video có thể vài phút
        time.sleep(0.3)
        s = state()
        if s:
            if s["error"]:
                raise StoreError(f"Chưa lấy được dự án của dytool Edit: {s['error']}")
            return s
        now = sorted((f.name, f.stat().st_size) for f in DUMP.glob("*") if f.is_file())
        if now != seen:
            seen, last = now, time.time()
        if time.time() - last > idle:
            raise StoreError("dytool Edit không trả lời. Khởi động lại dytool rồi thử lại.")


def to_move() -> bool:
    return OLD.is_dir() and not MOVED.is_file()


def move_old(idle: float = 90) -> dict:
    """Dự án trong cửa sổ riêng cũ -> restore/ (trang Edit tự nhập lúc mở). Lỗi -> StoreError, lần sau làm lại."""
    with _lock:
        if not to_move():
            MOVED.parent.mkdir(parents=True, exist_ok=True)
            if not MOVED.is_file():
                MOVED.write_text("{}", "utf-8")
            return {"projects": 0, "skipped": []}
        if edit_app.running():
            raise StoreError(OLD_OPEN)
        drop_dump()
        DUMP.mkdir(parents=True, exist_ok=True)
        edit_app.launch("dytool.edit_app", "--dump")
        try:
            s = _wait(idle)
            (DUMP / "state.json").unlink(missing_ok=True)
            if s["projects"]:
                shutil.rmtree(RESTORE, ignore_errors=True)     # trang --dump đã nhập bản khôi phục đang chờ (nếu có) trước khi ghi ra
                for _ in range(20):                            # tiến trình kia vừa xong, có thể còn giữ file
                    try:
                        os.replace(DUMP, RESTORE)
                        break
                    except OSError:
                        time.sleep(0.3)
                else:
                    raise StoreError("Chưa chuyển được dự án cũ. Bấm Thử lại.")
        finally:
            drop_dump()
        MOVED.write_text(json.dumps({"at": int(time.time()), "projects": s["projects"]}), "utf-8")
        return s


def collect(idle: float = 60) -> dict | None:
    """Gọi từ dytool. -> {"projects", "skipped"} (file ở DUMP, nơi gọi xoá) / None = máy này chưa dùng Edit."""
    if not has_projects():
        return None
    with _lock:
        if to_move():
            move_old()
        if not open_hidden:
            raise StoreError("Dự án của dytool Edit chỉ sao lưu được khi dùng dytool dạng cửa sổ.")
        drop_dump()
        DUMP.mkdir(parents=True, exist_ok=True)
        close = open_hidden("/edit-app?dump=1")
        try:
            return _wait(idle)
        finally:
            close()


def drop_dump() -> None:
    shutil.rmtree(DUMP, ignore_errors=True)


def waiting() -> bool:
    return (RESTORE / "index.json").is_file()


def restored(ok: bool) -> None:
    """Đã nhập xong -> bỏ. Lỗi -> để riêng ra (không thử lại mỗi lần mở app), file vẫn còn để cứu tay."""
    if ok:
        shutil.rmtree(RESTORE, ignore_errors=True)
        return
    bad = RESTORE.with_name("restore-failed")
    shutil.rmtree(bad, ignore_errors=True)
    os.replace(RESTORE, bad)
