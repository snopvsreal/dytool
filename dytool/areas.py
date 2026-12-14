"""Mục trên menu người dùng ẩn / hiện được (người dùng 2026-12-14: "dytool là app tổng hợp multimedia, reup chỉ là 1 tính năng"; sau đó
"muốn nó thành 1 app kiểu liền mạch" -> bỏ khu / đổi khu, cả app 1 menu cố định).

"reup" = nhóm Reup (Hôm nay, Lịch đăng, Video, kênh), "make" = Create (video toán). Cài đặt › Chung › Mục trên menu (data/areas.json, mặc
định hiện). Ẩn Reup: không bật máy tải Douyin, không nhắc đăng nhập Douyin, không chạy tự động; dữ liệu kênh / video giữ nguyên, bài đã
bấm Đăng / đặt lịch vẫn được gửi."""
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
        raise ValueError("Không có mục này")
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({**load(), key: bool(value)}), encoding="utf-8")
    os.replace(tmp, FILE)

