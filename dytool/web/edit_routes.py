"""dytool Edit (dytool/edit_app.py): mở từ menu chọn khu, mở 1 video của dytool trong đó, nhận video nó gửi về (edit_link.py).
Trình edit là tiến trình riêng — ở đây chỉ bấm mở và nhận."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

REVIEWABLE = ("review", "approved", "publish_now", "schedule_pending")
QUEUED = ("approved", "publish_now", "schedule_pending")
RAW = ("new", "downloaded", "failed")           # chưa edit: người dùng tự dựng trong dytool Edit
SENT_MSG = "Video này đã gửi lên nền tảng nên không thay được. Bấm Xuất để lưu thành file."
NEWER_MSG = "dytool đã edit lại video này sau khi bạn mở nó ở đây. Gửi về sẽ thay mất bản mới đó."


class Newer(ValueError):
    pass


def open_app() -> Response:
    """Mở trình edit, hoặc đưa cửa sổ đang mở lên."""
    from .. import edit_app
    if not edit_app.dist_dir():
        return PlainTextResponse("Máy này chưa có dytool Edit.", 400)
    if not (edit_app.running() and edit_app.show_running()):
        edit_app.launch()
    return note("Đang mở dytool Edit…")


def note(msg: str) -> Response:
    return Response(status_code=204, headers={"HX-Trigger": json.dumps({"dy-note": msg})})


def register(app: FastAPI, tpl, store, data: Path, worker, video_job, made) -> None:
    from .. import edit_app, edit_link, progress
    tpl.env.globals["has_edit"] = lambda: edit_app.dist_dir() is not None     # máy chưa có trình edit thì không hiện mục này
    # nhãn Đang sửa / Đã sửa tay ở danh sách video (hand = video chưa edit, đang tự dựng)
    tpl.env.globals["edit_mark"] = lambda v: "editing" if v["hand"] and v["status"] in RAW else edit_link.label(data, v["page_id"], v["id"])

    def back(request: Request) -> str:
        host = request.url.port or 80
        return f"http://127.0.0.1:{host}"

    @app.post("/edit/open")
    def edit_open():
        return open_app()

    @app.post("/videos/{pid}/{vid}/edit-app")
    def edit_video(request: Request, pid: int, vid: str):
        """Mở video đã edit trong dytool Edit: hình, tiếng nền, từng câu lồng tiếng, phụ đề nằm sẵn trên dòng thời gian."""
        row = store.one("SELECT v.*, p.name page_name FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.page_id=? AND v.id=?", (pid, vid))
        if not row:
            return PlainTextResponse("Không thấy video này", 404)
        if worker.edit_state(pid, vid) == "running":
            return PlainTextResponse("Video đang được tải / edit — chờ xong rồi mở", 400)
        title = " ".join(str(row["caption"] or row["desc_vi"] or row["desc"] or vid).split("#")[0].split())[:60].strip() or vid
        here = back(request)

        def invite():
            raw = row["status"] in RAW
            if raw and not store.set_video_if(vid, pid, RAW, status="downloaded", hand=int(time.time()), error=None):
                raise ValueError("Video vừa đổi trạng thái. Mở lại video để xem mới.")
            edit_link.invite_video(data, pid, vid, title, here, "" if raw or row["status"] in REVIEWABLE else SENT_MSG)
            if raw:
                store.log(f"[{row['page_name']}] {vid}: tự dựng trong dytool Edit", page_id=pid)
        if row["status"] in RAW:
            worker.cancel_manual(pid, vid)
            if not edit_link.raw_path(data, vid).is_file():
                def fetch():                    # chưa có file trên máy: tải xong thì tự mở
                    page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
                    worker._tdl_retry_at = 0
                    worker._download(page, row)
                    progress.check()
                    if not edit_link.raw_path(data, vid).is_file():
                        raise RuntimeError("Chưa tải được video từ Douyin")
                    invite()
                    open_app()
                    return "đã tải, đang mở trong dytool Edit"
                why = video_job(store.one("SELECT * FROM pages WHERE id=?", (pid,)), vid, "Tải video để tự dựng", fetch)
                return PlainTextResponse(why, 400) if why else note("Đang tải video, xong sẽ tự mở dytool Edit…")
        try:
            invite()
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return open_app()

    @app.post("/made/{vid}/edit-app")
    def edit_made(request: Request, vid: str):
        m = made.meta(vid)
        if not m or m.get("status") != "done":
            return PlainTextResponse("Video này chưa tạo xong", 400)
        title = (m.get("idea") or {}).get("title") or m.get("name") or "Video tự tạo"
        try:
            edit_link.invite_made(data, vid, str(title)[:60], back(request))
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return open_app()

    def take(key: str, sig: str, force: bool = False) -> str:
        """Nhận 1 video gửi về. Trả lời nhắn; không nhận được -> ValueError; dytool có bản mới hơn -> Newer (force = vẫn thay)."""
        ask = edit_link.read_ask(key, sig)
        if not ask or not (edit_link.folder(key, sig) / "out.json").is_file():
            raise ValueError("Không thấy video dytool Edit gửi về")
        if ask["kind"] == "made":
            vid = ask["vid"]
            m = made.meta(vid)
            if not m or m.get("status") != "done":
                raise ValueError("Video này không còn ở dytool Create")
            if edit_link.newer(ask, sig) and not force:
                raise Newer(NEWER_MSG.replace("edit lại", "tạo lại"))
            d = made.dir(vid)
            edit_link.put_back(key, sig, d / "video.mp4", d / edit_link.MARK, False)
            info = edit_link._probe(d / "video.mp4")
            made._write(vid, duration=round(info["dur"], 1), size=(d / "video.mp4").stat().st_size)
            edit_link.say(key, sig, True, "Đã thay video trong Thư viện của dytool Create.")
            return "Đã thay video trong Thư viện của dytool Create."
        pid, vid = int(ask["pid"]), str(ask["vid"])
        row = store.one("SELECT * FROM videos WHERE id=? AND page_id=?", (vid, pid))
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        if not row or not page:
            raise ValueError("Video này không còn trong danh sách của dytool. Bấm Xuất để lưu thành file.")
        allowed = REVIEWABLE + RAW if ask["kind"] == "raw" else REVIEWABLE
        if row["status"] not in allowed:
            raise ValueError("dytool đang chuẩn bị edit lại video này. Chờ xong rồi gửi lại." if row["status"] in RAW else
                             SENT_MSG if row["status"] in ("uploading", "scheduled", "uploaded") else "Video này đã bị bỏ ở dytool. Bấm Xuất để lưu thành file.")
        if worker.edit_state(pid, vid) == "running":
            raise ValueError("dytool đang edit lại video này. Chờ xong rồi gửi lại.")
        if edit_link.newer(ask, sig) and not force:
            raise Newer(NEWER_MSG)
        # video đã duyệt: về Chờ duyệt trước khi thay nội dung — đã sửa thì phải duyệt lại
        if store.set_video_if(vid, pid, QUEUED, status="review"):
            store.log(f"[{page['name']}] {vid}: sửa trong dytool Edit -> về Chờ duyệt", page_id=pid)

        def still_ok():
            r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            return bool(r) and r["status"] in (("review",) + RAW if ask["kind"] == "raw" else ("review",))

        def run():
            msg = ""
            try:
                first = row["status"] in RAW            # tự dựng từ video gốc: chưa có caption, cover
                cap, desc = worker.hand_caption(page, row) if first else ("", "")
                edit_link.put_back(key, sig, edit_link.edited_path(data, pid, vid), edit_link._proj(data, pid, vid) / edit_link.MARK,
                                   bool(store.video_settings(page, row).get("audio_norm", True)), still_ok,
                                   raw=ask["kind"] == "raw" or bool((edit_link.came_back(data, pid, vid) or {}).get("raw")))
                if first:
                    worker.cancel_manual(pid, vid)
                    store.set_video_if(vid, pid, RAW, status="review", caption=cap, hand=None, error=None)
                else:
                    store.set_video_if(vid, pid, ("review",), hand=None, error=None)
                msg = f"Đã vào Chờ duyệt của kênh {page['name']}."
            except progress.Cancelled:
                edit_link.drop(key, sig)
                edit_link.say(key, sig, False, "Đã dừng ở dytool nên video chưa được thay.")
                raise
            except Exception as e:      # noqa: BLE001 — báo lại cho trình edit, gửi lại được
                edit_link.drop(key, sig)
                edit_link.say(key, sig, False, str(e)[:300])
                raise
            edit_link.say(key, sig, True, msg)
            if first:
                worker.hand_cover(page, row, cap, desc)
            return "đã nhận bản từ dytool Edit"
        why = video_job(page, vid, "Nhận video từ dytool Edit", run)
        if why:
            raise ValueError(why)
        return f"Đang vào Chờ duyệt của kênh {page['name']}."

    @app.post("/edit/return")
    async def edit_return(request: Request):
        from starlette.concurrency import run_in_threadpool
        b = await request.json()
        try:
            return JSONResponse({"msg": await run_in_threadpool(take, str(b.get("key")), str(b.get("sig")), bool(b.get("force")))})
        except Newer as e:
            return PlainTextResponse(str(e), 409)
        except (ValueError, RuntimeError) as e:
            return PlainTextResponse(str(e), 400)

    @app.post("/edit/show")
    async def edit_show(request: Request):
        """dytool Edit bấm "Duyệt trong dytool": đưa cửa sổ lên, mở đúng video. Không chạy trong app desktop -> trả địa chỉ để mở."""
        from starlette.concurrency import run_in_threadpool
        b = await request.json()
        try:
            ask = edit_link.read_ask(str(b.get("key")), str(b.get("sig")))
        except ValueError:
            ask = None
        if not ask or Path(ask["data"]) != Path(data):
            return PlainTextResponse("Không còn video này ở dytool.", 400)
        if ask["kind"] == "made":
            url = f"/made/library?v={ask['vid']}"
            js = f"location.assign({json.dumps(url)})"
        else:
            k = f"{int(ask['pid'])}:{ask['vid']}"
            url = f"/?v={k}"
            js = f"void (window.__dyOpenView ? window.__dyOpenView({json.dumps(k)}) : location.assign({json.dumps(url)}))"
        if not app.state.run_js or not app.state.show_window:
            return JSONResponse({"url": url})

        def go():
            app.state.show_window()
            app.state.run_js(js)
        await run_in_threadpool(go)
        return JSONResponse({"ok": True})

    def late():
        """Video gửi về lúc dytool đang tắt."""
        for key, sig in edit_link.returned():
            ask = edit_link.read_ask(key, sig)
            if not ask or Path(ask["data"]) != Path(data):          # của app khác (bản beta, app mẫu)
                continue
            try:
                take(key, sig)
            except (ValueError, RuntimeError) as e:
                edit_link.drop(key, sig)
                edit_link.say(key, sig, False, str(e))
                store.log(f"Chưa nhận được video từ dytool Edit: {e}", "warn")
    t = threading.Timer(8, late)
    t.daemon = True
    t.start()
