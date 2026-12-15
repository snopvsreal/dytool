"""Cover (ảnh bìa) TikTok tự động — người dùng 2026-12-01: "lấy 1 ảnh quan trọng trong video, làm thành cover nhìn vào
thấy hấp dẫn".

Luồng (`make`, gọi lúc edit xong — kênh TikTok hoặc Page Facebook đăng kèm TikTok, cài đặt kênh `tt_cover`):
1. `candidates`: giải mã video GỐC (không phụ đề Việt / dải mờ của bản edit) ~4 khung / giây, chấm điểm độ nét
   (Laplacian), độ đậm màu (Hasler–Süsstrunk), độ sáng, ít chuyển động, bỏ khung cháy / tối đen và 0,5 s đầu / 0,7 s
   cuối (chuyển cảnh) -> giữ 6 khung tốt nhất cách nhau xa.
2. AI (Tài khoản › AI, `ai.ask(images=…)`) xem 6 khung + caption -> chọn khung khớp "câu móc" nhất + viết tiêu đề 2–6 từ.
   Thử 2026-12-01: caption "Chênh lệch hình thể…" -> AI chọn khung có cả chó to lẫn mèo con (khung đẹp nhất về kỹ thuật
   chỉ có mèo). Không có AI / lỗi -> khung điểm cao nhất + vế đầu caption (dài quá thì không chữ).
3. `compose`: xoá chữ in sẵn (RapidOCR + inpaint), tăng nhẹ tương phản / màu / nét, khung 1080×1920 (video ngang:
   nền chính khung đó làm mờ), tiêu đề Be Vietnam Pro ExtraBold viết hoa. Chữ đặt từ y ≈ 430: lưới trang kênh TikTok
   chỉ hiện phần giữa ảnh (nguồn ngoài nói 3:4 hoặc vuông — chưa kiểm chứng), tránh 20 % đáy.

File: data/covers/p<page>_<video>/ — f<k>.jpg (khung gốc, CHƯA lật: OCR không đọc được chữ lật ngược nên xoá chữ trước
rồi mới lật theo kênh — state "flip"), t<k>.jpg (ảnh nhỏ cho giao diện / AI, đã lật), c<k>.jpg (khung đã xoá chữ + lật), cover.jpg, cover.json {cands, pick, title, style, ai, off, …}.
Đăng: `for_upload` -> tt_browser.publish(cover=…)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

STYLES = {"frame": "Chữ viền", "band": "Dải màu", "plain": "Không chữ"}
W, H = 1080, 1920
N_CANDS = 6
TITLE_TOP = 430
FONT = Path(__file__).parent / "assets" / "fonts" / "BeVietnamPro-ExtraBold.ttf"
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class CoverError(Exception):
    pass


def folder(data: Path, pid: int, vid: str) -> Path:
    if not re.fullmatch(r"\d{1,30}", str(vid)):
        raise CoverError("Mã video không hợp lệ")
    return data / "covers" / f"p{int(pid)}_{vid}"


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def state(data: Path, pid: int, vid: str) -> dict | None:
    try:
        st = json.loads((folder(data, pid, vid) / "cover.json").read_text("utf-8"))
        return st if isinstance(st, dict) and st.get("cands") else None
    except (OSError, ValueError, CoverError):
        return None


def _save_state(d: Path, st: dict) -> None:
    tmp = d / "cover.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False), "utf-8")
    tmp.replace(d / "cover.json")


def for_upload(data: Path, pid: int, vid: str) -> Path | None:
    """Ảnh cover để đăng (None = không có / người dùng chọn Không dùng cover)."""
    st = state(data, pid, vid)
    if not st or st.get("off"):
        return None
    p = folder(data, pid, vid) / "cover.jpg"
    return p if p.is_file() else None


def remove(data: Path, pid: int, vid: str) -> None:
    try:
        d = folder(data, pid, vid)
    except CoverError:
        return
    with _lock(d.name):     # cùng khoá với make / edit: không xoá giữa lúc đang dựng cover
        shutil.rmtree(d, ignore_errors=True)


# ---------------- 1. chọn khung ----------------

def _duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                         capture_output=True, text=True).stdout
    try:
        return float(out.strip() or 0)
    except ValueError:
        return 0.0


def candidates(video: Path, n: int = N_CANDS) -> list[dict]:
    """Các khung đẹp nhất [{t, score}] theo thứ tự điểm giảm dần."""
    import cv2
    dur = _duration(video)
    if dur <= 0:
        raise CoverError("Không đọc được độ dài video")
    fps = max(0.5, min(4.0, 240 / dur))          # tối đa ~240 khung cho cả video
    sw, sh = 180, 320
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
                          f"fps={fps:.3f},scale={sw}:{sh}:force_original_aspect_ratio=disable",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    rows, prev, i = [], None, 0
    size = sw * sh * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            f = np.frombuffer(buf, np.uint8).reshape(sh, sw, 3)
            g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            b, gg, r = (x.astype(np.float32) for x in cv2.split(f))
            rg, yb = r - gg, 0.5 * (r + gg) - b
            rows.append({
                "t": i / fps,
                "sharp": float(cv2.Laplacian(g, cv2.CV_64F).var()),
                "color": float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)),
                "expo": 1 - min(abs(float(g.mean()) - 125) / 125, 1),
                "clip": float(((g < 8) | (g > 247)).mean()),
                "motion": 0.0 if prev is None else float(np.abs(g.astype(np.int16) - prev).mean()),
            })
            prev = g.astype(np.int16)
            i += 1
    finally:
        p.stdout.close()
        p.wait()
    if not rows:
        raise CoverError("Không giải mã được khung hình nào")

    def norm(k):
        v = np.array([r[k] for r in rows], float)
        lo, hi = np.percentile(v, 5), np.percentile(v, 95)
        return np.clip((v - lo) / (hi - lo + 1e-9), 0, 1)
    sharp, color, motion = norm("sharp"), norm("color"), norm("motion")
    for j, r in enumerate(rows):
        edge = 0.4 if (r["t"] < 0.5 or r["t"] > dur - 0.7) else 1.0
        dark = 0.3 if r["expo"] < 0.25 else 1.0
        r["score"] = edge * dark * (1 - r["clip"]) * (
            0.45 * sharp[j] + 0.25 * color[j] + 0.2 * r["expo"] + 0.1 * (1 - motion[j]))
    gap = max(1.0, dur / (n * 2))
    best: list[dict] = []
    for r in sorted(rows, key=lambda r: -r["score"]):
        if all(abs(r["t"] - b["t"]) >= gap for b in best):
            best.append(r)
        if len(best) == n:
            break
    return [{"t": round(b["t"], 2), "score": round(float(b["score"]), 3)} for b in best]


def grab(video: Path, t: float, hflip: bool = False):
    """1 khung ở độ phân giải gốc (PIL RGB)."""
    import io
    from PIL import Image, ImageOps
    png = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
    if not png:
        raise CoverError(f"Không lấy được khung ở {t:.1f} s")
    img = Image.open(io.BytesIO(png)).convert("RGB")
    return ImageOps.mirror(img) if hflip else img


# ---------------- 2. AI chọn khung + tiêu đề ----------------

_EMOJI = re.compile(r"[^\w\s!?,.%&+\-–'’/:]", re.UNICODE)


def clean_title(text: str) -> str:
    t = re.sub(r"#\S+", " ", str(text or ""))
    t = _EMOJI.sub(" ", t).replace("_", " ")
    t = " ".join(t.split()).strip(" ,.-–:\"'“”")
    return t[:48]


def clean_lines(text: str, per: int = 48, n: int = 3) -> str:
    """Chữ người dùng gõ có xuống dòng (người dùng 2026-12-02: "sửa chữ xuống dòng"): mỗi dòng làm sạch như
    clean_title, bỏ dòng trống, tối đa n dòng — giữ "\n" để lúc vẽ xuống dòng đúng chỗ người dùng muốn."""
    lines = [clean_title(x)[:per] for x in str(text or "").replace("\r", "").split("\n")]
    return "\n".join([x for x in lines if x][:n])


def plain_lines(text: str, per: int = 120, n: int = 3) -> str:
    """Như clean_lines nhưng chỉ gộp khoảng trắng (tên kênh, lời mời outro: giữ dấu câu / emoji)."""
    lines = [" ".join(x.split())[:per] for x in str(text or "").replace("\r", "").split("\n")]
    return "\n".join([x for x in lines if x][:n])


def short_title(caption: str) -> str:
    """Tiêu đề khi không có AI: vế đầu caption nếu ngắn (≤ 7 từ), không thì để trống (chỉ khung hình)."""
    text = re.sub(r"#\S+", " ", caption or "")
    for part in re.split(r"[.!?\n…]+", text):
        part = clean_title(part)
        if not part:
            continue
        if len(part.split()) <= 7:
            return part
        first = clean_title(part.split(",")[0])
        return first if len(first.split()) <= 7 else ""
    return ""


def ai_pick(thumbs: list[Path], caption: str, desc_vi: str = "") -> tuple[int, str]:
    """AI xem các khung -> (vị trí khung, tiêu đề). Lỗi -> AIError / CoverError."""
    from . import ai
    names = [f"{i + 1}.jpg" for i in range(len(thumbs))]
    prompt = (
        "Bạn chọn ảnh bìa (cover) cho 1 video ngắn đăng TikTok ở Việt Nam.\n"
        f"Có {len(thumbs)} khung hình lấy từ video: {', '.join(names)} (trong thư mục hiện tại — mở xem từng ảnh).\n"
        f"Caption video: «{(caption or '').strip()[:400]}»\n"
        + (f"Mô tả gốc đã dịch: «{desc_vi.strip()[:300]}»\n" if desc_vi and desc_vi.strip() else "")
        + "\nYêu cầu:\n"
        "- chọn 1 khung hấp dẫn nhất khi nhìn lướt trên lưới video: thể hiện đúng điểm thú vị của caption, chủ thể rõ, "
        "biểu cảm / hành động đẹp, không mờ nhoè;\n"
        "- viết 1 tiêu đề in lên cover: tiếng Việt có dấu, 2–6 từ (tối đa 30 ký tự), gây tò mò, đúng nội dung ảnh và "
        "caption, không bịa, không emoji, không hashtag, không dấu ngoặc kép.\n"
        'Chỉ trả về JSON: {"pick": <số thứ tự ảnh>, "title": "…"}'
    )
    text = ai.ask(prompt, images=thumbs, timeout=240)
    try:
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        k = int(data.get("pick")) - 1
    except (ValueError, TypeError):
        raise CoverError("AI trả lời sai định dạng") from None
    if not 0 <= k < len(thumbs):
        raise CoverError("AI chọn khung không có")
    return k, clean_title(data.get("title") or "")[:40]


# ---------------- 3. dựng ảnh ----------------

def clean_text(img):
    """Xoá chữ in sẵn trong khung (phụ đề / chữ Trung của video gốc): RapidOCR tìm hộp chữ -> inpaint."""
    import cv2
    from PIL import Image
    from .hardsub import _ocr
    arr = np.array(img)
    k = min(1.0, 960 / max(arr.shape[:2]))
    small = cv2.resize(arr, None, fx=k, fy=k) if k < 1 else arr
    res = _ocr()(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
    if res.boxes is None:
        return img
    mask = np.zeros(arr.shape[:2], np.uint8)
    for box, score in zip(res.boxes, res.scores):
        if score < 0.5:
            continue
        cv2.fillPoly(mask, [np.array(box / k, np.int32)], 255)
    if not mask.any():
        return img
    pad = max(9, int(min(arr.shape[:2]) * 0.02)) | 1
    mask = cv2.dilate(mask, np.ones((pad, pad), np.uint8))
    return Image.fromarray(cv2.inpaint(arr, mask, 9, cv2.INPAINT_TELEA))


def _fit(img):
    """Khung bất kỳ -> 1080×1920. Gần 9:16 thì cắt lấp đầy; video ngang / vuông thì đặt giữa trên nền mờ."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    w, h = img.size
    if w / h <= 0.66:
        return ImageOps.fit(img, (W, H), Image.LANCZOS, centering=(0.5, 0.5))
    bg = ImageOps.fit(img, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(36))
    bg = ImageEnhance.Brightness(bg).enhance(0.55)
    fh = int(h * W / w)
    fg = img.resize((W, fh), Image.LANCZOS)
    bg.paste(fg, (0, min(H - fh, max(TITLE_TOP + 360, (H - fh) // 2 + 120))))
    return bg


def _wrap(draw, text: str, font, maxw: int) -> list[str]:
    """Ngắt dòng theo bề rộng; "\n" người dùng gõ = xuống dòng bắt buộc."""
    if "\n" in text:
        return [l for part in text.split("\n") for l in _wrap(draw, part, font, maxw)]
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if not cur or draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def compose(img, title: str, style: str = "frame"):
    """Ảnh khung (đã xoá chữ) + tiêu đề -> cover 1080×1920 (PIL)."""
    from PIL import ImageDraw, ImageEnhance, ImageFilter, ImageFont, Image
    im = _fit(img)
    im = ImageEnhance.Contrast(im).enhance(1.1)
    im = ImageEnhance.Color(im).enhance(1.15)
    im = ImageEnhance.Sharpness(im).enhance(1.3)
    title = clean_lines(title).upper()
    if style not in STYLES or style == "plain" or not title:
        return im
    d = ImageDraw.Draw(im)
    size, lines = 116, []
    while size >= 44:       # cỡ lớn: ≤ 3 dòng; nhỏ dần thì cho thêm dòng (tới 6) — KHÔNG cắt mất dòng người dùng gõ
        font = ImageFont.truetype(str(FONT), size)
        lines = _wrap(d, title, font, 920)
        if len(lines) <= (3 if size >= 80 else 6) and all(d.textlength(l, font=font) <= 960 for l in lines):
            break
        size -= 6
    size = max(size, 44)    # không vừa cả ở cỡ nhỏ nhất: font / dòng là của cỡ 44 -> khoảng dòng cũng theo cỡ đó
    lines = lines[:6]
    lh = int(size * 1.16)
    if style == "band":
        pad = 34
        bw = max(d.textlength(l, font=font) for l in lines)
        d.rectangle((W / 2 - bw / 2 - pad, TITLE_TOP - 26, W / 2 + bw / 2 + pad, TITLE_TOP + lh * len(lines) + 6),
                    fill=(255, 214, 0))
        for k, l in enumerate(lines):
            d.text((W / 2, TITLE_TOP + k * lh), l, font=font, fill=(18, 18, 18), anchor="ma")
        return im
    # chữ trắng viền đen + bóng mờ, dòng cuối vàng nhấn (khi > 1 dòng)
    sh = Image.new("L", im.size, 0)
    sd = ImageDraw.Draw(sh)
    for k, l in enumerate(lines):
        sd.text((W / 2, TITLE_TOP + k * lh), l, font=font, fill=220, anchor="ma", stroke_width=12, stroke_fill=220)
    im.paste((0, 0, 0), mask=sh.filter(ImageFilter.GaussianBlur(22)))
    d = ImageDraw.Draw(im)
    for k, l in enumerate(lines):
        col = (255, 222, 40) if len(lines) > 1 and k == len(lines) - 1 else (255, 255, 255)
        d.text((W / 2, TITLE_TOP + k * lh), l, font=font, fill=col, anchor="ma",
               stroke_width=max(6, size // 13), stroke_fill=(0, 0, 0))
    return im


def _cleaned(d: Path, k: int, flip: bool = False):
    from PIL import Image, ImageOps
    c = d / f"c{k}.jpg"
    if c.is_file():
        return Image.open(c).convert("RGB")
    f = d / f"f{k}.jpg"
    if not f.is_file():
        raise CoverError("Thiếu khung hình đã lưu — bấm Tạo lại cover")
    img = clean_text(Image.open(f).convert("RGB"))
    if flip:
        img = ImageOps.mirror(img)
    # video gốc độ phân giải thấp (576p / 720p): phóng khung bằng Real-ESRGAN trước khi dựng cover 1080×1920 —
    # ~1 s, không GPU thì giữ nguyên (upscale.image)
    from . import upscale
    img = upscale.image(img)
    img.save(c, quality=93)
    return img


def use_image(data: Path, pid: int, vid: str, img: Path, title: str = "") -> dict:
    """Cover làm sẵn (video gửi từ Create): dùng nguyên ảnh, không xoá chữ / không vẽ tiêu đề. Tạo lại cover = làm từ video như cũ."""
    from PIL import Image
    d = folder(data, pid, vid)
    with _lock(d.name):
        tmp = d.with_name(d.name + ".new")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        with Image.open(img) as im:
            im = im.convert("RGB")
            im.save(tmp / "f0.jpg", quality=93)
            im.save(tmp / "cover.jpg", quality=92)
            th = im.copy()
            th.thumbnail((360, 640), Image.LANCZOS)
            th.save(tmp / "t0.jpg", quality=85)
        st = {"cands": [{"t": 0.0, "score": 0}], "pick": 0, "title": short_title(title), "style": "plain", "ai": False, "ai_err": "",
              "off": False, "flip": False, "made": int(time.time()), "from_create": True}
        _save_state(tmp, st)
        shutil.rmtree(d, ignore_errors=True)
        tmp.replace(d)
        return st


def _render(d: Path, st: dict) -> None:
    if st.get("from_create") and st.get("pick", 0) == 0:          # cover của Create: giữ nguyên ảnh
        shutil.copyfile(d / "f0.jpg", d / "cover.tmp.jpg")
        (d / "cover.tmp.jpg").replace(d / "cover.jpg")
        return
    img = compose(_cleaned(d, st["pick"], bool(st.get("flip"))), st.get("title") or "", st.get("style") or "frame")
    tmp = d / "cover.tmp.jpg"
    img.save(tmp, quality=92)
    tmp.replace(d / "cover.jpg")


# ---------------- tạo / sửa ----------------

def make(data: Path, pid: int, vid: str, video: Path, caption: str, desc_vi: str = "", hflip: bool = False,
         style: str = "frame", use_ai: bool = True, step=None) -> dict:
    """Tạo cover mới từ video gốc (ghi đè cover cũ). Trả về state."""
    from PIL import Image, ImageOps
    step = step or (lambda s: None)
    if not video.is_file():
        raise CoverError("Không còn file video gốc trên máy để lấy khung hình")
    d = folder(data, pid, vid)
    with _lock(d.name):
        old = state(data, pid, vid) or {}
        step("Cover: chọn khung hình")
        cands = candidates(video)
        tmp = d.with_name(d.name + ".new")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        thumbs = []
        for k, c in enumerate(cands):
            img = grab(video, c["t"])
            img.save(tmp / f"f{k}.jpg", quality=93)
            th = ImageOps.mirror(img) if hflip else img.copy()
            th.thumbnail((360, 640), Image.LANCZOS)
            th.save(tmp / f"t{k}.jpg", quality=85)
            thumbs.append(tmp / f"t{k}.jpg")
        st = {"cands": cands, "pick": 0, "title": short_title(caption), "style": style if style in STYLES else "frame",
              "ai": False, "ai_err": "", "off": bool(old.get("off")), "flip": bool(hflip), "made": int(time.time())}
        if use_ai:
            st.update(_ask_ai(thumbs, caption, desc_vi, step))
        _render(tmp, st)
        _save_state(tmp, st)
        shutil.rmtree(d, ignore_errors=True)
        tmp.replace(d)
        return st


def _ask_ai(thumbs: list[Path], caption: str, desc_vi: str, step) -> dict:
    from . import ai
    if not ai.ready():
        return {"ai_err": "Chưa có AI (Tài khoản › AI)"}
    step("Cover: AI chọn khung + viết tiêu đề")
    try:
        k, title = ai_pick(thumbs, caption, desc_vi)
    except Exception as e:      # noqa: BLE001 — AI lỗi: dùng khung điểm cao nhất
        return {"ai_err": str(e)[:200]}
    return {"pick": k, "title": title or short_title(caption), "ai": True, "ai_err": ""}


def edit(data: Path, pid: int, vid: str, pick: int | None = None, title: str | None = None,
         style: str | None = None, off: bool | None = None, ai_again: tuple[str, str] | None = None) -> dict:
    """Sửa cover đã có (chọn khung khác, sửa tiêu đề, đổi kiểu, bật / tắt, AI chọn lại từ khung đã lưu)."""
    d = folder(data, pid, vid)
    with _lock(d.name):
        st = state(data, pid, vid)
        if not st:
            raise CoverError("Video này chưa có cover")
        if ai_again is not None:
            thumbs = [d / f"t{k}.jpg" for k in range(len(st["cands"]))]
            r = _ask_ai(thumbs, *ai_again, lambda s: None)
            if r.get("ai_err"):
                raise CoverError("AI chưa chọn được: " + r["ai_err"])
            st.update(r)
        if st.get("from_create") and ((title is not None and clean_lines(title) != st.get("title"))
                                      or (style is not None and style in STYLES and style != st.get("style"))):
            st.pop("from_create")          # sửa tiêu đề / kiểu = làm cover kiểu kênh từ ảnh của Create
        if pick is not None:
            if not 0 <= pick < len(st["cands"]):
                raise CoverError("Không có khung này")
            st["pick"] = pick
        if title is not None:
            st["title"] = clean_lines(title)
        if style is not None and style in STYLES:
            st["style"] = style
        if off is not None:
            st["off"] = bool(off)
        _render(d, st)
        _save_state(d, st)
        return st
