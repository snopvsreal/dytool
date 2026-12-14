"""Chế độ gỡ lỗi (người dùng 2026-11-30: "mở trình duyệt khi đăng bài là tính năng gỡ lỗi trong Cài đặt — bật thì mọi
thứ hiện rõ để biết kẹt ở đâu, bình thường thì ẩn hết").

Bật (Cài đặt › Gỡ lỗi, data/debug.json {"show_browser": true}): mọi lần dytool tự mở trình duyệt — đăng / hẹn giờ
Facebook + TikTok, lấy link bài, đọc số liệu bài đã đăng, quét Page — đều HIỆN cửa sổ (browsers.attach ép headless=False).
Tắt (mặc định): tất cả chạy ẩn. Cửa sổ đăng nhập / người dùng tự mở hồ sơ thì luôn hiện (không qua đây)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "debug.json"


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def show_browser() -> bool:
    return bool(load().get("show_browser", False))


def native_browser() -> bool:
    """Trình duyệt trong khung bên phải = cửa sổ thật ghim vào khung (native_pane.py), không chiếu ảnh. Mặc định bật (2026-12-15);
    tắt = cách cũ chiếu ảnh, giữ làm dự phòng."""
    return bool(load().get("native_browser", True))


def save(**kw) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({**load(), **kw}), encoding="utf-8")


def set_show_browser(on: bool) -> None:
    save(show_browser=bool(on))
