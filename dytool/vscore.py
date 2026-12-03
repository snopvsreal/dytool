"""Chấm điểm video Douyin trước khi tải (người dùng 2026-12-02: "nguồn video chất lượng hơn").

Trước chỉ xếp theo số like. Điểm 0–100 gộp 3 thứ, đều lấy từ dữ liệu lúc quét (không gọi thêm Douyin):
- độ lớn: log số like (video vài chục nghìn like vs vài triệu like);
- đang lên: like mỗi ngày kể từ lúc đăng (video mới mà nhiều like xếp trên video cũ tích like nhiều năm);
- chất: tỉ lệ (chia sẻ × 3 + lưu × 2 + bình luận) / like — video người ta lưu lại và gửi cho bạn bè mới thật sự hay, like
  thì dễ có. Video quét trước bản này không có số chia sẻ / lưu -> chỉ tính 2 phần đầu (điểm thấp hơn chút).
Worker tải / edit video điểm cao trước; trang Video / trang kênh xếp được theo điểm."""
from __future__ import annotations

import math
import time


def score(likes, create_ts=None, meta: dict | None = None, now: float | None = None) -> float:
    likes = max(0, int(likes or 0))
    meta = meta or {}
    now = now or time.time()
    age = max(1.0, (now - float(create_ts)) / 86400) if create_ts else 30.0
    size = min(1.0, math.log10(likes + 1) / 6.5)                    # 3 triệu like ~ đủ điểm
    rising = min(1.0, math.log10(likes / age + 1) / 5.0)            # 100 nghìn like / ngày ~ đủ điểm
    sh, co, cm = (int(meta.get(k) or 0) for k in ("shares", "collects", "comments"))
    if sh or co or cm:
        eng = min(1.0, (sh * 3 + co * 2 + cm) / max(likes, 1) / 0.6)  # (chia sẻ×3 + lưu×2 + bình luận) ≥ 60% like = đủ
        return round(100 * (0.35 * size + 0.30 * rising + 0.35 * eng), 1)
    return round(100 * (0.5 * size + 0.4 * rising), 1)


def parts(likes, create_ts=None, meta: dict | None = None) -> list[str]:
    """Giải thích điểm cho hộp xem (Thông tin)."""
    meta = meta or {}
    likes = int(likes or 0)
    out = []
    if create_ts:
        age = max(1.0, (time.time() - float(create_ts)) / 86400)
        out.append(f"{likes / age:,.0f} like / ngày".replace(",", "."))
    sh, co, cm = (int(meta.get(k) or 0) for k in ("shares", "collects", "comments"))
    if sh or co or cm:
        out.append(f"{sh:,} chia sẻ · {co:,} lưu · {cm:,} bình luận".replace(",", "."))
    return out
