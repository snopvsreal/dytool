"""Áp mẫu dytool Edit vào video vừa tự edit, không cần mở cửa sổ (docs/editor-plan.md › Mẫu của kênh). Chính trang dytool Edit dựng: mở ẩn bằng
Microsoft Edge (có bộ nén H.264; Chromium của Playwright không có), trang tự mở video, áp mẫu, xuất, rồi báo xong. Một bộ dựng hình duy nhất ->
video tự áp giống hệt lúc người dùng bấm Áp mẫu trong trình edit."""
from __future__ import annotations

import shutil
import tempfile
import threading
import time
from pathlib import Path


class RenderError(RuntimeError):
    pass


_host: dict = {}
_lock = threading.Lock()


def _url() -> str:
    """Máy chủ dytool Edit chạy ngay trong dytool (cổng bất kỳ): không phụ thuộc người dùng có đang mở trình edit hay không."""
    with _lock:
        if not _host:
            import uvicorn
            from . import edit_app
            dist = edit_app.dist_dir()
            if not dist:
                raise RenderError("máy này chưa có dytool Edit")
            edit_app.DATA.mkdir(parents=True, exist_ok=True)
            app = edit_app.create_app(dist)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
            threading.Thread(target=server.run, daemon=True, name="edit-render").start()
            end = time.time() + 20
            while not server.started:
                if time.time() > end:
                    raise RenderError("không mở được máy chủ dytool Edit")
                time.sleep(0.1)
            _host.update(url=f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}")
        return _host["url"]


def _open(p, prof: str):
    last = None
    for ch in ("msedge", "chrome"):
        try:
            return p.chromium.launch_persistent_context(prof, channel=ch, headless=True, viewport={"width": 1280, "height": 800},
                                                        args=["--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling"])
        except Exception as e:      # noqa: BLE001 — máy không có trình duyệt này
            last = e
    raise RenderError(f"cần Microsoft Edge hoặc Chrome để áp mẫu ({str(last).splitlines()[0][:120]})")


def run(key: str, sig: str, timeout: float = 1800) -> None:
    """Trang dựng xong -> out.mp4 nằm trong thư mục của video (edit_link.folder). Lỗi -> RenderError."""
    from playwright.sync_api import sync_playwright

    from . import edit_link, progress
    url = _url()
    out = edit_link.folder(key, sig) / "out.mp4"
    out.unlink(missing_ok=True)
    prof = tempfile.mkdtemp(prefix="dytool-render-")
    errs: list[str] = []
    try:
        with sync_playwright() as p:
            ctx = _open(p, prof)
            try:
                pg = ctx.pages[0] if ctx.pages else ctx.new_page()
                pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
                pg.goto(f"{url}/?auto={key}/{sig}", wait_until="domcontentloaded", timeout=120_000)
                t0, seen, said = time.time(), time.time(), None
                while True:
                    pg.wait_for_timeout(500)
                    progress.check()
                    st = pg.evaluate("window.__dytoolAuto || null")
                    if st and st != said:
                        said, seen = st, time.time()
                        progress.detail(st.get("message") or "")
                    if st and st["state"] == "done":
                        break
                    if st and st["state"] == "failed":
                        raise RenderError(st["message"])
                    if not st and time.time() - t0 > 90:
                        raise RenderError("trang dựng hình không trả lời" + (f": {errs[0]}" if errs else ""))
                    if time.time() - t0 > timeout or time.time() - seen > 900:
                        raise RenderError("dựng quá lâu")
            finally:
                ctx.close()
    finally:
        shutil.rmtree(prof, ignore_errors=True)
    if not out.is_file():
        raise RenderError("không có video xuất ra")


def put_on(data: Path, pid: int, vid: str, tid: str, title: str, loud: bool, still_ok=None) -> None:
    """Bản tự edit đang có + mẫu -> thay chính nó. Mở video này trong dytool Edit sau đó vẫn thấy đủ từng lớp (ask.tpl)."""
    from . import edit_link
    ask = edit_link.for_template(data, pid, vid, title, tid, loud)
    run(ask["key"], ask["sig"])
    edit_link.put_back(ask["key"], ask["sig"], edit_link.edited_path(data, pid, vid), edit_link._proj(data, pid, vid) / edit_link.MARK, loud, still_ok, auto=tid)


def again(data: Path, pid: int, vid: str, still_ok=None) -> str:
    """Luồng tự động vừa dựng lại bản edit (đổi chữ intro, đọc lại câu…) -> áp lại mẫu đã tự áp lúc edit. '' = video không có mẫu."""
    from . import edit_link, edit_tpl
    m = edit_link._read(edit_link._proj(data, pid, vid) / edit_link.MARK) or {}
    tid = str(m.get("auto") or "")
    if not edit_tpl.ID_RE.fullmatch(tid) or not edit_tpl.read(tid):
        return ""
    old = edit_link.read_ask(f"r{int(pid)}_{vid}", str(m.get("sig"))) or {}
    put_on(data, pid, vid, tid, str(old.get("title") or vid), bool(old.get("loud", True)), still_ok)
    return "đã áp lại mẫu"
