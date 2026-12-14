"""Dữ liệu Trang chủ dytool (`/`): kết quả gần đây của cả app + việc đang chờ. Chỉ đọc nhanh (CSDL, file nhỏ) — không
gọi máy chủ giọng nói, không mở tiến trình ngoài: đây là trang hiện ra ngay khi mở app."""
from __future__ import annotations

from datetime import datetime

DONE = ("review", "approved", "publish_now", "schedule_pending", "scheduled", "uploaded")      # video kênh đã có bản edit


def _ts(v) -> float:
    """history.json ghi giờ dạng số hoặc chữ ISO."""
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def recent(store, made, areas: dict, thumb_url, status_vi, n: int = 8) -> list[dict]:
    """[{kind video / made / voice, title, sub, at, thumb, vview | href | play}] mới nhất trước."""
    out = []
    if areas.get("reup"):
        marks = ",".join("?" * len(DONE))
        for v in store.q("SELECT v.id, v.page_id, v.caption, v.desc_vi, v.desc, v.status, v.updated_at, p.name page_name, p.platform "
                         f"FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.status IN ({marks}) "
                         "ORDER BY v.updated_at DESC LIMIT ?", (*DONE, n)):
            out.append({"kind": "video", "title": v["caption"] or v["desc_vi"] or v["desc"] or v["id"],
                        "sub": f"{v['page_name']} · {status_vi(v['status'], v['platform'])}", "at": v["updated_at"] or 0,
                        "thumb": thumb_url(v["page_id"], v["id"]), "vview": f"{v['page_id']}:{v['id']}"})
    if areas.get("make") and made:
        for m in [m for m in made.items() if m.get("status") == "done"][:n]:
            out.append({"kind": "made", "title": (m.get("idea") or {}).get("title") or m.get("name") or "Video tự tạo",
                        "sub": "Video toán", "at": m.get("finished") or m.get("created") or 0,
                        "thumb": f"/made/{m['id']}/file/cover.jpg", "href": f"/made/library?v={m['id']}"})
    from .. import vs_api
    for h in vs_api._local_json("history.json", []):
        if isinstance(h, dict) and h.get("id"):
            out.append({"kind": "voice", "title": h.get("text") or "Bản đọc",
                        "sub": f"Bản đọc · {float(h.get('duration_seconds') or 0):.1f} giây", "at": _ts(h.get("created_at")),
                        "thumb": "", "play": f"/voicestudio/history/{h['id']}/audio"})
    return sorted(out, key=lambda x: x["at"], reverse=True)[:n]


def waiting(store, areas: dict, made_nav: dict) -> list[dict]:
    """Cột Đang chờ: chỉ việc có thật, số > 0 (bấm = mở đúng chỗ)."""
    out = []
    if areas.get("reup"):
        from . import plan
        c = store.counts()
        left = [x for x in plan.today_items(store) if x["cls"] != "ok"]
        out += [{"n": c.get("review", 0), "t": "video chờ duyệt", "href": "/reup#cho-duyet"},
                {"n": c.get("failed", 0), "t": "video lỗi", "href": "/queue?status=failed", "bad": True},
                {"n": len(left), "t": "bài còn đăng hôm nay", "href": "/calendar"}]
    if areas.get("make"):
        m = made_nav or {}
        out += [{"n": m.get("work", 0), "t": "video toán đang tạo", "href": "/made/library?st=work"},
                {"n": m.get("err", 0), "t": "video toán lỗi", "href": "/made/library?st=error", "bad": True},
                {"n": m.get("ideas", 0), "t": "ý tưởng chưa dùng", "href": "/made/ideas?c=saved"}]
    return [x for x in out if x["n"]]
