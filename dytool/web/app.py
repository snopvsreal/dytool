"""Giao diện web quản lý nhiều tài khoản Facebook / nhiều Page.  Chạy: uv run dytool ui  -> http://127.0.0.1:8000"""

import json
import os
import subprocess
import sys
import threading
import re
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Form, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import areas as _areas
from .. import config
from ..store import DEFAULT_PAGE_SETTINGS, Store, search_cond
from ..worker import Worker

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

STATUS_VI = {
    "new": "Mới tìm thấy", "downloaded": "Đã tải", "review": "Chờ duyệt", "approved": "Chờ đăng",
    "publish_now": "Đăng ngay", "schedule_pending": "Chờ gửi lịch", "scheduled": "Đã lên lịch", "uploaded": "Đã đăng", "rejected": "Đã bỏ", "failed": "Lỗi", "skipped": "Bỏ qua (lọc)",
    "uploading": "Đang đăng",
}


def post_url(url: str | None) -> str:
    """Link bài thật trên nền tảng (reel / bài viết Facebook, video TikTok); link khác (trang soạn bài Business Suite
    ghi lúc đăng ngay ở bản cũ) -> '' để giao diện không hiện "xem bài" trỏ sai chỗ."""
    u = url or ""
    return u if re.match(r"https://(www\.)?(facebook\.com/(reel/|[^/]+/posts/)|tiktok\.com/@)", u) else ""


def status_vi(status: str, platform: str | None = None) -> str:
    """Nhãn trạng thái của 1 video — ghi đúng nền tảng kênh (TikTok / Facebook) cho trạng thái lịch.
    STATUS_VI để trung tính vì dùng cả cho bộ lọc chung nhiều kênh."""
    label = STATUS_VI.get(status, status)
    if platform and status in ("schedule_pending", "scheduled"):
        where = "TikTok" if platform == "tiktok" else "Facebook"
        label = {"schedule_pending": f"Chờ gửi lịch lên {where}", "scheduled": f"Đã lên lịch trên {where}"}[status]
    return label


# hiện ở Hộp duyệt: chờ duyệt + đã duyệt nhưng CHƯA gửi lên nền tảng (đổi giờ / giữ lại / bỏ được)
REVIEWABLE = "('review', 'approved', 'publish_now', 'schedule_pending')"
QUEUED = ("approved", "publish_now", "schedule_pending")
COVER_LOCKED = ("uploading", "scheduled", "uploaded")     # cover đã / đang dùng để đăng -> không sửa

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def urlparse_host(url: str) -> str:
    from urllib.parse import urlsplit
    return urlsplit(url).hostname or ""
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _request_guard(lan: bool):
    """Chặn 2 kiểu tấn công vào server cục bộ không có đăng nhập:
    - DNS rebinding: tên miền lạ trỏ về 127.0.0.1 để đọc dữ liệu -> chỉ nhận Host là 127.0.0.1 / localhost
      (chế độ --lan mở cho máy khác cùng mạng thì bỏ qua bước này).
    - CSRF: trang web lạ đang mở trong trình duyệt tự gửi form POST tới 127.0.0.1:8000 (bật Page, tự đăng, xoá
      tài khoản, chạy cập nhật…) -> thao tác ghi có Origin / Referer thì phải trùng chính dytool.
      Không có cả 2 header (dytool.exe gọi /app/show, công cụ dòng lệnh) thì cho qua: trình duyệt luôn gửi Origin
      khi một trang khác gửi form POST."""
    from urllib.parse import urlsplit
    from fastapi.responses import PlainTextResponse

    async def guard(request: Request, call_next):
        host = request.headers.get("host") or ""
        if not lan and urlsplit("//" + host).hostname not in LOCAL_HOSTS:
            return PlainTextResponse("dytool chỉ nhận truy cập từ 127.0.0.1 / localhost", status_code=400)
        if request.method not in SAFE_METHODS:
            src = request.headers.get("origin") or request.headers.get("referer")
            if src is not None and (src == "null" or urlsplit(src).netloc.lower() != host.lower()):
                return PlainTextResponse("Yêu cầu đến từ trang khác — đã chặn", status_code=403)
        return await call_next(request)
    return guard


def create_app(config_path: str = "config.yaml", autostart: bool = False, lan: bool = False) -> FastAPI:
    cfg = config.load(ROOT / config_path)
    data: Path = (ROOT / cfg["_data"]).resolve() if not Path(cfg["_data"]).is_absolute() else cfg["_data"]
    cfg["_data"] = data
    store = Store(data / "app.db")
    worker = Worker(cfg, store)
    worker.start_sync()        # bài hẹn giờ qua giờ -> Đã đăng, rồi lấy link bài (chạy cả khi tắt Chạy tự động)
    from .. import desc_vi as _desc_vi     # mô tả video chưa dịch (quét trước bản này) -> dịch ở nền
    _desc_vi.kick(store, lambda: cfg["edit"].setdefault("subtitles", {}))
    from .. import debugmode as _dbg       # Cài đặt › Gỡ lỗi: hiện trình duyệt khi đăng
    from .. import avatars as _avatars
    _avatars.refresh_fb_background(store, data)        # ảnh Page Facebook chưa có (ảnh công khai, chạy nền)
    procs: dict[str, subprocess.Popen] = {}

    app = FastAPI(title="dytool")

    async def _kick_uploads(request: Request, call_next):
        """Bấm Đăng ngay / Đặt lịch / kéo vào lịch… lúc Chạy tự động TẮT (người dùng 2026-11-30: trước đây không đăng)
        -> sau mọi POST thành công còn video publish_now / schedule_pending thì mở luồng đăng sau 8 giây (kịp Hoàn tác)."""
        resp = await call_next(request)
        if request.method == "POST" and resp.status_code < 400 and not request.url.path.startswith("/host/") and not worker._loop_alive():
            if store.one("SELECT 1 FROM videos WHERE status IN ('publish_now','schedule_pending') LIMIT 1"):
                worker.upload_now(delay=10)   # > worker.UNDO_GRACE
        return resp
    app.middleware("http")(_kick_uploads)
    app.middleware("http")(_request_guard(lan))

    # Yêu cầu chậm (> 1 s) ghi vào nhật ký (data/app.log) kèm số yêu cầu đang chạy cùng lúc: cửa sổ app (WebView2) chỉ
    # mở 6 kết nối tới 1 máy chủ -> vài yêu cầu chậm giữ hết chỗ thì bấm menu "không phản ứng" (người dùng 2026-11-30)
    _inflight = {"n": 0}

    @app.middleware("http")
    async def _slow_log(request: Request, call_next):
        t0 = time.time()
        _inflight["n"] += 1
        try:
            return await call_next(request)
        finally:
            _inflight["n"] -= 1
            d = time.time() - t0
            if d > 1.0:
                try:        # console cp1252 (chạy từ terminal / run_ui.bat): chữ "CHẬM" lỗi mã hoá -> trả 500
                    print(f"{time.strftime('%H:%M:%S')} CHẬM {d:.1f}s {request.method} {request.url.path} "
                          f"(đang chạy {_inflight['n'] + 1})", flush=True)
                except Exception:       # noqa: BLE001 — chỉ là nhật ký
                    pass
    app.state.worker = worker         # app desktop (desktop.py) dùng để tạm dừng / bật từ icon khay
    app.state.run_js = None
    app.state.show_window = None       # desktop.py gán hàm đưa cửa sổ lên trước (khi mở dytool.exe lần 2)
    app.state.open_float = None        # desktop.py: mở / đưa lên cửa sổ nổi (luôn trên cùng) — hướng dẫn captcha Douyin
    app.state.close_float = None
    app.state.open_window = None       # desktop.py: mở cửa sổ riêng (trình Mẫu edit của kênh)
    app.state.quit_app = None          # desktop.py: thoát app (cập nhật nhanh dytool: script áp bản mới rồi mở lại)
    from .. import updates as _upd
    _upd.log_hook = store.log
    _upd.quit_hook = lambda: app.state.quit_app and app.state.quit_app()
    # CAPTCHA TRONG KHUNG TRÌNH DUYỆT (người dùng 2026-12-08: "hiển thị thẳng bản dịch trong trình duyệt thay vì pop-up
    # nổi"): app desktop bố cục Mới đang mở (trang hỏi /captcha/pane-state 4 s / lần -> embed_at) -> douyin.com mở ở tab
    # trình duyệt khung bên phải, bản dịch là thanh trên đầu tab đó (/captcha/bar). Cửa sổ app ẩn xuống khay (trang thôi
    # hỏi) / bố cục Cũ / trình duyệt thường -> cửa sổ nổi + cửa sổ douyin.com riêng như trước.
    app.state.embed_at = 0.0

    def _embed_ok() -> bool:
        from .. import browsers as _b
        # tab Douyin đang ghim trong cửa sổ app ẩn dưới khay: cũng đưa app lên, đừng mở captcha ở cửa sổ không ai thấy
        c = _b.get_choice(data) or {}
        return _b.engine_installed() and (time.time() - app.state.embed_at < 20 or _b._native_pane(c.get("profile_id") or ""))

    def _douyin_embedded() -> bool:
        """Hồ sơ Douyin đang chạy ẨN cho khung bên phải (captcha hiện trong tab khung, có thanh dịch)."""
        from .. import browsers as _b
        c = _b.get_choice(data) or {}
        return bool(getattr(_b._opened.get(c.get("profile_id") or ""), "_dy_embed", False))

    def _captcha_alert():
        if _embed_ok():                 # trang tự mở tab Douyin; đưa cửa sổ app lên như cửa sổ nổi trước đây
            if app.state.show_window:
                try:
                    app.state.show_window()
                except Exception:       # noqa: BLE001
                    pass
            return
        _open_float()
    worker.on_captcha = _captcha_alert
    worker.captcha_embed = _embed_ok
    from .. import captcha as _captcha
    def _captcha_found():
        """Thấy captcha trong cửa sổ douyin.com (cả khi Chạy tự động tắt / dytool chưa tự phát hiện): mở hướng dẫn + dịch."""
        embedded = _douyin_embedded()
        if not worker.captcha:
            store.log("Thấy captcha Douyin " + ("trong tab Douyin ở khung bên phải — bản dịch ở đầu tab" if embedded
                      else "trong cửa sổ douyin.com — đã mở hướng dẫn + bản dịch tiếng Việt"), "warn")
        if not embedded:
            _open_float()

    def _captcha_gone():
        """Khung captcha vừa biến mất (đã giải): dytool đang ghi nhận bị chặn thì kiểm tra lại ngay ở luồng riêng."""
        if worker.captcha:
            threading.Thread(target=lambda: worker.check_captcha(force=True), daemon=True, name="captcha-recheck").start()
    _captcha.hooks.update(found=_captcha_found, gone=_captcha_gone)
    _captcha.start_monitor(data, lambda: worker.captcha is not None)
    if autostart:
        worker.start()          # tự bật chạy tự động khi mở giao diện
        from .. import updates
        updates.start_background_checks()   # hỏi GitHub có bản mới của dytool / VoiceStudio (6 giờ / lần)
    from .. import browsers
    # tải sẵn / cập nhật nhân trình duyệt no1tdBrowser (lần đầu ~200 MB). Ngoài khối autostart: app desktop tạo giao diện với
    # autostart=False (tự bật worker riêng)
    browsers.install_engine_background()
    # chỉ phục vụ video đã edit (xem trước ở Duyệt video). KHÔNG mount cả data/: trong đó có app.db,
    # cookie Facebook (accounts/<id>/fb_state.json), nhật ký đăng nhập
    (data / "edited").mkdir(parents=True, exist_ok=True)
    app.mount("/media/edited", StaticFiles(directory=str(data / "edited")), name="media")
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    tpl = Jinja2Templates(directory=str(HERE / "templates"))
    # mẫu trang đã dịch lưu ra đĩa (khoá = nội dung file -> sửa / cập nhật thì tự dịch lại): lần đầu mở mỗi trang sau khi
    # mở app phải dịch mẫu ~0,5-1 s, lúc máy bận (bật backend, nạp model) tới 5 s (đo 2026-12-07, người dùng "mới mở app
    # lên mở các tab siêu lâu")
    try:
        from jinja2 import FileSystemBytecodeCache
        (data / "cache" / "jinja").mkdir(parents=True, exist_ok=True)
        tpl.env.bytecode_cache = FileSystemBytecodeCache(str(data / "cache" / "jinja"))
    except OSError:
        pass
    # css_v(): đổi theo lần sửa app.css (đọc lại mỗi trang) để trình duyệt không dùng bản CSS cũ trong cache
    from ..store import vn_fmt
    from .. import updates as _updates
    from .plan import DELETABLE, VIDEO_SORTS
    from .plan import GROUP_ALWAYS
    from ..subtitles import TONES
    from ..vscore import parts as _vscore_parts
    tpl.env.globals.update(DELETABLE=DELETABLE, VIDEO_SORTS=VIDEO_SORTS, GROUP_ALWAYS=GROUP_ALWAYS,     # xoá / sắp xếp danh sách video
                           TONES=TONES,                                     # giọng văn bản dịch (Cài đặt kênh)
                           vscore_parts=_vscore_parts)                      # giải thích điểm video (hộp xem › Thông tin)
    tpl.env.globals.update(STATUS_VI=STATUS_VI, status_vi=status_vi, post_url=post_url, time=time, vnt=vn_fmt,     # vnt(ts, fmt): hiện giờ theo giờ VN
                           instance_name=__import__("dytool.instance", fromlist=["x"]).NAME,   # app beta: nhãn ở đầu menu
                           css_v=lambda: int((HERE / "static" / "app.css").stat().st_mtime),
                           app_ver=lambda: _updates.installed("dytool"),   # cuối menu; đọc có nhớ 60 s
                           vs_cached_voices=lambda: __import__("dytool.vs_api", fromlist=["x"]).cached_profiles(),
                           edit_state=worker.edit_state,      # nút Edit ngay (_edit_btn.html)
                           avatar_url=lambda pid: _avatars.url(data, pid))   # ảnh kênh (_macros.chan_av)
    tpl.env.filters["ago"] = lambda ts: _ago(ts)
    tpl.env.filters["fromjson"] = lambda t: (json.loads(t) if t else {})     # meta video trong template
    from ..poststats import fmt as _fmt_n
    tpl.env.globals["fmt_n"] = _fmt_n       # 12.3k / 1.2M (số liệu bài đã đăng)
    from ..services import mem_hint as _mem_hint
    tpl.env.globals["mem_hint"] = _mem_hint   # lỗi hết RAM / VRAM -> câu dễ hiểu (trang Giọng nói)
    from ..voice_import import BASIS as _vi_basis
    tpl.env.globals["vi_basis"] = _vi_basis   # lựa chọn quyền dùng giọng (Nhập giọng từ link)

    def _setup_failed() -> str | None:
        """Lần cài / cập nhật thư viện gần nhất chưa xong (setup_app.ps1 ghi data/setup_failed.txt) -> nội dung lỗi."""
        try:
            return (data / "setup_failed.txt").read_text(encoding="utf-8-sig").strip() or "không rõ lỗi"
        except OSError:
            return None

    def run_last() -> dict | None:
        """Việc worker vừa xong -> thanh Chạy tự động báo ngay (người dùng 2026-12-07 duyệt đề xuất "báo xong trên
        thanh"): edit / đăng thành công = "Xong" ~8 s, bấm mở hộp video; lỗi = chữ đỏ giữ tới khi bấm ×; bấm Dừng =
        "Đã dừng" ~8 s. Chỉ việc edit / đăng (quét, tải chạy liên tục -> báo hết thì nhiễu)."""
        from .. import progress
        l = progress.last()
        if not l or l["kind"] not in ("edit", "upload") or not l["video"]:
            return None
        age = time.time() - l["at"]
        row = store.one("SELECT v.id, v.page_id, v.status, v.error FROM videos v JOIN pages p ON p.id = v.page_id "
                        "WHERE v.id = ? AND p.name = ? ORDER BY v.updated_at DESC LIMIT 1", (l["video"], l["page"]))
        base = {"id": l["id"], "title": l["title"], "page": l["page"],
                "vview": f"{row['page_id']}:{row['id']}" if row else ""}
        if l["stopped"]:
            return {**base, "tone": "muted", "head": "Đã dừng"} if age < 8 else None
        st = row["status"] if row else ""
        failed = st == "failed" or (l["kind"] == "upload" and st == "review" and (row["error"] or ""))
        if failed:
            err = (row["error"] or "").split(" — ")[0].strip()
            return {**base, "tone": "err", "head": "Lỗi", "detail": err[:120]}
        if age >= 8 or not row:
            return None
        return {**base, "tone": "ok", "head": "Xong", "to": STATUS_VI.get(st, "")}

    def acts(task: dict | None) -> list:
        """Từng app đang làm gì (activity.build) -> thanh trạng thái dưới đáy + khung Hoạt động."""
        from .. import edit_app, progress, services, updates, voice_model
        from . import activity
        ups = [{"label": j.get("msg") or "Đang cập nhật", "done": j.get("pct") or 0, "total": 100 if j.get("pct") is not None else 0}
               for j in list(updates._job.values()) if j and j.get("state") in ("downloading", "installing")]
        ed = edit_app.LIVE["app"]
        out = activity.build(areas=_areas.load(), has_edit=edit_app.dist_dir() is not None, worker=worker, task=task, last=run_last(), raw_last=progress.last(),
                              studio=getattr(app.state, "made", None), vs_tasks={**_vs_tasks, **voice_api.tasks()}, vs_jobs=_vs_jobs, vs_state=health()["vs"],
                              model=voice_model.state(), updates=ups, edit_tasks=ed.state.tasks if ed else {})
        notices.observe(out)                # việc vừa xong / lỗi -> thẻ thông báo góc dưới bên phải
        return out

    def _note_login(name: str, path: Path) -> None:
        """Kết quả 1 lần đăng nhập (file trạng thái của loginstate) -> thông báo."""
        from .. import loginstate
        d = loginstate.read(path) or {}
        ok = d.get("state") == "done"
        notices.push(f"Đăng nhập {name}: {'xong' if ok else 'chưa được'}", "" if ok else d.get("msg") or "", "ok" if ok else "err",
                     key=f"login:{name}", href="" if ok else "/accounts")

    def _made_nav() -> dict:
        """Số cho menu dytool Create: ý tưởng chưa dùng, video đang tạo, video lỗi (đọc data/made, nhẹ)."""
        st = getattr(app.state, "made", None)
        if not st:
            return {}
        try:
            items = st.items()
            return {"ideas": sum(1 for x in st.ideas.all() if x.get("status") != "used"),
                    "work": sum(1 for m in items if m.get("status") in ("queued", "running")),
                    "err": sum(1 for m in items if m.get("status") == "error")}
        except Exception:       # noqa: BLE001
            return {}

    from . import plan as _plan
    _plan.PINS = data / "nav_pins.json"

    def data_stamp() -> str:
        """Đổi khi dữ liệu / trạng thái chạy tự động / nhãn "Đang sửa" (dytool Edit) đổi -> trang đang mở vẽ lại."""
        from .. import edit_link
        return f"{store.rev()}-{int(worker.running)}-{edit_link.stamp()}-{''.join(str(int(v)) for v in _areas.load().values())}"

    _areas.FILE = data / "areas.json"

    def uses_reup() -> bool:
        """Đang thật sự dùng Reup (khu bật + có kênh) -> mới nhắc Douyin, video lỗi…"""
        return _areas.on("reup") and store.one("SELECT 1 FROM pages LIMIT 1") is not None
    from .. import notices
    tpl.env.globals.update(area_on=_areas.on, uses_reup=uses_reup, note_seq=notices.seq)

    def render(request: Request, name: str, **ctx):
        # navc: số video theo trạng thái cho huy hiệu trên menu (Chờ duyệt / Lỗi)
        from . import activity, plan
        from .. import progress
        # thanh trạng thái dưới đáy vẽ sẵn ngay trong trang (khung rỗng rồi mới hỏi /partials/runcard thì chuyển trang bị nháy)
        if not name.startswith("_") or name in ("_statusbar.html", "_progress.html", "_sb_pop.html"):
            ctx.setdefault("sysst", sys_ctx()["sys"])
            ctx.setdefault("task", progress.snapshot())
            ctx["acts"] = acts(ctx["task"])
            ctx["bar"] = activity.bar(ctx["acts"], worker.running)
        if not name.startswith("_") and _areas.on("make") or request.url.path.startswith("/made"):
            ctx.setdefault("made_nav", _made_nav())
        # menu trái của app nào (base.html): theo trang; trang dùng chung (Giọng nói, Tài khoản, Cài đặt…) giữ app vừa dùng
        path, cur = request.url.path, None
        if path.startswith("/made"):
            cur = "make"
        elif path.startswith(("/reup", "/calendar", "/queue", "/channels", "/pages/")):
            cur = "reup"
        elif path in ("/", "/edit"):
            cur = ""
        keep = cur is None
        if keep:
            cur = request.cookies.get("dy-app", "")
        if cur not in ("reup", "make") or not _areas.on(cur):
            cur = ""
        resp = tpl.TemplateResponse(request, name, {"worker": worker, "navc": store.counts(), "cur_app": cur,
                                                    "nav_pages": plan.nav_pages(store),
                                                    "data_rev": data_stamp(),
                                                    "setup_failed": _setup_failed(), **ctx})
        if not keep and not name.startswith("_") and request.method == "GET":
            resp.set_cookie("dy-app", cur, samesite="lax")
        return resp

    @app.post("/settings/reinstall-libs")
    def reinstall_libs():
        """Mở cửa sổ cài lại thư viện (setup_app.ps1, có hiện tiến độ). Script tự đóng dytool trước khi cài
        (-Launch: cài xong mở lại)."""
        script = ROOT / "scripts" / "setup_app.ps1"
        flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
        subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                          "-Launch"], cwd=str(ROOT), creationflags=flags)
        store.log("Đang cài lại thư viện — dytool sẽ tự đóng rồi mở lại khi xong")
        return HTMLResponse('<div class="done">Đã mở cửa sổ cài lại thư viện</div>')

    health_cache: dict = {"at": 0.0, "v": None}

    def health() -> dict:
        """Backend tải + VoiceStudio có đang chạy. 2 kiểm tra chạy song song, chờ kết nối 0.3 s, nhớ 3 s
        (thanh trạng thái hỏi mỗi 5 s trên mọi trang — trước mất ~4 s / lần khi 2 dịch vụ đang tắt)."""
        # Có kết quả cũ thì trả ngay, hỏi lại ở luồng nền: lúc máy bận (đang đăng bài, trình duyệt tải video lên) mỗi lần hỏi
        # chờ tới 3 s -> các yêu cầu tự làm mới dồn lại, bấm gì cũng phải chờ = app như bị đơ.
        if health_cache.get("v") is not None:
            if time.time() - health_cache["at"] >= 3 and not health_cache.get("busy"):
                health_cache["busy"] = True

                def bg():
                    try:
                        _health_check()
                    finally:
                        health_cache["busy"] = False
                threading.Thread(target=bg, daemon=True, name="dytool-health").start()
            return health_cache["v"]
        return _health_check()

    def _health_check() -> dict:
        from concurrent.futures import ThreadPoolExecutor
        from ..services import LOCAL_TIMEOUT

        def ok(url):
            try:
                return httpx.get(url, timeout=LOCAL_TIMEOUT).status_code < 500
            except httpx.HTTPError:
                return False
        from .. import services
        urls = {"tdl": cfg["douyin"]["api"].rstrip("/") + "/docs", "voicestudio": services.vs_api(cfg) + "/health"}
        with ThreadPoolExecutor(2) as ex:
            v = dict(zip(urls, ex.map(ok, urls.values())))
        # 'ok' / 'starting' (máy chủ giọng nói đang bật) / 'off'; 'missing' = chưa có model (đang / chưa tải)
        v["vs"] = ("ok" if v["voicestudio"] else "starting" if services.vs_ours_running()
                   else "off" if services.vs_model_ready() else "missing")
        health_cache.update(at=time.time(), v=v)
        return v

    def _sub_cfg() -> dict:
        return cfg["edit"].setdefault("subtitles", {})

    # ---------------- Mở app (desktop) ----------------
    # Mở app = vào thẳng Trang chủ, KHÔNG chờ dịch vụ nào (người dùng 2026-12-14: "mở app thì lại phải load giọng nói, không
    # hay lắm, khi nào cần thì bật" — thay màn hình khởi động 2026-11-25). Máy chủ giọng nói bật ở lần đọc / lồng tiếng đầu
    # tiên (vs_api._boot, _vs_ready, worker), rảnh thì tự tắt (_idle_watch). Ở nền: nhân trình duyệt, kiểm tra cập nhật; máy
    # tải Douyin chỉ khi khu Reup bật + có kênh đang bật. KHÔNG tự bật chạy tự động.
    startup: dict = {"begun": False}

    def _idle_watch():
        """Máy chủ giọng nói bật khi cần: rảnh lâu thì tắt (theo trang Giọng nói) cả khi chạy tự động đang tắt —
        vòng lặp worker chỉ làm việc này lúc chạy tự động bật."""
        from .. import services
        while True:
            time.sleep(60)
            w = app.state.worker
            if w is not None and w.running:
                continue
            try:
                if services.vs_idle_stop(cfg):
                    store.log("Rảnh lâu -> tắt máy chủ giọng nói (tự bật lại khi có video cần lồng tiếng)")
            except Exception as e:
                store.log(f"Tắt máy chủ giọng nói lỗi: {e}", "error")

    def begin_startup():
        if startup["begun"]:
            return
        startup["begun"] = True

        def run():
            from .. import ai, browsers, services, updates
            steps = [("trình duyệt", browsers.install_engine_background), ("AI", ai.ready)]
            if uses_reup() and store.one("SELECT 1 FROM pages WHERE enabled=1 LIMIT 1"):
                steps.append(("bộ tải Douyin", lambda: services.ensure_tdl(cfg, wait=120)))
            steps.append(("kiểm tra cập nhật", updates.start_background_checks))
            for name, fn in steps:
                try:
                    fn()
                except Exception as e:      # 1 thứ lỗi không được chặn thứ khác
                    store.log(f"Mở app: {name} lỗi: {e}", "error")
        threading.Thread(target=run, daemon=True, name="dytool-startup").start()
        threading.Thread(target=_idle_watch, daemon=True, name="vs-idle-watch").start()

    app.state.begin_startup = begin_startup

    @app.get("/startup")
    def startup_page():
        """Màn hình khởi động cũ đã bỏ."""
        return RedirectResponse("/", 303)

    # ---------------- Trang VoiceStudio: điều khiển + toàn bộ tính năng VoiceStudio bằng giao diện dytool ----------------
    # (không nhúng giao diện của VoiceStudio — mọi trang gọi API backend qua vs_api.py)
    VS_TABS = ("home", "speak", "brief", "batch", "dubfile", "stt", "voices", "history", "pron", "server", "book", "story", "convert",
               "eleven", "api")
    _VL_CTX: list = []          # voicelab_routes thêm hàm (tab) -> dict cho trang Giọng nói
    # Whisper nhận được (mã của Whisper); "" = tự nhận
    STT_LANGS = (("", "Tự nhận ngôn ngữ"), ("vi", "Tiếng Việt"), ("zh", "Tiếng Trung"), ("en", "Tiếng Anh"),
                 ("yue", "Tiếng Quảng Đông"), ("ja", "Tiếng Nhật"), ("ko", "Tiếng Hàn"), ("th", "Tiếng Thái"),
                 ("id", "Tiếng Indonesia"), ("ms", "Tiếng Mã Lai"), ("km", "Tiếng Khmer"), ("lo", "Tiếng Lào"),
                 ("hi", "Tiếng Hindi"), ("ar", "Tiếng Ả Rập"), ("ru", "Tiếng Nga"), ("fr", "Tiếng Pháp"),
                 ("de", "Tiếng Đức"), ("es", "Tiếng Tây Ban Nha"), ("pt", "Tiếng Bồ Đào Nha"), ("it", "Tiếng Ý"))

    def _voice_usage() -> dict[str, list[str]]:
        """tên giọng (chữ thường) -> kênh đang dùng nó để lồng tiếng."""
        from ..dub import VOICE_LABELS, page_voices
        use: dict[str, list[str]] = {}
        for pg in store.q("SELECT * FROM pages ORDER BY id"):
            s = store.page_settings(pg)
            if not s.get("dub_enabled"):
                continue
            for g, v in page_voices(s).items():
                use.setdefault(v["name"].lower(), []).append(f"{pg['name']} · {VOICE_LABELS.get(g, g).lower()}")
        return use

    def _channel_voices() -> list[dict]:
        from ..dub import page_voices
        out = []
        for pg in store.q("SELECT * FROM pages ORDER BY id"):
            s = store.page_settings(pg)
            out.append({"id": pg["id"], "name": pg["name"], "dub": bool(s.get("dub_enabled")), "voices": page_voices(s)})
        return out

    @app.get("/voicestudio", response_class=HTMLResponse)
    def vs_page(request: Request, tab: str = "", v: str = "", star: int = 0, reuse: str = "", kho: str = "",
                new: str = "", p: str = "", t: str = ""):
        from .. import services, vs_api
        # trang Giọng nói V1 (docs/voice-ui-plan.md): mở trang = Đọc; Trạng thái + Nhật ký gộp thành Máy chủ
        tab = "server" if tab in ("log", "ov") else tab if tab in VS_TABS else "home"
        ctx: dict = {"info": services.vs_info(cfg), "tab": tab,
                     "jobs": _vs_jobs, "va": vs_api, "err": "", "v": v,
                     "kho": "presets" if kho == "presets" else "", "new": new if new in ("file", "link", "design") else "",
                     "sd_p": "hist" if p == "hist" else "", "prefill": t[:20000]}
        ctx["tasks"] = _vs_tasks
        if tab in ("dubfile", "batch", "stt", "convert"):
            from .. import progress
            ctx["prog"] = progress.snapshot()
            ctx["channels"] = _channel_voices()
            ctx["stt_langs"] = STT_LANGS
        if tab in ("home", "speak", "brief", "voices", "history", "batch", "book", "story", "convert"):   # tắt -> đọc file
            try:
                ctx["profiles"] = vs_api.profiles(cfg)
                if tab in ("home", "speak", "history"):
                    ctx["history"] = vs_api.history(cfg)
                    if reuse:            # "Dùng lại văn bản" từ Lịch sử -> điền sẵn ô văn bản + giọng
                        ctx["reuse"] = next((h for h in ctx["history"] if h.get("id") == reuse), None)
                        rz = ctx["reuse"] or {}
                        if rz.get("instruct") and not rz.get("profile_id"):
                            try:            # giọng thiết kế: mô tả cũ -> điền lại các ô thiết kế
                                ctx["reuse_vd"] = vs_api.describe(cfg, rz["instruct"])
                            except vs_api.VSError:
                                pass
            except vs_api.VSError as e:
                ctx["err"] = str(e)
        if tab == "pron":
            try:
                ctx["pron"] = vs_api.pron_list(cfg)
            except vs_api.VSError as e:
                ctx["err"] = str(e)
        ctx["star"] = bool(star)
        if tab in ("brief", "speak"):
            from .. import voice_brief
            ctx["vb"] = voice_brief
            ctx["styles"] = voice_brief.load_styles()
        if tab == "brief":
            ctx["plan"] = voice_brief.analyze(voice_brief.DEFAULT_BRIEF)
            ctx["brief_task"] = _vs_tasks.get("brief")
        if tab == "voices":
            from .. import voice_presets
            ctx["presets"] = voice_presets.catalog()
        ctx.setdefault("profiles", [])
        ctx.setdefault("history", [])
        ctx.setdefault("pron", [])
        ctx["usage"] = _voice_usage()
        for _f in _VL_CTX:
            ctx.update(_f(tab))
        if tab == "api":
            ctx.update(_api_ctx())
        if tab == "server":
            ctx["idle_choices"] = services.IDLE_CHOICES
            ctx["voice_mode"] = services.voice_device()
            ctx["voice_devices"] = services.VOICE_DEVICES
            ctx["channels"] = _channel_voices()
            from .. import voice_model as _vm
            _g = _vm.G.state()
            ctx.update(choice=_vm.choice(), g=_g, g_ready=_vm.G.ready(),
                       g_busy=_vm.G.busy() or _g.get("phase") in ("downloading", "verifying"),
                       has_token=bool(_vm._TOKEN_FILE.exists() or any((h / "token").exists() for h in _vm._hf_homes())
                                      or os.environ.get("HF_TOKEN")),
                       login_alive=_alive("hf"), msg="", err="")
        return render(request, "voicestudio.html", **ctx)

    @app.get("/partials/vs-ready")
    def vs_ready_partial():
        """Trang VoiceStudio đang chờ backend: bật xong -> tải lại trang để hiện mục vừa mở."""
        from .. import services
        if services.vs_info(cfg).get("state") == "ok":
            return HTMLResponse("", headers={"HX-Refresh": "true"})
        return HTMLResponse("")

    @app.get("/partials/vs-srv", response_class=HTMLResponse)
    def vs_srv_partial(request: Request):
        from .. import services
        return tpl.TemplateResponse(request, "_vs_srv.html", {"info": services.vs_info(cfg)})

    @app.get("/partials/vs-status", response_class=HTMLResponse)
    def vs_status_partial(request: Request):
        from .. import services
        return tpl.TemplateResponse(request, "_vs_status.html", {"info": services.vs_info(cfg)})

    @app.get("/partials/vs-log", response_class=HTMLResponse)
    def vs_log_partial():
        from html import escape
        from .. import services
        text = services.vs_log_tail()
        return HTMLResponse(f"<pre class='vs-log'>{escape(text) or 'Chưa có nhật ký.'}</pre>")

    def _vs_done(msg: str = "") -> HTMLResponse:
        from .. import services
        services._vs_info["at"] = 0                 # lần hỏi kế lấy trạng thái mới ngay
        health_cache["at"] = 0
        if msg:
            store.log(msg)
        return HTMLResponse("", headers={"HX-Trigger": "services-changed, vs-changed"})

    def _editing() -> bool:
        from .. import progress
        t = progress.STATE.get("task")
        return bool(t and t.get("kind") == "edit")

    @app.post("/voicestudio/start")
    def vs_start():
        return start_voicestudio()

    @app.post("/voicestudio/stop")
    def vs_stop():
        from .. import services
        if _editing():
            return PlainTextResponse("Đang edit / lồng tiếng 1 video — đợi xong (hoặc bấm Dừng) rồi tắt giọng nói.", 400)
        if services.stop_voicestudio():
            return _vs_done("Đã tắt máy chủ giọng nói")
        if services.vs_state(cfg) != "off":
            return PlainTextResponse("Máy chủ giọng nói này không do dytool bật (đặt ở máy khác) — tắt trên máy đó.", 400)
        return _vs_done()

    @app.post("/voicestudio/restart")
    def vs_restart():
        from .. import services
        if _editing():
            return PlainTextResponse("Đang edit / lồng tiếng 1 video — đợi xong rồi khởi động lại.", 400)
        if not services.stop_voicestudio() and services.vs_state(cfg) != "off":
            return PlainTextResponse("Máy chủ giọng nói này không do dytool bật (đặt ở máy khác) — khởi động lại trên máy đó.", 400)
        services.start_voicestudio(cfg)
        return _vs_done("Đang khởi động lại máy chủ giọng nói")

    @app.post("/voicestudio/idle")
    def vs_idle(minutes: int = Form(...)):
        from .. import services
        try:
            services.vs_set_idle_minutes(minutes)
        except ValueError:
            return PlainTextResponse("Giá trị không hợp lệ", 400)
        services.vs_touch()                         # tính lại giờ rảnh từ lúc đổi
        return _vs_done()

    @app.post("/voicestudio/offload")
    def vs_offload(on: str = Form("")):
        from .. import services, vs_api
        try:
            vs_api.set_offload(cfg, on == "on")
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        services._vs_info["at"] = 0
        return HTMLResponse("")

    @app.post("/voicestudio/flush")
    def vs_flush():
        from .. import services, vs_api
        if _editing():
            return PlainTextResponse("Đang lồng tiếng 1 video — đợi xong rồi giải phóng bộ nhớ.", 400)
        try:
            vs_api.flush_memory(cfg)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _vs_done("Đã giải phóng bộ nhớ card đồ hoạ (model giọng nói nạp lại khi cần đọc)")

    @app.post("/voicestudio/use-gpu")
    def vs_use_gpu():
        from .. import services, vs_api
        if _editing():
            return PlainTextResponse("Đang lồng tiếng 1 video — đợi xong rồi thử lại card đồ hoạ.", 400)
        try:
            vs_api.use_gpu(cfg)              # xoá dấu chạy CPU
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        services.restart_voicestudio(cfg)    # GPU bị ẩn trong tiến trình cũ -> phải bật lại
        services._vs_info["at"] = 0
        return _vs_done("Đang khởi động lại giọng nói trên card đồ hoạ — card vẫn lỗi thì tự quay về CPU")

    @app.post("/settings/debug", response_class=HTMLResponse)
    async def debug_set(request: Request):
        """Cài đặt › Gỡ lỗi: hiện / ẩn trình duyệt khi dytool tự làm việc trên Facebook / TikTok (debugmode.py)."""
        from .. import debugmode
        form = await request.form()
        on = form.get("show_browser") == "on"
        if on != debugmode.show_browser():
            debugmode.set_show_browser(on)
            store.log(f"Gỡ lỗi: {'hiện' if on else 'ẩn'} cửa sổ trình duyệt khi đăng")
        debugmode.save(native_browser=form.get("native_browser") == "on")
        return tpl.TemplateResponse(request, "_debug.html", {"dbg_show": debugmode.show_browser(),
                                                             "dbg_native": debugmode.native_browser()})

    def _disk_html(request: Request) -> HTMLResponse:
        from .. import diskclean
        return tpl.TemplateResponse(request, "_disk.html", {"dk": diskclean.snapshot(), "dkfmt": diskclean.fmt})

    @app.get("/partials/disk", response_class=HTMLResponse)
    async def disk_get(request: Request, rescan: int = 0):
        """Cài đặt › Dung lượng (diskclean.py): đo ở nền, khối tự hỏi lại khi đang đo / dọn."""
        from .. import diskclean
        s = diskclean.snapshot()
        if rescan or (s["state"] == "idle" and not s["at"] and not s.get("err")):
            diskclean.scan(cfg)
        return _disk_html(request)

    @app.post("/settings/disk-clean", response_class=HTMLResponse)
    async def disk_clean(request: Request):
        from .. import diskclean
        form = await request.form()
        keys = [str(k) for k in form.getlist("k")]
        if not keys:
            return PlainTextResponse("Chưa chọn mục nào", 400)
        if not diskclean.clean(keys, cfg):
            return PlainTextResponse("Đang đo / dọn, chờ chút rồi thử lại", 400)
        store.log("Dọn dung lượng: " + ", ".join(keys))
        return _disk_html(request)

    def _tg_ctx() -> dict:
        from .. import notify
        tg = notify.load()
        return {"tg": tg, "tg_masked": notify.masked(tg.get("token", "")), "tg_events": notify.EVENTS}

    @app.post("/settings/telegram", response_class=HTMLResponse)
    async def telegram_set(request: Request):
        """Cài đặt › Thông báo › Telegram: lưu token / tìm chat (getUpdates) / gửi thử / bật tắt từng loại / xoá."""
        from .. import notify
        form = await request.form()
        act = str(form.get("act") or "save")
        d = notify.load()
        msg, err = "", False
        try:
            if act == "clear":
                notify.FILE.unlink(missing_ok=True)
                msg = "Đã xoá — dytool thôi gửi thông báo"
            elif act == "save":
                token = str(form.get("token") or "").strip()
                if not notify.TOKEN_RE.match(token):
                    raise notify.NotifyError("Token không đúng dạng — chép nguyên token @BotFather gửi (dạng 123456:ABC…)")
                notify._call(token, "getMe")
                notify.save({**d, "token": token, "chat_id": d.get("chat_id", "") if d.get("token") == token else ""})
                msg = "Đã lưu token. Mở bot trong Telegram, bấm Start rồi bấm Tìm chat"
            elif act == "find":
                cid, name = notify.find_chat(d.get("token", ""))
                notify.save({**d, "chat_id": cid, "chat_name": name})
                msg = f"Đã tìm thấy chat “{name}” — bấm Gửi thử"
            elif act == "test":
                notify.send("dytool · Gửi thử: thông báo Telegram đã chạy ✅")
                msg = "Đã gửi tin thử — xem Telegram"
            elif act == "prefs":
                notify.save({**d, "on": form.get("on") == "on",
                             "events": {k: form.get(f"ev_{k}") == "on" for k in notify.EVENTS}})
                msg = "Đã lưu lựa chọn"
        except notify.NotifyError as e:
            msg, err = str(e), True
        return tpl.TemplateResponse(request, "_telegram.html", {**_tg_ctx(), "msg": msg, "err": err})

    @app.post("/settings/voice-device")
    def voice_device_set(request: Request, mode: str = Form(...)):
        from .. import services
        if mode not in services.VOICE_DEVICES:
            return PlainTextResponse("Lựa chọn không hợp lệ", 400)
        old = services.voice_device()
        if mode != old and _editing():
            return PlainTextResponse("Đang edit / lồng tiếng 1 video — đợi xong rồi đổi.", 400)
        services.set_voice_device(mode)
        msg = ""
        if mode != old:
            msg = "Đã lưu — áp dụng từ lần bật giọng nói tới"
            if services.vs_state(cfg) != "off":
                msg = ("Đã lưu — đang khởi động lại máy chủ giọng nói (khoảng 1 phút)"
                       if services.restart_voicestudio(cfg) else
                       "Đã lưu — máy chủ giọng nói đặt ở máy khác: khởi động lại trên máy đó để áp dụng")
        services._vs_info["at"] = 0
        return tpl.TemplateResponse(request, "_voice_device.html",
                                    {"mode": mode, "devices": services.VOICE_DEVICES, "msg": msg})

    # ----- việc chạy nền (đọc thử / tạo giọng nói / nghe thử giọng thiết kế): ô kết quả tự hỏi lại -----
    from ..voice_api import VoiceApi
    voice_api = VoiceApi(cfg, data)
    voice_api.dub_file = worker.edit_file
    from ..instance import PORT as _my_port
    voice_api.own_ports |= {_my_port, 8010}
    _vs_jobs: dict = {}         # khoá -> {"state": "run"|"ok"|"err", "msg", "at", "label", "file"}
    JOB_RE = __import__("re").compile(r"^[a-z0-9-]{1,40}$")

    def _job_file(key: str) -> Path:
        return data / "work" / f"vs_job_{key}.wav"

    def _start_job(request: Request, key: str, label: str, fn, extra: dict | None = None) -> HTMLResponse:
        """fn() -> bytes âm thanh. Chạy ở luồng nền (đọc mất 10 giây – vài phút). extra: thêm vào trạng thái việc
        (Đọc: tên giọng cho thanh phát)."""
        extra = dict(extra or {})
        from .. import services
        cur = _vs_jobs.get(key)
        if not (cur and cur["state"] == "run"):
            _vs_jobs[key] = {"state": "run", "msg": "", "at": time.time(), "label": label, **extra}

            def run():
                try:
                    res = fn()
                    audio, meta = res if isinstance(res, tuple) else (res, {})
                    out = _job_file(key)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(audio)
                    services.vs_touch()
                    _vs_jobs[key] = {"state": "ok", "msg": "", "at": time.time(), "label": label, "meta": meta, **extra}
                except Exception as e:      # lỗi VoiceStudio / mạng: hiện trong ô kết quả
                    _vs_jobs[key] = {"state": "err", "msg": str(e)[:400], "at": time.time(), "label": label, **extra}
            threading.Thread(target=run, daemon=True, name=f"vs-job-{key}").start()
        return vs_job_partial(request, key)

    @app.get("/partials/vs-job", response_class=HTMLResponse)
    def vs_job_partial(request: Request, key: str):
        if not JOB_RE.match(key):
            return PlainTextResponse("", 400)
        t = _vs_jobs.get(key)
        return tpl.TemplateResponse(request, "_vs_job.html", {"key": key, "t": t,
                                                              "fresh": bool(t and time.time() - t["at"] < 6)})

    @app.get("/voicestudio/job.wav")
    def vs_job_wav(key: str, dl: int = 0):
        from fastapi.responses import FileResponse
        if not JOB_RE.match(key) or not _job_file(key).exists():
            return PlainTextResponse("", 404)
        name = f"dytool-{key}-{time.strftime('%Y%m%d-%H%M%S')}.wav" if dl else None
        return FileResponse(_job_file(key), media_type="audio/wav", filename=name, headers={"Cache-Control": "no-store"})

    # ----- việc dài có nhiều file kết quả (đọc hàng loạt / lồng tiếng 1 file video / giọng -> chữ) -----
    # khoá -> {"state": run|ok|err|stopped, "label", "at", "msg", "done", "total", "detail", "files": {tên: nhãn},
    #          "text", "stop"}
    _vs_tasks: dict = {}
    TASK_KEYS = ["batch", "dubfile", "stt", "brief"]       # voicelab_routes thêm khoá của nó
    TASK_TPL = {"brief": "_vs_brief_result.html"}             # khoá -> template riêng (mặc định _vs_task.html)
    TASK_FILE_RE = __import__("re").compile(r"^[A-Za-z0-9_.-]{1,60}$")

    def _task_dir(key: str) -> Path:
        return data / "work" / f"vs_task_{key}"

    def _start_task(request: Request, key: str, label: str, fn) -> HTMLResponse:
        """fn(t) tự ghi file vào _task_dir(key) và cập nhật t (done / total / files / text). Chạy ở luồng nền."""
        t = {"state": "run", "label": label, "at": time.time(), "msg": "", "done": 0, "total": 0, "detail": "",
             "files": {}, "text": "", "stop": False}
        _vs_tasks[key] = t

        def run():
            from .. import progress
            try:
                fn(t)
                t["state"] = "stopped" if t["stop"] else "ok"
            except progress.Cancelled:
                t["state"] = "stopped"
            except Exception as e:
                t.update(state="stopped" if t["stop"] else "err", msg=str(e)[:500])
            t["end"] = time.time()
        threading.Thread(target=run, daemon=True, name=f"vs-task-{key}").start()
        return vs_task_partial(request, key)

    def _task_busy(key: str) -> bool:
        return (_vs_tasks.get(key) or {}).get("state") == "run"

    def _fresh_task_dir(key: str) -> Path:
        import shutil
        d = _task_dir(key)
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def _save_upload(f, dest: Path, max_mb: int) -> int:
        """Chép file tải lên ra đĩa từng khúc (video có thể vài trăm MB). Quá max_mb -> ValueError."""
        n = 0
        try:
            with open(dest, "wb") as out:
                while True:
                    chunk = await f.read(1 << 20)
                    if not chunk:
                        break
                    n += len(chunk)
                    if n > max_mb * 1024 * 1024:
                        raise ValueError(f"File quá lớn (tối đa {max_mb} MB)")
                    out.write(chunk)
            if not n:
                raise ValueError("File trống")
        except BaseException:
            dest.unlink(missing_ok=True)        # không để file dở dang (có thể vài trăm MB) nằm lại trong work/
            raise
        return n

    @app.get("/partials/vs-task", response_class=HTMLResponse)
    def vs_task_partial(request: Request, key: str):
        from .. import progress, voice_brief
        if key not in TASK_KEYS:
            return PlainTextResponse("", 400)
        return tpl.TemplateResponse(request, TASK_TPL.get(key, "_vs_task.html"),
                                    {"key": key, "t": _vs_tasks.get(key), "prog": progress.snapshot(),
                                     "vb": voice_brief})

    @app.post("/voicestudio/task/{key}/stop", response_class=HTMLResponse)
    def vs_task_stop(request: Request, key: str):
        from .. import progress
        t = _vs_tasks.get(key)
        if key not in TASK_KEYS or not t or t["state"] != "run":
            return PlainTextResponse("Không có việc nào đang chạy", 400)
        t["stop"] = True
        if key == "dubfile":
            snap = progress.snapshot()
            if snap and snap.get("title") == "Lồng tiếng file":
                progress.cancel()
        return vs_task_partial(request, key)

    @app.get("/voicestudio/task/{key}/file/{name}")
    def vs_task_file(key: str, name: str, dl: int = 0):
        from fastapi.responses import FileResponse
        t = _vs_tasks.get(key)
        if key not in TASK_KEYS or not TASK_FILE_RE.match(name) or not t or name not in t["files"]:
            return PlainTextResponse("", 404)
        f = _task_dir(key) / name
        if not f.is_file():
            return PlainTextResponse("", 404)
        return FileResponse(f, filename=f"dytool-{key}-{name}" if dl else None, headers={"Cache-Control": "no-store"})

    @app.post("/voicestudio/batch", response_class=HTMLResponse)
    async def vs_batch(request: Request):
        """Đọc hàng loạt: mỗi dòng 1 file wav (001.wav…), kèm 1 file ghép tất cả + zip. Không ghi Lịch sử."""
        import random
        from .. import vs_api
        if (bad := _vs_ready()):
            return bad
        if _task_busy("batch"):
            return PlainTextResponse("Đang đọc hàng loạt — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        g = lambda k, d="": str(form.get(k, d) or d)
        lines = [" ".join(x.split()) for x in g("text").splitlines()]
        lines = [x for x in lines if x]
        if not lines:
            return PlainTextResponse("Gõ văn bản — mỗi dòng 1 bản đọc", 400)
        if len(lines) > 300:
            return PlainTextResponse(f"Tối đa 300 dòng mỗi lần (đang có {len(lines)})", 400)
        if any(len(x) > 3000 for x in lines):
            return PlainTextResponse("Có dòng dài quá 3.000 ký tự — dùng Tạo giọng nói cho văn bản dài", 400)
        prof, instruct = g("voice"), ""
        if g("src", "saved") == "design":
            prof, instruct = "", vs_api.instruct_of(extra=g("vd_extra"), **_vd(form))
        elif not prof:
            return PlainTextResponse("Chọn 1 giọng đã lưu (hoặc chuyển sang Thiết kế)", 400)
        language = g("language", "vi") if g("language", "vi") in vs_api.LANG_NAMES else "vi"
        seed = g("seed").strip()
        try:
            speed = float(g("speed", "1"))
            gap = max(0.0, min(5.0, float(g("gap", "0.5") or 0)))
        except ValueError:
            speed, gap = 1.0, 0.5
        sd = int(seed) if re.fullmatch(r"-?\d+", seed.strip()) else None
        if instruct and sd is None:          # giọng thiết kế: cố định seed để mọi dòng cùng 1 giọng
            sd = random.randint(0, 2 ** 31 - 1)
        kw = dict(profile_id=prof, instruct=instruct, language=language, speed=speed, seed=sd,
                  effect=g("effect", "broadcast"), pronounce=g("pronounce") == "on", record=False, pace=g("pace"))

        def fn(t):
            import io
            import zipfile
            import numpy as np
            import soundfile as sf
            from .. import services
            d = _fresh_task_dir("batch")
            t["total"] = len(lines)
            parts, sr = [], 24000
            for i, line in enumerate(lines, 1):
                if t["stop"]:
                    break
                t["detail"] = line[:100]
                wav, _meta = vs_api.generate(cfg, line, **kw)
                name = f"{i:03d}.wav"
                (d / name).write_bytes(wav)
                a, sr = sf.read(io.BytesIO(wav), dtype="float32")
                parts.append(a if a.ndim == 1 else a.mean(axis=1))
                t["done"] = i
                t["files"][name] = line[:120]
                services.vs_touch()
            if not parts:
                return
            seq = []
            for a in parts:
                seq += [a, np.zeros(int(sr * gap), dtype=np.float32)]
            sf.write(d / "tat-ca.wav", np.concatenate(seq[:-1]), sr, subtype="PCM_16")
            (d / "noi-dung.txt").write_text("\n".join(f"{i:03d}.wav\t{x}" for i, x in
                                                      enumerate(lines[:len(parts)], 1)), "utf-8")
            with zipfile.ZipFile(d / "tat-ca.zip", "w", zipfile.ZIP_DEFLATED) as z:
                for name in [*t["files"], "noi-dung.txt"]:
                    z.write(d / name, name)
            t["files"] = {"tat-ca.wav": "Ghép tất cả (.wav)", "tat-ca.zip": "Từng file (.zip)", **t["files"]}
        return _start_task(request, "batch", f"{len(lines)} dòng", fn)

    @app.post("/voicestudio/dubfile", response_class=HTMLResponse)
    async def vs_dubfile(request: Request):
        """Edit + lồng tiếng 1 file video bất kỳ theo Cài đặt kênh đã chọn (như `dytool edit-file`). Không đăng, không
        thêm vào hàng video của kênh."""
        if _task_busy("dubfile"):
            return PlainTextResponse("Đang lồng tiếng 1 file — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        f = form.get("file")
        try:
            pid = int(str(form.get("pid", "")))
        except ValueError:
            return PlainTextResponse("Chọn kênh để lấy cài đặt edit / lồng tiếng", 400)
        if pid and not store.one("SELECT id FROM pages WHERE id=?", (pid,)):
            return PlainTextResponse("Không có kênh này", 404)
        from .. import voice_import
        url = str(form.get("url") or "").strip()
        has_file = bool(getattr(f, "filename", None))
        if not has_file and not url:
            return PlainTextResponse("Chọn file video (.mp4, .mov…) hoặc dán link", 400)
        if not has_file and not voice_import.URL_RE.match(url):
            return PlainTextResponse("Dán 1 link video bắt đầu bằng http:// hoặc https://", 400)
        d = _fresh_task_dir("dubfile")
        src: Path | None = None
        if has_file:
            ext = Path(f.filename).suffix.lower()
            src = d / ("goc" + (ext if ext in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".flv", ".m4v") else ".mp4"))
            try:
                await _save_upload(f, src, 2048)
            except ValueError as e:
                return PlainTextResponse(str(e), 400)
            label = Path(f.filename).name[:80]
        else:
            label = url[:80]

        def fn(t):
            import subprocess
            nonlocal src
            t["total"] = 1
            if src is None:          # link: tải video về trước (≤ 60 phút, ≤ 1080p)
                src, _info = voice_import.download_media(url, d, video=True, note=lambda s: t.update(detail=s))
                t["detail"] = ""
            out = d / "long-tieng.mp4"
            try:
                worker.edit_file(pid, src, out, label=label, should_stop=lambda: t["stop"])
            except Exception:
                out.unlink(missing_ok=True)
                raise
            finally:
                src.unlink(missing_ok=True)
            t["done"] = 1
            t["files"] = {"long-tieng.mp4": "Video đã edit"}
            # chỉ phần tiếng (lồng tiếng + nhạc nền) — dùng ở phần mềm dựng khác
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vn", "-c:a", "copy",
                                str(d / "chi-tieng.m4a")], capture_output=True)
            if r.returncode == 0:
                t["files"]["chi-tieng.m4a"] = "Chỉ tiếng (.m4a)"
        return _start_task(request, "dubfile", label, fn)

    @app.post("/voicestudio/stt", response_class=HTMLResponse)
    async def vs_stt(request: Request):
        """Giọng nói -> chữ (faster-whisper ngay trong dytool, không cần máy chủ giọng nói): .txt + phụ đề .srt."""
        if _task_busy("stt"):
            return PlainTextResponse("Đang chuyển 1 file — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        f = form.get("file")
        if not getattr(f, "filename", None):
            return PlainTextResponse("Chọn file âm thanh / video", 400)
        lang = str(form.get("language", "") or "")
        lang = lang if lang in dict(STT_LANGS) else ""
        model = str(form.get("model", "small"))
        model = model if model in ("small", "medium") else "small"
        d = _fresh_task_dir("stt")
        src = d / ("goc" + (Path(f.filename).suffix.lower()[:6] or ".bin"))
        try:
            await _save_upload(f, src, 2048)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)

        def fn(t):
            from .. import subtitles
            t["detail"] = "Đang đọc file…"
            try:
                pcm = subtitles.load_pcm(src)
            except Exception:
                raise RuntimeError("Không đọc được âm thanh trong file này — thử file khác (.mp3, .wav, .mp4)")
            finally:
                src.unlink(missing_ok=True)
            total = len(pcm) / 16000
            if total < 0.5:
                raise RuntimeError("File không có tiếng (hoặc quá ngắn)")
            t["total"] = max(1, int(total))
            t["detail"] = f"Đang nạp model nhận giọng ({model}; lần đầu phải tải về)…"
            segs_it, info = subtitles._whisper(model).transcribe(pcm, language=lang or None, vad_filter=True)
            t["lang"] = info.language
            segs = []
            for sg in segs_it:
                if t["stop"]:
                    break
                if sg.text.strip():
                    segs.append((sg.start, sg.end, sg.text.strip()))
                t["done"] = min(t["total"], int(sg.end))
                t["detail"] = sg.text.strip()[:100]
            from .. import voicelab
            text = "\n".join(x[2] for x in segs)
            (d / "loi.txt").write_text(text, "utf-8")
            t["text"] = text
            t["done"] = t["total"]
            t["files"] = {"loi.txt": "Lời (.txt)", **voicelab.write_subs(d / "phu-de", segs)}
        return _start_task(request, "stt", Path(f.filename).name[:80], fn)

    def _vs_ready() -> PlainTextResponse | None:
        from .. import services
        if services.vs_state(cfg) == "ok":
            return None
        # máy chủ tắt -> tự bật (trang Giọng nói V1, 2026-12-12: không bắt người dùng bấm Bật trước); việc đọc chạy ở
        # luồng nền, lệnh gọi vs_api đầu tiên tự chờ cổng mở (vs_api._boot)
        if _editing():
            return PlainTextResponse("Đang edit video — chờ edit xong rồi thử lại (máy chủ giọng nói đang tắt).", 400)
        r = services.start_voicestudio(cfg)
        if r == "missing":
            return PlainTextResponse("Chưa có model giọng nói — tải ở Giọng nói › Máy chủ.", 400)
        if r == "crashed":
            return PlainTextResponse("Máy chủ giọng nói bật lên rồi tắt ngay — xem Giọng nói › Máy chủ › Nhật ký.", 400)
        _vs_done()
        return None

    @app.post("/voicestudio/test", response_class=HTMLResponse)
    def vs_test(request: Request, pid: int = Form(...), gender: str = Form(...)):
        """Đọc thử 1 câu bằng giọng nam / nữ của 1 kênh (đúng cách worker lồng tiếng, giọng chưa có thì tạo)."""
        from ..dub import VoiceStudio, page_voices
        if gender not in ("male", "female"):
            return PlainTextResponse("Giọng không hợp lệ", 400)
        if (bad := _vs_ready()):
            return bad
        pg = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        if not pg:
            return PlainTextResponse("Không có kênh này", 404)
        spec = page_voices(store.page_settings(pg))[gender]

        def fn():
            import tempfile
            vs = VoiceStudio(cfg["edit"].get("dub", {}))
            out = _job_file(f"ch{pid}-{gender}").with_suffix(".tmp.wav")
            with tempfile.TemporaryDirectory() as tmp:
                name = vs.ensure_voice(Path(tmp), spec)
                vs.speak("Xin chào, đây là giọng lồng tiếng dytool đang dùng cho video của kênh này.", out,
                         duration=5.0, voice=name)
            b = out.read_bytes()
            out.unlink(missing_ok=True)
            return b
        return _start_job(request, f"ch{pid}-{gender}", "Đọc thử", fn)

    # ----- Tạo giọng nói -----
    def _vd(form) -> dict:
        """Các ô thiết kế giọng của form -> tham số instruct_of."""
        return {k: str(form.get(f"vd_{k}", "") or "") for k in ("gender", "age", "pitch", "style", "accent", "dialect")}

    @app.post("/voicestudio/speak", response_class=HTMLResponse)
    async def vs_speak(request: Request):
        """Tạo giọng nói (như trang Generate của VoiceStudio): giọng đã lưu / file ghi âm dùng 1 lần / thiết kế theo
        mô tả, ngôn ngữ, tốc độ, hiệu ứng, seed, độ dài, tham số giọng nâng cao. Chạy nền, ô kết quả tự hỏi lại."""
        from .. import vs_api
        if (bad := _vs_ready()):
            return bad
        form = await request.form()
        g = lambda k, d="": str(form.get(k, d) or d)
        text = g("text")
        if not text.strip():
            return PlainTextResponse("Gõ văn bản cần đọc", 400)
        language = g("language", "vi") if g("language", "vi") in vs_api.LANG_NAMES else "vi"
        src = g("src", "saved")
        seed = g("seed").strip()
        sd = int(seed) if re.fullmatch(r"-?\d+", seed.strip()) else None
        prof, instruct, ref, ref_name = "", "", None, ""
        if src == "saved":
            prof = g("voice")
            if not prof:
                return PlainTextResponse("Chọn 1 giọng đã lưu (hoặc chuyển sang File ghi âm / Thiết kế)", 400)
        elif src == "file":
            f = form.get("ref_file")
            if not getattr(f, "filename", None):
                return PlainTextResponse("Chọn file ghi âm giọng mẫu (5–15 giây, 1 người nói)", 400)
            ref, ref_name = await f.read(), f.filename
            instruct = g("style_extra").strip()[:120]
        else:
            instruct = vs_api.instruct_of(extra=g("vd_extra"), **_vd(form))
        adv = {k: g(f"adv_{k}") for k, *_ in vs_api.ADVANCED}
        try:
            speed = float(g("speed", "1"))
        except ValueError:
            speed = 1.0
        effect = g("effect", "broadcast")
        if src == "saved" and g("use_style") == "on":
            from .. import voice_brief
            st = voice_brief.style_for(prof)
            if st:          # kiểu đọc đã lưu ở Tạo giọng theo mô tả: chỗ nghỉ + xử lý chữ; ô người dùng tự đổi thì giữ
                text = voice_brief.prepare(text, st)
                speed = st.get("speed") or speed if abs(speed - 1) < 0.01 else speed
                effect = st.get("effect") or effect if effect == "broadcast" else effect
                for k, val in voice_brief.gen_params(st).items():
                    if not str(adv.get(k) or "").strip():
                        adv[k] = val
        kw = dict(profile_id=prof, instruct=instruct, language=language, speed=speed, seed=sd,
                  effect=effect, duration=g("duration"), ref_audio=ref, ref_name=ref_name,
                  ref_text=g("ref_text"), advanced=adv, denoise=g("denoise") == "on",
                  postprocess=g("postprocess") == "on", pronounce=g("pronounce") == "on", pace=g("pace"))
        if src == "saved":
            try:
                vname = next((x.get("name") or "" for x in vs_api.profiles(cfg) if x.get("id") == prof), "")
            except vs_api.VSError:
                vname = ""
        else:
            vname = "Giọng từ file" if src == "file" else "Giọng thiết kế"
        label = " ".join(re.sub(r"\[[^\]]*\]", " ", g("text")).split())[:120] or "Bản đọc"
        return _start_job(request, "speak", label, lambda: vs_api.generate(cfg, text, **kw), {"voice": vname})

    @app.get("/partials/vs-sd-hist", response_class=HTMLResponse)
    def vs_sd_hist(request: Request):
        """Lịch sử ở cột phải trang Đọc (vẽ lại sau khi đọc xong / gắn sao)."""
        return _sd_hist(request)

    def _sd_hist(request: Request) -> HTMLResponse:
        from .. import vs_api
        try:
            hist, profs = vs_api.history(cfg), vs_api.profiles(cfg)
        except vs_api.VSError as e:
            return HTMLResponse(f'<p class="sd-empty">{__import__("html").escape(str(e))}</p>')
        return tpl.TemplateResponse(request, "_vs_sd_hist.html", {"history": hist, "va": vs_api,
                                                                  "names": {x.get("id"): x.get("name") for x in profs}})

    @app.post("/voicestudio/describe", response_class=HTMLResponse)
    def vs_describe(request: Request, describe: str = Form(""), prefix: str = Form("sp")):
        """Mô tả tự do -> điền sẵn các ô thiết kế giọng (như ô "Describe your voice" của VoiceStudio)."""
        from .. import vs_api
        if prefix not in ("sp", "ds", "bt"):
            prefix = "sp"
        try:
            d = vs_api.describe(cfg, describe)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return tpl.TemplateResponse(request, "_vs_design.html", {"va": vs_api, "vd": d, "prefix": prefix,
                                                                 "describe": describe})

    @app.post("/voicestudio/preset", response_class=HTMLResponse)
    def vs_preset(request: Request, i: int = Form(...), prefix: str = Form("sp")):
        from .. import vs_api
        if not 0 <= i < len(vs_api.DESIGN_PRESETS) or prefix not in ("sp", "ds", "bt"):
            return PlainTextResponse("Mẫu không hợp lệ", 400)
        name, attrs, tags = vs_api.DESIGN_PRESETS[i]
        return tpl.TemplateResponse(request, "_vs_design.html", {"va": vs_api, "vd": attrs, "prefix": prefix,
                                                                 "describe": "", "tags": tags})

    @app.post("/voicestudio/history/{hid}/save-voice")
    def vs_take_save(request: Request, hid: str, name: str = Form(""), save_name: str = Form("")):
        from .. import vs_api
        name = name or save_name
        try:
            vs_api.save_take(cfg, hid, name)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        store.log(f"Giọng nói: đã lưu bản đọc thành giọng '{name.strip()}'")
        if request.headers.get("HX-Request") == "true":
            return HTMLResponse("", headers={"HX-Redirect": "/voicestudio?tab=voices"})
        return RedirectResponse("/voicestudio?tab=voices", 303)

    # ----- Từ điển phát âm -----
    @app.post("/voicestudio/pron/add")
    def vs_pron_add(term: str = Form(""), replacement: str = Form(""), language: str = Form("*")):
        from .. import vs_api
        if language != "*" and language not in vs_api.LANG_NAMES:
            language = "*"
        try:
            vs_api.pron_add(cfg, term, replacement, language)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return RedirectResponse("/voicestudio?tab=pron", 303)

    @app.post("/voicestudio/pron/{eid}/toggle")
    def vs_pron_toggle(eid: str, on: str = Form("")):
        from .. import vs_api
        try:
            vs_api.pron_toggle(cfg, eid, on == "1")
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return RedirectResponse("/voicestudio?tab=pron", 303)

    @app.post("/voicestudio/pron/{eid}/delete")
    def vs_pron_delete(eid: str):
        from .. import vs_api
        try:
            vs_api.pron_delete(cfg, eid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return RedirectResponse("/voicestudio?tab=pron", 303)

    @app.post("/voicestudio/pron/test", response_class=HTMLResponse)
    def vs_pron_test(text: str = Form(""), language: str = Form("vi")):
        from html import escape
        from .. import vs_api
        try:
            out = vs_api.pron_test(cfg, text, language)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return HTMLResponse(f"<p class='small' style='margin:8px 0 0'>Sẽ đọc thành: <b>{escape(out)}</b></p>")

    # ----- Giọng đã lưu: nhân bản / thiết kế / đổi tên / xoá -----
    def _vs_back(msg: str = "", tab: str = "voices"):
        if msg:
            store.log(msg)
        return RedirectResponse(f"/voicestudio?tab={tab}", 303)

    # ----- Tạo giọng theo mô tả (voice_brief.py): mô tả -> tham số thật -> 3 bản nghe thử -> lưu cấu hình -----
    def _brief_of(form) -> dict:
        from .. import voice_brief
        return {k: str(form.get(f"b_{k}", "") or "")[:300] for k, *_ in voice_brief.FIELDS}

    @app.post("/voicestudio/brief/analyze", response_class=HTMLResponse)
    async def vs_brief_analyze(request: Request):
        from .. import voice_brief
        form = await request.form()
        return tpl.TemplateResponse(request, "_vs_brief_plan.html",
                                    {"plan": voice_brief.analyze(_brief_of(form)), "vb": voice_brief})

    @app.post("/voicestudio/brief/render", response_class=HTMLResponse)
    async def vs_brief_render(request: Request):
        """3 bản nghe thử cùng 1 giọng + seed: đúng mô tả / chậm hơn / nhấn ý rõ hơn. Giọng thiết kế thì đọc câu mẫu làm
        giọng nền trước rồi nhân bản nó (3 bản chắc chắn cùng giọng)."""
        import random
        from .. import voice_brief, vs_api
        if (bad := _vs_ready()):
            return bad
        if _task_busy("brief"):
            return PlainTextResponse("Đang tạo bản nghe thử — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        brief = _brief_of(form)
        text = " ".join(str(form.get("text", "") or "").split())[:1500]
        if not text:
            return PlainTextResponse("Gõ đoạn văn bản để nghe thử", 400)
        plan = voice_brief.analyze(brief)
        base = str(form.get("base", "") or "")
        prof = None
        if base:
            prof = next((p for p in _safe_profiles() if p.get("id") == base), None)
            if not prof:
                return PlainTextResponse("Không còn giọng nền này — chọn lại", 400)
        elif not plan["instruct"]:
            return PlainTextResponse("Mô tả chưa có giới tính / tuổi / cao độ nào để thiết kế giọng — ghi thêm ở ô Âm "
                                     "sắc (vd. nam trưởng thành, tông trầm) hoặc chọn 1 giọng nền đã lưu", 400)
        sd = vs_api._num(form.get("seed"), 0, 2**31 - 1, as_int=True)
        seed = sd if sd is not None else random.randint(1, 99999)
        vs = voice_brief.variants(plan)
        info = {"brief": brief, "plan": plan, "variants": vs, "text": text, "seed": seed, "language": plan["language"],
                "profile_id": prof["id"] if prof else "", "profile_name": prof["name"] if prof else "",
                "instruct": "" if prof else plan["instruct"]}

        def fn(t):
            from .. import services
            d = _fresh_task_dir("brief")
            t["brief"] = info
            t["total"] = len(vs) + (0 if prof else 1)
            ref = None
            if not prof:
                t["detail"] = f"Tạo giọng nền theo mô tả ({plan['instruct']}, seed {seed})"
                ref = vs_api.design_preview(cfg, plan["instruct"], seed, vs_api.REF_TEXT, plan["language"])
                (d / "giong-nen.wav").write_bytes(ref)
                t["files"]["giong-nen.wav"] = "Giọng nền"
                t["done"] += 1
            for v in vs:
                if t["stop"]:
                    return
                t["detail"] = f"Đọc bản “{v['label']}”"
                v["input"] = voice_brief.prepare(text, v)
                kw = dict(language=plan["language"], speed=v["speed"], seed=seed, effect=v["effect"],
                          advanced=v["adv"], record=False, pronounce=True)
                if prof:
                    kw["profile_id"] = prof["id"]
                else:
                    kw.update(ref_audio=ref, ref_name="giong-nen.wav", ref_text=vs_api.REF_TEXT)
                wav, meta = vs_api.generate(cfg, v["input"], **kw)
                (d / f"{v['key']}.wav").write_bytes(wav)
                v["dur"] = meta.get("duration")
                t["files"][f"{v['key']}.wav"] = v["label"]
                t["done"] += 1
                services.vs_touch()
            t["detail"] = ""
        return _start_task(request, "brief", "3 bản nghe thử", fn)

    @app.post("/voicestudio/brief/save")
    async def vs_brief_save(request: Request):
        """Lưu bản đã chọn: giọng thiết kế -> thành giọng đã lưu (nhân bản đúng giọng nền vừa nghe); + cấu hình đọc gắn
        với giọng đó (data/voice_styles.json) cho các lần đọc sau."""
        from starlette.concurrency import run_in_threadpool
        from .. import voice_brief, vs_api
        form = await request.form()
        t = _vs_tasks.get("brief")
        key = str(form.get("variant", ""))
        b = (t or {}).get("brief") or {}
        v = next((x for x in b.get("variants", []) if x["key"] == key and x.get("input")), None)
        if not t or t["state"] != "ok" or not v:
            return PlainTextResponse("Chưa có bản nghe thử này — bấm Tạo 3 bản nghe thử trước", 400)
        if b["profile_id"]:
            pid, name = b["profile_id"], b["profile_name"]
        else:
            if (bad := _vs_ready()):
                return bad
            ref = _task_dir("brief") / "giong-nen.wav"
            if not ref.is_file():
                return PlainTextResponse("Mất file giọng nền — tạo lại bản nghe thử", 400)
            try:
                prof = await run_in_threadpool(vs_api.save_design_ref, cfg, str(form.get("name", "")),
                                               ref.read_bytes(), b["instruct"], b["seed"], b["language"])
            except vs_api.VSError as e:
                return PlainTextResponse(str(e), 400)
            pid, name = prof.get("id", ""), prof.get("name", "")
        voice_brief.save_style(dict(v, profile_id=pid, name=name, variant=key, brief=b["brief"],
                                    instruct=b["instruct"], seed=b["seed"], region=b["plan"].get("region", ""),
                                    language=b["language"], text=b["text"]))
        return _vs_back(f"Giọng nói: đã lưu cấu hình “{v['label']}” cho giọng '{name}'", tab="brief")

    @app.post("/voicestudio/brief/style/{sid}/delete")
    def vs_brief_style_delete(sid: str):
        from .. import voice_brief
        if not voice_brief.ID_RE.match(sid) or not voice_brief.delete_style(sid):
            return PlainTextResponse("Không có cấu hình này", 404)
        return _vs_back("Giọng nói: đã xoá 1 cấu hình đọc (giọng vẫn giữ trong Giọng đã lưu)", tab="brief")

    @app.post("/voicestudio/voices/clone")
    async def vs_clone(request: Request):
        from starlette.concurrency import run_in_threadpool
        from .. import vs_api
        if (bad := _vs_ready()):
            return bad
        form = await request.form()
        f = form.get("file")
        if not getattr(f, "filename", None):
            return PlainTextResponse("Chọn file ghi âm giọng mẫu", 400)
        if form.get("consent") != "on":
            return PlainTextResponse("Xác nhận bạn có quyền dùng giọng này (giọng của bạn hoặc người đã đồng ý)", 400)
        name, ref_text = str(form.get("name", "")), str(form.get("ref_text", ""))
        try:
            vs_api.check_new_name(cfg, name)      # tên trùng -> báo ngay, khỏi chờ xử lý file
            audio, picked = await _voice_sample(f, form.get("separate") == "on")
            lang = str(form.get("language") or "vi")
            await run_in_threadpool(vs_api.clone, cfg, name, audio, "mau.wav",
                                    "" if picked else ref_text,      # chỉ dùng 1 đoạn -> lời gõ cho cả file không khớp
                                    lang if lang in vs_api.LANG_NAMES else "vi")
        except vs_api.VSError as e:
            store.log(f"Giọng nói: không nhân bản được giọng '{name[:40]}' — {e}", "error")
            return PlainTextResponse(str(e), 400)
        return _vs_back(f"Giọng nói: đã nhân bản giọng '{name}'" + _picked_note(picked))

    def _picked_note(picked) -> str:
        if not picked:
            return ""
        a, n = picked
        return f" từ đoạn {int(a // 60)}:{int(a % 60):02d}, dài {n:.0f} giây"

    async def _voice_sample(f, separate: bool = False):
        """File người dùng chọn (ghi âm / video quay, có thể hàng GB) -> (wav mẫu, đoạn đã chọn | None). Chép ra đĩa từng
        khúc, không đọc cả file vào RAM. Lỗi -> VSError (lời nhắn cho người dùng)."""
        import tempfile
        from starlette.concurrency import run_in_threadpool
        from .. import voice_import, vs_api
        (data / "work").mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=data / "work", ignore_cleanup_errors=True) as tmp:
            raw = Path(tmp) / ("goc" + (Path(f.filename).suffix.lower()[:6] or ".bin"))

            def run():
                wav, picked = voice_import.sample_from_file(raw, Path(tmp), separate)
                return wav.read_bytes(), picked
            try:
                await _save_upload(f, raw, voice_import.MAX_FILE_MB)
                return await run_in_threadpool(run)
            except (ValueError, voice_import.ImportError_) as e:
                raise vs_api.VSError(str(e)) from e
            except (subprocess.SubprocessError, OSError) as e:
                raise vs_api.VSError(f"Không xử lý được file này: {voice_import._short(e)}") from e

    from types import SimpleNamespace as _NS
    from .voicelab_routes import register as _reg_voicelab     # nhập giọng từ link… (voicelab_routes.py)
    _reg_voicelab(app, _NS(store=store, cfg=cfg, data=data, tasks=_vs_tasks, task_keys=TASK_KEYS, task_tpl=TASK_TPL,
                           start_task=_start_task, task_busy=_task_busy, task_dir=_task_dir,
                           fresh_task_dir=_fresh_task_dir, save_upload=_save_upload, vs_ready=_vs_ready,
                           task_partial=lambda r, k: vs_task_partial(r, k), render=render, page_ctx=_VL_CTX,
                           save_as=lambda *a: _save_as(*a),
                           can_save_dialog=lambda: bool(getattr(app.state, "save_dialog", None)),
                           job_file=_job_file, start_job=_start_job, vd=_vd, voice_usage=_voice_usage, stt_langs=STT_LANGS,
                           voice_sample=_voice_sample, picked_note=_picked_note,
                           safe_profiles=lambda: _safe_profiles()))

    @app.post("/voicestudio/voices/design-preview", response_class=HTMLResponse)
    async def vs_design_preview(request: Request):
        from .. import vs_api
        if (bad := _vs_ready()):
            return bad
        form = await request.form()
        instruct = vs_api.instruct_of(extra=str(form.get("vd_extra", "")), **_vd(form))
        seed = vs_api._num(form.get("seed"), -2**31, 2**31, as_int=True)
        seed = 7 if seed is None else seed
        return _start_job(request, "design", f"Nghe thử · seed {seed}",
                          lambda: vs_api.design_preview(cfg, instruct, seed))

    @app.post("/voicestudio/voices/design-save")
    async def vs_design_save(request: Request):
        from starlette.concurrency import run_in_threadpool
        from .. import vs_api
        if (bad := _vs_ready()):
            return bad
        form = await request.form()
        name = str(form.get("name", ""))
        seed = vs_api._num(form.get("seed"), -2**31, 2**31, as_int=True)
        seed = 7 if seed is None else seed
        try:
            await run_in_threadpool(vs_api.design_save, cfg, name,
                                    vs_api.instruct_of(extra=str(form.get("vd_extra", "")), **_vd(form)), seed)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _vs_back(f"Giọng nói: đã lưu giọng thiết kế '{name.strip()}'")

    @app.post("/voicestudio/voices/{vid}/rename")
    def vs_voice_rename(vid: str, name: str = Form("")):
        from .. import vs_api
        prof = next((p for p in _safe_profiles() if p.get("id") == vid), None)
        if prof and _voice_usage().get((prof.get("name") or "").lower()):
            return PlainTextResponse("Giọng này đang dùng cho kênh — đổi tên sẽ làm kênh mất giọng. Chọn giọng khác cho "
                                     "kênh trước.", 400)
        try:
            vs_api.rename_profile(cfg, vid, name)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _vs_back()

    @app.post("/voicestudio/voices/{vid}/delete")
    def vs_voice_delete(vid: str):
        from .. import vs_api
        prof = next((p for p in _safe_profiles() if p.get("id") == vid), None)
        if not prof:
            return PlainTextResponse("Không còn giọng này", 404)
        used = _voice_usage().get((prof.get("name") or "").lower())
        if used:
            return PlainTextResponse(f"Giọng đang dùng cho {', '.join(used)} — chọn giọng khác cho kênh trước rồi xoá", 400)
        try:
            vs_api.delete_profile(cfg, vid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _vs_back(f"Giọng nói: đã xoá giọng '{prof.get('name')}'")

    # ----- Giọng tiếng Việt có sẵn (VieNeu-TTS Apache-2.0, Supertonic 3 Open RAIL-M — voice_presets.py) -----
    @app.get("/voicestudio/presets/{key}/audio")
    def vs_preset_audio(key: str):
        from fastapi.responses import FileResponse
        from .. import voice_presets
        v = voice_presets.get(key)
        if not v:
            return PlainTextResponse("Không có giọng này", 404)
        return FileResponse(v["file"], media_type="audio/flac", headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/voicestudio/presets/import")
    async def vs_preset_import(request: Request):
        from starlette.concurrency import run_in_threadpool
        from .. import voice_presets, vs_api
        if (bad := _vs_ready()):
            return bad
        form = await request.form()
        which = str(form.get("key", ""))
        cat = voice_presets.catalog()
        keys = ([v["key"] for v in cat if v["pick"]] if which == "picks" else
                [v["key"] for v in cat] if which == "all" else [which])
        try:
            added, skipped = await run_in_threadpool(voice_presets.import_voices, cfg, keys)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        if not added:
            return _vs_back(tab="voices")
        return _vs_back(f"Giọng nói: đã thêm {len(added)} giọng có sẵn vào Giọng đã lưu"
                        + (f" ({', '.join(added)})" if len(added) <= 3 else ""))

    def _safe_profiles() -> list[dict]:
        from .. import vs_api
        try:
            return vs_api.profiles(cfg)
        except vs_api.VSError:
            return []

    @app.get("/voicestudio/voices/{vid}/audio")
    def vs_voice_audio(vid: str):
        from fastapi.responses import Response
        from .. import vs_api
        try:
            return Response(vs_api.profile_audio(cfg, vid), media_type="audio/wav",
                            headers={"Cache-Control": "private, max-age=300"})
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 404)

    # ----- Lịch sử -----
    @app.get("/voicestudio/history/{hid}/audio")
    def vs_history_audio(hid: str, dl: int = 0):
        from fastapi.responses import Response
        from .. import vs_api
        try:
            body, mime = vs_api.history_audio(cfg, hid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 404)
        ext = "wav" if mime == "audio/wav" else "ogg"
        h = {"Cache-Control": "private, max-age=3600"}
        if dl:
            h["Content-Disposition"] = f'attachment; filename="voicestudio-{hid}.{ext}"'
        return Response(body, media_type=mime, headers=h)

    @app.post("/voicestudio/history/{hid}/star")
    def vs_history_star(request: Request, hid: str, on: str = Form(""), part: str = Form("")):
        from .. import vs_api
        try:
            vs_api.star(cfg, hid, on == "1")
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        if part == "sd":            # cột Lịch sử trang Đọc: trả lại danh sách, không tải lại trang
            return _sd_hist(request)
        return RedirectResponse("/voicestudio?tab=history", 303)

    @app.post("/voicestudio/history/{hid}/delete")
    def vs_history_delete(hid: str):
        from .. import vs_api
        try:
            vs_api.delete_history(cfg, hid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return RedirectResponse("/voicestudio?tab=history", 303)

    @app.post("/voicestudio/history/clear")
    def vs_history_clear():
        from .. import vs_api
        try:
            vs_api.clear_history(cfg)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _vs_back("Giọng nói: đã xoá lịch sử tạo giọng nói", "history")

    # ---------------- App desktop ----------------
    @app.post("/app/show")
    def app_show():
        """dytool.exe mở lần 2 gọi vào đây để đưa cửa sổ đang chạy lên trước thay vì mở thêm cửa sổ."""
        if app.state.show_window:
            app.state.show_window()
            return HTMLResponse("ok")
        return HTMLResponse("no window", status_code=404)

    @app.post("/services/voicestudio")
    def start_voicestudio():
        """Bật máy chủ giọng nói chạy ngầm (không cửa sổ). Chưa có model -> bắt đầu tải ở nền."""
        from .. import services
        r = services.start_voicestudio(cfg)
        health_cache["at"] = 0
        if r == "starting":
            store.log("Đang bật máy chủ giọng nói — sẵn sàng sau khoảng 15–30 giây")
        elif r == "missing":
            store.log("Chưa có model giọng nói — đang tải ở nền (3,3 GB), xong thì bấm Bật lại")
        elif r == "remote":
            store.log(f"Máy chủ giọng nói đặt ở máy khác ({services.vs_api(cfg)}) — bật trên máy đó", "error")
        elif r == "crashed":
            store.log("Máy chủ giọng nói vừa bật đã tắt — xem Nhật ký ở trang Giọng nói (thử lại sau 10 phút)", "error")
        return HTMLResponse("", headers={"HX-Trigger": "services-changed"})

    @app.post("/services/voice-model")
    def download_voice_model():
        """Tải model giọng nói (OmniVoice, 3,3 GB) ở nền — dùng lại bản của app VoiceStudio nếu máy có."""
        from .. import voice_model
        voice_model.ensure_background()
        health_cache["at"] = 0
        store.log("Đang tải model giọng nói ở nền (3,3 GB)")
        return HTMLResponse("", headers={"HX-Trigger": "services-changed"})

    # ---------------- AI qua CLI (Claude / Codex / Antigravity) — không dùng API key ----------------
    @app.get("/partials/ai", response_class=HTMLResponse)
    def ai_partial(request: Request, msg: str = "", msg_err: bool = False):
        from .. import ai
        return render(request, "_ai.html", items=ai.status(), msg=msg, msg_err=msg_err)

    @app.post("/ai/{provider}/{action}", response_class=HTMLResponse)
    def ai_action(request: Request, provider: str, action: str):
        from .. import ai
        if provider not in ai.PROVIDERS or action not in ("install", "login", "login-ext", "use", "test"):
            return PlainTextResponse("Thao tác không hợp lệ", 400)
        name = ai.PROVIDERS[provider]["name"]
        try:
            if action == "install":
                ai.install(provider)
                store.log(f"Đang cài {name}…")
                return ai_partial(request, msg=f"Đang cài {name} (vài phút, tải ~50–150 MB)…")
            if action == "login" and provider == "gemini" and ai.exe(provider):
                return agy_login_start(request)             # đăng nhập trong khung bên phải, không cửa sổ đen
            if action in ("login", "login-ext"):
                ai.login(provider)
                return ai_partial(request, msg=ai.PROVIDERS[provider]["login_hint"])
            if action == "use":
                ai.choose(provider)
                store.log(f"Dùng {name} để dịch / lồng tiếng")
                return ai_partial(request, msg=f"Đã chọn {name}.")
            t = time.time()
            out = ai.ask("Trả lời đúng 1 chữ: OK", provider, timeout=180)
            return ai_partial(request, msg=f"{name} trả lời “{out[:60]}” sau {time.time() - t:.0f} giây — dùng được.")
        except ai.AIError as e:
            return ai_partial(request, msg=str(e), msg_err=True)

    # ---------------- Hôm nay (trang đầu) ----------------
    def todo_list(totals: dict) -> list[dict]:
        """Mục "Cần bạn xử lý" (trang Hôm nay) — cũng là trạng thái Hệ thống trên thanh dưới đáy."""
        from .. import browsers
        from ..cookies import cookie_status
        from .. import ai
        need_key = not ai.ready()
        # "Cần bạn xử lý": gom mọi việc người dùng phải làm vào 1 chỗ
        todo = []
        from .. import captcha as _cap
        if not worker.captcha and _cap.seen():     # thấy captcha trong cửa sổ douyin.com, dytool chưa tự phát hiện
            todo.append({"kind": "dy", "n": None, "captcha": True, "captcha_since": time.time(),
                         "title": "Douyin đang hiện captcha trong cửa sổ douyin.com",
                         "sub": "Giải trong cửa sổ đó — câu hỏi đã dịch ở dưới."})
        if worker.captcha:      # Douyin đòi xác minh: đứng đầu — tìm kiếm của mọi kênh đang ngừng
            todo.append({"kind": "dy", "n": None, "captcha": True, "captcha_since": worker.captcha["since"], "title": "Douyin cần bạn xác minh (captcha)",
                         "sub": f"Từ {vn_fmt(worker.captcha['since'], '%H:%M')} — tìm video của mọi kênh đang tạm ngừng. "
                                "Giải captcha trong cửa sổ douyin.com, xong thì dytool tự quét tiếp."})
        missing = store.q("SELECT v.id, v.page_id, v.error, p.platform FROM videos v JOIN pages p ON p.id=v.page_id "
                          "WHERE v.status='uploaded' AND v.error LIKE 'Không thấy bài trên %' "
                          "AND v.uploaded_at>? ORDER BY v.uploaded_at DESC", (time.time() - 14 * 86400,))
        if missing:
            m0 = missing[0]
            todo.append({"kind": "err", "n": len(missing), "title": "Bài không thấy trên nền tảng sau giờ đăng",
                         "sub": m0["error"].split(" — ")[0].split(": ", 1)[-1][:200], "btn": "Xem",
                         "href": f"/reup?v={m0['page_id']}:{m0['id']}"})
        if totals.get("failed"):
            todo.append({"kind": "err", "n": totals["failed"], "title": "Video lỗi", "sub": "Xem lý do rồi bấm Thử lại",
                         "href": "/queue?status=failed", "btn": "Xem video lỗi"})
        relog = [a for a in store.q("SELECT * FROM accounts ORDER BY id")
                 if a["status"] != "da_dang_nhap" or browsers.had_old_profile(store.account_dir(data, a["id"]))]
        # video đã bấm Đăng ngay / Đặt lịch nhưng tài khoản chưa gắn hồ sơ trình duyệt: worker bỏ qua (chờ) -> không
        # được kẹt im lặng
        stuck = [r for r in store.q("SELECT v.id, v.page_id, p.account_id, a.name FROM videos v JOIN pages p ON "
                                    "p.id=v.page_id JOIN accounts a ON a.id=p.account_id WHERE v.status IN "
                                    "('publish_now','schedule_pending')")
                 if browsers.missing_profile(store.account_dir(data, r["account_id"]))]
        if stuck:
            names = sorted({r["name"] for r in stuck})
            todo.append({"kind": "acc", "n": len(stuck), "title": "Video chờ đăng nhưng tài khoản chưa đăng nhập",
                         "sub": "Đăng nhập " + ", ".join(names[:3]) + " để gửi video lên nền tảng",
                         "href": "/accounts", "btn": "Đăng nhập"})
        if relog:
            todo.append({"kind": "acc", "n": len(relog), "title": "Tài khoản cần đăng nhập",
                         "sub": ", ".join(a["name"] for a in relog[:3]), "href": "/accounts", "btn": "Đăng nhập"})
        dy = cookie_status(cfg["douyin"].get("cookie", ""))
        if not dy["logged_in"] or (dy["days_left"] is not None and dy["days_left"] < 7):
            todo.append({"kind": "dy", "n": None, "title": "Đăng nhập Douyin" if not dy["logged_in"] else "Douyin sắp hết hạn",
                         "sub": "Cần để tìm và tải video" if not dy["logged_in"] else f"Còn {dy['days_left']} ngày",
                         "href": "/accounts#douyin", "btn": "Đăng nhập Douyin"})
        dub_wait = store.one("SELECT COUNT(*) n FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.status='downloaded' "
                             "AND p.enabled=1 AND p.settings LIKE '%\"dub_enabled\": true%'")["n"]
        vs = health().get("vs")
        if dub_wait and vs == "missing":
            from .. import voice_model
            dl = voice_model.state()
            busy = dl.get("phase") in ("downloading", "verifying")
            todo.append({"kind": "vs", "n": dub_wait, "title": "Chờ model giọng nói",
                         "sub": (f"Đang tải model lồng tiếng: {dl.get('done', 0) / 1e9:.1f} / {dl.get('total', 0) / 1e9:.1f} GB"
                                 if busy else f"Tải lỗi: {dl.get('error')}" if dl.get("phase") == "error"
                                 else "Video cần lồng tiếng — tải model giọng nói (3,3 GB, 1 lần)"),
                         **({} if busy else {"action": "/services/voice-model", "btn": "Tải model"})})
        elif dub_wait and vs == "off" and not (app.state.worker and app.state.worker.running):
            todo.append({"kind": "vs", "n": dub_wait, "title": "Chờ lồng tiếng", "sub": "Video cần lồng tiếng — máy chủ giọng nói đang tắt",
                         "action": "/services/voicestudio", "btn": "Bật giọng nói"})
        if need_key:
            todo.append({"kind": "key", "n": None, "title": "Chưa cài AI", "sub": "Cài và đăng nhập Claude / Codex / Antigravity CLI để dịch, lồng tiếng",
                         "href": "/accounts#ai", "btn": "Cài AI"})
        # chưa dùng Reup (khu tắt / chưa có kênh): chỉ còn việc của tài khoản, không nhắc Douyin, AI, model giọng nói
        return todo if uses_reup() else [t for t in todo if t["kind"] == "acc" or t.get("captcha")]

    _sys_cache: dict = {"at": 0.0, "v": None}

    def sys_ctx() -> dict:
        """Trạng thái hệ thống cho thanh Chạy tự động giữa thanh trên + mục Hệ thống trong hộp Chạy tự động (người dùng
        2026-12-07: "bỏ cái trạng thái hệ thống, tất cả báo vào thanh trạng thái ở giữa" — ô Trạng thái góc phải đã bỏ).
        Thanh hỏi 3 s / lần trên mọi trang -> nhớ 4 s (todo_list có vài truy vấn + xem thư mục tài khoản)."""
        now = time.time()
        if _sys_cache["v"] is not None and now - _sys_cache["at"] < 4:
            return _sys_cache["v"]
        from .. import updates
        from ..cookies import cookie_status
        douyin = cookie_status(cfg["douyin"].get("cookie", ""))
        todo = todo_list(store.counts())
        h = health()
        dy_in = _alive("douyin")
        soon = douyin["logged_in"] and douyin["days_left"] is not None and douyin["days_left"] < 7
        n_upd = updates.pending()
        cap = next((t for t in todo if t.get("captcha")), None)
        if worker.captcha or cap:
            lvl, summ, href = "err", "Douyin cần xác minh", "/reup#can-xu-ly"
        elif uses_reup() and not dy_in and not douyin["logged_in"]:
            lvl, summ, href = "err", "Douyin " + ("hết hạn" if douyin["expired"] else "chưa đăng nhập"), "/accounts#douyin"
        elif todo:
            lvl, summ, href = "warn", f"{len(todo)} việc cần xử lý", "/reup#can-xu-ly" if _areas.on("reup") else "/accounts"
        elif uses_reup() and soon:
            lvl, summ, href = "warn", f"Douyin còn {douyin['days_left']} ngày", "/accounts#douyin"
        else:
            lvl, summ, href = "ok", "Ổn định", ""
        v = {"health": h, "todo": todo, "douyin": douyin, "dy_logging_in": dy_in, "n_updates": n_upd,
             "sys": {"lvl": lvl, "sum": summ, "href": href, "n_upd": n_upd}}
        _sys_cache.update(at=now, v=v)
        return v

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request, v: str = ""):
        """Màn trang chủ dytool. Link cũ /?v=<kênh>:<video>, /?msg= là của trang Hôm nay -> /reup."""
        if v or request.query_params.get("msg"):
            return RedirectResponse("/reup?" + request.url.query, 303)
        return render(request, "home.html", made_nav=_made_nav() if _areas.on("make") else {})

    @app.get("/reup", response_class=HTMLResponse)
    def today(request: Request, msg: str = ""):
        from . import plan
        totals = store.counts()
        todo = todo_list(totals)
        # mục "Chờ duyệt" của trang này (thay trang Hộp duyệt cũ — không lặp lại thành 1 thẻ "Cần bạn xử lý"):
        # video chờ duyệt + nhóm riêng video đã duyệt nhưng chưa gửi lên nền tảng (đổi giờ / giữ lại / bỏ được)
        rq_all = review_list()
        rq = review_list(only_review=True)      # cùng danh sách với duyệt lần lượt ("2 / 5")
        rq_auto = [r for r in rq_all if r["status"] != "review"]
        logs = store.q("SELECT * FROM logs ORDER BY id DESC LIMIT 6")
        # video đã tải, chờ edit (kênh bật + nhiều like trước), có nút Edit ngay; edit_by = số video chờ edit mỗi kênh
        edit_q = store.q("SELECT v.*, p.name page_name, p.platform FROM videos v JOIN pages p ON p.id=v.page_id "
                         "WHERE v.status='downloaded' ORDER BY p.enabled DESC, v.likes DESC LIMIT 60")
        edit_by = store.q("SELECT v.page_id, p.name, p.platform, COUNT(*) n FROM videos v JOIN pages p ON p.id=v.page_id "
                          "WHERE v.status='downloaded' GROUP BY v.page_id ORDER BY p.enabled DESC, n DESC")
        return render(request, "today.html", totals=totals, todo=todo, today=plan.today_items(store), edit_q=edit_q,
                      edit_by=edit_by,
                      chans=plan.channel_today(store, store.page_settings), logs=logs, rq=rq, rq_auto=rq_auto, msg=msg,
                      colors=plan.colors(store), today_label=vn_fmt(time.time(), "%d/%m"))

    @app.get("/partials/rev")
    def data_rev():
        """Phiên bản dữ liệu cho cập nhật trực tiếp (base.html hỏi 3 s / lần; đổi thì vẽ lại trang đang mở)."""
        return PlainTextResponse(data_stamp(), headers={"Cache-Control": "no-store"})

    @app.get("/partials/runcard", response_class=HTMLResponse)
    def runcard(request: Request):
        """Thanh trạng thái dưới đáy (_statusbar.html) + thông báo mới (header X-Dy-Notices, base.html __dyNotice)."""
        r = render(request, "_statusbar.html")
        n = request.headers.get("x-note-since", "")
        if n.isdigit() and len(n) < 16 and (h := notices.header(int(n))):
            r.headers["X-Dy-Notices"] = h
        return r

    @app.post("/worker/last/dismiss", response_class=HTMLResponse)
    def worker_last_dismiss(request: Request, id: int = 0):
        """Nút × trên dòng báo lỗi của thanh Chạy tự động."""
        from .. import progress
        progress.dismiss(id)
        return runcard(request)

    @app.post("/worker/cancel", response_class=HTMLResponse)
    def worker_cancel(request: Request, where: str = ""):
        """Nút Dừng: dừng việc đang làm + tạm dừng chạy tự động (không thì vòng sau nhặt lại đúng video đó)."""
        from .. import progress
        t = progress.snapshot()
        res = progress.cancel()
        if res == "late":
            return PlainTextResponse("Đang bấm đăng / lên lịch trên nền tảng — không dừng giữa chừng được (dừng thì "
                                     "không biết bài đã lên chưa). Chờ vài giây cho xong rồi tạm dừng chạy tự động.", 400)
        if res == "ok":
            worker.clear_manual()           # các video bấm "Edit ngay" còn chờ cũng thôi
            if worker.running:
                worker.stop()
            store.log(f"Bấm Dừng: {t['title']}{' · ' + t['page'] if t.get('page') else ''} — chạy tự động đã tạm dừng, "
                      "bật lại thì việc này làm lại từ đầu")
        if where:
            return progress_partial(request, "" if where == "pop" else where)
        return runcard(request)

    @app.post("/worker/toggle", response_class=HTMLResponse)
    def worker_toggle(request: Request, where: str = ""):
        if worker.running:
            worker.stop()               # worker.stop / start tự ghi nhật ký
        elif not _areas.on("reup"):
            return PlainTextResponse("Chạy tự động là của Reup, mục này đang ẩn. Hiện lại ở Cài đặt › Chung › Chức năng.", 400)
        else:
            worker.start()
            if not worker.running:      # bật không được (dytool khác đang chạy…) — worker.start đã ghi lý do
                return PlainTextResponse("Không bật được chạy tự động: đang có 1 dytool khác chạy trên máy này. "
                                         "Đóng bản kia rồi bật lại.", 400)
        if where:
            return progress_partial(request, "" if where == "pop" else where)
        return runcard(request)

    # ---------------- Hộp Tìm: tìm / lệnh nhanh ----------------
    @app.post("/settings/area", response_class=HTMLResponse)
    async def area_set(request: Request):
        """Ẩn / hiện Reup, Create trên menu + Trang chủ (Cài đặt › Chung). Ẩn Reup = dừng luôn chạy tự động."""
        form = await request.form()
        key, on = str(form.get("key", "")), form.get("on") == "1"
        if key not in _areas.NAMES:
            return PlainTextResponse("Không có mục này", 400)
        _areas.set_on(key, on)
        _sys_cache["v"] = None
        if key == "reup" and not on and worker.running:
            worker.stop()
        store.log(f"{'Hiện' if on else 'Ẩn'} {_areas.NAMES[key]} trên menu")
        return tpl.TemplateResponse(request, "_areas.html", {})

    @app.get("/partials/palette", response_class=HTMLResponse)
    def palette(request: Request, q: str = ""):
        from . import plan
        from ..store import fold
        ql = fold(q.strip())
        on = _areas.load()
        hub = [("Trang chủ", "/", "Trang"), ("Edit · dựng video", "/edit", "Trang"), ("Đọc văn bản thành giọng", "/voicestudio?tab=speak", "Lệnh"),
               ("Lồng tiếng 1 file video", "/voicestudio?tab=dubfile", "Lệnh"), ("Giọng → chữ, phụ đề", "/voicestudio?tab=stt", "Lệnh"),
               ("API giọng nói cho app khác", "/voicestudio?tab=api", "Lệnh"),
               ("Đổi giọng", "/voicestudio?tab=convert", "Lệnh"), ("Sách nói", "/voicestudio?tab=book", "Lệnh"),
               ("Giọng nói", "/voicestudio", "Trang")]
        reup = [("Tổng quan Reup", "/reup", "Trang"), ("Duyệt video", "/reup#cho-duyet", "Trang"), ("Lịch đăng", "/calendar", "Trang"),
                ("Video", "/queue", "Trang"), ("Kênh", "/channels", "Trang"), ("Video lỗi", "/queue?status=failed", "Trang"),
                ("Đăng nhập Douyin", "/accounts#douyin", "Lệnh")]
        create = [("Tạo video · Create", "/made", "Trang"), ("Thư viện Create", "/made/library", "Trang"),
                  ("Tạo video toán", "/made/new?f=seq", "Lệnh"), ("Giải toán hoạt họa", "/made/algebra", "Lệnh"),
                  ("Biểu đồ số liệu", "/made/data?k=bar", "Lệnh"), ("Xếp hạng số liệu", "/made/data?k=rank", "Lệnh"),
                  ("Ý tưởng đã lưu", "/made/ideas", "Trang"), ("Bộ nhận diện Create", "/made/settings", "Trang")]
        both = [("Tài khoản", "/accounts", "Trang"), ("Trình duyệt · hồ sơ", "/browsers", "Trang"),
                ("Proxy", "/browsers/proxies", "Trang"), ("Cài đặt", "/settings", "Trang"),
                ("Hướng dẫn sử dụng", "/guide", "Trang"), ("Bắt đầu · thiết lập lần đầu", "/guide#bat-dau", "Trang"),
                ("Thêm tài khoản / kênh", "/accounts", "Lệnh"), ("Cài / đăng nhập AI (Claude, Codex, Antigravity)", "/accounts#ai", "Lệnh"),
                ("Cập nhật dytool, douyinDownloader, trình duyệt…", "/settings?upd=1", "Lệnh")]
        cmds = hub + (reup if on["reup"] else []) + (create if on["make"] else []) + both
        items = [{"label": l, "href": h, "kind": k} for l, h, k in cmds if not ql or ql in fold(l)]
        for p in plan.nav_pages(store) if on["reup"] else []:
            if not ql or ql in fold(p["name"]):
                items.append({"label": p["name"], "href": f"/pages/{p['id']}", "kind": "Kênh", "color": p["color"]})
        if len(ql) >= 2 and on["make"]:
            for it in request.app.state.made.items():
                lab = f"{(it.get('idea') or {}).get('title') or it.get('name') or 'Video'} · {it.get('summary') or ''}"
                if ql in fold(lab + " " + (it.get("caption") or "")):
                    items.append({"label": lab[:80], "href": f"/made/p/{it['id']}", "kind": "Video tự tạo"})
        if len(ql) >= 2 and on["reup"]:
            c, a = search_cond(q)
            for v in store.q("SELECT v.id, v.page_id, v.desc, v.desc_vi, v.caption, v.status, p.name page_name, p.platform "
                             "FROM videos v JOIN pages p ON p.id=v.page_id WHERE " + c +
                             " ORDER BY v.updated_at DESC LIMIT 8", tuple(a)):
                href = (f"/reup?v={v['page_id']}:{v['id']}" if v["status"] in ("review",) + QUEUED
                        else f"/queue?q={v['id']}")
                items.append({"label": (v["caption"] or v["desc_vi"] or v["desc"] or v["id"])[:80], "href": href,
                              "kind": status_vi(v["status"], v["platform"]), "sub": v["page_name"]})
        return render(request, "_palette.html", items=items[:20], q=q)

    @app.get("/partials/services", response_class=HTMLResponse)
    def services_partial(request: Request, part: str = ""):
        from .. import progress, updates
        from ..cookies import cookie_status
        if part == "bar":           # ô Trạng thái của bố cục Cũ (bố cục Mới: mục Hệ thống trong hộp Chạy tự động)
            sc = sys_ctx()
            return render(request, "_services.html", part="bar", oob=True, sysst=sc["sys"], task=progress.snapshot(),
                          **{k: sc[k] for k in ("health", "todo", "douyin", "dy_logging_in", "n_updates")})
        return render(request, "_services.html", health=health(), todo=[], task=progress.snapshot(),
                      n_updates=updates.pending(), douyin=cookie_status(cfg["douyin"].get("cookie", "")),
                      dy_logging_in=_alive("douyin"), part="")

    # ---------------- Cập nhật: dytool + backend tải + nhân trình duyệt + FFmpeg + AI CLI… (updates.py) ----------
    def _upd_ctx(msg: str = "") -> dict:
        from .. import updates
        from ..instance import IS_BETA
        updates.check_soon()
        rows = updates.status()
        return {"rows": rows, "msg": msg, "checked_at": updates.checked_at(), "check_error": updates.check_error(),
                "last": updates.last_result(), "beta": IS_BETA, "all_busy": updates.busy(),
                "n_new": sum(1 for r in rows if r["has_update"] and r["can"]),
                "busy": not updates.checked_at() or updates.busy()
                or any(r["job"] and r["job"]["state"] in ("downloading", "installing") for r in rows)}

    @app.get("/updates")
    def updates_page():
        return RedirectResponse("/settings?upd=1", 303)      # trang riêng đã thành hộp nổi ở Cài đặt

    @app.get("/partials/updates", response_class=HTMLResponse)
    def updates_partial(request: Request, msg: str = ""):
        return render(request, "_updates.html", **_upd_ctx(msg))

    @app.post("/updates/check", response_class=HTMLResponse)
    def updates_check(request: Request):
        from .. import updates
        updates.check(force=True)
        return updates_partial(request)

    @app.post("/updates/all", response_class=HTMLResponse)
    def updates_all(request: Request):
        from .. import updates
        why = updates.start_all(app.state.worker)
        store.log(f"Chưa cập nhật: {why}" if why else "Đang cập nhật mọi thành phần có bản mới…",
                  "warn" if why else "info")
        return updates_partial(request, msg=why or "")

    @app.post("/updates/{name}", response_class=HTMLResponse)
    def updates_start(request: Request, name: str):
        from .. import updates
        if name == "libs":
            reinstall_libs()
            return updates_partial(request, msg="Đã mở cửa sổ cài lại thư viện")
        why = updates.start(name, app.state.worker)
        label = updates.PARTS.get(name, {}).get("name", name)
        if why:
            store.log(f"Chưa cập nhật {label}: {why}", "warn")
        else:
            store.log(f"Đang cập nhật {label}…")
        return updates_partial(request, msg=f"{label}: {why}" if why else "")

    @app.get("/partials/log", response_class=HTMLResponse)
    def log_partial(request: Request, page: int = 0, bad: int = 0):
        """Nhật ký (khung Hoạt động › Nhật ký), 150 dòng mới nhất, gom theo ngày. ?page=<id> = 1 kênh, ?bad=1 = chỉ lỗi + cảnh báo."""
        from itertools import groupby
        from . import plan
        where = " AND ".join(["1"] + (["page_id=?"] if page else []) + (["level IN ('error','warn')"] if bad else []))
        chs = {p["id"]: p for p in plan.nav_pages(store)}
        logs = []
        for r in store.q(f"SELECT * FROM logs WHERE {where} ORDER BY id DESC LIMIT 150", (page,) if page else ()):
            c = chs.get(r["page_id"])
            msg = r["msg"].removeprefix(f"[{c['name']}] ") if c else r["msg"]      # tên kênh hiện riêng, không lặp trong câu
            logs.append({"ts": r["ts"], "level": r["level"], "msg": msg, "ch": c["name"] if c and not page else "", "color": c["color"] if c else ""})
        today, yest = vn_fmt(time.time(), "%d/%m/%Y"), vn_fmt(time.time() - 86400, "%d/%m/%Y")
        days = [({today: "Hôm nay", yest: "Hôm qua"}.get(d, d), list(g)) for d, g in groupby(logs, lambda l: vn_fmt(l["ts"], "%d/%m/%Y"))]
        return render(request, "_log.html", days=days, bad=bool(bad))

    @app.get("/partials/progress", response_class=HTMLResponse)
    def progress_partial(request: Request, only: str = ""):
        """only = khoá 1 app: ô chi tiết trên thanh trạng thái. Khung Hoạt động › Đang chạy: từng app đang làm gì + việc Reup sẽ làm tiếp (tắt Chạy tự động vẫn liệt kê)."""
        from . import plan
        sc = sys_ctx()
        n = lambda q: store.one(q)["n"]
        more = {"n_on": n("SELECT COUNT(*) n FROM pages WHERE enabled=1"), "n_review": n("SELECT COUNT(*) n FROM videos WHERE status='review'")}
        return render(request, "_sb_pop.html" if only else "_progress.html", only=only, **more, colors={p["name"]: p["color"] for p in plan.nav_pages(store)},
                      upcoming=worker.upcoming(limit=4 if only else 8), backlog=worker.backlog(), now=time.time(), sysst=sc["sys"],
                      **{k: sc[k] for k in ("health", "todo", "douyin", "dy_logging_in", "n_updates")})

    @app.post("/worker/{action}")
    def worker_ctl(action: str):
        worker.start() if action == "start" and _areas.on("reup") else worker.stop()
        return RedirectResponse("/reup", 303)

    @app.post("/settings/open-folder")
    def open_folder(which: str = Form("data")):
        """Mở thư mục dữ liệu / thư mục cài đặt trong File Explorer (chỉ 2 thư mục cố định này)."""
        import os
        folder = data if which == "data" else ROOT
        if hasattr(os, "startfile"):
            os.startfile(str(folder))
        return RedirectResponse("/settings#thong-tin", 303)

    # ---- Douyin đòi xác minh (captcha): người dùng tự giải trong cửa sổ douyin.com (dytool không tự giải) ----
    def _pane_open(request: Request, demo: int = 0):
        """Bố cục Mới: mở Douyin ở tab trình duyệt khung bên phải (base.html nghe sự kiện dy-captcha-pane). None = không được."""
        from .. import browsers as _b
        if request.cookies.get("dy-layout") == "classic" or not _b.engine_installed():
            return None
        c = _b.get_choice(data) or {}
        if not c.get("profile_id"):
            return None
        ev = {"dy-captcha-pane": {"pid": c["profile_id"], "name": c.get("profile_name") or "Douyin",
                                  "url": worker.CAPTCHA_URL, "demo": demo}}
        return HTMLResponse('<span class="small muted">Đã mở Douyin ở khung bên phải — giải captcha ở đó</span>',
                            headers={"HX-Trigger": json.dumps(ev)})

    @app.post("/douyin/captcha/open")
    def captcha_open(request: Request):
        """Mở lại douyin.com (trang tìm kiếm — captcha hiện ở đó) trong hồ sơ trình duyệt Douyin."""
        r = _pane_open(request)
        if r is not None:
            return r
        err = worker.open_captcha_window()
        if err:
            return PlainTextResponse(err, 400)
        _open_float()               # app desktop: hướng dẫn + câu hỏi đã dịch nổi cạnh cửa sổ douyin.com
        return HTMLResponse('<span class="small muted">Đã mở cửa sổ douyin.com — giải captcha ở đó</span>')

    def _captcha_on() -> bool:
        """Đang có captcha cần giải: dytool tự phát hiện lúc quét, hoặc đang thấy trong cửa sổ douyin.com."""
        from .. import captcha
        return worker.captcha is not None or captcha.seen()

    def _open_float(demo: bool = False) -> bool:
        """Cửa sổ nổi Xác minh Douyin (desktop.py gán app.state.open_float). Trình duyệt thường / chưa bị captcha -> False.
        demo: xem thử với câu hỏi mẫu (Tài khoản › Douyin), không cần đang bị captcha."""
        if not app.state.open_float or not (demo or _captcha_on()):
            return False
        try:
            app.state.open_float("/captcha/float?demo=1" if demo else "/captcha/float")
            return True
        except Exception as e:
            print("Không mở được cửa sổ nổi captcha:", e, flush=True)
            return False

    @app.post("/captcha/float")
    def captcha_float_open():
        """Nút Hướng dẫn / tự mở khi bị captcha: 204 = đã mở cửa sổ nổi; 404 = trang tự hiện hộp hướng dẫn."""
        return Response(status_code=204) if _open_float() else Response(status_code=404)

    @app.get("/captcha/pane-state")
    def captcha_pane_state(request: Request):
        """Trang bố cục Mới hỏi 4 s / lần (cửa sổ đang hiện): đánh dấu app đang mở để captcha mở trong khung; trả có
        captcha không + hồ sơ Douyin để tự mở tab."""
        from .. import browsers as _b
        if request.cookies.get("dy-layout") != "classic":
            app.state.embed_at = time.time()
        c = _b.get_choice(data) or {}
        on = _captcha_on() and bool(c.get("profile_id"))
        return JSONResponse({"active": on, "since": (worker.captcha or {}).get("since") or 0,
                             "pid": c.get("profile_id") if on else "", "name": c.get("profile_name") or "Douyin",
                             "url": worker.CAPTCHA_URL}, headers={"Cache-Control": "no-store"})

    @app.get("/captcha/bar", response_class=HTMLResponse)
    def captcha_bar(request: Request, pid: str = "", demo: int = 0):
        """Thanh bản dịch trên đầu tab trình duyệt (chỉ tab của hồ sơ Douyin). Rỗng = không có captcha.
        demo: câu hỏi mẫu (Tài khoản › Douyin › Xem thử), không cần đang bị captcha."""
        from .. import browsers as _b, captcha
        c = _b.get_choice(data) or {}
        if not pid or pid != c.get("profile_id"):
            return HTMLResponse("")
        if demo:
            q, ask, vi = _DEMO_Q[(demo - 1) % len(_DEMO_Q)]
            kind, steps = captcha.kind_of([q, ask])
            snap = {"err": None, "tabs": [{"tab": "猫咪", "q": q, "q_vi": vi, "by": "ai", "ask": ask, "ask_vi": "",
                                           "kind": kind, "steps": steps}]}
            return render(request, "_captcha_bar.html", snap=snap, demo=demo, n_demo=len(_DEMO_Q))
        if not _captcha_on():
            return HTMLResponse("")
        captcha.ensure_watch(data, lambda: worker.captcha is not None or captcha.douyin_window_open(data))
        return render(request, "_captcha_bar.html", snap=captcha.snapshot(), demo=0, n_demo=0)

    @app.post("/captcha/float/demo")
    def captcha_float_demo(request: Request):
        """Tài khoản › Douyin › Hướng dẫn captcha: câu hỏi mẫu (không cần đang bị captcha, không gọi Douyin). Bố cục Mới =
        tab Douyin ở khung bên phải kèm thanh dịch mẫu; còn lại = cửa sổ nổi."""
        r = _pane_open(request, demo=1)
        if r is not None:
            return r
        if _open_float(demo=True):
            return HTMLResponse('<span class="small muted">Đã mở cửa sổ xem thử ở mép phải màn hình</span>')
        return PlainTextResponse("Cửa sổ nổi chỉ có trong app desktop dytool (đang mở bằng trình duyệt thường)", 400)

    # câu hỏi mẫu cho chế độ xem thử (?demo=1..n): mỗi dạng 1 câu, nhận dạng bằng đúng captcha.kind_of
    _DEMO_Q = [("世界著名景点", "请选择所有符合上文描述的图片，并拖拽到下方", "Địa danh nổi tiếng thế giới"),
               ("拖动滑块，使图片角度为正", "", "Kéo thanh trượt để ảnh đứng thẳng"),
               ("按住左边按钮拖动完成上方拼图", "", "Giữ nút bên trái, kéo để hoàn thành ghép hình ở trên"),
               ("请依次点击「春」「天」「来」", "", "Hãy bấm lần lượt 「春」「天」「来」"),
               ("发送短信验证码", "", "Gửi mã xác minh qua tin nhắn")]

    @app.get("/captcha/float", response_class=HTMLResponse)
    def captcha_float_page(request: Request, demo: int = 0):
        from .. import captcha
        snap, names = None, []
        if demo:
            for q, ask, vi in _DEMO_Q:
                names.append(captcha.kind_of([q, ask])[0])
            q, ask, vi = _DEMO_Q[(demo - 1) % len(_DEMO_Q)]
            kind, steps = captcha.kind_of([q, ask])
            snap = {"err": None, "tabs": [{"tab": "猫咪", "q": q, "q_vi": vi, "by": "ai", "ask": ask,
                                           "ask_vi": "", "kind": kind, "steps": steps}]}
        return render(request, "captcha_float.html", demo=bool(demo), snap=snap, demo_kinds=names)

    @app.get("/captcha/float/state")
    def captcha_float_state():
        return JSONResponse({"active": _captcha_on()})

    @app.post("/captcha/float/close")
    def captcha_float_close():
        if app.state.close_float:
            app.state.close_float()
        return Response(status_code=204)

    @app.get("/partials/captcha", response_class=HTMLResponse)
    def captcha_partial(request: Request):
        """Câu hỏi captcha đang hiện trong cửa sổ douyin.com + bản dịch tiếng Việt (luồng nền captcha.py đọc 3 s / lần —
        ở đây chỉ lấy kết quả có sẵn, không chờ trình duyệt)."""
        from .. import captcha
        if not _captcha_on():
            return HTMLResponse("")
        captcha.ensure_watch(data, lambda: worker.captcha is not None or captcha.douyin_window_open(data))
        return render(request, "_captcha_q.html", snap=captcha.snapshot())

    @app.post("/douyin/captcha/check")
    def captcha_check():
        """Nút "Đã giải xong": tìm thử 1 lần ngay. Hết chặn -> quét tiếp; còn -> báo giải lại."""
        if worker.check_captcha(force=True):
            return HTMLResponse('<span class="small" style="color:var(--ok-text)">Đã hết đòi xác minh — dytool quét tiếp</span>')
        return PlainTextResponse("Douyin vẫn đòi xác minh — giải captcha trong cửa sổ douyin.com rồi bấm lại "
                                 "(nếu cửa sổ đã đóng, bấm Mở cửa sổ Douyin)", 400)

    @app.post("/services/douyin-login")
    def douyin_login(request: Request):
        """Mở hồ sơ trình duyệt dành cho Douyin để đăng nhập douyin.com, lưu cookie vào config."""
        if not _auto_profile(data, "dytool · Douyin", "Đăng nhập Douyin"):
            return RedirectResponse("/accounts#douyin", 303)
        p = procs.get("douyin")
        if not p or p.poll() is not None:
            from .. import loginstate
            loginstate.write(data / "douyin_login.json", loginstate.DOUYIN_STEPS, "Mở trình duyệt")
            emb = _embed_login(data)
            log = open(data / "douyin_login.log", "w")
            procs["douyin"] = p = subprocess.Popen([sys.executable, "-m", "dytool.cli", "-c", str(ROOT / config_path),
                                                    "douyin-login"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            store.log("Mở trình duyệt đăng nhập Douyin — đăng nhập xong cookie sẽ tự lưu vào config.yaml")

            def report():   # báo kết quả lên khung Trạng thái (trước đây lỗi chỉ nằm trong douyin_login.log)
                p.wait()
                log.close()
                _unhold(emb)
                lines = [l for l in (data / "douyin_login.log").read_text("utf-8", "replace").splitlines() if l.strip()]
                if p.returncode == 0:
                    # nạp cookie mới vào cấu hình đang chạy (DouyinClient giữ chính dict cfg["douyin"]),
                    # trước đây phải khởi động lại tool mới dùng được cookie vừa đăng nhập
                    cfg["douyin"]["cookie"] = config.load(ROOT / config_path)["douyin"].get("cookie", "")
                    store.log("Đăng nhập Douyin xong, đã lưu cookie")
                else:
                    err = lines[-1][:200] if lines else f"mã {p.returncode}"
                    loginstate.fail(data / "douyin_login.json", err)
                    store.log(f"Đăng nhập Douyin lỗi: {err} (chi tiết: data/douyin_login.log)", "error")
                _note_login("Douyin", data / "douyin_login.json")
            import threading
            threading.Thread(target=report, daemon=True).start()
        # bấm từ trang Cài đặt -> quay lại mục Douyin (có thanh tiến trình đăng nhập ở đó); nơi khác -> Tổng quan
        ref = request.headers.get("referer") or ""
        back = "/accounts#douyin" if ("/accounts" in ref or "/settings" in ref) else "/reup"
        return _pane_cookie(RedirectResponse(back, 303), locals().get("emb"))

    def _alive(key: str) -> bool:
        p = procs.get(key)
        return bool(p and p.poll() is None)

    announced: dict[str, tuple] = {}     # bước đăng nhập đã đọc cho trình đọc màn hình, theo file trạng thái

    def _login_view(request: Request, title: str, path: Path, alive: bool, url: str, acc_dir: Path | None = None):
        from .. import loginstate
        lg = loginstate.view(path, alive)   # không có lần đăng nhập nào gần đây -> trả rỗng, khung tự ẩn (CSS :empty)
        if not lg:
            # 286 = htmx dừng hỏi lại (trước: mỗi tài khoản + Douyin hỏi mỗi giây mãi mãi). Bấm Đăng nhập -> trang
            # tải lại -> khung bắt đầu theo dõi lại
            return HTMLResponse("", status_code=286)
        # chỉ gửi câu đọc to (#sr-live) khi bước / trạng thái đổi — khung tự làm mới mỗi giây vì đồng hồ đếm ngược
        key = (lg["step"], lg["state"])
        say = None
        if announced.get(str(path)) != key:
            announced[str(path)] = key
            say = {"running": f"{title}: {lg['step']}", "done": f"{title}: xong. {lg['msg']}",
                   "error": f"{title} dừng ở bước {lg['step']}: {lg['msg']}"}[lg["state"]]
        # hồ sơ đăng nhập đang chạy ẩn cho khung trình duyệt (người dùng 2026-12-12: "bấm đăng nhập ElevenLabs mãi không
        # hiện cửa sổ" — khung không tự mở thì không có cách nào thấy trang) -> nút "Mở cửa sổ đăng nhập"
        view = None
        if acc_dir is not None and alive and lg.get("state") == "running":
            c = _embed_login(acc_dir, launch=False)
            if c:
                view = {"pid": c["profile_id"], "name": c.get("profile_name") or title}
        return render(request, "_login.html", title=title, lg=lg, dismiss_url=url + "/dismiss", say=say, view=view)

    def _dismiss(path: Path, alive: bool):
        if not alive:               # chỉ ẩn khi cửa sổ đăng nhập không còn chạy
            path.unlink(missing_ok=True)
        return HTMLResponse("")

    @app.get("/partials/login/douyin", response_class=HTMLResponse)
    def douyin_login_partial(request: Request):
        return _login_view(request, "Đăng nhập Douyin", data / "douyin_login.json", _alive("douyin"),
                           "/partials/login/douyin", data)

    @app.post("/partials/login/douyin/dismiss", response_class=HTMLResponse)
    def douyin_login_dismiss():
        return _dismiss(data / "douyin_login.json", _alive("douyin"))

    # ---- Đăng nhập ElevenLabs -> tool tự tạo + lưu API key (eleven.browser_login, tiến trình riêng) — lấy lại 2026-12-05
    @app.post("/voicestudio/el/login")
    def eleven_login(request: Request):
        """Mở cửa sổ ElevenLabs (hồ sơ trình duyệt riêng data/elevenlabs) — người dùng tự đăng nhập, tool tự tạo +
        lưu API key. Trang tải lại -> khung tiến trình (đã dừng hỏi khi rỗng) bắt đầu theo dõi."""
        from .. import loginstate
        if not _auto_profile(data / "elevenlabs", "dytool · ElevenLabs", "Đăng nhập ElevenLabs", english=True):
            return PlainTextResponse("Không tạo được hồ sơ trình duyệt — xem Nhật ký", 400)
        st = data / "elevenlabs_login.json"
        p = procs.get("elevenlabs")
        if not p or p.poll() is not None:
            loginstate.write(st, loginstate.EL_STEPS, "Mở trình duyệt")
            log = open(data / "elevenlabs_login.log", "w", encoding="utf-8")
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            emb = _embed_login(data / "elevenlabs")
            procs["elevenlabs"] = p = subprocess.Popen(
                [sys.executable, "-m", "dytool.cli", "-c", str(ROOT / config_path), "elevenlabs-login"],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=env)
            store.log("Mở cửa sổ đăng nhập ElevenLabs — đăng nhập xong tool tự tạo và lưu API key")

            def report():
                from .. import eleven
                p.wait()
                log.close()
                _unhold(emb)
                with eleven._lock:              # key mới (có thể khác tài khoản) -> danh sách / bản nghe thử lấy lại
                    eleven._voices.clear()
                    eleven._audio.clear()
                lines = [ln for ln in (data / "elevenlabs_login.log").read_text("utf-8", "replace").splitlines()
                         if ln.strip()]
                if p.returncode == 0:
                    store.log("Đăng nhập ElevenLabs xong, đã lưu API key")
                else:
                    err = lines[-1][:200] if lines else f"mã {p.returncode}"
                    loginstate.fail(st, err)
                    store.log(f"Đăng nhập ElevenLabs lỗi: {err} (chi tiết: data/elevenlabs_login.log)", "error")
                _note_login("ElevenLabs", st)
            threading.Thread(target=report, daemon=True).start()
        else:                                   # đang đăng nhập -> bấm lại = mở lại khung trình duyệt của lần đó
            emb = _embed_login(data / "elevenlabs", launch=False)
        return _pane_cookie(HTMLResponse("", headers={"HX-Refresh": "true"}), locals().get("emb"))     # vẽ lại trang -> khung tiến trình hỏi lại từ đầu

    # ---- Model giọng đọc: OmniVoice (mặc định) / G-OmniVoice (tuỳ chọn tải, kho khoá trên Hugging Face) ----
    # người dùng 2026-12-12: "mặc định dùng OmniVoice, thêm lựa chọn tải G-OmniVoice"; đăng nhập Hugging Face "tự
    # động lấy key và chấp nhận như cách đã làm" (như ElevenLabs) -> hf_login.browser_login ở tiến trình riêng
    def _vmodel_view(request: Request, msg: str = "", err: str = ""):
        from .. import voice_model as vm
        g = vm.G.state()
        return render(request, "_voice_model_pick.html", choice=vm.choice(), g=g, g_ready=vm.G.ready(),
                      g_busy=vm.G.busy() or g.get("phase") in ("downloading", "verifying"),
                      has_token=bool(vm._TOKEN_FILE.exists() or any((h / "token").exists() for h in vm._hf_homes())
                                     or os.environ.get("HF_TOKEN")),
                      login_alive=_alive("hf"), msg=msg, err=err)

    @app.get("/partials/voice-model", response_class=HTMLResponse)
    def voice_model_partial(request: Request):
        return _vmodel_view(request)

    @app.post("/settings/voice-model", response_class=HTMLResponse)
    def voice_model_set(request: Request, model: str = Form(...)):
        from .. import services, voice_model as vm
        if model not in vm.MODELS:
            return PlainTextResponse("Lựa chọn không hợp lệ", 400)
        if not vm.MODELS[model].ready():
            return PlainTextResponse(f"Chưa tải {vm.MODELS[model].name}", 400)
        old = vm.choice()
        if model != old and _editing():
            return PlainTextResponse("Đang edit / lồng tiếng 1 video — đợi xong rồi đổi.", 400)
        vm.set_choice(model)
        msg = ""
        if model != old:
            msg = "Đã lưu — áp dụng từ lần bật giọng nói tới"
            if services.vs_state(cfg) != "off":
                msg = ("Đã lưu — đang khởi động lại máy chủ giọng nói (khoảng 1 phút)"
                       if services.restart_voicestudio(cfg) else
                       "Đã lưu — máy chủ giọng nói đặt ở máy khác: khởi động lại trên máy đó để áp dụng")
            store.log(f"Model giọng đọc: {vm.MODELS[model].name}")
        services._vs_info["at"] = 0
        return _vmodel_view(request, msg=msg)

    @app.post("/settings/voice-model/download", response_class=HTMLResponse)
    def voice_model_download(request: Request):
        from .. import voice_model as vm
        vm.G.ensure_background()
        store.log("Bắt đầu tải G-OmniVoice (~2,4 GB)")
        return _vmodel_view(request)

    @app.post("/settings/voice-model/remove", response_class=HTMLResponse)
    def voice_model_remove(request: Request):
        from .. import services, voice_model as vm
        if vm.choice() == vm.G.key:
            if _editing():
                return PlainTextResponse("Đang edit / lồng tiếng 1 video — đợi xong rồi xoá.", 400)
            vm.set_choice(vm.OMNI.key)
            if services.vs_state(cfg) != "off":
                services.restart_voicestudio(cfg)
        vm.G.remove()
        store.log("Đã xoá G-OmniVoice khỏi máy")
        return _vmodel_view(request, msg="Đã xoá G-OmniVoice — dùng OmniVoice")

    @app.post("/voicestudio/hf/login")
    def hf_login_start(request: Request):
        from .. import loginstate
        if not _auto_profile(data / "huggingface", "dytool · Hugging Face", "Đăng nhập Hugging Face", english=True):
            return PlainTextResponse("Không tạo được hồ sơ trình duyệt — xem Nhật ký", 400)
        st = data / "hf_login.json"
        with _spawn_lock:
            p = procs.get("hf")
            if not p or p.poll() is not None:
                loginstate.write(st, loginstate.HF_STEPS, "Mở trình duyệt")
                log = open(data / "hf_login.log", "w", encoding="utf-8")
                env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
                emb = _embed_login(data / "huggingface")
                procs["hf"] = p = subprocess.Popen(
                    [sys.executable, "-m", "dytool.cli", "-c", str(ROOT / config_path), "hf-login"],
                    cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=env)
                store.log("Mở cửa sổ đăng nhập Hugging Face — đăng nhập xong tool tự lấy token và đồng ý điều khoản "
                          "G-OmniVoice")

                def report():
                    from .. import voice_model as vm
                    p.wait()
                    log.close()
                    _unhold(emb)
                    lines = [ln for ln in (data / "hf_login.log").read_text("utf-8", "replace").splitlines()
                             if ln.strip()]
                    if p.returncode == 0:
                        store.log("Đăng nhập Hugging Face xong — bắt đầu tải G-OmniVoice")
                        vm.G.state_file.unlink(missing_ok=True)      # bỏ lỗi "chưa có token" cũ
                        vm.G.ensure_background()
                    else:
                        err = lines[-1][:200] if lines else f"mã {p.returncode}"
                        loginstate.fail(st, err)
                        store.log(f"Đăng nhập Hugging Face lỗi: {err} (chi tiết: data/hf_login.log)", "error")
                    _note_login("Hugging Face", st)
                threading.Thread(target=report, daemon=True).start()
            else:                               # đang đăng nhập -> bấm lại = mở lại khung trình duyệt của lần đó
                emb = _embed_login(data / "huggingface", launch=False)
        return _pane_cookie(HTMLResponse("", headers={"HX-Refresh": "true"}), locals().get("emb"))

    def agy_login_start(request: Request):
        """Tài khoản › AI › Antigravity › Đăng nhập: agy_login.browser_login ở tiến trình riêng, trang Google trong khung."""
        from .. import loginstate
        if not _auto_profile(data / "antigravity", "dytool · Antigravity", "Đăng nhập Antigravity"):
            return PlainTextResponse("Không tạo được hồ sơ trình duyệt — dùng ⋯ › Đăng nhập bằng trình duyệt thường", 400)
        st = data / "antigravity_login.json"
        with _spawn_lock:
            p = procs.get("agy")
            if not p or p.poll() is not None:
                loginstate.write(st, loginstate.AGY_STEPS, "Mở trình duyệt")
                emb = _embed_login(data / "antigravity")
                log = open(data / "antigravity_login.log", "w", encoding="utf-8")
                try:
                    procs["agy"] = p = subprocess.Popen(
                        [sys.executable, "-m", "dytool.cli", "-c", str(ROOT / config_path), "agy-login"],
                        cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                except Exception:
                    log.close()
                    _unhold(emb)
                    raise
                store.log("Mở trang đăng nhập Google cho Antigravity CLI")

                def report():
                    from .. import ai
                    p.wait()
                    log.close()
                    _unhold(emb)
                    lines = [ln for ln in (data / "antigravity_login.log").read_text("utf-8", "replace").splitlines()
                             if ln.strip()]
                    if p.returncode == 0:
                        ai.logged_in("gemini", fresh=True)
                        store.log("Đăng nhập Antigravity CLI xong")
                    else:
                        err = lines[-1][:200] if lines else f"mã {p.returncode}"
                        loginstate.fail(st, err)
                        store.log(f"Đăng nhập Antigravity CLI lỗi: {err}", "error")
                    _note_login("Antigravity", st)
                threading.Thread(target=report, daemon=True).start()
            else:                               # đang đăng nhập -> bấm lại = mở lại khung trình duyệt của lần đó
                emb = _embed_login(data / "antigravity", launch=False)
        return _pane_cookie(HTMLResponse("", headers={"HX-Refresh": "true"}), emb)

    @app.get("/partials/login/agy", response_class=HTMLResponse)
    def agy_login_partial(request: Request):
        from .. import loginstate
        path = data / "antigravity_login.json"
        r = _login_view(request, "Đăng nhập Antigravity", path, _alive("agy"), "/partials/login/agy", data / "antigravity")
        d = loginstate.read(path) or {}
        if d.get("state") == "done" and d.get("ts") not in el_done and not _alive("agy"):
            el_done.add(d.get("ts"))
            r.headers["HX-Trigger"] = "ai-refresh"          # xong -> danh sách AI vẽ lại (Đã đăng nhập)
        return r

    @app.post("/partials/login/agy/dismiss", response_class=HTMLResponse)
    def agy_login_dismiss():
        return _dismiss(data / "antigravity_login.json", _alive("agy"))

    @app.get("/partials/login/hf", response_class=HTMLResponse)
    def hf_login_partial(request: Request):
        from .. import loginstate
        path = data / "hf_login.json"
        r = _login_view(request, "Đăng nhập Hugging Face", path, _alive("hf"), "/partials/login/hf",
                        data / "huggingface")
        d = loginstate.read(path) or {}
        if d.get("state") == "done" and d.get("ts") not in el_done:
            el_done.add(d.get("ts"))
            r.headers["HX-Trigger"] = "hf-done"        # xong -> khối Model giọng đọc vẽ lại (đang tải G-OmniVoice)
        return r

    @app.post("/partials/login/hf/dismiss", response_class=HTMLResponse)
    def hf_login_dismiss():
        return _dismiss(data / "hf_login.json", _alive("hf"))

    el_done: set = set()     # lần đăng nhập đã làm mới trang (theo giờ ghi trạng thái)

    @app.get("/partials/login/elevenlabs", response_class=HTMLResponse)
    def eleven_login_partial(request: Request):
        from .. import loginstate
        path = data / "elevenlabs_login.json"
        r = _login_view(request, "Đăng nhập ElevenLabs", path, _alive("elevenlabs"), "/partials/login/elevenlabs",
                        data / "elevenlabs")
        d = loginstate.read(path) or {}
        if d.get("state") == "done" and d.get("ts") not in el_done:
            el_done.add(d.get("ts"))
            r.headers["HX-Trigger"] = "el-key-refresh"     # key vừa lưu -> tab ElevenLabs vẽ lại (danh sách giọng)
        return r

    @app.post("/partials/login/elevenlabs/dismiss", response_class=HTMLResponse)
    def eleven_login_dismiss():
        return _dismiss(data / "elevenlabs_login.json", _alive("elevenlabs"))

    @app.get("/partials/login/fb/{aid}", response_class=HTMLResponse)
    def fb_login_partial(request: Request, aid: int):
        acc = store.one("SELECT platform FROM accounts WHERE id=?", (aid,))
        title = "Đăng nhập TikTok" if acc and acc["platform"] == "tiktok" else "Đăng nhập Facebook"
        return _login_view(request, title, store.account_dir(data, aid) / "login_state.json",
                           _alive(f"login{aid}"), f"/partials/login/fb/{aid}", store.account_dir(data, aid))

    @app.post("/partials/login/fb/{aid}/dismiss", response_class=HTMLResponse)
    def fb_login_dismiss(aid: int):
        return _dismiss(store.account_dir(data, aid) / "login_state.json", _alive(f"login{aid}"))

    @app.post("/services/tdl")
    def start_tdl():
        import threading
        from ..services import ensure_tdl
        threading.Thread(target=ensure_tdl, args=(cfg, config_path), daemon=True).start()
        store.log("Đang bật douyinDownloader")
        return RedirectResponse("/reup", 303)

    # ---------------- Tài khoản & Page ----------------
    @app.get("/accounts", response_class=HTMLResponse)
    def accounts(request: Request):
        accs = store.q("SELECT * FROM accounts ORDER BY id")
        pages = store.q("SELECT * FROM pages ORDER BY account_id, id")
        mirrors: dict[int, list[str]] = {}     # kênh TikTok -> các Page Facebook đang đăng kèm vào nó
        for p in pages:
            dst = int(store.page_settings(p).get("tiktok_mirror") or 0)
            if p["platform"] != "tiktok" and dst:
                mirrors.setdefault(dst, []).append(p["name"])
        from .. import browsers
        choices = {a["id"]: browsers.get_choice(store.account_dir(data, a["id"])) for a in accs}
        relogin = {a["id"] for a in accs if browsers.had_old_profile(store.account_dir(data, a["id"]))}
        from .. import browser_mgr
        from ..cookies import cookie_status
        return render(request, "accounts.html", accounts=accs, pages=pages, mirrors=mirrors, browser_info=_browser_info(),
                      choices=choices, relogin=relogin,
                      # Douyin (nguồn video) cũng là 1 tài khoản: đăng nhập + proxy tìm / tải (trước ở Cài đặt + Proxy)
                      douyin=cookie_status(cfg["douyin"].get("cookie", "")), dy_logging_in=_alive("douyin"),
                      proxies=browser_mgr.list_proxies(), douyin_net=browser_mgr.douyin_net(), mask=browser_mgr.mask,
                      logging_in={int(k[5:]) for k, p in procs.items() if k.startswith("login") and p.poll() is None},
                      # ElevenLabs + Hugging Face cũng là tài khoản (người dùng 2026-12-12: gom hết vào Tài khoản)
                      **_el_ctx(), **_hf_ctx())

    def _hf_ctx() -> dict:
        from .. import voice_model as vm
        acc = ""
        try:
            acc = json.loads((data / "huggingface_account.json").read_text("utf-8")).get("name") or ""
        except (OSError, ValueError, AttributeError):
            pass
        has = bool(vm._TOKEN_FILE.exists() or any((h / "token").exists() for h in vm._hf_homes())
                   or os.environ.get("HF_TOKEN"))
        return {"hf_has_token": has, "hf_account": acc if has else "", "hf_g_ready": vm.G.ready(),
                "hf_login_alive": _alive("hf")}

    def _browser_info() -> dict:
        """Trình duyệt nhúng (SDK no1tdBrowser) cho trang Tài khoản (ô đổi hồ sơ) và trang Cài đặt (nhân, hồ sơ Douyin).
        Chỉ đọc file — không chạm mạng, trang mở tức thì."""
        from .. import browsers
        return {"profiles": browsers.list_profiles(), "douyin": browsers.get_choice(data),
                "douyin_old": browsers.had_old_profile(data), "engine": browsers.engine_installed(),
                "dir": str(browsers.SDK_DIR)}

    # ---------------- Cài đặt chung (cập nhật, AI, trình duyệt, Douyin, thông tin) ----------------
    @app.get("/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        if request.query_params.get("tab") == "ai":      # tab Giọng nói cũ -> trang Giọng nói › Máy chủ (2026-12-12)
            return RedirectResponse("/voicestudio?tab=server", 303)
        import os
        from .. import services, updates
        from ..cookies import cookie_status
        # tăng tốc AI: đọc phiên bản torch (bản "+cu…" = có CUDA), không import torch (không khởi động CUDA / tốn VRAM)
        return render(request, "settings.html", browser_info=_browser_info(),
                      douyin=cookie_status(cfg["douyin"].get("cookie", "")), dy_logging_in=_alive("douyin"),
                      version=updates.installed("dytool"), root=str(ROOT), data_dir=str(data),
                      config_file=str(ROOT / config_path), accel=accel,
                      voice_mode=services.voice_device(), voice_devices=services.VOICE_DEVICES,
                      vmodel=__import__("dytool.voice_model", fromlist=["choice"]).choice(),
                      **_tg_ctx(), **app.state.remote_ctx(),
                      dbg_show=_dbg.show_browser(), dbg_native=_dbg.native_browser(), n_updates=updates.pending(), vs_state=health().get("vs"),
                      **_el_ctx())

    def _el_ctx() -> dict:
        from .. import eleven as el
        k = el.api_key()
        return {"el_key": el.masked(k) if k else "", "el_key_env": bool(k and not el.saved_key()),
                "el_account": el.saved_account()}

    # tăng tốc AI: phiên bản torch (bản "+cu…" = có CUDA; không import torch -> không khởi động CUDA / tốn VRAM) và
    # tên card NVIDIA. nvidia-smi mất ~1.2 s -> đọc 1 lần ở luồng nền lúc mở app, trang Cài đặt chỉ đọc kết quả
    accel = {"gpu": False, "torch": "", "card": ""}

    def _read_accel():
        try:
            from importlib.metadata import version as _v
            accel["torch"] = _v("torch")
            accel["gpu"] = "+cu" in accel["torch"]
            if accel["gpu"]:
                q = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True,
                                   text=True, timeout=10)
                accel["card"] = q.stdout.strip().splitlines()[0] if q.returncode == 0 and q.stdout.strip() else ""
        except Exception:
            pass
    import threading as _th
    _th.Thread(target=_read_accel, daemon=True).start()

    # ---------------- Trình duyệt nhúng (SDK no1tdBrowser) ----------------
    # ---------------- Hồ sơ trình duyệt (trang quản lý, giống app ShardBrowser) ----------------
    def _profile_usage() -> dict[str, list[str]]:
        """id hồ sơ -> tài khoản / Douyin đang dùng nó."""
        from .. import browsers
        use: dict[str, list[str]] = {}
        for a in store.q("SELECT * FROM accounts ORDER BY id"):
            c = browsers.get_choice(store.account_dir(data, a["id"]))
            if c:
                use.setdefault(c["profile_id"], []).append(
                    f"{'TikTok' if a['platform'] == 'tiktok' else 'Facebook'} · {a['name']}")
        c = browsers.get_choice(data)
        if c:
            use.setdefault(c["profile_id"], []).append("Đăng nhập Douyin")
        return use

    def _bctx() -> dict:
        """Dữ liệu chung các trang Hồ sơ trình duyệt (thanh tab + trạng thái nhân)."""
        from .. import browser_mgr, browsers
        try:
            engine = json.loads((browsers.SDK_DIR / "manifest.json").read_text("utf-8")).get("installed_chromium_version")
        except (OSError, ValueError):
            engine = None
        proxies = browser_mgr.list_proxies()
        return {"engine": engine, "engine_ready": browsers.engine_installed(), "sdk_dir": str(browsers.SDK_DIR),
                "proxies": proxies, "proxy_by_id": {x["id"]: x for x in proxies}, "mask": browser_mgr.mask,
                "n_trash": len(browser_mgr.list_trash()), "n_ext": len(browser_mgr.list_extensions())}

    def _bop(fn, back: str, ok_msg=None):
        """Chạy 1 thao tác hồ sơ: lỗi -> 400 kèm lời nhắn (giao diện hiện thông báo nổi); xong -> về trang `back`."""
        from .. import browsers
        try:
            res = fn()
        except (browsers.BrowserError, ValueError) as e:
            store.log(f"Trình duyệt / proxy: {e}", "warn")     # thông báo nổi tự tắt -> còn dấu vết ở Nhật ký
            return PlainTextResponse(str(e), 400)
        msg = ok_msg(res) if callable(ok_msg) else ok_msg
        resp = RedirectResponse(back(res) if callable(back) else back, 303)
        if msg:
            store.log(msg)
            _flash(resp, msg)
        return resp

    def _flash(resp, msg: str):
        """Lời "Đã …" hiện ở trang sau khi chuyển hướng (base.html đọc cookie dy_note rồi xoá)."""
        from urllib.parse import quote
        resp.set_cookie("dy_note", quote(msg[:200]), max_age=30, path="/", samesite="strict")
        return resp

    def _pname(pid: str) -> str:
        from .. import browsers
        return browsers.read_meta(pid).get("name") or pid

    @app.get("/browsers", response_class=HTMLResponse)
    def browsers_page(request: Request, tag: str = "", q: str = ""):
        from .. import browsers
        profiles = browsers.profile_details()
        tags = sorted({t for p in profiles for t in p["tags"]}, key=str.lower)
        usage = _profile_usage()
        needle = q.strip().lower()

        def hit(p) -> bool:
            if not needle:
                return True
            hay = " ".join([p["name"], p["notes"], " ".join(p["tags"]), " ".join(usage.get(p["id"], []))]).lower()
            return needle in hay
        shown = [p for p in profiles if (not tag or tag in p["tags"]) and hit(p)]
        shown.sort(key=lambda p: (not p["pinned"], not p["running"]))      # ghim lên đầu, rồi hồ sơ đang mở
        return render(request, "browsers.html", profiles=shown, all_count=len(profiles), tags=tags, tag=tag, q=q,
                      usage=usage, total_mb=round(sum(p["size_mb"] or 0 for p in profiles), 1),
                      check_sites=browsers.CHECK_SITES, platforms=browsers.PLATFORMS, **_bctx())

    @app.post("/browsers/{pid}/pin")
    def browsers_pin(pid: str, back: str = Form("/browsers")):
        from .. import browsers
        back = back if back.startswith("/browsers") else "/browsers"
        return _bop(lambda: browsers.write_meta(pid, pinned=None if browsers.read_meta(pid).get("pinned") else True),
                    back)

    @app.post("/browsers/{pid}/check")
    def browsers_check(pid: str, site: str = Form(...), back: str = Form("")):
        """Mở hồ sơ tới 1 trang kiểm tra dấu vân tay / IP (danh sách cố định browsers.CHECK_SITES)."""
        from .. import browsers
        if site not in browsers.CHECK_SITES:
            return PlainTextResponse("Trang kiểm tra không hợp lệ", 400)
        url = browsers.CHECK_SITES[site][1]
        return _bop(lambda: browsers.open_url(pid, url), f"/browsers/{pid}" if back == "detail" else "/browsers")

    @app.post("/browsers/bulk")
    async def browsers_bulk(request: Request):
        """Thao tác nhiều hồ sơ 1 lần (như ShardBrowser): mở / đóng / gắn proxy / thêm nhãn / bỏ nhãn / ghim / xoá."""
        from .. import browser_mgr, browsers
        form = await request.form()
        ids = [i for i in form.getlist("ids") if browsers._valid_id(i)]
        act = form.get("act", "")
        if not ids:
            return PlainTextResponse("Chưa chọn hồ sơ nào — tick ô ở góc từng hồ sơ", 400)
        usage = _profile_usage()
        done, errs = 0, []
        for pid in ids:
            name = _pname(pid)
            try:
                if act == "open":
                    browsers.open_window(pid)
                elif act == "close":
                    if pid in usage and not browsers.profile_details(pid)[0]["opened_here"]:
                        errs.append(f"{name}: đang được dytool dùng, không đóng")
                        continue
                    browsers.close_window(pid)
                elif act == "proxy":
                    m = browsers.read_meta(pid)
                    proxy_id = str(form.get("proxy_id", ""))
                    if proxy_id and not browser_mgr.get_proxy(proxy_id):
                        return PlainTextResponse("Proxy không tồn tại", 400)
                    browser_mgr.save_network(pid, proxy_id, m.get("webrtc") or "auto")
                elif act in ("tag", "untag"):
                    tag = " ".join(str(form.get("tag", "")).split())[:30]
                    if not tag:
                        return PlainTextResponse("Gõ tên nhãn", 400)
                    tags = [t for t in browsers.read_meta(pid).get("tags") or [] if t != tag]
                    browsers.write_meta(pid, tags=tags + [tag] if act == "tag" else tags)
                elif act in ("pin", "unpin"):
                    browsers.write_meta(pid, pinned=True if act == "pin" else None)
                elif act == "trash":
                    if usage.get(pid):
                        errs.append(f"{name}: đang dùng cho {', '.join(usage[pid])}")
                        continue
                    if browsers.is_running(pid):
                        errs.append(f"{name}: đang mở — đóng trước")
                        continue
                    browser_mgr.trash(pid)
                else:
                    return PlainTextResponse("Thao tác không hợp lệ", 400)
                done += 1
            except (browsers.BrowserError, ValueError, OSError) as e:
                errs.append(f"{name}: {e}")
        if act in ("open", "close", "trash", "proxy") and done:
            store.log({"open": "Đã mở", "close": "Đã đóng", "trash": "Đã bỏ vào thùng rác",
                       "proxy": "Đã đổi proxy cho"}[act] + f" {done} hồ sơ trình duyệt")
        if errs and not done:
            return PlainTextResponse("Không làm được: " + "; ".join(errs[:4]), 400)
        back = str(form.get("back", "/browsers"))
        if errs:          # làm được một phần: ghi nhật ký những hồ sơ bị bỏ qua
            store.log(f"Hồ sơ trình duyệt: xong {done}, bỏ qua {len(errs)} — " + "; ".join(errs[:5]))
        return RedirectResponse(back if back.startswith("/browsers") else "/browsers", 303)

    @app.post("/browsers/new")
    def browsers_new(name: str = Form(""), lang: str = Form("auto"), platform: str = Form("Windows"),
                     template: str = Form(""), refresh_rate: str = Form("")):
        from .. import browser_mgr, browsers
        name = " ".join(name.split())[:80] or "Hồ sơ mới"
        rr = int(refresh_rate) if refresh_rate.isdecimal() and 24 <= int(refresh_rate) <= 480 else None
        if template:
            try:
                known = {t for ids in browser_mgr.templates().values() for t in ids}
            except Exception:
                known = set()
            if template not in known:
                return PlainTextResponse("Không có mẫu máy này", 400)
        return _bop(lambda: browsers.create_profile(name, english=lang == "en", platform=platform,
                                                    template=template, refresh_rate=rr),
                    lambda c: f"/browsers/{c['profile_id']}", f"Đã tạo hồ sơ trình duyệt '{name}'")

    # ----- proxy -----
    @app.get("/browsers/proxies", response_class=HTMLResponse)
    def browsers_proxies(request: Request):
        from .. import browser_mgr
        from .. import proxy_rotate
        return render(request, "browser_proxies.html", usage=browser_mgr.proxy_usage(), checking=_proxy_checking,
                      douyin_net=browser_mgr.douyin_net(), kinds=proxy_rotate.KINDS, providers=proxy_rotate.PROVIDERS,
                      isps=proxy_rotate.PROXYVN_ISP, redact=proxy_rotate.redact, **_bctx())

    _proxy_checking: dict = {"on": False}

    @app.post("/browsers/proxies/add")
    def proxies_add(request: Request, text: str = Form(""), scheme: str = Form("socks5"), label: str = Form("")):
        from .. import browser_mgr
        added, bad = browser_mgr.add_proxies(text, scheme, label)
        if bad and not added:
            return PlainTextResponse(f"Không thêm được proxy nào ({len(bad)} dòng lỗi): " + "; ".join(bad[:3]), 400)
        store.log(f"Đã thêm {added} proxy" + (f" ({len(bad)} dòng lỗi: {'; '.join(bad)})" if bad else ""),
                  "warn" if bad else "info")
        if bad and request.headers.get("HX-Request"):
            # dòng lỗi không được bỏ lặng lẽ: báo ngay trên màn hình (trang tự vẽ lại sau thông báo)
            more = f" (+{len(bad) - 3} dòng nữa trong Nhật ký)" if len(bad) > 3 else ""
            msg = f"Đã thêm {added} proxy, bỏ {len(bad)} dòng lỗi: " + "; ".join(bad[:3]) + more
            return Response("", headers={"HX-Trigger": json.dumps({"dy-note": msg}, ensure_ascii=True)})
        return RedirectResponse("/browsers/proxies", 303)

    @app.post("/browsers/proxies/add-rotating")
    def proxies_add_rotating(kind: str = Form(""), provider: str = Form("proxyvn"), key: str = Form(""),
                             new_url: str = Form(""), cur_url: str = Form(""), change_url: str = Form(""),
                             fixed: str = Form(""), scheme: str = Form("http"), isp: str = Form("random"),
                             region: str = Form("0"), label: str = Form("")):
        """Thêm proxy xoay (proxy_rotate.py). Kiểu API: lấy proxy ngay (key sai thì hiện lỗi ở dòng proxy)."""
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.add_rotating(kind, provider, key, new_url, cur_url, change_url, fixed,
                                                     scheme, isp, region, label),
                    "/browsers/proxies", lambda p: f"Đã thêm proxy xoay '{p['label']}'")

    @app.post("/browsers/proxies/{proxy_id}/rotate")
    def proxies_rotate(proxy_id: str):
        """Nút Đổi IP: đổi rồi kiểm tra luôn (hiện IP mới). Proxy đang dùng cho Douyin mà Douyin đang đòi captcha ->
        tìm thử lại ngay."""
        from .. import browser_mgr, proxy_rotate
        try:
            p = browser_mgr.rotate(proxy_id)
        except (proxy_rotate.RotateError, ValueError) as e:
            return PlainTextResponse(f"Không đổi được IP: {e}", 400)
        except Exception as e:
            return PlainTextResponse(str(e), 400)
        if ((p.get("rot") or {}).get("kind")) == "link":
            time.sleep(4)                       # cổng cố định: IP mới cần vài giây mới lên
        res = browser_mgr.check_proxy(proxy_id)
        store.log(f"Proxy '{p.get('label')}': đã đổi IP" + (f" — IP mới {res.get('ip')}" if res.get("ok") else
                                                              f" — kiểm tra lỗi: {res.get('error')}"))
        if worker.captcha and browser_mgr.douyin_net().get("proxy_id") == proxy_id:
            threading.Thread(target=lambda: worker.check_captcha(force=True), daemon=True).start()
        return RedirectResponse("/browsers/proxies", 303)

    @app.post("/browsers/proxies/douyin")
    def proxies_douyin(proxy_id: str = Form(""), rotate_on_captcha: str = Form(""), back: str = Form("")):
        from .. import browser_mgr
        back = back if back in ("/accounts#douyin", "/browsers/proxies") else "/accounts#douyin"
        return _bop(lambda: browser_mgr.save_douyin_net(proxy_id, bool(rotate_on_captcha)), back,
                    "Đã đổi proxy cho tìm / tải Douyin" if proxy_id else "Tìm / tải Douyin: không dùng proxy")

    @app.post("/browsers/proxies/check-all")
    def proxies_check_all():
        from .. import browser_mgr
        if not _proxy_checking["on"]:
            _proxy_checking["on"] = True

            def run():
                # song song 5 proxy / lần: 1 proxy chết giữ 8–18 s -> lần lượt 16 proxy mất ~3 phút (soát 2026-12-05)
                from concurrent.futures import ThreadPoolExecutor
                try:
                    with ThreadPoolExecutor(5) as ex:
                        list(ex.map(lambda x: browser_mgr.check_proxy(x["id"]), browser_mgr.list_proxies()))
                finally:
                    _proxy_checking["on"] = False
            import threading
            threading.Thread(target=run, daemon=True).start()
        return RedirectResponse("/browsers/proxies", 303)

    @app.post("/browsers/proxies/{proxy_id}/check")
    def proxies_check(proxy_id: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.check_proxy(proxy_id), "/browsers/proxies")

    @app.post("/browsers/proxies/{proxy_id}/label")
    def proxies_label(proxy_id: str, label: str = Form("")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.update_proxy(proxy_id, label), "/browsers/proxies", "Đã đổi nhãn proxy")

    @app.post("/browsers/proxies/{proxy_id}/delete")
    def proxies_delete(proxy_id: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.delete_proxy(proxy_id), "/browsers/proxies",
                    lambda names: "Đã xoá 1 proxy" + (f" — bỏ proxy khỏi hồ sơ: {', '.join(names)}" if names else ""))

    # ----- tiện ích -----
    @app.get("/browsers/extensions", response_class=HTMLResponse)
    def browsers_extensions(request: Request):
        from .. import browser_mgr, browsers
        use: dict[str, list[str]] = {}
        for p in browsers.list_profiles():
            for e in browsers.read_meta(p["id"]).get("extensions") or []:
                use.setdefault(e, []).append(p["name"])
        return render(request, "browser_extensions.html", extensions=browser_mgr.list_extensions(), ext_usage=use,
                      **_bctx())

    @app.post("/browsers/extensions/add")
    def extensions_add(src: str = Form("")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.add_extension(src), "/browsers/extensions",
                    lambda x: f"Đã thêm tiện ích {x['name']} {x['version']}")

    @app.post("/browsers/extensions/{ext_id}/delete")
    def extensions_delete(ext_id: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.remove_extension(ext_id), "/browsers/extensions", "Đã gỡ 1 tiện ích")

    # ----- thùng rác -----
    @app.get("/browsers/trash", response_class=HTMLResponse)
    def browsers_trash(request: Request):
        from .. import browser_mgr
        return render(request, "browser_trash.html", trash=browser_mgr.list_trash(), days=browser_mgr.TRASH_DAYS,
                      **_bctx())

    @app.post("/browsers/trash/empty")
    def trash_empty():
        from .. import browser_mgr

        def run():
            for x in browser_mgr.list_trash():
                browser_mgr.purge(x["id"])
        return _bop(run, "/browsers/trash", "Đã dọn sạch thùng rác hồ sơ trình duyệt")

    @app.post("/browsers/trash/{pid}/restore")
    def trash_restore(pid: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.restore(pid), f"/browsers/{pid}", lambda _: f"Đã khôi phục hồ sơ '{_pname(pid)}'")

    @app.post("/browsers/trash/{pid}/purge")
    def trash_purge(pid: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.purge(pid), "/browsers/trash", "Đã xoá hẳn 1 hồ sơ trình duyệt")

    # ----- 1 hồ sơ -----
    @app.get("/browsers/{pid}", response_class=HTMLResponse)
    def browser_detail(request: Request, pid: str):
        from .. import browser_mgr, browsers
        try:
            browsers.profile_dir(pid)
        except browsers.BrowserError:
            return RedirectResponse("/browsers", 303)
        p = browsers.profile_details(only=pid)[0]
        try:
            tpls = browser_mgr.templates()
        except Exception:
            tpls = {}
        return render(request, "browser_detail.html", prof=p,   # không đặt tên `p`: base.html dùng biến p cho menu
                      used=_profile_usage().get(pid, []), templates=tpls,
                      noise_on=browser_mgr.noise_on(pid), noise_vectors=browser_mgr.NOISE_VECTORS,
                      webrtc_modes=browser_mgr.WEBRTC, extensions=browser_mgr.list_extensions(),
                      platforms=browsers.PLATFORMS, screen_modes=browsers.SCREEN_MODES, **_bctx())

    @app.post("/browsers/{pid}/open")
    def browsers_open(pid: str, back: str = Form("")):
        from .. import browsers
        return _bop(lambda: browsers.open_window(pid), f"/browsers/{pid}" if back == "detail" else "/browsers")

    # TRÌNH DUYỆT TRONG KHUNG BÊN PHẢI (người dùng 2026-12-07, như Claude): hồ sơ chạy ẩn, hình + chuột / phím qua
    # WebSocket (browser_view.py). Chỉ máy này: middleware HTTP không chạy cho WebSocket -> tự kiểm Host / Origin / IP
    @app.websocket("/browsers/{pid}/view")
    async def browsers_view(ws: WebSocket, pid: str, url: str = "", hold: int = 0, native: int = 0, target: str = ""):
        from urllib.parse import urlsplit
        from .. import browser_view
        host = ws.headers.get("host") or ""
        origin = ws.headers.get("origin") or ""
        ip = (ws.client.host if ws.client else "") or ""
        if (urlsplit("//" + host).hostname not in LOCAL_HOSTS or ip not in ("127.0.0.1", "::1")
                or (origin and urlsplit(origin).netloc.lower() != host.lower())
                or not re.fullmatch(r"[0-9a-f]{32}", pid)):
            await ws.close(code=1008)
            return
        await ws.accept()
        await browser_view.serve(ws, pid, url[:2000], hold=bool(hold), native=bool(native),
                                 target=target if re.fullmatch(r"[0-9A-Fa-f]{32}", target) else "")
        try:
            await ws.close()
        except Exception:
            pass

    @app.get("/partials/bview-profiles")
    def bview_profiles(request: Request):
        """Danh sách hồ sơ để chọn mở trong khung (nút "+" của tab trình duyệt / Việc mới)."""
        from .. import browsers
        try:
            profs = browsers.profile_details()
        except Exception:
            profs = []
        return JSONResponse([{"id": p["id"], "name": p.get("name") or p["id"][:8], "running": bool(p.get("running"))}
                             for p in profs])

    @app.post("/browsers/link")
    async def browsers_link(request: Request):
        """Link bấm trong app -> hồ sơ mở trong khung bên phải (Douyin / tài khoản FB, TikTok / dytool mặc định)."""
        from starlette.concurrency import run_in_threadpool
        from .. import link_profile
        from ..browsers import BrowserError
        try:
            body = await request.json()
        except Exception:
            body = {}
        url = str(body.get("url") or "")[:2000]
        if not re.match(r"https?://", url, re.I) and url != "chrome://no1td/":
            return PlainTextResponse("Link không hợp lệ", 400)
        try:
            hint = int(body.get("page") or 0) or None
        except (TypeError, ValueError):
            hint = None
        try:
            c = await run_in_threadpool(link_profile.pick, store, data, url, hint)
        except BrowserError as e:
            return PlainTextResponse(str(e), 400)
        return JSONResponse({"pid": c["profile_id"], "name": c.get("profile_name") or "", "kind": c["kind"]})

    @app.post("/browsers/{pid}/close")
    def browsers_close(pid: str, back: str = Form("")):
        from .. import browsers
        return _bop(lambda: browsers.close_window(pid), f"/browsers/{pid}" if back == "detail" else "/browsers")

    @app.post("/browsers/{pid}/general")
    def browsers_general(pid: str, name: str = Form(""), notes: str = Form(""), tags: str = Form(""),
                         lang: str = Form("auto")):
        from .. import browser_mgr, browsers

        def run():
            browser_mgr.save_general(pid, name, notes, tags)
            browsers.set_language(pid, lang == "en")
            new = " ".join(name.split())[:80]
            # tên hiện ở trang Tài khoản / Cài đặt đọc từ browser.json -> cập nhật theo
            for target in [store.account_dir(data, a["id"]) for a in store.q("SELECT id FROM accounts")] + [data]:
                c = browsers.get_choice(target)
                if c and c["profile_id"] == pid:
                    browsers.set_choice(target, pid, new)
        return _bop(run, f"/browsers/{pid}?saved=general#chung")

    @app.post("/browsers/{pid}/network")
    def browsers_network(pid: str, proxy_id: str = Form(""), webrtc: str = Form("auto")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.save_network(pid, proxy_id, webrtc), f"/browsers/{pid}?saved=network#mang",
                    f"Hồ sơ '{_pname(pid)}': đổi proxy / WebRTC (áp dụng lần mở sau)")

    @app.post("/browsers/{pid}/fingerprint")
    def browsers_fingerprint(pid: str, template: str = Form(""), platform: str = Form("Windows")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.regenerate(pid, template, platform), f"/browsers/{pid}?saved=fp#van-tay",
                    lambda t: f"Hồ sơ '{_pname(pid)}': dấu vân tay mới ({t})")

    @app.post("/browsers/{pid}/noise")
    async def browsers_noise(pid: str, request: Request):
        from .. import browser_mgr
        form = await request.form()
        vecs = [str(v) for v in form.getlist("noise")]
        return _bop(lambda: browser_mgr.set_noise(pid, vecs), f"/browsers/{pid}?saved=noise#van-tay")

    @app.post("/browsers/{pid}/extensions")
    async def browsers_set_ext(pid: str, request: Request):
        from .. import browser_mgr
        form = await request.form()
        ids = [str(v) for v in form.getlist("ext")]
        return _bop(lambda: browser_mgr.save_extensions(pid, ids), f"/browsers/{pid}?saved=ext#tien-ich")

    @app.post("/browsers/{pid}/bookmarks")
    def browsers_bookmarks(pid: str, text: str = Form("")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.save_bookmarks(pid, text), f"/browsers/{pid}?saved=bm#bookmark")

    @app.post("/browsers/{pid}/launch")
    def browsers_launch_opts(pid: str, screen_mode: str = Form(""), quic: str = Form("auto"),
                             android_media: str = Form(""), webrtc_ip: str = Form(""),
                             refresh_rate: str = Form("")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.save_launch(pid, screen_mode, quic, bool(android_media),
                                                    webrtc_ip, refresh_rate),
                    f"/browsers/{pid}?saved=launch#khoi-dong")

    @app.post("/browsers/{pid}/advanced")
    def browsers_advanced(pid: str, extra_args: str = Form("")):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.save_advanced(pid, extra_args), f"/browsers/{pid}?saved=adv#nang-cao")

    @app.post("/browsers/{pid}/cookies/export")
    def browsers_cookies_export(pid: str):
        from fastapi.responses import Response
        from .. import browser_mgr, browsers
        try:
            cookies = browser_mgr.export_cookies(pid)
        except browsers.BrowserError as e:
            return PlainTextResponse(str(e), 400)
        import unicodedata          # tên file trong header phải ASCII: bỏ dấu tiếng Việt
        plain = unicodedata.normalize("NFKD", _pname(pid).replace("đ", "d").replace("Đ", "D"))
        name = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in plain if not unicodedata.combining(ch))[:40] or pid
        store.log(f"Hồ sơ '{_pname(pid)}': xuất {len(cookies)} cookie")
        return Response(json.dumps(cookies, ensure_ascii=False, indent=1), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="cookies-{name}.json"'})

    @app.post("/browsers/{pid}/cookies/import")
    async def browsers_cookies_import(pid: str, request: Request):
        from .. import browser_mgr
        form = await request.form()
        f = form.get("file")
        text = (await f.read()).decode("utf-8-sig", "replace") if hasattr(f, "read") else str(form.get("text") or "")
        if len(text) > 5_000_000:
            return PlainTextResponse("File cookie quá lớn", 400)
        from starlette.concurrency import run_in_threadpool      # Playwright bản đồng bộ không chạy trên vòng lặp async
        return await run_in_threadpool(_bop, lambda: browser_mgr.import_cookies(pid, text), f"/browsers/{pid}?saved=cookie#cookie",
                    lambda n: f"Hồ sơ '{_pname(pid)}': nhập {n} cookie")

    @app.post("/browsers/{pid}/clone")
    def browsers_clone(pid: str):
        from .. import browser_mgr
        return _bop(lambda: browser_mgr.clone(pid), lambda c: f"/browsers/{c['profile_id']}",
                    lambda c: f"Đã nhân bản hồ sơ '{_pname(pid)}' -> '{c['profile_name']}'")

    @app.post("/browsers/{pid}/delete")
    def browsers_delete(pid: str):
        from .. import browser_mgr
        used = _profile_usage().get(pid)
        if used:
            return PlainTextResponse(f"Hồ sơ đang dùng cho {', '.join(used)} — đổi sang hồ sơ khác trước rồi xoá", 400)
        name = _pname(pid)
        return _bop(lambda: browser_mgr.trash(pid), "/browsers",
                    f"Đã bỏ hồ sơ trình duyệt '{name}' vào thùng rác")

    def _auto_profile(target: Path, name: str, who: str, quiet: bool = False, english: bool = False,
                      account: bool = False) -> bool:
        """Chưa gắn hồ sơ -> tự tạo hồ sơ trình duyệt mới và gắn luôn (người dùng không phải liên kết tay).
        account=True (tài khoản FB / TikTok): hồ sơ mới chờ tự gắn proxy tĩnh lúc Đăng nhập lần đầu (_auto_proxy)."""
        from .. import browser_mgr, browsers
        try:
            c, new = browsers.ensure_profile(target, name, english=english)
        except browsers.BrowserError as e:
            if not quiet:
                store.log(f"{who}: không tạo được hồ sơ trình duyệt — {e}", "error")
            return False
        if new:
            if account:
                browser_mgr.mark_auto_proxy(c["profile_id"])
            store.log(f"{who}: đã tạo hồ sơ trình duyệt '{c['profile_name']}'")
        return True

    def _auto_proxy(target: Path, who: str) -> None:
        """Hồ sơ tài khoản mới, chưa có proxy -> gắn 1 proxy tĩnh trống (kiểm tra trước). Hết proxy -> báo nhắc."""
        from .. import browser_mgr, browsers
        c = browsers.get_choice(target)
        if not c:
            return
        try:
            _p, msg = browser_mgr.assign_free_proxy(c["profile_id"])
        except Exception as e:
            msg, _p = f"không tự gắn được proxy — {e}", None
        if msg:
            store.log(f"{who}: {msg}", "info" if _p else "warn")

    def _acc_profile_name(acc) -> str:
        plat = "TikTok" if acc["platform"] == "tiktok" else "Facebook"
        return f"dytool · {plat} · {acc['name']}"

    def _rename_acc_profile(aid: int) -> None:
        """Đăng nhập xong biết tên thật -> đổi tên hồ sơ trình duyệt của tài khoản theo (trang Trình duyệt dễ nhận ra).
        Chỉ đổi hồ sơ nhúng (engine sdk); lỗi thì bỏ qua."""
        from .. import browsers
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        try:
            ch = browsers.get_choice(store.account_dir(data, aid))
            if acc and ch and ch.get("engine") == "sdk" and ch.get("profile_id"):
                browsers.rename_profile(ch["profile_id"], _acc_profile_name(acc))
        except Exception as e:      # noqa: BLE001
            print("Không đổi được tên hồ sơ trình duyệt:", e, flush=True)

    @app.post("/accounts/{aid}/browser/new")
    def new_account_profile(aid: int):
        """Tạo hồ sơ mới thay cho hồ sơ đang gắn (hồ sơ cũ vẫn giữ trong data/no1tdbrowser/profiles, chọn lại được)."""
        from .. import browsers
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        if acc:
            acc_dir = store.account_dir(data, aid)
            old = browsers.get_choice(acc_dir)
            browsers.set_choice(acc_dir, "")
            if not _auto_profile(acc_dir, _acc_profile_name(acc), f"Tài khoản #{aid}", english=acc["platform"] == "tiktok", account=True) and old:
                browsers.set_choice(acc_dir, old["profile_id"], old.get("profile_name", ""))
        return RedirectResponse("/accounts", 303)

    def _set_profile(target: Path, choice: str, who: str):
        """choice = '<profile_id>|<tên hồ sơ>' hoặc '' (bỏ chọn)."""
        from .. import browsers
        pid, _, name = choice.partition("|")
        if pid and not any(p["id"] == pid for p in browsers.list_profiles()):
            store.log(f"{who}: không có hồ sơ trình duyệt này", "error")
            return
        browsers.set_choice(target, pid, name)
        store.log(f"{who}: dùng hồ sơ trình duyệt '{name}' — bấm Đăng nhập để đăng nhập trong hồ sơ đó" if pid
                  else f"{who}: đã bỏ chọn hồ sơ trình duyệt")

    @app.post("/accounts/{aid}/browser")
    def set_account_browser(aid: int, choice: str = Form("")):
        _set_profile(store.account_dir(data, aid), choice, f"Tài khoản #{aid}")
        return RedirectResponse("/accounts", 303)

    @app.post("/settings/douyin-browser")
    def set_douyin_browser(choice: str = Form("")):
        _set_profile(data, choice, "Đăng nhập Douyin")
        return RedirectResponse("/accounts#douyin", 303)

    @app.post("/settings/douyin-browser/new")
    def new_douyin_profile():
        from .. import browsers
        old = browsers.get_choice(data)
        browsers.set_choice(data, "")
        if not _auto_profile(data, "dytool · Douyin", "Đăng nhập Douyin") and old:
            browsers.set_choice(data, old["profile_id"], old.get("profile_name", ""))
        return RedirectResponse("/accounts#douyin", 303)

    @app.post("/accounts")
    def add_account(name: str = Form(""), platform: str = Form("facebook")):
        """Không còn ô "tên gợi nhớ" (người dùng 2026-11-30): tên tạm "Facebook #<id>" / "TikTok #<id>", đăng nhập xong
        thì lấy tên tài khoản thật (Facebook: _save_discovery; TikTok: _save_tiktok = tên kênh)."""
        platform = "tiktok" if platform == "tiktok" else "facebook"
        aid = store.x("INSERT INTO accounts(name, created_at, platform) VALUES (?,?,?)",
                      (" ".join(name.split())[:80], int(time.time()), platform))
        if not name.strip():
            store.x("UPDATE accounts SET name=? WHERE id=?", (f"{'TikTok' if platform == 'tiktok' else 'Facebook'} #{aid}", aid))
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        # tạo sẵn hồ sơ trình duyệt (chỉ ghi file); không được thì để tới lúc bấm Đăng nhập
        _auto_profile(store.account_dir(data, aid), _acc_profile_name(acc), f"Tài khoản #{aid}", quiet=True,
                      english=platform == "tiktok", account=True)
        return RedirectResponse("/accounts" + ("#tiktok" if platform == "tiktok" else ""), 303)

    # ĐĂNG NHẬP TRONG KHUNG TRÌNH DUYỆT BÊN PHẢI (người dùng 2026-12-07: đăng nhập FB / TikTok "vẫn bật ra cửa sổ"):
    # mở hồ sơ ẨN trong tiến trình app TRƯỚC (browser_view.ensure) -> tiến trình đăng nhập nối vào hồ sơ đang chạy (không
    # tự mở cửa sổ), dùng tab đầu = tab khung đang xem; cookie dy-bview báo trang mở khung (base.html). Hồ sơ đang mở sẵn
    # (cửa sổ riêng) / không mở ẩn được -> cách cũ: cửa sổ riêng.
    def _embed_login(acc_dir: Path, launch: bool = True) -> dict | None:
        from .. import browser_view, browsers
        c = browsers.get_choice(acc_dir)
        pid = c.get("profile_id")
        if not pid:
            return None
        if browsers.is_running(pid):
            # đang mở ẩn trong khung -> mở lại khung đó; đang mở cửa sổ riêng -> đăng nhập trong cửa sổ đó
            s = browsers._opened.get(pid)
            return {**c, "_sess": s} if getattr(s, "_dy_embed", False) else None
        if not launch:
            return None
        try:
            browser_view.ensure(pid)
        except Exception as e:      # noqa: BLE001
            store.log(f"Không mở được hồ sơ trong khung trình duyệt — mở cửa sổ riêng: {e}", "warn")
            return None
        s = browsers._opened.get(pid)
        if s is not None:
            s._dy_hold = True       # đóng khung giữa lúc đăng nhập không tắt trình duyệt (người dùng 2026-12-12)
        return {**c, "_sess": s}

    _spawn_lock = __import__("threading").Lock()     # 2 lần bấm Đăng nhập liền tay -> chỉ 1 tiến trình

    def _pane_cookie(resp, c: dict | None):
        if c:
            from urllib.parse import quote
            resp.set_cookie("dy-bview", c["profile_id"] + "|" + quote((c.get("profile_name") or "")[:80]),
                            max_age=120, path="/", samesite="strict")
        return resp

    def _unhold(c: dict | None) -> None:
        """Đăng nhập xong: khung không còn xem hồ sơ -> tắt hồ sơ ẩn (khung đang xem thì để khung tắt khi đóng)."""
        if c:
            from .. import browser_view
            if c.get("_sess") is not None:
                c["_sess"]._dy_hold = False
            browser_view._release(c["profile_id"], only=c.get("_sess"))

    @app.post("/accounts/{aid}/login")
    def login(aid: int):
        """Mở hồ sơ trình duyệt của tài khoản để người dùng tự đăng nhập; xong thì tự quét Page / lấy tên kênh."""
        acc_dir = store.account_dir(data, aid)
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        if not acc:
            return RedirectResponse("/accounts", 303)
        if not _auto_profile(acc_dir, _acc_profile_name(acc), f"Tài khoản #{aid}", english=acc["platform"] == "tiktok",
                             account=True):
            return RedirectResponse("/accounts", 303)
        _auto_proxy(acc_dir, f"Tài khoản #{aid}")       # lần đăng nhập đầu của hồ sơ mới: gắn proxy tĩnh trống
        from .. import loginstate
        if acc and acc["platform"] == "tiktok":
            code = ("import sys,json; from pathlib import Path; from dytool import tt_browser as t; "
                    "d=Path(sys.argv[1]); print('TT='+json.dumps(t.login(d)))")
            steps = loginstate.TT_STEPS
        else:
            code = ("import sys,json; from pathlib import Path; from dytool import fb_browser as f; "
                    "d=Path(sys.argv[1]); print('PAGES='+json.dumps(f.login_and_discover(d)))")
            steps = loginstate.FB_STEPS
        key = f"login{aid}"
        with _spawn_lock:
            if procs.get(key) and procs[key].poll() is None:
                store.log(f"Tài khoản #{aid}: cửa sổ đăng nhập đang mở rồi — đăng nhập trong cửa sổ đó")
                return _pane_cookie(RedirectResponse("/accounts", 303), _embed_login(acc_dir, launch=False))
            (acc_dir / "login_state.json").unlink(missing_ok=True)   # tránh hiện lại kết quả lần trước
            loginstate.write(acc_dir / "login_state.json", steps, "Mở trình duyệt")
            emb = _embed_login(acc_dir)
            log = open(acc_dir / "login.log", "w")
            try:
                p = procs[key] = subprocess.Popen([sys.executable, "-c", code, str(acc_dir)], cwd=ROOT,
                                                  stdout=log, stderr=subprocess.STDOUT)
            except Exception:
                log.close()
                _unhold(emb)
                raise
        store.x("UPDATE accounts SET status='dang_dang_nhap' WHERE id=?", (aid,))
        store.log(f"Mở trình duyệt đăng nhập cho tài khoản #{aid}")

        def watch():    # lưu kết quả ngay khi đăng nhập xong, kể cả khi người dùng đã rời trang Tài khoản
            p.wait()
            log.close()
            if _finish_login(key) and (a := store.one("SELECT name, platform FROM accounts WHERE id=?", (aid,))):
                _note_login(f"{'TikTok' if a['platform'] == 'tiktok' else 'Facebook'} · {a['name']}", acc_dir / "login_state.json")
            _unhold(emb)
        import threading
        threading.Thread(target=watch, daemon=True).start()
        return _pane_cookie(RedirectResponse("/accounts", 303), emb)

    import threading as _threading
    login_lock = _threading.Lock()

    def _finish_login(key: str) -> bool:
        """Đọc kết quả tiến trình đăng nhập đã xong (login.log) -> lưu Page / kênh. Gọi từ luồng theo dõi hoặc lần
        làm mới trang; chạy đúng 1 lần cho mỗi lần đăng nhập. True = vừa xử lý xong 1 lần đăng nhập."""
        with login_lock:
            p = procs.get(key)
            if not p or p.poll() is None:
                return False
            procs.pop(key)
        aid = int(key[5:])
        if not store.one("SELECT 1 FROM accounts WHERE id=?", (aid,)):
            return True         # tài khoản đã bị xoá trong lúc đăng nhập
        try:
            out = (store.account_dir(data, aid) / "login.log").read_text(errors="ignore")
            line = next((l for l in out.splitlines() if l.startswith("PAGES=")), None)
            tt = next((l for l in out.splitlines() if l.startswith("TT=")), None)
            if line:
                _save_discovery(aid, json.loads(line[6:]))
            elif tt:
                _save_tiktok(aid, json.loads(tt[3:]))
            else:
                store.x("UPDATE accounts SET status='chua_dang_nhap' WHERE id=?", (aid,))
                store.log(f"Tài khoản #{aid}: đăng nhập chưa xong", "error")
        except Exception as e:
            store.log(f"Tài khoản #{aid}: không lưu được kết quả đăng nhập: {e}", "error")
        return True

    @app.post("/accounts/{aid}/discover")
    def discover(aid: int):
        from .. import fb_browser
        acc_dir = store.account_dir(data, aid)
        try:
            res = fb_browser.discover_pages(acc_dir)
        except Exception as e:
            store.log(f"Tài khoản #{aid}: không quét được Page ({e})", "error")
            store.x("UPDATE accounts SET status='chua_dang_nhap' WHERE id=?", (aid,))
            return RedirectResponse("/accounts", 303)
        _save_discovery(aid, res)
        return RedirectResponse("/accounts", 303)

    def _save_discovery(aid: int, res: dict):
        for p in res["pages"]:
            store.upsert_page(aid, p["name"], p["profile_id"], p["asset_id"])
        store.x("UPDATE accounts SET status='da_dang_nhap', fb_user=? WHERE id=?", (res.get("fb_user"), aid))
        if res.get("fb_name"):      # tài khoản mang tên tài khoản Facebook thật (+ tên hồ sơ trình duyệt của nó)
            store.x("UPDATE accounts SET name=? WHERE id=?", (res["fb_name"], aid))
            _rename_acc_profile(aid)
        store.log(f"Tài khoản #{aid}: tìm thấy {len(res['pages'])} Page")
        from .. import avatars
        avatars.refresh_fb_background(store, data, only_missing=False, max_age_days=0)

    def _save_tiktok(aid: int, who: dict, login: bool = True):
        """Tài khoản TikTok có đúng 1 kênh đăng (dòng pages platform='tiktok'), mặc định tắt. Tên kênh = tên hiển thị
        trên TikTok (nickname), không phải tên người dùng tự gõ lúc thêm tài khoản; ảnh kênh -> data/avatars."""
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        user = (who.get("username") or "").lstrip("@")
        nick = (who.get("nickname") or "").strip()[:80]
        old = store.one("SELECT id, name FROM pages WHERE account_id=? AND platform='tiktok'", (aid,))
        if not user and not login:
            store.log(f"Tài khoản TikTok #{aid}: không đọc được tên kênh (phiên đăng nhập hết? bấm Đăng nhập lại)",
                      "error")
            return
        name = nick or (f"@{user}" if user else (old["name"] if old else acc["name"] if acc else f"TikTok #{aid}"))
        if old:     # đăng nhập lại: cập nhật tên, giữ cài đặt / nguồn của kênh
            store.x("UPDATE pages SET name=?, profile_id=?, asset_id=? WHERE id=?",
                    (name, user, user or f"tt{aid}", old["id"]))
            pid = old["id"]
        else:
            store.upsert_page(aid, name, user, user or f"tt{aid}", platform="tiktok")
            pid = store.one("SELECT id FROM pages WHERE account_id=? AND platform='tiktok'", (aid,))["id"]
        if user or nick:    # 1 tài khoản TikTok = 1 kênh: tài khoản mang luôn tên kênh
            store.x("UPDATE accounts SET name=? WHERE id=?", (name, aid))
            _rename_acc_profile(aid)
        if login:
            store.x("UPDATE accounts SET status='da_dang_nhap', fb_user=? WHERE id=?", (user, aid))
        av = store.account_dir(data, aid) / "tt_avatar.img"
        from .. import avatars
        got_av = av.exists() and avatars.save(data, pid, av.read_bytes())
        av.unlink(missing_ok=True)
        store.log(f"Tài khoản TikTok #{aid}: {'đã đăng nhập' if login else 'cập nhật'} {name}"
                  + (f" (@{user})" if user else "") + (" + ảnh kênh" if got_av else ""), page_id=pid)

    @app.post("/accounts/{aid}/refresh-info")
    def account_refresh_info(aid: int):
        """Nút "Cập nhật tên & ảnh": TikTok -> mở trình duyệt của tài khoản đọc lại tên + ảnh kênh (vài giây);
        Facebook -> lấy lại ảnh các Page (ảnh công khai, không mở trình duyệt)."""
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        if not acc:
            return RedirectResponse("/accounts", 303)
        from .. import avatars
        if acc["platform"] != "tiktok":
            def fb():
                n = 0
                for p in store.q("SELECT id, profile_id, asset_id FROM pages WHERE account_id=?", (aid,)):
                    n += avatars.fetch_fb(data, p["id"], [p["asset_id"], p["profile_id"]])
                store.log(f"Tài khoản #{aid}: cập nhật ảnh {n} Page")
            _threading.Thread(target=fb, daemon=True).start()
            return RedirectResponse("/accounts", 303)
        key = f"info{aid}"
        if (procs.get(key) and procs[key].poll() is None) or (procs.get(f"login{aid}") and
                                                             procs[f"login{aid}"].poll() is None):
            return RedirectResponse("/accounts", 303)
        acc_dir = store.account_dir(data, aid)
        code = ("import sys,json; from pathlib import Path; from dytool import tt_browser as t; "
                "d=Path(sys.argv[1]); print('TT='+json.dumps(t.refresh_info(d)))")
        emb = _embed_login(acc_dir)        # mở ẩn trước -> không bật cửa sổ (đọc tên + ảnh ở tab riêng rồi đóng)
        log = open(acc_dir / "info.log", "w")
        side = {"DYTOOL_SIDE": emb["profile_id"]} if emb and getattr(emb["_sess"], "_dy_native", False) else {}
        p = procs[key] = subprocess.Popen([sys.executable, "-c", code, str(acc_dir)], cwd=ROOT,
                                          stdout=log, stderr=subprocess.STDOUT, env={**os.environ, **side})
        store.log(f"Tài khoản TikTok #{aid}: đang đọc lại tên + ảnh kênh…")

        def watch():
            p.wait()
            log.close()
            procs.pop(key, None)
            _unhold(emb)
            out = (acc_dir / "info.log").read_text(errors="ignore")
            line = next((l for l in out.splitlines() if l.startswith("TT=")), None)
            if line:
                _save_tiktok(aid, json.loads(line[3:]), login=False)
            else:
                last = (out.strip().splitlines() or [""])[-1][:200]
                store.log(f"Tài khoản TikTok #{aid}: không đọc được tên + ảnh kênh — {last}", "error")
        _threading.Thread(target=watch, daemon=True).start()
        return RedirectResponse("/accounts", 303)

    @app.get("/avatars/{pid}")
    def avatar(pid: int):
        from .. import avatars
        f = avatars.path(data, pid)
        if not f.is_file():
            return PlainTextResponse("", 404)
        return FileResponse(f, media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.get("/partials/accounts", response_class=HTMLResponse)
    def accounts_poll(request: Request):
        # hoàn tất đăng nhập (thường luồng watch() đã làm); hết cửa sổ đăng nhập nào còn mở -> tải lại trang để hiện
        # Page / kênh vừa tìm thấy (khung poll này chỉ có trên trang khi lúc vẽ còn đang đăng nhập)
        for key in [k for k in procs if k.startswith("login")]:
            _finish_login(key)
        if not any(k.startswith("login") and p.poll() is None for k, p in procs.items()):
            return HTMLResponse("", headers={"HX-Refresh": "true"})
        return HTMLResponse("")

    @app.post("/accounts/{aid}/delete")
    def delete_account(aid: int):
        acc = store.one("SELECT * FROM accounts WHERE id=?", (aid,))
        if store.one("SELECT 1 FROM videos v JOIN pages p ON p.id=v.page_id WHERE p.account_id=? AND v.status='uploading'",
                     (aid,)):
            # xoá dây chuyền giữa lúc đăng = mất dấu bài; thêm lại tài khoản rồi quét lại -> đăng trùng
            return PlainTextResponse("Tài khoản này đang đăng 1 video — chờ đăng xong rồi xoá", 400)
        p = procs.pop(f"login{aid}", None)       # đang mở cửa sổ đăng nhập -> đóng tiến trình đó
        if p and p.poll() is None:
            p.terminate()
        store.x("DELETE FROM accounts WHERE id=?", (aid,))
        if acc:     # ghi lại để biết đã xoá gì (thư mục data/accounts/<id> + hồ sơ trình duyệt vẫn giữ)
            plat = "TikTok" if acc["platform"] == "tiktok" else "Facebook"
            store.log(f"Đã xoá tài khoản {plat} #{aid} '{acc['name']}' khỏi tool "
                      f"(dữ liệu đăng nhập vẫn giữ ở data/accounts/{aid})")
        return RedirectResponse("/accounts", 303)

    # ---------------- Kênh: tổng quan + cài đặt kênh (1 trang, nhiều tab) ----------------
    @app.get("/pages/{pid}", response_class=HTMLResponse)
    def page_view(request: Request, pid: int, st: str = "", q: str = "", pg: int = 1, sort: str = ""):
        """Bấm tên kênh ở menu: phần chính = video của kênh (lọc st / tìm q / trang pg) + cột phải nhịp đăng, hôm nay,
        nguồn, nhật ký. Cài đặt kênh = hộp nổi trên nền mờ (#chset nạp /pages/<id>/settings, nút bánh răng); link cũ ?tab=lich / #lich
        mở cửa sổ đó ở tab tương ứng (script trong page.html)."""
        ctx = _page_ctx(pid)
        if not ctx:         # kênh đã bị xoá / tab cũ -> về danh sách, không lỗi 500
            return RedirectResponse("/accounts", 303)
        from . import plan
        ctx["vids"] = plan.channel_videos(store, pid, st, q, pg, sort=sort)
        return render(request, "page.html", **ctx)

    @app.get("/pages/{pid}/settings", response_class=HTMLResponse)
    def page_settings_view(request: Request, pid: int):
        """Trang Cài đặt kênh (ch_settings.html; kế hoạch UI/UX đợt D — trước là hộp nổi). Tab: ?tab=lich hoặc #lich."""
        ctx = _page_ctx(pid)
        if not ctx:
            return RedirectResponse("/channels", 303)
        _backfill_vi(ctx["sources"])
        return render(request, "ch_settings.html", **ctx)

    _vi_tried: set[int] = set()

    def _backfill_vi(sources) -> None:
        """Nguồn từ khoá tiếng Trung chưa có nghĩa tiếng Việt (thêm trước 0.5.12 / gõ thẳng tiếng Trung) -> dịch ở luồng
        nền rồi lưu params.vi (trang tự vẽ lại nhờ cập nhật trực tiếp). Mỗi nguồn thử 1 lần / lần chạy app."""
        from .. import keywords
        todo = []
        for src in sources:
            prm = json.loads(src["params"] or "{}")
            if src["kind"] == "keyword" and not prm.get("vi") and keywords.is_chinese(src["value"])                     and src["id"] not in _vi_tried:
                _vi_tried.add(src["id"])
                todo.append((src["id"], src["value"]))
        if not todo:
            return

        def run():
            cfg = _sub_cfg()
            for sid, val in todo:
                vi = keywords.to_vi(val, cfg)["vi"]
                row = store.one("SELECT value, params FROM sources WHERE id=?", (sid,))
                if not vi or not row or row["value"] != val:
                    continue
                prm = json.loads(row["params"] or "{}")
                if not prm.get("vi"):
                    prm["vi"] = vi[:120]
                    store.x("UPDATE sources SET params=? WHERE id=?", (json.dumps(prm, ensure_ascii=False), sid))
        threading.Thread(target=run, daemon=True, name="kw-vi").start()

    @app.post("/pages/{pid}/settings/open")
    def page_settings_open(pid: int, tab: str = ""):
        """App desktop: mở / đưa lên cửa sổ Cài đặt kênh (204). Trình duyệt thường: 404 -> trang tự window.open."""
        page = store.one("SELECT name FROM pages WHERE id=?", (pid,))
        if not page or not getattr(app.state, "open_window", None):
            return Response(status_code=404)
        tab = tab if re.fullmatch(r"[a-z]{1,12}", tab or "") else ""
        try:
            app.state.open_window(f"chset{pid}", f"/pages/{pid}/settings" + (f"?tab={tab}" if tab else ""),
                                  f"Cài đặt kênh · {page['name']} · dytool", (1200, 860))
        except Exception as e:      # noqa: BLE001
            print("Không mở được cửa sổ Cài đặt kênh:", e, flush=True)
            return Response(status_code=404)
        return Response(status_code=204)

    def _page_ctx(pid: int) -> dict | None:
        """Dữ liệu chung của trang kênh + cửa sổ Cài đặt kênh."""
        page = store.one("SELECT p.*, a.name acc_name FROM pages p JOIN accounts a ON a.id=p.account_id "
                         "WHERE p.id=?", (pid,))
        if not page:
            return None
        from . import plan
        s = store.page_settings(page)
        sources = store.q("SELECT * FROM sources WHERE page_id=? ORDER BY id", (pid,))
        mirror = store.q("SELECT c.*, p.name dst_name FROM crossposts c JOIN pages p ON p.id=c.dst_page_id "
                         "WHERE c.src_page_id=? ORDER BY c.updated_at DESC LIMIT 10", (pid,))
        others = store.q("SELECT id, name, platform FROM pages WHERE id<>? ORDER BY platform, id", (pid,))
        week_n = store.one("SELECT COUNT(*) n FROM videos WHERE page_id=? AND status IN ('schedule_pending','scheduled') "
                           "AND scheduled_at BETWEEN ? AND ?", (pid, int(time.time()), int(time.time()) + 7 * 86400))["n"]
        # đăng kèm: Page này đăng kèm sang kênh TikTok nào / kênh TikTok này nhận đăng kèm từ Page nào
        mirror_to = None
        if page["platform"] != "tiktok" and int(s.get("tiktok_mirror") or 0):
            mirror_to = store.one("SELECT id, name FROM pages WHERE id=?", (int(s["tiktok_mirror"]),))
        mirrored_by = [r for r in store.q("SELECT * FROM pages WHERE platform<>'tiktok'")
                       if int(store.page_settings(r).get("tiktok_mirror") or 0) == pid]
        o = plan.channel_overview(store, store.page_settings, pid)
        return dict(page=page, s=s, sources=sources, o=o,
                    stats=o["counts"], json=json, tiktoks=store.tiktok_channels(), mirror=mirror,
                    others=others, week_n=week_n, month_n=o["month_n"], mirror_to=mirror_to,
                    mirrored_by=mirrored_by, color=plan.colors(store).get(pid, plan.PALETTE[0]))

    @app.post("/crossposts/{src}/{dst}/{vid}/retry")
    def crosspost_retry(src: int, dst: int, vid: str):
        cp = store.one("SELECT * FROM crossposts WHERE video_id=? AND src_page_id=? AND dst_page_id=?", (vid, src, dst))
        if not cp or cp["status"] != "failed":
            return HTMLResponse('<span class="pill">Không còn ở trạng thái lỗi — tải lại trang</span>')
        # giờ hẹn đã qua -> đăng ngay khi tới lượt (giữ giờ cũ thì worker lại coi là quá giờ)
        when = cp["scheduled_at"] if cp["scheduled_at"] and cp["scheduled_at"] > time.time() + 25 * 60 else None
        store.set_crosspost(vid, src, dst, status="pending", error=None, scheduled_at=when)
        return HTMLResponse('<span class="pill info">Chờ đăng lại</span>')

    def _slot_list(text: str) -> list[str] | None:
        """"7:00; 19:30" -> ["07:00", "19:30"] (bỏ trùng, xếp theo giờ). Có mục sai (25:00, 07:60, abc) -> None."""
        out = set()
        for t in text.replace(";", ",").split(","):
            t = t.strip()
            if not t:
                continue
            try:
                h, m = (int(x) for x in t.split(":"))
            except ValueError:
                return None
            if not (0 <= h <= 23 and 0 <= m <= 59):
                return None
            out.add(f"{h:02d}:{m:02d}")
        return sorted(out)

    @app.post("/pages/{pid}/settings")
    async def page_save(request: Request, pid: int):
        from ..store import parse_number
        form = await request.form()
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        if not page:
            return RedirectResponse("/accounts", 303)
        s = store.page_settings(page)
        bad = []
        for k, default in DEFAULT_PAGE_SETTINGS.items():
            if k in ("hflip", "tpl"):
                continue                      # sửa trong cửa sổ Mẫu edit (POST /pages/<id>/tpl), không có ô trong form
            if isinstance(default, bool):
                s[k] = form.get(k) == "on"
            elif k in form:
                v = form.get(k)
                if isinstance(default, (int, float)):
                    if str(v).strip() == "":
                        continue                      # ô số để trống -> giữ giá trị cũ
                    try:
                        s[k] = parse_number(v, default)
                    except ValueError:
                        bad.append(k)
                        continue
                    if s[k] < 0 <= default:         # số âm vô nghĩa ở ô số thường (like, phút, bài / ngày…); ô mặc định
                        bad.append(k)               # âm (dub_orig_db: giọng gốc nhỏ đi N dB) thì âm là đúng
                elif k == "schedule_slots":
                    slots = _slot_list(str(v))
                    if slots is None:
                        bad.append("khung giờ (dạng 07:00, 19:30 — giờ 0–23, phút 0–59)")
                    else:
                        s[k] = ", ".join(slots)
                elif k in ("block_authors", "block_words") and f"orig_{k}" in form:
                    # danh sách chặn còn được thêm từ nơi khác (nút Chặn tác giả ở hộp video, Gợi ý nguồn) trong lúc
                    # hộp Cài đặt kênh đang mở: giữ các dòng thêm ngoài form, không ghi đè bằng bản cũ trong ô
                    lines = lambda x: [ln.strip() for ln in str(x or "").splitlines() if ln.strip()]
                    mine, orig = lines(v), set(lines(form.get(f"orig_{k}")))
                    extra = [ln for ln in lines(s.get(k)) if ln not in orig and ln not in mine]
                    s[k] = "\n".join(mine + extra)
                else:
                    s[k] = v
        auto = request.headers.get("HX-Request") == "true"      # tự lưu khi sửa (trang kênh mới)
        if bad:
            # không lưu gì cả, báo đúng ô sai (trước đây: lỗi 500, người dùng không thấy gì và mất thay đổi)
            if auto:
                return PlainTextResponse("Chưa lưu — ô sau không hợp lệ: " + ", ".join(bad), 400)
            from urllib.parse import quote
            return RedirectResponse(f"/pages/{pid}/settings?tab=lich&bad={quote(','.join(bad))}", 303)
        store.save_page_settings(pid, s)
        # bật / tắt kênh KHÔNG còn trong form (nhãn trạng thái = nút, POST /pages/<id>/toggle) — đừng đọc "enabled"
        # ở đây: ô không có trong form = tắt kênh mỗi lần tự lưu
        if auto:
            # kèm phần trang đổi theo cài đặt (hx-swap-oob): nhãn Đang chạy / tắt, ô tóm tắt, chấm kênh ở menu
            from . import plan
            fresh = store.one("SELECT * FROM pages WHERE id=?", (pid,))
            return render(request, "_ch_saved.html", page=fresh, s=store.page_settings(fresh),
                          ch=next((c for c in plan.nav_pages(store) if c["id"] == pid), None),
                          saved_at=vn_fmt(time.time(), "%H:%M:%S"))
        store.log(f"Đã lưu cài đặt Page #{pid}", page_id=pid)
        return RedirectResponse(f"/pages/{pid}/settings?saved=1&tab=lich", 303)

    @app.post("/pages/{pid}/toggle", response_class=HTMLResponse)
    def page_toggle(request: Request, pid: int):
        """Bật / tắt nhanh 1 kênh (công tắc ở menu trái, trang Tất cả kênh). Phản hồi = các phần hx-swap-oob."""
        from urllib.parse import urlparse
        from . import plan
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        if not page:
            return PlainTextResponse("Không thấy kênh này", 404)
        new = 0 if page["enabled"] else 1
        store.x("UPDATE pages SET enabled=? WHERE id=?", (new, pid))
        store.log(f"{'Bật' if new else 'Tắt'} kênh {page['name']}", page_id=pid)
        path = urlparse(request.headers.get("HX-Current-URL", "")).path
        rows = plan.channel_list(store, store.page_settings, only=pid) if path == "/channels" else []
        return render(request, "_ch_toggle.html", ch=next(c for c in plan.nav_pages(store) if c["id"] == pid),
                      on=path in (f"/pages/{pid}", f"/pages/{pid}/settings"), page=store.one("SELECT * FROM pages WHERE id=?", (pid,)),
                      row=rows[0] if rows else None, oob=True)

    from .editor_routes import register as _reg_editor
    _reg_editor(app, store, data, render)
    from .suggest_routes import register as _reg_suggest     # gợi ý nguồn (srcsuggest.py) ở Cài đặt kênh › Nguồn & lọc
    _reg_suggest(app, store, render)

    @app.get("/guide", response_class=HTMLResponse)
    def guide(request: Request):
        """Trang Hướng dẫn: các bước thiết lập lần đầu (tự đánh dấu theo trạng thái thật) + hướng dẫn theo chủ đề.
        Chỉ đọc nhanh: ai.ready() / voice_model.ready() dùng kết quả nhớ / chỉ xem file — không đứng chờ tiến trình ngoài."""
        from .. import ai, voice_model
        from ..cookies import cookie_status
        n = lambda sql: store.one(sql)["n"]
        steps = [
            {"key": "ai", "done": ai.ready(), "title": "Cài và đăng nhập AI",
             "sub": "Claude, Codex hoặc Antigravity CLI — đăng nhập bằng tài khoản, không cần API key. AI dịch phụ đề, "
                    "lồng tiếng và từ khoá.", "href": "/accounts#ai", "btn": "Mở Tài khoản › AI"},
            {"key": "douyin", "done": cookie_status(cfg["douyin"].get("cookie", ""))["logged_in"],
             "title": "Đăng nhập Douyin", "sub": "Quét mã QR bằng app Douyin trong cửa sổ mở ra — cần để tìm và tải video.",
             "href": "/accounts#douyin", "btn": "Đăng nhập Douyin"},
            {"key": "acc", "done": n("SELECT COUNT(*) n FROM accounts WHERE status='da_dang_nhap'") > 0,
             "title": "Thêm tài khoản Facebook / TikTok",
             "sub": "Bấm Đăng nhập, tự đăng nhập trong cửa sổ trình duyệt riêng — dytool tự tìm các Page của bạn.",
             "href": "/accounts", "btn": "Mở Tài khoản"},
            {"key": "src", "done": n("SELECT COUNT(*) n FROM sources") > 0, "title": "Thêm nguồn video cho kênh",
             "sub": "Từ khoá tiếng Việt (tự dịch sang tiếng Trung) hoặc link kênh Douyin — mỗi dòng 1 nguồn.",
             "href": "/channels", "btn": "Chọn kênh"},
            {"key": "on", "done": n("SELECT COUNT(*) n FROM pages WHERE enabled=1") > 0, "title": "Bật kênh",
             "sub": "Chỉnh mẫu edit, giọng đọc, khung giờ đăng ở trang kênh › Cài đặt rồi bật kênh: "
                    "bấm nhãn Đang tắt cạnh tên kênh, hoặc ở trang Kênh.",
             "href": "/channels", "btn": "Mở Kênh"},
            {"key": "voice", "done": voice_model.ready(), "title": "Tải model giọng nói", "optional": True,
             "sub": "Để đọc văn bản, lồng tiếng, đổi giọng — 3,3 GB, tải 1 lần.", "href": "/voicestudio?tab=server", "btn": "Mở Giọng nói"},
            {"key": "run", "done": bool(worker.running), "title": "Bật Chạy tự động",
             "sub": "Bấm thanh dưới đáy cửa sổ, rồi bật công tắc Chạy tự động: dytool tự quét, tải, edit, lồng tiếng rồi đưa video vào Chờ duyệt.",
             "href": None, "btn": None},
            {"key": "review", "done": n("SELECT COUNT(*) n FROM videos WHERE status IN "
                                        "('approved','publish_now','schedule_pending','scheduled','uploaded')") > 0,
             "title": "Duyệt video đầu tiên", "sub": "Trang Tổng quan → bấm 1 video chờ duyệt → sửa caption → Duyệt.",
             "href": "/reup#cho-duyet", "btn": "Mở Tổng quan"},
        ]
        # 2 nhóm: dùng chung (AI, giọng nói) và Reup (chỉ khi khu đang bật)
        common = sorted((s for s in steps if s["key"] in ("ai", "voice")), key=lambda s: bool(s.get("optional")))
        steps = [{**s, "grp": "dytool"} for s in common] + (
            [{**s, "grp": "Reup"} for s in steps if s["key"] not in ("ai", "voice")] if _areas.on("reup") else [])
        need = [s for s in steps if not s.get("optional")]
        return render(request, "guide.html", steps=steps, done_n=sum(s["done"] for s in need), total=len(need))

    @app.get("/channels", response_class=HTMLResponse)
    def channels(request: Request):
        from . import plan
        return render(request, "channels.html", rows=plan.channel_list(store, store.page_settings))

    @app.post("/pages/{pid}/pin", response_class=HTMLResponse)
    def page_pin(request: Request, pid: int):
        """Ghim / bỏ ghim kênh lên menu trái (trang Kênh). Phản hồi: dòng kênh + khối ghim ở menu (hx-swap-oob)."""
        from urllib.parse import urlparse
        from . import plan
        if not store.one("SELECT id FROM pages WHERE id=?", (pid,)):
            return PlainTextResponse("Không thấy kênh này", 404)
        try:
            plan.set_pin(pid, pid not in plan.pins())
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        path = urlparse(request.headers.get("HX-Current-URL", "")).path
        rows = plan.channel_list(store, store.page_settings, only=pid)
        return render(request, "_ch_pin.html", row=rows[0] if rows else None, cur=path)

    @app.post("/pages/{pid}/copy-settings")
    def copy_settings(request: Request, pid: int, to: int = Form(...), with_sources: str = Form(None)):
        """Sao chép cài đặt kênh (lịch, edit, giọng, caption, lọc) sang kênh khác. Không chép đăng kèm TikTok / nhóm
        (riêng từng Page) và Tự đăng / Tự lên lịch."""
        src = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        dst = store.one("SELECT * FROM pages WHERE id=?", (to,))
        if not src or not dst or src["id"] == dst["id"]:
            return PlainTextResponse("Chọn 1 kênh khác để chép sang", 400)
        s, d = store.page_settings(src), store.page_settings(dst)
        for k, v in s.items():
            # không chép: đăng kèm / nhóm (riêng từng Page) và chế độ tự đăng / tự lên lịch (bật nhầm sang kênh khác
            # = video kênh đó tự đăng không qua duyệt — người dùng tự bật ở từng kênh)
            if k not in ("tiktok_mirror", "share_groups", "group_text", "auto_publish", "auto_schedule"):
                d[k] = v
        store.save_page_settings(to, d)
        n = 0
        if with_sources == "on":
            have = {(r["kind"], r["value"]) for r in store.q("SELECT kind, value FROM sources WHERE page_id=?", (to,))}
            for r in store.q("SELECT * FROM sources WHERE page_id=?", (pid,)):
                if (r["kind"], r["value"]) not in have:
                    store.x("INSERT INTO sources(page_id, kind, value, params, enabled) VALUES (?,?,?,?,?)",
                            (to, r["kind"], r["value"], r["params"], r["enabled"]))
                    n += 1
        store.log(f"Chép cài đặt {src['name']} -> {dst['name']}" + (f" (+{n} nguồn)" if n else ""), page_id=to)
        if request.headers.get("HX-Request") == "true":
            # trong hộp / tab Cài đặt kênh: ở lại kênh đang mở + thông báo (chuyển sang cài đặt kênh đích làm tab mang
            # tên + mã kênh nguồn nhưng nội dung kênh đích)
            msg = f"Đã chép cài đặt sang {dst['name']}" + (f" (+{n} nguồn)" if n else "")
            return Response("", 204, headers={"HX-Trigger": json.dumps({"dy-note": msg})})
        return RedirectResponse(f"/pages/{to}/settings?copied={pid}&tab=lich", 303)

    def _keyword(kind: str, value: str, zh: str, params: dict):
        """Từ khoá tiếng Việt -> tìm Douyin bằng cụm tiếng Trung (keywords.translate, dùng lại kết quả lúc xem trước).
        zh = cụm người dùng chọn ở phần xem trước. Trả (từ khoá lưu vào nguồn, lỗi). Giữ câu gốc ở params['vi']."""
        from .. import keywords
        value = " ".join(value.split())
        params.pop("vi", None)
        if kind == "keyword" and keywords.is_chinese(value):
            # gõ sẵn tiếng Trung: cụm tối ưu (AI) hoặc cụm người dùng chọn ở phần xem trước (gồm chữ gốc); lưu nghĩa
            # tiếng Việt của cụm cuối cùng để hiện cạnh nguồn (dịch lỗi thì thôi, không chặn)
            pick = " ".join((zh or "").split())
            if not keywords.is_chinese(pick):
                pick = keywords.translate(value, _sub_cfg())["zh"] or keywords.tidy(value) or value
            vi = keywords.to_vi(pick, _sub_cfg())["vi"]
            if vi:
                params["vi"] = vi[:120]
            return pick[:120], None
        if kind == "channel":
            # kiểm tra ngay lúc thêm (trước: link sai vẫn lưu, tới lượt quét mới báo lỗi — soát 2026-12-05)
            from ..douyin import DouyinError, sec_uid_from_url
            try:
                sec_uid_from_url(value)
            except DouyinError:
                return None, f"'{value[:80]}' không phải link kênh Douyin — cần dạng douyin.com/user/…"
            return value, None
        if not value:
            return value, None
        pick = " ".join((zh or "").split())
        if not keywords.is_chinese(pick):
            r = keywords.translate(value, _sub_cfg())
            if not r["zh"]:
                return None, f"Chưa dịch được '{value}' sang tiếng Trung ({r['error'][:120]}) — nhập thẳng từ khoá tiếng Trung"
            pick = r["zh"]
        params["vi"] = value[:120]
        return pick[:120], None

    MAX_SOURCE_LINES = 50

    def _source_lines(value: str) -> list[str]:
        """Ô thêm nguồn: mỗi dòng = 1 nguồn (bỏ dòng trống, dòng trùng; tối đa MAX_SOURCE_LINES)."""
        out = []
        for line in (value or "").splitlines():
            line = " ".join(line.split())
            if line and line not in out:
                out.append(line)
        return out[:MAX_SOURCE_LINES]

    def _zh_map(zh: list[str], zh_src: list[str]) -> dict:
        """Cụm tiếng Trung người dùng chọn ở phần xem trước, theo dòng (zh_src[i] -> zh[i])."""
        return {" ".join(s.split()): z for s, z in zip(zh_src, zh)}

    def _source_params(kind: str, max_results, sort_type) -> dict:
        """Quét mọi thời gian (không lọc ngày đăng): kênh = mọi video; từ khoá = N video, mặc định nhiều like (hot).
        Ô số sai (chữ, trống) -> giá trị mặc định, không lỗi 422."""
        if kind == "channel":
            return {}
        try:
            mr = int(str(max_results).strip())
        except ValueError:
            mr = 50
        try:
            st = int(str(sort_type).strip())
        except ValueError:
            st = 1
        return {"max_results": max(5, min(mr, 500)), "sort_type": st if st in (0, 1, 2) else 1}

    def _warm_translate(kind: str, lines: list[str], picked: dict) -> None:
        """Dịch song song các dòng chưa có bản xem trước (keywords.translate nhớ kết quả) — 20 dòng không phải chờ nối tiếp."""
        from .. import keywords
        if kind != "keyword":
            return
        todo = [x for x in lines if keywords.is_chinese(x) or not keywords.is_chinese(picked.get(x, ""))]
        if len(todo) > 1:
            from concurrent.futures import ThreadPoolExecutor
            cfg = _sub_cfg()
            # tiếng Việt / tiếng Trung -> cụm tìm tối ưu (translate); tiếng Trung thêm nghĩa tiếng Việt (to_vi)
            def one(x):
                r = keywords.translate(x, cfg)
                if keywords.is_chinese(x) and r["zh"]:
                    keywords.to_vi(r["zh"], cfg)
            with ThreadPoolExecutor(4) as ex:
                list(ex.map(one, todo))

    @app.get("/partials/kw-translate", response_class=HTMLResponse)
    def kw_translate(request: Request, value: str = "", kind: str = "keyword", uid: str = "new"):
        """Xem trước lúc gõ (mỗi dòng 1 hộp): từ khoá tiếng Việt sẽ được tìm trên Douyin bằng cụm tiếng Trung nào;
        từ khoá tiếng Trung nghĩa tiếng Việt là gì (keywords.to_vi)."""
        from .. import keywords
        import re
        uid = uid if re.fullmatch(r"[\w-]{1,20}", uid) else "new"
        # link (kênh douyin.com/user/…) không phải từ khoá: không đem đi dịch (AI / Google chờ ~36 s rồi lỗi)
        lines = [x for x in _source_lines(value) if not re.match(r"(?i)(https?://|www\.|\S*douyin\.com/)", x)]
        if kind != "keyword" or not lines:
            return HTMLResponse("")
        _warm_translate(kind, lines, {})
        cfg = _sub_cfg()
        items = []
        for x in lines:
            r = dict(keywords.translate(x, cfg))
            if keywords.is_chinese(x) and r["zh"]:
                r["vi"] = keywords.to_vi(r["zh"], cfg)["vi"]     # gõ tiếng Trung: kèm nghĩa tiếng Việt của cụm chính
            items.append((x, r))
        return render(request, "_kw_preview.html", items=items, uid=uid)

    @app.post("/pages/{pid}/sources")
    def add_source(pid: int, kind: str = Form(...), value: str = Form(...), max_results: str = Form("50"),
                   sort_type: str = Form("1"), zh: list[str] = Form([]), zh_src: list[str] = Form([])):
        """Mỗi dòng của ô nhập = 1 nguồn. Dòng trùng nguồn đã có thì bỏ qua; dòng dịch lỗi ghi nhật ký kênh."""
        if kind not in ("keyword", "channel"):
            return PlainTextResponse("Loại nguồn không hợp lệ", 400)
        lines = _source_lines(value)
        if not lines:
            return PlainTextResponse("Nhập ít nhất 1 từ khoá hoặc link kênh", 400)
        total = len({" ".join(x.split()) for x in value.splitlines() if x.strip()})
        if total > MAX_SOURCE_LINES:
            return PlainTextResponse(f"Tối đa {MAX_SOURCE_LINES} dòng mỗi lần — bạn dán {total} dòng. Chia làm nhiều lần.",
                                     400)
        picked = _zh_map(zh, zh_src)
        _warm_translate(kind, lines, picked)
        have = {r["value"] for r in store.q("SELECT value FROM sources WHERE page_id=? AND kind=?", (pid, kind))}
        added, errors = [], []
        for line in lines:
            params = _source_params(kind, max_results, sort_type)
            val, err = _keyword(kind, line, picked.get(line, ""), params)
            if err:
                errors.append(err)
                continue
            if val in have:
                continue
            have.add(val)
            store.x("INSERT INTO sources(page_id, kind, value, params) VALUES (?,?,?,?)",
                    (pid, kind, val, json.dumps(params, ensure_ascii=False)))
            added.append(f"'{params['vi']}' → '{val}'" if params.get("vi") else f"'{val}'")
        if errors and not added:
            return PlainTextResponse("\n".join(errors[:5]), 400)
        if added:
            store.log(f"Thêm {len(added)} nguồn: " + ", ".join(added)[:900], page_id=pid)
        for e in errors:
            store.log(f"Không thêm được nguồn: {e}", "error", page_id=pid)
        return RedirectResponse(f"/pages/{pid}/settings?tab=nguon", 303)

    @app.post("/sources/{sid}/update")
    def update_source(sid: int, kind: str = Form(...), value: str = Form(...), max_results: str = Form("50"),
                      sort_type: str = Form("1"), enabled: str = Form(None),
                      zh: list[str] = Form([]), zh_src: list[str] = Form([])):
        row = store.one("SELECT page_id FROM sources WHERE id=?", (sid,))
        if not row:
            return RedirectResponse("/accounts", 303)
        if kind not in ("keyword", "channel"):
            return PlainTextResponse("Loại nguồn không hợp lệ", 400)
        params = _source_params(kind, max_results, sort_type)
        value = " ".join(value.split())
        value, err = _keyword(kind, value, _zh_map(zh, zh_src).get(value, ""), params)
        if err:
            return PlainTextResponse(err, 400)
        store.x("UPDATE sources SET kind=?, value=?, params=?, enabled=? WHERE id=?",
                (kind, value, json.dumps(params, ensure_ascii=False), 1 if enabled == "on" else 0, sid))
        store.log(f"Đã sửa nguồn '{params.get('vi') or value}'", page_id=row["page_id"])
        return RedirectResponse(f"/pages/{row['page_id']}/settings?saved=1&tab=nguon", 303)

    @app.post("/sources/{sid}/toggle")
    def toggle_source(sid: int):
        row = store.one("SELECT page_id FROM sources WHERE id=?", (sid,))
        if not row:
            return RedirectResponse("/accounts", 303)
        store.x("UPDATE sources SET enabled=1-enabled WHERE id=?", (sid,))
        return RedirectResponse(f"/pages/{row['page_id']}/settings?tab=nguon", 303)

    @app.post("/sources/{sid}/delete")
    def del_source(sid: int):
        row = store.one("SELECT page_id FROM sources WHERE id=?", (sid,))
        if not row:         # bấm Xoá 2 lần / tab cũ
            return RedirectResponse("/accounts", 303)
        store.x("DELETE FROM sources WHERE id=?", (sid,))
        return RedirectResponse(f"/pages/{row['page_id']}/settings?tab=nguon", 303)

    @app.post("/videos/{pid}/{vid}/dismiss-missing")
    def dismiss_missing(pid: int, vid: str):
        """Đã kiểm tra trên nền tảng: bỏ cảnh báo 'không thấy bài' (giữ trạng thái Đã đăng)."""
        store.set_video_if(vid, pid, expect=("uploaded",), error=None)
        return HTMLResponse('<span class="small muted">Đã bỏ cảnh báo</span>')

    @app.post("/pages/{pid}/fetch-links")
    def fetch_links_now(pid: int):
        """Nút "Lấy link bài": đọc ngay danh sách bài của kênh (luồng nền, chờ việc nặng đang chạy xong)."""
        def run():
            with worker._busy:
                try:
                    if not worker.fetch_links(pid):
                        store.log("Lấy link bài: chưa thấy bài nào khớp", page_id=pid)
                except Exception as e:
                    store.log(f"Lấy link bài lỗi: {e}", "error", pid)
        threading.Thread(target=run, daemon=True).start()
        return HTMLResponse('<span class="small muted">Đang lấy link bài… tự hiện khi xong</span>')

    @app.post("/pages/{pid}/scan")
    def scan_now(pid: int, request: Request):
        """Nút "Quét nguồn ngay": quét cả khi chạy tự động đang tắt (luồng việc bấm tay) / kênh đang tắt.
        Bấm trong app (htmx) -> trả thông báo ngay (dy-note), không tải lại trang."""
        page = store.one("SELECT name FROM pages WHERE id=?", (pid,))
        if not page:
            return PlainTextResponse("Không có kênh này", 404)
        try:
            r = worker.scan_now(pid)
        except RuntimeError as e:
            return PlainTextResponse(str(e), 400)
        store.log(f"[{page['name']}] Bấm quét nguồn ngay" + (" — chờ việc đang chạy xong" if r == "queued" else ""),
                  page_id=pid)
        if request.headers.get("HX-Request"):
            msg = (f"Đã xếp hàng quét nguồn {page['name']} — chờ việc đang chạy xong" if r == "queued"
                   else f"Đang quét nguồn {page['name']} — xem tiến trình ở thẻ Chạy tự động")
            return Response("", headers={"HX-Trigger": json.dumps({"dy-note": msg})})
        return RedirectResponse(f"/pages/{pid}", 303)

    # ---------------- Duyệt (trên trang Hôm nay, trong hộp xem trước video) ----------------
    def review_list(page: int | None = None, only_review: bool = False) -> list[dict]:
        """Video chờ duyệt + video ĐÃ DUYỆT (kênh bật "Tự đăng") nhưng chưa gửi lên nền tảng — vẫn đổi giờ / giữ lại /
        bỏ được. Chờ duyệt trước, nhiều tim trước. only_review: chỉ video chờ duyệt (danh sách duyệt lần lượt, "2 / 5")."""
        sts = ("review",) if only_review else ("review",) + QUEUED
        sql = ("SELECT v.*, p.name page_name, p.platform, p.enabled page_enabled FROM videos v JOIN pages p ON p.id=v.page_id "
               f"WHERE v.status IN ({','.join('?' * len(sts))})" + (" AND v.page_id=?" if page else "") +
               " ORDER BY v.status!='review', v.likes DESC, v.updated_at DESC")
        rows = [dict(r) for r in store.q(sql, sts + ((page,) if page else ()))]
        for r in rows:
            r["key"] = f"{r['page_id']}:{r['id']}"
        if only_review:      # duyệt lần lượt: bỏ video chưa có bản edit (hộp không duyệt được -> ngõ cụt)
            rows = [r for r in rows if (data / "edited" / f"p{r['page_id']}_{r['id']}.mp4").is_file()]
        return rows

    def review_next(pid: int, vid: str, seq: str, before: list[str]) -> str:
        """Video chờ duyệt kế tiếp để hộp duyệt tự mở sau khi duyệt / bỏ: video đứng SAU video này trong danh sách lúc
        trước khi bấm (before), vòng lại đầu; video mới vào hàng chờ xếp cuối. seq = "0" (mọi kênh) hoặc id kênh."""
        now = [r["key"] for r in review_list(int(seq) if seq.isdecimal() and seq != "0" else None, only_review=True)]
        key = f"{pid}:{vid}"
        i = before.index(key) if key in before else -1
        order = before[i + 1:] + before[:max(i, 0)] + [k for k in now if k not in before]
        return next((k for k in order if k in now and k != key), "")

    @app.get("/review")
    def review_old(v: str = ""):
        """Trang Hộp duyệt cũ đã bỏ: duyệt ngay trên trang Hôm nay (hộp xem trước video). Link cũ -> mở đúng video."""
        import re
        return RedirectResponse("/reup?v=" + v if re.fullmatch(r"\d+:\d{6,30}", v) else "/reup#cho-duyet", 303)

    def review_ctx(pid: int) -> dict:
        """Dữ liệu cho khối duyệt dùng chung (_review_form.html): khung giờ trống kế tiếp, giờ gợi ý, kênh đăng kèm.
        Dùng ở Hộp duyệt và hộp xem trước video."""
        pg = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        s = store.page_settings(pg)
        slot = store.next_free_slot(pid, s["schedule_slots"], int(s["max_posts_per_day"]))
        mirror = None
        if int(s.get("tiktok_mirror") or 0):
            mirror = store.one("SELECT name FROM pages WHERE id=?", (int(s["tiktok_mirror"]),))
        return {"slot": slot, "slot_label": vn_fmt(slot, "%H:%M %d/%m") if slot else None, "mirror": mirror,
                "auto_pub": bool(s.get("auto_publish")),
                "suggest": suggest_slot(pid)}

    @app.post("/review/act")
    def review_act(request: Request, pid: int = Form(...), vid: str = Form(...), mode: str = Form("slot"), when: str = Form(""),
                   caption: str = Form(None), page: str = Form(""), nxt: str = Form(""), act: str = Form(""),
                   ret: str = Form(""), seq: str = Form("")):
        """Nút Duyệt / Bỏ ở Hộp duyệt. mode: slot = khung giờ trống tiếp theo, approve = theo cài đặt kênh,
        now = đăng ngay, at = giờ tự chọn, reject = bỏ. Xong -> mở video kế tiếp.
        ret=view: gửi từ hộp xem trước video (trang kênh / Video / Lịch) -> trả lại hộp đó đã cập nhật, không rời trang."""
        import datetime as dt
        from urllib.parse import urlencode
        from ..store import vn_ts
        if act in ("reject", "hold"):
            mode = act
        fields = {"caption": caption} if caption is not None else {}
        msg = ""
        # video đã tự duyệt nhưng chưa gửi lên nền tảng cũng đổi được; worker đang đăng ('uploading') thì không
        allowed = ("review",) + QUEUED
        prev = store.one("SELECT status, scheduled_at FROM videos WHERE id=? AND page_id=?", (vid, pid))
        before = ([r["key"] for r in review_list(int(seq) if seq != "0" else None, only_review=True)]
                  if seq.isdecimal() else [])
        new = "schedule_pending"
        if mode in ("slot", "at"):
            if mode == "slot":
                pg = store.one("SELECT * FROM pages WHERE id=?", (pid,))
                s = store.page_settings(pg) if pg else {}
                ts = store.next_free_slot(pid, s.get("schedule_slots", ""), int(s.get("max_posts_per_day", 1))) if pg else None
                if ts is None:
                    return PlainTextResponse("Kênh không còn khung giờ trống trong 30 ngày — chọn Đăng theo cài đặt kênh "
                                             "hoặc tự chọn giờ", 400)
            else:
                try:
                    ts = vn_ts(dt.datetime.strptime(when, "%Y-%m-%dT%H:%M"))
                except ValueError:
                    return PlainTextResponse("Chưa chọn đủ ngày và giờ đăng", 400)
                if ts < time.time() + 20 * 60:
                    return PlainTextResponse("Giờ đăng phải sau ít nhất 20 phút nữa", 400)
            ok = store.set_video_if(vid, pid, allowed, status="schedule_pending", scheduled_at=ts, error=None, **fields)
            msg = f"Đã lên lịch {vn_fmt(ts)}"
            if ok:
                store.x("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'", (vid, pid))
                store.log(f"Duyệt + lên lịch {vid} lúc {vn_fmt(ts)}", page_id=pid)
        else:
            new = {"approve": "approved", "now": "publish_now", "reject": "rejected", "hold": "review"}.get(mode)
            if not new:
                return PlainTextResponse("Thao tác không hợp lệ", 400)
            ok = store.set_video_if(vid, pid, allowed, status=new, scheduled_at=None, error=None, **fields)
            msg = {"approved": "Đã duyệt — đăng theo cài đặt kênh", "publish_now": "Đã duyệt — đăng ngay",
                   "rejected": "Đã bỏ video", "review": "Đã giữ lại — video chờ bạn duyệt, chưa đăng"}[new]
            if ok and new == "review":
                nxt = f"{pid}:{vid}"         # ở lại video này để duyệt
            if ok and new in ("rejected", "review"):
                store.x("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'", (vid, pid))
        if not ok:
            msg = "Video không còn ở Hộp duyệt (tool đang / đã đăng, hoặc đã được xử lý)"
        if ret == "view" and request.headers.get("HX-Request"):
            # Hoàn tác (như Gmail / Superhuman) thay cho hỏi lại: trả video về đúng trạng thái + giờ cũ
            undo = ({"pid": pid, "vid": vid, "frm": new, "to": prev["status"], "at": prev["scheduled_at"] or "", "seq": seq,
                     "t": int(time.time())}
                    if ok and prev and mode != "hold" else None)
            # mở từ danh sách Chờ duyệt (seq): duyệt / bỏ xong tự mở video chờ duyệt kế tiếp; Giữ lại thì ở lại
            if ok and seq and mode != "hold":
                n = review_next(pid, vid, seq, before)
                if n:
                    npid, nvid = n.split(":")
                    return view_html(request, int(npid), nvid, msg=f"Video vừa rồi: {msg[0].lower() + msg[1:]}",
                                     msg_ok=True, seq=seq, undo=undo)
                return view_html(request, pid, vid, msg=msg, msg_ok=True, seq=seq, undo=undo, done=True)
            return view_html(request, pid, vid, msg=msg, msg_ok=ok, seq=seq, undo=undo)
        return RedirectResponse("/reup?" + urlencode({"msg": msg}) + "#cho-duyet", 303)

    @app.post("/review/undo")
    def review_undo(request: Request, pid: int = Form(...), vid: str = Form(...), frm: str = Form(...), to: str = Form(...),
                    at: str = Form(""), seq: str = Form(""), t: str = Form("0")):
        """Nút Hoàn tác sau Duyệt / Bỏ trong hộp duyệt: trả trạng thái + giờ đăng như trước. Chỉ đổi khi video VẪN ở
        trạng thái vừa đặt (worker chưa nhận đi đăng) -> không bao giờ kéo lại bài đang / đã đăng; chỉ trong 10 phút
        (nút Hoàn tác cũ để lâu không ghi đè quyết định mới hơn). Trạng thái đích chỉ là chờ duyệt / chờ đăng."""
        ok_states = ("review", "rejected") + QUEUED
        if frm not in ok_states or to not in ("review",) + QUEUED:
            return PlainTextResponse("Không hoàn tác được", 400)
        if not t.isdecimal() or time.time() - int(t) > 600:
            return PlainTextResponse("Đã quá 10 phút — không hoàn tác nữa, hãy duyệt / đổi giờ lại video này", 400)
        sched = int(at) if at.isdecimal() else None
        ok = store.set_video_if(vid, pid, (frm,), status=to, scheduled_at=sched)
        if ok:
            store.log(f"Hoàn tác {'bỏ' if frm == 'rejected' else 'duyệt'} {vid}", page_id=pid)
        return view_html(request, pid, vid, seq=seq, msg_ok=ok,
                         msg="Đã hoàn tác" if ok else "Không hoàn tác được — tool đã nhận video này đi đăng")

    # ---- Ảnh thu nhỏ của video đã edit (dải Chờ duyệt trang Hôm nay). Trước dùng <video preload=metadata>: mỗi lần trang
    # tự vẽ lại, WebView2 mở lại từng file mp4 + giải mã khung hình (40 video = 40 bộ giải mã). Giờ 1 ảnh JPG tạo 1 lần
    # bằng ffmpeg (data/thumbs, tạo lại khi bản edit mới hơn), trình duyệt giữ trong cache (?v = giờ sửa bản edit).
    _thumb_sem = threading.Semaphore(3)

    def thumb_url(pid: int, vid: str) -> str:
        try:
            return f"/media/thumb/{int(pid)}/{vid}?v={int((data / 'edited' / f'p{int(pid)}_{vid}.mp4').stat().st_mtime)}"
        except OSError:
            return ""
    tpl.env.globals["thumb_url"] = thumb_url

    @app.get("/media/thumb/{pid}/{vid}")
    def media_thumb(pid: int, vid: str):
        import re
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"\d{6,30}", vid):
            return PlainTextResponse("", 404)
        src = data / "edited" / f"p{pid}_{vid}.mp4"
        dst = data / "thumbs" / f"p{pid}_{vid}.jpg"
        try:
            src_mtime = src.stat().st_mtime
        except OSError:
            return PlainTextResponse("", 404)
        if not dst.is_file() or dst.stat().st_mtime < src_mtime:
            dst.parent.mkdir(exist_ok=True)
            tmp = dst.with_name(f"{dst.stem}.{threading.get_ident()}.tmp.jpg")
            with _thumb_sem:
                for at in ("1", "0"):          # video < 1 s: lấy khung đầu
                    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", at, "-i", str(src), "-frames:v", "1",
                                        "-vf", "scale=360:-2", "-q:v", "4", str(tmp)], capture_output=True, timeout=30)
                    if r.returncode == 0 and tmp.is_file() and tmp.stat().st_size:
                        break
            if not tmp.is_file() or not tmp.stat().st_size:
                tmp.unlink(missing_ok=True)
                return PlainTextResponse("", 404)
            os.replace(tmp, dst)
        return FileResponse(dst, media_type="image/jpeg", headers={"Cache-Control": "max-age=604800"})

    @app.get("/media/raw/{vid}")
    def media_raw(vid: str):
        """Video gốc (trước edit) để so sánh ở Hộp duyệt. Chỉ phục vụ data/raw/<số>.mp4 — không mount cả thư mục."""
        import re
        from fastapi.responses import FileResponse
        if not re.fullmatch(r"\d{6,30}", vid) or not (data / "raw" / f"{vid}.mp4").is_file():
            return PlainTextResponse("Không có video gốc", 404)
        return FileResponse(data / "raw" / f"{vid}.mp4", media_type="video/mp4")

    # ---- Xem video gốc trên Douyin trước khi tải (người dùng 2026-11-25): app chuyển tiếp luồng video, KHÔNG lưu file.
    # Link CDN của Douyin cần Referer douyin.com (trình phát trong trang không tự gửi) và hết hạn sau vài giờ.
    # Phải là luồng H.264: luồng tốt nhất Douyin trả hay là H.265 -> WebView2 chỉ phát tiếng, không hình.
    # Thử link H.264 lưu lúc quét (meta.url_h264, byte đầu ~0,3 s); chưa có (video quét trước bản này) / hết hạn
    # (403 / 404 / 410) thì lấy link H.264 mới qua backend tải (preview_url ~6 s), nhớ 30 phút; hỗ trợ Range để tua.
    _preview_urls: dict[str, tuple[str, float]] = {}
    _preview_lock = threading.Lock()
    _preview_vlocks: dict[str, threading.Lock] = {}    # 1 khoá / video: trình phát gửi vài yêu cầu cùng lúc -> chỉ lấy link 1 lần

    def _preview_url(vid: str, stored: str, force: bool = False) -> str:
        from ..douyin import DouyinError
        from .. import services
        t_ask = time.time()
        with _preview_lock:
            hit = _preview_urls.get(vid)
            if hit and not force and time.time() - hit[1] < 1800:
                return hit[0]
            vlock = _preview_vlocks.setdefault(vid, threading.Lock())
        if stored and not force:
            return stored
        with vlock:
            with _preview_lock:         # yêu cầu song song vừa lấy xong link mới trong lúc chờ khoá -> dùng luôn
                hit = _preview_urls.get(vid)
                if hit and hit[1] >= t_ask:
                    return hit[0]
            try:
                url = worker._douyin().preview_url(vid)
            except DouyinError as e:
                if "Không kết nối được" not in str(e) or not services.ensure_tdl(cfg, wait=60):
                    raise
                url = worker._douyin().preview_url(vid)       # backend tải vừa bật
        with _preview_lock:
            _preview_urls[vid] = (url, time.time())
            if len(_preview_urls) > 200:
                for k in sorted(_preview_urls, key=lambda k: _preview_urls[k][1])[:100]:
                    _preview_urls.pop(k, None)
        return url

    @app.get("/media/preview/{pid}/{vid}")
    async def media_preview(request: Request, pid: int, vid: str):
        """Phát video gốc trên Douyin của video chưa tải về (hộp xem video) — chuyển tiếp từng đoạn, không ghi ra đĩa."""
        import re
        from starlette.concurrency import run_in_threadpool
        from fastapi.responses import StreamingResponse
        from ..douyin import UA, DouyinError
        if not re.fullmatch(r"\d{6,30}", vid):
            return PlainTextResponse("Mã video không hợp lệ", 400)
        row = store.one("SELECT meta FROM videos WHERE page_id=? AND id=?", (pid, vid))
        if not row:
            return PlainTextResponse("Không tìm thấy video", 404)
        try:            # link H.264 lưu lúc quét; video quét trước bản này không có -> lấy link mới
            stored = (json.loads(row["meta"] or "{}") or {}).get("url_h264") or ""
        except ValueError:
            stored = ""
        headers = {"User-Agent": UA, "Referer": "https://www.douyin.com/"}
        if request.headers.get("range"):
            headers["Range"] = request.headers["range"]
        client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=60), follow_redirects=True)
        up = None
        try:
            for force in (False, True):        # link nhớ đã hết hạn (403 / 404 / 410) -> lấy link mới 1 lần
                url = await run_in_threadpool(_preview_url, vid, stored, force)
                up = await client.send(client.build_request("GET", url, headers=headers), stream=True)
                if up.status_code in (200, 206):
                    break
                await up.aclose()
                up = None
            if up is None:
                await client.aclose()
                print(f"Xem trực tiếp {vid}: Douyin từ chối link (403/404/410)", flush=True)
                return PlainTextResponse("Douyin không cho phát video này (có thể đã bị xoá / để riêng tư)", 502)
        except (DouyinError, httpx.HTTPError) as e:
            await client.aclose()
            print(f"Xem trực tiếp {vid}: {type(e).__name__}: {e}", flush=True)
            return PlainTextResponse(f"Không lấy được video gốc từ Douyin: {e}", 502)
        out = {k: up.headers[k] for k in ("content-length", "content-range", "accept-ranges") if k in up.headers}
        out["content-type"] = "video/mp4"
        out["cache-control"] = "no-store"

        async def body():
            try:
                async for chunk in up.aiter_bytes(1 << 16):
                    yield chunk
            finally:
                await up.aclose()
                await client.aclose()
        return StreamingResponse(body(), status_code=up.status_code, headers=out)

    @app.get("/videos/{pid}/{vid}/view", response_class=HTMLResponse)
    def video_view(request: Request, pid: int, vid: str, seq: str = ""):
        """Hộp xem lại 1 video ở mọi trạng thái (trước chỉ Hộp duyệt mới xem được — video tự lên lịch thì không thấy
        đâu): video đã edit / gốc, caption, giờ hẹn, chỗ xem bài trên Facebook / TikTok."""
        return view_html(request, pid, vid, seq=seq)

    def view_html(request: Request, pid: int, vid: str, msg: str = "", msg_ok: bool = True, seq: str = "",
                  undo: dict | None = None, done: bool = False):
        """Vẽ hộp xem trước 1 video; video còn duyệt được (REVIEWABLE) thì kèm khối duyệt dùng chung."""
        import re
        if not re.fullmatch(r"\d{6,30}", vid):
            return PlainTextResponse("Mã video không hợp lệ", 400)
        v = store.one("SELECT v.*, p.name page_name, p.asset_id, p.platform, p.profile_id, p.enabled page_enabled, p.settings "
                      "FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.page_id=? AND v.id=?", (pid, vid))
        if not v:
            return PlainTextResponse("Không tìm thấy video", 404)
        edited = (data / "edited" / f"p{pid}_{vid}.mp4").is_file()
        raw = (data / "raw" / f"{vid}.mp4").is_file()
        # file gốc tải về hay là H.265 (luồng bitrate cao nhất của Douyin) -> trình phát WebView2 chỉ có tiếng, hình đen
        # (người dùng 2026-11-26) -> phát luồng H.264 của Douyin (/media/preview) thay cho file trên máy
        from .. import editor
        raw_src = (f"/media/preview/{pid}/{vid}" if raw and editor.video_codec(data / "raw" / f"{vid}.mp4") in ("hevc", "h265")
                   else f"/media/raw/{vid}")
        # chỉ duyệt được khi đã có bản edit (giống Hộp duyệt: ở đó chỉ có video đã edit)
        can_review = v["status"] in ("review",) + QUEUED and edited
        seq = seq if seq.isdecimal() else ""
        # vị trí trong danh sách chờ duyệt ("2 / 5") + video trước / sau (J / K) khi mở từ danh sách
        pos = total = 0
        prv = nxt = ""
        if seq:
            keys = [r["key"] for r in review_list(int(seq) if seq != "0" else None, only_review=True)]
            total = len(keys)
            key = f"{pid}:{vid}"
            if key in keys:
                i = keys.index(key)
                pos = i + 1
                prv = keys[i - 1] if i > 0 else ""
                nxt = keys[i + 1] if i + 1 < total else ""
        import json
        return render(request, "_video_view.html", v=v, edited=edited, raw=raw, raw_src=raw_src, msg=msg, msg_ok=msg_ok, seq=seq,
                      nxt=nxt, prv=prv, pos=pos, total=total, done=done,
                      undo=json.dumps({k: str(x) for k, x in undo.items()}) if undo else "",
                      can_review=can_review, cover_on=bool(store.video_settings(v, v).get("tt_cover", True)),
                      has_cover=(data / "covers" / f"p{pid}_{vid}" / "cover.json").is_file(),
                      own_n=len(store.video_overrides(v)),
                      has_io=_has_io(pid, vid),
                      has_proj=__import__("dytool.editproj", fromlist=["x"]).exists(data, pid, vid),
                      **({k: x for k, x in _qc_ctx(pid, vid, v["qc"]).items() if k != "has_proj"} if edited else {}),
                      **(review_ctx(pid) if can_review else {}))

    # ---------------- Lịch đăng ----------------
    @app.get("/calendar", response_class=HTMLResponse)
    def calendar(request: Request, week: str = "", page: str = "", view: str = "week", msg: str = ""):
        page = int(page) if page.isdecimal() else None    # "Mọi kênh" gửi page= rỗng (trước: 422)
        from . import plan
        start = plan.week_start(week)
        w = plan.week(store, store.page_settings, start, page)
        listing = []
        if view == "list":
            listing = store.q("SELECT v.*, p.name page_name, p.asset_id, p.platform FROM videos v JOIN pages p ON p.id=v.page_id "
                              "WHERE v.status IN ('schedule_pending','scheduled')" + (" AND v.page_id=?" if page else "")
                              + " ORDER BY v.scheduled_at", (page,) if page else ())
        return render(request, "calendar.html", w=w, start=start.isoformat(), cur_page=page, view=view, msg=msg,
                      pending=plan.unscheduled(store, page), listing=listing,
                      chans=[p for p in plan.nav_pages(store)])

    @app.post("/calendar/move")
    def calendar_move(pid: int = Form(...), vid: str = Form(...), date: str = Form(...), hm: str = Form(...),
                      week: str = Form(""), page: str = Form("")):
        """Kéo bài (chờ gửi lịch) hoặc video đã duyệt vào 1 ô của lịch -> đặt giờ đăng đó."""
        import datetime as dt
        from ..store import vn_ts
        try:
            ts = vn_ts(dt.datetime.strptime(f"{date} {hm}", "%Y-%m-%d %H:%M"))
        except ValueError:
            return PlainTextResponse("Ô lịch không hợp lệ", 400)
        if ts < time.time() + 20 * 60:
            return PlainTextResponse("Chỉ xếp được vào giờ sau ít nhất 20 phút nữa", 400)
        clash = store.one("SELECT id FROM videos WHERE page_id=? AND id<>? AND status IN ('schedule_pending','scheduled','uploading') "
                          "AND ABS(scheduled_at-?) < 1200", (pid, vid, ts))     # cách < 20 phút = trùng giờ
        if clash:
            return PlainTextResponse(f"Kênh này đã có bài lúc {vn_fmt(ts)} — chọn ô khác", 400)
        if not store.set_video_if(vid, pid, ("approved", "schedule_pending"), status="schedule_pending",
                                  scheduled_at=ts, error=None):
            return PlainTextResponse("Bài này đã gửi lịch lên nền tảng / đã đăng — không đổi giờ ở đây được", 400)
        store.x("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'", (vid, pid))
        store.log(f"Đổi giờ đăng {vid} -> {vn_fmt(ts)}", page_id=pid)
        from urllib.parse import urlencode
        return RedirectResponse("/calendar?" + urlencode({k: v for k, v in (("week", week), ("page", page)) if v}), 303)

    @app.post("/calendar/auto")
    def calendar_auto(week: str = Form(""), page: str = Form("")):
        from urllib.parse import urlencode
        from . import plan
        done, full = plan.auto_place(store, store.page_settings, int(page) if page.isdecimal() else None)
        msg = f"Đã xếp {done} video" + (f", {full} video không còn khung giờ trống trong 30 ngày" if full else "")
        store.log("Tự xếp lịch: " + msg)
        return RedirectResponse("/calendar?" + urlencode({k: v for k, v in (("week", week), ("page", page), ("msg", msg)) if v}), 303)

    def suggest_slot(page_id: int) -> str:
        """Giờ gợi ý: sau giờ đã lên lịch muộn nhất của Page + khoảng cách tối thiểu, ít nhất 30 phút nữa."""
        page = store.one("SELECT * FROM pages WHERE id=?", (page_id,))
        gap = float(store.page_settings(page)["min_gap_minutes"]) * 60
        last = store.one("SELECT COALESCE(MAX(scheduled_at),0) t FROM videos WHERE page_id=? AND "
                         "status IN ('schedule_pending','scheduled')", (page_id,))["t"]
        t = max(time.time() + 1800, last + gap)
        t = int((t + 299) // 300 * 300)      # làm tròn lên 5 phút
        from ..store import vn_time
        return vn_time(t).strftime("%Y-%m-%dT%H:%M")     # ô chọn giờ hiểu là giờ VN

    @app.post("/videos/{pid}/{vid}/schedule")
    def schedule(pid: int, vid: str, when: str = Form(""), caption: str = Form(None)):
        # when mặc định "": ô giờ để trống -> báo lỗi rõ ràng thay vì 422 (htmx bỏ qua, người dùng không thấy gì)
        import datetime as dt
        from ..store import vn_fmt, vn_ts
        pg = store.one("SELECT platform FROM pages WHERE id=?", (pid,))
        where = "TikTok" if pg and pg["platform"] == "tiktok" else "Facebook"

        def err(msg: str) -> HTMLResponse:
            # lỗi hiện ngay dưới ô chọn giờ, giữ nguyên các nút Duyệt / Đăng ngay
            return HTMLResponse(msg, headers={"HX-Retarget": f"#v-{pid}-{vid} .sched-msg", "HX-Reswap": "innerHTML"})
        try:
            ts = vn_ts(dt.datetime.strptime(when, "%Y-%m-%dT%H:%M"))     # giờ người dùng chọn = giờ VN
        except ValueError:
            return err("Chưa chọn đủ ngày và giờ — chọn lại trong ô bên trên rồi bấm Lên lịch.")
        if ts < time.time() + 20 * 60:
            return err(f"{where} chỉ nhận lịch sau ít nhất 20 phút nữa — chọn từ "
                       f"{vn_fmt(time.time() + 21 * 60, '%H:%M')} trở đi.")
        fields = {"caption": caption} if caption is not None else {}
        if not store.set_video_if(vid, pid, ("review", "approved", "schedule_pending"), status="schedule_pending",
                                  scheduled_at=ts, error=None, **fields):
            return err("Video không còn ở mục chờ duyệt (đã đăng / đang đăng / đã bỏ) — tải lại trang.")
        store.log(f"Lên lịch {vid} lúc {when.replace('T', ' ')}", page_id=pid)
        note = " (TikTok chỉ nhận lịch trong 10 ngày — tool sẽ gửi khi tới gần ngày)" \
            if where == "TikTok" and ts > time.time() + 10 * 86400 - 3600 else ""
        # đổi giờ / lên lịch lại: lượt đăng kèm TikTok đang chờ theo giờ cũ -> bỏ, worker xếp lại theo giờ mới khi
        # lịch Facebook được gửi
        store.x("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'", (vid, pid))
        return HTMLResponse(f'<div class="done">Sẽ gửi lịch lên {where}: {vn_fmt(ts)}{note}</div>')

    # mô tả đã dịch (desc_vi.py): sửa tay / dịch lại trong hộp xem — video chưa edit. Khai báo TRƯỚC route chung
    # /videos/{pid}/{vid}/{action}
    @app.post("/videos/{pid}/{vid}/desc-vi", response_class=HTMLResponse)
    def video_desc_vi(request: Request, pid: int, vid: str, desc_vi: str = Form(""), act: str = Form("save")):
        from .. import desc_vi as dv
        row = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
        if not row:
            return PlainTextResponse("Không còn video này", 404)
        if row["status"] not in dv.TODO_STATUSES:
            return PlainTextResponse("Video đã edit xong — sửa caption ở phần duyệt / Caption", 400)
        if act == "redo":
            try:
                dv.translate_one(store, pid, vid, _sub_cfg())
            except Exception as e:      # noqa: BLE001
                return PlainTextResponse(f"Chưa dịch được: {str(e)[:200]} — thử lại sau, hoặc tự gõ bản dịch", 400)
            return view_html(request, pid, vid, msg="Đã dịch lại mô tả")
        text = "\n".join(" ".join(x.split()) for x in desc_vi.strip().splitlines())[:2000]
        store.set_video(vid, pid, desc_vi=text)
        return view_html(request, pid, vid, msg="Đã lưu bản dịch — edit sẽ dùng bản này cho caption")

    # ---- Lưu video đã edit về máy, chọn chỗ lưu (người dùng 2026-11-30) ----
    def _edited_file(pid: int, vid: str) -> Path | None:
        if not re.fullmatch(r"\d{1,30}", vid):
            return None
        f = data / "edited" / f"p{pid}_{vid}.mp4"
        return f if f.is_file() else None

    def _save_name(pid: int, vid: str, ext: str = ".mp4", tag: str = "") -> str:
        """Tên file gợi ý: đầu caption / mô tả dịch + mã video (bỏ ký tự Windows cấm)."""
        row = store.one("SELECT caption, desc_vi, desc FROM videos WHERE id=? AND page_id=?", (vid, pid)) or {}
        head = ((row["caption"] or "").split("\n", 1)[0] or row["desc_vi"] or "") if row else ""
        head = re.sub(r'[<>:"/\\|?*\x00-\x1f#]+', " ", head)
        head = " ".join(head.split())[:50].strip(" .")
        return f"{head} - {tag}{vid}{ext}" if head else f"dytool {tag}{vid}{ext}"

    def _save_as(pid: int, src, name: str, ext: str, types: tuple, what: str):
        """Hộp "Lưu thành…" của app desktop (nhớ thư mục lần trước, data/save_dir.json) rồi ghi `src` (Path hoặc bytes)
        tới đó. Trình duyệt thường -> 404 (trang tự tải bằng GET)."""
        import shutil
        dlg = getattr(app.state, "save_dialog", None)
        if not dlg:
            return Response(status_code=404)
        conf = data / "save_dir.json"
        try:
            last = json.loads(conf.read_text(encoding="utf-8")).get("dir", "")
        except (OSError, ValueError):
            last = ""
        if not last or not Path(last).is_dir():
            pref = Path.home() / ("Videos" if ext == ".mp4" else "Music" if ext in (".mp3", ".wav") else "Pictures")
            last = str(pref) if pref.is_dir() else str(Path.home())
        try:
            dest = dlg(name, last, types)
        except Exception as e:      # noqa: BLE001
            return PlainTextResponse(f"Không mở được hộp chọn chỗ lưu: {e}", 400)
        if not dest:
            return Response(status_code=204)        # bấm Huỷ
        dest = Path(dest)
        if dest.suffix.lower() != ext:
            dest = dest.with_suffix(dest.suffix + ext) if dest.suffix else dest.with_suffix(ext)
        try:
            if isinstance(src, Path):
                shutil.copy2(src, dest)
            else:
                dest.write_bytes(src)
        except OSError as e:
            return PlainTextResponse(f"Không lưu được vào {dest}: {e}", 400)
        conf.write_text(json.dumps({"dir": str(dest.parent)}, ensure_ascii=False), encoding="utf-8")
        store.log(f"Lưu {what} về máy: {dest}", page_id=pid)
        return PlainTextResponse(f"Đã lưu: {dest}")

    @app.post("/videos/{pid}/{vid}/save-file")
    def video_save(pid: int, vid: str):
        """Nút "Lưu video về máy…": app desktop -> hộp "Lưu thành…" của Windows, chép bản edit tới đó.
        Trình duyệt thường -> 404, trang tự tải GET .../file."""
        f = _edited_file(pid, vid)
        if not f:
            return PlainTextResponse("Không còn bản edit của video này trên máy (đã bị dọn sau khi đăng?)", 400)
        return _save_as(pid, f, _save_name(pid, vid), ".mp4", ("Video MP4 (*.mp4)",), f"video {vid}")

    # ---- Tải cover về máy (người dùng 2026-12-04): cover dytool làm (cover.py) hoặc ảnh bìa gốc trên Douyin ----
    def _douyin_detail(vid: str) -> dict:
        """Thông tin mới của video trên Douyin qua backend tải (bật backend nếu đang tắt)."""
        from ..douyin import DouyinError
        from .. import services
        try:
            return worker._douyin().detail(vid)
        except DouyinError as e:
            if "Không kết nối được" not in str(e) or not services.ensure_tdl(cfg, wait=60):
                raise
            return worker._douyin().detail(vid)

    def _merge_meta(pid: int, vid: str, fresh: dict) -> dict:
        """Ghi tên kênh tác giả + link ảnh bìa mới vào meta của video (giữ các khoá khác)."""
        row = store.one("SELECT meta FROM videos WHERE id=? AND page_id=?", (vid, pid))
        meta = json.loads((row["meta"] if row else None) or "{}")
        fm = fresh.get("meta") or {}
        for k in ("nickname", "author_uid", "author_sec", "cover"):
            if fm.get(k):
                meta[k] = fm[k]
        store.x("UPDATE videos SET meta=? WHERE id=? AND page_id=?", (json.dumps(meta, ensure_ascii=False), vid, pid))
        return meta

    def _cover_bytes(pid: int, vid: str, src: str) -> bytes:
        """Ảnh cover dạng JPG. src "made" = cover dytool đã làm; "douyin" = ảnh bìa gốc (link hết hạn -> lấy link mới)."""
        import io
        import httpx
        from PIL import Image
        from ..douyin import UA, DouyinError
        from .. import cover
        if not re.fullmatch(r"\d{6,30}", vid):
            raise ValueError("Mã video không hợp lệ")
        if src == "made":
            f = cover.folder(data, pid, vid) / "cover.jpg"
            if not f.is_file():
                raise ValueError("Video này chưa có cover — bấm Tạo cover trước")
            return f.read_bytes()
        row = store.one("SELECT meta FROM videos WHERE id=? AND page_id=?", (vid, pid))
        if not row:
            raise ValueError("Không còn video này")
        url = (json.loads(row["meta"] or "{}")).get("cover") or ""

        def get(u: str) -> bytes | None:
            try:
                r = httpx.get(u, headers={"User-Agent": UA, "Referer": "https://www.douyin.com/"}, timeout=15,
                              follow_redirects=True)
                if r.status_code != 200 or len(r.content) < 1000:
                    return None
                with Image.open(io.BytesIO(r.content)) as im:       # webp / heic-jpeg… -> JPG
                    out = io.BytesIO()
                    im.convert("RGB").save(out, "JPEG", quality=95)
                    return out.getvalue()
            except (httpx.HTTPError, OSError):
                return None

        got = get(url) if url else None
        if got is None:
            try:
                url = (_merge_meta(pid, vid, _douyin_detail(vid))).get("cover") or ""
            except DouyinError as e:
                raise ValueError(f"Không lấy được ảnh bìa từ Douyin: {e}") from e
            got = get(url) if url else None
        if got is None:
            raise ValueError("Douyin không trả ảnh bìa của video này")
        return got

    @app.post("/videos/{pid}/{vid}/save-cover")
    def video_save_cover(pid: int, vid: str, src: str = "made"):
        src = "douyin" if src == "douyin" else "made"
        try:
            img = _cover_bytes(pid, vid, src)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        tag = "bia-douyin " if src == "douyin" else "cover "
        return _save_as(pid, img, _save_name(pid, vid, ".jpg", tag), ".jpg", ("Ảnh JPG (*.jpg)",),
                        f"{'ảnh bìa Douyin' if src == 'douyin' else 'cover'} của video {vid}")

    @app.get("/videos/{pid}/{vid}/cover-file")
    def video_cover_file(pid: int, vid: str, src: str = "made"):
        """Tải cover (trình duyệt thường / điện thoại)."""
        src = "douyin" if src == "douyin" else "made"
        try:
            img = _cover_bytes(pid, vid, src)
        except ValueError as e:
            return PlainTextResponse(str(e), 404)
        from urllib.parse import quote
        name = _save_name(pid, vid, ".jpg", "bia-douyin " if src == "douyin" else "cover ")
        return Response(img, media_type="image/jpeg",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.post("/videos/{pid}/{vid}/author", response_class=HTMLResponse)
    def video_author(request: Request, pid: int, vid: str):
        """Nút "Tra tên kênh" (hộp xem): video chưa lưu tên kênh Douyin -> hỏi Douyin rồi ghi vào meta."""
        from ..douyin import DouyinError
        if not re.fullmatch(r"\d{6,30}", vid) or not store.one("SELECT 1 FROM videos WHERE id=? AND page_id=?", (vid, pid)):
            return PlainTextResponse("Không còn video này", 404)
        try:
            meta = _merge_meta(pid, vid, _douyin_detail(vid))
        except DouyinError as e:
            return PlainTextResponse(f"Không tra được tên kênh: {e}"[:300], 400)
        if not meta.get("nickname"):
            return PlainTextResponse("Douyin không trả tên kênh của video này", 400)
        return view_html(request, pid, vid)

    @app.get("/videos/{pid}/{vid}/file")
    def video_file(pid: int, vid: str):
        """Tải bản edit (trình duyệt thường / điện thoại): trình duyệt hỏi chỗ lưu theo cài đặt của nó."""
        f = _edited_file(pid, vid)
        if not f:
            return PlainTextResponse("Không còn bản edit của video này trên máy", 404)
        return FileResponse(f, media_type="video/mp4", filename=_save_name(pid, vid))

    # ---- Cover TikTok (cover.py): khối trong hộp xem video, nạp sau (hx-trigger=load) ----
    def cover_html(request: Request, pid: int, vid: str, err: str = ""):
        from .. import cover
        st = cover.state(data, pid, vid)
        d = cover.folder(data, pid, vid)
        ver = int((d / "cover.jpg").stat().st_mtime) if st and (d / "cover.jpg").is_file() else 0
        from .. import autoio
        row = _cover_row(pid, vid)
        return render(request, "_cover.html", pid=pid, vid=vid, st=st, ver=ver, err=err, styles=cover.STYLES,
                      locked=bool(row) and row["status"] in COVER_LOCKED,
                      cover_on=bool(row) and bool(store.video_settings(row, row).get("tt_cover", True)),
                      job=autoio.job(pid, vid), pv=_cover_preview(pid, vid) if st else None,
                      has_raw=(data / "raw" / f"{vid}.mp4").is_file())

    def _cover_preview(pid: int, vid: str) -> dict | None:
        """Dữ liệu khối Xem trước cover (người dùng 2026-12-02): nền tảng sẽ đăng, caption, tên kênh, và ảnh của vài
        video khác cùng kênh (cover nếu có, không thì ảnh bản edit) để thấy cover đứng cạnh video khác trên lưới kênh."""
        from .. import cover
        row = _cover_row(pid, vid)
        if not row:
            return None
        s = store.video_settings(row, row)
        tt = row["platform"] == "tiktok"
        mirror = int(s.get("tiktok_mirror") or 0) if not tt else 0
        tt_name = row["page_name"]
        if mirror:
            m = store.one("SELECT name FROM pages WHERE id=?", (mirror,))
            tt_name = m["name"] if m else tt_name
        others = []
        for r in store.q("SELECT id FROM videos WHERE page_id=? AND id<>? AND status IN "
                         "('review','approved','publish_now','schedule_pending','uploading','scheduled','uploaded') "
                         "ORDER BY COALESCE(uploaded_at, scheduled_at, updated_at) DESC LIMIT 8", (pid, vid)):
            try:
                f = cover.folder(data, pid, r["id"]) / "cover.jpg"
                url = f"/media/cover/{pid}/{r['id']}/cover.jpg?v={int(f.stat().st_mtime)}" if f.is_file() else ""
            except Exception:       # noqa: BLE001
                url = ""
            url = url or thumb_url(pid, r["id"])
            if url:
                others.append(url)
            if len(others) == 5:
                break
        cap = " ".join((row["caption"] or row["desc_vi"] or "").split())
        return {"fb": not tt, "tt": tt or bool(mirror), "name": row["page_name"], "tt_name": tt_name,
                "caption": cap[:160], "others": others}

    def _cover_row(pid: int, vid: str):
        import re
        if not re.fullmatch(r"\d{6,30}", vid):
            return None
        return store.one("SELECT v.*, p.name page_name, p.platform, p.settings FROM videos v JOIN pages p "
                         "ON p.id=v.page_id WHERE v.page_id=? AND v.id=?", (pid, vid))

    @app.get("/videos/{pid}/{vid}/cover", response_class=HTMLResponse)
    def video_cover(request: Request, pid: int, vid: str):
        if not _cover_row(pid, vid):
            return PlainTextResponse("Không tìm thấy video", 404)
        return cover_html(request, pid, vid)

    @app.post("/videos/{pid}/{vid}/cover", response_class=HTMLResponse)
    def video_cover_act(request: Request, pid: int, vid: str, act: str = Form(...), k: int = Form(-1),
                        title: str = Form(""), style: str = Form("")):
        """Sửa cover: pick (chọn khung k) / title / style / off / on / ai (AI chọn lại trong các khung đã lưu) /
        make (tạo lại từ video gốc, có AI nếu đã cài)."""
        from .. import cover
        row = _cover_row(pid, vid)
        if not row:
            return PlainTextResponse("Không tìm thấy video", 404)
        if row["status"] in COVER_LOCKED:
            return PlainTextResponse("Video đang / đã gửi lên nền tảng — cover không sửa được nữa", 400)
        if row["status"] in QUEUED:     # đã duyệt mà đổi cover -> duyệt lại (không để ảnh chưa xem lên mạng)
            if not store.set_video_if(vid, pid, QUEUED, status="review"):
                return PlainTextResponse("Video vừa được nhận đi đăng — cover không sửa được nữa", 400)
        try:
            if act in ("make", "ai"):
                # AI / tạo lại mất 10–30 s -> việc nền qua bảng tiến trình (người dùng 2026-12-01)
                s = store.video_settings(row, row)
                page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
                cap, dvi = row["caption"] or "", row["desc_vi"] or ""
                if act == "make":
                    def fn():
                        from .. import progress
                        cover.make(data, pid, vid, data / "raw" / f"{vid}.mp4", cap, dvi, hflip=bool(s.get("hflip")),
                                   style=s.get("tt_cover_style") or "frame", step=progress.step)
                        return "Đã tạo lại cover"
                else:
                    def fn():
                        from .. import progress
                        progress.step("AI xem lại các khung, viết chữ cover")
                        cover.edit(data, pid, vid, ai_again=(cap, dvi))
                        return "AI đã chọn lại cover"
                _set_own(row, "tt_cover", True)            # tạo cover cho video = dùng cover khi đăng
                why = _video_job(page, vid, "Tạo lại cover" if act == "make" else "AI chọn lại cover", fn)
                return cover_html(request, pid, vid, err=why)
            elif act == "pick":
                cover.edit(data, pid, vid, pick=k)
            elif act == "title":
                cover.edit(data, pid, vid, title=title)
            elif act == "style":
                cover.edit(data, pid, vid, style=style)
            elif act in ("off", "on"):
                cover.edit(data, pid, vid, off=act == "off")
                _set_own(row, "tt_cover", act == "on")     # công tắc này = cài đặt riêng "Ảnh cover" của video
            else:
                return PlainTextResponse("Thao tác không hợp lệ", 400)
        except Exception as e:      # noqa: BLE001 — hiện lỗi ngay trong khối cover
            return cover_html(request, pid, vid, err=str(e)[:300])
        return cover_html(request, pid, vid)

    def _set_own(row, key: str, val) -> None:
        """Ghi 1 cài đặt riêng của video (giống ô ở Cài đặt riêng): bằng cài đặt kênh = bỏ (theo kênh)."""
        own = store.video_overrides(row)
        if val == store.page_settings(row).get(key):
            own.pop(key, None)
        else:
            own[key] = val
        store.x("UPDATE videos SET overrides=? WHERE id=? AND page_id=?",
                (json.dumps(own, ensure_ascii=False) if own else None, row["id"], row["page_id"]))

    _vjob_lock = threading.Lock()

    def _video_job(page, vid: str, title: str, fn) -> str:
        """Việc chỉnh sửa 1 video bấm từ hộp xem (dựng lại intro / outro, áp Cài đặt riêng, làm lại cover): chạy qua
        worker.side_job -> hiện ở bảng tiến trình, xếp sau việc nặng đang chạy, Dừng được. Trạng thái cho giao diện ở
        autoio._jobs[<page>_<vid>] (waiting / running / done / error) — dòng _io_status.html tự hỏi lại.
        Trả "" hoặc lý do không chạy."""
        from .. import autoio
        key = f"{int(page['id'])}_{vid}"
        with _vjob_lock:        # bấm đúp: kiểm tra + nhận việc trong 1 khoá, không chạy 2 việc cùng video
            cur = autoio._jobs.get(key)
            if cur and cur["state"] in ("waiting", "running"):
                return f"Video này đang có việc: {cur['msg']} — chờ xong rồi làm tiếp"
            autoio._jobs[key] = {"state": "waiting" if worker._busy.locked() else "running", "msg": title,
                                 "at": time.time()}
        box: dict = {}

        def run():
            autoio._jobs[key] = {"state": "running", "msg": title, "at": time.time()}
            box["note"] = fn() or ""
            # bản edit đổi (xuất lại, dựng lại intro / outro…) -> tự kiểm tra lại bản cuối (qc.py)
            from .. import qc
            r = store.one("SELECT qc FROM videos WHERE id=? AND page_id=?", (vid, page["id"]))
            final = data / "edited" / f"p{int(page['id'])}_{vid}.mp4"
            if r is not None and final.is_file() and not qc.fresh(qc.parse(r["qc"]), final):
                worker.run_qc(page, vid)

        def end(err):
            autoio._jobs[key] = {"state": "error" if err else "done", "at": time.time(),
                                 "msg": err or box.get("note") or f"{title}: xong"}
            if not err:
                store.log(f"[{page['name']}] {title} {vid}: {box.get('note') or 'xong'}", page_id=page["id"])
        worker.side_job(title, page, vid, run, end)
        return ""

    from .studio_routes import register as _reg_studio      # cửa sổ Xem lại bản edit (timeline, editproj.py)
    _reg_studio(app, store, data, render, worker, _video_job)

    # Video tự tạo (/made, made/): chức năng RIÊNG, không dùng bảng videos / pages của luồng reup
    from ..made.studio import Studio as _MadeStudio
    from .made_routes import register as _reg_made
    app.state.made = _MadeStudio(data, cfg, worker, store)
    _reg_made(app, store, render, app.state.made, lambda *a: _save_as(*a))
    from .edit_routes import register as _reg_edit          # dytool Edit: mở video sang đó, nhận video gửi về
    _reg_edit(app, tpl, store, data, worker, _video_job, app.state.made, render)

    def _has_io(pid: int, vid: str) -> bool:
        from .. import autoio
        try:
            return (autoio.io_dir(data, pid, vid) / "io.json").is_file()
        except ValueError:
            return False

    # ---- Chữ intro / outro tự động (autoio.py) của 1 video: khối trong hộp xem, dựng lại ở luồng nền ----
    def autoio_html(request: Request, pid: int, vid: str, err: str = ""):
        """Khối sửa chữ intro / outro + khung xem trước trực tiếp (người dùng 2026-12-02: "sửa chữ xuống dòng, giao
        diện sửa đẹp, giống app"): nền intro = khung cover đã xoá chữ (c<k>.jpg), nền outro = ảnh bản edit."""
        from .. import autoio, cover
        st = cover.state(data, pid, vid) or {}
        d = cover.folder(data, pid, vid)
        k = int(st.get("pick") or 0)
        bg = next((f"/media/cover/{pid}/{vid}/{n}?v={int((d / n).stat().st_mtime)}"
                   for n in (f"c{k}.jpg", f"t{k}.jpg", "cover.jpg") if (d / n).is_file()), "")
        row = _cover_row(pid, vid)
        return render(request, "_autoio.html", pid=pid, vid=vid, t=autoio.texts(data, pid, vid),
                      job=autoio.job(pid, vid), err=err, now_ts=time.time(), bg_intro=bg,
                      bg_outro=thumb_url(pid, vid), has_av=(data / "avatars" / f"p{int(pid)}.png").is_file(),
                      locked=bool(row) and row["status"] not in ("review", "approved", "publish_now", "schedule_pending"))

    @app.get("/videos/{pid}/{vid}/autoio", response_class=HTMLResponse)
    def video_autoio(request: Request, pid: int, vid: str):
        if not _cover_row(pid, vid):
            return PlainTextResponse("Không tìm thấy video", 404)
        return autoio_html(request, pid, vid)

    @app.post("/videos/{pid}/{vid}/autoio", response_class=HTMLResponse)
    def video_autoio_act(request: Request, pid: int, vid: str, act: str = Form(...), intro_title: str = Form(None),
                         outro_name: str = Form(None), outro_cta: str = Form(None)):
        """save = lưu chữ (chưa dựng) · render = lưu chữ + dựng lại video · follow = chữ intro theo tiêu đề cover."""
        from .. import autoio
        row = _cover_row(pid, vid)
        if not row:
            return PlainTextResponse("Không tìm thấy video", 404)
        reviewable = ("review", "approved", "publish_now", "schedule_pending")
        if row["status"] not in reviewable:
            return autoio_html(request, pid, vid, "Video đã gửi lên nền tảng — không sửa được nữa")
        try:
            if act == "follow":
                st = autoio.io_state(data, pid, vid)
                if st:
                    st.setdefault("texts", {}).pop("intro_title", None)
                    autoio._save(data, pid, vid, st)
            elif act in ("save", "render"):
                autoio.set_texts(data, pid, vid, intro_title, outro_name, outro_cta)
            else:
                return PlainTextResponse("Thao tác không hợp lệ", 400)
            if act == "render":
                page = store.one("SELECT * FROM pages WHERE id=?", (pid,))

                def still_ok():
                    r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
                    return bool(r) and r["status"] in reviewable
                if row["status"] in QUEUED and not store.set_video_if(vid, pid, QUEUED, status="review"):
                    return autoio_html(request, pid, vid, "Video vừa được nhận đi đăng — không dựng lại được nữa")
                s = store.video_settings(page, row)
                dub = worker.page_edit_cfg(page, s).get("dub")
                why = _video_job(page, vid, "Dựng lại intro / outro",
                                 lambda: autoio.rerender(data, page, vid, s, dub, still_ok))
                if why:
                    return autoio_html(request, pid, vid, why)
        except Exception as e:      # noqa: BLE001
            return autoio_html(request, pid, vid, str(e)[:300])
        return autoio_html(request, pid, vid)

    @app.get("/media/cover/{pid}/{vid}/{name}")
    def media_cover(pid: int, vid: str, name: str):
        import re
        from fastapi.responses import FileResponse
        from .. import cover
        if not re.fullmatch(r"\d{6,30}", vid) or not re.fullmatch(r"(cover|[tc]\d)\.jpg", name):
            return PlainTextResponse("", 404)
        f = cover.folder(data, pid, vid) / name
        if not f.is_file():
            return PlainTextResponse("", 404)
        return FileResponse(f, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})

    @app.post("/videos/{pid}/{vid}/ai-caption", response_class=HTMLResponse)
    def video_ai_caption(pid: int, vid: str):
        """Nút "AI viết lại" ở khối duyệt: trả lại ô Caption mới (mẫu caption của kênh, {desc_vi} = caption AI). Chưa
        lưu — người dùng sửa rồi bấm Duyệt / Lưu như thường."""
        from html import escape
        from .. import ai, ai_caption, subtitles
        row = store.one("SELECT v.desc, v.desc_vi, p.* FROM videos v JOIN pages p ON p.id=v.page_id "
                        "WHERE v.id=? AND v.page_id=?", (vid, pid))
        if not row:
            return PlainTextResponse("Không còn video này", 404)
        if not ai.ready():
            return PlainTextResponse("Chưa có AI — cài và đăng nhập ở Tài khoản › AI", 400)
        vi = row["desc_vi"]
        if vi is None:
            try:
                vi = subtitles.translate_desc(row["desc"] or "", _sub_cfg())
            except Exception:       # noqa: BLE001
                vi = ""
        cap = ai_caption.write(row["desc"] or "", vi or "", row["name"], _sub_cfg())
        if not cap:
            return PlainTextResponse("AI chưa viết được caption — thử lại sau", 400)
        s = store.page_settings(row)
        tpl = s["caption_template"] if "{desc_vi}" in s["caption_template"] else "{desc_vi}"
        text = tpl.replace("{desc_vi}", cap).replace("{desc}", row["desc"] or "").strip()
        return HTMLResponse(f'<textarea id="vv-cap" name="caption" rows="6" autocomplete="off" data-count="vv-cnt">'
                            f'{escape(text)}</textarea>')

    @app.post("/videos/{pid}/{vid}/block-author", response_class=HTMLResponse)
    def video_block_author(request: Request, pid: int, vid: str):
        """Nút "Chặn tác giả này" (hộp xem): thêm tác giả Douyin của video vào danh sách chặn của kênh (block_authors);
        video còn chưa tải / chưa edit thì bị lọc luôn. Các lượt quét sau bỏ mọi video của tác giả đó."""
        row = store.one("SELECT v.meta, v.status, p.* FROM videos v JOIN pages p ON p.id=v.page_id "
                        "WHERE v.id=? AND v.page_id=?", (vid, pid))
        if not row:
            return PlainTextResponse("Không còn video này", 404)
        meta = json.loads(row["meta"] or "{}")
        who = (meta.get("nickname") or meta.get("author_uid") or "").strip()
        if not who:
            return PlainTextResponse("Video quét ở bản cũ chưa lưu tên tác giả — gõ tên tác giả vào Cài đặt kênh › Lọc "
                                     "video › Tác giả bị chặn", 400)
        s = store.page_settings(row)
        have = [x.strip() for x in (s.get("block_authors") or "").splitlines() if x.strip()]
        if who.lower() not in {x.lower() for x in have}:
            s["block_authors"] = "\n".join(have + [who])
            store.save_page_settings(pid, s)
        store.set_video_if(vid, pid, ("new", "downloaded"), status="skipped", error=f"bị lọc: bị chặn: tác giả “{who}”")
        store.log(f"Chặn tác giả Douyin “{who}”", page_id=pid)
        return view_html(request, pid, vid, msg=f"Đã chặn tác giả “{who}” — lần quét sau bỏ qua mọi video của tác giả này "
                                                "(bỏ chặn ở Cài đặt kênh › Lọc video)")

    # khai báo TRƯỚC /videos/{pid}/{vid}/{action} (route chung đó cũng khớp ".../edit")
    @app.post("/videos/{pid}/{vid}/edit", response_class=HTMLResponse)
    def video_edit(request: Request, pid: int, vid: str):
        """Nút "Edit ngay": edit 1 video Đã tải ngay (video Tìm thấy: tải về trước rồi edit), kể cả khi chạy tự
        động đang tắt / kênh đang tắt."""
        row = store.one("SELECT v.status, p.name FROM videos v JOIN pages p ON p.id=v.page_id "
                        "WHERE v.id=? AND v.page_id=?", (vid, pid))
        if not row:
            return PlainTextResponse("Không tìm thấy video", 404)
        if row["status"] not in ("new", "downloaded"):
            return PlainTextResponse(f'Chỉ edit được video "Tìm thấy" / "Đã tải" — video này đang ở '
                                     f'"{STATUS_VI.get(row["status"], row["status"])}". Tải lại trang để xem mới.', 400)
        if row["status"] == "downloaded" and not (data / "raw" / f"{vid}.mp4").exists():
            return PlainTextResponse("Không thấy file video gốc trên máy (có thể đã bị dọn) — bấm Xoá rồi Quét "
                                     "nguồn để tool tìm lại, hoặc chờ chạy tự động tải lại", 400)
        try:
            r = worker.request_edit(pid, vid)
        except RuntimeError as e:
            return PlainTextResponse(str(e), 400)
        store.log(f"[{row['name']}] Bấm Edit ngay {vid}"
                  + (" — chờ việc đang chạy xong" if r == "queued" else ""), page_id=pid)
        if request.query_params.get("view") == "1":
            return view_html(request, pid, vid)
        return render(request, "_edit_btn.html", pid=pid, vid=vid, compact=request.query_params.get("c") == "1")

    # ---- Cài đặt riêng của 1 video (ghi đè cài đặt kênh — store.VIDEO_KEYS), nút ⚙ ở hộp xem ----
    def vset_html(request: Request, pid: int, vid: str, msg: str = "", ok: bool = True, part: str = ""):
        from ..store import VIDEO_KEY_GROUPS, VIDEO_KEYS
        part = part if part == "io" else ""
        v = store.one("SELECT v.*, p.name page_name, p.platform, p.settings FROM videos v JOIN pages p ON p.id=v.page_id "
                      "WHERE v.page_id=? AND v.id=?", (pid, vid))
        if not v:
            return PlainTextResponse("Không tìm thấy video", 404)
        ch = store.page_settings(v)
        sent = v["status"] in ("uploading", "scheduled", "uploaded")
        from .. import autoio
        own = store.video_overrides(v)
        io_keys = {k for k, g in VIDEO_KEYS.items() if g == "io"}
        own = {k: x for k, x in own.items() if (k in io_keys) == (part == "io")}     # số "riêng" của phần đang xem
        return render(request, "_video_settings.html", v=v, ch=ch, own=own, io_job=autoio.job(pid, vid), part=part,
                      s=store.video_settings(v, v), groups=VIDEO_KEY_GROUPS, sent=sent, msg=msg, ok=ok,
                      tt=v["platform"] == "tiktok" or bool(int(ch.get("tiktok_mirror") or 0)))

    def _qc_ctx(pid: int, vid: str, raw) -> dict:
        """Dữ liệu khối Tự kiểm tra (_qc.html, qc.py)."""
        from .. import autoio, editproj, qc
        q = qc.parse(raw)
        return {"qc": q, "qc_fresh": qc.fresh(q, data / "edited" / f"p{pid}_{vid}.mp4"), "qc_job": autoio.job(pid, vid),
                "has_proj": editproj.exists(data, pid, vid), "pid": pid, "vid": vid, "now_ts": time.time()}

    @app.get("/videos/{pid}/{vid}/qc", response_class=HTMLResponse)
    def video_qc(request: Request, pid: int, vid: str):
        r = store.one("SELECT qc FROM videos WHERE page_id=? AND id=?", (pid, vid))
        if not r or not (data / "edited" / f"p{pid}_{vid}.mp4").is_file():
            return PlainTextResponse("", 404)
        return render(request, "_qc.html", **_qc_ctx(pid, vid, r["qc"]))

    @app.post("/videos/{pid}/{vid}/qc", response_class=HTMLResponse)
    def video_qc_run(request: Request, pid: int, vid: str):
        """Nút Kiểm tra / Kiểm tra lại: tự kiểm tra bản edit hiện tại qua bảng tiến trình (worker.side_job)."""
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        r = store.one("SELECT qc FROM videos WHERE page_id=? AND id=?", (pid, vid))
        if not page or not r or not (data / "edited" / f"p{pid}_{vid}.mp4").is_file():
            return PlainTextResponse("Video chưa có bản edit", 400)
        # xoá kết quả cũ trước: _video_job tự chạy lại kiểm tra khi kết quả không còn khớp file
        store.x("UPDATE videos SET qc=NULL WHERE page_id=? AND id=?", (pid, vid))
        why = _video_job(page, vid, "Tự kiểm tra bản edit", lambda: "")
        if why:
            return PlainTextResponse(why, 400)
        return render(request, "_qc.html", **_qc_ctx(pid, vid, None))

    @app.get("/videos/{pid}/{vid}/io-status", response_class=HTMLResponse)
    def video_io_status(request: Request, pid: int, vid: str):
        """Dòng tiến độ dựng lại intro / outro (hộp Cài đặt riêng) — tự hỏi lại 2 s / lần tới khi xong."""
        from .. import autoio
        if not _cover_row(pid, vid):
            return PlainTextResponse("", 404)
        return render(request, "_io_status.html", pid=pid, vid=vid, job=autoio.job(pid, vid), now_ts=time.time())

    @app.get("/videos/{pid}/{vid}/settings", response_class=HTMLResponse)
    def video_settings_get(request: Request, pid: int, vid: str, part: str = ""):
        return vset_html(request, pid, vid, part=part)

    @app.post("/videos/{pid}/{vid}/settings", response_class=HTMLResponse)
    async def video_settings_post(request: Request, pid: int, vid: str):
        """act=apply: ô khác cài đặt kênh = riêng của video, giống = theo kênh. Video đã edit (chưa gửi) thì áp ngay
        bằng cách ít tốn nhất (VIDEO_KEY_GROUPS): full -> Edit lại · io -> dựng lại intro / outro · cover -> làm lại ảnh
        cover · caption -> viết lại caption. act=reset (key) / reset_all = về theo kênh (rồi áp như trên)."""
        from ..store import DEFAULT_PAGE_SETTINGS, VIDEO_KEYS, parse_number
        form = await request.form()
        act = form.get("act") or "apply"
        part = "io" if form.get("part") == "io" else ""

        def vset(*a):           # trả lại đúng khung đang sửa (tab Intro · outro hoặc Cài đặt riêng)
            return vset_html(request, pid, vid, *a, part=part)
        v = store.one("SELECT v.*, p.name, p.platform, p.settings FROM videos v JOIN pages p ON p.id=v.page_id "
                      "WHERE v.page_id=? AND v.id=?", (pid, vid))
        if not v:
            return PlainTextResponse("Không tìm thấy video", 404)
        if v["status"] in ("uploading", "scheduled", "uploaded"):
            return vset("Video đã gửi lên nền tảng — không đổi cài đặt được nữa", False)
        ch = store.page_settings(v)
        old_eff = store.video_settings(v, v)
        own = store.video_overrides(v)
        if act == "reset":
            own.pop(str(form.get("key") or ""), None)
        elif act == "reset_all":     # chỉ bỏ phần đang xem (intro · outro hoặc phần còn lại)
            own = {k: x for k, x in own.items() if (VIDEO_KEYS.get(k) == "io") != (part == "io")}
        elif act == "apply":
            # chỉ các ô có trong hộp (ô cover ẩn với kênh không đăng TikTok — ô tick vắng mặt không được hiểu là "tắt")
            for k in dict.fromkeys(form.getlist("keys")):
                if k not in VIDEO_KEYS:
                    continue
                d = DEFAULT_PAGE_SETTINGS[k]
                if isinstance(d, bool):
                    val = form.get(k) == "on"
                elif k not in form:
                    continue
                elif isinstance(d, (int, float)):
                    try:
                        val = parse_number(form.get(k), d)
                    except ValueError:
                        return vset(f"Ô {k} phải là số", False)
                else:
                    val = str(form.get(k))[:2000]
                if val == ch.get(k):
                    own.pop(k, None)
                else:
                    own[k] = val
        else:
            return PlainTextResponse("Thao tác không hợp lệ", 400)
        store.x("UPDATE videos SET overrides=? WHERE id=? AND page_id=?",
                (json.dumps(own, ensure_ascii=False) if own else None, vid, pid))
        v = store.one("SELECT v.*, p.name, p.platform, p.settings, p.account_id, p.asset_id, p.profile_id, p.id pid "
                      "FROM videos v JOIN pages p ON p.id=v.page_id WHERE v.page_id=? AND v.id=?", (pid, vid))
        new_eff = store.video_settings(v, v)
        changed = {k for k in VIDEO_KEYS if old_eff.get(k) != new_eff.get(k)}
        if not changed:
            return vset("Không có gì thay đổi")
        edited = (data / "edited" / f"p{pid}_{vid}.mp4").is_file()
        if v["status"] not in ("review",) + QUEUED or not edited:
            return vset("Đã lưu — dùng khi edit video này")
        return vset(*_apply_video_settings(v, changed, new_eff))

    def _apply_video_settings(v, changed: set, s: dict) -> tuple[str, bool]:
        from .. import autoio, cover
        from ..store import VIDEO_KEYS
        pid, vid = v["page_id"], v["id"]
        page = store.one("SELECT * FROM pages WHERE id=?", (pid,))
        kinds = {VIDEO_KEYS[k] for k in changed}
        io_ok = (autoio.base_path(data, pid, vid).is_file() and autoio.io_state(data, pid, vid) is not None)
        tt = page["platform"] == "tiktok" or bool(int(s.get("tiktok_mirror") or 0))
        if "full" in kinds or ("io" in kinds and not io_ok) or ("io" in kinds and s.get("auto_intro")
                                                                 and cover.state(data, pid, vid) is None):
            err = _reedit(pid, vid, v, "Cài đặt riêng: edit lại")
            if err:     # cài đặt riêng VẪN được lưu -> nói rõ, không để người dùng tưởng mất
                return f"Đã lưu cài đặt riêng — nhưng chưa edit lại ngay được: {err}", False
            return "Đã lưu — đang edit lại video theo cài đặt mới, xong về Chờ duyệt", True
        parts = []
        if "caption" in kinds:
            parts.append("caption")
        if "cover" in kinds and tt:
            parts.append("cover")
        do_io = "io" in kinds or ("cover" in kinds and s.get("auto_intro"))
        if do_io:
            parts.append("intro / outro")
        if not parts:
            return "Đã lưu", True
        # video đã duyệt (chờ đăng / chờ gửi lịch) mà nội dung sắp đổi -> về Chờ duyệt TRƯỚC khi đổi: worker không đăng
        # bản đang sửa dở, người dùng xem lại bản mới rồi mới duyệt
        back = store.set_video_if(vid, pid, QUEUED, status="review")
        if back:
            store.log(f"[{page['name']}] {vid}: đổi Cài đặt riêng -> về Chờ duyệt (duyệt lại bản mới)", page_id=pid)

        def still_ok():
            r = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            return bool(r) and r["status"] in ("review",) + QUEUED

        def fn():
            from .. import progress
            if "caption" in parts:
                from .. import ai_caption, subtitles
                progress.step("Viết lại caption" + (" (AI)" if s.get("caption_ai") else ""))
                vi = v["desc_vi"]
                if vi is None:
                    vi = subtitles.translate_desc(v["desc"] or "", _sub_cfg())
                if s.get("caption_ai") and "{desc_vi}" in s["caption_template"]:
                    vi = ai_caption.write(v["desc"] or "", vi or "", page["name"], _sub_cfg()) or vi
                progress.check()
                cap = s["caption_template"].replace("{desc_vi}", vi or "").replace("{desc}", v["desc"] or "").strip()
                store.set_video_if(vid, pid, ("review",) + QUEUED, caption=cap)
            if "cover" in parts:
                progress.step("Làm lại cover")
                st = cover.state(data, pid, vid)
                if st is None and s.get("tt_cover", True):
                    cover.make(data, pid, vid, data / "raw" / f"{vid}.mp4", v["caption"] or "", v["desc_vi"] or "",
                               hflip=bool(s.get("hflip")), style=s.get("tt_cover_style") or "frame", step=progress.step)
                elif st is not None:
                    cover.edit(data, pid, vid, style=s.get("tt_cover_style") if "tt_cover_style" in changed else None,
                               off=(not s.get("tt_cover", True)) if "tt_cover" in changed else None)
                progress.check()
            if do_io:
                st = autoio.io_state(data, pid, vid) or {}
                if "outro_cta" in changed:
                    st.get("texts", {}).pop("outro_cta", None)
                    autoio._save(data, pid, vid, st)
                autoio.rerender(data, page, vid, s, worker.page_edit_cfg(page, s).get("dub"), still_ok, replan=True)
            return "Đã áp dụng: " + ", ".join(parts)
        why = _video_job(page, vid, "Áp dụng cài đặt riêng", fn)
        if why:
            return why, False
        return ("Đã lưu — đang áp dụng (" + ", ".join(parts) + "), xem ở bảng tiến trình"
                + (". Video đã về Chờ duyệt: duyệt lại sau khi xem bản mới" if back else ""), True)

    def _reedit(pid: int, vid: str, row, why: str) -> str:
        """Đưa video đã edit (chưa gửi lên nền tảng) về Đã tải + hàng chờ Edit ngay. Trả lỗi ("" = được)."""
        if not (data / "raw" / f"{vid}.mp4").exists():
            return "Không còn file video gốc trên máy (đã bị dọn) nên không edit lại được."
        allowed = ("review",) + QUEUED
        if not store.set_video_if(vid, pid, allowed, status="downloaded", error=None):
            return "Video vừa đổi trạng thái (có thể đang được đăng) — tải lại trang để xem mới."
        try:
            r = worker.request_edit(pid, vid)
        except RuntimeError as e:
            store.set_video_if(vid, pid, ("downloaded",), status=row["status"])
            return str(e)
        store.log(f"[{row['name']}] {why} {vid} (đang ở {STATUS_VI.get(row['status'], row['status'])})"
                  + (" — chờ việc đang chạy xong" if r == "queued" else ""), page_id=pid)
        return ""

    @app.post("/videos/{pid}/{vid}/reedit", response_class=HTMLResponse)
    def video_reedit(request: Request, pid: int, vid: str):
        """Nút "Edit lại" (hộp xem): video đã edit nhưng CHƯA gửi lên nền tảng (Chờ duyệt / Đã duyệt / chờ gửi lịch)
        -> về "Đã tải" rồi vào hàng chờ Edit ngay, edit lại theo cài đặt kênh hiện tại (vd. sau khi bật giữ tiếng
        mèo, 2026-11-27). Đổi trạng thái bằng set_video_if: video worker đang đăng (uploading) / đã gửi (scheduled)
        không bị đụng. Bản edit mới xong thì phải duyệt lại."""
        row = store.one("SELECT v.status, p.name FROM videos v JOIN pages p ON p.id=v.page_id "
                        "WHERE v.id=? AND v.page_id=?", (vid, pid))
        if not row:
            return PlainTextResponse("Không tìm thấy video", 404)
        allowed = ("review",) + QUEUED
        if row["status"] not in allowed:
            return PlainTextResponse(f'Chỉ edit lại được video chưa gửi lên nền tảng — video này đang ở '
                                     f'"{STATUS_VI.get(row["status"], row["status"])}".', 400)
        err = _reedit(pid, vid, row, "Bấm Edit lại")
        if err:
            return PlainTextResponse(err, 400)
        return view_html(request, pid, vid, msg="Đã đưa vào hàng chờ edit lại theo cài đặt kênh hiện tại — "
                                                "edit xong video về Chờ duyệt (bản edit cũ được thay)")

    @app.post("/videos/{pid}/{vid}/edit-cancel", response_class=HTMLResponse)
    def video_edit_cancel(request: Request, pid: int, vid: str):
        """Bỏ video khỏi hàng chờ Edit ngay (đang edit rồi thì dùng nút Dừng)."""
        if worker.cancel_manual(pid, vid):
            store.log(f"Huỷ Edit ngay {vid}", page_id=pid)
        return render(request, "_edit_btn.html", pid=pid, vid=vid, compact=request.query_params.get("c") == "1")

    @app.post("/videos/delete")
    async def videos_delete(request: Request):
        """Xoá video khỏi danh sách (1 video hoặc hàng loạt — ô chọn ở trang Video / trang kênh, nút Xoá ở hộp xem).
        Form: `v` = "<page_id>:<video_id>" (lặp được). Chỉ xoá video ở trạng thái DELETABLE (chưa gửi lên nền tảng,
        không trong hàng chờ đăng), bỏ qua video worker đang tải / edit. Chống trùng chỉ theo id đang có trong danh
        sách kênh -> quét lại gặp id đã xoá thì thêm lại như video mới. Xoá kèm file gốc / bản edit / ảnh nhỏ trên máy (file gốc giữ nếu kênh khác còn dùng)."""
        from .plan import DELETABLE
        form = await request.form()
        items = []
        for raw in form.getlist("v")[:2000]:
            m = re.fullmatch(r"(\d{1,9}):([\w-]{1,64})", str(raw))
            if m and (int(m[1]), m[2]) not in items:
                items.append((int(m[1]), m[2]))
        if not items:
            return PlainTextResponse("Chưa chọn video nào", 400)
        done, busy, kept = [], 0, 0
        for pid, vid in items:
            if worker.edit_state(pid, vid) == "running":
                busy += 1           # đang tải / edit video này -> để yên (bấm Dừng trước nếu muốn xoá)
                continue
            worker.cancel_manual(pid, vid)
            if not store.delete_video_if(vid, pid, DELETABLE):
                kept += 1
                continue
            done.append((pid, vid))
            for f in (data / "edited" / f"p{pid}_{vid}.mp4", data / "thumbs" / f"p{pid}_{vid}.jpg"):
                f.unlink(missing_ok=True)
            from .. import autoio, cover, editproj
            cover.remove(data, pid, vid)
            autoio.remove(data, pid, vid)
            editproj.remove(data, pid, vid)
            if not store.one("SELECT 1 FROM videos WHERE id=?", (vid,)):
                (data / "raw" / f"{vid}.mp4").unlink(missing_ok=True)
        for pid in sorted({p for p, _ in done}):
            ids = [v for p, v in done if p == pid]
            store.log(f"Xoá {len(ids)} video khỏi danh sách: {', '.join(ids[:10])}{' …' if len(ids) > 10 else ''}",
                      page_id=pid)
        if not done:
            why = []
            if busy:
                why.append(f"{busy} video đang được tải / edit (bấm Dừng trước)")
            if kept:
                why.append(f"{kept} video đã duyệt / đang đăng / đã đăng — không xoá được")
            return PlainTextResponse("Không xoá được video nào: " + "; ".join(why or ["video không còn"]), 400)
        msg = f"Đã xoá {len(done)} video"
        if busy or kept:
            msg += f" — bỏ qua {busy + kept} video đang làm / đã duyệt / đã đăng"
        # base.html bắt sự kiện dy-deleted: hiện thông báo, đóng hộp xem, bỏ chọn, vẽ lại trang ngay
        # (header HTTP chỉ ASCII -> json.dumps mặc định thoát \uXXXX)
        return PlainTextResponse(msg, headers={"HX-Trigger": json.dumps({"dy-deleted": msg})})

    @app.post("/videos/{pid}/{vid}/{action}")
    def video_action(pid: int, vid: str, action: str, caption: str = Form(None)):
        # mỗi thao tác chỉ hợp lệ từ vài trạng thái; đổi có điều kiện (nguyên tử) để trang mở lâu / bấm muộn không
        # ghi đè việc worker vừa làm (vd đã gửi lịch lên FB rồi mới bấm Huỷ lịch -> bài vẫn nằm trên FB)
        rules = {
            "approve": ("approved", ("review",)),
            "publish_now": ("publish_now", ("review", "approved")),
            "reject": ("rejected", ("new", "downloaded", "review", "approved", "publish_now", "schedule_pending",
                                    "failed")),
            "retry": ("downloaded", ("failed",)),
            "unschedule": ("review", ("schedule_pending",)),
            "save": (None, ("new", "downloaded", "review", "approved", "publish_now", "schedule_pending", "failed")),
        }
        if action not in rules:
            return HTMLResponse('<div class="done" style="color:var(--err)">Thao tác không hợp lệ</div>', status_code=400)
        new, allowed = rules[action]
        if action == "retry" and not (data / "raw" / f"{vid}.mp4").exists():
            new = "new"         # lỗi ở bước tải (chưa có file gốc) -> tải lại, không đưa thẳng sang edit
        fields = {"caption": caption} if caption is not None else {}
        if new:
            fields.update(status=new, error=None)
            if action == "unschedule":
                fields["scheduled_at"] = None
        ok = store.set_video_if(vid, pid, allowed, **fields) if fields else True
        if not ok:
            cur = store.one("SELECT status FROM videos WHERE id=? AND page_id=?", (vid, pid))
            now = STATUS_VI.get(cur["status"], cur["status"]) if cur else "không còn"
            hint = (" — lịch đã gửi lên nền tảng, hãy gỡ bài hẹn giờ ngay trên Facebook / TikTok"
                    if cur and cur["status"] == "scheduled" else " — tải lại trang để xem trạng thái mới")
            return HTMLResponse(f'<div class="done" style="color:var(--err)">Không làm được: video đang ở trạng thái '
                                f'"{now}"{hint}</div>')
        if action in ("unschedule", "reject"):
            # huỷ lịch / bỏ video -> lượt đăng kèm TikTok chưa đăng của nó cũng bỏ (trước: TikTok vẫn đăng theo giờ cũ)
            store.x("DELETE FROM crossposts WHERE video_id=? AND src_page_id=? AND status='pending'", (vid, pid))
        return HTMLResponse(f'<div class="done">{STATUS_VI.get(new, "Đã lưu") if new else "Đã lưu caption"}</div>')

    # ---------------- Tiến trình ----------------
    @app.get("/queue", response_class=HTMLResponse)
    def queue(request: Request, status: str | None = None, page: int = 1, q: str = "", ch: str = "",
              sort: str = ""):
        ch = int(ch) if ch.isdecimal() else None     # ô chọn "Mọi kênh" gửi ch= rỗng (trước: 422)
        from .plan import VIDEO_SORTS
        sort = sort if sort in VIDEO_SORTS else ""
        per = 50        # chia trang: 100 dòng = ~300 KB HTML vẽ lại mỗi lần dữ liệu đổi (đo 2026-12-02)
        page = max(1, page)
        conds, args = [], []
        from .plan import AI_COND, VIDEO_GROUPS
        grp = {k: sts for k, _, sts, _ in VIDEO_GROUPS}
        if status == "ai":          # tab Video AI: mọi trạng thái
            conds.append(AI_COND)
        elif status in grp:         # nhóm trạng thái (giống tab trang kênh): Đang xử lý = Tìm thấy + Đã tải…
            conds.append(f"v.status IN ({','.join('?' * len(grp[status]))})"); args += list(grp[status])
        elif status:
            conds.append("v.status=?"); args.append(status)
        if ch:
            conds.append("v.page_id=?"); args.append(ch)
        if q.strip():
            c, a = search_cond(q)
            conds.append(c); args += a
        where, args = (" WHERE " + " AND ".join(conds) if conds else ""), tuple(args)
        total = store.one("SELECT COUNT(*) n FROM videos v" + where, args)["n"]
        sql = ("SELECT v.*, p.name page_name FROM videos v JOIN pages p ON p.id=v.page_id" + where
               + " ORDER BY " + (VIDEO_SORTS[sort][1] if sort else "v.updated_at DESC") + " LIMIT ? OFFSET ?")
        from . import plan
        totals = store.counts(ch)      # số trên tab theo kênh đang lọc (trước: luôn đếm mọi kênh — soát 2026-12-05)
        ai_total = store.one(f"SELECT COUNT(*) n FROM videos v WHERE {AI_COND}" + (" AND v.page_id=?" if ch else ""),
                             (ch,) if ch else ())["n"]
        groups = [{"key": k, "label": l, "n": ai_total if sts is None else sum(totals.get(x, 0) for x in sts)}
                  for k, l, sts, _ in VIDEO_GROUPS]
        return render(request, "queue.html", videos=store.q(sql, (*args, per, (page - 1) * per)),
                      totals=totals, groups=groups, cur=status, page=page, pages=max(1, -(-total // per)), total=total,
                      q=q, ch=ch, sort=sort, chans=plan.nav_pages(store),
                      ai_total=ai_total)

    # ---------------- API giọng nói cho app khác (voice_api.py): máy chủ riêng cổng 3920, bắt khoá ----------------
    def _api_ctx(**kw) -> dict:
        from .. import vs_api
        try:
            profs = vs_api.profiles(cfg)
        except vs_api.VSError:
            profs = vs_api.cached_profiles()
        import shutil
        from .. import ai
        from ..voice_api import KIND, SCOPES
        from ..voice_api_docs import ROUTES
        own = None if shutil.which("claude") else ai.exe("claude")       # bản dytool tự cài không nằm trong PATH
        cl = f'& "{own}"' if own else "claude"
        return {"api": voice_api, "api_voices": profs, "api_err": "", "api_new": "", "api_routes": [r[:3] for r in ROUTES], "api_kind": KIND, "api_claude": cl, "api_scopes": SCOPES, **kw}

    def _api_box(request: Request, **kw) -> HTMLResponse:
        return tpl.TemplateResponse(request, "_vs_api.html", _api_ctx(**kw))

    @app.post("/voicestudio/api/set", response_class=HTMLResponse)
    async def vs_api_set(request: Request):
        """Đổi cài đặt: on / lan (1 | 0), port, voice. Áp dụng ngay."""
        from starlette.concurrency import run_in_threadpool
        form = await request.form()
        g = lambda k: str(form.get(k) or "").strip()
        new: dict = {k: g(k) == "1" for k in ("on", "lan") if k in form}
        if "voice" in form:
            new["voice"] = g("voice")[:64]
        if "port" in form:
            port = int(g("port")) if g("port").isdecimal() else 0
            if not 1024 <= port <= 65535 or port in (_LOCAL_PORT, 3910):
                return await run_in_threadpool(_api_box, request, api_err="Cổng phải từ 1024 tới 65535, khác cổng dytool đang dùng")
            new["port"] = port
        voice_api.save(**new)
        if set(new) != {"voice"}:
            ok = await run_in_threadpool(voice_api.apply)
            on = bool(voice_api.set.get("on"))
            store.log(f"API giọng nói: {'tắt' if not on else voice_api.urls()[-1] if ok else voice_api.error}", "info" if ok else "error")
        return await run_in_threadpool(_api_box, request)

    @app.post("/voicestudio/api/key", response_class=HTMLResponse)
    def vs_api_key(request: Request, name: str = Form(""), scope: list[str] = Form([])):
        try:
            return _api_box(request, api_new=voice_api.new_key(name, scope or None))
        except ValueError as e:
            return _api_box(request, api_err=str(e))

    @app.post("/voicestudio/api/key/{kid}/scope")
    async def vs_api_key_scope(request: Request, kid: str):
        """Bật / tắt 1 quyền của khoá, có hiệu lực ngay."""
        form = await request.form()
        voice_api.set_scope(kid, str(form.get("scope") or ""), form.get("on") == "1")
        return Response(status_code=204)

    @app.post("/voicestudio/api/key/{kid}/hook")
    def vs_api_key_hook(kid: str):
        """Mã ký webhook của khoá, trang chép vào khay nhớ tạm."""
        s = voice_api.hook_secret(kid)
        return PlainTextResponse(s) if s else PlainTextResponse("Không còn khoá này", 400)

    @app.post("/voicestudio/api/key/{kid}/drop", response_class=HTMLResponse)
    def vs_api_key_drop(request: Request, kid: str):
        if name := voice_api.drop_key(kid):
            store.log(f"API giọng nói: đã thu hồi khoá {name}")
        return _api_box(request)

    @app.get("/partials/vs-api-log", response_class=HTMLResponse)
    def vs_api_log(request: Request):
        from ..voice_api import KIND
        return tpl.TemplateResponse(request, "_vs_api_log.html", {"api": voice_api, "api_kind": KIND})

    @app.post("/voicestudio/api/job/{jid}/stop", response_class=HTMLResponse)
    def vs_api_job_stop(request: Request, jid: str):
        voice_api.cancel_job(jid)
        return vs_api_log(request)

    def _api_kept(request: Request, jid: str, act) -> HTMLResponse:
        """Thao tác 1 việc nền trong bảng Hoạt động."""
        from ..voice_api import Err
        r = voice_api.box.get(jid)
        if not r:
            return PlainTextResponse("Việc này không còn nữa", 400)
        try:
            act(r)
        except Err as e:
            return PlainTextResponse(e.message, 400)
        return vs_api_log(request)

    @app.post("/voicestudio/api/kept/{jid}/cancel", response_class=HTMLResponse)
    def vs_api_kept_cancel(request: Request, jid: str):
        return _api_kept(request, jid, lambda r: voice_api.kept_cancel(r, "Đã huỷ trong dytool"))

    @app.post("/voicestudio/api/kept/{jid}/retry", response_class=HTMLResponse)
    def vs_api_kept_retry(request: Request, jid: str):
        return _api_kept(request, jid, voice_api.kept_retry)

    @app.post("/voicestudio/api/kept/{jid}/drop", response_class=HTMLResponse)
    def vs_api_kept_drop(request: Request, jid: str):
        return _api_kept(request, jid, voice_api.kept_drop)

    def _api_out(src: str, what: str):
        """File tải về: src = try (ô thử) | mã việc nền; what = audio | srt | tên file của việc. -> (Path | bytes, tên, đuôi, kiểu) hoặc None."""
        from ..voice_api import MIMES, subs
        if src == "try":
            t = voice_api.trial
            if not t or not t["job"].result:
                return None
            audio, words = t["job"].result
            if what == "audio":
                return audio, "dytool-thu.mp3", ".mp3", "audio/mpeg"
            return (subs(words["segs"], "srt").encode("utf-8"), "dytool-thu.srt", ".srt", "application/x-subrip") if words else None
        r = voice_api.box.get(src)
        if not r or r["status"] != "completed":
            return None
        d = voice_api.box.dir(r)
        if f := voice_api.main_file(r) if what == "audio" else voice_api.out_file(r, what):
            ext = f.suffix[1:]
            return f, f"dytool-{src[4:12]}{'' if what == 'audio' else '-' + f.stem}.{ext}", "." + ext, MIMES[ext]
        if what == "srt" and (d / "transcript.json").is_file():
            segs = json.loads((d / "transcript.json").read_text("utf-8"))["segs"]
            return subs(segs, "srt").encode("utf-8"), f"dytool-{src[4:12]}.srt", ".srt", "application/x-subrip"
        return None

    @app.get("/voicestudio/api/out")
    def vs_api_out(src: str = "", what: str = "audio", play: int = 0):
        out = _api_out(src, what)
        if not out:
            return PlainTextResponse("File này không còn nữa", 404)
        body, name, _, kind = out
        if isinstance(body, Path):
            return FileResponse(body, media_type=kind, filename=name)
        return Response(body, media_type=kind, headers={} if play else {"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/voicestudio/api/out/save")
    def vs_api_out_save(src: str = "", what: str = "audio"):
        if not getattr(app.state, "save_dialog", None):
            return Response(status_code=404)
        out = _api_out(src, what)
        if not out:
            return PlainTextResponse("File này không còn nữa", 400)
        body, name, ext, _ = out
        return _save_as(None, body, name, ext, ("Phụ đề (*.srt)",) if ext == ".srt" else ("File nén (*.zip)",) if ext == ".zip" else ("Video (*.mp4)",) if ext == ".mp4" else (f"Âm thanh (*{ext})",), "kết quả API")

    @app.post("/voicestudio/api/try", response_class=HTMLResponse)
    def vs_api_try(request: Request, text: str = Form(""), voice: str = Form(""), pace: str = Form("relaxed"), stamps: str = Form("")):
        from ..voice_api import Err
        try:
            voice_api.try_say(voice or "default", text, pace, stamps == "1")
        except Err as e:
            return PlainTextResponse(e.message, 400)
        return vs_api_trial(request)

    @app.get("/partials/vs-api-try", response_class=HTMLResponse)
    def vs_api_trial(request: Request):
        return tpl.TemplateResponse(request, "_vs_api_try.html", {"api": voice_api, "poll": True})

    @app.get("/voicestudio/api/docs/{name}")
    def vs_api_docs(name: str):
        """Tài liệu để chép: ai.md (đưa cho AI viết script) | openapi.json. Không chứa khoá thật."""
        from .. import voice_api_docs as docs
        url = voice_api.urls()[0]
        if name == "ai.md":
            return PlainTextResponse(docs.markdown(url))
        if name == "openapi.json":
            return PlainTextResponse(json.dumps(docs.spec(url), ensure_ascii=False, indent=1))
        return PlainTextResponse("Không có", 404)

    @app.post("/voicestudio/api/log/clear", response_class=HTMLResponse)
    def vs_api_log_clear(request: Request):
        voice_api.clear_log()
        return vs_api_log(request)

    # ---------------- Mở trên điện thoại (remote.py): máy chủ thứ 2 cho mạng nhà, bắt mật khẩu ----------------
    from .. import remote as _remote
    from ..instance import PORT as _LOCAL_PORT

    def _remote_ctx() -> dict:
        d = _remote.load()
        port = int(d.get("port") or _remote.DEFAULT_PORT)
        return {"rm": d, "rm_port": port, "rm_running": _remote.running(),
                "rm_urls": [f"http://{ip}:{port}" for ip in _remote.lan_ips()]}

    @app.post("/settings/remote", response_class=HTMLResponse)
    async def remote_set(request: Request):
        """Cài đặt › Điện thoại: bật / tắt máy chủ mạng nhà, đặt mật khẩu (≥ 8 ký tự), cổng."""
        form = await request.form()
        d = _remote.load()
        msg, err = "", False
        pw = str(form.get("password") or "")
        on = form.get("on") == "on"
        try:
            port = int(form.get("port") or d.get("port") or _remote.DEFAULT_PORT)
        except ValueError:
            port = 0            # chữ / số lẻ -> báo lỗi bên dưới, không lặng lẽ thành cổng mặc định
        if not 1024 <= port <= 65535 or port == _LOCAL_PORT:
            msg, err = "Cổng phải từ 1024 tới 65535 và khác cổng của app", True
        elif pw and len(pw.strip()) < 8:
            msg, err = "Mật khẩu cần ít nhất 8 ký tự (không tính dấu cách)", True
        elif on and not (pw or d.get("password")):
            msg, err = "Đặt mật khẩu trước khi bật", True
        elif on and not _remote.serving_on(port) and not _remote.port_free(port):
            # uvicorn chạy ở luồng phụ, lỗi "cổng đã dùng" không về tới đây -> kiểm tra trước, không báo "Đã bật" sai
            msg, err = f"Cổng {port} đang bị chương trình khác dùng — nhập cổng khác rồi Lưu", True
        else:
            if pw:
                d["password"] = _remote.hash_pw(pw)
                _remote._sessions.clear()       # đổi mật khẩu -> điện thoại đang đăng nhập phải đăng nhập lại
            changed = port != int(d.get("port") or _remote.DEFAULT_PORT)
            d.update(on=on, port=port)
            _remote.save(d)
            if not on or changed:
                _remote.stop()
            if on:
                _remote.start(app, _LOCAL_PORT)
                msg = "Đã bật — mở link bên dưới trên điện thoại (cùng wifi). Windows hỏi tường lửa thì bấm Cho phép"
            else:
                msg = "Đã tắt"
            store.log(f"Mở trên điện thoại: {'bật, cổng ' + str(port) if on else 'tắt'}")
        ctx = _remote_ctx()
        if err:     # báo lỗi: giữ đúng thứ vừa nhập (trước: form vẽ lại theo dữ liệu đã lưu, bấm Lưu lần nữa = tắt)
            ctx["rm"] = {**ctx["rm"], "on": on}
            ctx["rm_port"] = str(form.get("port") or ctx["rm_port"])[:6]
        return tpl.TemplateResponse(request, "_remote.html", {**ctx, "msg": msg, "err": err})

    app.state.remote_ctx = _remote_ctx

    # ---------------- Sao lưu / khôi phục (backup.py) ----------------
    _backup_lock = threading.Lock()
    _backups: dict[str, Path] = {}          # mã -> file .zip vừa tạo, chờ tải

    @app.post("/settings/backup/make")
    def backup_make():
        """Tạo file .zip (có dự án dytool Edit thì mất vài giây tới vài phút) -> mã để tải + lời nhắn."""
        import secrets
        from .. import backup, updates
        if not _backup_lock.acquire(blocking=False):
            return PlainTextResponse("Đang tạo bản sao lưu, chờ xong rồi bấm lại", 400)
        try:
            info: dict = {}
            out = backup.export(store, data, updates.installed("dytool") or "", info)
        except OSError as e:
            return PlainTextResponse(f"Không tạo được bản sao lưu: {e}", 400)
        finally:
            _backup_lock.release()
        key = secrets.token_hex(8)
        _backups[key] = out
        store.log("Tạo bản sao lưu dữ liệu")
        msg, warn = f"Đã tạo bản sao lưu ({max(1, round(out.stat().st_size / 1e6))} MB)", False
        ed = info.get("edit")
        if ed:
            msg += f", gồm {ed['projects']} dự án dytool Edit"
            if ed["skipped"]:
                warn = True
                msg += f". {len(ed['skipped'])} file quá lớn nên không kèm theo: {', '.join(ed['skipped'][:3])}" + ("…" if len(ed["skipped"]) > 3 else "")
        elif info.get("edit_error"):
            warn = True
            msg += f". CHƯA có dự án dytool Edit: {info['edit_error']}"
        return {"key": key, "msg": msg, "warn": warn}

    @app.get("/settings/backup")
    def backup_download(key: str = ""):
        """Tải file .zip vừa tạo (không gồm phiên đăng nhập / mật khẩu / video Douyin). Thư mục tạm xoá sau khi gửi xong."""
        import shutil
        from starlette.background import BackgroundTask
        out = _backups.pop(key, None)
        if not out or not out.is_file():
            return PlainTextResponse("Bản sao lưu này đã tải xong. Bấm Tải bản sao lưu để tạo bản mới.", 404)
        return FileResponse(out, filename=out.name, media_type="application/zip",
                            background=BackgroundTask(shutil.rmtree, out.parent, ignore_errors=True))

    def _edit_note(st: str) -> str:
        if not st:
            return ""
        if st == "ok":
            return " Dự án dytool Edit sẽ có lại ở lần mở dytool Edit kế tiếp; đang mở thì đóng rồi mở lại."
        import html
        return f" Dự án dytool Edit CHƯA khôi phục: {html.escape(st)}"

    @app.post("/settings/restore", response_class=HTMLResponse)
    async def backup_restore(request: Request):
        """Khôi phục từ file .zip sao lưu. Chặn khi chạy tự động đang bật / đang có việc (đổi CSDL giữa lúc worker ghi)."""
        import shutil
        import tempfile
        from starlette.concurrency import run_in_threadpool
        from .. import backup, updates
        if worker._loop_alive() or worker._busy.locked():
            return PlainTextResponse("Tắt Chạy tự động và chờ việc đang làm xong rồi mới khôi phục", 400)
        form = await request.form()
        f = form.get("file")
        if not f or not getattr(f, "filename", ""):
            return PlainTextResponse("Chọn file .zip sao lưu", 400)
        tmp = Path(tempfile.mkdtemp(prefix="dytool-up-"))
        try:
            await _save_upload(f, tmp / "b.zip", 4096)
            # giữ khoá việc nặng suốt lúc khôi phục: không việc tải / edit / đăng nào bắt đầu giữa chừng (review 2026-12-02)
            if not worker._busy.acquire(blocking=False):
                return PlainTextResponse("dytool vừa bắt đầu 1 việc — chờ xong rồi khôi phục", 400)
            try:
                r = await run_in_threadpool(backup.restore, store, data, tmp / "b.zip", updates.installed("dytool") or "")
            finally:
                worker._busy.release()
        except (ValueError, backup.BackupError) as e:
            return PlainTextResponse(str(e), 400)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        store.log(f"Khôi phục dữ liệu từ bản sao lưu (bản {r['from_version'] or '?'}, {r['files']} file) — dữ liệu cũ "
                  f"đã sao lưu ở {r['auto_backup']}")
        if r.get("held"):
            store.log(f"{r['held']} video đang chờ đăng trong bản sao lưu đã được đưa về Chờ duyệt — kiểm tra trên "
                      "Facebook / TikTok trước khi duyệt lại", "warn")
        return HTMLResponse(f'<div class="notice" role="status"><span style="min-width:0;overflow-wrap:anywhere">Đã khôi phục '
                            f'({r["files"]} file kèm theo). Dữ liệu trước đó đã được sao lưu ở <code>{r["auto_backup"]}'
                            f'</code>. Đăng nhập lại các tài khoản ở trang Tài khoản.{_edit_note(r["edit"])}</span></div>')
    # bật lại máy chủ mạng nhà lúc mở app (nếu đã bật) — đợi máy chủ chính lên trước
    threading.Timer(5, lambda: _remote.start(app, _LOCAL_PORT)).start()
    threading.Timer(3, voice_api.apply).start()        # API giọng nói (nếu đã bật)

    # làm nóng lúc mở app (người dùng 2026-12-07: "mới mở app lên mở các tab siêu lâu"): hỏi trạng thái dịch vụ, số bản
    # cập nhật, trạng thái hệ thống + dịch sẵn các mẫu trang ở luồng nền -> cú bấm đầu tiên không phải chờ những thứ đó
    def _warm():
        from .. import updates
        from .. import services as _svc
        for f in (health, updates.pending, sys_ctx, lambda: _svc.vs_info(cfg)):
            try:
                f()
            except Exception:
                pass
        for n in ("base.html", "_macros.html", "home.html", "queue.html", "page.html", "channels.html", "calendar.html", "accounts.html",
                  "settings.html", "browsers.html", "voicestudio.html", "guide.html", "_statusbar.html",
                  "_progress.html", "_sb_pop.html", "_video_view.html"):
            try:
                tpl.env.get_template(n)
            except Exception:
                pass
    threading.Timer(1, _warm).start()

    # dytool Edit: gắn SAU CÙNG (file giao diện của nó ở gốc, đường dẫn nào dytool không có mới tới đây)
    from .. import edit_app as _ea
    if _dist := _ea.dist_dir():
        _ea.prepare()
        _ea.LIVE["app"] = _ea.create_app(_dist)
        app.mount("/", _ea.LIVE["app"], name="edit")

    return app


def _ago(ts) -> str:
    if not ts:
        return "—"
    d = int(time.time()) - int(ts)
    if d < 60:
        return "vừa xong"
    if d < 3600:
        return f"{d // 60} phút trước"
    if d < 86400:
        return f"{d // 3600} giờ trước"
    return f"{d // 86400} ngày trước"
