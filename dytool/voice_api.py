"""API giọng nói cho app khác (người dùng 2026-12-22: "phần giọng nói hỗ trợ API"; thiết kế bàn với Codex).

Máy chủ uvicorn riêng trong tiến trình app (cổng 3920), kiểu OpenAI nên app dùng OpenAI SDK chỉ cần đổi base_url + khoá:
  GET  /v1/models · /v1/models/<id>
  GET  /v1/voices (= /v1/audio/voices)      giọng đã lưu
  POST /v1/audio/speech                     đọc văn bản: mp3 / opus / aac / flac / wav / pcm
  POST /v1/audio/transcriptions             nghe ra chữ: json / text / srt / vtt / verbose_json
KHÔNG đặt trong voice_server.py (3910): máy chủ đó tự tắt khi rảnh, còn API phải luôn trả lời và tự bật nó khi cần.

- Khoá Bearer bắt buộc kể cả từ máy này; chỉ lưu SHA-256 (khoá ngẫu nhiên 256 bit), hiện đủ đúng 1 lần lúc tạo.
- Mặc định 127.0.0.1; mở mạng nhà thì chỉ nhận IP mạng riêng (remote.private_ip). Không CORS: trang web trong trình duyệt không gọi được.
- 1 việc / lần (1 card đồ hoạ), chờ tối đa MAX_WAIT, đầy thì 429. Văn bản dài chia đoạn, mỗi đoạn xin card riêng (gpu.hold) nên
  edit / trang Giọng nói chen được vào giữa; app gọi ngắt kết nối thì thôi trước đoạn kế.
- Nhật ký không ghi nội dung đọc. Việc đang chạy báo qua `tasks()` -> web/activity.py (thanh dưới đáy)."""
from __future__ import annotations

import asyncio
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
import tempfile
import threading
import time
import wave
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from .remote import lan_ips, private_ip

DEFAULT_PORT = 3920
MAX_CHARS = 4096                # như OpenAI
MAX_WAIT = 5                    # số yêu cầu chờ (chưa kể việc đang làm)
MAX_JSON = 256 * 1024
MAX_AUDIO = 25 * 1024 * 1024    # như OpenAI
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
STT_FORMATS = ("json", "text", "srt", "vtt", "verbose_json")
SPEECH_KEYS = {"input", "model", "voice", "response_format", "speed", "instructions", "stream_format", "seed", "language"}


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


def split_text(text: str, language: str = "vi", limit: int = CHUNK) -> list[tuple[str, float]]:
    """-> [(đoạn, giây lặng sau đoạn)]. Tiếng Việt: số đổi thành chữ (vi_numbers). Ký hiệu trong ngoặc vuông giữ nguyên, không bị cắt."""
    keep: list[str] = []

    def mask(m):
        keep.append(m.group(0))
        return chr(0xE000 + len(keep) - 1)          # MAX_CHARS < 6400 ô vùng riêng của Unicode
    text = _MARK.sub(mask, re.sub("[\ue000-\uf8ff]", "", text))
    if language == "vi":
        from .vi_numbers import spoken
        text = spoken(text)
    back = lambda s: re.sub("[\ue000-\uf8ff]", lambda m: keep[ord(m.group(0)) - 0xE000], s)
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


def read_time(text: str, language: str = "vi") -> float | None:
    """Giây cần để đọc 1 đoạn tiếng Việt. Không gửi `duration` thì OmniVoice tự ước lượng thiếu -> NUỐT cả câu (giọng Trúc Ly mất câu
    ở 3 / 4 lần thử, có duration thì 0 / 4). None = để máy chủ tự tính (tiếng khác; câu ngắn đã có voice_server.short_duration)."""
    if language != "vi":
        return None
    import unicodedata
    from . import phrasing
    extra = sum(min(10.0, float(n.replace(",", ".")) / (1000 if u.lower() == "ms" else 1))
                for n, u in re.findall(r"\[pause\s+(\d+(?:[.,]\d+)?)\s*(ms|s)\]", text, re.I))
    t = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)        # [[từ|cách đọc]]: đọc phần sau
    marks = re.findall(r"\[[^\]\n]{1,40}\]", t)
    extra += 0.8 * sum(not m.lower().startswith("[pause") for m in marks)        # [laughter]…
    t = re.sub(r"\s+", " ", re.sub(r"\[[^\]\n]{1,40}\]", " ", t)).strip()
    words = re.findall(r"[^\W\d_]+", t)
    if len(words) <= 12:
        return None
    for w in words:                     # từ nước ngoài nhiều âm tiết, chữ viết tắt đọc từng chữ cái
        plain = "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
        n = len(w) if w.isupper() and 2 <= len(w) <= 5 and w.isascii() else len(re.findall(r"[aeiouy]+", plain.lower()))
        extra += max(0, n - 1) / phrasing.ARTIC_RATE
    return phrasing.natural_duration(t) + extra


def wav_pcm(data: bytes) -> bytes:
    with wave.open(io.BytesIO(data)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (SR, 1, 2):
            raise ValueError("định dạng tiếng lạ")
        return w.readframes(w.getnframes())


def encode(pcm: bytes, fmt: str, effect: str = "broadcast", tempo: float = 1.0) -> bytes:
    """PCM 16 bit 24 kHz mono -> định dạng xin. Lỗi thì ném, không bao giờ trả WAV dán nhãn mp3. Ghi ra file (không qua ống): đầu file
    wav / flac cần quay lại ghi độ dài."""
    from .voice_server import EFFECTS
    af = ",".join(x for x in (EFFECTS.get(effect) or "", f"atempo={tempo:.4f}" if abs(tempo - 1) > 0.001 else "") if x)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "pipe:0",
                            *(["-af", af] if af else []), "-ac", "1", *FORMATS[fmt][1], str(out)], input=pcm, capture_output=True, timeout=600)
        if r.returncode or not out.is_file() or not out.stat().st_size:
            raise RuntimeError(f"FFmpeg: {r.stderr.decode('utf-8', 'replace')[-300:]}")
        return out.read_bytes()


# ---------------------------------------------------------------- máy chủ

class Job:
    def __init__(self, key: dict, what: str, fn):
        self.id, self.key, self.what, self.fn = secrets.token_hex(6), key, what, fn
        self.at, self.started, self.detail = time.time(), 0.0, ""
        self.done, self.total = 0, 0
        self.cancel, self.finished = threading.Event(), threading.Event()
        self.why = ""                   # lý do huỷ (bấm Huỷ / thu hồi khoá / tắt API)
        self.result, self.error = None, None

    def check(self) -> None:
        if self.cancel.is_set():
            raise Gone()

    def stop(self, why: str) -> None:
        self.why = self.why or why
        self.cancel.set()


class VoiceApi:
    def __init__(self, cfg: dict, data: Path):
        self.cfg = cfg
        self.file, self.log_file = data / "voice_api.json", data / "voice_api_log.json"
        self._lock = threading.RLock()
        self._cv = threading.Condition(self._lock)
        self._wait: collections.deque[Job] = collections.deque()
        self._cur: Job | None = None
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

    def new_key(self, name: str) -> str:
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
                              "tail": token[-4:], "created": int(time.time()), "used": 0})
            self.save()
        return token

    def drop_key(self, kid: str) -> str:
        with self._lock:
            k = next((x for x in self.keys if x["id"] == kid), None)
            if not k:
                return ""
            self.save(keys=[x for x in self.keys if x["id"] != kid])
            for j in self.jobs():
                if j.key["id"] == kid:
                    j.stop("Khoá API đã bị thu hồi")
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
            return [*([self._cur] if self._cur else []), *self._wait]

    def cancel_job(self, jid: str) -> None:
        for j in self.jobs():
            if j.id == jid:
                j.stop("Đã huỷ trong dytool")

    def tasks(self) -> dict:
        """Cùng dạng với _vs_tasks của trang Giọng nói (web/activity.py đọc)."""
        with self._lock:
            out = {f"api-{i}": r for i, r in enumerate(self.recent)}
            if j := self._cur:
                n = len(self._wait)
                out["api"] = {"state": "run", "label": f"API · {j.key['name']}", "at": j.started, "done": j.done, "total": j.total,
                              "detail": (j.detail or j.what) + (f" · {n} chờ" if n else "")}
        return out

    # ----- hàng chờ: 1 luồng làm lần lượt -----
    def submit(self, key: dict, what: str, fn) -> Job:
        with self._cv:                  # khoá bị thu hồi / API vừa tắt lúc app còn đang gửi nội dung
            if not self._srv:
                raise Err(503, "API đã tắt", "cancelled")
            if not any(k["id"] == key["id"] for k in self.keys):
                raise Err(401, "Khoá API đã bị thu hồi", "invalid_api_key")
            if len(self._wait) >= MAX_WAIT:
                raise Err(429, f"dytool đang bận: đã có {MAX_WAIT} yêu cầu chờ, thử lại sau", "queue_full")
            j = Job(key, what, fn)
            self._wait.append(j)
            if not (self._thread and self._thread.is_alive()):
                self._thread = threading.Thread(target=self._loop, daemon=True, name="voice-api-jobs")
                self._thread.start()
            self._cv.notify()
        return j

    def _loop(self) -> None:
        from . import progress
        while True:
            with self._cv:
                while not self._wait:
                    self._cv.wait()
                j = self._cur = self._wait.popleft()
                j.started = time.time()
            # hàm dùng chung với worker (dub, gpu) báo tiến độ qua progress: ở luồng này ghi vào việc của API, không đè lên việc edit
            progress.divert(lambda text, _j=j: setattr(_j, "detail", text))
            try:
                j.check()
                j.result = j.fn(j)
            except BaseException as e:      # noqa: BLE001 — chuyển cho yêu cầu đang chờ
                j.error = e
            with self._lock:
                self._cur = None
                if not isinstance(j.error, Gone):
                    self.recent = [{"state": "err" if j.error else "ok", "label": f"API · {j.key['name']}", "at": time.time(),
                                    "msg": str(j.error or "")[:200]}, *self.recent[:2]]
            j.finished.set()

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

    def find_voice(self, v) -> dict:
        if isinstance(v, dict):         # OpenAI: {"id": "voice_…"}
            v = v.get("id")
        if not isinstance(v, str) or not v.strip():
            raise Err(400, "Thiếu voice: tên hoặc mã 1 giọng đã lưu, hay 'default'", "missing_voice", "voice")
        v, items = v.strip(), self.voices()
        p = next((x for x in items if x.get("id") == v), None) or next((x for x in items if (x.get("name") or "").lower() == v.lower()), None)
        if p is None and v.lower() in OPENAI_VOICES:
            p = next((x for x in items if x.get("id") == self.set.get("voice")), None)
            if p is None:
                raise Err(400, f"Giọng '{v}' cần Giọng mặc định: chọn ở dytool › Giọng nói › API", "default_voice_not_set", "voice")
        if p is None:
            raise Err(400, f"Không có giọng '{v[:60]}'. Danh sách giọng: GET /v1/voices", "voice_not_found", "voice")
        return p

    # ----- việc -----
    def speak(self, j: Job, chunks: list, prof: dict, language: str, seed: int, speed: float, fmt: str, style: dict | None) -> bytes:
        import httpx
        from . import services, voice_brief
        from .dub import DubError, VoiceStudio

        class Reader(VoiceStudio):
            def _post_waiting(self, body):      # chờ hẳn 1 đoạn: bỏ ngang thì card đồ hoạ được nhả trong khi model vẫn đang đọc
                return self.http.post(self.api + "/v1/audio/speech", json=body)
        vs = Reader(self.cfg.get("edit", {}).get("dub", {}))
        base = min(2.0, max(0.5, speed))        # model tự đọc nhanh / chậm trong khoảng này, phần còn lại FFmpeg
        j.total, pcm = len(chunks) if len(chunks) > 1 else 0, []        # 1 đoạn: không rõ còn bao lâu, đừng ghi 0 %
        try:
            for i, (text, gap) in enumerate(chunks):
                j.check()
                j.done, j.detail = i, f"Đọc đoạn {i + 1}/{len(chunks)}" if len(chunks) > 1 else "Đọc văn bản"
                body = {"model": "omnivoice", "voice": prof["id"], "input": text, "language": language, "seed": seed}
                if d := read_time(text, language):
                    body["duration"] = round(d / base, 2)
                elif base != 1:
                    body["speed"] = base
                if style:
                    body.update(voice_brief.gen_params(style))
                r = vs._speech(body)
                if r.status_code != 200:
                    try:
                        msg = r.json().get("detail")
                    except ValueError:
                        msg = r.text
                    raise Err(400 if r.status_code == 400 else 500, f"Giọng nói báo lỗi: {str(msg)[:300]}", "speech_failed")
                pcm.append(wav_pcm(r.content) + b"\0\0" * int(SR * gap))
        except (DubError, httpx.HTTPError) as e:
            raise Err(503, str(e)[:300], "voice_server_unavailable") from e
        finally:
            vs.http.close()
            services.vs_touch()
        j.check()
        j.done, j.detail = j.total, "Đổi định dạng"
        return encode(b"".join(pcm), fmt, (style or {}).get("effect") or "broadcast", speed / base)

    def listen(self, j: Job, src: Path, language: str | None, prompt: str | None) -> dict:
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
            src.unlink(missing_ok=True)
        j.check()
        total = len(pcm) / 16000
        if total < 0.1:
            raise bad
        if total > MAX_AUDIO_S:
            raise long
        j.total = max(1, int(total))
        try:
            it, info = subtitles._whisper("small").transcribe(pcm, language=language, vad_filter=True, initial_prompt=prompt or None)
        except ValueError as e:
            raise Err(400, f"Ngôn ngữ '{language}' không hợp lệ (mã 2 chữ, ví dụ vi, en)", "invalid_language", "language") from e
        segs = []
        for s in it:
            j.check()
            if s.text.strip():
                segs.append((s.start, s.end, s.text.strip()))
            j.done = min(j.total, int(s.end))
        return {"language": info.language, "duration": total, "segs": segs}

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
        if not srv.started:
            self.error = "Máy chủ API không khởi động được"
        return srv.started

    def stop(self) -> None:
        with self._lock:
            s, self._srv = self._srv, None
            for j in self.jobs():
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
        elif (key := self.api.auth(h.get("authorization", ""))) is None:
            sent = bool(h.get("authorization"))
            self.api.note({"at": time.time(), "status": 401, "ip": ip, "key": "", "what": "Sai khoá" if sent else "Thiếu khoá"})
            await asyncio.sleep(0.4)
            err = Err(401, "Khoá API sai hoặc đã thu hồi" if sent else "Thiếu khoá API: gửi header 'Authorization: Bearer <khoá>'",
                      "invalid_api_key")
        limit = MAX_AUDIO + 64 * 1024 if scope["path"].endswith("/transcriptions") else MAX_JSON
        big = Err(413, f"Nội dung gửi lên quá lớn (tối đa {'25 MB' if limit > MAX_JSON else '256 KB'})", "request_too_large")
        size = h.get("content-length", "")
        if err is None and size.isdecimal() and int(size) > limit:
            err = big
        if err:
            return await err.response()(scope, receive, out)
        got = 0

        async def rcv():                # gửi từng khúc không ghi độ dài: đếm khi đọc
            nonlocal got
            m = await receive()
            got += len(m.get("body", b""))
            if got > limit:
                raise big
            return m
        await self.app({**scope, "dy": {"key": key, "ip": ip}}, rcv, out)


def build_app(api: VoiceApi):
    app = FastAPI(title="dytool voice API", docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(Err)
    async def _err(_r, e: Err):
        return e.response()

    @app.exception_handler(HTTPException)
    async def _http(_r, e: HTTPException):
        msg = {404: "Không có đường dẫn này. API có: /v1/models, /v1/voices, /v1/audio/speech, /v1/audio/transcriptions",
               405: "Sai phương thức (GET / POST)"}.get(e.status_code, str(e.detail))
        return Err(e.status_code, msg, "not_found" if e.status_code == 404 else "").response()

    async def track(request: Request, what: str, make):
        """Chạy việc + ghi 1 dòng nhật ký. make(row) kiểm tra yêu cầu rồi trả (hàm việc, hàm dựng Response)."""
        dy, t0 = request.scope["dy"], time.time()
        row = {"at": t0, "key": dy["key"]["name"], "ip": dy["ip"], "what": what, "status": 200}
        try:
            fn, reply = await make(row)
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

    @app.post("/v1/audio/speech")
    async def speech(request: Request):
        async def make(row):
            from . import services, voice_brief, vs_api
            try:
                b = json.loads((await request.body()).decode("utf-8"))
                json.dumps(b, ensure_ascii=False).encode("utf-8")       # ký tự hỏng (surrogate lẻ) -> báo sai, không để lọt vào nhật ký
            except (ValueError, RecursionError) as e:
                raise Err(400, "Nội dung phải là JSON mã UTF-8", "invalid_json") from e
            if not isinstance(b, dict):
                raise Err(400, "Nội dung phải là 1 đối tượng JSON", "invalid_json")
            text = b.get("input")
            if not isinstance(text, str) or not re.search(r"\w", re.sub(r"(?<!\[)\[[^\[\]\n]{1,40}\]", " ", text)):
                raise Err(400, "Thiếu input: văn bản cần đọc", "missing_input", "input")
            row["chars"] = len(text)
            if len(text) > MAX_CHARS:
                raise Err(400, f"input dài {len(text)} ký tự, tối đa {MAX_CHARS}: chia nhỏ rồi gọi nhiều lần", "string_above_max_length", "input")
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
            seed = b.get("seed")
            if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2 ** 31):
                raise Err(400, "seed phải là số nguyên không âm", "invalid_value", "seed")
            prof = await run_in_threadpool(api.find_voice, b.get("voice", "default"))
            row["voice"] = prof.get("name") or prof["id"]
            lang = str(b.get("language") or prof.get("language") or "vi")
            if lang not in vs_api.LANG_NAMES:
                raise Err(400, f"Không có ngôn ngữ '{lang[:20]}'", "invalid_language", "language")
            if vs_api._is_local(api.cfg) and not services.vs_model_ready():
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
            chunks = split_text(text, lang)
            return (lambda j: api.speak(j, chunks, prof, lang, int(seed), float(speed), fmt, style),
                    lambda audio: Response(audio, media_type=FORMATS[fmt][0]))
        return await track(request, "Đọc", make)

    @app.post("/v1/audio/transcriptions")
    async def transcriptions(request: Request):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)       # `tmp` nằm trong hàm việc: việc xong / bị bỏ thì tự xoá
        src = Path(tmp.name) / "in.bin"          # tên file app gửi không dùng tới

        async def make(row):
            if not (request.headers.get("content-type") or "").lower().startswith("multipart/form-data"):
                raise Err(400, "Gửi dạng multipart/form-data, file âm thanh ở trường 'file'", "invalid_form")
            form = await request.form(max_files=1, max_fields=30)
            f = form.get("file")
            if not isinstance(f, UploadFile):
                raise Err(400, "Thiếu file âm thanh ở trường 'file'", "missing_file", "file")
            g = lambda k: str(form.get(k) or "").strip()
            if (m := g("model") or "whisper-1") not in STT_MODELS:
                raise Err(404, f"Không có model '{m[:60]}', dùng whisper-1", "model_not_found", "model")
            fmt = g("response_format") or "json"
            if fmt not in STT_FORMATS:
                raise Err(400, f"response_format phải là 1 trong: {', '.join(STT_FORMATS)}", "invalid_value", "response_format")
            if g("stream").lower() == "true":
                raise Err(400, "Không hỗ trợ stream", "unsupported_parameter", "stream")
            if "word" in form.getlist("timestamp_granularities[]"):
                raise Err(400, "Chỉ có mốc giờ theo câu (segment)", "unsupported_parameter", "timestamp_granularities")
            lang, prompt, n = g("language").lower() or None, g("prompt")[:1000], 0
            with open(src, "wb") as out:
                while part := await f.read(1 << 20):
                    n += len(part)
                    out.write(part)
            await form.close()
            if not n:
                raise Err(400, "File trống", "invalid_audio", "file")

            def reply(d: dict):
                row["note"] = f"{d['duration']:.0f} giây tiếng"
                return _transcript(d, fmt)
            return lambda j, _keep=tmp: api.listen(j, src, lang, prompt), reply
        return await track(request, "Nghe ra chữ", make)

    return Door(app, api)


def _transcript(d: dict, fmt: str) -> Response:
    segs = d["segs"]
    text = " ".join(s[2] for s in segs)
    if fmt == "json":
        return JSONResponse({"text": text})
    if fmt == "text":
        return PlainTextResponse(text + "\n")
    if fmt == "verbose_json":
        return JSONResponse({"task": "transcribe", "language": d["language"], "duration": round(d["duration"], 2), "text": text,
                             "segments": [{"id": i, "start": round(a, 2), "end": round(b, 2), "text": x} for i, (a, b, x) in enumerate(segs)]})
    from . import voicelab
    with tempfile.TemporaryDirectory() as t:
        voicelab.write_subs(Path(t) / "a", segs)
        return PlainTextResponse((Path(t) / f"a.{fmt}").read_text("utf-8"), media_type="text/vtt" if fmt == "vtt" else "application/x-subrip")
