"""Bản thu mẫu cho nhân bản giọng (tab Theo Voice ID): tải từ URL người dùng đưa + chuẩn hoá thành mẫu tham chiếu OmniVoice.

- `fetch_url(url)`: http/https, ≤ 25 MB, không tải máy trong mạng nội bộ. Âm thanh do dịch vụ giọng nói thương mại lưu
  (`hosted_voice_service`: bản nghe thử / bản đọc trên máy chủ của họ) bị từ chối — đó không phải bản thu người dùng có
  quyền dùng làm mẫu (người dùng hỏi nhiều lần 2026-11-30, giữ nguyên).
- `to_ref_wav(raw, name)`: wav mono 24 kHz ≤ ~12 giây, cắt ở chỗ lặng, chuẩn hoá âm lượng. Mẫu dài hơn làm card 4 GB tràn
  VRAM (đo: mẫu 22 s -> 7 GB, rơi sang CPU ~10 phút / câu) mà không giống hơn.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx

MAX_SAMPLE = 25 * 1024 * 1024


class SampleError(Exception):
    pass


def dur(p: Path) -> float:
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


def to_ref_wav(raw: bytes, name: str) -> tuple[bytes, str]:
    """Audio bất kỳ -> (wav mono 24 kHz ≤ ~12 giây, tên file) — mẫu tham chiếu OmniVoice."""
    with tempfile.TemporaryDirectory() as td:
        src, wav = Path(td) / "src.bin", Path(td) / "ref.wav"
        src.write_bytes(raw)
        cut = _cut_point(src) if dur(src) > 13 else 13
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{cut:.2f}", "-ac", "1",
                            "-ar", "24000", "-af", "loudnorm=I=-20:TP=-2", str(wav)], capture_output=True, text=True)
        if r.returncode or not wav.exists():
            raise SampleError(f"Không đọc được audio mẫu (không phải file âm thanh?): {r.stderr[-200:]}")
        if dur(wav) < 3:
            raise SampleError("Audio mẫu quá ngắn (< 3 giây) — dùng bản thu dài hơn")
        return wav.read_bytes(), f"{name}.wav"


def hosted_voice_service(url: str) -> bool:
    """Âm thanh nằm trên máy chủ của dịch vụ giọng nói thương mại (bản nghe thử / bản đọc giọng của họ)."""
    u = urlsplit(url)
    host, path = (u.hostname or "").lower(), u.path.lower()
    return ("elevenlabs" in host or "eleven-public" in path or "eleven-" in path[:16]
            or (host.endswith("googleapis.com") and "/voices/" in path and "eleven" in path))


def fetch_url(url: str) -> bytes:
    import ipaddress
    url = (url or "").strip()
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise SampleError("URL mẫu phải bắt đầu bằng http:// hoặc https://")
    if hosted_voice_service(url):
        raise SampleError("Đây là âm thanh do dịch vụ giọng nói lưu (bản nghe thử / bản đọc của giọng trên dịch vụ đó) — "
                          "không dùng làm mẫu nhân bản. Dùng URL bản thu gốc bạn có quyền dùng")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            raise SampleError("URL mẫu trỏ vào máy trong mạng nội bộ — không tải")
    except ValueError:
        if host == "localhost" or host.endswith(".local"):
            raise SampleError("URL mẫu trỏ vào máy trong mạng nội bộ — không tải")
    try:
        with httpx.stream("GET", url, timeout=60, follow_redirects=True,
                          headers={"User-Agent": "Mozilla/5.0 dytool"}) as r:
            if hosted_voice_service(str(r.url)):
                raise SampleError("URL chuyển hướng sang âm thanh do dịch vụ giọng nói lưu — không dùng làm mẫu")
            if r.status_code >= 400:
                raise SampleError(f"Không tải được URL mẫu (GET → HTTP {r.status_code})")
            buf = bytearray()
            for chunk in r.iter_bytes():
                buf += chunk
                if len(buf) > MAX_SAMPLE:
                    raise SampleError("File mẫu quá lớn (> 25 MB) — dùng đoạn 5–30 giây")
    except httpx.HTTPError as e:
        raise SampleError(f"Không tải được URL mẫu: {e}") from e
    if not buf:
        raise SampleError("URL mẫu trả về file trống")
    return bytes(buf)
