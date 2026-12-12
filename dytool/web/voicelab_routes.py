"""Route các công cụ giọng nói thêm sau (làm lại theo tính năng VoiceStudio): nhập giọng từ link. Dùng chung khung
"việc dài" của trang Giọng nói (_vs_tasks / _start_task / _vs_task.html) qua đối tượng h do app.py truyền vào."""
from __future__ import annotations

import urllib.parse

from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse


def register(app, h) -> None:
    from .. import voice_import as vi
    h.task_keys.append("vimport")
    h.task_tpl["vimport"] = "_vs_import.html"

    @app.post("/voicestudio/voices/link/fetch", response_class=HTMLResponse)
    async def vimport_fetch(request: Request):
        """Bước 1: tải + cắt đoạn mẫu từ 1 link (chạy nền, ô kết quả tự hỏi lại)."""
        if h.task_busy("vimport"):
            return PlainTextResponse("Đang tải 1 link — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        url = str(form.get("url") or "").strip()
        if not vi.URL_RE.match(url):
            return PlainTextResponse("Dán 1 link video bắt đầu bằng http:// hoặc https://", 400)
        try:
            start = vi.parse_time(str(form.get("start") or "0"))
            length = float(str(form.get("length") or vi.DEFAULT_S).replace(",", "."))
        except (vi.ImportError_, ValueError) as e:
            return PlainTextResponse(str(e) if isinstance(e, vi.ImportError_) else "Độ dài đoạn không hợp lệ", 400)
        separate = form.get("separate") == "on"
        lang = str(form.get("language") or "vi")
        d = h.fresh_task_dir("vimport")

        def fn(t):
            t["total"] = 1
            wav, info = vi.fetch(url, start, length, d, separate=separate, stop=lambda: t["stop"],
                                 note=lambda s: t.update(detail=s))
            t["info"] = info
            t["lang"] = lang
            t["files"] = {wav.name: "Đoạn mẫu (.wav)"}
            t["done"] = 1
            t["detail"] = ""
        return h.start_task(request, "vimport", url[:80], fn)

    @app.post("/voicestudio/voices/link/save")
    async def vimport_save(request: Request):
        """Bước 2: chỉ lưu khi người dùng tick xác nhận quyền; ghi lại link + giờ xác nhận."""
        from starlette.concurrency import run_in_threadpool
        from .. import vs_api
        t = h.tasks.get("vimport")
        if not t or t.get("state") != "ok" or "mau.wav" not in t.get("files", {}):
            return PlainTextResponse("Chưa có đoạn mẫu — tải từ link trước", 400)
        form = await request.form()
        basis = str(form.get("basis") or "")
        if basis not in dict(vi.BASIS) or form.get("consent") != "on":
            return PlainTextResponse("Chọn và xác nhận quyền dùng giọng này (giọng của bạn hoặc người đã đồng ý) "
                                     "trước khi lưu", 400)
        name = str(form.get("name") or "").strip()
        if not name:
            return PlainTextResponse("Đặt tên cho giọng", 400)
        if (bad := h.vs_ready()):
            return bad
        lang = str(form.get("language") or t.get("lang") or "vi")
        lang = lang if lang in vs_api.LANG_NAMES else "vi"
        audio = (h.task_dir("vimport") / "mau.wav").read_bytes()
        try:
            prof = await run_in_threadpool(vs_api.clone, h.cfg, name, audio, "mau.wav",
                                           str(form.get("ref_text") or ""), lang)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        info = t.get("info") or {}
        pid, pname = str(prof.get("id") or name), prof.get("name") or name
        vi.record_consent(h.data, pid, pname, info, basis)
        where = "từ ElevenLabs (giọng của bạn)" if t.get("src") == "eleven" else "từ link"
        h.store.log(f"Giọng nói: đã lưu giọng '{pname}' {where} ({dict(vi.BASIS)[basis].lower()})")
        test = str(form.get("test_text") or "").strip()[:500]
        if test and request.headers.get("HX-Request"):     # có câu thử -> đọc ngay bằng giọng vừa lưu, ở lại ô này
            return _say(request, pid, pname, test, lang, info, t.get("src") or "")
        h.tasks.pop("vimport", None)
        if request.headers.get("HX-Request"):
            return HTMLResponse("", headers={"HX-Redirect": "/voicestudio?tab=voices"})
        return RedirectResponse("/voicestudio?tab=voices", 303)

    def _say(request: Request, pid: str, pname: str, text: str, lang: str, info: dict, src: str):
        """Đọc câu thử bằng giọng vừa lưu (OmniVoice, /generate — ghi vào Lịch sử) -> thu.wav trong ô Nhập mẫu."""
        from .. import vs_api
        d = h.task_dir("vimport")

        def fn(t):
            t.update(info=info, lang=lang, saved={"id": pid, "name": pname}, src=src, test=text, total=1,
                     detail="Đang đọc câu thử bằng giọng vừa lưu…")
            wav, meta = vs_api.generate(h.cfg, text, profile_id=pid, language=lang)
            (d / "thu.wav").write_bytes(wav)
            t.update(files={"thu.wav": "Câu thử (.wav)"}, done=1, detail="", secs=meta.get("duration"), gen=meta.get("gen"))
        return h.start_task(request, "vimport", f"Đọc thử {pname}", fn)

    @app.post("/voicestudio/voices/link/try", response_class=HTMLResponse)
    async def vimport_try(request: Request):
        """Đọc câu khác bằng giọng vừa lưu (sau Lưu giọng có câu thử)."""
        t = h.tasks.get("vimport") or {}
        if h.task_busy("vimport"):
            return PlainTextResponse("Đang đọc — đợi xong", 400)
        saved = t.get("saved")
        if not saved:
            return PlainTextResponse("Chưa lưu giọng nào ở đây", 400)
        form = await request.form()
        text = str(form.get("test_text") or "").strip()[:500]
        if not text:
            return PlainTextResponse("Gõ câu cần đọc thử", 400)
        if (bad := h.vs_ready()):
            return bad
        return _say(request, saved["id"], saved["name"], text, t.get("lang") or "vi", t.get("info") or {},
                    t.get("src") or "")

    @app.post("/voicestudio/voices/link/clear", response_class=HTMLResponse)
    def vimport_clear(request: Request):
        if h.task_busy("vimport"):
            return PlainTextResponse("Đang tải — bấm Dừng trước", 400)
        h.tasks.pop("vimport", None)
        h.fresh_task_dir("vimport")
        return h.task_partial(request, "vimport")

    register_book(app, h)
    register_story(app, h)
    register_eleven(app, h)
    from .voicetools_routes import register as register_tools    # đổi giọng, xuất / nhập giọng, nhiều seed…
    register_tools(app, h)


# ================================================================ sách nói / văn bản dài
def register_book(app, h) -> None:
    import json
    from pathlib import Path
    from .. import voicelab as vl
    h.task_keys.append("book")
    h.task_tpl["book"] = "_vl_book_task.html"
    BOOK_EXT = (".txt", ".md", ".epub", ".pdf", ".srt", ".vtt")

    def bdir() -> Path:
        return h.task_dir("book")

    def load() -> dict | None:
        try:
            return json.loads((bdir() / "book.json").read_text("utf-8"))
        except (OSError, ValueError):
            return None

    def summary(b: dict | None) -> dict | None:
        """Sách đang có trên đĩa: số đoạn đã đọc / tổng (đọc dở -> nút Đọc tiếp)."""
        if not b:
            return None
        run = b.get("run") or {}
        total = sum(len(vl.chunks(c["text"])) for i, c in enumerate(b["chapters"]) if i in run.get("pick", []))
        if b.get("cues") and run:
            total = len(b["cues"])
        done = len(list((bdir() / "c").glob("*.wav"))) if (bdir() / "c").is_dir() else 0
        return {"title": b.get("title") or "Sách", "chapters": len(b["chapters"]), "run": bool(run),
                "done": min(done, total), "total": total, "finished": bool(b.get("finished"))}

    def plan_ctx() -> dict:
        from .. import vs_api
        profs = vs_api.cached_profiles()
        if not profs:
            try:
                profs = vs_api.profiles(h.cfg)
            except vs_api.VSError:
                profs = []
        return {"vl": vl, "va": vs_api, "tasks": h.tasks, "profiles": profs}

    def page_ctx(tab: str) -> dict:
        if tab != "book":
            return {}
        b = load()
        return {"book": b, "book_sum": summary(b), "vl": vl}
    h.page_ctx.append(page_ctx)

    @app.post("/voicestudio/book/plan", response_class=HTMLResponse)
    async def book_plan(request: Request):
        """Bước 1: đọc file / văn bản dán vào -> danh sách chương để chọn (chưa đọc gì)."""
        if h.task_busy("book"):
            return PlainTextResponse("Đang đọc 1 cuốn — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        f = form.get("file")
        title, chapters, cues = "", [], None
        try:
            if getattr(f, "filename", None):
                ext = Path(f.filename).suffix.lower()
                if ext not in BOOK_EXT:
                    return PlainTextResponse("Chọn file .txt, .md, .epub, .pdf hoặc .srt", 400)
                raw = await f.read()
                if len(raw) > 60 * 1024 * 1024:
                    return PlainTextResponse("File quá lớn (tối đa 60 MB)", 400)
                title = Path(f.filename).stem[:120]
                if ext == ".epub":
                    t2, chapters = vl.epub_chapters(raw)
                    title = t2 or title
                elif ext == ".pdf":
                    from starlette.concurrency import run_in_threadpool
                    t2, chapters = await run_in_threadpool(vl.pdf_chapters, raw)
                    title = t2 or title
                else:
                    text = raw.decode("utf-8-sig", "replace")
                    if ext in (".srt", ".vtt") or vl.looks_like_srt(text):
                        cues = vl.parse_srt(text)
                        chapters = [{"title": "Phụ đề", "text": "\n".join(c["text"] for c in cues)}]
                    else:
                        chapters = vl.split_chapters(text)
            else:
                text = str(form.get("text") or "")
                title = str(form.get("title") or "").strip()[:120]
                if vl.looks_like_srt(text):
                    cues = vl.parse_srt(text)
                    chapters = [{"title": "Phụ đề", "text": "\n".join(c["text"] for c in cues)}]
                else:
                    chapters = vl.split_chapters(text)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        chapters = [c for c in chapters if c["text"].strip()]
        if not chapters:
            return PlainTextResponse("Không có chữ nào để đọc", 400)
        n = sum(len(c["text"]) for c in chapters)
        if n > vl.MAX_BOOK_CHARS:
            return PlainTextResponse(f"Quá dài ({n:,} ký tự, tối đa {vl.MAX_BOOK_CHARS:,})".replace(",", "."), 400)
        d = h.fresh_task_dir("book")
        h.tasks.pop("book", None)
        b = {"title": title or "Sách nói", "chapters": [{"title": c["title"][:120], "text": c["text"]} for c in chapters],
             "cues": cues}
        vl.save_json(d / "book.json", b)
        return h.render(request, "_vl_book_plan.html", book=b, **plan_ctx())

    def _run_kw(form) -> dict:
        from .. import vs_api
        g = lambda k, d="": str(form.get(k, d) or d)
        lang = g("language", "vi")
        try:
            speed = max(0.5, min(2.0, float(g("speed", "1"))))
            gap = max(0.0, min(5.0, float(g("gap", "0.6"))))
            cgap = max(0.0, min(10.0, float(g("cgap", "2"))))
        except ValueError:
            speed, gap, cgap = 1.0, 0.6, 2.0
        return {"profile_id": g("voice"), "language": lang if lang in vs_api.LANG_NAMES else "vi", "speed": speed,
                "effect": g("effect", "broadcast"), "pronounce": g("pronounce") == "on", "gap": gap, "cgap": cgap,
                "read_titles": g("read_titles") == "on", "timed": g("timed") == "on"}

    def _start(request: Request, b: dict):
        from .. import services, vs_api
        run = b["run"]
        out = b.get("out") or {}        # thông tin sách / độ to / bitrate: đổi không phải đọc lại
        d = bdir()
        (d / "c").mkdir(exist_ok=True)
        kw = {k: run[k] for k in ("profile_id", "language", "speed", "effect", "pronounce")}
        cover = d / "cover.jpg"

        def say(t, text: str, f: Path, duration=None):
            if f.is_file() and f.stat().st_size > 1000:          # đọc dở lần trước -> dùng lại
                return vl.read_wav(f.read_bytes())
            wav, _m = vs_api.generate(h.cfg, text, duration=duration, record=False, **kw)
            f.write_bytes(wav)
            services.vs_touch()
            return vl.read_wav(wav)

        def fn(t):
            import numpy as np
            if b.get("cues") and run.get("timed"):           # phụ đề: mỗi câu đặt đúng mốc, ép vừa thời lượng câu
                cues = b["cues"]
                t["total"] = len(cues)
                parts = []
                for i, c in enumerate(cues):
                    if t["stop"]:
                        return
                    t["detail"] = c["text"][:100]
                    a = say(t, c["text"], d / "c" / f"q{i:05d}.wav", duration=max(0.3, c["end"] - c["start"]))
                    parts.append((c["start"], a))
                    t["done"] = i + 1
                full = vl.place(parts)
                vl.write_wav(d / "phu-de.wav", full)
                vl.encode(d / "phu-de.wav", d / "phu-de.mp3")
                t["files"] = {"phu-de.mp3": "Bản đọc theo phụ đề (.mp3)", "phu-de.wav": "Bản .wav"}
            else:
                pick = run["pick"]
                plan = [(ci, b["chapters"][ci], vl.chunks(b["chapters"][ci]["text"])) for ci in pick]
                t["total"] = sum(len(x[2]) + (1 if run.get("read_titles") else 0) for x in plan)
                done, parts = 0, []
                for n, (ci, ch, cks) in enumerate(plan, 1):
                    seq = []
                    if run.get("read_titles"):
                        seq += [say(t, ch["title"], d / "c" / f"{ci:04d}_t.wav"), vl.silence(run["gap"] + 0.3)]
                        done += 1
                    for k, text in enumerate(cks):
                        if t["stop"]:
                            return
                        t["detail"] = f"{ch['title'][:40]} · {text[:80]}"
                        seq += [say(t, text, d / "c" / f"{ci:04d}_{k:04d}.wav"), vl.silence(run["gap"])]
                        done += 1
                        t["done"] = done
                    wav = d / f"chuong-{n:03d}.wav"
                    vl.write_wav(wav, np.concatenate(seq[:-1] + [vl.silence(run["cgap"])]))
                    if out.get("loud"):              # chuẩn độ to từng chương (ACX yêu cầu từng file)
                        t["detail"] = f"{ch['title'][:40]} · đang chuẩn độ to…"
                        tmp = wav.with_name(wav.stem + "_n.wav")
                        vl.normalize(wav, tmp, out["loud"])
                        tmp.replace(wav)
                    vl.encode(wav, d / f"chuong-{n:03d}.mp3", out.get("kbps") or 128)
                    parts.append((ch["title"], wav))
                    t["files"][f"chuong-{n:03d}.mp3"] = ch["title"][:80]
                t["detail"] = "Đang ghép file sách nói (.m4b)…"
                vl.make_m4b(parts, d / "sach-noi.m4b", b.get("title") or "", cover if cover.is_file() else None,
                            out.get("meta"), out.get("kbps") or 96)
                import zipfile
                with zipfile.ZipFile(d / "tung-chuong.zip", "w", zipfile.ZIP_STORED) as z:
                    for name in [x for x in t["files"] if x.endswith(".mp3")]:
                        z.write(d / name, name)
                for _ti, w in parts:
                    w.unlink(missing_ok=True)
                t["files"] = {"sach-noi.m4b": "Sách nói (.m4b, có mốc chương)", "tung-chuong.zip": "Từng chương (.zip)",
                              **t["files"]}
            import shutil
            shutil.rmtree(d / "c", ignore_errors=True)
            b["finished"] = True
            vl.save_json(d / "book.json", b)
            t["detail"] = ""
        return h.start_task(request, "book", (b.get("title") or "Sách nói")[:80], fn)

    @app.post("/voicestudio/book/render", response_class=HTMLResponse)
    async def book_render(request: Request):
        if (bad := h.vs_ready()):
            return bad
        if h.task_busy("book"):
            return PlainTextResponse("Đang đọc — đợi xong hoặc bấm Dừng", 400)
        b = load()
        if not b:
            return PlainTextResponse("Mở file sách / dán văn bản trước", 400)
        form = await request.form()
        run = _run_kw(form)
        if not run["profile_id"]:
            return PlainTextResponse("Chọn 1 giọng đã lưu", 400)
        pick = sorted({int(x) for x in form.getlist("ch") if str(x).isdecimal() and int(x) < len(b["chapters"])})
        if not pick and not (b.get("cues") and run["timed"]):
            return PlainTextResponse("Chọn ít nhất 1 chương", 400)
        run["pick"] = pick or [0]
        cv = form.get("cover")
        if getattr(cv, "filename", None):
            import subprocess
            raw = bdir() / ("cover_src" + Path(cv.filename).suffix.lower()[:5])
            try:
                await h.save_upload(cv, raw, 15)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-vf",
                                "scale='min(1400,iw)':-2", "-frames:v", "1", str(bdir() / "cover.jpg")], check=True)
            except (ValueError, subprocess.CalledProcessError):
                return PlainTextResponse("Ảnh bìa không đọc được (chọn .jpg / .png)", 400)
            finally:
                raw.unlink(missing_ok=True)
        import shutil
        if b.get("run") != run:                 # đổi giọng / tốc độ / chương -> đọc lại từ đầu
            shutil.rmtree(bdir() / "c", ignore_errors=True)
        g = lambda k: str(form.get(k) or "").strip()
        loud = g("loudness") if g("loudness") in dict(vl.LOUDNESS) else ""
        kbps = int(g("kbps")) if g("kbps").isdecimal() and int(g("kbps")) in vl.BITRATES else 128
        b["out"] = {"loud": loud, "kbps": kbps,
                    "meta": {k: g(f"meta_{k}")[:(1000 if k == "description" else 120)] for k, *_ in vl.BOOK_META}}
        b["run"], b["finished"] = run, False
        vl.save_json(bdir() / "book.json", b)
        return _start(request, b)

    @app.post("/voicestudio/book/sample", response_class=HTMLResponse)
    async def book_sample(request: Request):
        """Nghe thử ~1 đoạn đầu của chương đầu tiên đang chọn bằng giọng / tốc độ / hiệu ứng đang đặt (chưa đọc cả sách)."""
        from .. import vs_api
        if (bad := h.vs_ready()):
            return bad
        b = load()
        if not b:
            return PlainTextResponse("Mở file sách / dán văn bản trước", 400)
        form = await request.form()
        run = _run_kw(form)
        if not run["profile_id"]:
            return PlainTextResponse("Chọn 1 giọng đã lưu", 400)
        pick = [int(x) for x in form.getlist("ch") if str(x).isdecimal() and int(x) < len(b["chapters"])]
        ch = b["chapters"][pick[0] if pick else 0]
        text = (vl.chunks(ch["text"], 400) or [ch["text"][:400]])[0]
        kw = {k: run[k] for k in ("profile_id", "language", "speed", "effect", "pronounce")}
        return h.start_job(request, "booksample", f"Nghe thử · {ch['title'][:60]}",
                           lambda: vs_api.generate(h.cfg, text, record=False, **kw)[0])

    @app.post("/voicestudio/book/resume", response_class=HTMLResponse)
    def book_resume(request: Request):
        if (bad := h.vs_ready()):
            return bad
        b = load()
        if h.task_busy("book") or not b or not b.get("run"):
            return PlainTextResponse("Không có sách nào đọc dở", 400)
        return _start(request, b)

    @app.post("/voicestudio/book/clear")
    def book_clear(request: Request):
        if h.task_busy("book"):
            return PlainTextResponse("Đang đọc — bấm Dừng trước", 400)
        h.tasks.pop("book", None)
        h.fresh_task_dir("book")
        return HTMLResponse("", headers={"HX-Redirect": "/voicestudio?tab=book"})

    @app.get("/voicestudio/book/out/{name}")
    def book_out(name: str):
        """File kết quả sau khi khởi động lại app (t["files"] trong bộ nhớ đã mất)."""
        from fastapi.responses import FileResponse
        import re
        if not re.fullmatch(r"(sach-noi\.m4b|tung-chuong\.zip|phu-de\.(mp3|wav)|chuong-\d{3}\.mp3)", name):
            return PlainTextResponse("", 404)
        f = bdir() / name
        return FileResponse(f, filename=f"dytool-{name}") if f.is_file() else PlainTextResponse("", 404)


# ================================================================ truyện nhiều giọng
def register_story(app, h) -> None:
    import json
    from .. import voicelab as vl
    h.task_keys.append("story")
    MAX_LINES = 600

    def plan_ctx() -> dict:
        from .. import vs_api
        profs = vs_api.cached_profiles()
        if not profs:
            try:
                profs = vs_api.profiles(h.cfg)
            except vs_api.VSError:
                profs = []
        return {"va": vs_api, "tasks": h.tasks, "profiles": profs}

    @app.post("/voicestudio/story/peek", response_class=HTMLResponse)
    async def story_peek(request: Request):
        """Cột phải bước 1: nhân vật nhận ra trong kịch bản đang gõ (cùng bộ tách với bước 2, chưa đọc gì)."""
        form = await request.form()
        lines, cast = vl.parse_story(str(form.get("script") or "")[:300000])
        counts = {c: sum(1 for x in lines if x["who"] == c) for c in cast}
        return h.render(request, "_vl_story_peek.html", cast=cast, counts=counts, nlines=len(lines),
                        narrator=vl.NARRATOR)

    @app.post("/voicestudio/story/cast", response_class=HTMLResponse)
    async def story_cast(request: Request):
        """Bước 1: kịch bản -> danh sách nhân vật để gán giọng (chưa đọc gì)."""
        form = await request.form()
        script = str(form.get("script") or "")
        lines, cast = vl.parse_story(script)
        if not lines:
            return PlainTextResponse("Dán kịch bản — mỗi dòng \"Tên: lời thoại\"", 400)
        if len(lines) > MAX_LINES:
            return PlainTextResponse(f"Tối đa {MAX_LINES} câu mỗi lần (đang có {len(lines)})", 400)
        counts = {c: sum(1 for x in lines if x["who"] == c) for c in cast}
        ctx = plan_ctx()
        ids = [p["id"] for p in ctx["profiles"]]
        # giọng gợi ý: người dẫn = giọng đầu, nhân vật khác lần lượt các giọng còn lại
        default = {c: (ids[i % len(ids)] if ids else "") for i, c in enumerate(cast)}
        return h.render(request, "_vl_story_cast.html", script=script, cast=cast, counts=counts, default=default,
                        nlines=len(lines), **ctx)

    @app.post("/voicestudio/story/render", response_class=HTMLResponse)
    async def story_render(request: Request):
        from .. import services, vs_api
        if (bad := h.vs_ready()):
            return bad
        if h.task_busy("story"):
            return PlainTextResponse("Đang đọc truyện — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        g = lambda k, d="": str(form.get(k, d) or d)
        lines, cast = vl.parse_story(g("script"))
        if not lines:
            return PlainTextResponse("Kịch bản trống", 400)
        voice = {c: g(f"v{i}") for i, c in enumerate(cast)}
        missing = [c for c, v in voice.items() if not v]
        if missing:
            return PlainTextResponse("Chọn giọng cho: " + ", ".join(missing[:5]), 400)
        lang = g("language", "vi")
        lang = lang if lang in vs_api.LANG_NAMES else "vi"
        try:
            speed = max(0.5, min(2.0, float(g("speed", "1"))))
            gap = max(0.0, min(3.0, float(g("gap", "0.35"))))
        except ValueError:
            speed, gap = 1.0, 0.35
        kw = dict(language=lang, speed=speed, effect=g("effect", "broadcast"), pronounce=g("pronounce") == "on",
                  record=False)
        d = h.fresh_task_dir("story")

        def srt_ts(x: float) -> str:
            ms = int(round(x * 1000))
            hh, ms = divmod(ms, 3600000)
            mm, ms = divmod(ms, 60000)
            ss, ms = divmod(ms, 1000)
            return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"

        def fn(t):
            import numpy as np
            t["total"] = len(lines)
            seq, subs, pos, prev = [], [], 0.0, None
            for i, ln in enumerate(lines):
                if t["stop"]:
                    return
                t["detail"] = f"{ln['who']}: {ln['text'][:90]}"
                wav, _m = vs_api.generate(h.cfg, ln["text"], profile_id=voice[ln["who"]], **kw)
                services.vs_touch()
                a = vl.read_wav(wav)
                if seq:     # đổi người nói thì nghỉ lâu hơn chút như hội thoại thật
                    p = gap * (1.6 if ln["who"] != prev else 1.0)
                    seq.append(vl.silence(p))
                    pos += p
                seq.append(a)
                dur = len(a) / vl.SR
                subs.append((pos, pos + dur, ln["who"], ln["text"]))
                pos += dur
                prev = ln["who"]
                t["done"] = i + 1
            vl.write_wav(d / "truyen.wav", np.concatenate(seq))
            vl.encode(d / "truyen.wav", d / "truyen.mp3", 160)
            (d / "loi.srt").write_text("\n".join(
                f"{i}\n{srt_ts(a)} --> {srt_ts(b)}\n{who if who != vl.NARRATOR else ''}{': ' if who != vl.NARRATOR else ''}{x}\n"
                for i, (a, b, who, x) in enumerate(subs, 1)), "utf-8")
            (d / "giong.json").write_text(json.dumps(voice, ensure_ascii=False), "utf-8")
            t["files"] = {"truyen.mp3": "Truyện (.mp3)", "truyen.wav": "Bản .wav", "loi.srt": "Phụ đề (.srt)"}
            t["detail"] = ""
        return h.start_task(request, "story", f"{len(lines)} câu · {len(cast)} giọng", fn)


# ================================================================ ElevenLabs: nghe + lưu bản nghe thử (eleven.py)
def register_eleven(app, h) -> None:
    from fastapi import Response
    from starlette.concurrency import run_in_threadpool
    from .. import eleven as el
    FMT = {"mp3": ("audio/mpeg", ("Âm thanh MP3 (*.mp3)",)), "wav": ("audio/wav", ("Âm thanh WAV (*.wav)",))}

    def page_ctx(tab: str) -> dict:
        if tab != "eleven":
            return {}
        k = el.api_key()
        return {"el_key": el.masked(k) if k else "", "el_key_env": bool(k and not el.saved_key()),
                "el_account": el.saved_account()}
    h.page_ctx.append(page_ctx)

    @app.post("/voicestudio/el/key")
    async def el_key(request: Request):
        form = await request.form()
        try:
            el.set_key("" if form.get("clear") else str(form.get("key") or ""))
        except el.ELError as e:
            return PlainTextResponse(str(e), 400)
        return HTMLResponse("", headers={"HX-Refresh": "true"})

    @app.get("/partials/el-list", response_class=HTMLResponse)
    async def el_list(request: Request, src: str = "shared", q: str = "", page: int = 0, append: int = 0, sort: str = "",
                      lang: str = "", gender: str = "", age: str = "", uc: str = "", part: str = "",
                      typ: str = ""):
        """Danh sách giọng kiểu Voice Library (người dùng 2026-12-12): Khám phá = Thư viện cộng đồng (lọc / sắp xếp ở
        máy chủ ElevenLabs, cuộn tới cuối tự tải trang sau), Giọng của tôi = /v1/voices (lọc tại chỗ)."""
        if part == "trend":                 # chỉ khối Giọng thịnh hành (tự làm mới)
            trend = []
            if el.api_key():
                try:
                    trend = (await run_in_threadpool(lambda: el.shared_voices("", 0, 6, "trending", "vi")))[0]
                except el.ELError:
                    return HTMLResponse("", status_code=204)      # lỗi mạng: giữ khối cũ
            return h.render(request, "_el_list.html", part="trend", trend=trend, rows=[], page=0, append=False)
        src = src if src in ("mine", "shared", "default") else "shared"
        if not el.api_key():               # chưa đăng nhập: chỉ có giọng mặc định (API không cần key)
            src = "default"
        page = max(0, page)
        sort = sort if sort in el.SORTS else "trending"
        f = {"lang": lang if lang in el.LANGS else "", "gender": gender if gender in ("male", "female", "neutral") else "",
             "age": age if age in ("young", "middle_aged", "old") else "", "uc": uc if uc in el.USE_CASES else ""}
        rows, more, total, trend, err = [], False, -1, [], ""
        try:
            if src == "shared":
                rows, more, total = await run_in_threadpool(lambda: el.shared_voices(q, page, sort=sort, **f))
                # mở trang (chưa tìm / lọc): "Giọng thịnh hành" ở đầu như Voice Library
                if not append and not page and not q.strip() and not any(f.values()):
                    try:
                        trend = (await run_in_threadpool(lambda: el.shared_voices("", 0, 6, "trending", "vi")))[0]
                    except el.ELError:
                        trend = []
            else:
                rows = await run_in_threadpool(el.default_voices if src == "default" else el.my_voices, q)
                rows = [v for v in rows if (not f["gender"] or v["gender"] == f["gender"]) and (not f["uc"] or v["uc"] == f["uc"])
                        and (not f["lang"] or v["lang"] == f["lang"]) and (not f["age"] or v["age"].startswith(f["age"][:3]))]
                # Giọng của tôi kiểu My Voices: lọc Loại (Thiết kế / Nhân bản nhanh / chuyên nghiệp / mặc định),
                # mới thêm lên đầu (giọng mặc định không có ngày -> cuối), hoặc theo tên
                if typ in ("generated", "cloned", "professional", "premade"):
                    rows = [v for v in rows if v["category"] == typ]
                rows.sort(key=lambda v: (-v["created"], v["name"].lower()))
                total = len(rows)
        except el.ELError as e:
            err = str(e)
        qs = urllib.parse.urlencode({k: v for k, v in {"src": src, "q": q, "sort": sort, **f}.items() if v})
        if src != "shared" and typ:
            f["typ"] = typ
        ctx = dict(rows=rows, more=more, total=total, trend=trend, err=err, src=src, q=q, page=page, qs=qs,
                   filtered=bool(q.strip() or any(f.values())))
        if append and src == "shared" and not err:     # trang sau nối vào cuối danh sách đang có
            return h.render(request, "_el_list.html", append=True, part="", **ctx)
        return h.render(request, "_el_list.html", append=False, part="", **ctx)

    def _bytes(vid: str, sid: str, src: str = "") -> tuple[bytes, dict]:
        if src == "shared":                # preview giọng Thư viện cộng đồng (xác định qua /v1/shared-voices)
            return el.shared_preview(vid)
        v = el.confirm_own(vid)            # chặn ở máy chủ: chỉ giọng của chính tài khoản
        if sid:
            if sid not in v["samples"]:
                raise el.ELError("Không thấy bản ghi này của giọng")
            return el.sample(vid, sid), v
        return el.preview(vid)[0], v

    @app.post("/voicestudio/el/use/{vid}")
    async def el_use(request: Request, vid: str):
        """Nút "Dùng làm mẫu" (chỉ giọng của chính tài khoản): âm thanh của đúng dòng vid (bản nghe thử đã nhớ / bản ghi
        mẫu) -> bản sao cục bộ data/work/vs_task_vimport/mau.wav -> ô "Nhập mẫu" của trang Giọng đã lưu, điền sẵn tên.
        Không qua hộp Lưu thành / Chọn file. Người dùng vẫn phải tự chọn + tick quyền dùng giọng trước khi lưu."""
        from .. import voice_import as vi, vs_api
        if h.task_busy("vimport"):
            return PlainTextResponse("Ô Nhập mẫu đang bận (tải link / đọc thử) — đợi xong hoặc bấm Dừng", 400)
        try:
            data, v = await run_in_threadpool(el.own_reference, vid)
        except el.ELError as e:
            return PlainTextResponse(str(e), 400)

        def stage() -> tuple[float, str]:
            from ..dub import _duration
            d = h.fresh_task_dir("vimport")
            raw = d / "el_src.wav"
            raw.write_bytes(el.convert(data, "wav", h.data / "work"))
            out = vi.clean(raw, d)
            try:
                return float(_duration(out)), out.name
            except Exception:
                return 0.0, out.name
        try:
            secs, name = await run_in_threadpool(stage)
        except (el.ELError, vi.ImportError_) as e:
            return PlainTextResponse(str(e), 400)
        codes = dict(vs_api.LANGS)       # nhãn ElevenLabs có mã ngôn ngữ (vd. "en") -> chọn sẵn, không thì tiếng Việt
        lang = next((x for x in (s.strip().lower() for s in v["labels"].split(",")) if x in codes), "vi")
        now = __import__("time").time()
        from .. import services
        base = vs_api.clean_name(v["name"])[:34] or "ElevenLabs"
        suggest = base
        if services.vs_state(h.cfg) != "ok":    # máy chủ giọng nói tắt (tự tắt khi rảnh) -> bật luôn; trang tự tải lại khi xong
            await run_in_threadpool(services.start_voicestudio, h.cfg)
        else:                                   # tên đã có trong Giọng đã lưu -> gợi ý "<tên> (2)"…
            try:
                have = {(p.get("name") or "").lower() for p in await run_in_threadpool(vs_api.profiles, h.cfg)}
                n = 2
                while suggest.lower() in have and n < 100:
                    suggest, n = f"{base} ({n})", n + 1
            except vs_api.VSError:
                pass
        h.tasks["vimport"] = {
            "state": "ok", "label": v["name"], "at": now, "end": now, "msg": "", "done": 1, "total": 1, "detail": "",
            "stop": False, "text": "", "files": {name: "Đoạn mẫu (.wav)"}, "lang": lang, "src": "eleven",
            "langs": list(vs_api.LANGS), "name": suggest,
            "info": {"title": v["name"], "uploader": "ElevenLabs · giọng của bạn", "page": f"elevenlabs:{v['id']}",
                     "start": 0, "length": round(secs, 1)}}
        h.store.log(f"Giọng nói: đưa giọng ElevenLabs '{v['name']}' vào ô Nhập mẫu")
        url = "/voicestudio?tab=voices&new=link"   # mở hộp Giọng mới ở cách "Từ link"; không dùng #task-vimport: trình duyệt nhảy tới mục đó sau khi tải và bỏ con trỏ khỏi ô
        if request.headers.get("HX-Request"):
            return HTMLResponse("", headers={"HX-Redirect": url})
        return RedirectResponse(url, 303)

    @app.get("/voicestudio/el/preview/{vid}")
    async def el_preview(vid: str, u: str = ""):
        """Nghe thử: mọi giọng có preview (giọng thư viện cũng nghe được) — phát trong trang, không gắn tên tải."""
        try:
            data, ctype = await run_in_threadpool(el.preview, vid, u[:1000])
        except el.ELError as e:
            return PlainTextResponse(str(e), 404 if "chưa có bản" in str(e) else 502)
        return Response(data, media_type=ctype if ctype.startswith("audio/") else "audio/mpeg",
                        headers={"Cache-Control": "private, max-age=1800", "Content-Disposition": "inline"})

    @app.get("/voicestudio/el/sample/{vid}/{sid}")
    async def el_sample(vid: str, sid: str):
        try:
            data, _v = await run_in_threadpool(_bytes, vid, sid)
        except el.ELError as e:
            return PlainTextResponse(str(e), 403 if "chỉ được nghe" in str(e) else 502)
        return Response(data, media_type="audio/mpeg" if el.is_mp3(data) else "application/octet-stream",
                        headers={"Cache-Control": "private, max-age=600"})

    def _export(vid: str, fmt: str, sid: str, src: str = "") -> tuple[bytes, str]:
        data, v = _bytes(vid, "" if src == "shared" else sid, src)
        out = el.convert(data, fmt, h.data / "work")
        suffix = "preview" if not sid else f"mẫu {v['samples'].index(sid) + 1}"
        return out, f"{el.safe_name(v['name'])} - {suffix}.{fmt}"

    @app.post("/voicestudio/el/save/{vid}")
    async def el_save(vid: str, fmt: str = "mp3", sid: str = "", src: str = ""):
        """App desktop: hộp Lưu thành của Windows (204 = bấm Huỷ). Trình duyệt thường: 404 -> trang tự GET /file."""
        if fmt not in FMT:
            return PlainTextResponse("Định dạng không hợp lệ", 400)
        if not h.can_save_dialog():
            return Response(status_code=404)
        try:
            data, name = await run_in_threadpool(_export, vid, fmt, sid, src)
        except el.ELError as e:
            return PlainTextResponse(str(e), 400)
        return await run_in_threadpool(h.save_as, None, data, name, "." + fmt, FMT[fmt][1], "bản nghe thử ElevenLabs")

    @app.get("/voicestudio/el/file/{vid}")
    async def el_file(vid: str, fmt: str = "mp3", sid: str = "", src: str = ""):
        from urllib.parse import quote
        if fmt not in FMT:
            return PlainTextResponse("Định dạng không hợp lệ", 400)
        try:
            data, name = await run_in_threadpool(_export, vid, fmt, sid, src)
        except el.ELError as e:
            return PlainTextResponse(str(e), 400)
        return Response(data, media_type=FMT[fmt][0], headers={
            "Content-Disposition": f"attachment; filename=\"elevenlabs-preview.{fmt}\"; filename*=UTF-8''{quote(name)}"})
