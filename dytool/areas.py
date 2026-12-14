"""Khu làm việc của dytool (người dùng 2026-12-14: "dytool là app tổng hợp multimedia, reup chỉ là 1 tính năng").

Khu gốc "hub" (Trang chủ, công cụ) luôn có. Reup và Create bật / tắt được ở Cài đặt › Chung › Khu làm việc hoặc ngay Trang chủ
(data/areas.json, mặc định bật). Tắt Reup: không bật máy tải Douyin, không nhắc đăng nhập Douyin, không chạy tự động; dữ liệu
kênh / video giữ nguyên, bài đã bấm Đăng / đặt lịch vẫn được gửi. dytool Edit là app riêng (edit_app.py), không nằm ở đây."""
from __future__ import annotations

import json
import os
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "data" / "areas.json"      # create_app đặt theo data_dir của config
NAMES = {"reup": "Reup", "make": "Create"}


def load() -> dict[str, bool]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {k: d.get(k) is not False for k in NAMES}


def on(key: str) -> bool:
    return load().get(key, False)


def set_on(key: str, value: bool) -> None:
    if key not in NAMES:
        raise ValueError("Không có khu này")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({**load(), key: bool(value)}), encoding="utf-8")
    os.replace(tmp, FILE)


def of(path: str, cookie: str | None) -> str:
    """Khu của 1 trang: trang riêng của khu nào thì là khu đó; trang dùng chung giữ khu đang chọn (cookie dy-area).
    Trang mới của 1 khu: thêm vào đây."""
    if path == "/":
        return "hub"
    if path.startswith("/made"):
        return "make"
    if path.startswith(("/reup", "/calendar", "/queue")):
        return "reup"
    cur = cookie if cookie in NAMES and on(cookie) else "hub"
    if cur == "hub" and path.startswith(("/channels", "/pages/")):      # kênh chỉ có ở Reup / Create
        return "reup"
    return cur
