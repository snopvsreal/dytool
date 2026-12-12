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


# ---------------------------------------------------------------- mẫu từ file người dùng chọn (video quay vài trăm MB…)
MAX_FILE_MB = 4096               # file chọn từ máy: chỉ lấy phần tiếng nên không cần giới hạn nhỏ
KEEP_S = 30.0                    # file ngắn hơn mức này: dùng cả file (lời người dùng gõ vẫn khớp)
PICK_S = 15.0                    # file dài hơn: tự chọn 1 đoạn nhiều tiếng nói nhất, tối đa chừng này
SCAN_S = 600                     # chỉ tìm trong 10 phút đầu


def pick_speech(spans: list[tuple[float, float]], max_s: float = PICK_S) -> tuple[float, float] | None:
    """Các khúc có tiếng nói -> đoạn (bắt đầu, dài) ≤ max_s nhiều tiếng nói nhất, bắt đầu ở đầu 1 khúc và kết thúc ở
    cuối 1 khúc (không cắt giữa câu, trừ khi 1 khúc dài hơn max_s). Bằng nhau thì lấy đoạn sớm hơn."""
    best, best_talk = None, 0.0
    for i, (a, _b) in enumerate(spans):
        talk, end = 0.0, a
        for s, e in spans[i:]:
            if e - a > max_s:
                if end == a:             # 1 khúc nói liền dài hơn max_s
                    talk, end = max_s, a + max_s
                break
            talk, end = talk + e - s, e
        if talk > best_talk + 0.5:
            best, best_talk = (a, end - a), talk
    return best if best and best_talk >= MIN_S else None


def quiet_end(pcm, start: float, length: float, sr: int = 16000) -> float:
    """Độ dài mới để đoạn [start, start + length] kết thúc ở chỗ im nhất (cửa sổ 0,1 s) trong 1/3 cuối của nó."""
    import numpy as np
    win, hop = sr // 10, sr // 50
    lo, hi = int((start + length * 2 / 3) * sr), int((start + length) * sr) - win
    spots = [i for i in range(lo, hi, hop) if i + win <= len(pcm)]
    if not spots:
        return length
    i = min(spots, key=lambda k: float(np.mean(pcm[k:k + win] ** 2)))
    return (i + win / 2) / sr - start


def sample_from_file(src: Path, work: Path, separate: bool = False) -> tuple[Path, tuple[float, float] | None]:
    """File ghi âm / video bất kỳ -> work/mau.wav để nhân bản giọng. File dài thì tự chọn 1 đoạn có tiếng nói.
    Trả (wav, (bắt đầu, dài) của đoạn đã chọn | None = dùng cả file). Lỗi -> ImportError_ với lời nhắn dễ hiểu."""
    from .subtitles import has_audio, load_pcm
    if not has_audio(src):
        raise ImportError_("File này không có tiếng — chọn video / bản ghi âm có giọng nói")
    full = work / "tieng.wav"            # chỉ giữ phần tiếng (video 1 GB -> vài chục MB)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-t", str(SCAN_S), "-vn", "-ac", "2",
                        "-ar", "44100", "-c:a", "pcm_s16le", str(full)], capture_output=True)
    if r.returncode or not full.is_file() or full.stat().st_size < 4000:
        raise ImportError_("Không đọc được âm thanh trong file này — thử file khác")
    picked, cut = None, full
    pcm = load_pcm(full)
    if len(pcm) / 16000 > KEEP_S:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        # nghỉ ≥ 0,15 s đã tính là ranh giới -> đoạn chọn kết thúc ở chỗ nghỉ, không đứt giữa từ
        ts = get_speech_timestamps(pcm, VadOptions(min_speech_duration_ms=250, min_silence_duration_ms=150,
                                                   speech_pad_ms=60))
        picked = pick_speech([(t["start"] / 16000, t["end"] / 16000) for t in ts])
        if not picked:
            raise ImportError_("Không nghe thấy đoạn nói nào đủ dài (từ 3 giây) trong file này")
        if picked[1] > PICK_S - 0.05:    # nói liền mạch, phải cắt giữa khúc -> cắt ở chỗ im nhất trong 1/3 cuối
            picked = (picked[0], quiet_end(pcm, *picked))
        cut = work / "doan.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{picked[0]:.2f}", "-i", str(full), "-t",
                        f"{picked[1]:.2f}", "-c:a", "pcm_s16le", str(cut)], check=True, capture_output=True)
        full.unlink(missing_ok=True)
    if separate:
        return clean(cut, work, separate=True), picked
    out = work / "mau.wav"               # không lọc ở đây: máy chủ giọng nói tự làm sạch lúc lưu (CLEAN_REF)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(cut), "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le",
                    str(out)], check=True, capture_output=True)
    return out, picked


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
