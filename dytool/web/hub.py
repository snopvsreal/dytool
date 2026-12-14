"""Dữ liệu Trang chủ dytool (`/`): kết quả gần đây của mọi khu + tình hình từng khu. Chỉ đọc nhanh (CSDL, file nhỏ) — không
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
                        "sub": "Create", "at": m.get("finished") or m.get("created") or 0,
                        "thumb": f"/made/{m['id']}/file/cover.jpg", "href": f"/made/library?v={m['id']}"})
    from .. import vs_api
    for h in vs_api._local_json("history.json", []):
        if isinstance(h, dict) and h.get("id"):
            out.append({"kind": "voice", "title": h.get("text") or "Bản đọc",
                        "sub": f"Bản đọc · {float(h.get('duration_seconds') or 0):.1f} giây", "at": _ts(h.get("created_at")),
                        "thumb": "", "play": f"/voicestudio/history/{h['id']}/audio"})
    return sorted(out, key=lambda x: x["at"], reverse=True)[:n]


def spaces(store, areas: dict, made_nav: dict, has_edit: bool) -> list[dict]:
    """Các khu làm việc + 1 dòng tình hình thật (không mô tả)."""
    c = store.counts()
    pages = store.one("SELECT COUNT(*) n, SUM(enabled) e FROM pages")
    if c.get("failed") or c.get("review"):
        reup = " · ".join(x for x in (f"{c['review']} video chờ duyệt" if c.get("review") else "",
                                      f"{c['failed']} video lỗi" if c.get("failed") else "") if x)
    else:
        reup = f"{pages['e'] or 0}/{pages['n']} kênh đang bật" if pages["n"] else "Chưa có kênh"
    m = made_nav or {}
    make = " · ".join(x for x in (f"{m['work']} video đang tạo" if m.get("work") else "",
                                  f"{m['err']} video lỗi" if m.get("err") else "",
                                  f"{m['ideas']} ý tưởng chưa dùng" if m.get("ideas") else "") if x) or "Chưa có video đang tạo"
    out = [{"key": "edit", "name": "Edit", "say": "Cửa sổ riêng", "on": True}] if has_edit else []
    return out + [{"key": "make", "name": "Create", "say": make if areas["make"] else "Đang tắt", "on": areas["make"], "href": "/made"},
                  {"key": "reup", "name": "Reup", "say": reup if areas["reup"] else "Đang tắt", "on": areas["reup"], "href": "/reup"}]
