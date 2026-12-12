"""Dữ liệu cho bố cục mới (Hôm nay, Lịch đăng, menu kênh) — tách khỏi app.py cho route gọn. Mọi giờ theo giờ VN
(store.vn_time / vn_ts), không theo múi giờ máy."""

import datetime as dt
import json
import time

from ..store import search_cond, vn_fmt, vn_time, vn_ts

# màu từng kênh (theo thứ tự id) — dùng chung ở menu, Hôm nay, Lịch đăng
PALETTE = ["#0f766e", "#2563eb", "#e11d48", "#c2620a", "#7c3aed", "#0891b2", "#db2777", "#65a30d"]
LIVE = ("schedule_pending", "scheduled", "uploading", "approved", "publish_now")


# kênh ghim lên menu trái (kế hoạch UI/UX đợt A, 2026-12-12: menu không tự liệt kê kênh nữa — vào qua mục Kênh; ghim
# bao nhiêu kênh cũng được — người dùng 2026-12-12 "cho ghim kênh lên thoải mái"). app.py đặt PINS = data/nav_pins.json
PINS = None


def pins() -> list[int]:
    try:
        v = json.loads(PINS.read_text("utf-8-sig")) if PINS and PINS.is_file() else []
        return [int(x) for x in v if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
    except (OSError, ValueError):
        return []


def set_pin(pid: int, on: bool) -> list[int]:
    """Ghim / bỏ ghim 1 kênh (không giới hạn số kênh)."""
    cur = [x for x in pins() if x != pid]
    if on:
        cur.append(pid)
    if PINS:
        PINS.write_text(json.dumps(cur), "utf-8")
    return cur


def nav_pages(store) -> list[dict]:
    """Kênh (Page Facebook trước, kênh TikTok sau); màu cố định theo id; `pinned` = ghim lên menu trái."""
    rows = store.q("SELECT p.id, p.name, p.platform, p.enabled, a.status acc_status FROM pages p "
                   "JOIN accounts a ON a.id=p.account_id ORDER BY p.platform='tiktok', p.id")
    by_id = sorted(r["id"] for r in rows)
    pin = pins()
    return [{"id": r["id"], "name": r["name"], "tt": r["platform"] == "tiktok", "enabled": bool(r["enabled"]),
             "pinned": r["id"] in pin, "color": PALETTE[by_id.index(r["id"]) % len(PALETTE)]} for r in rows]


def colors(store) -> dict[int, str]:
    return {p["id"]: p["color"] for p in nav_pages(store)}


def day_start(d: dt.date) -> int:
    return vn_ts(dt.datetime.combine(d, dt.time()))


def today_items(store) -> list[dict]:
    """Bài của hôm nay theo giờ: đã đăng (uploaded_at hôm nay) + đã / chờ lên lịch hôm nay."""
    t0 = day_start(vn_time(time.time()).date())
    cols = colors(store)
    rows = store.q(
        "SELECT v.id, v.page_id, v.desc, v.caption, v.status, v.scheduled_at, v.uploaded_at, p.name page_name, "
        "p.platform FROM videos v JOIN pages p ON p.id=v.page_id WHERE "
        "(v.uploaded_at>=? AND v.uploaded_at<?) OR (v.status IN ('schedule_pending','scheduled','uploading') "
        "AND v.scheduled_at>=? AND v.scheduled_at<?)", (t0, t0 + 86400, t0, t0 + 86400))
    out = []
    for r in rows:
        ts = r["scheduled_at"] if r["status"] != "uploaded" and r["scheduled_at"] else (r["uploaded_at"] or r["scheduled_at"])
        state, cls = {"uploaded": ("Đã đăng", "ok"), "scheduled": ("Đã lên lịch", "info"),
                      "schedule_pending": ("Chờ gửi lịch", "warn"), "uploading": ("Đang đăng", "info")}.get(
            r["status"], (r["status"], ""))
        out.append({"ts": ts, "time": vn_fmt(ts, "%H:%M"), "id": r["id"], "page_id": r["page_id"], "page": r["page_name"],
                    "tt": r["platform"] == "tiktok", "title": (r["caption"] or r["desc"] or r["id"])[:90],
                    "state": state, "cls": cls, "color": cols.get(r["page_id"], PALETTE[0])})
    return sorted(out, key=lambda x: x["ts"] or 0)


def channel_list(store, page_settings, only: int | None = None) -> list[dict]:
    """Trang Tất cả kênh: mọi kênh (cả đang tắt) + tài khoản, số bài hôm nay / giới hạn, số video chờ duyệt."""
    t0 = day_start(vn_time(time.time()).date())
    accs = {r["id"]: r["name"] for r in store.q("SELECT id, name FROM accounts")}
    out = []
    for p in nav_pages(store):
        if only is not None and p["id"] != only:
            continue
        page = store.one("SELECT * FROM pages WHERE id=?", (p["id"],))
        n = store.one("SELECT COUNT(*) n FROM videos WHERE page_id=? AND ((uploaded_at>=? AND uploaded_at<?) OR "
                      "(status IN ('schedule_pending','scheduled','uploading') AND scheduled_at>=? AND scheduled_at<?))",
                      (p["id"], t0, t0 + 86400, t0, t0 + 86400))["n"]
        out.append({**p, "account": accs.get(page["account_id"], ""), "n": n,
                    "cap": int(page_settings(page)["max_posts_per_day"]), "review": store.counts(p["id"]).get("review", 0)})
    return out


def channel_today(store, page_settings) -> list[dict]:
    """Kênh đang bật: số bài hôm nay (đã đăng + đã / chờ hẹn giờ trong ngày) so với giới hạn/ngày."""
    t0 = day_start(vn_time(time.time()).date())
    out = []
    for p in nav_pages(store):
        if not p["enabled"]:
            continue
        page = store.one("SELECT * FROM pages WHERE id=?", (p["id"],))
        cap = int(page_settings(page)["max_posts_per_day"])
        n = store.one("SELECT COUNT(*) n FROM videos WHERE page_id=? AND ((uploaded_at>=? AND uploaded_at<?) OR "
                      "(status IN ('schedule_pending','scheduled','uploading') AND scheduled_at>=? AND scheduled_at<?))",
                      (p["id"], t0, t0 + 86400, t0, t0 + 86400))["n"]
        out.append({**p, "n": n, "cap": cap, "pct": min(100, round(100 * n / cap)) if cap else 0,
                    "review": store.counts(p["id"]).get("review", 0)})
    return out


# ---------------- Lịch đăng ----------------

def week_start(s: str | None) -> dt.date:
    """Ngày đầu của khung 7 ngày: s (YYYY-MM-DD) nếu có, mặc định HÔM NAY (giờ VN) — xem 7 ngày tới luôn có ích hơn
    tuần T2–CN (Chủ nhật thì cả tuần đã qua)."""
    try:
        return dt.date.fromisoformat(s) if s else vn_time(time.time()).date()
    except ValueError:
        return vn_time(time.time()).date()


def _slots(text: str) -> list[str]:
    out = []
    for t in (text or "").replace(";", ",").split(","):
        t = t.strip()
        try:
            h, m = (int(x) for x in t.split(":"))
        except ValueError:
            continue
        if 0 <= h <= 23 and 0 <= m <= 59:
            out.append(f"{h:02d}:{m:02d}")
    return out


def week(store, page_settings, start: dt.date, page_id: int | None = None) -> dict:
    """Lưới tuần: cột = 7 ngày, hàng = khung giờ đăng của các kênh + giờ lẻ của bài trong tuần."""
    cols = colors(store)
    pages = {p["id"]: p for p in nav_pages(store)}
    t0, t1 = day_start(start), day_start(start + dt.timedelta(days=7))
    args = [t0, t1, t0, t1]
    sql = ("SELECT v.id, v.page_id, v.desc, v.caption, v.status, v.scheduled_at, v.uploaded_at FROM videos v WHERE "
           "((v.status IN ('schedule_pending','scheduled','uploading') AND v.scheduled_at>=? AND v.scheduled_at<?) OR "
           "(v.status='uploaded' AND COALESCE(v.scheduled_at, v.uploaded_at)>=? AND COALESCE(v.scheduled_at, v.uploaded_at)<?))")
    if page_id:
        sql += " AND v.page_id=?"
        args.append(page_id)
    rows = store.q(sql, tuple(args))
    times = set()
    for pid, p in pages.items():
        if (not page_id or pid == page_id) and p["enabled"]:
            page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
            times.update(_slots(page_settings(page)["schedule_slots"]))
    cells: dict[tuple[int, str], list] = {}
    now = time.time()
    for r in rows:
        ts = r["scheduled_at"] if r["status"] != "uploaded" or not r["uploaded_at"] else (r["scheduled_at"] or r["uploaded_at"])
        lt = vn_time(ts)
        hm = f"{lt.hour:02d}:{lt.minute - lt.minute % 5:02d}"
        times.add(hm)
        p = pages.get(r["page_id"], {})
        cells.setdefault(((lt.date() - start).days, hm), []).append({
            "id": r["id"], "page_id": r["page_id"], "page": p.get("name", ""), "tt": p.get("tt", False),
            "color": cols.get(r["page_id"], PALETTE[0]), "title": (r["caption"] or r["desc"] or r["id"])[:70],
            "status": r["status"], "done": r["status"] in ("uploaded", "uploading"),
            "movable": r["status"] == "schedule_pending" and ts > now + 20 * 60,
            "when": vn_fmt(ts, "%H:%M %d/%m")})
    today = vn_time(now).date()
    days = []
    for i in range(7):
        d = start + dt.timedelta(days=i)
        days.append({"i": i, "date": d.isoformat(), "dow": "Hôm nay" if d == today else ["T2", "T3", "T4", "T5", "T6", "T7", "CN"][d.weekday()],
                     "day": d.strftime("%d/%m"), "today": d == today, "past": d < today})
    rows_out = []
    for hm in sorted(times):
        rows_out.append({"time": hm, "cells": [
            {"date": days[i]["date"], "time": hm, "posts": cells.get((i, hm), []), "today": days[i]["today"],
             "past": days[i]["past"] or (days[i]["today"] and hm < vn_fmt(now, "%H:%M"))} for i in range(7)]})
    return {"days": days, "rows": rows_out, "count": len(rows),
            "prev": (start - dt.timedelta(days=7)).isoformat(), "next": (start + dt.timedelta(days=7)).isoformat(),
            "label": f"{start.strftime('%d/%m')} – {(start + dt.timedelta(days=6)).strftime('%d/%m/%Y')}"}


def unscheduled(store, page_id: int | None = None) -> list[dict]:
    """Video đã duyệt nhưng chưa có giờ đăng (status approved) — cột phải của Lịch đăng."""
    cols = colors(store)
    rows = store.q("SELECT v.*, p.name page_name, p.platform FROM videos v JOIN pages p ON p.id=v.page_id "
                   "WHERE v.status='approved'" + (" AND v.page_id=?" if page_id else "") + " ORDER BY v.likes DESC",
                   (page_id,) if page_id else ())
    return [{"id": r["id"], "page_id": r["page_id"], "page": r["page_name"], "tt": r["platform"] == "tiktok",
             "title": (r["caption"] or r["desc"] or r["id"])[:70], "color": cols.get(r["page_id"], PALETTE[0])}
            for r in rows]


def auto_place(store, page_settings, page_id: int | None = None) -> tuple[int, int]:
    """Nút "Tự xếp": mọi video đã duyệt chưa có giờ -> khung giờ trống gần nhất của kênh (như Tự lên lịch của worker,
    nhưng chạy ngay và cho cả kênh không bật Tự lên lịch). Trả (đã xếp, không còn chỗ)."""
    done = full = 0
    for r in store.q("SELECT * FROM videos WHERE status='approved'" + (" AND page_id=?" if page_id else "")
                     + " ORDER BY likes DESC", (page_id,) if page_id else ()):
        page = store.one("SELECT * FROM pages WHERE id=?", (r["page_id"],))
        s = page_settings(page)
        ts = store.next_free_slot(page["id"], s["schedule_slots"], int(s["max_posts_per_day"]))
        if ts is None:
            full += 1
            continue
        if store.set_video_if(r["id"], page["id"], ("approved",), status="schedule_pending", scheduled_at=ts):
            store.log(f"[{page['name']}] Xếp lịch {r['id']} lúc {vn_fmt(ts)}", page_id=page["id"])
            done += 1
    return done, full


# ---------------- Tổng quan 1 kênh ----------------

def _title(r) -> str:
    # chưa edit (chưa có caption): mô tả đã dịch sẵn (desc_vi.py), chưa dịch xong thì mô tả gốc tiếng Trung
    return ((r["caption"] or "").split("\n", 1)[0] or r["desc_vi"] or r["desc"] or r["id"])[:90]


def channel_overview(store, page_settings, pid: int) -> dict:
    """Trang tổng quan kênh (/pages/<id>): số video từng bước, nhịp đăng 14 ngày qua + 7 ngày tới, sắp đăng,
    mới đăng, lỗi, nguồn (mỗi nguồn đã tìm / đăng được bao nhiêu), nhật ký riêng của kênh."""
    page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
    s = page_settings(page)
    now = time.time()
    today = vn_time(now).date()
    t_today = day_start(today)
    counts = store.counts(pid)

    # nhịp đăng: 14 ngày qua (đã đăng) + hôm nay + 6 ngày tới (đã / chờ hẹn giờ) — 1 cột / ngày giờ VN
    d0 = today - dt.timedelta(days=13)
    t0, t1 = day_start(d0), day_start(today + dt.timedelta(days=7))
    per_day: dict[int, list[int]] = {}
    for r in store.q("SELECT status, scheduled_at, uploaded_at FROM videos WHERE page_id=? AND ("
                     "(status='uploaded' AND COALESCE(uploaded_at, scheduled_at)>=? AND COALESCE(uploaded_at, scheduled_at)<?) OR "
                     "(status IN ('schedule_pending','scheduled','uploading') AND scheduled_at>=? AND scheduled_at<?))",
                     (pid, t0, t1, t0, t1)):
        done = r["status"] == "uploaded"
        ts = (r["uploaded_at"] or r["scheduled_at"]) if done else r["scheduled_at"]
        i = (vn_time(ts).date() - d0).days
        per_day.setdefault(i, [0, 0])[0 if done else 1] += 1
    cap = int(s["max_posts_per_day"]) or 1
    days = []
    for i in range(20):
        d = d0 + dt.timedelta(days=i)
        up, sch = per_day.get(i, [0, 0])
        days.append({"date": d.strftime("%d/%m"), "dow": ["T2", "T3", "T4", "T5", "T6", "T7", "CN"][d.weekday()],
                     "up": up, "sch": sch, "today": d == today, "future": d > today})
    top = max([cap] + [x["up"] + x["sch"] for x in days]) * 1.2      # chừa chỗ trên cùng cho nhãn giới hạn
    for x in days:
        x["h_up"], x["h_sch"] = round(100 * x["up"] / top), round(100 * x["sch"] / top)

    n_today = sum(per_day.get(13, [0, 0]))

    # nguồn: video.source = "<kind>:<value>" (worker._scan)
    by_src = {r["source"]: r for r in store.q(
        "SELECT source, COUNT(*) n, SUM(status='uploaded') up, SUM(status='skipped') skip, MAX(found_at) last, "
        # lượt xem bài đã đăng (poststats.py, videos.stats JSON) — NULL khi chưa có số liệu
        "SUM(CAST(json_extract(stats, '$.views') AS INTEGER)) views, "
        "SUM(json_extract(stats, '$.views') IS NOT NULL) with_views "
        "FROM videos WHERE page_id=? GROUP BY source", (pid,))}
    sources = []
    for r in store.q("SELECT * FROM sources WHERE page_id=? ORDER BY enabled DESC, id", (pid,)):
        st = by_src.get(f"{r['kind']}:{r['value']}")
        try:
            vi = json.loads(r["params"] or "{}").get("vi")
        except ValueError:
            vi = None
        sources.append({"kind": r["kind"], "value": r["value"], "vi": vi, "enabled": bool(r["enabled"]),
                        "n": st["n"] if st else 0, "up": (st["up"] or 0) if st else 0,
                        "skip": (st["skip"] or 0) if st else 0, "last": st["last"] if st else None,
                        "views": (st["views"] or 0) if st and st["with_views"] else None,
                        "avg_views": round((st["views"] or 0) / st["with_views"]) if st and st["with_views"] else None})

    return {
        "counts": counts,
        "queued": sum(counts.get(k, 0) for k in ("approved", "publish_now", "schedule_pending", "uploading")),
        "working": counts.get("new", 0) + counts.get("downloaded", 0),
        "month_n": store.one("SELECT COUNT(*) n FROM videos WHERE page_id=? AND uploaded_at>=?",
                             (pid, int(now) - 30 * 86400))["n"],
        "total_up": counts.get("uploaded", 0),
        "today_n": n_today, "cap": cap, "today_pct": min(100, round(100 * n_today / cap)),
        "days": days, "top": top, "cap_pct": round(100 * cap / top),
        "sources": sources,
        "next_slot": vn_fmt(store.next_free_slot(pid, s["schedule_slots"], cap), "%H:%M %d/%m") if s["schedule_slots"] else "",
        "t_today": t_today,
    }


# nhóm trạng thái cho bộ lọc video của trang kênh: (khoá, nhãn, trạng thái, sắp xếp)
VIDEO_GROUPS = [
    ("work", "Đang xử lý", ("new", "downloaded"), "v.updated_at DESC"),
    ("review", "Chờ duyệt", ("review",), "v.updated_at DESC"),
    ("queued", "Chờ đăng", ("approved", "publish_now", "schedule_pending", "uploading"), "COALESCE(v.scheduled_at, 0), v.updated_at DESC"),
    ("scheduled", "Đã lên lịch", ("scheduled",), "v.scheduled_at"),
    ("uploaded", "Đã đăng", ("uploaded",), "v.uploaded_at DESC"),
    ("failed", "Lỗi", ("failed",), "v.updated_at DESC"),
    ("dropped", "Đã bỏ / lọc", ("rejected", "skipped"), "v.updated_at DESC"),
    # video AI (douyin.ai_reason, cột v.ai) — tab riêng, mọi trạng thái (người dùng 2026-11-30); không tính vào "Đã bỏ / lọc"
    ("ai", "Video AI", None, "v.updated_at DESC"),
]
# tab trạng thái luôn hiện (cả khi 0) — dùng chung trang Video + trang kênh (người dùng 2026-12-02: 2 trang gọi tên
# khác nhau); "Lỗi", "Đã bỏ / lọc" chỉ hiện khi có video
GROUP_ALWAYS = ("work", "review", "queued", "scheduled", "uploaded", "ai")
AI_COND = "v.ai > ''"               # = có lý do AI (NULL / "" = không); viết thế này để dùng được index ix_videos_ai
AI_NOT = "COALESCE(v.ai, '') = ''"


# sắp xếp danh sách video (trang Video + trang kênh): khoá -> (nhãn, ORDER BY). "" = thứ tự mặc định của nhóm
VIDEO_SORTS = {
    "found": ("Mới tìm thấy", "v.found_at DESC, v.rowid DESC"),
    "found_old": ("Tìm thấy lâu nhất", "v.found_at, v.rowid"),
    "likes": ("Nhiều like nhất", "COALESCE(v.likes, 0) DESC"),
    "score": ("Điểm cao nhất", "COALESCE(v.score, 0) DESC, COALESCE(v.likes, 0) DESC"),     # vscore.py
    "score_low": ("Điểm thấp nhất", "COALESCE(v.score, 0), COALESCE(v.likes, 0)"),
    "likes_low": ("Ít like nhất", "COALESCE(v.likes, 0)"),
    "posted": ("Mới đăng trên Douyin", "COALESCE(v.create_ts, 0) DESC"),
    "short": ("Ngắn nhất", "COALESCE(v.duration, 0)"),
    "long": ("Dài nhất", "COALESCE(v.duration, 0) DESC"),
    # "đang lên" = like mỗi ngày kể từ lúc đăng trên Douyin (video mới mà nhiều like xếp trên video cũ tích like nhiều năm)
    "hot": ("Đang lên", f"{'''COALESCE(v.likes, 0) * 86400.0 / MAX(86400.0, CAST(strftime('%s', 'now') AS REAL)
                                  - COALESCE(v.create_ts, v.found_at, 0))'''} DESC"),
    "hot_low": ("Ít lên nhất", '''COALESCE(v.likes, 0) * 86400.0 / MAX(86400.0, CAST(strftime('%s', 'now') AS REAL)
                                  - COALESCE(v.create_ts, v.found_at, 0))'''),
    "updated": ("Mới cập nhật", "v.updated_at DESC"),
    "updated_old": ("Cập nhật lâu nhất", "v.updated_at"),
    # cột "Thời điểm" ở trang kênh: giờ đăng / giờ hẹn, chưa có thì lần cập nhật cuối
    "time": ("Thời điểm mới nhất", "COALESCE(v.uploaded_at, v.scheduled_at, v.updated_at) DESC"),
    "time_old": ("Thời điểm cũ nhất", "COALESCE(v.uploaded_at, v.scheduled_at, v.updated_at)"),
}

# trạng thái xoá được khỏi danh sách: video chưa gửi lên nền tảng và không nằm trong hàng chờ đăng (Chờ đăng /
# đang đăng / đã hẹn giờ / đã đăng giữ lại để không đăng trùng và còn lịch sử)
DELETABLE = ("new", "downloaded", "review", "failed", "rejected", "skipped")


def channel_videos(store, pid: int, st: str = "", q: str = "", pg: int = 1, per: int = 50, sort: str = "") -> dict:
    """Danh sách video của 1 kênh (phần chính của trang kênh): lọc theo nhóm trạng thái + tìm, chia trang."""
    counts = store.counts(pid)
    ai_dropped = store.one(f"SELECT COUNT(*) n FROM videos v WHERE v.page_id=? AND {AI_COND} "
                           "AND v.status IN ('rejected','skipped')", (pid,))["n"]
    ai_n = store.one(f"SELECT COUNT(*) n FROM videos v WHERE v.page_id=? AND {AI_COND}", (pid,))["n"]
    groups = []
    for k, l, sts, _ in VIDEO_GROUPS:
        n = ai_n if sts is None else sum(counts.get(x, 0) for x in sts)
        groups.append({"key": k, "label": l, "n": n - (ai_dropped if k == "dropped" else 0)})
    g = next((x for x in VIDEO_GROUPS if x[0] == st), None)
    conds, args = ["v.page_id=?"], [pid]
    if g and g[2] is None:
        conds.append(AI_COND)
    elif g:
        conds.append(f"v.status IN ({','.join('?' * len(g[2]))})"); args += list(g[2])
        if g[0] == "dropped":       # video AI bị lọc nằm ở tab Video AI
            conds.append(AI_NOT)
    else:   # "Tất cả" = trừ video bị bỏ / lọc (thường rất nhiều, ít khi cần xem)
        conds.append("v.status NOT IN ('rejected','skipped')")
    if q.strip():
        c, a = search_cond(q)
        conds.append(c); args += a
    where = " WHERE " + " AND ".join(conds)
    total = store.one("SELECT COUNT(*) n FROM videos v" + where, tuple(args))["n"]
    pages = max(1, -(-total // per))
    pg = min(max(1, pg), pages)
    sort = sort if sort in VIDEO_SORTS else ""
    order = VIDEO_SORTS[sort][1] if sort else (g[3] if g else "v.updated_at DESC")
    rows = store.q("SELECT v.* FROM videos v" + where + " ORDER BY " + order
                   + " LIMIT ? OFFSET ?", (*args, per, (pg - 1) * per))
    return {"groups": groups, "all_n": sum(n for s, n in counts.items() if s not in ("rejected", "skipped")),
            "st": g[0] if g else "", "q": q.strip(), "pg": pg, "pages": pages, "total": total, "sort": sort,
            "videos": [{**dict(r), "title": _title(r)} for r in rows]}
