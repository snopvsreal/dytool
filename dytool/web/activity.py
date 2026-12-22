"""Thanh trạng thái dưới đáy + khung Hoạt động: TỪNG APP đang làm gì (người dùng 2026-12-14: "thiết kế 1 thanh phía dưới giống dytool
edit, khi nào đang làm tác vụ gì thì báo hết về đó", "chia rõ re-up đang làm gì, create đang làm gì, edit đang làm gì").

`build()` trả danh sách ô cố định Reup · Create · Edit · Giọng nói (+ Cập nhật khi đang tải bản mới). Mỗi ô:
  key, name, state: run | wait | ok | err | idle, head (việc), sub (bước / kênh), pct (0-100 | None), count "3/9", secs,
  tasks: [{title, sub, pct, id, cancel}] = đủ các việc của app đó (khung Hoạt động), main: True = việc của worker (progress.snapshot).
Thêm nguồn việc nền mới: cho vào đúng app ở đây, đừng làm thanh tiến độ riêng trong trang."""
from __future__ import annotations

import threading
import time

DONE_S, ERR_S = 8, 60             # báo "Xong" / "Lỗi" trên thanh bao lâu
EDIT_STALE_S = 90                 # trình edit không báo lại lâu hơn = trang đó đã mất
VOICE_TITLES = ("Lồng tiếng file",)      # việc của worker mở từ trang Giọng nói


def _pct(done, total):
    return round(min(1.0, done / total) * 100) if total else None


def _main(task: dict) -> dict:
    """Việc worker đang giữ khoá (edit, tải, quét, đăng, tạo video)."""
    st, at = task.get("stages") or [], task.get("stage_at", -1)
    cur = next((s["name"] for s in task.get("steps") or [] if s.get("running")), "")
    step = st[at]["name"] if st and at >= 0 else cur
    step = "Đang dừng…" if task.get("stopping") else "Đang bấm đăng, chờ xong" if task.get("no_return") else step
    page = task.get("page") or ""
    return {"main": True, "title": task["title"], "step": step, "page": "" if task.get("kind") == "made" else page,
            "pct": round((at + .5) / len(st) * 100) if st and at >= 0 else None,
            "count": f"{at + 1}/{len(st)}" if st and at >= 0 else "", "secs": int(task.get("elapsed") or 0),
            "can_stop": not task.get("stopping") and not task.get("no_return"), "kind": task.get("kind")}


def _owner(kind: str, title: str) -> str:
    return "make" if kind == "made" else "voice" if title in VOICE_TITLES else "reup"


def build(*, areas: dict, has_edit: bool, worker, task: dict | None, last: dict | None, raw_last: dict | None, studio, vs_tasks: dict,
          vs_jobs: dict, vs_state: str, model: dict, updates: list, edit_tasks: dict) -> list[dict]:
    now = time.time()
    segs: dict[str, dict] = {}

    def seg(key, name, idle="Đang rảnh"):
        segs[key] = {"key": key, "name": name, "state": "idle", "idle": idle, "tasks": [], "note": None, "recent": []}

    if areas.get("reup"):
        seg("reup", "Reup", "Đang chạy tự động" if worker.running else "Đang rảnh")
    if areas.get("make"):
        seg("make", "Create")
    if has_edit:
        seg("edit", "Edit")
    seg("voice", "Giọng nói", {"ok": "Sẵn sàng", "off": "Đang tắt"}.get(vs_state, "Đang rảnh"))

    def add(key, **t):
        if key not in segs:             # app đang ẩn mà vẫn có việc (bài đã hẹn giờ của Reup…) -> vẫn phải báo
            seg(key, {"reup": "Reup", "make": "Create", "edit": "Edit", "sys": "Cập nhật"}[key])
        segs[key]["tasks"].append({"step": "", "page": "", "pct": None, "count": "", "secs": None, **t})

    def note(key, tone, head, text, **more):
        if key in segs and not segs[key]["note"]:
            segs[key]["note"] = {"tone": tone, "head": head, "text": text, **more}

    def recent(key, title, at, ok=True, text="", **more):
        """Việc đã xong / lỗi gần đây, hiện trong ô chi tiết."""
        if key in segs:
            segs[key]["recent"].append({"title": title, "at": at or now, "ok": ok, "text": text, **more})

    if task:
        add(_owner(task.get("kind", ""), task["title"]), **_main(task))

    # Create: video chờ tới lượt, AI đang nghĩ ý tưởng
    if studio is not None:
        try:
            metas = studio.items()
        except Exception:       # noqa: BLE001 — dữ liệu video hỏng không được làm mất cả thanh trạng thái
            metas = []
        waiting = sum(1 for m in metas if m.get("status") == "queued")
        if waiting:
            add("make", title=f"{waiting} video chờ tới lượt", wait=True)
        if any(t.name.startswith(("made-chat", "made-ideas")) for t in threading.enumerate()):
            add("make", title="AI đang nghĩ ý tưởng")
        for m in metas:
            if m.get("status") == "writing":
                add("make", title="Soạn kịch bản", step=str(m.get("name") or "")[:60], secs=int(now - (m.get("writing_at") or now)))

    # Edit: trình edit tự báo (dytool-edit src/dytool/embed.ts -> POST /host/tasks)
    fresh = now - (edit_tasks.get("at") or 0) < EDIT_STALE_S
    for t in edit_tasks.get("list") or []:
        if t["status"] in ("running", "queued", "paused"):
            if fresh:
                add("edit", title=t["title"], step=t["detail"], pct=t["pct"], id=t["id"], can=t["can"],
                    secs=int(now - t["started"]) if t["started"] and t["status"] == "running" else None, wait=t["status"] != "running")
            continue
        ok, age = t["status"] == "completed", now - t["ended"]
        recent("edit", t["title"], t["ended"], ok, "" if ok else t["detail"], id=t["id"], can=t["can"])
        if age < (DONE_S if ok else ERR_S):
            note("edit", "ok" if ok else "err", "Xong" if ok else "Lỗi", t["title"])

    # Giọng nói
    for t in list(vs_tasks.values()):
        if t.get("state") == "run":
            add("voice", title=t.get("label") or "Việc giọng nói", step=t.get("detail") or "", pct=_pct(t.get("done") or 0, t.get("total") or 0),
                secs=int(now - t["at"]) if t.get("at") else None)
        elif t.get("state") in ("ok", "err"):
            recent("voice", t.get("label") or "Việc giọng nói", t.get("at"), t["state"] == "ok", t.get("msg") or "")
    for j in list(vs_jobs.values()):
        age = now - (j.get("at") or 0)
        if j.get("state") in ("ok", "err"):
            recent("voice", j.get("label") or "Đọc văn bản", j.get("at"), j["state"] == "ok", j.get("msg") or "",
                   quiet=j["state"] == "ok")          # đọc thử vài giây, trang tự phát -> khỏi báo xong
        if j.get("state") == "run":
            add("voice", title=j.get("label") or "Đọc văn bản", secs=int(age))
        elif j.get("state") == "err" and age < ERR_S:
            note("voice", "err", "Lỗi", j.get("label") or "Đọc văn bản")
        elif j.get("state") == "ok" and age < DONE_S:
            note("voice", "ok", "Xong", j.get("label") or "Đọc văn bản")
    if vs_state == "starting":
        add("voice", title="Đang nạp giọng nói")
    if model.get("phase") in ("downloading", "verifying"):
        add("voice", title="Tải model giọng nói", pct=_pct(model.get("done") or 0, model.get("total") or 0))

    # việc worker vừa xong
    if raw_last:
        m = (studio.meta(raw_last["video"]) or {}) if raw_last["kind"] == "made" and studio is not None else {}
        bad = not raw_last["stopped"] and (m.get("status") == "error" or bool(last and last["tone"] == "err"))
        recent(_owner(raw_last["kind"], raw_last["title"]), m.get("name") or raw_last["title"], raw_last["at"], not bad,
               "Đã dừng" if raw_last["stopped"] else (m.get("error") if m else (last or {}).get("detail")) if bad else raw_last["page"] if not m else "",
               kind=raw_last["kind"], vview=(last or {}).get("vview") or "")
    if last:                            # edit / đăng video (app.run_last)
        note(_owner("edit", last["title"]), {"muted": "ok"}.get(last["tone"], last["tone"]), last["head"],
             " · ".join(x for x in (last["title"], last["page"]) if x), id=last["id"] if last["tone"] == "err" else None, vview=last.get("vview"),
             detail=last.get("detail"))
    elif raw_last and raw_last["kind"] == "made":
        age, m = now - raw_last["at"], (studio.meta(raw_last["video"]) or {}) if studio is not None else {}
        if m.get("status") == "error" and not raw_last["stopped"] and age < ERR_S:
            note("make", "err", "Lỗi", m.get("name") or raw_last["title"])
        elif age < DONE_S:
            note("make", "ok", "Đã dừng" if raw_last["stopped"] else "Xong", raw_last["title"])

    for j in updates:
        add("sys", title=j["label"], pct=_pct(j["done"], j["total"]))

    out = []
    for s in segs.values():
        run = [t for t in s["tasks"] if not t.get("wait")]
        first = (run or s["tasks"] or [None])[0]
        s["recent"].sort(key=lambda r: -r["at"])
        s["first"], s["more"] = first, max(0, len(s["tasks"]) - 1)
        s["state"] = "run" if run else "wait" if first else s["note"]["tone"] if s["note"] else "idle"
        out.append(s)
    return out


def bar(acts: list, auto: bool) -> list:
    """Thanh dưới đáy (người dùng 2026-12-15): không có gì = đúng 1 ô "Đang rảnh" / "Đang chạy tự động"; nguồn nào có việc, vừa xong hay vừa lỗi
    thì hiện ô của nguồn đó, nhiều nguồn thì hiện hết cạnh nhau. Đang bật chạy tự
    động thì ô Reup luôn có mặt cạnh việc của app khác. Bấm vào đâu cũng mở ô nổi liệt kê hết."""
    busy = any(a["state"] != "idle" for a in acts)
    return [a for a in acts if a["state"] != "idle" or (busy and auto and a["key"] == "reup")] or [
        {"key": "", "name": "", "state": "idle", "idle": "Đang chạy tự động" if auto else "Đang rảnh", "first": None, "note": None, "more": 0}]
