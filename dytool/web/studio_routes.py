"""Cửa sổ Xem lại bản edit (timeline kiểu CapCut) của 1 video — editproj.py giữ dữ liệu, file này chỉ là đường vào.

Mở từ hộp xem video (nút "Xem lại bản edit") -> cửa sổ riêng /videos/<pid>/<vid>/studio (app desktop: open_window;
trình duyệt: window.open). Giao diện do static/studio.js vẽ từ JSON /studio/state. Việc cần máy chủ giọng nói / FFmpeg nặng
(đọc lại câu, xuất lại) chạy qua worker.side_job (bảng tiến trình, Dừng được) bằng _video_job của app.py — trạng thái ở
autoio._jobs, cửa sổ tự hỏi lại."""
from __future__ import annotations

import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

REVIEWABLE = ("review", "approved", "publish_now", "schedule_pending")
QUEUED = ("approved", "publish_now", "schedule_pending")
POS = {"top": 0.2, "mid": 0.45, "bottom": 0.68}      # vị trí chữ intro (tâm khối chữ, tỉ lệ chiều cao)
MEDIA_TYPES = {"mp4": "video/mp4", "m4a": "audio/mp4", "flac": "audio/flac", "wav": "audio/wav", "jpg": "image/jpeg",
               "png": "image/png"}


def register(app, store, data: Path, render, worker, video_job) -> None:
    from .. import autoio, editproj

    def row_of(pid: int, vid: str):
        return store.one("SELECT v.*, p.name page_name, p.platform FROM videos v JOIN pages p ON p.id=v.page_id "
                         "WHERE v.page_id=? AND v.id=?", (pid, vid))

    def page_of(pid: int):
        return store.one("SELECT * FROM pages WHERE id=?", (pid,))

    def bad(msg: str, code: int = 400):
        return PlainTextResponse(msg, code)

    def editable(row) -> str:
        """'' = sửa được; không thì lý do."""
        if row["status"] not in REVIEWABLE:
            return "Video đã gửi lên nền tảng / không còn ở bước duyệt — chỉ xem được"
        if worker.edit_state(row["page_id"], row["id"]) == "running":
            return "Video đang được edit — chờ xong"
        return ""

    @app.get("/videos/{pid}/{vid}/studio", response_class=HTMLResponse)
    def studio_page(request: Request, pid: int, vid: str):
        row = row_of(pid, vid)
        if not row:
            return bad("Không thấy video này", 404)
        sv = lambda n: int((Path(__file__).parent / "static" / n).stat().st_mtime)
        return render(request, "studio.html", v=row, has=editproj.exists(data, pid, vid), static_v=sv)

    @app.post("/videos/{pid}/{vid}/studio/open")
    def studio_open(pid: int, vid: str):
        """App desktop: mở cửa sổ riêng (204). Trình duyệt thường: 404 -> trang tự window.open."""
        row = row_of(pid, vid)
        if not row or not getattr(app.state, "open_window", None):
            return Response(status_code=404)
        try:
            app.state.open_window(f"studio{pid}_{vid}", f"/videos/{pid}/{vid}/studio",
                                  f"Xem lại bản edit · {row['page_name']} · dytool", (1440, 900))
        except Exception as e:      # noqa: BLE001
            print("Không mở được cửa sổ Xem lại bản edit:", e, flush=True)
            return Response(status_code=404)
        return Response(status_code=204)

    @app.get("/videos/{pid}/{vid}/studio/state")
    def studio_state(pid: int, vid: str):
        row = row_of(pid, vid)
        if not row:
            return bad("Không thấy video này", 404)
        st = editproj.state(data, pid, vid)
        if st is None:
            return JSONResponse({"none": True, "status": row["status"]})
        job = autoio.job(pid, vid) or {}
        st["io"] = io_info(pid, vid)
        st.update(status=row["status"], page=row["page_name"], why_locked=editable(row),
                  title=(row["caption"] or row["desc_vi"] or row["desc"] or "")[:120],
                  job={"state": job.get("state", ""), "msg": job.get("msg", ""), "at": job.get("at", 0)},
                  now=time.time())
        return JSONResponse(st)

    def io_info(pid: int, vid: str) -> dict | None:
        """Intro / outro tự động của video (chỉ kiểu nối đoạn: có file intro.mp4 / outro.mp4 riêng) cho dòng thời gian."""
        st = autoio.io_state(data, pid, vid)
        if not st or st.get("mode") != "seg":
            return None
        t = autoio.texts(data, pid, vid) or {}
        d = autoio.io_dir(data, pid, vid)
        out = {}
        for kind in ("intro", "outro"):
            spec, f = (st.get("auto") or {}).get(kind), d / f"{kind}.mp4"
            if not spec or not f.is_file():
                out[kind] = None
                continue
            item = {"url": f"/videos/{pid}/{vid}/studio/f/{kind}.mp4?v={int(f.stat().st_mtime)}",
                    "dur": float(spec.get("dur") or 0) or _media_len(f)}
            if kind == "intro":
                item.update(title=t.get("intro_title", ""), own=bool(t.get("intro_own")),
                            pos=spec.get("ty_pos") or "auto", ty=spec.get("ty"))
            else:
                item.update(name=t.get("outro_name", ""), cta=t.get("outro_cta", ""),
                            voice=bool(spec.get("voice")))
            out[kind] = item
        out["dirty"] = bool(t.get("dirty"))
        return out if (out["intro"] or out["outro"]) else None

    def _media_len(f: Path) -> float:
        from ..editor import duration
        try:
            return float(duration(f))
        except Exception:      # noqa: BLE001
            return 0.0

    @app.get("/videos/{pid}/{vid}/studio/f/{name:path}")
    def studio_file(pid: int, vid: str, name: str):
        try:
            p = editproj.media(data, pid, vid, name)
        except ValueError:
            p = None
        if not p:
            return bad("Không có file này", 404)
        return FileResponse(p, media_type=MEDIA_TYPES.get(p.suffix.lstrip("."), "application/octet-stream"),
                            headers={"Cache-Control": "no-cache"})

    def _ctx(pid: int, vid: str):
        row, page = row_of(pid, vid), page_of(pid)
        if not row or not page:
            raise LookupError("Không thấy video này")
        why = editable(row)
        if why:
            raise PermissionError(why)
        if not editproj.exists(data, pid, vid):
            raise LookupError("Video này chưa có dự án edit — bấm Edit lại")
        return row, page

    @app.post("/videos/{pid}/{vid}/studio/line/{i}")
    async def studio_line(request: Request, pid: int, vid: str, i: int):
        """act: read (đọc lại chữ trong ô) · redo (dịch lại theo hint) · voice (đọc giọng khác) · gender (đổi nam / nữ)
        · mute / unmute (bỏ / dùng lại lồng tiếng câu này)."""
        form = await request.form()
        act = str(form.get("act") or "")
        try:
            row, page = _ctx(pid, vid)
        except (LookupError, PermissionError) as e:
            return bad(str(e))
        if act in ("mute", "unmute"):
            from starlette.concurrency import run_in_threadpool
            try:
                await run_in_threadpool(editproj.set_muted, data, pid, vid, i, act == "mute")
            except Exception as e:      # noqa: BLE001
                return bad(f"Chưa đổi được: {e}")
            return JSONResponse({"ok": True})
        if act not in ("read", "redo", "voice", "gender"):
            return bad("Thao tác không hợp lệ")
        text = " ".join(str(form.get("text") or "").split())[:400]
        hint = str(form.get("hint") or "natural")
        gender = str(form.get("gender") or "")
        if act == "read" and not text:
            return bad("Câu đang trống")
        s = store.video_settings(page, row)
        ecfg = worker.page_edit_cfg(page, s)
        title = {"read": "Đọc lại câu", "redo": "Dịch lại câu", "voice": "Đọc câu bằng giọng khác",
                 "gender": "Đổi giọng câu"}[act]
        why = video_job(page, vid, f"{title} {i + 1}", lambda: editproj.redo_line(
            data, pid, vid, i, ecfg, text=text if act == "read" else None, hint=hint if act == "redo" else None,
            gender=gender if act == "gender" else None, new_seed=act == "voice"))
        return bad(why) if why else JSONResponse({"ok": True, "job": True})

    @app.post("/videos/{pid}/{vid}/studio/sub/{k}")
    async def studio_sub(request: Request, pid: int, vid: str, k: int):
        form = await request.form()
        try:
            _ctx(pid, vid)
            editproj.set_sub_text(data, pid, vid, k, str(form.get("text") or ""))
        except (LookupError, PermissionError, ValueError) as e:
            return bad(str(e))
        return JSONResponse({"ok": True})

    @app.post("/videos/{pid}/{vid}/studio/look")
    async def studio_look(request: Request, pid: int, vid: str):
        form = await request.form()
        try:
            _ctx(pid, vid)
            band = None
            if form.get("band"):
                a, b = (float(x) for x in str(form["band"]).split(",")[:2])
                band = (a, b)
            box = int(form["box"]) if str(form.get("box") or "").isdigit() else None
            editproj.set_look(data, pid, vid, band=band, box=box, box_off=form.get("off") == "1")
        except (LookupError, PermissionError, ValueError) as e:
            return bad(str(e))
        return JSONResponse({"ok": True})

    @app.post("/videos/{pid}/{vid}/studio/io")
    async def studio_io(request: Request, pid: int, vid: str):
        """Sửa chữ intro / outro ngay trong cửa sổ: lưu chữ (+ vị trí chữ intro) rồi dựng lại đoạn đó (autoio.rerender,
        chỉ đoạn đổi được dựng lại, nối lại không mã hoá video chính). act: save · follow (chữ intro theo cover)."""
        form = await request.form()
        act = str(form.get("act") or "save")
        try:
            row, page = _ctx(pid, vid)
        except (LookupError, PermissionError) as e:
            return bad(str(e))
        st = autoio.io_state(data, pid, vid)
        if not st or st.get("mode") != "seg":
            return bad("Video này không có intro / outro tự động sửa được ở đây")
        get = lambda k: str(form[k]) if k in form else None      # ô không gửi = giữ nguyên
        if act == "follow":
            st.setdefault("texts", {}).pop("intro_title", None)
            autoio._save(data, pid, vid, st)
        elif act == "save":
            autoio.set_texts(data, pid, vid, get("intro_title"), get("outro_name"), get("outro_cta"))
        else:
            return bad("Thao tác không hợp lệ")
        pos = get("pos")
        it = (st.get("auto") or {}).get("intro")
        if pos and it is not None:
            st = autoio.io_state(data, pid, vid)
            it = st["auto"]["intro"]
            if pos in POS:
                it.update(ty=POS[pos], ty_pos=pos)
            elif pos == "auto" and it.get("ty_pos"):
                it.pop("ty", None)
                it.pop("ty_pos", None)          # prepare_intro tự chọn lại chỗ đặt chữ
            autoio._save(data, pid, vid, st)
        back = store.set_video_if(vid, pid, QUEUED, status="review")
        if back:
            store.log(f"[{page['name']}] {vid}: sửa chữ intro / outro -> về Chờ duyệt", page_id=pid)
        s = store.video_settings(page, row)
        dub = worker.page_edit_cfg(page, s).get("dub")

        def still_ok():
            r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            return bool(r) and r["status"] in REVIEWABLE

        def run():
            msg = autoio.rerender(data, page, vid, s, dub, still_ok)
            store.set_video_if(vid, pid, REVIEWABLE, error=None)
            return msg
        why = video_job(page, vid, "Dựng lại intro / outro", run)
        return bad(why) if why else JSONResponse({"ok": True, "job": True, "held": bool(back)})

    @app.post("/videos/{pid}/{vid}/studio/export")
    def studio_export(pid: int, vid: str):
        try:
            row, page = _ctx(pid, vid)
        except (LookupError, PermissionError) as e:
            return bad(str(e))
        # video đã duyệt (chờ đăng / chờ gửi lịch): về Chờ duyệt trước khi thay nội dung — đã sửa thì phải duyệt lại
        back = store.set_video_if(vid, pid, QUEUED, status="review")
        if back:
            store.log(f"[{page['name']}] {vid}: sửa ở Xem lại bản edit -> về Chờ duyệt", page_id=pid)
        s = store.video_settings(page, row)
        ecfg = worker.page_edit_cfg(page, s)

        def still_ok():
            r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            return bool(r) and r["status"] in REVIEWABLE

        def run():
            msg = editproj.rerender(data, page, vid, s, ecfg, still_ok=still_ok)
            store.set_video_if(vid, pid, REVIEWABLE, error=None)     # đổi giờ cập nhật -> trang app vẽ lại video mới
            return msg
        why = video_job(page, vid, "Xuất lại bản edit", run)
        if why:
            return bad(why)
        return JSONResponse({"ok": True, "job": True, "held": bool(back)})
