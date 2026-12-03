"""Gợi ý nguồn ở Cài đặt kênh › Nguồn & lọc (srcsuggest.py): AI gợi ý từ khoá, tác giả hay có video được duyệt, học
từ video bị Bỏ. Khối nạp sau (hx-trigger load) để mở Cài đặt kênh không chậm; thêm nguồn / chặn xong chuyển về
/pages/<id>/settings?tab=nguon như các form nguồn khác (trong hộp Cài đặt kênh thì vẽ lại hộp)."""
from __future__ import annotations

import json

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse


def register(app, store, render) -> None:
    from .. import srcsuggest

    def page_of(pid: int):
        return store.one("SELECT * FROM pages WHERE id=?", (pid,))

    def back(pid: int):
        return RedirectResponse(f"/pages/{pid}/settings?tab=nguon", 303)

    @app.get("/pages/{pid}/suggest", response_class=HTMLResponse)
    def suggest_block(request: Request, pid: int):
        page = page_of(pid)
        if not page:
            return PlainTextResponse("Không thấy kênh", 404)
        s = store.page_settings(page)
        kws = store.q("SELECT value, params FROM sources WHERE page_id=? AND kind='keyword'", (pid,))
        topic = ", ".join(filter(None, [(json.loads(r["params"] or "{}").get("vi") or "") for r in kws]))[:200]
        return render(request, "_src_suggest.html", page=page, authors=srcsuggest.author_ideas(store, pid, s),
                      blocks=srcsuggest.block_ideas(store, pid, s), topic=topic)

    @app.post("/pages/{pid}/suggest/keywords", response_class=HTMLResponse)
    def suggest_keywords(request: Request, pid: int, topic: str = Form("")):
        page = page_of(pid)
        if not page:
            return PlainTextResponse("Không thấy kênh", 404)
        from .. import ai
        if not ai.ready():
            return PlainTextResponse("Chưa có AI — cài và đăng nhập ở Cài đặt › AI & giọng nói", 400)
        existing = [r["value"] for r in store.q("SELECT value FROM sources WHERE page_id=? AND kind='keyword'", (pid,))]
        try:
            ideas = srcsuggest.keyword_ideas(topic or page["name"], existing, {})
        except RuntimeError as e:
            return PlainTextResponse(str(e)[:300], 400)
        return render(request, "_kw_ideas.html", page=page, ideas=ideas)

    @app.post("/pages/{pid}/suggest/add-keywords")
    async def suggest_add_keywords(request: Request, pid: int):
        form = await request.form()
        if not page_of(pid):
            return PlainTextResponse("Không thấy kênh", 404)
        picks = form.getlist("pick")
        if not picks:
            return PlainTextResponse("Chưa chọn từ khoá nào", 400)
        have = {r["value"] for r in store.q("SELECT value FROM sources WHERE page_id=? AND kind='keyword'", (pid,))}
        added = []
        for p in picks[:30]:
            zh, _, vi = str(p).partition("|")
            zh = " ".join(zh.split())[:120]
            if not zh or zh in have:
                continue
            have.add(zh)
            params = {"max_results": 50, "sort_type": 1, **({"vi": vi[:120]} if vi else {})}
            store.x("INSERT INTO sources(page_id, kind, value, params) VALUES (?,?,?,?)",
                    (pid, "keyword", zh, json.dumps(params, ensure_ascii=False)))
            added.append(f"'{vi}' → '{zh}'" if vi else f"'{zh}'")
        if added:
            store.log(f"Thêm {len(added)} nguồn từ gợi ý AI: " + ", ".join(added)[:900], page_id=pid)
        return back(pid)

    @app.post("/pages/{pid}/suggest/author")
    def suggest_author(pid: int, sec: str = Form(...), nick: str = Form("")):
        import re
        if not page_of(pid) or not re.fullmatch(r"[\w-]{10,120}", sec):
            return PlainTextResponse("Tác giả không hợp lệ", 400)
        url = f"https://www.douyin.com/user/{sec}"
        if not store.one("SELECT 1 FROM sources WHERE page_id=? AND kind='channel' AND value LIKE ?", (pid, f"%{sec}%")):
            store.x("INSERT INTO sources(page_id, kind, value, params) VALUES (?,?,?,?)",
                    (pid, "channel", url, json.dumps({"vi": nick[:80]} if nick else {}, ensure_ascii=False)))
            store.log(f"Thêm nguồn kênh Douyin “{nick or sec}” (gợi ý: tác giả hay có video được duyệt)", page_id=pid)
        return back(pid)

    @app.post("/pages/{pid}/suggest/block")
    def suggest_block_add(pid: int, kind: str = Form(...), value: str = Form(...)):
        page = page_of(pid)
        value = " ".join(value.split())[:80]
        if not page or kind not in ("author", "word") or not value:
            return PlainTextResponse("Gợi ý không hợp lệ", 400)
        s = store.page_settings(page)
        key = "block_authors" if kind == "author" else "block_words"
        cur = [x for x in (s.get(key) or "").splitlines() if x.strip()]
        if value.lower() not in {x.strip().lower() for x in cur}:
            s[key] = "\n".join(cur + [value])
            store.save_page_settings(pid, s)
            store.log(f"Chặn {'tác giả' if kind == 'author' else 'từ'} “{value}” (gợi ý từ video bị bỏ)", page_id=pid)
        return back(pid)
