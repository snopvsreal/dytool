"""Nhập giọng mẫu từ link video (Giọng nói › Giọng đã lưu › Nhập từ link).

Luồng 1 lần, người dùng tự làm từng bước: dán 1 link (video của chính họ / giọng đã được cấp phép) -> chọn đoạn 5–15 s
-> yt-dlp tải đúng đoạn đó -> ffmpeg cắt + đổi sang wav mono 24 kHz -> (tuỳ chọn) Demucs bỏ nhạc nền -> nghe lại ->
tick xác nhận quyền sử dụng giọng -> lưu thành giọng đã lưu (POST /profiles, máy chủ gọi create_voice_clone_prompt).
Không có tìm kiếm / quét hàng loạt: mỗi lần 1 link, không nhận danh sách phát. Xác nhận quyền được ghi vào
data/voice/consent.json kèm link + giờ.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

MIN_S, MAX_S = 3.0, 20.0         # đoạn mẫu nên 5–15 s; cho phép 3–20 s
DEFAULT_S = 10.0
MAX_FULL_MIN = 30                # trang không tải được 1 đoạn -> chỉ tải cả video nếu ≤ 30 phút
URL_RE = re.compile(r"^https?://[^\s<>\"']{4,500}$", re.I)


class ImportError_(Exception):
    pass


def parse_time(s: str) -> float:
    """"1:23" / "01:02:03" / "83" / "83.5" -> giây."""
    s = (s or "").strip().replace(",", ".")
    if not s:
        return 0.0
    if not re.fullmatch(r"\d{1,3}(:\d{1,2}){0,2}(\.\d+)?", s):
        raise ImportError_("Thời điểm bắt đầu viết dạng 1:23 hoặc số giây")
    t = 0.0
    for part in s.split(":"):
        t = t * 60 + float(part)
    return t


def _ydl_opts(work: Path, **extra) -> dict:
    return {"quiet": True, "no_warnings": True, "noplaylist": True, "playlist_items": "1",
            "outtmpl": str(work / "src.%(ext)s"), "format": "bestaudio/best", "socket_timeout": 30,
            "retries": 2, "noprogress": True, "overwrites": True, **extra}


def probe(url: str) -> dict:
    """Thông tin video (không tải): tiêu đề, kênh, độ dài. Link lạ / danh sách phát -> lỗi."""
    import yt_dlp
    url = (url or "").strip()
    if not URL_RE.match(url):
        raise ImportError_("Dán 1 link video bắt đầu bằng http:// hoặc https://")
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True, "skip_download": True,
                               "socket_timeout": 30}) as y:
            info = y.extract_info(url, download=False)
    except Exception as e:
        raise ImportError_(f"Không đọc được link này: {_short(e)}")
    if info.get("_type") == "playlist":
        raise ImportError_("Đây là danh sách phát — dán link của 1 video")
    return {"url": url, "title": (info.get("title") or "")[:200], "uploader": (info.get("uploader") or
            info.get("channel") or "")[:100], "duration": float(info.get("duration") or 0),
            "page": info.get("webpage_url") or url}


def _short(e: Exception) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "").strip()
    return msg.splitlines()[0][:240] if msg else type(e).__name__


MAX_MEDIA_MIN = 60             # tải cả video (Lồng tiếng video / Đổi giọng từ link): tối đa 60 phút


def download_media(url: str, work: Path, video: bool = True, note=lambda s: None) -> tuple[Path, dict]:
    """Tải cả 1 video (≤ 1080p, mp4) hoặc chỉ tiếng từ link -> work/src.<đuôi>. Trả (file, thông tin)."""
    import yt_dlp
    work.mkdir(parents=True, exist_ok=True)
    for p in work.glob("src.*"):
        p.unlink(missing_ok=True)
    note("Đang đọc thông tin video…")
    info = probe(url)
    if info["duration"] > MAX_MEDIA_MIN * 60:
        raise ImportError_(f"Video dài hơn {MAX_MEDIA_MIN} phút — dùng video ngắn hơn")
    note("Đang tải video…" if video else "Đang tải âm thanh…")
    extra = {"format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b",
             "merge_output_format": "mp4"} if video else {}
    try:
        with yt_dlp.YoutubeDL(_ydl_opts(work, **extra)) as y:
            y.download([info["url"]])
    except Exception as e:
        raise ImportError_(f"Không tải được: {_short(e)}")
    got = next((p for p in sorted(work.glob("src.*")) if p.suffix not in (".part", ".ytdl")), None)
    if not got or got.stat().st_size < 2000:
        raise ImportError_("Không tải được từ link này")
    return got, info


def fetch(url: str, start: float, length: float, work: Path, separate: bool = False, stop=lambda: False,
          note=lambda s: None) -> tuple[Path, dict]:
    """Tải đoạn [start, start + length] của 1 video -> work/mau.wav (mono 24 kHz). Trả (file, thông tin video)."""
    import yt_dlp
    from yt_dlp.utils import download_range_func
    length = max(MIN_S, min(MAX_S, float(length or DEFAULT_S)))
    start = max(0.0, float(start or 0))
    work.mkdir(parents=True, exist_ok=True)
    for p in work.glob("src.*"):
        p.unlink(missing_ok=True)
    note("Đang đọc thông tin video…")
    info = probe(url)
    dur = info["duration"]
    if dur and start >= dur:
        raise ImportError_(f"Video chỉ dài {int(dur // 60)}:{int(dur % 60):02d} — chọn thời điểm bắt đầu nhỏ hơn")
    if dur:
        length = min(length, dur - start)
    if length < MIN_S:
        raise ImportError_("Đoạn còn lại quá ngắn — chọn thời điểm bắt đầu sớm hơn")
    if stop():
        raise ImportError_("Đã dừng")
    note("Đang tải đoạn âm thanh…")
    got, cut = None, True
    try:          # chỉ tải đúng đoạn cần (yt-dlp gọi ffmpeg) — video dài không phải tải hết
        with yt_dlp.YoutubeDL(_ydl_opts(work, download_ranges=download_range_func(None, [(start, start + length)]),
                                        force_keyframes_at_cuts=False)) as y:
            y.download([info["url"]])
        got = next(iter(sorted(work.glob("src.*"))), None)
    except Exception:
        got = None
    if not got or got.stat().st_size < 2000:
        if dur and dur > MAX_FULL_MIN * 60:
            raise ImportError_(f"Trang này không cho tải 1 đoạn và video dài hơn {MAX_FULL_MIN} phút — "
                               "dùng video ngắn hơn hoặc tải file về rồi chọn Từ file")
        note("Trang không cho tải 1 đoạn — đang tải cả âm thanh…")
        for p in work.glob("src.*"):
            p.unlink(missing_ok=True)
        try:
            with yt_dlp.YoutubeDL(_ydl_opts(work)) as y:
                y.download([info["url"]])
        except Exception as e:
            raise ImportError_(f"Không tải được âm thanh: {_short(e)}")
        got = next(iter(sorted(work.glob("src.*"))), None)
        cut = False
        if not got:
            raise ImportError_("Không tải được âm thanh từ link này")
    if stop():
        raise ImportError_("Đã dừng")
    note("Đang cắt đoạn mẫu…")
    raw = work / "cat.wav"
    if not cut and not dur:            # trang không báo độ dài -> đo file đã tải
        from .dub import _duration
        try:
            dur = _duration(got)
        except (subprocess.CalledProcessError, ValueError):
            dur = 0
        if dur and start + MIN_S > dur:
            got.unlink(missing_ok=True)
            raise ImportError_(f"Video chỉ dài {int(dur // 60)}:{int(dur % 60):02d} — chọn thời điểm bắt đầu nhỏ hơn")
    ss = [] if cut else ["-ss", f"{start:.2f}"]
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *ss, "-i", str(got), "-t", f"{length:.2f}", "-vn",
                        "-ac", "1", "-ar", "44100", str(raw)], capture_output=True)
    got.unlink(missing_ok=True)
    if r.returncode or not raw.is_file() or raw.stat().st_size < 4000:
        raise ImportError_("Không cắt được đoạn âm thanh (video có thể không có tiếng)")
    out = clean(raw, work, separate, note)
    info.update(start=round(start, 2), length=round(length, 2), separated=separate)
    return out, info


def clean(raw: Path, work: Path, separate: bool = False, note=lambda s: None, max_s: float = 30.0) -> Path:
    """File âm thanh / video -> work/mau.wav: (tuỳ chọn) Demucs bỏ nhạc nền, lọc ồn thấp, cân âm lượng, mono 24 kHz,
    tối đa max_s giây. Máy chủ giọng nói làm sạch thêm lúc lưu (to_wav_file clean=True). Xoá raw khi xong."""
    import shutil
    src = raw
    try:
        if separate:
            note("Đang tách giọng khỏi nhạc nền (Demucs)…")
            from . import dub
            src, _bg = dub.separate(raw, work)
        out = work / "mau.wav"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{max_s:.1f}", "-vn", "-af",
                            "highpass=f=70,loudnorm=I=-20:TP=-2", "-ac", "1", "-ar", "24000", str(out)],
                           capture_output=True)
        if r.returncode or not out.is_file() or out.stat().st_size < 4000:
            raise ImportError_("Không đọc được âm thanh trong file này")
        return out
    finally:
        shutil.rmtree(work / "sep", ignore_errors=True)
        if raw != work / "mau.wav":
            raw.unlink(missing_ok=True)


# ---------------------------------------------------------------- ghi nhận xác nhận quyền
def _consent_file(data: Path) -> Path:
    return data / "voice" / "consent.json"


def record_consent(data: Path, profile_id: str, name: str, info: dict, basis: str) -> None:
    f = _consent_file(data)
    try:
        rows = json.loads(f.read_text("utf-8-sig"))
    except (OSError, ValueError):
        rows = {}
    rows[profile_id] = {"name": name, "url": info.get("page") or info.get("url"), "title": info.get("title"),
                        "uploader": info.get("uploader"), "start": info.get("start"), "length": info.get("length"),
                        "basis": basis, "at": int(time.time())}
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(f)


def consents(data: Path) -> dict:
    try:
        return json.loads(_consent_file(data).read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {}


BASIS = (("own", "Đây là giọng của chính tôi"),
         ("licensed", "Người nói đã đồng ý / tôi có giấy phép dùng giọng này"))
