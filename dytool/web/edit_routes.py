"""Mở dytool Edit (dytool/edit_app.py) từ menu chọn khu. Trình edit là tiến trình riêng — ở đây chỉ bấm mở."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, Response


def register(app: FastAPI, tpl) -> None:
    from .. import edit_app
    tpl.env.globals["has_edit"] = lambda: edit_app.dist_dir() is not None     # máy chưa có trình edit thì menu không hiện mục này

    @app.post("/edit/open")
    def edit_open():
        if edit_app.running() and edit_app.show_running():
            return Response(status_code=204)
        if not edit_app.dist_dir():
            return PlainTextResponse("Máy này chưa có dytool Edit.", 400)
        edit_app.launch()
        return Response(status_code=204, headers={"HX-Trigger": '{"dy-note": "\\u0110ang m\\u1edf dytool Edit\\u2026"}'})
