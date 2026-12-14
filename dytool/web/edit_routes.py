"""dytool Edit (dytool/edit_app.py): mở từ menu chọn khu, mở 1 video của dytool trong đó, nhận video nó gửi về (edit_link.py).
Trình edit là tiến trình riêng — ở đây chỉ bấm mở và nhận."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response

REVIEWABLE = ("review", "approved", "publish_now", "schedule_pending")
QUEUED = ("approved", "publish_now", "schedule_pending")


def open_app() -> Response:
    """Mở trình edit, hoặc đưa cửa sổ đang mở lên."""
    from .. import edit_app
    if not edit_app.dist_dir():
        return PlainTextResponse("Máy này chưa có dytool Edit.", 400)
    if not (edit_app.running() and edit_app.show_running()):
        edit_app.launch()
    return Response(status_code=204, headers={"HX-Trigger": json.dumps({"dy-note": "Đang mở dytool Edit…"})})


def register(app: FastAPI, tpl, store, data: Path, worker, video_job, made) -> None:
    from .. import edit_app, edit_link
    tpl.env.globals["has_edit"] = lambda: edit_app.dist_dir() is not None     # máy chưa có trình edit thì không hiện mục này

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
            return PlainTextResponse("Video đang được edit — chờ xong rồi mở", 400)
        title = " ".join(str(row["caption"] or row["desc_vi"] or row["desc"] or vid).split("#")[0].split())[:60].strip() or vid
        try:
            edit_link.invite_video(data, pid, vid, title, back(request),
                                   "" if row["status"] in REVIEWABLE else "Video này đã gửi lên nền tảng nên không thay được. Bấm Xuất để lưu thành file.")
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return open_app()

    @app.post("/made/{vid}/edit-app")
    def edit_made(request: Request, vid: str):
        m = made.meta(vid)
        if not m or m.get("status") != "done":
            return PlainTextResponse("Video này chưa tạo xong", 400)
        title = (m.get("idea") or {}).get("title") or m.get("name") or "Video tự tạo"
        edit_link.invite_made(data, vid, str(title)[:60], back(request))
        return open_app()

    def take(key: str, sig: str) -> str:
        """Nhận 1 video gửi về. Trả lời nhắn; không nhận được -> ValueError."""
        ask = edit_link.read_ask(key, sig)
        if not ask or not (edit_link.folder(key, sig) / "out.json").is_file():
            raise ValueError("Không thấy video dytool Edit gửi về")
        if ask["kind"] == "made":
            vid = ask["vid"]
            m = made.meta(vid)
            if not m or m.get("status") != "done":
                raise ValueError("Video này không còn ở dytool Create")
            d = made.dir(vid)
            edit_link.put_back(key, sig, d / "video.mp4", d / edit_link.MARK, False)
            info = edit_link._probe(d / "video.mp4")
            made._write(vid, duration=round(info["dur"], 1), size=(d / "video.mp4").stat().st_size)
            return "Đã thay video trong Thư viện của dytool Create."
        pid, vid = int(ask["pid"]), str(ask["vid"])
        row = store.one("SELECT * FROM videos WHERE id=? AND page_id=?", (vid, pid))
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        if not row or not page:
            raise ValueError("Video này không còn trong danh sách của dytool. Bấm Xuất để lưu thành file.")
        if row["status"] not in REVIEWABLE:
            raise ValueError("Video này đã gửi lên nền tảng nên không thay được. Bấm Xuất để lưu thành file.")
        if worker.edit_state(pid, vid) == "running":
            raise ValueError("dytool đang edit lại video này. Chờ xong rồi gửi lại.")
        # video đã duyệt: về Chờ duyệt trước khi thay nội dung — đã sửa thì phải duyệt lại
        if store.set_video_if(vid, pid, QUEUED, status="review"):
            store.log(f"[{page['name']}] {vid}: sửa trong dytool Edit -> về Chờ duyệt", page_id=pid)

        def still_ok():
            r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            return bool(r) and r["status"] == "review"

        def run():
            edit_link.put_back(key, sig, edit_link.edited_path(data, pid, vid), edit_link._proj(data, pid, vid) / edit_link.MARK,
                               bool(store.video_settings(page, row).get("audio_norm", True)), still_ok)
            store.set_video_if(vid, pid, ("review",), error=None)
            return "đã thay bằng bản từ dytool Edit"
        why = video_job(page, vid, "Nhận video từ dytool Edit", run)
        if why:
            raise ValueError(why)
        return f"Đã gửi về Chờ duyệt của kênh {page['name']}."

    @app.post("/edit/return")
    async def edit_return(request: Request):
        from starlette.concurrency import run_in_threadpool
        b = await request.json()
        try:
            return JSONResponse({"msg": await run_in_threadpool(take, str(b.get("key")), str(b.get("sig")))})
        except (ValueError, RuntimeError) as e:
            return PlainTextResponse(str(e), 400)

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
                store.log(f"Chưa nhận được video từ dytool Edit: {e}", "warn")
    t = threading.Timer(8, late)
    t.daemon = True
    t.start()
