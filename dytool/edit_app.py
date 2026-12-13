"""dytool Edit — trình edit video độc lập (docs/editor-plan.md).

Tiến trình + cửa sổ riêng: `python -m dytool.edit_app`. Giao diện = bản dựng của D:\\dytool-edit (OpenReel, MIT) phục vụ qua
máy chủ nhỏ ở cổng cố định (dự án nằm trong IndexedDB theo địa chỉ -> đổi cổng là mất dự án). KHÔNG import worker / store / dub…:
không kênh, không tài khoản, không mạng vẫn chạy.

Việc máy chủ làm thay trình duyệt: đổi video WebView2 không giải mã được (H.265 của điện thoại, HDR, ProRes…) sang H.264."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
PORT = 8020
URL = f"http://127.0.0.1:{PORT}"
TITLE = "dytool Edit"
DATA = ROOT / "data" / "edit"
TMP = DATA / "tmp"
ID_RE = re.compile(r"[0-9a-f-]{8,40}")
RATES = {"24": 24.0, "25": 25.0, "30": 30.0, "50": 50.0, "60": 60.0, "120": 120.0, "24000/1001": 23.976, "30000/1001": 29.97, "60000/1001": 59.94}


def dist_dir() -> Path | None:
    """Bản dựng giao diện: gói kèm app (tools/edit) rồi tới thư mục mã nguồn cạnh dytool."""
    for p in (os.environ.get("DYTOOL_EDIT_DIST"), ROOT / "tools" / "edit", ROOT.parent / "dytool-edit" / "apps" / "web" / "dist"):
        if p and (Path(p) / "index.html").is_file():
            return Path(p)
    return None


# ---- đổi video ---------------------------------------------------------------------------------------------------------

class ConvertError(RuntimeError):
    pass


def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=codec_name,width,height,avg_frame_rate,color_transfer,pix_fmt:format=duration", "-of", "json", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        j = json.loads(r.stdout or "{}")
        s = j["streams"][0]
    except (ValueError, KeyError, IndexError):
        raise ConvertError("File này không có hình đọc được.") from None
    a, _, b = str(s.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(a) / float(b) if float(b or 0) else 0.0
    return {"codec": s.get("codec_name"), "fps": fps, "transfer": s.get("color_transfer") or "", "pix": s.get("pix_fmt") or "",
            "dur": float((j.get("format") or {}).get("duration") or 0)}


def steady_rate(fps: float) -> str:
    """Điện thoại quay tốc độ khung không đều (29,87…) -> đưa về tốc độ chuẩn gần nhất để tiếng luôn khớp hình."""
    if not fps:
        return "30"
    for name, r in RATES.items():                        # đúng số 23,976 / 29,97 / 59,94 thì giữ; lệch vì khung không đều -> số tròn
        if abs(r - fps) < 0.004:
            return name
    return min(("24", "25", "30", "50", "60", "120"), key=lambda n: abs(RATES[n] - fps))


def convert_cmd(src: Path, dst: Path, info: dict) -> list[str]:
    # FFmpeg tự xoay theo hướng ghi trong file; HDR (iPhone: HLG) phải nén dải sáng, không thì hình nhợt
    vf = []
    if info["transfer"] in ("arib-std-b67", "smpte2084"):
        vf += ["zscale=t=linear:npl=203", "format=gbrpf32le", "zscale=p=bt709", "tonemap=mobius:desat=0", "zscale=t=bt709:m=bt709:r=tv"]
    vf += ["scale=trunc(iw/2)*2:trunc(ih/2)*2", "format=yuv420p"]
    return ["ffmpeg", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", "-hwaccel", "auto", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", ",".join(vf), "-fps_mode", "cfr", "-r", steady_rate(info["fps"]), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
            "-g", "30", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "256k", "-ac", "2", "-map_metadata", "-1", "-movflags", "+faststart", str(dst)]


class Jobs:
    def __init__(self):
        self.pct: dict[str, int] = {}
        self.procs: dict[str, subprocess.Popen] = {}
        self.cancelled: set[str] = set()

    def run(self, jid: str, src: Path, dst: Path) -> None:
        info = probe(src)
        p = subprocess.Popen(convert_cmd(src, dst, info), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self.procs[jid] = p
        err: list[str] = []
        t = threading.Thread(target=lambda: err.extend(p.stderr), daemon=True)
        t.start()
        if jid in self.cancelled:            # bấm Huỷ lúc còn đang chép file
            p.kill()
        for ln in p.stdout:
            if ln.startswith("out_time_us=") and info["dur"] and ln[12:].strip().isdigit():
                self.pct[jid] = min(99, int(int(ln[12:]) / 1e4 / info["dur"]))
        rc = p.wait()
        t.join(2)
        if jid in self.cancelled:
            raise ConvertError("Đã huỷ.")
        if rc or not dst.is_file():
            print("dytool Edit: đổi video lỗi:", "".join(err)[-1500:], flush=True)
            raise ConvertError("Không đổi được video này. " + (err[-1].strip()[:200] if err else ""))

    def cancel(self, jid: str) -> None:
        self.cancelled.add(jid)
        p = self.procs.get(jid)
        if p and p.poll() is None:
            p.kill()

    def forget(self, jid: str) -> None:
        for d in (self.pct, self.procs):
            d.pop(jid, None)
        self.cancelled.discard(jid)


# ---- máy chủ -----------------------------------------------------------------------------------------------------------

def create_app(dist: Path) -> FastAPI:
    from starlette.background import BackgroundTask
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import ClientDisconnect

    app = FastAPI(title=TITLE, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.show = None
    jobs = Jobs()

    @app.middleware("http")
    async def guard(request: Request, call_next):
        """Chỉ nhận từ chính máy này (DNS rebinding) và từ chính trang này (CSRF); COOP + COEP để trang dùng được nhiều luồng."""
        host = request.headers.get("host") or ""
        if urlsplit("//" + host).hostname not in ("127.0.0.1", "localhost"):
            return PlainTextResponse("Chỉ nhận truy cập từ máy này", 400)
        if request.method not in ("GET", "HEAD"):
            src = request.headers.get("origin") or request.headers.get("referer")
            if src is not None and (src == "null" or urlsplit(src).netloc.lower() != host.lower()):
                return PlainTextResponse("Yêu cầu đến từ trang khác", 403)
        resp = await call_next(request)
        resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        resp.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if not request.url.path.startswith("/assets/"):      # tên file trong assets có mã băm -> nhớ được; còn lại hỏi lại
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    @app.get("/host/info")
    def info():
        return {"app": TITLE, "convert": bool(shutil.which("ffmpeg"))}

    @app.post("/host/show")
    def show():
        if app.state.show:
            app.state.show()
        return {"ok": True}

    @app.get("/host/convert/{jid}")
    def progress(jid: str):
        return {"pct": jobs.pct.get(jid)}

    @app.post("/host/convert/{jid}/cancel")
    def cancel(jid: str):
        if ID_RE.fullmatch(jid):
            jobs.cancel(jid)
        return {"ok": True}

    @app.post("/host/convert/{jid}")
    async def convert(jid: str, request: Request):
        if not ID_RE.fullmatch(jid):
            return JSONResponse({"error": "Mã việc không hợp lệ"}, 400)
        TMP.mkdir(parents=True, exist_ok=True)
        base = TMP / uuid.uuid4().hex
        src, dst = base.with_suffix(".src"), base.with_suffix(".mp4")

        def clean():
            jobs.forget(jid)
            for f in (src, dst):
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass
        try:
            size = int(request.headers.get("content-length") or 0)
            if size * 2 > shutil.disk_usage(TMP).free:
                raise ConvertError("Ổ đĩa không đủ chỗ trống để đổi video này.")
            with open(src, "wb") as f:
                async for chunk in request.stream():
                    await run_in_threadpool(f.write, chunk)
            await run_in_threadpool(jobs.run, jid, src, dst)
        except ConvertError as e:
            clean()
            return JSONResponse({"error": str(e)}, 422)
        except ClientDisconnect:
            clean()
            return PlainTextResponse("", 499)
        except BaseException:
            clean()
            raise
        return FileResponse(dst, media_type="video/mp4", background=BackgroundTask(clean))

    app.mount("/", StaticFiles(directory=str(dist), html=True), name="ui")
    return app


# ---- cửa sổ ------------------------------------------------------------------------------------------------------------

def running() -> bool:
    import httpx
    try:
        # cổng đóng: Windows thử lại ~2 s mới báo -> chỉ chờ nối 0,3 s
        return httpx.get(URL + "/host/info", timeout=httpx.Timeout(2, connect=0.3)).json().get("app") == TITLE
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


def show_running() -> bool:
    import httpx
    try:
        return httpx.post(URL + "/host/show", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


def launch() -> None:
    """Mở từ dytool: qua `cmd /c start` để KHÔNG là tiến trình con (Thoát dytool tắt hết tiến trình con, việc đang dựng sẽ mất)."""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    subprocess.Popen(["cmd", "/c", "start", "", "/D", str(ROOT), str(w if w.is_file() else exe), "-m", "dytool.edit_app"], cwd=ROOT)


def _message(text: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x40)
    else:
        print(text)


def _env() -> None:
    os.chdir(ROOT)
    ff = ROOT / "tools" / "ffmpeg" / "bin"
    if ff.is_dir():
        os.environ["PATH"] = str(ff) + os.pathsep + os.environ.get("PATH", "")
    DATA.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(TMP, ignore_errors=True)               # file tạm sót lại từ lần tắt ngang
    if sys.stdout is None or "pythonw" in Path(sys.executable).name.lower():
        sys.stdout = sys.stderr = open(DATA / "edit.log", "w", encoding="utf-8", buffering=1)


def _icon() -> str | None:
    try:
        from PIL import Image
        ico = DATA / "icon.ico"
        if not ico.is_file():
            Image.open(ROOT / "dytool" / "web" / "static" / "icon.png").save(ico, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
        return str(ico)
    except Exception:       # noqa: BLE001 — thiếu icon vẫn mở được
        return None


_mutex = None


def _first() -> bool:
    """Khoá theo tên: bấm mở 2 lần liền nhau thì lần sau chỉ đưa cửa sổ của lần trước lên."""
    global _mutex
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k32.CreateMutexW(None, True, "Local\\dytool-edit")
    return not (_mutex and ctypes.get_last_error() == 183)     # ERROR_ALREADY_EXISTS


def main() -> None:
    if not _first():
        for _ in range(40):
            if running():
                show_running()
                return
            time.sleep(0.5)
        return
    dist = dist_dir()
    if not dist:
        _message("Chưa có phần giao diện của dytool Edit (thư mục tools\\edit).")
        return
    _env()
    import uvicorn
    import webview
    app = create_app(dist)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    else:
        _message(f"Cổng {PORT} đang bị phần mềm khác dùng nên chưa mở được dytool Edit.")
        return
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("dytool.edit")     # ô riêng trên thanh tác vụ
    webview.settings["ALLOW_DOWNLOADS"] = True            # xuất video = hộp Lưu thành của Windows
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    win = webview.create_window(TITLE, URL + "/", width=1480, height=900, min_size=(1100, 680), background_color="#101012", maximized=True)

    def show():
        win.restore()
        win.show()
    app.state.show = show
    webview.start(private_mode=False, storage_path=str(DATA / "webview"), icon=_icon())
    server.should_exit = True


if __name__ == "__main__":
    main()
