"""dytool Edit — trình edit video độc lập (docs/editor-plan.md).

Tiến trình + cửa sổ riêng: `python -m dytool.edit_app`. Giao diện = bản dựng của D:\\dytool-edit (OpenReel, MIT) phục vụ qua
máy chủ nhỏ ở cổng cố định (dự án nằm trong IndexedDB theo địa chỉ -> đổi cổng là mất dự án). KHÔNG import worker / store / dub…:
không kênh, không tài khoản, không mạng vẫn chạy.

Việc máy chủ làm thay trình duyệt: đổi video WebView2 không giải mã được (H.265 của điện thoại, HDR, ProRes…) sang H.264; nghe / dịch /
đọc giọng / lồng tiếng = gọi tiến trình `python -m dytool.edit_ai` (tuỳ chọn — không có file đó thì trình edit vẫn đủ phần dựng)."""
from __future__ import annotations

import hashlib
import json
import mimetypes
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

from . import edit_link, edit_tpl          # chỉ thư viện chuẩn

ROOT = Path(__file__).resolve().parent.parent
PORT = 8020
URL = f"http://127.0.0.1:{PORT}"
TITLE = "dytool Edit"
DATA = ROOT / "data" / "edit"
TMP = DATA / "tmp"
AI = DATA / "ai"                 # tiếng đã gửi lên (clips), câu đã đọc (lines), việc (jobs) — dọn sau 7 ngày
ID_RE = re.compile(r"[0-9a-f-]{8,40}")
RATES = {"24": 24.0, "25": 25.0, "30": 30.0, "50": 50.0, "60": 60.0, "120": 120.0, "24000/1001": 23.976, "30000/1001": 29.97, "60000/1001": 59.94}


def dist_dir() -> Path | None:
    """Bản dựng giao diện: gói kèm app (edit_web, installer/build.ps1) rồi tới thư mục mã nguồn cạnh dytool."""
    for p in (os.environ.get("DYTOOL_EDIT_DIST"), ROOT / "edit_web", ROOT.parent / "dytool-edit" / "apps" / "web" / "dist"):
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


# ---- nghe / dịch / đọc giọng (tiến trình dytool.edit_ai) ------------------------------------------------------------------

AI_OPS = {"listen", "translate", "speak", "dub", "again", "open"}
CLIP_RE = re.compile(r"[0-9a-f]{32}")
VOICE_RE = re.compile(r"[ps]:[A-Za-z0-9_-]{1,64}")
VOICE_ERR = {"missing": "Máy chưa có model giọng nói. Mở dytool › Giọng nói để tải (3,3 GB, 1 lần).",
             "crashed": "Máy chủ giọng nói bật lên rồi tắt ngang. Xem dytool › Giọng nói › Máy chủ."}


def ai_ready() -> bool:
    return (ROOT / "dytool" / "edit_ai.py").is_file() and bool(shutil.which("ffmpeg"))


def chat_ready() -> bool:
    """Có phần nối trợ lý AI sang CLI của dytool (edit_chat.py + ai.py)? Không có thì trang giữ cách nối AI gốc."""
    return (ROOT / "dytool" / "edit_chat.py").is_file() and (ROOT / "dytool" / "ai.py").is_file()


class Asking:
    """1 câu hỏi đang gửi cho AI CLI: nhớ tiến trình để tắt khi người dùng bấm Dừng / đóng trang."""
    live: dict[str, "Asking"] = {}

    def __init__(self, key: str):
        self.p, self.off = None, False
        self.live[key] = self

    def started(self, p) -> None:
        self.p = p
        if self.off:
            _kill_tree(p)

    def stop(self) -> None:
        self.off = True
        if self.p:
            _kill_tree(self.p)


def _python() -> str:
    exe = Path(sys.executable)
    py = exe.with_name("python.exe")        # pythonw không có stdout
    return str(py if py.is_file() else exe)


def _ai_cmd(*args: str, **kw) -> subprocess.Popen:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    return subprocess.Popen([_python(), "-m", "dytool.edit_ai", *args], cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", **kw)


def _kill_tree(p: subprocess.Popen) -> None:
    if p.poll() is None:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            p.kill()


class Keeper:
    """Tiến trình giữ máy chủ giọng nói sống giữa các việc (nạp model ~40 giây). Trình edit thoát -> stdin đóng -> nó tự thoát."""

    def __init__(self):
        self.p: subprocess.Popen | None = None
        self.lock = threading.Lock()

    def send(self, cmd: str) -> str:
        with self.lock:
            if self.p is None or self.p.poll() is not None:
                if cmd == "off":
                    return "stopped"
                self.p = _ai_cmd("keep", stdin=subprocess.PIPE)
            try:
                self.p.stdin.write(cmd + "\n")
                self.p.stdin.flush()
                return self.p.stdout.readline().strip()
            except OSError:
                return "crashed"

    def stop(self) -> None:
        p = self.p
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.wait(15)
            except (OSError, subprocess.TimeoutExpired):
                _kill_tree(p)


class AiJobs:
    """1 việc nặng / lần (nghe, tách giọng, đọc đều dùng card); việc sau xếp hàng."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.busy = threading.Lock()
        self.keeper = Keeper()

    def start(self, op: str, req: dict) -> str:
        jid = uuid.uuid4().hex
        work = AI / "jobs" / jid
        work.mkdir(parents=True)
        (work / "req.json").write_text(json.dumps(req, ensure_ascii=False), "utf-8")
        j = {"state": "waiting", "pct": 0, "msg": "Đang chờ việc trước…", "result": None, "error": None, "work": work, "p": None, "cancel": False, "op": op}
        self.jobs[jid] = j
        threading.Thread(target=self._run, args=(op, j), daemon=True).start()
        return jid

    def _run(self, op: str, j: dict) -> None:
        with self.busy:
            if j["cancel"]:
                j["state"] = "cancelled"
                return
            j.update(state="running", msg="Đang chuẩn bị…", p=_ai_cmd(op, str(j["work"])))
            p = j["p"]
            if j["cancel"]:
                _kill_tree(p)
            pinged = 0.0
            for ln in p.stdout:
                if not ln.startswith("@@"):
                    print(ln.rstrip(), flush=True)
                    continue
                try:
                    m = json.loads(ln[2:])
                except ValueError:
                    continue
                if "voice" in m:
                    r = self.keeper.send(m["voice"])
                    pinged = time.time() if m["voice"] == "on" else 0.0
                    if r in VOICE_ERR and m["voice"] == "on":
                        j["error"] = VOICE_ERR[r]
                        _kill_tree(p)
                    continue
                j.update(pct=m.get("pct", j["pct"]), msg=m.get("msg", j["msg"]))
                if pinged and time.time() - pinged > 60:     # việc dài: báo còn dùng, đừng tự tắt khi "rảnh"
                    self.keeper.send("on")
                    pinged = time.time()
            p.wait()
        if j["cancel"]:
            j["state"] = "cancelled"
            return
        try:
            res = json.loads((j["work"] / "result.json").read_text("utf-8"))
        except (OSError, ValueError):
            res = {"error": j["error"] or "Việc này dừng ngang, chưa xong. Thử lại."}
        if res.get("error"):
            j.update(state="failed", error=res["error"])
        else:
            j.update(state="done", pct=100, result=res)

    def cancel(self, jid: str) -> None:
        j = self.jobs.get(jid)
        if j and j["state"] in ("waiting", "running"):
            j["cancel"] = True
            if j["p"]:
                _kill_tree(j["p"])

    def close(self) -> None:
        for jid in list(self.jobs):
            self.cancel(jid)
        self.keeper.stop()


def ai_request(op: str, b: dict) -> dict:
    """Kiểm tra yêu cầu từ trang + đổi mã tiếng đã gửi lên thành đường dẫn. Sai -> ValueError."""
    def num(v, lo, hi):
        v = float(v)
        if not lo <= v <= hi:
            raise ValueError("số ngoài khoảng")
        return v

    def pack(x) -> str:
        """Gói video dytool gửi sang ("<mã>/<bản>") -> thư mục."""
        d = edit_link.pack_dir(*str(x).split("/"))
        if not (d / "pack.json").is_file():
            raise ValueError("gói video không còn")
        return str(d)

    def clip(c: dict) -> dict:
        if c.get("stems"):
            s = c["stems"]
            return {"id": str(c["id"])[:80], "start": num(c.get("start", 0), 0, 1e6), "duration": num(c.get("duration", 0), 0, 1e6),
                    "speed": num(c.get("speed") or 1, 0.01, 100), "stems": {"dir": pack(s["pack"]), "a": num(s["a"], 0, 1e6), "b": num(s["b"], 0.01, 1e6)}}
        if not CLIP_RE.fullmatch(str(c.get("audio"))) or not (AI / "clips" / c["audio"] / "in.wav").is_file():
            raise ValueError("chưa gửi tiếng lên")
        return {"id": str(c["id"])[:80], "file": str(AI / "clips" / c["audio"] / "in.wav"), "start": num(c.get("start", 0), 0, 1e6),
                "duration": num(c.get("duration", 0), 0, 1e6), "speed": num(c.get("speed") or 1, 0.01, 100)}
    words = lambda: {"pack": pack(b["pack"]) if b.get("pack") else "", "channel": int(num(b.get("channel") or 0, 0, 1e9))}      # noqa: E731
    lang = lambda k: x if re.fullmatch(r"[A-Za-z-]{0,10}", x := str(b.get(k) or "")) else ""     # noqa: E731
    pace = b.get("pace") if b.get("pace") in ("slow", "normal", "fast") else "normal"
    if op == "translate":
        texts = [str(t)[:2000] for t in b["texts"]][:3000]
        win = [num(w, 0, 3600) for w in b["windows"]] if b.get("windows") else None
        if win and len(win) != len(texts):
            raise ValueError("thiếu thời lượng")
        return {"texts": texts, "windows": win, "target": lang("target") or "vi", "source": lang("source"), "pace": pace, **words()}
    if op == "listen":
        return {"clips": [clip(c) for c in b["clips"]][:500], "lang": lang("lang"), "mode": "cues" if b.get("mode") == "cues" else "turns",
                "words": int(num(b.get("words") or 5, 1, 20))}
    if op == "open":
        return {"key": str(b["key"]), "sig": str(b["sig"]), "dir": str(edit_link.folder(str(b["key"]), str(b["sig"])))}
    if op == "again":
        pairs = lambda k: [[str(x)[:500] for x in p[:2]] for p in b.get(k) or []][:3]     # noqa: E731
        return {"hint": b["hint"] if b.get("hint") in ("natural", "short", "close", "funny", "other") else "natural", "original": str(b["original"])[:1000],
                "text": str(b.get("text") or "")[:1000], "window": num(b["window"], 0.1, 3600), "pace": pace, "before": pairs("before"), "after": pairs("after"), **words()}
    if not VOICE_RE.fullmatch(str(b.get("voice"))):
        raise ValueError("chưa chọn giọng")
    if op == "speak":
        return {"voice": b["voice"], "text": str(b["text"])[:20000], "pace": pace}
    def line(x: dict) -> dict:
        out = {"clip": str(x["clip"])[:80], "start": num(x["start"], 0, 1e6), "end": num(x["end"], 0, 1e6), "text": str(x["text"])[:1000]}
        if x.get("take"):
            out["take"] = {"dir": pack(x["take"]["pack"]), "i": int(num(x["take"]["i"], 0, 9999))}
        if VOICE_RE.fullmatch(str(x.get("voice"))):
            out["voice"] = x["voice"]
        if x.get("seed"):
            out["seed"] = int(num(x["seed"], 1, 99999))
        return out
    return {"voice": b["voice"], "pace": pace, "orig": b.get("orig") if b.get("orig") in ("under", "replace", "keep") else "under",
            "clips": [clip(c) for c in b["clips"]][:500],
            "lines": [line(x) for x in b["lines"]][:3000]}


def _clean_ai(days: float = 7) -> None:
    old = time.time() - days * 86400
    shutil.rmtree(AI / "jobs", ignore_errors=True)
    for d in (AI / "clips", AI / "lines"):
        for f in d.glob("*"):
            try:
                if f.stat().st_mtime < old:
                    shutil.rmtree(f) if f.is_dir() else f.unlink()
            except OSError:
                pass


# ---- máy chủ -----------------------------------------------------------------------------------------------------------

def create_app(dist: Path) -> FastAPI:
    from starlette.background import BackgroundTask
    from starlette.concurrency import run_in_threadpool
    from starlette.requests import ClientDisconnect

    app = FastAPI(title=TITLE, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.show = None
    app.state.hidden_done = None
    app.state.hidden = None                  # mở 1 cửa sổ ẩn ở địa chỉ này (main)
    jobs = Jobs()
    ai = app.state.ai = AiJobs()
    samples: dict[str, str] = {}             # mã giọng -> file nghe thử (chỉ phục vụ file trong danh sách này)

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
        return {"app": TITLE, "convert": bool(shutil.which("ffmpeg")), "ai": ai_ready(), "chat": chat_ready()}

    # ---- trợ lý AI = CLI đã đăng nhập trong dytool (không API key) ----

    @app.get("/host/llm")
    def llm_status():
        if not chat_ready():
            return JSONResponse({"error": "Máy này chưa có phần nối AI."}, 404)
        from . import ai as cli
        rows = cli.status()
        use = next((r for r in rows if r["active"] and r["installed"] and r["logged_in"]), None)
        return {"use": use["name"] if use else None,
                "clis": [{**{k: r[k] for k in ("key", "name", "by", "login_hint", "installed", "logged_in", "active")},
                          "job": {k: r["job"][k] for k in ("state", "msg")} if r["job"] else None} for r in rows]}

    @app.post("/host/llm/cli/{key}/{act}")
    def llm_cli(key: str, act: str):
        """Cài / mở cửa sổ đăng nhập / chọn dùng: chung với dytool (data/ai.json), người dùng tự đăng nhập trong cửa sổ của CLI."""
        from . import ai as cli
        do = {"install": cli.install, "login": cli.login, "use": cli.choose}.get(act)
        if not chat_ready() or not do or key not in cli.PROVIDERS:
            return JSONResponse({"error": "Không có mục này."}, 404)
        try:
            do(key)
        except (cli.AIError, OSError) as e:
            return JSONResponse({"error": str(e)}, 400)
        return {"ok": True}

    @app.post("/host/llm/stop/{key}")
    def llm_stop(key: str):
        if q := Asking.live.get(key):
            q.stop()
        return {"ok": True}

    @app.post("/host/llm/chat/completions")
    async def llm_chat(request: Request):
        """1 lượt của trợ lý. Bấm Dừng -> trang gọi /host/llm/stop/<X-Ask> để tắt CLI ngay, khỏi tốn lượt dùng
        (request.is_disconnected() sau middleware không báo khi trang ngắt — đã đo)."""
        if not chat_ready():
            return JSONResponse({"error": {"message": "Máy này chưa có phần nối AI."}})
        from . import ai as cli
        from . import edit_chat
        key = request.headers.get("x-ask") or uuid.uuid4().hex
        q = Asking(key)
        try:
            return await run_in_threadpool(edit_chat.complete, await request.json(), q.started, lambda: q.off)
        except cli.AIError as e:
            return PlainTextResponse("", 499) if q.off else JSONResponse({"error": {"message": str(e)}})
        except (KeyError, TypeError, ValueError) as e:
            return JSONResponse({"error": {"message": f"Yêu cầu gửi cho AI không hợp lệ: {e}"}})
        except ClientDisconnect:
            return PlainTextResponse("", 499)
        finally:
            Asking.live.pop(key, None)

    @app.post("/host/show")
    def show():
        if not app.state.show:
            return JSONResponse({"error": "Đang đóng."}, 503)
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

    @app.post("/host/audio")
    async def put_audio(request: Request):
        """Nhận tiếng 1 đoạn (WAV) -> mã = mã băm nội dung, gửi lại cùng đoạn thì dùng lại phần đã tách giọng."""
        (AI / "clips").mkdir(parents=True, exist_ok=True)
        tmp, h = AI / "clips" / f"{uuid.uuid4().hex}.part", hashlib.sha256()
        try:
            if int(request.headers.get("content-length") or 0) * 4 > shutil.disk_usage(AI).free:
                return JSONResponse({"error": "Ổ đĩa không đủ chỗ trống."}, 507)
            with open(tmp, "wb") as f:
                async for chunk in request.stream():
                    h.update(chunk)
                    await run_in_threadpool(f.write, chunk)
            d = AI / "clips" / h.hexdigest()[:32]
            d.mkdir(exist_ok=True)
            os.utime(d)
            if not (d / "in.wav").is_file():
                os.replace(tmp, d / "in.wav")
            return {"id": d.name}
        except ClientDisconnect:
            return PlainTextResponse("", 499)
        finally:
            tmp.unlink(missing_ok=True)

    @app.post("/host/ai/{op}")
    async def ai_start(op: str, request: Request):
        if op not in AI_OPS or not ai_ready():
            return JSONResponse({"error": "Máy này chưa có phần nghe và đọc giọng."}, 404)
        try:
            req = ai_request(op, await request.json())
        except (ValueError, KeyError, TypeError) as e:
            return JSONResponse({"error": f"Yêu cầu không hợp lệ: {e}"}, 400)
        return {"id": ai.start(op, req)}

    @app.get("/host/ai/{jid}")
    def ai_state(jid: str):
        j = ai.jobs.get(jid)
        if not j:
            return JSONResponse({"error": "Không còn việc này."}, 404)
        return {k: j[k] for k in ("state", "pct", "msg", "error", "result")}

    @app.post("/host/ai/{jid}/cancel")
    def ai_cancel(jid: str):
        ai.cancel(jid)
        return {"ok": True}

    @app.get("/host/ai/{jid}/{name}")
    def ai_file(jid: str, name: str):
        j = ai.jobs.get(jid)
        if not j or name not in ((j["result"] or {}).get("files") or []):
            return PlainTextResponse("Không có file này.", 404)
        return FileResponse(j["work"] / name, media_type="audio/wav")

    # ---- video dytool gửi sang / gửi về (edit_link.py) ----

    def link_dir(key: str, sig: str) -> Path | None:
        try:
            d = edit_link.folder(key, sig)
        except ValueError:
            return None
        return d if d.is_dir() else None

    @app.get("/host/channels")
    def channels():
        """Kênh đang có ở dytool (để gửi video tự dựng vào). Giọng của kênh: /host/voices đổi tên -> mã."""
        c = edit_link.channels() or {"channels": []}
        return {"channels": [{**{k: v for k, v in x.items() if k != "logo"}, "logo": bool(x.get("logo"))} for x in c["channels"]]}

    @app.get("/host/channels/{pid}/logo")
    def channel_logo(pid: int):
        f = next((x.get("logo") for x in (edit_link.channels() or {"channels": []})["channels"] if x["id"] == pid), "")
        return FileResponse(f) if f and Path(f).is_file() and Path(f).suffix == ".png" else PlainTextResponse("Kênh chưa có ảnh.", 404)

    @app.post("/host/link/new")
    async def link_new(request: Request):
        """Dự án tự dựng -> video mới của 1 kênh. Chưa đụng gì tới dytool cho tới khi gửi (out + done)."""
        b = await request.json()
        try:
            a = edit_link.new_video(int(b["channel"]), " ".join(str(b.get("title") or "").split())[:100] or "Video tự dựng")
        except (ValueError, KeyError, TypeError) as e:
            return JSONResponse({"error": str(e) if isinstance(e, ValueError) else "Chưa chọn kênh."}, 400)
        return {"ask": {k: a[k] for k in ("key", "sig", "title", "locked")}}

    @app.post("/host/link/next")
    def link_next():
        """Trang hỏi đều: dytool vừa bấm mở video nào?"""
        a = edit_link.take_pending()
        return {"ask": {k: a.get(k) for k in ("key", "sig", "title", "locked", "tpl")} if a else None}

    @app.get("/host/link/{key}/{sig}/ask")
    def link_ask(key: str, sig: str):
        """Trang chạy ngầm (edit_render.py) hỏi đúng 1 video, không đụng tới lời mời của người dùng."""
        a = edit_link.read_ask(key, sig) if link_dir(key, sig) else None
        return {"ask": {k: a.get(k) for k in ("key", "sig", "title", "locked", "tpl")} if a else None}

    # ---- dự án trong bản sao lưu của dytool (edit_store.py) ----

    @app.post("/host/dump")
    async def dump_start():
        if not app.state.hidden:
            return JSONResponse({"error": "Không mở được cửa sổ ẩn."}, 503)
        await run_in_threadpool(app.state.hidden, URL + "/?dump=1")
        return {"ok": True}

    @app.get("/host/dump/limits")
    def dump_limits():
        from . import edit_store
        return {"file": edit_store.MAX_FILE, "all": edit_store.MAX_ALL}

    @app.post("/host/dump/done")
    async def dump_done(request: Request):
        from . import edit_store
        b = await request.json()
        if not edit_store.DUMP.is_dir():
            return JSONResponse({"error": "Không có ai chờ."}, 404)
        edit_store.finish(b)
        if app.state.hidden_done:
            app.state.hidden_done()
        return {"ok": True}

    @app.put("/host/dump/{name}")
    async def dump_put(name: str, request: Request):
        from . import edit_store
        if not edit_store.NAME_RE.fullmatch(name) or not edit_store.DUMP.is_dir():
            return JSONResponse({"error": "Không ghi được file này."}, 400)
        try:
            with open(edit_store.DUMP / name, "wb") as o:
                async for part in request.stream():
                    await run_in_threadpool(o.write, part)
        except OSError as e:
            return JSONResponse({"error": f"Không ghi được: {e}"}, 507)
        return {"ok": True}

    @app.get("/host/restore")
    def restore_waiting():
        from . import edit_store
        return {"waiting": edit_store.waiting()}

    @app.post("/host/restore/done")
    def restore_done(ok: int = 1):
        from . import edit_store
        edit_store.restored(bool(ok))
        return {"ok": True}

    @app.get("/host/restore/{name}")
    def restore_file(name: str):
        from . import edit_store
        f = edit_store.RESTORE / name
        if not edit_store.NAME_RE.fullmatch(name) or not f.is_file():
            return PlainTextResponse("Không có file này.", 404)
        return FileResponse(f, media_type="application/octet-stream")

    # ---- mẫu của người dùng (edit_tpl.py) ----

    def tpl_call(fn):
        try:
            return fn()
        except ValueError as e:
            return JSONResponse({"error": str(e)}, 400)
        except OSError as e:
            return JSONResponse({"error": f"Không ghi được mẫu: {e}"}, 507)

    @app.get("/host/templates")
    def tpl_list():
        chans = (edit_link.channels() or {"channels": []})["channels"]
        return {"templates": [{**t, "channels": [c["id"] for c in chans if c.get("edit_tpl") == t["id"]]} for t in edit_tpl.every()]}

    @app.post("/host/templates/draft")
    def tpl_draft():
        return tpl_call(lambda: {"draft": edit_tpl.draft()})

    @app.get("/host/templates/{tid}")
    def tpl_read(tid: str):
        t = tpl_call(lambda: edit_tpl.read(tid))
        return t or JSONResponse({"error": "Không còn mẫu này."}, 404)

    @app.post("/host/templates/{tid}")
    async def tpl_save(tid: str, request: Request):
        b = await request.json()
        return await run_in_threadpool(tpl_call, lambda: edit_tpl.save(tid, str(b.get("name") or ""), b["data"] if isinstance(b.get("data"), dict) else {}, str(b.get("replace") or "")))

    @app.delete("/host/templates/{tid}")
    def tpl_remove(tid: str):
        def go():
            for c in (edit_link.channels() or {"channels": []})["channels"]:
                if c.get("edit_tpl") == tid:
                    tell_dytool(tid, c["id"], False)
            edit_tpl.remove(tid)
            return {"ok": True}
        return tpl_call(go)

    @app.get("/host/templates/{tid}/{name}")
    def tpl_file(tid: str, name: str):
        t = tpl_call(lambda: edit_tpl.read(tid))
        f = edit_tpl.folder(tid) / name if isinstance(t, dict) and edit_tpl.FILE_RE.fullmatch(name) else None
        if not f or not f.is_file():
            return PlainTextResponse("Không có file này.", 404)
        kind = {"video": "video/mp4", "audio": "audio/mpeg", "image": "image/png"}
        media = t["data"]["media"]
        i = int(name[1:]) if name[0] == "m" else -1
        guess = mimetypes.guess_type(str(media[i].get("name") or ""))[0] or kind.get(media[i].get("type"), "") if 0 <= i < len(media) else "image/jpeg"
        return FileResponse(f, media_type=guess or "application/octet-stream", headers={"Cache-Control": "no-cache"})

    @app.put("/host/templates/{tid}/{name}")
    async def tpl_put(tid: str, name: str, request: Request):
        try:
            d = edit_tpl.folder(tid)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, 400)
        if not edit_tpl.FILE_RE.fullmatch(name) or not d.is_dir() or (d / "tpl.json").is_file():
            return JSONResponse({"error": "Không ghi được file này vào mẫu."}, 400)
        size = 0
        try:
            with open(d / name, "wb") as o:
                async for part in request.stream():
                    size += len(part)
                    if size > edit_tpl.MAX_MB * 1024 * 1024:
                        break
                    await run_in_threadpool(o.write, part)
        except OSError as e:
            return JSONResponse({"error": f"Không ghi được mẫu: {e}"}, 507)
        if size > edit_tpl.MAX_MB * 1024 * 1024:
            (d / name).unlink(missing_ok=True)
            return JSONResponse({"error": f"Mẫu có file lớn hơn {edit_tpl.MAX_MB} MB. Cắt ngắn file đó rồi lưu lại."}, 413)
        return {"ok": True}

    def tell_dytool(tid: str, channel: int, on: bool) -> None:
        import httpx
        back = str((edit_link.channels() or {}).get("back") or "")
        off = ValueError("dytool đang tắt. Mở dytool rồi gán lại.")
        if urlsplit(back).hostname not in ("127.0.0.1", "localhost"):
            raise off
        try:
            r = httpx.post(back + "/edit/template", json={"channel": channel, "tpl": tid, "on": on}, timeout=httpx.Timeout(15, connect=1))
        except httpx.HTTPError:
            raise off from None
        if r.status_code != 200:
            raise ValueError(r.text[:200] if r.status_code == 400 else "dytool chưa gán được mẫu. Thử lại.")

    @app.post("/host/templates/{tid}/channel")
    async def tpl_channel(tid: str, request: Request):
        b = await request.json()

        def go():
            if not edit_tpl.read(tid):
                raise ValueError("Không còn mẫu này.")
            tell_dytool(tid, int(b["channel"]), bool(b.get("on")))
            return {"ok": True}
        return await run_in_threadpool(tpl_call, go)

    @app.get("/host/link/{key}/{sig}/f/{name}")
    def link_file(key: str, sig: str, name: str):
        d = link_dir(key, sig)
        if not d or not edit_link.FILE_RE.fullmatch(name) or not (d / "pack" / name).is_file():
            return PlainTextResponse("Không có file này.", 404)
        return FileResponse(d / "pack" / name)

    @app.put("/host/link/{key}/{sig}/out")
    async def link_out(key: str, sig: str, pos: int, request: Request):
        """Ghi video đang xuất vào đúng chỗ (bộ ghép mp4 có lúc quay lại sửa đầu file). pos = -1: bắt đầu file mới."""
        d = link_dir(key, sig)
        if not d:
            return JSONResponse({"error": "Không còn video này ở dytool."}, 404)
        body = await request.body()

        def write():
            f = d / "out.part"
            if pos < 0:
                (d / "out.json").unlink(missing_ok=True)
                f.write_bytes(b"")
                return
            with open(f, "r+b") as o:
                o.seek(pos)
                o.write(body)
        try:
            await run_in_threadpool(write)
        except OSError as e:
            return JSONResponse({"error": f"Không ghi được video: {e}"}, 507)
        return {"ok": True}

    @app.post("/host/link/{key}/{sig}/touch")
    def link_touch(key: str, sig: str):
        """Người dùng đã sửa dự án này (nhãn "Đang sửa" ở dytool)."""
        if link_dir(key, sig):
            edit_link.touch(key, sig)
        return {"ok": True}

    @app.get("/host/link/{key}/{sig}/state")
    def link_state(key: str, sig: str):
        s = edit_link.said(key, sig) if link_dir(key, sig) else {"ok": False, "msg": "Không còn video này."}
        return {"state": "waiting", "msg": ""} if not s else {"state": "in" if s["ok"] else "failed", "msg": s["msg"]}

    @app.post("/host/link/{key}/{sig}/show")
    def link_show(key: str, sig: str):
        """Mở đúng video này ở dytool. dytool đang tắt thì bật lên."""
        import httpx
        ask = edit_link.read_ask(key, sig) if link_dir(key, sig) else None
        back = str((ask or {}).get("back") or "")
        if urlsplit(back).hostname not in ("127.0.0.1", "localhost"):
            return JSONResponse({"error": "Không còn video này ở dytool."}, 404)
        if sys.platform == "win32":                     # cửa sổ đang dùng nhường quyền hiện lên trước cho dytool
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        try:
            r = httpx.post(back + "/edit/show", json={"key": key, "sig": sig}, timeout=httpx.Timeout(15, connect=1))
        except httpx.HTTPError:
            if Path(ask["data"]) != ROOT / "data":
                return JSONResponse({"error": "dytool đang tắt. Mở dytool lên rồi bấm lại."}, 409)
            launch("dytool.desktop")
            return {"msg": "Đang mở dytool. Video nằm ở Chờ duyệt."}
        if r.status_code != 200:
            return JSONResponse({"error": r.text if r.status_code == 400 else "dytool chưa mở được video này. Thử lại."}, 409)
        if r.json().get("url"):
            import webbrowser
            webbrowser.open(back + r.json()["url"])
        return {"msg": ""}

    @app.post("/host/link/{key}/{sig}/done")
    def link_done(key: str, sig: str, force: int = 0, auto: int = 0):
        """Xuất xong -> báo dytool nhận. dytool đang tắt: để đó, mở dytool lên là nhận. force: vẫn thay dù dytool có bản mới hơn."""
        import httpx
        d = link_dir(key, sig)
        ask = edit_link.read_ask(key, sig) if d else None
        if not ask or not (d / ("out.mp4" if force else "out.part")).is_file():
            return JSONResponse({"error": "Không thấy video vừa xuất."}, 404)
        if not force:
            try:
                probe(d / "out.part")
            except ConvertError:
                return JSONResponse({"error": "Video vừa xuất bị lỗi. Thử gửi lại."}, 422)
            os.replace(d / "out.part", d / "out.mp4")
        if auto:                                        # dytool tự mở trang này và tự lấy video
            return {"state": "sent", "msg": "xong"}
        (d / "said.json").unlink(missing_ok=True)
        (d / "out.json").write_text(json.dumps({"at": time.time()}), "utf-8")
        back = str(ask.get("back") or "")
        if urlsplit(back).hostname in ("127.0.0.1", "localhost"):
            try:
                r = httpx.post(back + "/edit/return", json={"key": key, "sig": sig, "force": bool(force)}, timeout=httpx.Timeout(20, connect=2))
                if r.status_code == 200:
                    return {"state": "sent", "msg": r.json()["msg"]}
                if r.status_code == 409:                # dytool có bản mới hơn: giữ file vừa xuất, trang hỏi người dùng
                    (d / "out.json").unlink(missing_ok=True)
                    return JSONResponse({"error": r.text, "newer": True}, 409)
                if r.status_code == 400:
                    edit_link.drop(key, sig)
                    return JSONResponse({"error": r.text}, 409)
            except (httpx.HTTPError, ValueError, KeyError):
                pass
        return {"state": "waiting", "msg": "dytool đang tắt. Mở dytool lên, video sẽ tự về Chờ duyệt."}

    @app.get("/host/voices")
    def ai_voices():
        if not ai_ready():
            return JSONResponse({"error": "Máy này chưa có phần đọc giọng."}, 404)
        work = AI / "jobs" / uuid.uuid4().hex
        work.mkdir(parents=True)
        (work / "req.json").write_text("{}", "utf-8")
        try:
            p = _ai_cmd("voices", str(work))
            p.communicate(timeout=60)
            res = json.loads((work / "result.json").read_text("utf-8"))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            res = {"error": "Không đọc được danh sách giọng."}
        shutil.rmtree(work, ignore_errors=True)
        if res.get("error"):
            return JSONResponse({"error": res["error"]}, 500)
        samples.clear()
        samples.update({v["key"]: v["sample"] for v in res["voices"] if v["sample"]})
        return {"voices": [{**v, "sample": bool(v["sample"])} for v in res["voices"]]}

    @app.get("/host/voices/{key}")
    def ai_sample(key: str):
        f = samples.get(key)
        return FileResponse(f) if f and Path(f).is_file() else PlainTextResponse("Không có file nghe thử.", 404)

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


def launch(module: str = "dytool.edit_app", *args: str) -> None:
    """Mở từ dytool: qua `cmd /c start` để KHÔNG là tiến trình con (Thoát dytool tắt hết tiến trình con, việc đang dựng sẽ mất)."""
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    subprocess.Popen(["cmd", "/c", "start", "", "/D", str(ROOT), str(w if w.is_file() else exe), "-m", module, *args], cwd=ROOT)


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
    _clean_ai()
    edit_link.clean()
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
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    _mutex = k32.CreateMutexW(None, True, "Local\\dytool-edit")
    if _mutex and ctypes.get_last_error() == 183:              # ERROR_ALREADY_EXISTS: nhả ra, không thì lần hỏi sau luôn thấy "đang có"
        k32.CloseHandle(_mutex)
        _mutex = None
        return False
    return True


def main() -> None:
    dump = "--dump" in sys.argv[1:]                       # dytool gọi lúc sao lưu: chỉ có cửa sổ ẩn, xong tự tắt
    for _ in range(60):                                  # tiến trình trước đang lên hoặc đang tắt dở: chờ rồi nhờ nó / thay nó
        if _first():
            break
        if running():
            import httpx
            try:
                if httpx.post(URL + ("/host/dump" if dump else "/host/show"), timeout=10).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
        time.sleep(0.5)
    else:
        return
    dist = dist_dir()
    if not dist:
        if dump:
            return
        _message("Chưa có phần giao diện của dytool Edit (thư mục edit_web).")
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
    wins: dict = {"main": None, "hidden": None}

    def hidden(url: str) -> None:
        if not wins["hidden"]:
            wins["hidden"] = webview.create_window(TITLE, url, hidden=True)

    def hidden_done() -> None:
        w, wins["hidden"] = wins["hidden"], None
        if not wins["main"]:
            app.state.show = app.state.hidden = None     # sắp hết cửa sổ: ai hỏi thì tự mở tiến trình mới
        if w:
            threading.Timer(0.5, w.destroy).start()      # trả lời trang đó trước rồi mới đóng

    def show():
        win = wins["main"]
        if win:
            win.restore()
            win.show()
            return
        # chỉ đang có cửa sổ ẩn (sao lưu): người dùng mở Edit thì tạo cửa sổ thật
        win = wins["main"] = webview.create_window(TITLE, URL + "/", width=1480, height=900, min_size=(1100, 680), background_color="#101012", maximized=True)
        win.events.closed += closed

    def closed():                                        # đóng cửa sổ chính giữa lúc sao lưu: cửa sổ ẩn làm nốt rồi tiến trình tự hết
        wins["main"] = None
        if not wins["hidden"]:
            app.state.show = app.state.hidden = None
    app.state.show, app.state.hidden, app.state.hidden_done = show, hidden, hidden_done
    if dump:
        hidden(URL + "/?dump=1")
        late = threading.Timer(900, hidden_done)
        late.daemon = True
        late.start()                                     # trang hỏng giữa chừng: không để tiến trình ẩn nằm mãi
    else:
        show()
    webview.start(private_mode=False, storage_path=str(DATA / "webview"), icon=_icon())
    for q in list(Asking.live.values()):
        q.stop()
    app.state.ai.close()                                 # việc đang chạy + máy chủ giọng nói do trình edit bật
    server.should_exit = True


if __name__ == "__main__":
    main()
