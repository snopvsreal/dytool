"""Số liệu bài đã đăng (lượt xem / like / bình luận) — người dùng 2026-11-30, gợi ý tính năng số 4: biết từ khoá / nguồn
nào ra video được xem nhiều.

Đọc từ đúng chỗ dytool đã đọc để lấy link bài (CHỈ ĐỌC, trình duyệt ẩn): Facebook = Business Suite › Nội dung › Đã đăng
(nút FB_PAGE_POST trong GraphQL), TikTok = TikTok Studio › Nội dung (API item_list). Tên trường số liệu của 2 nền tảng
CHƯA kiểm chứng trên dữ liệu thật -> `metrics` tìm rộng theo tên trường (play_count / view_count / video_view…,
digg_count / like_count / reaction…, comment_count…). Không thấy -> {} (giao diện ghi "chưa có số liệu").

worker.refresh_stats: mỗi kênh ≤ 1 lần / REFRESH_S, video đã đăng 30 ngày qua có link bài thật -> videos.stats (JSON)."""
from __future__ import annotations

REFRESH_S = 6 * 3600
_KEYS = {
    "views": ("play_count", "view_count", "video_view_count", "views", "total_video_views", "video_views", "vv"),
    "likes": ("digg_count", "like_count", "reaction_count", "reactions_count", "reactions", "likes", "total_reactions"),
    "comments": ("comment_count", "comments_count", "total_comments", "comments"),
}


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    if isinstance(v, str) and v.isdecimal():
        return int(v)
    if isinstance(v, dict):         # vd {"count": 12}
        for k in ("count", "total_count", "value"):
            n = _num(v.get(k))
            if n is not None:
                return n
    return None


def metrics(obj, depth: int = 0) -> dict:
    """Tìm số liệu trong 1 bài (dict lồng nhau, ≤ 3 tầng). -> {"views": n, "likes": n, "comments": n} (chỉ khoá tìm thấy)."""
    out: dict = {}
    if depth > 3 or not isinstance(obj, dict):
        return out
    for k, v in obj.items():
        kl = str(k).lower()
        for name, keys in _KEYS.items():
            if name not in out and kl in keys:
                n = _num(v)
                if n is not None:
                    out[name] = n
    for v in obj.values():
        if isinstance(v, dict) and len(out) < 3:
            for name, n in metrics(v, depth + 1).items():
                out.setdefault(name, n)
    return out


def fmt(n) -> str:
    try:
        n = int(n)
    except (TypeError, ValueError):
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)
