"""Màn dự án Create /made/p/<id> (made/project.py): trò chuyện | kịch bản | video. Video toán dùng chung màn, cột giữa là đề + đáp án.

Trang gồm 6 mảnh: #pj-msgs, #pj-mid, #pj-menu, #pj-vid, #pj-cap, #pj-act. Mọi thao tác và lượt hỏi lại (2 giây / lần, chỉ khi đang bận) đều trả
#pj-act + những mảnh ĐÃ ĐỔI (so chữ ký `sig` trang gửi lên, hx-swap-oob) -> video đang phát, chữ đang gõ không bị vẽ lại.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

from fastapi import Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

PARTS = ("msgs", "mid", "menu", "vid", "cap")


def fact_view(f: dict) -> dict:
    """Nguồn AI ghi thường là [tên](link) hoặc link trần -> tên + link bấm được."""
    src = f.get("source") or ""
    m = re.search(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", src)
    if m:
        return {**f, "label": m.group(1), "url": m.group(2)}
    m = re.search(r"https?://[^\s)]+", src)
    if m:
        return {**f, "label": src.replace(m.group(0), "").strip(" -–—:()") or m.group(0).split("/")[2], "url": m.group(0)}
    return {**f, "label": src, "url": ""}


def register(app, render, studio, base, providers, to) -> None:
    from .. import ai, progress
    from ..made import hyper
    from ..made.studio import MadeError

    def ctx(vid: str) -> dict | None:
        m = studio.meta(vid)
        if not m:
            return None
        st, hy = m.get("status"), m.get("format") == "hyper"
        sc = studio.hyper_script(vid) if hy else None
        chat = studio.chat(vid) if hy else []
        talking = bool(chat and chat[-1].get("state") == "pending")
        working = st in ("queued", "running", "writing")
        pv = studio.preview(vid, m) if hy else 0               # số bản phát bằng trang HTML (0 = phát MP4)
        mp4 = bool(studio.mp4(vid, m)) if hy else studio.has_video(vid)
        video = bool(pv or mp4) and (hy or st == "done")
        ex = (m.get("export") or {}) if hy else {}
        exporting = ex.get("state") in ("queued", "running")
        tm = studio.times(vid, m, sc) if hy else {}
        task = progress.snapshot() if (st == "running" or ex.get("state") == "running") and studio.current == vid else None
        secs = round(sum(hyper.syllables(x["say"]) / hyper.SYL + hyper.GAP for x in sc["scenes"]) + hyper.LEAD + hyper.TAIL) if sc else 0
        d = {"m": m, "hy": hy, "sc": sc, "msgs": chat, "talking": talking, "working": working, "busy": working or talking, "video": video,
             "tm": tm, "task": task, "secs": secs, "facts": [fact_view(f) for f in (sc or {}).get("facts", [])],
             "dirty": hy and studio.dirty(vid, m, sc), "hf": hyper.status() if hy else None, "now": time.time(),
             "pv": pv, "mp4": mp4, "ex": ex, "exporting": exporting,
             "has_thumbs": (studio.dir(vid) / "thumbs").is_dir(), "looks": hyper.LOOKS, "syl": hyper.SYL,
             "provs": providers() if hy else [], "active": ai.active() or ""}
        h = lambda *a: hashlib.md5(json.dumps(a, ensure_ascii=False, default=str).encode()).hexdigest()[:10]      # noqa: E731
        d["sig"] = {"msgs": h(chat, d["busy"]), "mid": h(m.get("rev"), d["busy"], bool(sc), st == "writing", m.get("ver"), m.get("answer")),
                    "menu": h(m.get("ver"), m.get("vers"), d["busy"], d["dirty"], video, st == "running", mp4, exporting),
                    "vid": h(m.get("ver"), pv, m.get("size") if not pv else 0) if video else h(working),       # chỉ đổi khi nguồn phát đổi
                    "cap": h(m.get("caption"), d["busy"])}
        return d

    def parts(request: Request, vid: str, sig: dict | None = None, note: str = "") -> HTMLResponse:
        """#pj-act + các mảnh có chữ ký khác `sig` (None = mọi mảnh)."""
        d = ctx(vid)
        if not d:
            return PlainTextResponse("Không thấy dự án này (có thể đã xoá)", 404)
        show = [p for p in PARTS if not sig or sig.get(p) != d["sig"][p]]
        r = render(request, "_pj_parts.html", **base(), c=d, show=show)
        if note:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": note})
        return r

    def sigs(request: Request) -> dict:
        try:
            return json.loads(request.headers.get("X-Pj-Sig") or "{}")
        except ValueError:
            return {}

    def act(request: Request, vid: str, fn, note: str = ""):
        """Làm 1 việc rồi trả các mảnh đã đổi."""
        try:
            fn()
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return parts(request, vid, sigs(request), note)

    @app.post("/made/start")
    def made_start(text: str = Form(""), way: str = Form(""), look: str = Form(""), secs: int = Form(45), provider: str = Form(""),
                   go: str = Form("write")):
        """Ô nhập ở trang đầu: phương trình / biểu thức -> màn Giải toán; còn lại -> dự án mới."""
        t = text.strip()
        if not way and go == "write" and re.fullmatch(r"[\dxyzab\s+\-−*/^().,=<>≤≥²³·×÷:√|]{3,200}", t) and re.search(r"[a-z]", t) \
                and re.search(r"[=<>≤≥]", t) and re.search(r"\d", t):
            from urllib.parse import quote
            return to("/made/algebra?q=" + quote(t))
        try:
            return to("/made/p/" + studio.hyper_new(t, secs, way, look, provider, "talk" if go == "talk" else "write"))
        except MadeError as e:
            return PlainTextResponse(str(e), 400)

    @app.get("/made/p/{vid}", response_class=HTMLResponse)
    def pj_page(request: Request, vid: str):
        d = ctx(vid)
        if not d:
            return RedirectResponse("/made/library", 303)
        return render(request, "made_project.html", **base(), c=d)

    @app.get("/made/p/{vid}/state", response_class=HTMLResponse)
    def pj_state(request: Request, vid: str):
        return parts(request, vid, sigs(request))

    @app.post("/made/p/{vid}/script")
    async def pj_script(request: Request, vid: str):
        """Tự lưu kịch bản. Trả JSON (không vẽ lại ô đang gõ): rev + chữ ký mới + #pj-act."""
        from starlette.concurrency import run_in_threadpool

        def save(body):
            with studio._gate:                               # rev, mã cảnh, trạng thái trả về phải cùng 1 thời điểm
                return studio.hyper_save(vid, body), ctx(vid)
        try:
            sc, d = await run_in_threadpool(save, await request.json())
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        except (ValueError, TypeError, AttributeError):
            return PlainTextResponse("Kịch bản gửi lên không hợp lệ", 400)
        html = {k: render(request, "_pj_parts.html", **base(), c=d, show=[], only=k).body.decode() for k in ("act", "menu")}
        return JSONResponse({"rev": d["m"]["rev"], "sig": d["sig"], "html": html, "name": d["m"]["name"],
                             "ids": [x["id"] for x in sc["scenes"]]})

    @app.post("/made/p/{vid}/chat", response_class=HTMLResponse)
    def pj_chat(request: Request, vid: str, text: str = Form(""), scene: str = Form("")):
        return act(request, vid, lambda: studio.chat_send(vid, text, scene))

    @app.post("/made/p/{vid}/retry", response_class=HTMLResponse)
    def pj_retry(request: Request, vid: str):
        return act(request, vid, lambda: studio.chat_retry(vid))

    @app.post("/made/p/{vid}/idea/{key}/{what}", response_class=HTMLResponse)
    def pj_idea(request: Request, vid: str, key: str, what: str):
        try:
            if what == "save":
                x = {k: v for k, v in studio.idea(vid, key).items() if k != "iid"}
                studio.ideas.add(x, source=vid)
                return parts(request, vid, sigs(request), "Đã lưu ý tưởng")
            new = studio.use_idea(vid, key)
        except (MadeError, RuntimeError) as e:
            return PlainTextResponse(str(e), 400)
        return parts(request, vid, sigs(request)) if new == vid else to("/made/p/" + new)

    @app.post("/made/p/{vid}/write", response_class=HTMLResponse)
    def pj_write(request: Request, vid: str):
        return act(request, vid, lambda: studio.hyper_write(vid))

    @app.post("/made/p/{vid}/build", response_class=HTMLResponse)
    def pj_build(request: Request, vid: str, fresh: int = Form(0)):
        return act(request, vid, lambda: studio.redo(vid) if fresh or (studio.meta(vid) or {}).get("format") != "hyper"
                   else studio.hyper_build(vid))

    @app.post("/made/p/{vid}/export", response_class=HTMLResponse)
    def pj_export(request: Request, vid: str, then: str = "", n: int = 0):
        """Lưu video / Mở trong Edit khi bản đang xem chưa có MP4: xếp việc xuất. n = bản trang đang phát (lệch = trang cũ)."""
        box = {}
        r = act(request, vid, lambda: box.update(ready=studio.hyper_export(vid, then, n)))
        if box.get("ready") is False:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": "Đang xuất MP4, xong sẽ báo ở đây"})
        return r

    @app.post("/made/p/{vid}/restore/{n}", response_class=HTMLResponse)
    def pj_restore(request: Request, vid: str, n: int):
        return act(request, vid, lambda: studio.hyper_restore(vid, n))

    @app.post("/made/p/{vid}/provider")
    def pj_provider(request: Request, vid: str, provider: str = Form("")):
        return act(request, vid, lambda: studio.set_provider(vid, provider if provider in ai.PROVIDERS else ""))

    # ---------------------------------------------------------------- xem bản HTML (không cần MP4)

    HF_FILES = {"hyperframes-player.global.js": hyper.PLAYER, "hyperframe.runtime.iife.js": hyper.RUNTIME, "gsap.min.js": hyper.GSAP_FILE}

    @app.get("/made/hf/{name}")
    def hf_lib(name: str):
        """Trình phát <hyperframes-player> + runtime + GSAP lấy thẳng từ gói HyperFrames đã cài (không gọi mạng)."""
        f = HF_FILES.get(name)
        if not f or not f.is_file():
            return PlainTextResponse("Không có file này", 404)
        return FileResponse(f, media_type="application/javascript", headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-cache"})

    @app.get("/made/p/{vid}/hf/{n}/{path:path}")
    def hf_file(request: Request, vid: str, n: int, path: str):
        """Trang HyperFrames của bản n (versions/<n>/hf). Trang chạy trong iframe sandbox không cùng nguồn (sandbox-origin) -> mọi file
        cần ACAO *. CSP: trang chỉ nạp được thư viện của trình phát + file của chính bản này, không gọi mạng / không gửi gì đi."""
        try:
            base_dir = studio.dir(vid) / "versions" / str(n) / "hf"
        except MadeError:
            return PlainTextResponse("Mã video không hợp lệ", 404)
        f = (base_dir / path).resolve()
        if not re.fullmatch(r"[\w./-]{1,120}", path) or ".." in path or not f.is_file() or base_dir.resolve() not in f.parents:
            return PlainTextResponse("Không có file này", 404)
        types = {".html": "text/html", ".wav": "audio/wav", ".ttf": "font/ttf", ".js": "application/javascript"}
        if f.suffix.lower() not in types or (f.suffix.lower() == ".html" and path != "index.html"):
            return PlainTextResponse("Không có file này", 404)
        head = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
        if f.suffix == ".html":
            o = f"{request.url.scheme}://{request.url.netloc}"
            here = f"{o}/made/p/{vid}/hf/{n}/"
            page = re.sub(r'<script src="https://cdn\.jsdelivr\.net/npm/gsap@[^"]*"', f'<script src="{o}/made/hf/gsap.min.js"', f.read_text("utf-8"), count=1)
            # runtime HyperFrames ghi sẵn trong trang (như lệnh `hyperframes play`): không thì trình phát lấy bản trên CDN
            page = page.replace("<head>", f'<head><script src="{o}/made/hf/hyperframe.runtime.iife.js"></script>', 1)
            head["Content-Security-Policy"] = (f"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' {o}/made/hf/ {here}; style-src 'unsafe-inline'; "
                                               f"img-src data: blob: {here}; font-src data: {here}; media-src blob: {here}; connect-src {here}; "
                                               "form-action 'none'; base-uri 'none'")
            return HTMLResponse(page, headers=head)
        return FileResponse(f, media_type=types[f.suffix.lower()], headers=head)
