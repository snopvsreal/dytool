"""Tra Voice ID ElevenLabs (tab Theo Voice ID) — CHỈ đọc thông tin giọng + bản thu gốc người dùng tự tải lên.

- `lookup(cfg, vid)` = GET /v1/voices/{voice_id} đúng ID đó (API key: nhập ở Cài đặt › Dịch & lồng tiếng -> data/elevenlabs.json;
  không có thì config.yaml `elevenlabs.api_key`, rồi biến môi trường ELEVENLABS_API_KEY) -> tên giọng, loại, có phải giọng của chính tài khoản không.
- Mẫu được phép đưa sang OmniVoice: **chỉ** bản thu gốc (`samples`) của giọng nhân bản do CHÍNH tài khoản tạo
  (`is_owner` = true, loại cloned / professional) — đó là ghi âm người dùng tự tải lên ElevenLabs. Giọng có sẵn (premade),
  giọng thư viện / người khác chia sẻ, giọng thiết kế (generated): KHÔNG lấy mẫu, kể cả `preview_url` (âm thanh ElevenLabs
  tạo ra bằng giọng của người lồng tiếng, điều khoản chỉ cho dùng trên ElevenLabs) -> hiện tên, xin bản thu được phép.
  Không bao giờ tự thay bằng giọng khác.
- KHÔNG gửi văn bản cần đọc sang ElevenLabs, KHÔNG gọi endpoint TTS — đọc luôn bằng OmniVoice trên máy.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
KEY_FILE = ROOT / "data" / "elevenlabs.json"
KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{20,128}$")   # key ElevenLabs: sk_ + hex (bản cũ: 32 hex)
API = "https://api.elevenlabs.io"
EL_ID_RE = re.compile(r"^[A-Za-z0-9]{20}$")      # Voice ID ElevenLabs: 20 ký tự chữ + số
OWN_KINDS = ("cloned", "professional")
_cache: dict[str, tuple[float, dict]] = {}
_lock = threading.Lock()


class ELError(Exception):
    pass


def looks_like_id(vid: str) -> bool:
    return bool(EL_ID_RE.match(vid or ""))


def _conf(cfg: dict) -> dict:
    c = (cfg or {}).get("elevenlabs") or {}
    return c if isinstance(c, dict) else {}


def saved_key() -> str:
    """Key nhập ở trang Cài đặt (data/elevenlabs.json — data/ không lên git, không phục vụ tĩnh)."""
    try:
        return str(json.loads(KEY_FILE.read_text(encoding="utf-8-sig")).get("api_key") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def set_key(key: str) -> None:
    """Lưu key ("" = xoá). Đổi key -> bỏ kết quả tra cứu cũ (giọng thấy được tuỳ tài khoản)."""
    key = (key or "").strip()
    if key and not KEY_RE.match(key):
        raise ELError("API key không đúng dạng — chép lại nguyên key từ ElevenLabs (Developers › API Keys), thường bắt đầu bằng sk_")
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if key:
        KEY_FILE.write_text(json.dumps({"api_key": key}), encoding="utf-8")
    else:
        KEY_FILE.unlink(missing_ok=True)
    with _lock:
        _cache.clear()


def key_source(cfg: dict) -> str:
    """Key đang dùng lấy từ đâu: app / config / env / "" (chưa có)."""
    if saved_key():
        return "app"
    if str(_conf(cfg).get("api_key") or "").strip():
        return "config"
    return "env" if os.environ.get("ELEVENLABS_API_KEY", "").strip() else ""


def masked(key: str) -> str:
    return (key[:3] + "…" + key[-4:]) if len(key) > 10 else "…"


def api_key(cfg: dict) -> str:
    return (saved_key() or str(_conf(cfg).get("api_key") or "")
            or os.environ.get("ELEVENLABS_API_KEY", "")).strip()


def check_key(cfg: dict) -> str:
    """Thử key: GET /v1/voices (chỉ đọc danh sách giọng, quyền voices_read). Trả câu kết quả, lỗi -> ELError."""
    d = _get(cfg, "/v1/voices").json()
    n = len(d.get("voices") or []) if isinstance(d, dict) else 0
    return f"Key dùng được — tài khoản thấy {n} giọng"


def _base(cfg: dict) -> str:
    return str(_conf(cfg).get("api_base") or API).rstrip("/")


def _get(cfg: dict, path: str, timeout: float = 15.0) -> httpx.Response:
    key = api_key(cfg)
    if not key:
        raise ELError("Chưa có API key ElevenLabs — nhập ở Cài đặt › Dịch & lồng tiếng › ElevenLabs, rồi thử lại")
    try:
        r = httpx.get(_base(cfg) + path, headers={"xi-api-key": key}, timeout=timeout)
    except httpx.TimeoutException as e:
        raise ELError("ElevenLabs trả lời quá lâu — kiểm tra mạng rồi thử lại") from e
    except httpx.HTTPError as e:
        raise ELError(f"Không kết nối được ElevenLabs: {e}") from e
    if r.status_code == 401:
        raise ELError("ElevenLabs từ chối API key (401) — key sai, hết hạn hoặc thiếu quyền đọc giọng (voices_read)")
    if r.status_code in (400, 404, 422):
        msg = ""
        try:
            d = r.json().get("detail")
            msg = d.get("message") if isinstance(d, dict) else str(d or "")
        except ValueError:
            pass
        raise ELError(f"ElevenLabs không tìm thấy Voice ID này với API key hiện tại ({r.status_code}"
                      f"{': ' + msg if msg else ''})")
    if r.status_code >= 400:
        raise ELError(f"ElevenLabs lỗi {r.status_code}: {r.text[:200]}")
    return r


def lookup(cfg: dict, vid: str, fresh: bool = False) -> dict:
    """Thông tin 1 Voice ID (nhớ 10 phút). Trả {id, name, category, is_owner, samples, usable, reason}."""
    with _lock:
        hit = _cache.get(vid)
    if hit and not fresh and time.time() - hit[0] < 600:
        return hit[1]
    d = _get(cfg, f"/v1/voices/{vid}").json()
    if not isinstance(d, dict) or d.get("voice_id") not in (None, vid):
        raise ELError("ElevenLabs trả về giọng khác ID đã hỏi — không dùng")
    cat = str(d.get("category") or "")
    owner = d.get("is_owner") is True
    samples = [s for s in (d.get("samples") or []) if isinstance(s, dict) and s.get("sample_id")]
    if owner and cat in OWN_KINDS and samples:
        usable, reason = True, f"Giọng nhân bản của chính tài khoản bạn — dùng {len(samples)} bản thu gốc bạn đã tải lên"
    elif owner and cat in OWN_KINDS:
        usable, reason = False, "Giọng của bạn nhưng ElevenLabs không trả bản thu gốc nào"
    elif cat == "premade":
        usable, reason = False, "Giọng có sẵn của ElevenLabs — chỉ được dùng trên ElevenLabs, không lấy mẫu sang model khác"
    elif cat == "generated":
        usable, reason = False, "Giọng thiết kế trên ElevenLabs — âm thanh do ElevenLabs tạo, không lấy làm mẫu cho model khác"
    else:
        usable, reason = False, ("Giọng thư viện / người khác chia sẻ — giấy phép chỉ cho dùng trên ElevenLabs, "
                                 "không lấy mẫu (kể cả preview) sang model khác")
    info = {"id": vid, "name": str(d.get("name") or vid), "category": cat or "?", "is_owner": owner,
            "samples": samples, "usable": usable, "reason": reason}
    with _lock:
        _cache[vid] = (time.time(), info)
    return info


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _cut_point(p: Path, lo: float = 6.0, hi: float = 12.0) -> float:
    """Chỗ lặng gần nhất trong [lo, hi] giây để cắt mẫu không đứt giữa chữ (không có thì hi)."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-t", str(hi + 2),
                        "-af", "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"], capture_output=True, text=True)
    best = 0.0
    for m in re.finditer(r"silence_start: ([0-9.]+)", r.stderr):
        t = float(m.group(1))
        if lo <= t <= hi:
            best = t
    return best + 0.15 if best else hi


def fetch_sample(cfg: dict, info: dict) -> tuple[bytes, str]:
    """Bản thu gốc (chỉ khi info['usable']) -> wav mono 24 kHz ≤ 12 giây cho OmniVoice. Trả (wav, tên file).
    Mẫu dài hơn làm card 4 GB tràn VRAM (đo: mẫu 22 s -> 7 GB, rơi sang CPU ~10 phút / câu) mà không giống hơn."""
    if not info.get("usable"):
        raise ELError(info.get("reason") or "Giọng này không có mẫu được phép dùng")
    # bản dài nhất đủ dùng: đoạn đầu của nó là đủ (OmniVoice cần 5–30 s)
    s = max(info["samples"], key=lambda x: x.get("size_bytes") or 0)
    raw = _get(cfg, f"/v1/voices/{info['id']}/samples/{s['sample_id']}/audio", timeout=60).content
    if not raw:
        raise ELError("Bản thu gốc trên ElevenLabs trống")
    with tempfile.TemporaryDirectory() as td:
        src, wav = Path(td) / "src.bin", Path(td) / "ref.wav"
        src.write_bytes(raw)
        cut = _cut_point(src) if _dur(src) > 13 else 13
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{cut:.2f}", "-ac", "1",
                            "-ar", "24000", "-af", "loudnorm=I=-20:TP=-2", str(wav)], capture_output=True, text=True)
        if r.returncode or not wav.exists():
            raise ELError(f"Không đọc được bản thu gốc: {r.stderr[-200:]}")
        if _dur(wav) < 3:
            raise ELError("Bản thu gốc quá ngắn (< 3 giây) — tải lên bản thu dài hơn")
        return wav.read_bytes(), f"{info['id']}.wav"
