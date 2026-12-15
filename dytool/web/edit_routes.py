"""dytool Edit (dytool/edit_app.py) trong dytool: trang /edit, mở 1 video của dytool trong đó, nhận video nó gửi về (edit_link.py).
Khung nhúng nằm ngoài <body> (base.html __dyEdit) nên sang trang khác trình edit vẫn chạy tiếp."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response

REVIEWABLE = ("review", "approved", "publish_now", "schedule_pending")
QUEUED = ("approved", "publish_now", "schedule_pending")
RAW = ("new", "downloaded", "failed")           # chưa edit: người dùng tự dựng trong dytool Edit
SENT_MSG = "Video này đã gửi lên nền tảng nên không thay được. Bấm Xuất để lưu thành file."
OWN = "edit"                                    # videos.source của video tự dựng trong dytool Edit
NEWER_MSG = "dytool đã edit lại video này sau khi bạn mở nó ở đây. Gửi về sẽ thay mất bản mới đó."


# cài đặt kênh trình edit dùng được: giọng, tốc độ đọc, phụ đề, cách dịch tên riêng
CHANNEL_KEYS = ("voice_male_profile", "voice_female_profile", "dub_pace", "dub_orig", "dub_enabled", "subs_enabled", "dub_tone", "glossary", "edit_tpl")


class Newer(ValueError):
    pass


def open_app() -> Response:
    """Sang trang Edit (trang đó hỏi /host/link/next rồi tự mở video vừa mời)."""
    from .. import edit_app
    if not edit_app.dist_dir():
        return PlainTextResponse("Máy này chưa có dytool Edit.", 400)
    return Response(status_code=204, headers={"HX-Trigger": json.dumps({"dy-go": "/edit"})})


def note(msg: str) -> Response:
    return Response(status_code=204, headers={"HX-Trigger": json.dumps({"dy-note": msg})})


def register(app: FastAPI, tpl, store, data: Path, worker, video_job, made, render) -> None:
    from .. import edit_app, edit_link, edit_store, edit_tpl, progress
    tpl.env.globals["edit_templates"] = edit_tpl.every
    tpl.env.globals["has_edit"] = lambda: edit_app.dist_dir() is not None     # máy chưa có trình edit thì không hiện mục này
    # nhãn Đang sửa / Đã sửa tay ở danh sách video (hand = video chưa edit, đang tự dựng)
    tpl.env.globals["edit_mark"] = lambda v: "editing" if v["hand"] and v["status"] in RAW else edit_link.label(data, v["page_id"], v["id"])

    base = {"url": ""}

    def save_channels() -> None:
        """Danh sách kênh + đồ của kênh cho trình edit (đọc được cả khi dytool đang tắt)."""
        rows = []
        for p in store.q("SELECT * FROM pages ORDER BY enabled DESC, id"):
            s = store.page_settings(p)
            logo = data / "avatars" / f"p{p['id']}.png"
            rows.append({"id": p["id"], "name": p["name"], "platform": p["platform"], "on": bool(p["enabled"]), "logo": str(logo) if logo.is_file() else "",
                         **{k: s.get(k) for k in CHANNEL_KEYS}})
        edit_link.save_channels(data, base["url"], rows)

    @app.middleware("http")
    async def _channels(request: Request, call_next):
        resp = await call_next(request)
        here = f"http://127.0.0.1:{request.url.port or 80}"
        if resp.status_code < 400 and (request.method == "POST" or base["url"] != here) and not request.url.path.startswith(("/edit/", "/host/")):
            from starlette.concurrency import run_in_threadpool
            base["url"] = here
            try:
                await run_in_threadpool(save_channels)
            except Exception as e:      # noqa: BLE001 — chỉ là bản chép cho trình edit
                print("channels.json:", e, flush=True)
        return resp

    def back(request: Request) -> str:
        host = request.url.port or 80
        return f"http://127.0.0.1:{host}"

    moving = {"run": False, "err": ""}

    def move():
        try:
            edit_store.move_old()
            moving["err"] = ""
        except Exception as e:      # noqa: BLE001 — hiện ở trang Edit, bấm Thử lại
            moving["err"] = str(e) or type(e).__name__
        finally:
            moving["run"] = False

    @app.get("/edit", response_class=HTMLResponse)
    def edit_page(request: Request, retry: int = 0):
        if not edit_app.dist_dir():
            return render(request, "edit_app.html", state="none", err="")
        if data.resolve() == edit_app.ROOT / "data" and (edit_store.to_move() or moving["run"]):
            if not moving["run"] and (retry or not moving["err"]):
                moving.update(run=True, err="")
                threading.Thread(target=move, daemon=True, name="edit-move").start()
            return render(request, "edit_app.html", state="error" if moving["err"] else "moving", err=moving["err"])
        if data.resolve() == edit_app.ROOT / "data" and not edit_store.MOVED.is_file():
            edit_store.move_old()
        return render(request, "edit_app.html", state="ready", err="")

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
                    if app.state.run_js:
                        app.state.run_js("window.__dyGo && __dyGo('/edit')")
                    return "đã tải, mở trong dytool Edit"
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
        if m.get("format") == "hyper":                       # Create: đưa MP4 của bản đang xem sang (chưa xuất thì xuất trước)
            from ..made.project import _link
            f, out = made.mp4(vid, m), made.dir(vid) / "video.mp4"
            if not f:
                return PlainTextResponse("Bản này chưa xuất MP4", 400)
            if f != out:
                _link(f, out)
            made._write(vid, edit_ver=m.get("ver"), **({"edited_ver": None} if m.get("edited_ver") != m.get("ver") else {}))             # file Edit gửi về thuộc bản này (dù lúc đó đang xem bản khác)
        title = (m.get("idea") or {}).get("title") or m.get("name") or "Video tự tạo"
        try:
            edit_link.invite_made(data, vid, str(title)[:60], back(request))
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return open_app()

    def working(pid: int, vid: str) -> bool:
        """Video đang có việc chạy ở dytool (làm cover, tự kiểm tra… của lần gửi trước)."""
        from .. import autoio
        return (autoio._jobs.get(f"{pid}_{vid}") or {}).get("state") in ("waiting", "running")

    later: dict[str, tuple[str, bool]] = {}         # gói -> (bản, force) gửi về lúc dytool còn bận với video đó: nhận sau
    later_lock = threading.Lock()

    def take_later(pid: int, vid: str, key: str, sig: str, force: bool) -> None:
        with later_lock:
            new = key not in later
            later[key] = (sig, force)
        if not new:
            return

        def wait():
            while working(pid, vid):
                time.sleep(0.5)
            with later_lock:
                s, f = later.pop(key)
            try:
                take(key, s, f)
            except (ValueError, RuntimeError) as e:
                edit_link.drop(key, s)
                edit_link.say(key, s, False, str(e))
        threading.Thread(target=wait, daemon=True, name=f"edit-later-{vid}").start()

    def take(key: str, sig: str, force: bool = False) -> str:
        """Nhận 1 video gửi về. Trả lời nhắn; không nhận được -> ValueError; dytool có bản mới hơn -> Newer (force = vẫn thay)."""
        ask = edit_link.read_ask(key, sig)
        if not ask or not (edit_link.folder(key, sig) / "out.json").is_file():
            raise ValueError("Không thấy video dytool Edit gửi về")
        if ask["kind"] == "made":
            vid = ask["vid"]
            m = made.meta(vid)
            if not m or m.get("status") != "done":
                raise ValueError("Video này không còn ở Create")
            if edit_link.newer(ask, sig) and not force:
                raise Newer(NEWER_MSG.replace("edit lại", "tạo lại"))
            d = made.dir(vid)
            edit_link.put_back(key, sig, d / "video.mp4", d / edit_link.MARK, False)
            info = edit_link._probe(d / "video.mp4")
            made._write(vid, duration=round(info["dur"], 1), size=(d / "video.mp4").stat().st_size,
                        **({"edited_ver": m.get("edit_ver") or m.get("ver")} if m.get("ver") else {}))
            edit_link.say(key, sig, True, "Đã thay video trong Thư viện của Create.")
            return "Đã thay video trong Thư viện của Create."
        pid, vid = int(ask["pid"]), str(ask["vid"])
        if working(pid, vid):
            take_later(pid, vid, key, sig, force)
            return "dytool đang làm nốt việc trước của video này, xong sẽ nhận bản mới."
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        own = ask["kind"] == "own" and bool(page) and not (edit_link.folder(key, sig) / "in").is_file()
        if own:                 # dự án tự dựng, gửi vào kênh lần đầu: thêm video mới (hand: luồng tự động không đụng tới)
            secs = edit_link._probe(edit_link.folder(key, sig) / "out.mp4")["dur"]
            store.add_video(pid, {"id": vid, "desc": ask["title"], "duration": secs}, OWN)
            store.set_video_if(vid, pid, ("new",), status="downloaded", hand=int(time.time()), desc_vi=ask["title"])
            store.log(f"[{page['name']}] {vid}: video tự dựng gửi từ dytool Edit", page_id=pid)
        row = store.one("SELECT * FROM videos WHERE id=? AND page_id=?", (vid, pid))
        if not row or not page:
            raise ValueError("Video này không còn trong danh sách của dytool. Bấm Xuất để lưu thành file.")
        first_ok = ask["kind"] in ("raw", "own")            # video chưa có bản edit nào: nhận lúc còn Đã tải
        allowed = REVIEWABLE + RAW if first_ok else REVIEWABLE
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
            return bool(r) and r["status"] in (("review",) + RAW if first_ok else ("review",))

        def forget():
            if own:             # chưa nhận được file nào thì không để lại dòng trống trong danh sách
                store.delete_video_if(vid, pid, RAW)

        def run():
            msg = ""
            try:
                first = row["status"] in RAW            # tự dựng từ video gốc: chưa có caption, cover
                cap, desc = worker.hand_caption(page, row) if first else ("", "")
                edit_link.put_back(key, sig, edit_link.edited_path(data, pid, vid), edit_link._proj(data, pid, vid) / edit_link.MARK,
                                   bool(store.video_settings(page, row).get("audio_norm", True)), still_ok,
                                   raw=first_ok or bool((edit_link.came_back(data, pid, vid) or {}).get("raw")))
                if first:
                    worker.cancel_manual(pid, vid)
                    store.set_video_if(vid, pid, RAW, status="review", caption=cap, hand=None, error=None)
                else:
                    store.set_video_if(vid, pid, ("review",), hand=None, error=None)
                if own:
                    (edit_link.folder(key, sig) / "in").write_text("", "utf-8")
                msg = f"Đã vào Chờ duyệt của kênh {page['name']}."
            except progress.Cancelled:
                forget()
                edit_link.drop(key, sig)
                edit_link.say(key, sig, False, "Đã dừng ở dytool nên video chưa được thay.")
                raise
            except Exception as e:      # noqa: BLE001 — báo lại cho trình edit, gửi lại được
                forget()
                edit_link.drop(key, sig)
                edit_link.say(key, sig, False, str(e)[:300])
                raise
            edit_link.say(key, sig, True, msg)
            if first:
                worker.hand_cover(page, row, cap, desc)
            return "đã nhận bản từ dytool Edit"
        why = video_job(page, vid, "Nhận video từ dytool Edit", run)
        if why:
            forget()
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

    @app.post("/edit/template")
    async def edit_template(request: Request):
        """dytool Edit gán / bỏ mẫu của 1 kênh."""
        from starlette.concurrency import run_in_threadpool
        b = await request.json()

        def go():
            page = store.one("SELECT * FROM pages WHERE id=?", (int(b.get("channel") or 0),))
            tid = str(b.get("tpl") or "")
            if not page or not edit_tpl.ID_RE.fullmatch(tid):
                return PlainTextResponse("Không còn kênh này ở dytool.", 400)
            s = store.page_settings(page)
            if b.get("on"):
                s["edit_tpl"] = tid
            elif s.get("edit_tpl") == tid:
                s["edit_tpl"] = ""
            store.save_page_settings(page["id"], s)
            t = edit_tpl.read(tid)
            store.log(f"[{page['name']}] " + (f"dùng mẫu dytool Edit “{t['name'] if t else tid}”" if b.get("on") else "thôi dùng mẫu dytool Edit"), page_id=page["id"])
            save_channels()
            return JSONResponse({"ok": True})
        return await run_in_threadpool(go)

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
            url = f"/made/p/{ask['vid']}"
            js = f"window.__dyGo({json.dumps(url)})"
        else:
            k = f"{int(ask['pid'])}:{ask['vid']}"
            url = f"/reup?v={k}"
            js = f"void (window.__dyOpenView ? window.__dyOpenView({json.dumps(k)}) : window.__dyGo({json.dumps(url)}))"
        if not app.state.run_js or not app.state.show_window:
            return JSONResponse({"url": url})

        def go():
            app.state.show_window(False)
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
