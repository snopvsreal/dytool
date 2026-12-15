"""Khu dytool Create (/made…) — video tự dựng, RIÊNG hoàn toàn với luồng reup (made/studio.py, data/made/).

Trang (thiết kế lại 2026-12-15, docs/create-plan.md): Tạo video /made (1 ô nhập) · Thư viện /made/library · màn dự án /made/p/<id>
(project_routes.py) · bài toán /made/new?f=<dạng>, /made/algebra · Ý tưởng đã lưu /made/ideas · Cài đặt video /made/settings ·
Thử biến hình /made/math/lab. Route GET trang con phải đăng ký TRƯỚC /made/{vid}.
"""
from __future__ import annotations

from fastapi import Form, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response

STATUS = {"writing": ("Đang soạn", "info"), "draft": ("Bản nháp", "off"), "queued": ("Chờ tạo", "off"), "running": ("Đang tạo", "info"), "done": ("Xong", "ok"), "error": ("Lỗi", "err")}


def register(app, store, render, studio, save_as) -> None:
    import json
    import threading
    from urllib.parse import urlencode

    from .. import ai
    from ..made import formats, hyper, puzzles
    from ..made.ideas import IdeaError
    from ..made.studio import MadeError

    F, LV = formats.FORMATS, puzzles.LEVELS
    # "hyper" = video theo mô tả (made/hyper.py); ý tưởng format "new" (ngoài các dạng toán) cũng dựng bằng nó
    FX = {**F, "hyper": {"name": "Theo mô tả", "kinds": {}}, "new": {"name": "Theo mô tả", "kinds": {}}}

    def note(msg: str, status: int = 200, body: str = "") -> Response:
        r = HTMLResponse(body, status)
        r.headers["HX-Trigger"] = json.dumps({"dy-note": msg})
        return r

    def profiles() -> list[str]:
        from .. import vs_api
        out = []
        for p in vs_api.cached_profiles():
            n = (p.get("name") or "").strip()
            if n and n not in out:
                out.append(n)
        return out

    def all_providers() -> list[dict]:
        try:
            return ai.status()
        except Exception:       # noqa: BLE001
            return []

    def providers() -> list[dict]:
        return [p for p in all_providers() if p["installed"] and p["logged_in"]]

    def base() -> dict:
        items = studio.listing()                           # lô = 1 mục, video con ẩn
        ideas = studio.ideas.all()
        return {"formats": FX, "levels": LV, "ST": STATUS, "all_items": items,
                "busy": any(m.get("status") in ("queued", "running", "writing") for m in studio.items()),
                "n_new_ideas": sum(1 for x in ideas if x.get("status") != "used"), "current": studio.current}

    def lib_filter(items: list[dict], fmt: str, st: str, q: str) -> list[dict]:
        q = q.strip().lower()
        out = []
        for m in items:
            f = m.get("format") or "seq"
            if f == "batch":
                f = m.get("fmt") or "seq"
            if fmt and (f == "hyper" if fmt == "math" else f != fmt):
                continue
            if st and m.get("status") not in (("queued", "running", "writing") if st == "work" else (st,)):
                continue
            if q:
                hay = " ".join(str(m.get(k) or "") for k in ("name", "summary", "caption", "rule")).lower()
                hay += " " + str((m.get("idea") or {}).get("title") or "").lower()
                if q not in hay:
                    continue
            out.append(m)
        return out

    def qstr(**kw) -> str:
        return urlencode({k: v for k, v in kw.items() if v})

    def ideas_ctx(fmt: str = "", st: str = "new") -> dict:
        allx = studio.ideas.all()
        st = st if st in ("new", "used", "all") else "new"
        xs = [x for x in allx if (not fmt or x.get("format") == fmt)
              and (st == "all" or (st == "used") == (x.get("status") == "used"))]
        allp = all_providers()
        return {"ideas": xs, "ideas_total": len(allx), "job": studio.ideas.job, "all_provs": allp,
                "provs": [p for p in allp if p["installed"] and p["logged_in"]],
                "active": ai.active() or "", "ifmt": fmt, "ist": st}

    # ---------------------------------------------------------------- trang

    def to(url: str, msg: str = "") -> Response:
        r = Response(status_code=204)
        r.headers["HX-Location"] = url
        if msg:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": msg})
        return r

    @app.get("/made", response_class=HTMLResponse)
    def made_home(request: Request, v: str = "", q: str = ""):
        if v:
            return RedirectResponse(f"/made/p/{v}", 303)
        return render(request, "made_home.html", **base(), math=F, topic=q[:2000], looks=hyper.LOOKS, lengths=hyper.LENGTHS,
                      provs=providers(), hf=hyper.status(), n_ideas=len(studio.ideas.all()),
                      brand_list=studio.brands.all(), brand_default=studio.brands.default_id())

    @app.get("/made/recent", response_class=HTMLResponse)
    def made_recent(request: Request):
        return render(request, "_made_recent.html", **base())

    @app.get("/made/new", response_class=HTMLResponse)
    def made_new(request: Request, f: str = "", k: str = "", q: str = ""):
        if not f:
            return RedirectResponse("/made" + ("?" + qstr(q=q) if q else ""), 303)
        return render(request, "made_new.html", **{**base(), "formats": F}, sel_f=f if f in F else "seq", sel_k=k)

    @app.get("/made/formats")
    def made_formats():
        return RedirectResponse("/made/new?f=seq", 303)

    from .project_routes import register as _reg_project
    _reg_project(app, render, studio, base, providers, to)

    # ---------------------------------------------------------------- video theo mô tả (hyper.py)

    @app.get("/made/hyper-setup", response_class=HTMLResponse)
    def hyper_setup(request: Request):
        st = hyper.status()
        r = render(request, "_made_hyper_setup.html", hf=st)
        if st["installed"]:                              # vừa cài xong: mở lại trang để nút Dựng video bật lên
            r.headers["HX-Refresh"] = "true"
        return r

    @app.post("/made/hyper-setup", response_class=HTMLResponse)
    def hyper_setup_go(request: Request):
        hyper.install()
        return render(request, "_made_hyper_setup.html", hf=hyper.status())

    @app.get("/made/hyper/{vid}")                        # link cũ
    def hyper_page(vid: str):
        return RedirectResponse(f"/made/p/{vid}", 303)

    @app.get("/made/library", response_class=HTMLResponse)
    def made_library(request: Request, v: str = "", f: str = "", st: str = "", q: str = ""):
        if v:
            return RedirectResponse(f"/made/p/{v}", 303)
        b = base()
        return render(request, "made_library.html", **b, items=lib_filter(b["all_items"], f, st, q), lf=f, lst=st, lq=q,
                      qs=qstr(f=f, st=st, q=q))

    @app.get("/made/ideas", response_class=HTMLResponse)
    def made_ideas(request: Request, c: str = "", f: str = "", st: str = "new"):
        """Ý tưởng đã lưu + các cuộc trò chuyện cũ (c = mã cuộc). Trò chuyện mới giờ nằm trong từng dự án."""
        chat = studio.chats.get(c) if c and c != "saved" else None
        return render(request, "made_ideas.html", **base(), **ideas_ctx(f, st), chats=studio.chats.all(), chat=chat,
                      view="chat" if chat else "saved")

    @app.get("/made/settings", response_class=HTMLResponse)
    def made_settings_page(request: Request, b: str = ""):
        from ..made import brands
        return render(request, "made_settings.html", **base(), s=studio.settings(), profiles=profiles(), brands=studio.brands.all(),
                      cur=studio.brands.get(b), default=studio.brands.default_id(), accents=brands.ACCENTS)

    # ---------------------------------------------------------------- ảnh mẫu từng dạng (Tạo video, Dạng bài)

    _sample_lock = threading.Lock()

    @app.get("/made/sample/{fmt}/{kind}.jpg")
    def made_sample(fmt: str, kind: str):
        if fmt not in F or (kind != "_" and kind not in F[fmt]["kinds"]):
            return PlainTextResponse("Không có dạng này", 404)
        from ..made import render as R
        d = studio.root / "samples"
        f = d / f"{fmt}_{kind}.jpg"
        with _sample_lock:
            if not f.is_file() and fmt == "algebra":           # cảnh MathFX: chụp 1 khung lúc đếm ngược
                from ..made import mathaudio, mathtok, mathvid
                from ..made.algebra import topics
                d.mkdir(exist_ok=True)
                sc = topics.make(None if kind == "_" else kind, "co_ban", seed=11)
                scene = mathtok.compile_script(sc)
                ln = mathaudio.lines(sc, scene, 11)
                from .. import phrasing
                from ..vi_numbers import spoken
                durs = {k: phrasing.natural_duration(spoken(v), mathaudio.RATE) for k, v in ln["by"].items() if v}
                scene, _ = mathaudio.timed(scene, ln, durs)
                tmp = d / f"{fmt}_{kind}.part.jpg"
                mathvid.still(scene, -1, tmp, 88)
                tmp.replace(f)
            if not f.is_file():
                d.mkdir(exist_ok=True)
                p = formats.make(fmt, "" if kind == "_" else kind, "medium", seed=11)
                tl = R.timeline(p, [3.0] * len(p["steps"]), 3)
                tmp = d / f"{fmt}_{kind}.part.jpg"
                R.cover(p, tl, tmp, {"watermark": ""})
                tmp.replace(f)
        r = FileResponse(f, media_type="image/jpeg")
        r.headers["Cache-Control"] = "max-age=86400"
        return r

    # ---------------------------------------------------------------- tạo

    @app.get("/made/list", response_class=HTMLResponse)
    def made_list(request: Request, f: str = "", st: str = "", q: str = ""):
        b = base()
        return render(request, "_made_list.html", **b, items=lib_filter(b["all_items"], f, st, q),
                      qs=qstr(f=f, st=st, q=q))

    @app.post("/made/create")
    async def made_create(request: Request):
        form = await request.form()
        fmt = str(form.get("format") or "")
        if fmt:
            kind = str(form.get(f"kind_{fmt}") or form.get("kind") or "")
        else:                                           # nút Tạo ở trang Dạng bài: pick = "fmt:kind"
            fmt, _, kind = str(form.get("pick") or "seq:").partition(":")
        try:
            count = int(form.get("count") or 1)
        except ValueError:
            count = 1
        if fmt == "algebra" and count == 1 and form.get("go") == "library":
            r = Response(status_code=204)                 # 1 video: duyệt đề trước khi dựng
            r.headers["HX-Redirect"] = "/made/algebra?" + qstr(k=kind, level=str(form.get("level") or ""))
            return r
        if count > 1:                                   # nhiều bài = 1 lô (made/batch.py)
            bid = studio.batch_new(count, fmt, kind, str(form.get("level") or ""))
            return to(f"/made/p/{bid}")
        ids = studio.enqueue(count, kind, str(form.get("level") or ""), fmt)
        r = Response(status_code=204)
        r.headers["HX-Trigger"] = json.dumps({"dy-note": f"Đã thêm {len(ids)} video vào hàng chờ tạo"})
        if form.get("go") == "library":
            r.headers["HX-Location"] = f"/made/p/{ids[0]}" if len(ids) == 1 else "/made/library"
        return r

    # ---------------------------------------------------------------- ý tưởng (AI CLI chỉ dùng ở đây)

    @app.get("/made/ideas/list", response_class=HTMLResponse)
    def ideas_list(request: Request, f: str = "", st: str = "new"):
        return render(request, "_made_ideas.html", **base(), **ideas_ctx(f, st))

    @app.post("/made/ideas/start", response_class=HTMLResponse)
    def ideas_start(request: Request, direction: str = Form(""), count: int = Form(8), level: str = Form(""),
                    provider: str = Form("")):
        try:
            studio.ideas.start(direction, count, level, provider)
        except IdeaError as e:
            return PlainTextResponse(str(e), 400)
        return ideas_list(request)

    @app.get("/made/ideas/chat/{cid}", response_class=HTMLResponse)
    def chat_part(request: Request, cid: str):
        c = studio.chats.get(cid)
        if not c:
            return PlainTextResponse("Không thấy cuộc trò chuyện", 404)
        return render(request, "_made_chat.html", **base(), chat=c)

    @app.post("/made/ideas/send")
    def chat_send(request: Request, text: str = Form(""), cid: str = Form(""), provider: str = Form("")):
        from ..made.chat import ChatError
        try:
            new = studio.chats.send(cid, text, provider)
        except ChatError as e:
            return PlainTextResponse(str(e), 400)
        if new != cid:
            r = Response(status_code=204)
            r.headers["HX-Location"] = f"/made/ideas?c={new}"
            return r
        return chat_part(request, new)

    @app.post("/made/ideas/chat/{cid}/retry", response_class=HTMLResponse)
    def chat_retry(request: Request, cid: str):
        from ..made.chat import ChatError
        try:
            studio.chats.retry(cid)
        except ChatError as e:
            return PlainTextResponse(str(e), 400)
        return chat_part(request, cid)

    @app.post("/made/ideas/chat/{cid}/delete")
    def chat_delete(cid: str):
        from ..made.chat import ChatError
        try:
            studio.chats.delete(cid)
        except ChatError as e:
            return PlainTextResponse(str(e), 400)
        r = Response(status_code=204)
        r.headers["HX-Location"] = "/made/ideas"
        return r

    def idea_draft(idea: dict) -> str:
        """Ý tưởng ngoài các dạng toán -> dự án mới, soạn kịch bản luôn. -> mã dự án."""
        rows = [idea.get("title"), idea.get("desc") or idea.get("angle"), f"Câu mở gợi ý: {idea['hook']}" if idea.get("hook") else ""]
        vid = studio.hyper_new("\n".join(x for x in rows if x), 45, provider=ai.active() or "")
        studio.ideas.update(idea["id"], status="used", videos=(idea.get("videos") or []) + [vid])
        return vid

    @app.post("/made/ideas/chat/{cid}/idea/{key}/{act}", response_class=HTMLResponse)
    def chat_idea(request: Request, cid: str, key: str, act: str):
        from ..made.chat import ChatError
        if act not in ("save", "make"):
            return PlainTextResponse("Không có thao tác này", 404)
        try:
            saved = studio.chats.save_idea(cid, key)
            msg = "Đã lưu ý tưởng"
            if act == "make" and saved.get("format") == "new":
                vid = idea_draft(saved)
                studio.chats.mark(cid, key, made=True)
                return to(f"/made/p/{vid}")
            if act == "make":
                ids = studio.enqueue(1, idea=saved)
                studio.ideas.update(saved["id"], status="used", videos=(saved.get("videos") or []) + ids)
                studio.chats.mark(cid, key, made=True)
                msg = "Đã thêm 1 video vào hàng chờ tạo — xem ở Thư viện"
        except (ChatError, MadeError, IdeaError) as e:
            return PlainTextResponse(str(e), 400)
        r = chat_part(request, cid)
        r.headers["HX-Trigger"] = json.dumps({"dy-note": msg})
        return r

    @app.post("/made/ideas/{iid}/make", response_class=HTMLResponse)
    def ideas_make(request: Request, iid: str, count: int = Form(1), f: str = Form(""), st: str = Form("new"),
                   where: str = Form("")):
        idea = studio.ideas.get(iid)
        if not idea:
            return PlainTextResponse("Không thấy ý tưởng này", 404)
        try:
            if idea.get("format") == "new":
                return to(f"/made/p/{idea_draft(idea)}")
            ids = studio.enqueue(count, idea=idea)
            studio.ideas.update(iid, status="used", videos=(idea.get("videos") or []) + ids)
        except (MadeError, IdeaError) as e:
            return PlainTextResponse(str(e), 400)
        if where == "home":
            r = Response(status_code=204)
            r.headers["HX-Refresh"] = "true"
        else:
            r = ideas_list(request, f, st)
        r.headers["HX-Trigger"] = json.dumps({"dy-note": f"Đã thêm {len(ids)} video vào hàng chờ tạo"})
        return r

    @app.post("/made/ideas/{iid}/delete", response_class=HTMLResponse)
    def ideas_delete(request: Request, iid: str, f: str = Form(""), st: str = Form("new")):
        studio.ideas.delete(iid)
        return ideas_list(request, f, st)

    # ---------------------------------------------------------------- cài đặt

    @app.post("/made/settings")
    async def made_settings(request: Request):
        form = await request.form()
        s = studio.settings()
        upd = {}
        for k, dv in s.items():
            if k in ("voice", "watermark", "outro_text", "tags"):     # nay thuộc bộ nhận diện
                continue
            if isinstance(dv, bool):
                upd[k] = form.get(k) in ("1", "on", "true")
            elif k in form:
                upd[k] = form.get(k)
        studio.save_settings(**upd)
        return Response(status_code=204)

    # ---------------------------------------------------------------- bộ nhận diện (made/brands.py)

    @app.post("/made/brands/add")
    def brand_add(copy: str = Form("")):
        try:
            b = studio.brands.add(copy)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return to(f"/made/settings?b={b['id']}", "Đã thêm bộ nhận diện")

    @app.post("/made/brands/default")
    def brand_default(request: Request, b: str = Form("")):
        studio.brands.set_default(b)
        if request.headers.get("HX-Current-URL", "").split("?")[0].endswith("/made/settings"):
            return to(f"/made/settings?b={b}", "Video mới sẽ dùng bộ này")
        return Response(status_code=204, headers={"HX-Trigger": json.dumps({"dy-note": "Video mới sẽ dùng bộ " + studio.brands.get(b)["name"]})})

    @app.post("/made/brands/{bid}/delete")
    def brand_delete(bid: str):
        try:
            studio.brands.remove(bid)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        return to("/made/settings", "Đã xoá bộ nhận diện")

    @app.post("/made/brands/{bid}")
    async def brand_save(bid: str, request: Request):
        form = await request.form()
        try:
            studio.brands.save(bid, **{k: str(v) for k, v in form.items()})
        except KeyError:
            return PlainTextResponse("Không thấy bộ nhận diện này", 404)
        return Response(status_code=204)

    # ---------------------------------------------------------------- thử biến hình công thức (P1.1)

    @app.get("/made/math/lab", response_class=HTMLResponse)
    def made_math_lab(request: Request):
        """Trang thử bộ biến hình KaTeX (static/mathfx): cảnh viết tay, tua từng khung, sân khấu 1080×1920 thật."""
        from pathlib import Path
        d = Path(__file__).resolve().parent / "static" / "mathfx"
        ver = str(int(max(f.stat().st_mtime for f in d.glob("*.*"))))
        from ..made.algebra import linear
        return render(request, "made_math_lab.html", **base(), ver=ver, gen_kinds=linear.KINDS,
                      gen_levels=linear.LEVELS, gen_traps=linear.TRAPS, profiles=profiles())

    # P1.2: xuất cảnh đang xem thành MP4 (made/mathvid.py) — việc nặng: khoá worker._busy + thanh tiến trình chung
    import re as _re
    import time as _time
    LAB_KEY = _re.compile(r"^[a-z0-9_]{1,32}$")
    lab_jobs: dict = {}

    def lab_dir():
        from pathlib import Path
        return Path(studio.root) / "lab"

    # ---------------------------------------------------------------- Giải toán hoạt họa: màn duyệt (P1.6)

    def alg_payload(sc: dict, notes: list | None = None) -> dict:
        """Kịch bản -> kiểm chứng + cảnh xem trước (nhịp ƯỚC LƯỢNG theo độ dài lời, chưa đọc giọng) theo cài đặt."""
        from .. import phrasing
        from ..made import mathaudio, mathcheck, mathtok
        from ..vi_numbers import spoken
        s = studio.settings()
        think = int(s["think"] or 0)
        sc.setdefault("options", {})["countdown"] = {"on": think > 0, "sec": think or 3}
        issues = mathcheck.check_script(sc)
        scene = None
        try:
            scene = mathtok.compile_script(sc)
            bad = mathtok.verify_scene(sc, scene)
            issues += [{"level": "error", "where": "", "msg": "Biên dịch: " + b} for b in bad[:3]]
        except (mathcheck.MathError, KeyError, ValueError, TypeError) as e:
            issues.append({"level": "error", "where": "", "msg": f"Không dựng được cảnh: {e}"})
        est = 0.0
        if scene:
            seed = int((sc.get("source_meta") or {}).get("seed") or 0)
            ln = mathaudio.lines(sc, scene, seed)
            durs = {k: phrasing.natural_duration(spoken(v), mathaudio.RATE) for k, v in ln["by"].items() if v}
            if ln["outro"]:
                durs["_outro"] = phrasing.natural_duration(spoken(ln["outro"]), mathaudio.RATE)
            scene, tm = mathaudio.timed(scene, ln, durs)
            if s["watermark"]:
                scene["watermark"] = s["watermark"]
            est = round(tm["total"], 1)
        return {"script": sc, "scene": scene, "issues": issues, "notes": notes or [], "est": est,
                "ok": not any(i["level"] == "error" for i in issues)}

    def alg_script_in(body: dict) -> dict | None:
        sc = body.get("script")
        if not isinstance(sc, dict) or len(json.dumps(sc)) > 200_000:
            return None
        if not isinstance((sc.get("scenes") or [None])[0], dict) or not isinstance(sc.get("problem"), dict):
            return None
        return sc

    @app.get("/made/algebra", response_class=HTMLResponse)
    def made_algebra(request: Request, k: str = "", level: str = "", code: str = "", q: str = ""):
        from pathlib import Path
        from ..made.algebra import ineq, linear, solve, topics
        lv = linear.LEVEL_MAP.get(level) or (level if level in linear.LEVELS else "co_ban")
        d = Path(__file__).resolve().parent / "static" / "mathfx"
        ver = str(int(max(f.stat().st_mtime for f in d.glob("*.*"))))
        return render(request, "made_algebra.html", **base(), ver=ver, a_kinds=linear.KINDS, a_levels=linear.LEVELS,
                      b_kinds=ineq.KINDS, a_traps=topics.TRAPS, groups=topics.GROUPS, group_all=topics.GROUP_ALL,
                      trap_groups=topics.TRAP_GROUPS,
                      sel_kind=k if (k in topics.KINDS or k in topics.GROUP_ALL) else "", sel_level=lv,
                      sel_code=code[:30], sel_text=q[:300], p_traps=solve.TRAPS, s=studio.settings())

    @app.post("/made/algebra/script")
    def made_algebra_script(body: dict):
        """Sinh đề (mức / dạng / bẫy / mã đề, AI viết lời tuỳ chọn) hoặc kiểm chứng lại kịch bản đã sửa ở màn duyệt."""
        from fastapi.responses import JSONResponse
        from ..made.algebra import linear, narrate
        sc = alg_script_in(body) if body.get("script") is not None else None
        if body.get("script") is not None and sc is None:
            return PlainTextResponse("Kịch bản gửi lên không hợp lệ", 400)
        notes = []
        if sc is None and body.get("text") is not None:          # Mode A: đề có sẵn (gõ / LaTeX / đọc từ ảnh)
            from ..made.algebra import solve
            trap = str(body.get("trap") or "")
            mistake = studio.settings()["math_mistake"] if trap == "" else trap != "none"
            try:
                from ..made.algebra import topics
                sc = topics.solve_text(str(body.get("text"))[:400], trap=None if trap in ("", "none") else trap,
                                       mistake=mistake)
            except solve.SolveError as e:
                return PlainTextResponse(str(e), 400)
            if body.get("spot"):
                from ..made.algebra import spot
                sc = spot.transform(sc)
            if body.get("ai"):
                sc, notes = narrate.narrate(sc)
        if sc is None:
            from ..made.algebra import topics
            code = str(body.get("code") or "").strip()
            trap = str(body.get("trap") or "")
            try:
                c = topics.parse_code(code) if code else None
                if code and c is None:
                    raise linear.GenError(f"Mã đề “{code[:30]}” không đúng dạng — vd B4N-494096 / IB2R-551203 / "
                                          f"HB1N-12 / RB1G-11")
                if c and "kind" in c:
                    sc = topics.from_code(code)
                else:
                    mistake = studio.settings()["math_mistake"] if trap == "" else trap != "none"
                    sc = topics.make(str(body.get("kind") or "") or None, str(body.get("level") or "co_ban"),
                                     seed=c["seed"] if c else None, trap=None if trap in ("", "none") else trap,
                                     mistake=mistake)
            except linear.GenError as e:
                return PlainTextResponse(str(e), 400)
            if body.get("spot") and (sc.get("options") or {}).get("style") != "spot":
                from ..made.algebra import spot
                sc = spot.transform(sc)
            if body.get("ai"):
                sc, notes = narrate.narrate(sc)
        return JSONResponse(alg_payload(sc, notes))

    @app.post("/made/algebra/read-image")
    def made_algebra_read_image(body: dict):
        """Vùng ảnh đã cắt (data URL PNG / JPEG) -> AI CLI chép lại phương trình (không giải) -> chữ để màn duyệt giải."""
        import base64
        import hashlib
        from fastapi.responses import JSONResponse
        from pathlib import Path
        from ..made.algebra import solve
        url = str(body.get("image") or "")
        import re
        m = re.match(r"^data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)$", url)
        if not m or len(url) > 12_000_000:
            return PlainTextResponse("Ảnh không hợp lệ (chỉ PNG / JPEG, tối đa ~8 MB)", 400)
        raw = base64.b64decode(m.group(2))
        d = Path(studio.root) / "lab" / "ocr"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (hashlib.md5(raw).hexdigest()[:16] + (".png" if m.group(1) == "png" else ".jpg"))
        f.write_bytes(raw)
        for old in sorted(d.glob("*.*"), key=lambda x: x.stat().st_mtime)[:-20]:    # giữ 20 ảnh gần nhất
            old.unlink(missing_ok=True)
        try:
            return JSONResponse(solve.read_image(f))
        except solve.SolveError as e:
            return PlainTextResponse(str(e), 400)

    @app.post("/made/algebra/build")
    def made_algebra_build(body: dict):
        from fastapi.responses import JSONResponse
        from ..made.algebra import linear
        sc = alg_script_in(body)
        if sc is None:
            return PlainTextResponse("Kịch bản gửi lên không hợp lệ", 400)
        p = alg_payload(sc)
        if not p["ok"]:
            bad = next(i for i in p["issues"] if i["level"] == "error")
            return PlainTextResponse("Còn lỗi, chưa dựng được: " + bad["msg"], 400)
        meta = sc.get("source_meta") or {}
        lv = {v: k for k, v in linear.LEVEL_MAP.items()}.get(meta.get("level"), "")
        ids = studio.enqueue(1, meta.get("kind") or "", lv, "algebra", trap=meta.get("focus_mistake") or "",
                             script_=p["script"])
        return JSONResponse({"id": ids[0], "redirect": f"/made/p/{ids[0]}"})

    @app.post("/made/algebra/batch")
    def made_algebra_batch(body: dict):
        from fastapi.responses import JSONResponse
        from ..made.algebra import linear
        try:
            n = max(1, min(10, int(body.get("count") or 3)))
        except (TypeError, ValueError):
            n = 3
        lv = {v: k for k, v in linear.LEVEL_MAP.items()}.get(str(body.get("level") or ""), "")
        trap = str(body.get("trap") or "")
        from ..made.algebra import topics
        trap = trap if trap in topics.TRAPS else ""
        bid = studio.batch_new(n, "algebra", str(body.get("kind") or ""), lv, trap=trap, style="spot" if body.get("spot") else "")
        return JSONResponse({"n": n, "redirect": f"/made/p/{bid}"})

    @app.post("/made/math/lab/gen")
    def made_math_gen(body: dict):
        """P1.4: sinh 1 đề phương trình bậc nhất (chốt nghiệm trước) -> kiểm chứng -> (AI viết lời) -> cảnh.
        Chạy ở luồng của threadpool (def thường) — AI có thể mất vài chục giây."""
        from fastapi.responses import JSONResponse
        from ..made import mathcheck, mathtok
        from ..made.algebra import linear, narrate
        level = str(body.get("level") or "co_ban")
        kind = str(body.get("kind") or "") or None
        trap = str(body.get("trap") or "")
        seed = body.get("seed")
        seed = int(seed) if isinstance(seed, int) or (isinstance(seed, str) and seed.isdigit()) else None
        code = str(body.get("code") or "").strip()
        try:
            c = linear.parse_code(code) if code else None
            if code and c is None:
                raise linear.GenError(f"Mã đề “{code[:30]}” không đúng dạng — vd B4N-494096")
            if c and "kind" in c:                                  # mã đầy đủ: mức / dạng / bẫy theo mã
                sc = linear.from_code(code)
            else:
                sc = linear.make(kind, level, seed=c["seed"] if c else seed,
                                 trap=None if trap in ("", "none") else trap, mistake=trap != "none")
        except linear.GenError as e:
            return PlainTextResponse(str(e), 400)
        notes = []
        if body.get("ai"):
            sc, notes = narrate.narrate(sc)
        issues = mathcheck.check_script(sc)
        scene = mathtok.compile_script(sc)
        bad = mathtok.verify_scene(sc, scene)
        issues += [{"level": "error", "where": "", "msg": "Biên dịch: " + b} for b in bad[:3]]
        return JSONResponse({"script": sc, "scene": scene, "issues": issues, "notes": notes,
                             "kinds": linear.KINDS})

    @app.post("/made/math/lab/compile")
    async def made_math_compile(request: Request):
        """P1.3: các bước gõ tay (mỗi dòng 1 bước, "!" đầu dòng = bước sai cố ý, "| nhãn" cuối dòng tuỳ chọn) ->
        kiểm chứng (mathcheck) + biên dịch cảnh (mathtok). Không lưu gì."""
        from fastapi.responses import JSONResponse
        from ..made import mathcheck, mathtok
        try:
            body = await request.json()
        except ValueError:
            return PlainTextResponse("Dữ liệu gửi lên không đọc được", 400)
        text = str(body.get("text") or "")[:4000]
        steps = []
        for raw in text.splitlines():
            ln = raw.strip()
            if not ln:
                continue
            label = ""
            if "|" in ln:
                ln, label = (x.strip() for x in ln.split("|", 1))
            mis = ln.startswith("!")
            ln = ln.lstrip("!").strip()
            st = {"id": f"{'m' if mis else 's'}{len(steps)}", "math": ln, "label": label[:60]}
            if mis:
                st["kind"] = "mistake"
            steps.append(st)
        if len(steps) < 2 or steps[0].get("kind"):
            return PlainTextResponse("Cần ít nhất 2 dòng: dòng đầu là đề, các dòng sau là từng bước", 400)
        if len(steps) > 16:
            return PlainTextResponse("Tối đa 16 bước", 400)
        sc = {"problem": {"prompt": str(body.get("prompt") or "Giải phương trình")[:60], "math": steps[0]["math"]},
              "scenes": [{"steps": steps}]}
        try:
            ok = [s for s in steps if not s.get("kind")]
            var = mathcheck.unknowns(steps[0]["math"])
            if len(var) == 1 and mathcheck.split_rel(ok[-1]["math"])[1] == "=" and \
                    mathcheck.is_final_form(ok[-1]["math"], var[0]):
                l, _, r = mathcheck.split_rel(ok[-1]["math"])
                val = r if mathcheck.expr(l) == var[0] else l
                sc["scenes"][0]["check"] = {"substitute": {str(var[0]): val}}
        except mathcheck.MathError:
            pass
        issues = mathcheck.check_script(sc)
        try:
            scene = mathtok.compile_script(sc)
            bad = mathtok.verify_scene(sc, scene)
        except (mathcheck.MathError, KeyError) as e:
            return JSONResponse({"issues": issues + [{"level": "error", "where": "", "msg": str(e)}], "scene": None})
        if bad:
            issues += [{"level": "error", "where": "", "msg": "Biên dịch: " + b} for b in bad[:3]]
        return JSONResponse({"issues": issues, "scene": scene, "script": sc})

    @app.post("/made/math/lab/export")
    async def made_math_export(request: Request):
        from .. import progress
        from ..made import mathvid
        try:
            body = await request.json()
        except ValueError:
            return PlainTextResponse("Dữ liệu gửi lên không đọc được", 400)
        key, scene = str(body.get("key") or ""), body.get("scene")
        fps = 60 if body.get("fps") == 60 else 30
        if not LAB_KEY.match(key) or not isinstance(scene, dict) or len(json.dumps(scene)) > 300_000:
            return PlainTextResponse("Cảnh không hợp lệ", 400)
        if any(j["state"] in ("waiting", "running") for j in lab_jobs.values()):
            return PlainTextResponse("Đang xuất 1 video khác, chờ xong đã", 400)
        name = str(body.get("name") or key)[:80]
        script = body.get("script") if isinstance(body.get("script"), dict) else None
        voice = str(body.get("voice") or "none")[:80]
        if voice != "none" and not script:
            voice = "none"                     # cảnh mẫu viết tay: không có lời đọc
        if voice not in ("none", "default") and voice not in profiles():
            return PlainTextResponse("Không có giọng này trong Giọng đã lưu", 400)
        job = lab_jobs[key] = {"state": "waiting", "pct": 0, "msg": "Chờ việc đang chạy xong…", "fps": fps,
                               "at": _time.time()}

        def run():
            w = studio.worker
            with w._busy:
                job.update(state="running", msg="Đang dựng hình…")
                progress.begin("made", "Xuất video biến hình", "Thử biến hình", key, name)
                stages = [("Dựng hình", ("dựng",)), ("Ghép video", ("ghép",))]
                if voice != "none":
                    stages.insert(0, ("Giọng đọc", ("giọng", "đọc câu")))
                progress.plan(stages)
                try:
                    def prog(p):
                        job["pct"] = p
                        progress.detail(f"{p} %")
                    out = lab_dir() / f"{key}.mp4"
                    sc2, wav = scene, None
                    if voice != "none":
                        from ..made import mathaudio
                        progress.step("Giọng đọc")
                        job["msg"] = "Đang đọc lời…"

                        def line(n, tot, text):
                            job["msg"] = f"Đọc câu {n + 1}/{tot}…"
                            progress.step(f"Đọc câu {n + 1}/{tot}", text[:60])
                        wav = lab_dir() / f"{key}.wav"
                        sc2, tm = mathaudio.build(script, scene, studio.cfg, lab_dir() / "clips", wav,
                                                  voice="" if voice == "default" else voice, on_line=line)
                        job["scene"] = sc2
                        job["lines"] = tm["lines"]
                    progress.step("Dựng hình từng khung")
                    job["msg"] = "Đang dựng hình…"
                    info = mathvid.render(sc2, out, fps=fps, audio=wav, on_progress=prog)
                    if wav:
                        wav.unlink(missing_ok=True)
                    job.update(state="done", pct=100, info=info, mtime=int(out.stat().st_mtime),
                               msg=f"Xong: {info['duration']:.1f} s video, {info['fps']} khung/s — dựng mất "
                                   f"{info['secs']:.0f} s".replace(".", ","))
                except progress.Cancelled:
                    job.update(state="error", msg="Đã dừng")
                except Exception as e:      # noqa: BLE001
                    job.update(state="error", msg=(str(e)[:300] or type(e).__name__))
                finally:
                    progress.end()
        threading.Thread(target=run, daemon=True, name="mathvid").start()
        return Response(status_code=204)

    @app.get("/made/math/lab/export/state")
    def made_math_export_state(k: str = ""):
        from fastapi.responses import JSONResponse
        j = lab_jobs.get(k)
        if not j or not LAB_KEY.match(k):
            f = lab_dir() / f"{k}.mp4" if LAB_KEY.match(k) else None
            if f and f.is_file():           # xuất từ lần mở app trước
                return JSONResponse({"state": "done", "pct": 100, "msg": "Bản đã xuất lần trước",
                                     "url": f"/made/math/lab/out/{k}.mp4?v={int(f.stat().st_mtime)}"})
            return JSONResponse({"state": "none"})
        out = {k2: j[k2] for k2 in ("state", "pct", "msg")}
        if j["state"] == "done":
            out["url"] = f"/made/math/lab/out/{k}.mp4?v={j.get('mtime', 0)}"
            if j.get("scene"):
                out["scene"] = j["scene"]       # cảnh đã canh nhịp theo giọng: khung thử chạy đúng nhịp video
        return JSONResponse(out)

    @app.get("/made/math/lab/out/{k}.mp4")
    def made_math_out(k: str):
        f = lab_dir() / f"{k}.mp4"
        if not LAB_KEY.match(k) or not f.is_file():
            return Response(status_code=404)
        return FileResponse(f, media_type="video/mp4")

    @app.post("/made/math/lab/save/{k}")
    def made_math_save(k: str):
        f = lab_dir() / f"{k}.mp4"
        if not LAB_KEY.match(k) or not f.is_file():
            return PlainTextResponse("Chưa có video", 404)
        return save_as(None, f, f"bien-hinh-{k}.mp4", ".mp4", ("Video MP4 (*.mp4)",), f"video biến hình {k}")

    # ---------------------------------------------------------------- 1 video

    @app.get("/made/{vid}")
    def made_detail(vid: str):
        return RedirectResponse(f"/made/p/{vid}", 303)

    @app.post("/made/{vid}/caption")
    def made_caption(vid: str, caption: str = Form("")):
        try:
            studio.set_caption(vid, caption)
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return note("Đã lưu caption", 200)

    @app.post("/made/{vid}/delete")
    def made_delete(vid: str):
        bid = (studio.meta(vid) or {}).get("batch")
        try:
            studio.delete(vid)
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return to(f"/made/p/{bid}" if bid and studio.meta(bid) else "/made/library", "Đã xoá")

    def stem(vid: str) -> str:
        """Tên file gợi ý khi lưu về máy."""
        import re
        import unicodedata
        m = studio.meta(vid) or {}
        if m.get("format") != "hyper":
            return f"toan-tu-duy-{vid}"
        t = unicodedata.normalize("NFD", (m.get("name") or "video").replace("đ", "d").replace("Đ", "D"))
        t = re.sub(r"[^a-z0-9]+", "-", "".join(c for c in t if not unicodedata.combining(c)).lower()).strip("-")
        return t[:60] or f"video-{vid}"

    @app.get("/made/{vid}/file/{name}")
    def made_file(vid: str, name: str, dl: int = 0, v: int = 0):
        """v = bản nào (dự án): phát từ versions/<v>/ — file đó không bao giờ bị thay nên dựng bản mới lúc đang xem vẫn được."""
        if name not in ("video.mp4", "cover.jpg"):
            return PlainTextResponse("Không có file này", 404)
        try:
            f = studio.dir(vid) / name
            hy = (studio.meta(vid) or {}).get("format") == "hyper"
            if v and (studio.dir(vid) / "versions" / str(v) / name).is_file():
                f = studio.dir(vid) / "versions" / str(v) / name
            elif hy and name == "video.mp4":              # chỉ MP4 đúng bản (đang xem / bản v); chưa xuất = 404
                cur = studio.meta(vid) or {}
                f = studio.mp4(vid) if not v or int(cur.get("ver") or 0) == v else None
                f = f or studio.dir(vid) / "versions" / str(v or 0) / "khong-co"
        except MadeError:
            return PlainTextResponse("Mã video không hợp lệ", 404)
        if not f.is_file():
            return PlainTextResponse("Chưa có file", 404)
        if dl:
            return FileResponse(f, filename=f"{stem(vid)}{f.suffix}")
        return FileResponse(f)

    @app.get("/made/{vid}/file/thumbs/{name}")
    def made_thumb(vid: str, name: str):
        import re
        try:
            f = studio.dir(vid) / "thumbs" / name
        except MadeError:
            return PlainTextResponse("Mã video không hợp lệ", 404)
        if not re.fullmatch(r"s\d{1,4}\.jpg", name) or not f.is_file():
            return PlainTextResponse("Không có ảnh này", 404)
        return FileResponse(f, media_type="image/jpeg")

    @app.post("/made/{vid}/save-file")
    def made_save(vid: str, what: str = "video"):
        name = "cover.jpg" if what == "cover" else "video.mp4"
        try:
            f = studio.dir(vid) / name
            if name == "video.mp4" and (studio.meta(vid) or {}).get("format") == "hyper":
                f = studio.mp4(vid) or studio.dir(vid) / "khong-co"
        except MadeError:
            return PlainTextResponse("Mã video không hợp lệ", 404)
        if not f.is_file():
            return PlainTextResponse("Chưa có file", 400)
        if name == "video.mp4":
            return save_as(None, f, f"{stem(vid)}.mp4", ".mp4", ("Video MP4 (*.mp4)",), f"video tự tạo {vid}")
        return save_as(None, f, f"{stem(vid)}.jpg", ".jpg", ("Ảnh JPG (*.jpg)",), f"cover video tự tạo {vid}")
