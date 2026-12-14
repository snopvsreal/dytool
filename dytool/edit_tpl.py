"""Mẫu dựng trong dytool Edit (người dùng 2026-12-14, nhóm 3: "dựng đẹp một lần trong Edit, lưu thành mẫu, gán cho kênh"). Mỗi mẫu 1 thư mục
data/edit/templates/<mã>/: tpl.json {id, name, at, data} + m0, m1… (file của mẫu, theo thứ tự data.media) + thumb.jpg. Nội dung `data` do trang ghi
và đọc (dytool-edit: src/dytool/template/template.ts); phía Python chỉ cất và biết mẫu có đoạn mở / kết hay không.
Đầu file chỉ dùng thư viện chuẩn: edit_app.py cũng nạp."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOX = Path(os.environ.get("DYTOOL_EDIT_TPL") or ROOT / "data" / "edit" / "templates")     # biến môi trường: chỉ cho app thử
ID_RE = re.compile(r"[0-9a-f]{12}")
FILE_RE = re.compile(r"m\d{1,3}|thumb\.jpg")
MAX_MB = 500                    # 1 file trong mẫu (nhạc, logo, đoạn mở đầu)


def folder(tid: str) -> Path:
    if not ID_RE.fullmatch(tid or ""):
        raise ValueError("Mã mẫu không hợp lệ")
    return BOX / tid


def read(tid: str) -> dict | None:
    try:
        d = json.loads((folder(tid) / "tpl.json").read_text("utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("data"), dict) else None
    except (OSError, ValueError):
        return None


def info(t: dict) -> dict:
    d = t["data"]
    return {"id": t["id"], "name": t["name"], "at": t["at"], "intro": bool(d.get("intro")), "outro": bool(d.get("outro")), "thumb": (folder(t["id"]) / "thumb.jpg").is_file()}


def every() -> list[dict]:
    """Mẫu đã lưu, mới nhất trước."""
    got = [read(p.parent.name) for p in BOX.glob("*/tpl.json") if ID_RE.fullmatch(p.parent.name)]
    return sorted((info(t) for t in got if t), key=lambda t: -t["at"])


def draft() -> str:
    tid = os.urandom(6).hex()
    folder(tid).mkdir(parents=True)
    for p in BOX.iterdir():                     # lưu dở từ lần trước (tắt app giữa chừng)
        if p.is_dir() and not (p / "tpl.json").is_file() and p.name != tid and time.time() - p.stat().st_mtime > 86400:
            shutil.rmtree(p, ignore_errors=True)
    return tid


def save(tid: str, name: str, data: dict, replace: str = "") -> dict:
    """File đã nằm trong thư mục nháp -> thành mẫu. replace: thay mẫu đó, giữ mã (kênh đang dùng không phải gán lại)."""
    d = folder(tid)
    media = data.get("media")
    if data.get("v") != 1 or not isinstance(media, list) or not d.is_dir():
        raise ValueError("Mẫu không đọc được. Lưu lại.")
    if any(not (d / f"m{i}").is_file() for i in range(len(media))):
        raise ValueError("Mẫu thiếu file. Lưu lại.")
    old = folder(replace) if replace else None
    if old and not (old / "tpl.json").is_file():
        raise ValueError("Không còn mẫu này.")
    t = {"id": replace or tid, "name": " ".join(str(name or "").split())[:60] or "Mẫu", "at": int(time.time() * 1000), "data": data}
    (d / "tpl.json.tmp").write_text(json.dumps(t, ensure_ascii=False), "utf-8")
    os.replace(d / "tpl.json.tmp", d / "tpl.json")
    if old:
        gone = BOX / f"{replace}.old"
        shutil.rmtree(gone, ignore_errors=True)
        os.replace(old, gone)
        os.replace(d, old)
        shutil.rmtree(gone, ignore_errors=True)
    return info(t)


def remove(tid: str) -> None:
    shutil.rmtree(folder(tid), ignore_errors=True)
