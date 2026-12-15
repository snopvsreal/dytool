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
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response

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
             "provs": providers() if hy else [], "active": ai.active() or "",
             "bname": (studio.meta(m["batch"]) or {}).get("name", "") if m.get("batch") else "",
             "brands": studio.brands.all(), "brand": studio.brand_of(m)}
        from ..made import send as S
        d.update(chans=S.channels(studio.store), sent=S.history(studio, studio.store, vid, m) if m.get("format") != "batch" else [])
        if (sc or {}).get("product"):                       # quần áo: form sản phẩm + mẫu
            d.update(prod=sc["product"], **product_ctx())
        dv = (sc or {}).get("data")
        if dv:                                               # mẫu số liệu: bảng để sửa (Tab giữa tên và số, số kiểu Việt)
            from ..made import datavid
            d.update(dv=dv, kinds=datavid.KINDS, table="\n".join(f"{r['name']}\t{datavid.fmt(r['value'], dv['dec'])}" for r in dv["rows"]))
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

    MATHY = re.compile(r"[\dxyzab\s+\-−*/^().,=<>≤≥²³·×÷:√|]{2,200}")
    MATH_PREFIX = re.compile(r"(?i)^\s*(tìm\s*)?(giá\s*trị\s*)?(min|max|gtnn|gtln|nhỏ\s*nhất|lớn\s*nhất)\s*(của\s*)?(biểu\s*thức\s*)?(A\s*=)?\s*[:]?\s*")

    def as_math(t: str) -> dict | None:
        """Ô bắt đầu: đề toán bộ giải Python làm được -> {prompt, math}; không chắc thì None (đi đường Theo mô tả)."""
        t = (t or "").strip()
        body = MATH_PREFIX.sub("", t) if MATH_PREFIX.match(t) else t
        if not (MATHY.fullmatch(body) and re.search(r"\d", body) and re.search(r"[xyzab]", body)):
            return None
        from ..made.algebra import topics
        try:
            r = topics.solve_text(t)
        except Exception:       # noqa: BLE001 — đề bộ giải không làm được: không nhận
            return None
        return {"prompt": (r.get("problem") or {}).get("prompt") or "Bài toán", "math": t}

    @app.post("/made/start/peek", response_class=HTMLResponse)
    def made_start_peek(request: Request, text: str = Form("")):
        return render(request, "_made_kind.html", mk=as_math(text[:200]))

    @app.post("/made/start")
    def made_start(text: str = Form(""), way: str = Form(""), look: str = Form(""), secs: int = Form(45), provider: str = Form(""),
                   go: str = Form("write"), kind: str = Form("")):
        """Ô nhập ở trang đầu: phương trình / biểu thức -> màn Giải toán; còn lại -> dự án mới."""
        t = text.strip()
        if not way and go == "write" and kind != "desc" and as_math(t):      # chip "Bài toán" dưới ô nhập (kiểm lại đúng chữ gửi lên)
            from urllib.parse import quote
            return to("/made/algebra?q=" + quote(t))
        try:
            return to("/made/p/" + studio.hyper_new(t, secs, way, look, provider, "talk" if go == "talk" else "write"))
        except MadeError as e:
            return PlainTextResponse(str(e), 400)

    # ---------------------------------------------------------------- lô bài toán (made/batch.py)

    def bctx(bid: str, k: str = "") -> dict | None:
        m = studio.meta(bid)
        if not m or m.get("format") != "batch":
            return None
        v = studio.batch_view(m)
        ids = [r["m"]["id"] for r in v["rows"]]
        k = k if k in ids else (v["cover"] or (ids[0] if ids else ""))
        km = next((r["m"] for r in v["rows"] if r["m"]["id"] == k), None)
        task = progress.snapshot() if km and km.get("status") == "running" and studio.current == k else None
        stage = task["stages"][task["stage_at"]]["name"] if task and task.get("stages") and task.get("stage_at", -1) >= 0 else ""
        h = lambda *a: hashlib.md5(json.dumps(a, ensure_ascii=False, default=str).encode()).hexdigest()[:10]      # noqa: E731
        sent = S.history(studio, studio.store, k, km) if km and km.get("status") == "done" else []
        side = h(k, (km or {}).get("status"), (km or {}).get("size"), (km or {}).get("caption"), (km or {}).get("error"), stage,
                 [(x["id"], x["status"]) for x in sent])
        busy = v["n"]["running"] + v["n"]["queued"] > 0
        return {"m": m, "v": v, "k": k, "km": km, "task": task, "stage": stage, "side_sig": side, "busy": busy,
                "brands": studio.brands.all(), "brand": studio.brand_of(m),
                "n_done": v["n"]["done"], "now": time.time(), "chans": S.channels(studio.store),
                "sent": sent}

    def bparts(request: Request, bid: str, k: str = "", note: str = "", err: str = "") -> HTMLResponse:
        d = bctx(bid, k or request.query_params.get("k", "") or request.headers.get("X-Bt-K", ""))
        if not d:
            return PlainTextResponse("Không thấy lô này (có thể đã xoá)", 404)
        side = request.headers.get("X-Bt-Sig", "") != d["side_sig"]
        r = render(request, "_bt_parts.html", **base(), b=d, side=side)
        if note:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": note})
        return r

    def bact(request: Request, bid: str, fn, note: str = "", k: str = ""):
        try:
            fn()
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return bparts(request, bid, k, note)

    # ---------------------------------------------------------------- gửi vào Chờ duyệt của kênh (made/send.py, đợt 4)

    from ..made import send as S

    def send_one(vid: str, pid: int, src=None) -> dict:
        try:
            return S.send(studio, studio.store, studio.worker.data, vid, pid, src)
        except S.SendError as e:
            raise MadeError(str(e)) from e
    studio.on_send = send_one                                 # việc xuất MP4 xong tự gửi (project.py _export)

    @app.post("/made/p/{vid}/send", response_class=HTMLResponse)
    def pj_send(request: Request, vid: str, pid: int = Form(...)):
        """Gửi bản đang xem vào Chờ duyệt kênh `pid`. Video theo mô tả chưa có MP4: xuất trước, xong tự gửi đúng bản đó."""
        box = {}

        def go():
            m = studio.meta(vid) or {}
            if not studio.store.one("SELECT 1 FROM pages WHERE id=?", (pid,)):
                raise MadeError("Không còn kênh này")
            if m.get("format") == "hyper" and not studio.mp4(vid, m) and \
                    not studio.hyper_export(vid, then="send", want_n=int(m.get("ver") or 0), send=pid):
                box["msg"] = "Đang xuất MP4, xong sẽ tự vào Chờ duyệt của kênh"
            else:                                            # có MP4 sẵn (hoặc vừa xuất xong đúng lúc bấm): gửi luôn
                box["msg"] = send_one(vid, pid)["msg"]
        r = act(request, vid, go)
        if box.get("msg") and r.status_code == 200:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": box["msg"]})
        return r

    @app.post("/made/b/{bid}/send", response_class=HTMLResponse)
    def bt_send(request: Request, bid: str, pid: int = Form(...)):
        """Gửi mọi bài đã xong của lô vào 1 kênh; bài chờ / lỗi bỏ qua. Báo số theo từng loại."""
        box = {"sent": 0, "had": 0, "skip": 0, "err": []}

        def go():
            if not studio.store.one("SELECT 1 FROM pages WHERE id=?", (pid,)):
                raise MadeError("Không còn kênh này")
            for row in studio.batch_view(studio.batch(bid))["rows"]:
                k = row["m"]
                if k.get("status") != "done":
                    box["skip"] += 1
                    continue
                try:
                    st = send_one(k["id"], pid)["state"]
                    box["had" if st == "exists" else "sent"] += 1
                except MadeError as e:
                    box["err"].append(str(e))
        r = bact(request, bid, go)
        if r.status_code == 200:
            parts_ = [f"Đã gửi {box['sent']} bài" if box["sent"] else "", f"{box['had']} bài đã có sẵn" if box["had"] else "",
                      f"bỏ qua {box['skip']} bài chưa xong / lỗi" if box["skip"] else "", f"{len(box['err'])} bài không gửi được: {box['err'][0]}" if box["err"] else ""]
            r.headers["HX-Trigger"] = json.dumps({"dy-note": ", ".join(x for x in parts_ if x) or "Chưa có bài nào xong"})
        return r

    @app.post("/made/p/{vid}/brand", response_class=HTMLResponse)
    def pj_brand(request: Request, vid: str, brand: str = Form("")):
        box = {}
        fn = lambda: box.update(n=studio.set_brand(vid, brand))      # noqa: E731
        if (studio.meta(vid) or {}).get("format") == "batch":
            r = bact(request, vid, fn)
        else:
            r = act(request, vid, fn)
        if "n" in box:
            r.headers["HX-Trigger"] = json.dumps({"dy-note": f"Đã đổi bộ nhận diện, dựng lại {box['n']} video" if box["n"] else "Đã đổi bộ nhận diện"})
        return r

    @app.get("/made/b/{bid}/state", response_class=HTMLResponse)
    def bt_state(request: Request, bid: str):
        return bparts(request, bid)

    @app.post("/made/b/{bid}/row/{i}/{what}", response_class=HTMLResponse)
    def bt_row(request: Request, bid: str, i: int, what: str, cur: str = Form(""), kid: str = Form("")):
        """cur = mã đề đang dùng của dòng lúc trang vẽ (đối chiếu dưới khoá: lô vừa đổi ở cửa sổ khác thì từ chối)."""
        if what == "swap":
            box = {}
            r = bact(request, bid, lambda: box.update(k=studio.batch_swap(bid, i, cur)), "Đang sinh đề mới cho bài này")
            return bparts(request, bid, box["k"], "Đang sinh đề mới cho bài này") if box.get("k") else r
        fns = {"retry": (lambda: studio.batch_retry(bid, i, cur), "Dựng lại bài này, cùng đề"),
               "pick": (lambda: studio.batch_pick(bid, i, kid, cur), "Đã dùng lại đề cũ"),
               "drop": (lambda: studio.batch_drop(bid, i, cur), "Đã bỏ bài khỏi lô")}
        if what not in fns:
            return PlainTextResponse("Không có thao tác này", 404)
        return bact(request, bid, fns[what][0], fns[what][1], kid if what == "pick" else "")

    @app.post("/made/b/{bid}/add", response_class=HTMLResponse)
    def bt_add(request: Request, bid: str, n: int = Form(1)):
        return bact(request, bid, lambda: studio.batch_add(bid, n), f"Đã thêm {n} bài vào hàng chờ")

    @app.post("/made/b/{bid}/save-all")
    def bt_save_all(request: Request, bid: str):
        """Chép mọi video đã xong của lô vào 1 thư mục (hộp chọn thư mục của app desktop)."""
        import shutil
        from pathlib import Path
        d = bctx(bid)
        if not d:
            return PlainTextResponse("Không thấy lô này", 404)
        files = [(r["i"], studio.dir(r["m"]["id"]) / "video.mp4") for r in d["v"]["rows"] if r["m"].get("status") == "done"]
        files = [(i, f) for i, f in files if f.is_file()]
        if not files:
            return PlainTextResponse("Chưa có video nào xong", 400)
        pick = getattr(request.app.state, "folder_dialog", None)
        if not pick:
            return PlainTextResponse("Lưu nhiều video một lúc chỉ có trong app dytool", 400)
        try:
            dest = pick(str(Path.home() / "Videos"))
        except Exception as e:      # noqa: BLE001
            return PlainTextResponse(f"Không mở được hộp chọn thư mục: {e}", 400)
        if not dest:
            return Response(status_code=204)
        out = Path(dest) / f'{slug(d["m"].get("name") or "lo-bai-toan")}-{bid[-3:]}'      # mã lô: 2 lô cùng tên không chung thư mục

        def free(p: Path) -> Path:                       # lưu lại lần 2: không ghi đè file đã có
            n = 2
            while p.exists():
                p = p.with_name(f"{p.stem.split(' (')[0]} ({n}){p.suffix}")
                n += 1
            return p
        try:
            out.mkdir(parents=True, exist_ok=True)
            for i, f in files:
                shutil.copy2(f, free(out / f"{i + 1:02d}.mp4"))
        except OSError as e:
            return PlainTextResponse(f"Không lưu được vào {out}: {e}", 400)
        return PlainTextResponse(f"Đã lưu {len(files)} video vào {out}")

    def slug(t: str) -> str:
        import unicodedata
        t = unicodedata.normalize("NFD", t.replace("đ", "d").replace("Đ", "D"))
        return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in t if not unicodedata.combining(c)).lower()).strip("-")[:60] or "lo-bai-toan"

    # ---------------------------------------------------------------- mẫu số liệu (made/datavid.py)

    def data_form(kind: str, title: str, table: str, unit: str, source: str) -> tuple[dict, dict]:
        from ..made import datavid
        p = datavid.parse(table, kind, unit)
        d = {"kind": kind, "title": title, "unit": p["unit"], "source": source, "dec": p["dec"], "rows": p["rows"]}
        return p, d

    @app.get("/made/data", response_class=HTMLResponse)
    def made_data(request: Request, k: str = "bar"):
        from ..made import datavid
        return render(request, "made_data.html", **base(), kind=k if k in datavid.KINDS else "bar", kinds=datavid.KINDS,
                      brand_list=studio.brands.all(), brand_default=studio.brands.default_id(), hf=hyper.status())

    @app.post("/made/data/peek", response_class=HTMLResponse)
    def made_data_peek(request: Request, kind: str = Form("bar"), title: str = Form(""), table: str = Form(""), unit: str = Form(""),
                       source: str = Form("")):
        """Bảng đã đọc (xem trước khi dựng): tên, số theo kiểu Việt, lỗi theo dòng."""
        from ..made import datavid
        p, d = data_form(kind, title, table, unit, source)
        return render(request, "_made_data_peek.html", p=p, d=d, fmt=datavid.fmt, kinds=datavid.KINDS, ranked=datavid.ranked,
                      blank=not table.strip())

    @app.post("/made/data/create")
    def made_data_create(request: Request, kind: str = Form("bar"), title: str = Form(""), table: str = Form(""), unit: str = Form(""),
                         source: str = Form(""), brand: str = Form("")):
        p, d = data_form(kind, title, table, unit, source)
        if not title.strip():
            return PlainTextResponse("Gõ tiêu đề video", 400)
        if p["errors"]:
            e = p["errors"][0]
            return PlainTextResponse((f"Dòng {e['line']}: " if e["line"] else "") + e["msg"], 400)
        try:
            vid = studio.data_new(d, brand)
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return to(f"/made/p/{vid}")

    @app.post("/made/p/{vid}/data")
    def pj_data(request: Request, vid: str, kind: str = Form("bar"), title: str = Form(""), table: str = Form(""), unit: str = Form(""),
                source: str = Form(""), rev: int = Form(0)):
        p, d = data_form(kind, title, table, unit, source)
        if not title.strip():
            return PlainTextResponse("Gõ tiêu đề video", 400)
        if p["errors"]:
            e = p["errors"][0]
            return PlainTextResponse((f"Dòng {e['line']}: " if e["line"] else "") + e["msg"], 400)
        return act(request, vid, lambda: studio.data_save(vid, {**d, "rev": rev}), "Đã lưu số liệu — bấm Dựng bản mới")

    # ---------------------------------------------------------------- quảng cáo quần áo (made/product.py)

    def product_form(form) -> dict:
        """Form duyệt -> dữ liệu sản phẩm (product.clean làm phần kiểm tra)."""
        from ..made import product
        g = lambda k: str(form.get(k) or "")             # noqa: E731
        try:
            photos, points, facts = (json.loads(g(k) or "[]") for k in ("photos", "points", "facts"))
        except ValueError:
            photos, points, facts = [], [], []
        known = {t["id"]: t for t in studio.products.all()}
        base_t = known.get(g("tpl_id")) or {"id": "", "name": g("tpl_cur") or "Mẫu đã dùng", "style": "soft", "points": 3}   # mẫu đã xoá: giữ bản chụp
        tpl = {"id": base_t["id"], "name": base_t["name"], "scenes": form.getlist("sc"), "style": g("style") or base_t["style"],
               "points": g("npts") or base_t["points"], "subs": bool(form.get("subs"))}
        return {"category": g("category"), "facts": facts, "surface": g("surface"), "name": g("name"), "kind": g("kind"), "material": g("material"), "colors": [x for x in re.split(r"[,;/]", g("colors")) if x.strip()],
                "fit": g("fit"), "sizes": g("sizes"), "size_note": g("size_note"), "hook": g("hook"), "mix": g("mix"), "cta": g("cta"),
                "price": g("price"), "old_price": g("old_price"), "until": g("until"), "photos": photos, "points": points, "tpl": tpl}

    def product_ctx() -> dict:
        from ..made import product
        from ..made import product_ai, product_styles
        return {"tpls": studio.products.all(), "scenes": product.SCENES, "styles": product_styles.STYLES, "cats": product_ai.CATEGORIES}

    @app.get("/made/product", response_class=HTMLResponse)
    def made_product(request: Request):
        return render(request, "made_product.html", **base(), ai_ok=bool(ai.active()))

    @app.post("/made/product/upload", response_class=HTMLResponse)
    async def made_product_upload(request: Request):
        """Ảnh -> thư mục tạm; ai=1: AI đọc ảnh điền sẵn form. -> bước duyệt."""
        from ..made import product
        if int(request.headers.get("content-length") or 0) > 8 * 40 * 1024 * 1024 + 65536:
            return PlainTextResponse("Ảnh quá lớn — tối đa 8 ảnh, mỗi ảnh ≤ 40 MB", 400)
        form = await request.form()
        if not form.get("own"):
            return PlainTextResponse("Tick xác nhận ảnh do shop chụp / có quyền dùng", 400)
        files = [(x.filename or "anh", await x.read()) for x in form.getlist("files") if hasattr(x, "read")]
        try:
            tok, photos = await run_in_threadpool(studio.product_upload, files)
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        d, err, caption, sug = {"photos": photos, "tpl": studio.products.all()[0]}, "", "", {}
        if form.get("ai") == "1":
            try:
                a = await run_in_threadpool(studio.product_analyze, tok, photos)
                d.update({k: a[k] for k in ("category", "facts", "surface", "name", "kind", "colors", "fit", "points", "tpl") if k in a})
                d.update({k: a.get(k) or "" for k in ("hook", "mix", "cta")})
                caption, err = a.get("caption") or "", a.get("lines_err") or ""
                sug = {"style": a["styles"][0], "why": a.get("why") or ""}
            except MadeError as e:
                err = str(e)
        d = product.clean(d)
        return render(request, "_made_product_review.html", tok=tok, d=d, ai_err=err, surface=d["surface"], caption=caption, sug=sug,
                      brand_list=studio.brands.all(), brand_default=studio.brands.default_id(), hf=hyper.status(), **product_ctx())

    @app.get("/made/product/up/{tok}/{name}")
    def made_product_photo(tok: str, name: str):
        try:
            f = studio.up_dir(tok) / name
        except MadeError:
            return PlainTextResponse("Không có ảnh này", 404)
        if not re.fullmatch(r"p\d{1,2}\.jpg", name) or not f.is_file():
            return PlainTextResponse("Không có ảnh này", 404)
        return FileResponse(f, media_type="image/jpeg")

    @app.get("/made/p/{vid}/photo/{name}")
    def pj_photo(vid: str, name: str):
        try:
            f = studio.dir(vid) / "photos" / name
        except MadeError:
            return PlainTextResponse("Không có ảnh này", 404)
        if not re.fullmatch(r"p\d{1,2}\.jpg", name) or not f.is_file():
            return PlainTextResponse("Không có ảnh này", 404)
        return FileResponse(f, media_type="image/jpeg")

    @app.post("/made/product/create")
    async def made_product_create(request: Request):
        form = await request.form()
        d = product_form(form)
        if not d["name"].strip():
            return PlainTextResponse("Gõ tên sản phẩm", 400)
        try:
            vid = await run_in_threadpool(studio.product_new, str(form.get("tok") or ""), d, str(form.get("caption") or ""), str(form.get("brand") or ""))
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return to(f"/made/p/{vid}")

    @app.post("/made/product/rewrite")
    async def made_product_rewrite(request: Request):
        """Đổi mẫu -> AI viết lại lời theo giọng phong cách đang chọn (chỉ chữ). -> JSON để trang điền lại các ô."""
        form = await request.form()
        d = product_form(form)
        try:
            w = await run_in_threadpool(studio.product_rewrite, d, d["tpl"]["style"])
        except MadeError as e:
            return PlainTextResponse(str(e), 400)
        return JSONResponse(w)

    @app.post("/made/product/tpl", response_class=HTMLResponse)
    async def made_product_tpl(request: Request, act: str = ""):
        """Lưu / xoá mẫu: trả lại khung mẫu (mẫu vừa lưu được chọn)."""
        from ..made import product
        form = await request.form()
        d = product_form(form)
        t, tid = d["tpl"], str(form.get("tpl_id") or "")
        try:
            if act == "new":
                name = " ".join(str(form.get("tpl_name") or "").split())
                if not name:
                    return PlainTextResponse("Gõ tên mẫu mới", 400)
                cur = studio.products.save(dict(t, name=name))
            elif act == "save":
                if studio.products.get(tid).get("builtin"):
                    return PlainTextResponse("Mẫu có sẵn không sửa được — lưu thành mẫu mới", 400)
                cur = studio.products.save(dict(t, name=studio.products.get(tid)["name"]), tid)
            elif act == "del":
                if studio.products.get(tid).get("builtin"):
                    return PlainTextResponse("Mẫu có sẵn không xoá được", 400)
                studio.products.remove(tid)
                cur = studio.products.all()[0]
            else:
                return PlainTextResponse("Thao tác không hợp lệ", 400)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        cur = next(x for x in studio.products.all() if x["id"] == cur["id"])
        return render(request, "_made_product_tpl.html", cur=cur, **product_ctx())

    @app.post("/made/p/{vid}/product")
    async def pj_product(request: Request, vid: str):
        form = await request.form()
        d = product_form(form)
        if not d["name"].strip():
            return PlainTextResponse("Gõ tên sản phẩm", 400)
        return act(request, vid, lambda: studio.product_save(vid, d, int(form.get("rev") or 0)), "Đã lưu — bấm Dựng bản mới")

    @app.get("/made/p/{vid}", response_class=HTMLResponse)
    def pj_page(request: Request, vid: str, k: str = ""):
        if (studio.meta(vid) or {}).get("format") == "batch":
            b = bctx(vid, k)
            return render(request, "made_batch.html", **base(), b=b, side=True)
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
        types = {".html": "text/html", ".wav": "audio/wav", ".ttf": "font/ttf", ".js": "application/javascript",
                 ".jpg": "image/jpeg"}   # ảnh sản phẩm (mẫu Quần áo) ở assets/
        if f.suffix.lower() not in types or (f.suffix.lower() == ".html" and path != "index.html"
                                             and not re.fullmatch(r"compositions/components/[a-z0-9-]{1,60}\.html", path)):   # bộ thành phần (kit.py)
            return PlainTextResponse("Không có file này", 404)
        head = {"Access-Control-Allow-Origin": "*", "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
        if f.suffix == ".html" and path == "index.html":
            o = f"{request.url.scheme}://{request.url.netloc}"
            here = f"{o}/made/p/{vid}/hf/{n}/"
            page = re.sub(r'<script src="https://cdn\.jsdelivr\.net/npm/gsap@[^"]*"', f'<script src="{o}/made/hf/gsap.min.js"', f.read_text("utf-8"), count=1)
            # runtime HyperFrames ghi sẵn trong trang (như lệnh `hyperframes play`): không thì trình phát lấy bản trên CDN
            page = page.replace("<head>", f'<head><script src="{o}/made/hf/hyperframe.runtime.iife.js"></script>', 1)
            head["Content-Security-Policy"] = (f"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline' {o}/made/hf/ {here}; style-src 'unsafe-inline'; "
                                               f"img-src data: blob: {here}; font-src data: {here}; media-src blob: {here}; connect-src {here}; "
                                               "form-action 'none'; base-uri 'none'")
            return HTMLResponse(page, headers=head)
        if f.suffix.lower() == ".html":                      # file thành phần: chỉ để runtime đọc (fetch), mở thẳng thì không chạy gì
            head["Content-Security-Policy"] = "sandbox; default-src 'none'"
        return FileResponse(f, media_type=types[f.suffix.lower()], headers=head)
