"""AI viết caption tiếng Việt hấp dẫn + hashtag cho video sắp đăng (người dùng 2026-11-30, gợi ý tính năng số 5).

Đầu vào: mô tả gốc tiếng Trung + bản dịch (desc_vi.py) + tên kênh. Đầu ra: 1–2 câu mở đầu gây tò mò, giọng mạng xã hội
Việt, không bịa nội dung không có trong mô tả, + 3–5 hashtag tiếng Việt / không dấu hợp chủ đề. Dùng:
- lúc edit, khi Cài đặt kênh › Caption bật "AI viết caption" (`caption_ai`): thay chỗ {desc_vi} của mẫu caption;
- nút "AI viết lại" ở khối duyệt (hộp xem) — chỉ điền vào ô Caption, người dùng sửa / duyệt như thường.
Chưa có AI (Tài khoản › AI) / AI lỗi -> trả None, nơi gọi dùng bản dịch như cũ."""
from __future__ import annotations

import json


def write(desc: str, desc_vi: str, channel: str = "", cfg: dict | None = None) -> str | None:
    from . import ai
    if not ai.ready():
        return None
    from .subtitles import _claude as ask
    src = (desc or "").strip()[:600]
    vi = (desc_vi or "").strip()[:600]
    if not src and not vi:
        return None
    prompt = (
        f"Bạn viết caption cho video ngắn đăng lại trên Facebook Reels / TikTok{' của kênh «' + channel + '»' if channel else ''}"
        " (video gốc từ Douyin, đã lồng tiếng Việt).\n"
        f"Mô tả gốc (tiếng Trung): «{src}»\nBản dịch: «{vi}»\n\n"
        "Viết caption tiếng Việt:\n"
        "- 1–2 câu ngắn, mở đầu gây tò mò / hài hước, giọng mạng xã hội Việt tự nhiên, có thể 1–2 emoji hợp ý;\n"
        "- chỉ nói điều có trong mô tả, không bịa chi tiết, không nhắc Douyin / Trung Quốc / tác giả gốc;\n"
        "- rồi 3–5 hashtag hợp chủ đề (tiếng Việt không dấu hoặc tiếng Anh phổ biến, vd #meo #thucung #haihuoc);\n"
        "- không dùng hashtag tiếng Trung, không dấu ngoặc kép bao quanh.\n"
        'Chỉ trả về JSON: {"caption": "…", "hashtags": ["#…", "#…"]}'
    )
    try:
        text = ask(cfg or {}, prompt)
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    except Exception:       # noqa: BLE001 — AI lỗi / trả sai định dạng
        return None
    cap = " ".join(str(data.get("caption") or "").split()).strip().strip('"“”')
    tags = []
    for t in data.get("hashtags") or []:
        t = "#" + "".join(ch for ch in str(t).lstrip("#") if ch.isalnum() or ch == "_")
        if len(t) > 1 and t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
    if not cap:
        return None
    return cap + ("\n\n" + " ".join(tags[:5]) if tags else "")
