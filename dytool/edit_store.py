"""Dự án của dytool Edit trong bản sao lưu dytool (backup.py).

Dự án + video của trình edit nằm trong IndexedDB của cửa sổ Edit: file đó bị khoá lúc Edit mở và chỉ trang Edit đọc đúng được. Nên:
- sao lưu: trang Edit chạy ẩn ở /?dump=1 (Edit đang mở -> cửa sổ ẩn trong tiến trình đó; chưa mở -> `edit_app --dump`) ghi mọi dự án
  ra data/edit/dump/ (index.json + b0, b1… = video / ảnh / tiếng), dytool gom vào .zip rồi xoá;
- khôi phục: dytool giải nén ra data/edit/restore/, lần mở Edit kế tiếp trang tự nhập vào rồi bỏ thư mục đó.
Mẫu của kênh (data/edit/templates) là file thường, backup.py chép thẳng. Chỉ dùng thư viện chuẩn + httpx."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

from . import edit_app

DUMP = edit_app.DATA / "dump"
RESTORE = edit_app.DATA / "restore"
NAME_RE = re.compile(r"index\.json|b\d{1,6}")
MAX_FILE = 200_000_000                 # file lớn hơn: dự án vẫn vào bản sao lưu, chỉ file đó phải chọn lại
MAX_ALL = 3_000_000_000
BUSY = "dytool Edit đang chạy bản cũ. Đóng rồi mở lại dytool Edit."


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
    return edit_app.dist_dir() is not None and (edit_app.DATA / "webview").is_dir()


def collect(idle: float = 60) -> dict | None:
    """Gọi từ dytool. -> {"projects", "skipped"} (file ở DUMP, nơi gọi xoá) / None = máy này chưa dùng Edit."""
    import httpx
    if not has_projects():
        return None
    shutil.rmtree(DUMP, ignore_errors=True)
    DUMP.mkdir(parents=True, exist_ok=True)
    if edit_app.running():
        try:
            r = httpx.post(edit_app.URL + "/host/dump", timeout=10)
        except httpx.HTTPError as e:
            raise StoreError("dytool Edit không trả lời. Đóng rồi mở lại dytool Edit.") from e
        if r.status_code == 503:                        # vừa đóng, đang tắt dở
            edit_app.launch("dytool.edit_app", "--dump")
        elif r.status_code != 200:
            raise StoreError(BUSY)
    else:
        edit_app.launch("dytool.edit_app", "--dump")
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
            raise StoreError("dytool Edit không trả lời. Đóng rồi mở lại dytool Edit.")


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
