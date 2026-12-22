"""API giọng nói cho app khác (người dùng 2026-12-22: "phần giọng nói hỗ trợ API"; thiết kế bàn với Codex).

Máy chủ uvicorn riêng trong tiến trình app (cổng 3920), kiểu OpenAI nên app dùng OpenAI SDK chỉ cần đổi base_url + khoá:
  GET  /v1/models · /v1/models/<id>
  GET  /v1/voices (= /v1/audio/voices)      giọng đã lưu
  POST /v1/audio/speech                     đọc văn bản: mp3 / opus / aac / flac / wav / pcm
  POST /v1/audio/transcriptions             nghe ra chữ: json / text / srt / vtt / verbose_json
  POST /v1/audio/speech/jobs · /v1/audio/transcriptions/jobs     giao việc, trả mã ngay (voice_api_jobs.py)
  GET  /v1/jobs · /v1/jobs/<mã> · /v1/jobs/<mã>/audio · /transcript;  POST …/cancel · /retry;  DELETE /v1/jobs/<mã>
  POST /v1/audio/batch/jobs · voice-conversion/jobs · isolation/jobs       hàng loạt, đổi giọng, tách nhạc (voice_api_more.py)
  GET  /v1/jobs/<mã>/files/<tên>            từng file của việc có nhiều file
  POST /v1/video/dubbing/jobs               lồng tiếng video Trung -> Việt bằng luồng edit của app
  /elevenlabs/v1/…                          nói kiểu ElevenLabs (voice_api_eleven.py)
  POST /mcp                                 công cụ cho Claude Code, Codex… (voice_api_mcp.py), cùng khoá
  GET  /v1/openapi.json                     tài liệu (voice_api_docs.py)
Việc nền nhận `webhook_url` (voice_api_hook.py). Mỗi khoá có quyền riêng (SCOPES), kiểm ở Door theo đường dẫn.
"timestamps": true = kèm mốc từng từ + phụ đề (voice_align.py).
KHÔNG đặt trong voice_server.py (3910): máy chủ đó tự tắt khi rảnh, còn API phải luôn trả lời và tự bật nó khi cần.

- Khoá Bearer bắt buộc kể cả từ máy này; chỉ lưu SHA-256 (khoá ngẫu nhiên 256 bit), hiện đủ đúng 1 lần lúc tạo.
- Mặc định 127.0.0.1; mở mạng nhà thì chỉ nhận IP mạng riêng (remote.private_ip). Không CORS: trang web trong trình duyệt không gọi được.
- 1 việc / lần (1 card đồ hoạ), chờ tối đa MAX_WAIT, đầy thì 429. Văn bản dài chia đoạn, mỗi đoạn xin card riêng (gpu.hold) nên
  edit / trang Giọng nói chen được vào giữa; app gọi ngắt kết nối thì thôi trước đoạn kế. Yêu cầu chờ kết quả ngay chen vào giữa 2 đoạn
  của việc nền (tối đa BREATHE lần liền), không phải đợi hết bài dài.
- Nhật ký không ghi nội dung đọc. Việc đang chạy báo qua `tasks()` -> web/activity.py (thanh dưới đáy)."""
from __future__ import annotations

import asyncio
import base64
import collections
import hashlib
import hmac
import io
import json
import os
import random
import re
import secrets
import socket
import subprocess
import shutil
import tempfile
import threading
import time
import wave
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from .remote import lan_ips, private_ip
from .voice_api_hook import Hooks, new_secret
from .voice_api_jobs import ACTIVE, KEEP_S, Box, Clash, Full, write_json
from .voice_api_more import MAX_VIDEO, More

DEFAULT_PORT = 3920
MAX_CHARS = 4096                # như OpenAI
MAX_WAIT = 5                    # số yêu cầu chờ (chưa kể việc đang làm)
MAX_LONG = 100_000              # ký tự / việc nền (~2 giờ tiếng)
MAX_JSON, MAX_JSON_LONG = 256 * 1024, 1024 * 1024
MAX_AUDIO = 25 * 1024 * 1024    # như OpenAI
MAX_AUDIO_LONG = 200 * 1024 * 1024
BREATHE = 3                     # giữa 2 đoạn của việc nền: làm tối đa mấy yêu cầu đang chờ kết quả ngay
LOCAL = {"id": "", "name": "Ô thử"}         # trang API thử giọng: không cần khoá, chạy cả khi API tắt
MAX_AUDIO_S = 2 * 3600
CHUNK = 300                     # ký tự / đoạn (~20 giây tiếng): giữa 2 đoạn nhả card đồ hoạ
GAP_S, PARA_S = 0.15, 0.4       # lặng thêm giữa 2 đoạn / 2 đoạn văn (model tự để ~0,3 s cuối câu)
LOG_MAX = 200
SR = 24000
TTS_MODELS = ("omnivoice", "tts-1", "tts-1-hd", "gpt-4o-mini-tts")
STT_MODELS = ("whisper-1", "whisper-small", "gpt-4o-transcribe", "gpt-4o-mini-transcribe")
# tên giọng cố định của OpenAI: nhiều app chỉ cho chọn trong danh sách này -> đọc bằng Giọng mặc định
OPENAI_VOICES = frozenset(("default", "alloy", "ash", "ballad", "cedar", "coral", "echo", "fable", "marin", "nova", "onyx", "sage",
                           "shimmer", "verse"))
HOSTS = ("localhost", "host.docker.internal")       # n8n / app chạy trong Docker gọi về máy này
FORMATS = {
    "mp3": ("audio/mpeg", ["-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3"]),
    "opus": ("audio/ogg", ["-c:a", "libopus", "-b:a", "64k", "-ar", "48000", "-f", "ogg"]),
    "aac": ("audio/aac", ["-c:a", "aac", "-b:a", "128k", "-f", "adts"]),
    "flac": ("audio/flac", ["-c:a", "flac", "-ar", str(SR), "-f", "flac"]),
    "wav": ("audio/wav", ["-c:a", "pcm_s16le", "-ar", str(SR), "-f", "wav"]),
    "pcm": ("audio/pcm", ["-c:a", "pcm_s16le", "-ar", str(SR), "-f", "s16le"]),
}
MIMES = {**{k: v[0] for k, v in FORMATS.items()}, "zip": "application/zip", "srt": "application/x-subrip", "json": "application/json", "mp4": "video/mp4",
         "m4a": "audio/mp4"}
# quyền của khoá; khoá không có trường `scopes` (tạo trước đợt 3) = đủ quyền
SCOPES = {"speech": "Đọc", "listen": "Nghe ra chữ", "convert": "Đổi, tách giọng", "dub": "Lồng tiếng video"}
STT_FORMATS = ("json", "text", "srt", "vtt", "verbose_json")
SPEECH_KEYS = {"input", "model", "voice", "response_format", "speed", "instructions", "stream_format", "seed", "language", "pace", "timestamps"}


class Err(Exception):
    """Lỗi trả cho app gọi, đúng dạng {"error": {...}} của OpenAI."""

    def __init__(self, status: int, message: str, code: str = "", param: str | None = None):
        super().__init__(message)
        self.status, self.message, self.code, self.param = status, message, code or None, param

    def response(self) -> JSONResponse:
        kind = {401: "authentication_error", 403: "permission_error", 429: "rate_limit_error"}.get(
            self.status, "server_error" if self.status >= 500 else "invalid_request_error")
        return JSONResponse({"error": {"message": self.message, "type": kind, "param": self.param, "code": self.code}}, self.status,
                            headers={"retry-after": "20"} if self.status == 429 else None)


class Gone(Exception):
    """App gọi đã ngắt kết nối / việc bị huỷ."""


# ---------------------------------------------------------------- văn bản -> đoạn đọc

_MARK = re.compile(r"\[\[[^\]\n]{1,120}\]\]|\[[^\]\n]{1,40}\]")      # [[từ|cách đọc]], [pause 500ms], [laughter]


def _cut(s: str, limit: int) -> list[str]:
    """1 câu quá dài -> cắt sau dấu phẩy / chấm phẩy, không có thì ở khoảng trắng."""
    out = []
    while len(s) > limit:
        head = s[:limit]
        at = max(head.rfind(c) for c in (", ", "; ", ": ")) + 1
        if at < limit // 3:
            at = head.rfind(" ")
        if at <= 0:
            at = limit
        out.append(s[:at].strip())
        s = s[at:].strip()
    return out + [s] if s else out


def split_text(text: str, limit: int = CHUNK) -> list[tuple[str, float]]:
    """-> [(đoạn, giây lặng sau đoạn)]. Chữ số để nguyên: viết thành chữ thì model nuốt "nghìn",
    "phẩy" (voice_server.read_terms). Ký hiệu trong ngoặc vuông giữ nguyên, không bị cắt."""
    keep: list[str] = []

    def mask(m):
        keep.append(m.group(0))
        return chr(0xF0000 + len(keep) - 1)         # vùng riêng của Unicode, 65.536 ô > MAX_LONG / 3
    text = _MARK.sub(mask, re.sub("[\U000f0000-\U000fffff]", "", text))
    back = lambda s: re.sub("[\U000f0000-\U000fffff]", lambda m: keep[ord(m.group(0)) - 0xF0000], s)
    out: list[tuple[str, float]] = []
    for para in re.split(r"\s*\n\s*", text.strip()):
        cur = ""
        for sent in re.split(r"(?<=[.!?…。！？])\s+", para):
            for piece in _cut(sent.strip(), limit):
                if cur and len(back(cur)) + 1 + len(back(piece)) > limit:
                    out.append((cur, GAP_S))
                    cur = piece
                else:
                    cur = f"{cur} {piece}".strip()
        if cur:
            out.append((cur, PARA_S))
    # đoạn không có chữ nào (chỉ dấu câu / chỗ nghỉ): nhập với đoạn cạnh nó, không gửi riêng cho model
    done: list[tuple[str, float]] = []
    for t, gap in out:
        if done and not (re.search(r"\w", t) and re.search(r"\w", done[-1][0])):
            done[-1] = (f"{done[-1][0]} {t}", gap)
        else:
            done.append((t, gap))
    return [(back(t), gap if i < len(done) - 1 else 0.0) for i, (t, gap) in enumerate(done)]


def wav_pcm(data: bytes) -> bytes:
    with wave.open(io.BytesIO(data)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
            raise ValueError("định dạng tiếng lạ")
        return w.readframes(w.getnframes())


def encode(pcm: bytes | Path, fmt: str | list, effect: str = "broadcast", tempo: float = 1.0, dst: Path | None = None) -> bytes:
    """PCM 16 bit 24 kHz mono -> định dạng xin. Lỗi thì ném, không bao giờ trả WAV dán nhãn mp3. Ghi ra file (không qua ống): đầu file
    wav / flac cần quay lại ghi độ dài. pcm là Path + có dst: bài dài, không nạp vào RAM (trả b"")."""
    from .voice_server import EFFECTS
    af = ",".join(x for x in (EFFECTS.get(effect) or "", f"atempo={tempo:.4f}" if abs(tempo - 1) > 0.001 else "") if x)
    with tempfile.TemporaryDirectory() as d:
        out = dst or Path(d) / "out"
        big = isinstance(pcm, Path)
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(pcm) if big else "pipe:0",
                            *(["-af", af] if af else []), "-ac", "1", *(FORMATS[fmt][1] if isinstance(fmt, str) else fmt), str(out)],
                           **({"stdin": subprocess.DEVNULL} if big else {"input": pcm}), capture_output=True, timeout=1800)
        if r.returncode or not out.is_file() or not out.stat().st_size:
            raise RuntimeError(f"FFmpeg: {r.stderr.decode('utf-8', 'replace')[-300:]}")
        return b"" if dst else out.read_bytes()


def plain(chunks) -> str:
    """Chữ của bài đọc, bỏ [pause …], [[từ|cách đọc]] còn "từ"."""
    text = " ".join(t for t, _ in chunks)
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]\n]{1,40}\]", " ", re.sub(r"\[\[([^\]|\n]*)(?:\|[^\]\n]*)?\]\]", r"\1", text))).strip()


# ---------------------------------------------------------------- máy chủ

KIND = {"speech": "Đọc", "transcription": "Nghe ra chữ", "batch": "Đọc hàng loạt", "conversion": "Đổi giọng", "isolation": "Tách giọng",
        "dubbing": "Lồng tiếng video"}
NEED = {"speech": "speech", "batch": "speech", "transcription": "listen", "conversion": "convert", "isolation": "convert", "dubbing": "dub"}


def scope_of(path: str) -> str | None:
    """Đường dẫn cần quyền gì. Danh sách giọng, xem / tải việc của chính khoá đó: khoá nào cũng được. /mcp kiểm theo từng công cụ."""
    for p, s in (("/v1/audio/speech", "speech"), ("/v1/audio/batch", "speech"), ("/v1/audio/transcriptions", "listen"), ("/v1/audio/voice-conversion", "convert"),
                 ("/v1/audio/isolation", "convert"), ("/v1/video/dubbing", "dub"), ("/elevenlabs/v1/text-to-speech", "speech"),
                 ("/elevenlabs/v1/speech-to-text", "listen")):
        if path.startswith(p):
            return s
    return None


def denied(key: dict, scope: str | None) -> Err | None:
    if scope is None or scope in key.get("scopes", SCOPES):
        return None
    return Err(403, f"Khoá này không có quyền '{SCOPES[scope]}': bật ở dytool › Giọng nói › API › Kết nối", "missing_permission")



class Job:
    def __init__(self, key: dict, what: str, fn):
        self.id, self.key, self.what, self.fn = secrets.token_hex(6), key, what, fn
        self.at, self.started, self.detail = time.time(), 0.0, ""
        self.done, self.total = 0, 0
        self.cancel, self.finished = threading.Event(), threading.Event()
        self.rec: dict | None = None    # việc nền (voice_api_jobs)
        self.pause = False              # API tắt giữa chừng: việc nền về hàng chờ, không phải huỷ
        self.why = ""                   # lý do huỷ (bấm Huỷ / thu hồi khoá / tắt API)
        self.result, self.error = None, None

    def check(self) -> None:
        if self.cancel.is_set():
            raise Gone()

    def stop(self, why: str) -> None:
        self.why = self.why or why
        self.cancel.set()


class VoiceApi(More):
    def __init__(self, cfg: dict, data: Path):
        self.cfg = cfg
        self.file, self.log_file = data / "voice_api.json", data / "voice_api_log.json"
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._wait: collections.deque[Job] = collections.deque()
        self._cur: Job | None = None
        self.box = Box(data / "voice_api_jobs")
        self.hooks = Hooks(self)
        self.dub_file = None            # app.py đặt = Worker.edit_file: lồng tiếng video bằng luồng edit
        self.own_ports: set[int] = {3910, 5555}         # app.py thêm cổng giao diện
        self.trial: dict | None = None  # ô thử trên trang API: lần thử gần nhất
        self._bg: Job | None = None     # việc nền đang chạy (có thể đang nhường chỗ cho _cur)
        self._thread: threading.Thread | None = None
        self._srv = None                # (uvicorn.Server, luồng, cổng, mạng nhà)
        self.error = ""                 # vì sao chưa mở được cổng
        self.recent: list[dict] = []
        self.set = self._read(self.file, {})
        self.rows = [r for r in self._read(self.log_file, []) if isinstance(r, dict)][:LOG_MAX]

    # ----- cài đặt + khoá -----
    @staticmethod
    def _read(f: Path, default):
        try:
            v = json.loads(f.read_text("utf-8-sig"))
            return v if isinstance(v, type(default)) else default
        except (OSError, ValueError):
            return default

    @staticmethod
    def _write(f: Path, v) -> None:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(v, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, f)

    @property
    def keys(self) -> list[dict]:
        return self.set.setdefault("keys", [])

    @property
    def port(self) -> int:
        return int(self.set.get("port") or DEFAULT_PORT)

    @property
    def lan(self) -> bool:
        return bool(self.set.get("lan"))

    def save(self, **kw) -> None:
        with self._lock:
            self.set.update(kw)
            self._write(self.file, self.set)

    def new_key(self, name: str, scopes=None) -> str:
        """Tạo khoá, trả khoá đầy đủ (lần duy nhất)."""
        name = " ".join(str(name or "").split())[:40]
        with self._lock:
            if not name:
                raise ValueError("Đặt tên cho khoá")
            if any(k["name"].lower() == name.lower() for k in self.keys):
                raise ValueError(f"Đã có khoá tên '{name}'")
            if len(self.keys) >= 50:
                raise ValueError("Tối đa 50 khoá")
            token = "dyt_" + secrets.token_urlsafe(32)
            self.keys.append({"id": secrets.token_hex(6), "name": name, "hash": hashlib.sha256(token.encode()).hexdigest(),
                              "tail": token[-4:], "created": int(time.time()), "used": 0, "hook": new_secret(),
                              "scopes": [s for s in SCOPES if scopes is None or s in scopes]})
            self.save()
        return token

    def set_scope(self, kid: str, scope: str, on: bool) -> None:
        with self._lock:
            k = next((x for x in self.keys if x["id"] == kid), None)
            if k and scope in SCOPES:
                have = set(k.get("scopes", SCOPES)) - {scope} | ({scope} if on else set())
                k["scopes"] = [s for s in SCOPES if s in have]
                self.save()

    def hook_secret(self, kid: str) -> str:
        """Mã ký webhook của khoá (khoá cũ chưa có thì tạo)."""
        with self._lock:
            k = next((x for x in self.keys if x["id"] == kid), None)
            if k and not k.get("hook"):
                k["hook"] = new_secret()
                self.save()
            return k["hook"] if k else ""

    def closed_ports(self) -> set[int]:
        return {self.port, *self.own_ports}

    def drop_key(self, kid: str) -> str:
        with self._lock:
            k = next((x for x in self.keys if x["id"] == kid), None)
            if not k:
                return ""
            self.save(keys=[x for x in self.keys if x["id"] != kid])
            for j in self.jobs():
                if j.key["id"] == kid:
                    j.stop("Khoá API đã bị thu hồi")
            for r in self.box.all(kid):
                if r["status"] == "queued":
                    self.box.finish(r, "cancelled", {"code": "cancelled", "message": "Khoá API đã bị thu hồi"})
        return k["name"]

    def auth(self, header: str) -> dict | None:
        kind, _, token = header.partition(" ")
        if kind.lower() != "bearer" or not token.strip():
            return None
        h = hashlib.sha256(token.strip().encode("utf-8", "replace")).hexdigest()
        with self._lock:
            k = next((x for x in self.keys if hmac.compare_digest(str(x.get("hash")), h)), None)
            if k and time.time() - (k.get("used") or 0) > 60:
                k["used"] = int(time.time())
                self.save()
        return k

    # ----- nhật ký, việc đang chạy -----
    def note(self, row: dict) -> None:
        with self._lock:
            last = self.rows[0] if self.rows else None
            if row["status"] == 401 and last and last.get("status") == 401 and last.get("ip") == row["ip"]:
                last.update(at=row["at"], n=last.get("n", 1) + 1)       # sai khoá liên tục: 1 dòng, đếm số lần
            else:
                self.rows.insert(0, row)
                del self.rows[LOG_MAX:]
            try:
                self._write(self.log_file, self.rows)
            except OSError:
                pass

    def clear_log(self) -> None:
        with self._lock:
            self.rows = []
            self._write(self.log_file, self.rows)

    def jobs(self) -> list[Job]:
        with self._lock:
            return [*([self._cur] if self._cur else []), *([self._bg] if self._bg and self._bg is not self._cur else []), *self._wait]

    def cancel_job(self, jid: str) -> None:
        for j in self.jobs():
            if j.id == jid:
                j.stop("Đã huỷ trong dytool")

    def tasks(self) -> dict:
        """Cùng dạng với _vs_tasks của trang Giọng nói (web/activity.py đọc)."""
        with self._lock:
            out = {f"api-{i}": r for i, r in enumerate(self.recent)}
            j = self._cur
            if j and not (j.rec and j.rec["kind"] == "dubbing"):         # lồng tiếng: thanh trạng thái đã có việc edit
                n = len(self._wait)
                out["api"] = {"state": "run", "label": f"API · {j.key['name']}", "at": j.started, "done": j.done, "total": j.total,
                              "detail": (j.detail or j.what) + (f" · {n} chờ" if n else "")}
        return out

    # ----- hàng chờ: 1 luồng làm lần lượt -----
    def submit(self, key: dict, what: str, fn) -> Job:
        with self._cv:                  # khoá bị thu hồi / API vừa tắt lúc app còn đang gửi nội dung
            if key is not LOCAL:
                self._allowed(key)
            if len(self._wait) >= MAX_WAIT:
                raise Err(429, f"dytool đang bận: đã có {MAX_WAIT} yêu cầu chờ, thử lại sau", "queue_full")
            j = Job(key, what, fn)
            self._wait.append(j)
            self._wake()
        return j

    def _allowed(self, key: dict) -> None:
        if not self._srv:
            raise Err(503, "API đã tắt", "cancelled")
        if not any(k["id"] == key["id"] for k in self.keys):
            raise Err(401, "Khoá API đã bị thu hồi", "invalid_api_key")

    def _wake(self) -> None:
        with self._cv:
            if not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._loop, daemon=True, name="voice-api-jobs")
                self._thread.start()
            self._cv.notify()

    def _loop(self) -> None:
        while True:
            with self._cv:
                while True:
                    if self._wait:
                        j = self._wait.popleft()
                        break
                    if self._srv and (r := self.box.next()):
                        j = Job({"id": r["key"], "name": r["key_name"]}, KIND[r["kind"]], lambda j: self._keep(j))
                        j.rec, self._bg = r, j
                        break
                    self._cv.wait()
            try:
                self._run(j)
            except Exception as e:          # noqa: BLE001 — ổ đĩa hỏng…: 1 việc không được làm chết cả hàng chờ
                self.note({"at": time.time(), "status": 500, "ip": "", "key": j.key["name"], "what": j.what, "note": f"{type(e).__name__}: {e}"[:300]})
            with self._lock:
                self._bg = None

    def _run(self, j: Job) -> None:
        """Làm 1 việc trên luồng này; gọi lồng được (yêu cầu gấp chen giữa việc nền)."""
        from . import progress
        # hàm dùng chung với worker (dub, gpu) báo tiến độ qua progress: ở luồng này ghi vào việc của API, không đè lên việc edit
        sink = lambda x: progress.divert(lambda text: setattr(x, "detail", text))
        with self._lock:
            before, self._cur = self._cur, j
            j.started = time.time()
        sink(j)
        try:
            j.check()
            j.result = j.fn(j)
        except BaseException as e:      # noqa: BLE001 — chuyển cho yêu cầu đang chờ
            j.error = e
        finally:
            if j.rec:
                self._kept_end(j)
            with self._lock:
                self._cur = before
                if j.key is not LOCAL and not isinstance(j.error, Gone):
                    self.recent = [{"state": "err" if j.error else "ok", "label": f"API · {j.key['name']}", "at": time.time(),
                                    "msg": str(j.error or "")[:200]}, *self.recent[:2]]
            j.finished.set()
            if before:
                sink(before)

    # ----- việc nền -----
    def _breathe(self, j: Job) -> None:
        """Giữa 2 đoạn của việc nền: làm yêu cầu đang chờ kết quả ngay."""
        j.check()
        if j.rec:
            for _ in range(BREATHE):
                with self._lock:
                    x = self._wait.popleft() if self._wait else None
                if x is None:
                    break
                self._run(x)
            j.check()

    def _keep(self, j: Job) -> dict:
        r = j.rec
        with self._lock:
            if r["status"] != "queued" or r["id"] not in self.box.recs:     # vừa bị huỷ / xoá
                raise Gone()
            r.update(status="running", started=r["started"] or time.time())
            j.done, j.total = r["done"], r["total"]
        self.box.save(r)
        if bad := denied(next((k for k in self.keys if k["id"] == r["key"]), {}), NEED[r["kind"]]):       # quyền vừa bị tắt lúc việc còn chờ
            raise bad
        d = self.box.dir(r)
        out = {"speech": self._keep_speech, "transcription": self._keep_listen, "batch": self._keep_batch, "conversion": self._keep_conversion,
               "isolation": self._keep_isolation, "dubbing": self._keep_dubbing}[r["kind"]](j, r, d)
        if (d / "transcript.json").is_file():
            (d / "transcript.srt").write_text(subs(json.loads((d / "transcript.json").read_text("utf-8"))["segs"], "srt"), "utf-8")
        return out

    def _keep_speech(self, j: Job, r: dict, d: Path) -> dict:
        from . import voice_align, voice_model
        q, raw = r["req"], d / "audio.pcm"
        chunks = [tuple(x) for x in json.loads((d / "chunks.json").read_text("utf-8"))]
        prof = next((p for p in self.voices() if p["id"] == q["voice"]), None)
        if prof is None:
            raise Err(400, "Giọng của việc này đã bị xoá trong dytool", "voice_not_found", "voice")
        mid = voice_model.active().key
        if r["marks"] and (q.get("model") != mid or not raw.is_file() or raw.stat().st_size < r["marks"][-1]):
            r["marks"] = []                     # đổi model giữa chừng / mất file: đọc lại từ đầu cho đều giọng
        q["model"] = mid
        j.total, tempo = len(chunks), 1.0
        with open(raw, "r+b" if raw.is_file() else "w+b") as f:
            f.truncate(r["marks"][-1] if r["marks"] else 0)         # bỏ phần ghi dở lúc app tắt
            f.seek(0, 2)
            r["stage"] = "speaking"
            for pcm, tempo in self.read(j, chunks, prof, q["language"], q["seed"], q["speed"], q["style"], q["pace"], skip=len(r["marks"])):
                f.write(pcm)
                f.flush()
                os.fsync(f.fileno())
                r["marks"].append(f.tell())
                r.update(done=len(r["marks"]), crash=0)
                self.box.save(r)
        tempo = q["speed"] / min(2.0, max(0.5, q["speed"]))
        size = r["marks"][-1]
        res = {"format": q["format"], "duration": round(size / 2 / SR / tempo, 2)}
        if q["timestamps"]:
            r.update(stage="aligning", done=0)
            parts, starts, a = [], [], 0
            with open(raw, "rb") as f:
                for i, ((text, gap), b) in enumerate(zip(chunks, r["marks"])):
                    self._breathe(j)
                    j.done, j.detail = i, f"Căn mốc từng từ {i + 1}/{len(chunks)}"
                    r["done"] = i
                    f.seek(a)
                    pcm = f.read(b - a)
                    parts.append(voice_align.align(pcm[:len(pcm) - 2 * int(SR * gap)] if gap else pcm, SR, text, q["language"]))
                    starts.append(a / 2 / SR)
                    a = b
            t = voice_align.join(parts, starts, tempo)
            write_json(d / "transcript.json", {**t, "language": q["language"], "duration": res["duration"], "text": plain(chunks)})
            res["matched"] = t["matched"]
        j.check()
        r["stage"], j.detail = "encoding", "Đổi định dạng"
        encode(raw, q["format"], (q["style"] or {}).get("effect") or "broadcast", tempo, d / f"result.{q['format']}")
        return res

    def _keep_listen(self, j: Job, r: dict, d: Path) -> dict:
        q, r["stage"] = r["req"], "transcribing"
        t = self.listen(j, d / "in.bin", q["language"], q["prompt"], words=q["words"], keep=True)
        write_json(d / "transcript.json", t)
        r["done"] = r["total"] = j.total
        return {"duration": round(t["duration"], 2)}

    def _kept_end(self, j: Job) -> None:
        r, e = j.rec, j.error
        if r["id"] not in self.box.recs:
            return
        if isinstance(e, Gone) and j.pause and not j.why:
            r.update(status="queued", stage="")             # API tắt: làm tiếp khi mở lại
            return self.box.save(r)
        if isinstance(e, Gone) and r["status"] != "running":
            return
        row = {"at": time.time(), "key": r["key_name"], "ip": "", "what": j.what + " (việc nền)", "status": 200, "job": r["id"],
               "secs": round(time.time() - j.started, 1), **({"voice": r["req"]["voice_name"]} if "voice_name" in r["req"] else {}),
               **({"chars": r["req"]["chars"]} if "chars" in r["req"] else {})}
        if e is None:
            if n := j.result.get("failed"):
                row["note"] = f"{n} câu lỗi"
            self.box.finish(r, "completed", result=j.result)
        elif isinstance(e, Gone):
            row.update(status=499, note=j.why or "Đã huỷ")
            self.box.finish(r, "cancelled", {"code": "cancelled", "message": j.why or "Đã huỷ"})
        elif isinstance(e, Err):
            row.update(status=e.status, note=e.message)
            self.box.finish(r, "failed", {"code": e.code or "failed", "message": e.message})
        else:
            row.update(status=500, note=f"{type(e).__name__}: {e}"[:300])
            self.box.finish(r, "failed", {"code": "internal_error", "message": "dytool xử lý lỗi, xem nhật ký ở Giọng nói › API"})
        self.note(row)
        self.hooks.wake()

    def kept_job(self, jid: str) -> Job | None:
        with self._lock:
            return self._bg if self._bg and self._bg.rec["id"] == jid else None

    def kept_cancel(self, r: dict, why: str = "Đã huỷ") -> None:
        with self._lock:
            if j := self.kept_job(r["id"]):
                return j.stop(why)
            if r["status"] == "queued":
                self.box.finish(r, "cancelled", {"code": "cancelled", "message": why})
                self.hooks.wake()

    def kept_retry(self, r: dict) -> None:
        with self._lock:
            if r["status"] not in ("failed", "cancelled") and not (r["result"] or {}).get("failed"):
                raise Err(409, "Chỉ thử lại được việc lỗi hoặc đã huỷ", "not_retryable")
            try:
                self.box.again(r)
            except Full as e:
                raise Err(429 if e.code == "queue_full" else 507, str(e), e.code) from e
        self._wake()

    def kept_drop(self, r: dict) -> None:
        with self._lock:
            if r["status"] in ACTIVE:
                raise Err(409, "Việc chưa xong: huỷ trước rồi mới xoá", "job_active")
            self.box.remove(r)

    def keep(self, key: dict, kind: str, req: dict, fill, need: int, idem: str, sig: str, total: int = 0, **more) -> tuple[dict, bool]:
        with self._lock:
            self._allowed(key)
            try:
                out = self.box.add(key, kind, req, fill, need, idem, sig, total, **more)
            except Full as e:
                raise Err(429 if e.code == "queue_full" else 507, str(e), e.code) from e
            except Clash as e:
                raise Err(409, "Idempotency-Key này đã dùng cho nội dung khác", "idempotency_conflict") from e
        self._wake()
        return out

    def view(self, r: dict, base: str, full: bool = True) -> dict:
        """Việc nền theo dạng trả cho app gọi. full = kèm từng câu của việc hàng loạt."""
        j, link = self.kept_job(r["id"]), f"{base}/jobs/{r['id']}"
        st = "cancelling" if j and j.cancel.is_set() and not j.pause else r["status"]
        done, total = (j.done, j.total) if j else (r["done"], r["total"])
        if r["status"] == "completed" and r["kind"] != "batch":
            done = total = r["total"] or total
        iso = lambda t: int(t) if t else None
        res = dict(r["result"]) if r["result"] else None
        if res is not None:
            if r["kind"] == "speech" or res.pop("main", None):
                res["audio_url"] = link + "/audio"
            if (self.box.dir(r) / "transcript.json").is_file():
                res["transcript_url"] = link + "/transcript"
            if "files" in res:
                res["files"] = [{"name": n, "url": f"{link}/files/{n}"} for n in res["files"]]
        out = {"id": r["id"], "object": "audio.job", "type": r["kind"], "status": st, "stage": r["stage"] or None,
               "progress": {"done": done, "total": total, "unit": r.get("unit") or ("second" if r["kind"] == "transcription" else "chunk")},
               "created_at": iso(r["created"]), "started_at": iso(r["started"]), "finished_at": iso(r["finished"]),
               "expires_at": iso(r["finished"] and r["finished"] + KEEP_S), "error": r["error"], "result": res, "url": link}
        if h := r.get("hook"):
            out["webhook"] = "pending" if h["state"] == "wait" else h["state"]
        if full and "items" in r:
            ext = r["req"]["format"]
            out["items"] = [{"index": i, "id": x["id"], "status": x["status"], "voice": x["voice"], "duration": x.get("duration"), "error": x.get("error"),
                             **({"audio_url": f"{link}/files/{i:03d}.{ext}"} if x["status"] == "completed" else {}),
                             **({"srt_url": f"{link}/files/{i:03d}.srt"} if x["status"] == "completed" and r["req"]["timestamps"] else {})}
                            for i, x in enumerate(r["items"], 1)]
        return out

    def out_file(self, r: dict, name: str) -> Path | None:
        """File kết quả theo tên trong danh sách của việc (không ghép tên app gửi vào đường dẫn)."""
        d = self.box.dir(r)
        if name in (r["result"] or {}).get("files", ()):
            return d / name
        for i, x in enumerate(r.get("items") or [], 1):
            if x["status"] == "completed" and name in (f"{i:03d}.{r['req']['format']}", f"{i:03d}.srt", f"{i:03d}.json"):
                f = d / "items" / name
                return f if f.is_file() else None
        return None

    def main_file(self, r: dict) -> Path | None:
        """File âm thanh chính của việc đã xong."""
        name = f"result.{r['req']['format']}" if r["kind"] == "speech" else (r["result"] or {}).get("main")
        return self.box.dir(r) / name if name else None

    # ----- ô thử trên trang -----
    def try_say(self, voice: str, text: str, pace: str, stamps: bool) -> None:
        with self._lock:
            if self.trial and not self.trial["job"].finished.is_set():
                raise Err(409, "Đang đọc bản thử trước", "busy")
        p = self.plan({"input": text, "voice": voice, "pace": pace, "timestamps": stamps}, {})
        t = {"voice": p["prof"].get("name") or p["prof"]["id"], "text": text, "stamps": stamps, "at": time.time()}
        t["job"] = self.submit(LOCAL, "Đọc thử", lambda j: self.speak(j, p))
        self.trial = t

    async def wait(self, request: Request, j: Job):
        """Chờ việc xong; app gọi ngắt kết nối thì huỷ (đang đọc dở 1 đoạn thì đọc nốt đoạn đó rồi mới nhả card đồ hoạ)."""
        try:
            while not j.finished.is_set() and not j.cancel.is_set():
                if await request.is_disconnected():
                    j.stop("App ngắt kết nối")
                    raise Gone()
                await asyncio.sleep(0.15)
        finally:                        # cả khi máy chủ tắt ngang yêu cầu này
            if not j.finished.is_set():
                j.stop("API đã tắt")
                with self._lock:
                    if j in self._wait:
                        self._wait.remove(j)
        if j.cancel.is_set() and j.result is None:
            raise Err(503, j.why, "cancelled")
        if j.error is not None:
            raise j.error
        return j.result

    # ----- giọng -----
    def voices(self) -> list[dict]:
        from . import vs_api
        try:
            return vs_api.profiles(self.cfg)
        except vs_api.VSError as e:
            raise Err(503, str(e), "voice_server_unavailable") from e

    def find_voice(self, v, items: list | None = None) -> dict:
        if isinstance(v, dict):         # OpenAI: {"id": "voice_…"}
            v = v.get("id")
        if not isinstance(v, str) or not v.strip():
            raise Err(400, "Thiếu voice: tên hoặc mã 1 giọng đã lưu, hay 'default'", "missing_voice", "voice")
        v, items = v.strip(), self.voices() if items is None else items
        p = next((x for x in items if x.get("id") == v), None) or next((x for x in items if (x.get("name") or "").lower() == v.lower()), None)
        if p is None and v.lower() in OPENAI_VOICES:
            p = next((x for x in items if x.get("id") == self.set.get("voice")), None)
            if p is None:
                raise Err(400, f"Giọng '{v}' cần Giọng mặc định: chọn ở dytool › Giọng nói › API", "default_voice_not_set", "voice")
        if p is None:
            raise Err(400, f"Không có giọng '{v[:60]}'. Danh sách giọng: GET /v1/voices", "voice_not_found", "voice")
        return p

    # ----- việc -----
    def plan(self, b: dict, row: dict, limit: int = MAX_CHARS, voices: list | None = None) -> dict:
        """Kiểm tra thân yêu cầu đọc -> tham số đã chốt (cả seed, phong cách của giọng). row = dòng nhật ký để ghi thêm."""
        from . import services, voice_brief, vs_api
        text = b.get("input")
        if not isinstance(text, str) or not re.search(r"\w", re.sub(r"(?<!\[)\[[^\[\]\n]{1,40}\]", " ", text)):
            raise Err(400, "Thiếu input: văn bản cần đọc", "missing_input", "input")
        row["chars"] = len(text)
        if len(text) > limit:
            raise Err(400, f"input dài {len(text)} ký tự, tối đa {limit}: " + ("gửi vào /v1/audio/speech/jobs" if len(text) <= MAX_LONG else
                      "chia nhỏ rồi gửi nhiều việc"), "string_above_max_length", "input")
        if b.get("model", "omnivoice") not in TTS_MODELS:
            raise Err(404, f"Không có model '{str(b['model'])[:60]}', dùng omnivoice", "model_not_found", "model")
        fmt = b.get("response_format") or "mp3"
        if not isinstance(fmt, str) or fmt not in FORMATS:
            raise Err(400, f"response_format phải là 1 trong: {', '.join(FORMATS)}", "invalid_value", "response_format")
        speed = 1 if b.get("speed") is None else b["speed"]
        if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 0.25 <= speed <= 4:        # nan cũng sai ở đây
            raise Err(400, "speed phải là số từ 0.25 tới 4", "invalid_value", "speed")
        if b.get("instructions"):
            raise Err(400, "Không hỗ trợ instructions: cách đọc đi theo giọng đã lưu", "unsupported_parameter", "instructions")
        if b.get("stream_format") not in (None, "audio"):
            raise Err(400, "stream_format chỉ hỗ trợ 'audio'", "unsupported_parameter", "stream_format")
        stamps = b.get("timestamps")
        if stamps not in (None, True, False) or isinstance(stamps, (int, float)) and not isinstance(stamps, bool):
            raise Err(400, "timestamps phải là true hoặc false", "invalid_value", "timestamps")
        pace = b.get("pace") or "relaxed"
        if pace not in ("relaxed", "flow"):
            raise Err(400, "pace phải là relaxed (thong thả) hoặc flow (liền mạch)", "invalid_value", "pace")
        seed = b.get("seed")
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2 ** 31):
            raise Err(400, "seed phải là số nguyên không âm", "invalid_value", "seed")
        prof = self.find_voice(b.get("voice", "default"), voices)
        row["voice"] = prof.get("name") or prof["id"]
        lang = str(b.get("language") or prof.get("language") or "vi")
        if lang not in vs_api.LANG_NAMES:
            raise Err(400, f"Không có ngôn ngữ '{lang[:20]}'", "invalid_language", "language")
        if vs_api._is_local(self.cfg) and not services.vs_model_ready():
            raise Err(503, "Chưa có model giọng nói: tải ở dytool › Giọng nói › Máy chủ", "model_not_ready")
        if extra := sorted(set(b) - SPEECH_KEYS):
            row["note"] = "Bỏ qua tham số: " + ", ".join(x[:30] for x in extra[:8])
        if seed is None:
            seed = prof.get("seed")
        if seed is None:            # giọng chưa ghim seed: cả bài dùng 1 số, các đoạn mới cùng 1 giọng
            seed = random.randrange(2 ** 31)
        style = voice_brief.style_for(prof["id"]) or voice_brief.style_for(prof.get("name") or "")
        if style:
            text = "\n".join(voice_brief.prepare(x, style) for x in text.splitlines() if x.strip())
        return {"chunks": split_text(text), "prof": prof, "language": lang, "seed": int(seed), "speed": float(speed), "format": fmt,
                "style": style or None, "pace": pace, "timestamps": bool(stamps)}

    def read(self, j: Job, chunks: list, prof: dict, language: str, seed: int, speed: float, style: dict | None, pace: str, skip: int = 0,
             fit: list | None = None, tick: bool = True):
        """Đọc lần lượt từng đoạn (bỏ `skip` đoạn đầu đã có) -> (PCM kèm lặng cuối đoạn, tốc độ FFmpeg phải áp thêm).
        fit = số giây mỗi đoạn phải vừa (đổi giọng giữ nhịp). tick=False: nơi gọi tự báo tiến độ."""
        import httpx
        from . import services, voice_brief
        from .dub import DubError, VoiceStudio

        class Reader(VoiceStudio):
            def _post_waiting(self, body):      # chờ hẳn 1 đoạn: bỏ ngang thì card đồ hoạ được nhả trong khi model vẫn đang đọc
                return self.http.post(self.api + "/v1/audio/speech", json=body)
        vs = Reader(self.cfg.get("edit", {}).get("dub", {}))
        base = min(2.0, max(0.5, speed))        # model tự đọc nhanh / chậm trong khoảng này, phần còn lại FFmpeg
        if not j.rec:
            j.total = len(chunks) if len(chunks) > 1 else 0         # 1 đoạn: không rõ còn bao lâu, đừng ghi 0 %
        try:
            for i, (text, gap) in enumerate(chunks):
                if i < skip:
                    continue
                self._breathe(j)
                if tick:
                    j.done, j.detail = i, f"Đọc đoạn {i + 1}/{len(chunks)}" if len(chunks) > 1 else "Đọc văn bản"
                body = {"model": "omnivoice", "voice": prof["id"], "input": text, "language": language, "seed": seed, "pace": pace}
                if base != 1:
                    body["speed"] = base
                if fit:
                    body["duration"] = round(fit[i], 3)
                if style:
                    body.update(voice_brief.gen_params(style))
                r = vs._speech(body)
                if r.status_code != 200:
                    try:
                        msg = r.json().get("detail")
                    except ValueError:
                        msg = r.text
                    raise Err(400 if r.status_code == 400 else 500, f"Giọng nói báo lỗi: {str(msg)[:300]}", "speech_failed")
                yield wav_pcm(r.content) + b"\0\0" * int(SR * gap), speed / base
        except (DubError, httpx.HTTPError) as e:
            raise Err(503, str(e)[:300], "voice_server_unavailable") from e
        finally:
            vs.http.close()
            services.vs_touch()

    def speak(self, j: Job, p: dict) -> tuple[bytes, dict | None]:
        """-> (file âm thanh, mốc từng từ nếu xin)."""
        from . import voice_align
        pcm, tempo = [], 1.0
        for x, tempo in self.read(j, p["chunks"], p["prof"], p["language"], p["seed"], p["speed"], p["style"], p["pace"]):
            pcm.append(x)
        t = None
        if p["timestamps"]:
            parts, starts, at = [], [], 0
            for i, (x, (text, gap)) in enumerate(zip(pcm, p["chunks"])):
                j.check()
                j.detail = f"Căn mốc từng từ {i + 1}/{len(pcm)}" if len(pcm) > 1 else "Căn mốc từng từ"
                parts.append(voice_align.align(x[:len(x) - 2 * int(SR * gap)] if gap else x, SR, text, p["language"]))
                starts.append(at / 2 / SR)
                at += len(x)
            t = {**voice_align.join(parts, starts, tempo), "language": p["language"], "text": plain(p["chunks"]),
                 "duration": round(sum(map(len, pcm)) / 2 / SR / tempo, 2)}
        j.check()
        j.done, j.detail = j.total, "Đổi định dạng"
        return encode(b"".join(pcm), p["format"], (p["style"] or {}).get("effect") or "broadcast", tempo), t

    def listen(self, j: Job, src: Path, language: str | None, prompt: str | None, words: bool = False, keep: bool = False) -> dict:
        from . import subtitles
        j.detail = "Nghe ra chữ"
        bad = Err(400, "Không đọc được âm thanh trong file này", "invalid_audio", "file")
        long = Err(400, f"File dài quá {MAX_AUDIO_S // 3600} giờ", "audio_too_long", "file")
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)], capture_output=True,
                           timeout=60)
        try:
            if float(r.stdout.decode().strip() or 0) > MAX_AUDIO_S:
                raise long
        except ValueError:
            pass                        # định dạng không ghi độ dài (webm thu trực tiếp)
        try:
            pcm = subtitles.load_pcm(src, max_s=MAX_AUDIO_S + 1)        # file không ghi độ dài: không giải mã vô hạn vào RAM
        except (subprocess.SubprocessError, OSError) as e:
            raise bad from e
        finally:
            if not keep:
                src.unlink(missing_ok=True)
        j.check()
        total = len(pcm) / 16000
        if total < 0.1:
            raise bad
        if total > MAX_AUDIO_S:
            raise long
        j.total = max(1, int(total))
        try:
            it, info = subtitles._whisper("small").transcribe(pcm, language=language, vad_filter=True, initial_prompt=prompt or None,
                                                                word_timestamps=words)
        except ValueError as e:
            raise Err(400, f"Ngôn ngữ '{language}' không hợp lệ (mã 2 chữ, ví dụ vi, en)", "invalid_language", "language") from e
        segs, ws = [], []
        for s in it:
            self._breathe(j)
            j.detail = "Nghe ra chữ"
            ws += [[w.word.strip(), round(w.start, 3), round(w.end, 3)] for w in s.words or [] if w.word.strip()]
            if s.text.strip():
                segs.append((s.start, s.end, s.text.strip()))
            j.done = min(j.total, int(s.end))
        return {"language": info.language, "prob": round(getattr(info, "language_probability", 1.0), 3), "duration": total, "segs": segs, **({"words": ws} if words else {})}

    # ----- bật / tắt -----
    @property
    def running(self) -> bool:
        s = self._srv
        return bool(s and s[1].is_alive() and s[0].started)

    def urls(self) -> list[str]:
        return [f"http://127.0.0.1:{self.port}/v1"] + ([f"http://{ip}:{self.port}/v1" for ip in lan_ips()] if self.lan else [])

    def start(self) -> bool:
        """Mở cổng theo cài đặt. Tự mở socket rồi giao cho uvicorn: cổng bị chiếm là biết ngay, không báo "đang chạy" sai."""
        import uvicorn
        with self._lock:
            if self.running:
                return True
            self.error, port = "", self.port
            sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sk.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sk.bind(("0.0.0.0" if self.lan else "127.0.0.1", port))
            except OSError:
                sk.close()
                self.error = f"Cổng {port} đang bị chương trình khác dùng"
                return False
            srv = uvicorn.Server(uvicorn.Config(build_app(self), log_level="warning", access_log=False, proxy_headers=False, ws="none",
                                                lifespan="off", timeout_graceful_shutdown=5))
            t = threading.Thread(target=srv.run, kwargs={"sockets": [sk]}, daemon=True, name="voice-api")
            t.start()
            self._srv = (srv, t, port, self.lan)
        end = time.time() + 8
        while not srv.started and t.is_alive() and time.time() < end:
            time.sleep(0.05)
        if srv.started:
            self.hooks.wake()
            if self.box.next():
                self._wake()            # việc nền còn lại từ lần trước
        if not srv.started:
            self.error = "Máy chủ API không khởi động được"
        return srv.started

    def stop(self) -> None:
        with self._lock:
            s, self._srv = self._srv, None
            for j in self.jobs():
                if j.rec:
                    j.pause = True
                    j.cancel.set()
                elif j.key is not LOCAL:
                    j.stop("API đã tắt")
        if s:
            s[0].should_exit = True
            s[1].join(10)

    def apply(self) -> bool:
        """Cài đặt vừa đổi: bật / tắt / mở lại nếu cổng hoặc phạm vi khác. False = không mở được cổng (xem error)."""
        on, s = bool(self.set.get("on")), self._srv
        if s and (not on or s[2] != self.port or s[3] != self.lan):
            self.stop()
        if not on:
            self.error = ""
            return True
        return self.start()


# ---------------------------------------------------------------- ứng dụng web

class Door:
    """ASGI trước app: chỉ máy được phép, đúng Host, đúng khoá — xét TRƯỚC khi đọc nội dung; nội dung quá lớn thì cắt ngang."""

    def __init__(self, app, api: VoiceApi):
        self.app, self.api = app, api

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        ip = (scope.get("client") or ("", 0))[0]
        h: dict[str, str] = {}
        for k, v in scope.get("headers") or []:
            h.setdefault(k.decode("latin-1").lower(), v.decode("latin-1"))
        rid = secrets.token_hex(8).encode()

        async def out(msg):
            if msg["type"] == "http.response.start":
                msg = {**msg, "headers": [*msg.get("headers", []), (b"x-request-id", rid), (b"cache-control", b"no-store")]}
            await send(msg)
        try:
            host = urlsplit("//" + h.get("host", "")).hostname or ""
        except ValueError:
            host = ""
        err, key = None, None
        if not private_ip(ip):
            err = Err(403, "API chỉ mở cho máy trong cùng mạng nhà", "forbidden")
        elif host not in HOSTS and not private_ip(host):
            err = Err(403, "Gọi API bằng địa chỉ IP trong mạng nhà hoặc localhost", "bad_host")
        elif (key := self.api.auth(h.get("authorization") or "Bearer " + h.get("xi-api-key", ""))) is None:
            sent = bool(h.get("authorization") or h.get("xi-api-key"))
            self.api.note({"at": time.time(), "status": 401, "ip": ip, "key": "", "what": "Sai khoá" if sent else "Thiếu khoá"})
            await asyncio.sleep(0.4)
            err = Err(401, "Khoá API sai hoặc đã thu hồi" if sent else "Thiếu khoá API: gửi header 'Authorization: Bearer <khoá>'",
                      "invalid_api_key")
        if err is None:
            err = denied(key, scope_of(scope["path"]))
        limit, most = {"/v1/video/dubbing/jobs": (MAX_VIDEO + 64 * 1024, "500 MB"), "/elevenlabs/v1/speech-to-text": (MAX_AUDIO + 64 * 1024, "25 MB"),
                       "/v1/audio/transcriptions": (MAX_AUDIO + 64 * 1024, "25 MB"), "/v1/audio/transcriptions/jobs": (MAX_AUDIO_LONG + 64 * 1024, "200 MB"),
                       **dict.fromkeys(("/v1/audio/voice-conversion/jobs", "/v1/audio/isolation/jobs"), (MAX_AUDIO_LONG + 64 * 1024, "200 MB")),
                       **dict.fromkeys(("/v1/audio/speech/jobs", "/v1/audio/batch/jobs", "/mcp"), (MAX_JSON_LONG, "1 MB"))}.get(scope["path"], (MAX_JSON, "256 KB"))
        big = Err(413, f"Nội dung gửi lên quá lớn (tối đa {most})", "request_too_large")
        size = h.get("content-length", "")
        if err is None and size.isdecimal() and int(size) > limit:
            err = big
        if err:
            return await fail(err, scope["path"])(scope, receive, out)
        got = 0

        async def rcv():                # gửi từng khúc không ghi độ dài: đếm khi đọc
            nonlocal got
            m = await receive()
            got += len(m.get("body", b""))
            if got > limit:
                raise big
            return m
        await self.app({**scope, "dy": {"key": key, "ip": ip, "rid": rid.decode()}}, rcv, out)


def fail(e: Err, path: str) -> JSONResponse:
    """Lỗi theo dạng app gọi quen: OpenAI, riêng /elevenlabs là {"detail": {...}}."""
    r = e.response()
    if not path.startswith("/elevenlabs/"):
        return r
    kind = {400: "validation_error", 401: "authentication_error", 403: "authorization_error", 404: "not_found", 429: "rate_limit_error"}.get(e.status, "internal_error")
    return JSONResponse({"detail": {"type": kind, "code": e.code, "status": e.code, "message": e.message, "param": e.param}}, e.status,
                        headers={"retry-after": "20"} if e.status == 429 else None)


def build_app(api: VoiceApi):
    app = FastAPI(title="dytool voice API", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(Err)
    async def _err(r, e: Err):
        return fail(e, r.url.path)

    @app.exception_handler(HTTPException)
    async def _http(r, e: HTTPException):
        msg = {404: "Không có đường dẫn này. Danh sách: GET /v1/openapi.json",
               405: "Sai phương thức (GET / POST)"}.get(e.status_code, str(e.detail))
        return fail(Err(e.status_code, msg, "not_found" if e.status_code == 404 else ""), r.url.path)

    @app.exception_handler(RequestValidationError)
    async def _query(r, e: RequestValidationError):
        return fail(Err(400, "Tham số trên địa chỉ không hợp lệ", "invalid_value", str(e.errors()[0]["loc"][-1])), r.url.path)

    async def track(request: Request, what: str, make):
        """Chạy việc + ghi 1 dòng nhật ký. make(row) kiểm tra yêu cầu rồi trả (hàm việc, hàm dựng Response); việc nền thì make trả thẳng
        Response (nhật ký ghi lúc việc xong, ở đây chỉ ghi khi không nhận được)."""
        dy, t0 = request.scope["dy"], time.time()
        row = {"at": t0, "key": dy["key"]["name"], "ip": dy["ip"], "what": what, "status": 200}
        try:
            made = await make(row)
            if isinstance(made, Response):
                row = None
                return made
            fn, reply = made
            return reply(await api.wait(request, api.submit(dy["key"], what, fn)))
        except Gone:
            row.update(status=499, note="App ngắt kết nối")
            return Response(status_code=499)
        except Err as e:
            row.update(status=e.status, note=e.message)
            raise
        except HTTPException as e:      # multipart sai dạng
            row.update(status=e.status_code, note=str(e.detail)[:300])
            raise
        except Exception as e:          # noqa: BLE001 — chi tiết ghi nhật ký trong dytool, không gửi ra ngoài
            row.update(status=500, note=f"{type(e).__name__}: {e}"[:300])
            raise Err(500, "dytool xử lý lỗi, xem nhật ký ở Giọng nói › API", "internal_error") from e
        finally:
            if row:
                row["secs"] = round(time.time() - t0, 1)
                api.note(row)

    def model(mid: str) -> dict:
        return {"id": mid, "object": "model", "created": 1764547200, "owned_by": "dytool"}

    @app.get("/v1/models")
    def list_models():
        return {"object": "list", "data": [model("omnivoice"), model("whisper-1")]}

    @app.get("/v1/models/{mid}")
    def one_model(mid: str):
        if mid not in TTS_MODELS + STT_MODELS:
            raise Err(404, f"Không có model '{mid[:60]}'", "model_not_found", "model")
        return model(mid)

    @app.get("/v1/voices")
    @app.get("/v1/audio/voices")
    def list_voices():
        d = [{"id": p["id"], "object": "voice", "name": p.get("name") or "", "language": p.get("language") or "vi",
              "default": p["id"] == api.set.get("voice")} for p in api.voices()]
        return {"object": "list", "data": d, "voices": d}

    async def body(request: Request) -> dict:
        try:
            b = json.loads((await request.body()).decode("utf-8"))
            json.dumps(b, ensure_ascii=False).encode("utf-8")       # ký tự hỏng (surrogate lẻ) -> báo sai, không để lọt vào nhật ký
        except (ValueError, RecursionError) as e:
            raise Err(400, "Nội dung phải là JSON mã UTF-8", "invalid_json") from e
        if not isinstance(b, dict):
            raise Err(400, "Nội dung phải là 1 đối tượng JSON", "invalid_json")
        return b

    def idem_key(request: Request) -> str:
        k = request.headers.get("idempotency-key", "").strip()
        if len(k) > 200:
            raise Err(400, "Idempotency-Key tối đa 200 ký tự", "invalid_value", "Idempotency-Key")
        return k

    def base(request: Request) -> str:
        return str(request.base_url).rstrip("/") + "/v1"

    async def hook(request: Request, url) -> dict | None:
        try:
            return await run_in_threadpool(api.hooks.make, url, request.scope["dy"]["ip"], base(request))
        except ValueError as e:
            raise Err(400, str(e), "invalid_webhook", "webhook_url") from e

    def accepted(request: Request, made: tuple[dict, bool]) -> Response:
        r, new = made
        v = api.view(r, base(request))
        return JSONResponse(v, 202 if new else 200, headers={"location": v["url"], "retry-after": "5"})

    @app.post("/v1/audio/speech")
    async def speech(request: Request):
        async def make(row):
            p = await run_in_threadpool(api.plan, await body(request), row)

            def reply(out):
                audio, t = out
                if not p["timestamps"]:
                    return Response(audio, media_type=FORMATS[p["format"]][0])
                return JSONResponse({"audio": base64.b64encode(audio).decode(), "format": p["format"], **_verbose(t, "speech")})
            return lambda j: api.speak(j, p), reply
        return await track(request, "Đọc", make)

    @app.post("/v1/audio/speech/jobs")
    async def speech_job(request: Request):
        async def make(row):
            b = await body(request)
            h = await hook(request, b.pop("webhook_url", None))
            return accepted(request, await run_in_threadpool(api.give_speech, request.scope["dy"]["key"], b, row, idem_key(request), h))
        return await track(request, "Đọc (việc nền)", make)

    @app.post("/v1/audio/batch/jobs")
    async def batch_job(request: Request):
        async def make(row):
            b = await body(request)
            h = await hook(request, b.pop("webhook_url", None))
            return accepted(request, await run_in_threadpool(api.give_batch, request.scope["dy"]["key"], b, row, idem_key(request), h))
        return await track(request, "Đọc hàng loạt (việc nền)", make)

    async def open_form(request: Request):
        """-> (form, file ở trường 'file')."""
        if not (request.headers.get("content-type") or "").lower().startswith("multipart/form-data"):
            raise Err(400, "Gửi dạng multipart/form-data, file âm thanh ở trường 'file'", "invalid_form")
        form = await request.form(max_files=1, max_fields=30)
        f = form.get("file")
        if not isinstance(f, UploadFile):
            raise Err(400, "Thiếu file âm thanh ở trường 'file'", "missing_file", "file")
        return form, f

    async def store(f: UploadFile, src: Path) -> tuple[int, str]:
        n, sha = 0, hashlib.sha256()
        with open(src, "wb") as out:
            while part := await f.read(1 << 20):
                n += len(part)
                sha.update(part)
                await run_in_threadpool(out.write, part)
        if not n:
            raise Err(400, "File trống", "invalid_audio", "file")
        return n, sha.hexdigest()

    async def heard_form(request: Request, src: Path, row: dict) -> tuple[dict, str, dict | None]:
        """Đọc form nghe ra chữ, chép file vào src -> (tham số, sha256 của file, webhook)."""
        form, f = await open_form(request)
        g = lambda k: str(form.get(k) or "").strip()
        if (m := g("model") or "whisper-1") not in STT_MODELS:
            raise Err(404, f"Không có model '{m[:60]}', dùng whisper-1", "model_not_found", "model")
        fmt = g("response_format") or "json"
        if fmt not in STT_FORMATS:
            raise Err(400, f"response_format phải là 1 trong: {', '.join(STT_FORMATS)}", "invalid_value", "response_format")
        if g("stream").lower() == "true":
            raise Err(400, "Không hỗ trợ stream", "unsupported_parameter", "stream")
        grain = {str(x) for x in (*form.getlist("timestamp_granularities[]"), *form.getlist("timestamp_granularities"))}
        if grain - {"word", "segment"}:
            raise Err(400, "timestamp_granularities[] phải là word hoặc segment", "invalid_value", "timestamp_granularities")
        h = await hook(request, form.get("webhook_url")) if request.url.path.endswith("/jobs") else None
        n, sha = await store(f, src)
        await form.close()
        return {"format": fmt, "language": g("language").lower() or None, "prompt": g("prompt")[:1000], "words": "word" in grain, "size": n}, sha, h

    @app.post("/v1/audio/transcriptions")
    async def transcriptions(request: Request):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)       # `tmp` nằm trong hàm việc: việc xong / bị bỏ thì tự xoá
        src = Path(tmp.name) / "in.bin"          # tên file app gửi không dùng tới

        async def make(row):
            q, *_ = await heard_form(request, src, row)
            if q["words"] and q["format"] != "verbose_json":
                raise Err(400, "Mốc từng từ cần response_format=verbose_json", "invalid_value", "timestamp_granularities")

            def reply(d: dict):
                row["note"] = f"{d['duration']:.0f} giây tiếng"
                return _transcript(d, q["format"])
            return lambda j, _keep=tmp: api.listen(j, src, q["language"], q["prompt"], words=q["words"]), reply
        return await track(request, "Nghe ra chữ", make)

    @app.post("/v1/audio/transcriptions/jobs")
    async def transcription_job(request: Request):
        async def make(row):
            idem = idem_key(request)
            api.box.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="up_", dir=api.box.root, ignore_cleanup_errors=True) as t:
                src = Path(t) / "in.bin"
                q, sha, h = await heard_form(request, src, row)
                return accepted(request, await run_in_threadpool(api.give_listen, request.scope["dy"]["key"], q,
                                                                 lambda d: shutil.move(src, d / "in.bin"), sha, idem, h))
        return await track(request, "Nghe ra chữ (việc nền)", make)

    async def file_job(request: Request, kind: str, flags: tuple, fields: tuple = ("voice", "language", "response_format")):
        async def make(row):
            idem = idem_key(request)
            api.box.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="up_", dir=api.box.root, ignore_cleanup_errors=True) as t:
                src = Path(t) / "in.bin"
                form, f = await open_form(request)
                b = {k: str(form.get(k) or "").strip() for k in fields}
                for k in flags:
                    v = str(form.get(k) or "").strip().lower()
                    if v not in ("", "true", "false", "1", "0"):
                        raise Err(400, f"{k} phải là true hoặc false", "invalid_value", k)
                    if v:
                        b[k] = v in ("true", "1")
                h = await hook(request, form.get("webhook_url"))
                size, sha = await store(f, src)
                await form.close()
                return accepted(request, await run_in_threadpool(api.give_file, request.scope["dy"]["key"], kind, b, src, sha, size,
                                                                 lambda d: shutil.move(src, d / "in.bin"), row, idem, h))
        return await track(request, KIND[kind] + " (việc nền)", make)

    @app.post("/v1/audio/voice-conversion/jobs")
    async def conversion_job(request: Request):
        return await file_job(request, "conversion", ("separate", "keep_timing"))

    @app.post("/v1/audio/isolation/jobs")
    async def isolation_job(request: Request):
        return await file_job(request, "isolation", ())

    @app.post("/v1/video/dubbing/jobs")
    async def dubbing_job(request: Request):
        return await file_job(request, "dubbing", ("subtitles",), ("voice_male", "voice_female", "original_audio"))

    def job_of(request: Request, jid: str) -> dict:
        r = api.box.get(jid, request.scope["dy"]["key"]["id"])
        if not r:
            raise Err(404, "Không có việc này: sai mã, của khoá khác, hoặc đã hết hạn 24 giờ", "job_not_found")
        return r

    def finished(request: Request, jid: str) -> dict:
        r = job_of(request, jid)
        if r["status"] != "completed":
            raise Err(409, r["error"]["message"] if r["error"] else "Việc chưa xong", "job_" + r["status"])
        return r

    @app.get("/v1/jobs")
    def jobs(request: Request, status: str = "", limit: int = 20, after: str = ""):
        rows = [r for r in api.box.all(request.scope["dy"]["key"]["id"]) if not status or r["status"] == status]
        if after:
            ids = [r["id"] for r in rows]
            if after not in ids:
                raise Err(400, "after phải là mã 1 việc trong danh sách", "invalid_value", "after")
            rows = rows[ids.index(after) + 1:]
        limit = min(100, max(1, limit))
        return {"object": "list", "data": [api.view(r, base(request), False) for r in rows[:limit]], "has_more": len(rows) > limit}

    @app.get("/v1/jobs/{jid}")
    def job(request: Request, jid: str):
        return api.view(job_of(request, jid), base(request))

    @app.get("/v1/jobs/{jid}/audio")
    def job_audio(request: Request, jid: str):
        r = finished(request, jid)
        f = api.main_file(r)
        if not f:
            raise Err(404, "Việc này không có file âm thanh chung: xem result.files, items hoặc /transcript", "no_audio")
        fmt = r["req"]["format"]
        return FileResponse(f, media_type=FORMATS[fmt][0], filename=f"{r['id']}.{fmt}")

    @app.get("/v1/jobs/{jid}/files/{name}")
    def job_file(request: Request, jid: str, name: str):
        r = job_of(request, jid)
        f = api.out_file(r, name)
        if not f:
            raise Err(404, "Việc này không có file đó (hoặc chưa xong)", "file_not_found")
        return FileResponse(f, media_type=MIMES[f.suffix[1:]], filename=f"{r['id']}-{name}")

    @app.get("/v1/jobs/{jid}/transcript")
    def job_transcript(request: Request, jid: str, format: str = ""):
        r = finished(request, jid)
        f = api.box.dir(r) / "transcript.json"
        if not f.is_file():
            raise Err(404, "Việc này không xin mốc từng từ: gửi lại với \"timestamps\": true", "no_transcript")
        fmt = format or r["req"]["format"] if r["kind"] == "transcription" else format or "verbose_json"
        if fmt not in STT_FORMATS:
            raise Err(400, f"format phải là 1 trong: {', '.join(STT_FORMATS)}", "invalid_value", "format")
        return _transcript(json.loads(f.read_text("utf-8")), fmt, r["kind"])

    @app.post("/v1/jobs/{jid}/cancel")
    def job_cancel(request: Request, jid: str):
        r = job_of(request, jid)
        api.kept_cancel(r)
        return api.view(r, base(request))

    @app.post("/v1/jobs/{jid}/retry")
    def job_retry(request: Request, jid: str):
        r = job_of(request, jid)
        api.kept_retry(r)
        return api.view(r, base(request))

    @app.delete("/v1/jobs/{jid}")
    def job_drop(request: Request, jid: str):
        r = job_of(request, jid)
        api.kept_drop(r)
        return {"id": jid, "object": "audio.job.deleted", "deleted": True}

    @app.get("/v1/openapi.json")
    def openapi(request: Request):
        from .voice_api_docs import spec
        return spec(base(request))

    from . import voice_api_eleven, voice_api_mcp
    voice_api_mcp.add(app, api)
    voice_api_eleven.add(app, api, track, body, open_form, store)
    return Door(app, api)


def _verbose(d: dict, kind: str = "transcription") -> dict:
    text = d.get("text") or " ".join(s[2] for s in d["segs"])
    return {**({"task": "transcribe"} if kind == "transcription" else {}), "language": d["language"], "duration": round(d["duration"], 2), "text": text,
            "segments": [{"id": i, "start": round(a, 2), "end": round(b, 2), "text": x} for i, (a, b, x) in enumerate(d["segs"])],
            **({"words": [{"word": w, "start": a, "end": b} for w, a, b in d["words"]]} if "words" in d else {}),
            **({"matched": d["matched"]} if "matched" in d else {})}


def subs(segs: list, ext: str) -> str:
    from . import voicelab
    with tempfile.TemporaryDirectory() as t:
        voicelab.write_subs(Path(t) / "a", segs)
        return (Path(t) / f"a.{ext}").read_text("utf-8")


def _transcript(d: dict, fmt: str, kind: str = "transcription") -> Response:
    v = _verbose(d, kind)
    if fmt == "json":
        return JSONResponse({"text": v["text"]})
    if fmt == "text":
        return PlainTextResponse(v["text"] + "\n")
    if fmt == "verbose_json":
        return JSONResponse(v)
    return PlainTextResponse(subs(d["segs"], fmt), media_type="text/vtt" if fmt == "vtt" else "application/x-subrip")
