"""Các công cụ giọng nói làm lại theo tính năng của VoiceStudio (tự viết — không chép mã AGPL của VoiceStudio):
sách nói / văn bản dài (TXT, EPUB, SRT), truyện nhiều giọng ("Nhân vật: lời"), đổi giọng 1 file có sẵn.
Phần này chỉ có logic thuần (tách chương, chia đoạn, ghép âm thanh, xuất file); route ở web/voicelab_routes.py."""
from __future__ import annotations

import html
import io
import json
import re
import subprocess
import zipfile
from html.parser import HTMLParser
from pathlib import Path

SR = 24000                      # tần số máy chủ giọng nói trả về
CHUNK_CHARS = 1200              # mỗi lần đọc ≤ ~1200 ký tự: tiến độ mịn, dừng / đọc tiếp không mất nhiều
MAX_BOOK_CHARS = 2_000_000      # ~ 1 cuốn sách 600 trang

# ---------------------------------------------------------------- tách chương
_HEAD = re.compile(r"^\s*(?:#{1,3}\s+\S.*|(?:chương|chuong|chapter|phần|phan|hồi|hoi|quyển|quyen|tập|tap)"
                   r"\s+[\divxlcIVXLC]+\b.*|第[\d一二三四五六七八九十百千零〇]+[章节回卷].*)$", re.I)


def split_chapters(text: str) -> list[dict]:
    """Văn bản thường / Markdown -> các chương theo dòng tiêu đề ("Chương 1…", "Chapter 2", "# …", "第3章").
    Không có tiêu đề nào -> 1 chương."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    chapters: list[dict] = []
    title, buf = "", []
    for line in text.split("\n"):
        if _HEAD.match(line) and len(line.strip()) <= 120:
            if "".join(buf).strip():
                chapters.append({"title": title or "Mở đầu", "text": "\n".join(buf).strip()})
            title, buf = line.strip().lstrip("#").strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        chapters.append({"title": title or ("Mở đầu" if chapters else "Toàn bộ"), "text": "\n".join(buf).strip()})
    return chapters


class _Text(HTMLParser):
    """XHTML của EPUB -> chữ, giữ xuống dòng ở thẻ khối; lấy thẻ h1–h3 đầu tiên làm tiêu đề."""
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.title = ""
        self._h = 0
        self._skip = 0
        self._hbuf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self._skip += 1
        if tag in ("h1", "h2", "h3"):
            self._h += 1
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        if tag in ("h1", "h2", "h3") and self._h:
            self._h -= 1
            if not self.title:
                self.title = " ".join("".join(self._hbuf).split())[:120]
            self._hbuf = []
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._skip:
            return
        self.out.append(data)
        if self._h:
            self._hbuf.append(data)

    def text(self) -> str:
        lines = [" ".join(x.split()) for x in "".join(self.out).split("\n")]
        return "\n".join(x for x in lines if x)


def epub_chapters(raw: bytes) -> tuple[str, list[dict]]:
    """EPUB -> (tên sách, chương theo thứ tự spine). Chỉ đọc file trong zip, không giải nén ra đĩa."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError("File EPUB hỏng hoặc không phải EPUB")
    names = set(z.namelist())
    m = re.search(rb'full-path="([^"]+)"', z.read("META-INF/container.xml")) if "META-INF/container.xml" in names else None
    if not m:
        raise ValueError("EPUB thiếu container.xml")
    opf_path = m.group(1).decode("utf-8", "replace")
    opf = z.read(opf_path).decode("utf-8", "replace")
    base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
    tm = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", opf, re.S)
    book = html.unescape(re.sub(r"<[^>]+>", "", tm.group(1))).strip() if tm else ""
    items = {}
    for it in re.finditer(r"<item\b[^>]*>", opf):
        tag = it.group(0)
        i, h = re.search(r'\bid="([^"]+)"', tag), re.search(r'\bhref="([^"]+)"', tag)
        if i and h:
            items[i.group(1)] = h.group(1)
    order = re.findall(r'<itemref\b[^>]*\bidref="([^"]+)"', opf)
    chapters = []
    for n, idref in enumerate(order, 1):
        href = items.get(idref)
        if not href:
            continue
        path = re.sub(r"[^/]+/\.\./", "", base + html.unescape(href).split("#")[0])
        if path not in names:
            continue
        p = _Text()
        p.feed(z.read(path).decode("utf-8", "replace"))
        t = p.text()
        if len(t) < 40:            # bìa, trang trống, mục lục ngắn
            continue
        chapters.append({"title": p.title or f"Phần {n}", "text": t})
    if not chapters:
        raise ValueError("Không đọc được chữ trong EPUB")
    return book, chapters


_TS = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})")     # VTT cho bỏ phần giờ (mm:ss.ttt)


def _ts(s: str) -> float:
    h, m, sec, ms = _TS.match(s.strip()).groups()
    return int(h or 0) * 3600 + int(m) * 60 + int(sec) + int(ms.ljust(3, "0")) / 1000


def parse_srt(text: str) -> list[dict]:
    """SRT / VTT -> [{start, end, text}] (bỏ thẻ <i>, {\\an8}…)."""
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = [x for x in block.strip().split("\n") if x.strip()]
        k = next((i for i, x in enumerate(lines) if "-->" in x), None)
        if k is None:
            continue
        a, _, b = lines[k].partition("-->")
        try:
            start, end = _ts(a), _ts(b.split()[0])
        except (AttributeError, IndexError):
            continue
        body = " ".join(re.sub(r"<[^>]+>|\{[^}]*\}", "", x).strip() for x in lines[k + 1:]).strip()
        if body and end > start:
            cues.append({"start": round(start, 3), "end": round(end, 3), "text": body})
    return cues


def looks_like_srt(text: str) -> bool:
    return len(re.findall(r"\d+:\d{2}:\d{2}[,.]\d{1,3}\s*-->", text[:5000])) >= 2


def chunks(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Chia 1 chương thành đoạn ≤ limit: theo đoạn văn, đoạn quá dài thì theo câu, câu quá dài thì theo dấu phẩy."""
    out: list[str] = []
    cur = ""

    def push(piece: str):
        nonlocal cur
        if len(cur) + len(piece) + 1 <= limit:
            cur = f"{cur} {piece}".strip() if cur else piece
        else:
            if cur:
                out.append(cur)
            cur = piece
    for para in [" ".join(p.split()) for p in re.split(r"\n+", text)]:
        if not para:
            continue
        if len(para) <= limit:
            push(para)
            continue
        for sent in re.split(r"(?<=[.!?…。！？])\s+", para):
            if len(sent) <= limit:
                push(sent)
            else:
                for part in re.split(r"(?<=[,;:，；])\s*", sent):
                    while len(part) > limit:
                        push(part[:limit])
                        part = part[limit:]
                    if part:
                        push(part)
        if cur:                      # hết đoạn văn -> đóng đoạn để giữ chỗ nghỉ giữa các đoạn
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def est_minutes(chars: int, lang: str = "vi") -> float:
    """Ước thời lượng đọc: tiếng Việt ~14 ký tự / giây (đo trên giọng OmniVoice tốc độ 1)."""
    return chars / (14.0 if lang != "zh" else 4.5) / 60


# ---------------------------------------------------------------- truyện nhiều giọng
_LINE = re.compile(r"^\s*(?:\[(?P<b>[^\]]{1,40})\]\s*[:：]?|(?P<n>[^:：\n\[]{1,40}?)\s*[:：])\s*(?P<t>.+)$")
NARRATOR = "Người dẫn"


def parse_story(script: str) -> tuple[list[dict], list[str]]:
    """Kịch bản -> (các câu [{who, text}], nhân vật theo thứ tự xuất hiện). Dòng "Tên: lời" hoặc "[Tên] lời"…;
    dòng không có tên = người dẫn chuyện. Tên dài quá 40 ký tự / có dấu câu cuối = không phải tên (câu có dấu :)."""
    lines, cast = [], []
    for raw in script.replace("\r\n", "\n").split("\n"):
        if not raw.strip():
            continue
        m = _LINE.match(raw)
        who = ""
        if m:
            name = (m.group("b") or m.group("n") or "").strip()
            bracketed = bool(m.group("b"))
            # không có ngoặc: mọi chữ của tên viết hoa ("An", "Bà Lan", "Mẹ") hoặc chữ Hán — "Lúc đó: …" là câu dẫn
            proper = bracketed or all(w[:1].isupper() or "一" <= w[:1] <= "鿿" for w in name.split())
            if name and proper and not re.search(r"[.!?…,;\"“”]", name) and len(name.split()) <= 5:
                who, text = name, m.group("t").strip()
        if not who:
            who, text = NARRATOR, raw.strip()
        if not text:
            continue
        if lines and lines[-1]["who"] == who and who == NARRATOR:
            lines[-1]["text"] += " " + text
        else:
            lines.append({"who": who, "text": text})
        if who not in cast:
            cast.append(who)
    return lines, cast


# ---------------------------------------------------------------- âm thanh
def read_wav(b: bytes):
    import numpy as np
    import soundfile as sf
    a, sr = sf.read(io.BytesIO(b), dtype="float32")
    if a.ndim > 1:
        a = a.mean(axis=1)
    if sr != SR:
        n = int(len(a) * SR / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


def silence(sec: float):
    import numpy as np
    return np.zeros(max(0, int(sec * SR)), dtype=np.float32)


def write_wav(path: Path, a) -> None:
    import soundfile as sf
    sf.write(path, a, SR, subtype="PCM_16")


def encode(src: Path, dst: Path, kbps: int = 128) -> None:
    """wav -> mp3 / m4a theo đuôi dst."""
    codec = ["-c:a", "libmp3lame"] if dst.suffix == ".mp3" else ["-c:a", "aac"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), *codec, "-b:a", f"{kbps}k", str(dst)],
                   check=True)


BOOK_META = (("author", "Tác giả", "artist"), ("narrator", "Người đọc", "composer"), ("year", "Năm", "date"),
             ("genre", "Thể loại", "genre"), ("description", "Giới thiệu", "comment"))
# độ to chuẩn (như VoiceStudio): ACX (Audible) -19 LUFS / đỉnh -3, podcast -16 LUFS / đỉnh -1,5
LOUDNESS = (("", "Giữ nguyên"), ("podcast", "Podcast (-16 LUFS)"), ("acx", "Sách nói ACX / Audible (-19 LUFS)"))
_LOUD_AF = {"podcast": "loudnorm=I=-16:TP=-1.5:LRA=11", "acx": "loudnorm=I=-19:TP=-3:LRA=11"}
BITRATES = (64, 96, 128, 192)


def normalize(src: Path, dst: Path, preset: str) -> Path:
    """Chuẩn độ to cả file (loudnorm 1 lượt). preset rỗng / lạ -> trả lại src."""
    af = _LOUD_AF.get(preset)
    if not af:
        return src
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-af", f"{af},aresample={SR}",
                    "-c:a", "pcm_s16le", str(dst)], check=True)
    return dst


AUDIO_FMT = {"wav": ("audio/wav", ["-c:a", "pcm_s16le"]), "mp3": ("audio/mpeg", ["-c:a", "libmp3lame", "-b:a", "192k"]),
             "flac": ("audio/flac", ["-c:a", "flac"]), "m4a": ("audio/mp4", ["-c:a", "aac", "-b:a", "192k"])}


def convert(data: bytes, fmt: str, work: Path) -> bytes:
    """Âm thanh bất kỳ -> wav / mp3 / flac / m4a (FFmpeg). Tải về từ Tạo giọng nói / Lịch sử."""
    import tempfile
    if fmt not in AUDIO_FMT:
        raise ValueError("Định dạng không hợp lệ")
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as d:
        src, dst = Path(d) / "in.bin", Path(d) / f"out.{fmt}"
        src.write_bytes(data)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", *AUDIO_FMT[fmt][1], str(dst)],
                       check=True)
        return dst.read_bytes()


def pdf_chapters(raw: bytes) -> tuple[str, list[dict]]:
    """PDF có chữ (không phải ảnh chụp) -> (tên sách, chương). Chia chương theo tiêu đề như file .txt."""
    try:
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(raw))
        pages = [(p.extract_text() or "") for p in r.pages]
        title = str((r.metadata or {}).get("/Title") or "").strip()
    except Exception as e:
        raise ValueError(f"Không đọc được PDF: {str(e)[:120]}")
    text = "\n".join(re.sub(r"(?<![.!?…:;])\n(?=[a-zà-ỹ])", " ", t) for t in pages)   # nối dòng bị ngắt giữa câu
    if len(text.strip()) < 40:
        raise ValueError("PDF không có chữ (có thể là ảnh chụp) — cần PDF có chữ chọn được")
    return title, split_chapters(text)


def make_m4b(parts: list[tuple[str, Path]], dst: Path, title: str = "", cover: Path | None = None,
             meta_info: dict | None = None, kbps: int = 96) -> None:
    """Ghép các chương (wav) thành 1 file sách nói .m4b có mốc chương (trình nghe sách nói nhảy chương được)."""
    import soundfile as sf
    work = dst.parent
    lst = work / "_concat.txt"
    meta = work / "_chapters.txt"
    lst.write_text("".join("file '" + p.as_posix().replace("'", "'\\''") + "'\n" for _t, p in parts), "utf-8")
    pos, rows = 0, [";FFMETADATA1", f"title={_meta_esc(title)}" if title else "", f"album={_meta_esc(title)}" if title else ""]
    for k, _l, tag in BOOK_META:
        v = (meta_info or {}).get(k)
        if v:
            rows.append(f"{tag}={_meta_esc(str(v))}")
    if (meta_info or {}).get("narrator"):
        rows.append("album_artist=" + _meta_esc(str(meta_info["narrator"])))
    for t, p in parts:
        ms = int(sf.info(p).duration * 1000)
        rows += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={pos}", f"END={pos + ms}", f"title={_meta_esc(t)}"]
        pos += ms
    meta.write_text("\n".join(r for r in rows if r) + "\n", "utf-8")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(meta)]
    if cover and cover.is_file():
        cmd += ["-i", str(cover), "-map", "0:a", "-map", "2:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic"]
    else:
        cmd += ["-map", "0:a"]
    cmd += ["-map_metadata", "1", "-map_chapters", "1", "-c:a", "aac", "-b:a", f"{int(kbps)}k", "-f", "mp4", str(dst)]
    try:
        subprocess.run(cmd, check=True)
    finally:
        lst.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)


def _meta_esc(s: str) -> str:
    return re.sub(r"([=;#\\\n])", r"\\\1", s)[:200]


def place(cues: list[tuple[float, object]], total: float | None = None):
    """Đặt các đoạn âm thanh (giây bắt đầu, mảng) lên 1 dải; đoạn sau đè lên đoạn trước thì lùi lại cho khỏi chồng."""
    import numpy as np
    end = 0
    placed = []
    for start, a in cues:
        s = max(int(start * SR), end)
        placed.append((s, a))
        end = s + len(a)
    n = max(end, int((total or 0) * SR))
    out = np.zeros(n, dtype=np.float32)
    for s, a in placed:
        out[s:s + len(a)] += a
    return out


def srt_ts(x: float, sep: str = ",") -> str:
    ms = int(round(max(0.0, x) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def write_subs(base: Path, segs: list[tuple[float, float, str]]) -> dict[str, str]:
    """Ghi <base>.srt + <base>.vtt. Trả {tên file: nhãn}."""
    srt = base.with_suffix(".srt")
    vtt = base.with_suffix(".vtt")
    srt.write_text("\n".join(f"{i}\n{srt_ts(a)} --> {srt_ts(b)}\n{x}\n" for i, (a, b, x) in enumerate(segs, 1)), "utf-8")
    vtt.write_text("WEBVTT\n\n" + "\n".join(f"{srt_ts(a, '.')} --> {srt_ts(b, '.')}\n{x}\n" for a, b, x in segs), "utf-8")
    return {srt.name: "Phụ đề (.srt)", vtt.name: "Phụ đề web (.vtt)"}


# ---------------------------------------------------------------- file giọng (.dyvoice) — xuất / nhập giọng đã lưu
VOICE_EXT = ".dyvoice"
VOICE_FMT = "dytool-voice"


def pack_voice(prof: dict, wav: bytes, consent: dict | None) -> bytes:
    """1 giọng đã lưu -> file .dyvoice (zip: voice.json + ref.wav). Kèm ghi nhận quyền dùng giọng nếu có."""
    meta = {"format": VOICE_FMT, "v": 1, "name": prof.get("name") or "", "ref_text": prof.get("ref_text") or "",
            "language": prof.get("language") or "vi", "instruct": prof.get("instruct") or "",
            "seed": prof.get("seed"), "kind": prof.get("kind") or "clone", "exported_at": int(__import__("time").time())}
    if consent:
        meta["consent"] = {k: consent.get(k) for k in ("basis", "at", "url", "title")}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("voice.json", json.dumps(meta, ensure_ascii=False, indent=1))
        z.writestr("ref.wav", wav)
    return buf.getvalue()


def unpack_voice(raw: bytes) -> tuple[dict, bytes]:
    """Đọc file .dyvoice — chỉ 2 mục đã biết, không giải nén ra đĩa."""
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        meta = json.loads(z.read("voice.json").decode("utf-8-sig"))
        info = z.getinfo("ref.wav")
        if info.file_size > 30 * 1024 * 1024:
            raise ValueError("Đoạn mẫu trong file quá lớn")
        wav = z.read("ref.wav")
    except (zipfile.BadZipFile, KeyError, ValueError, UnicodeDecodeError) as e:
        raise ValueError(str(e) if isinstance(e, ValueError) and "quá lớn" in str(e)
                         else "Không phải file giọng của dytool (.dyvoice)")
    if not isinstance(meta, dict) or meta.get("format") != VOICE_FMT or not wav:
        raise ValueError("Không phải file giọng của dytool (.dyvoice)")
    return meta, wav


def save_json(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), "utf-8")
    tmp.replace(path)
