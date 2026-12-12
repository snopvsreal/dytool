"""Dựng video "Tìm quy luật dãy số" từ đề (puzzles.py) + thời lượng lời đọc từng bước.

Vẽ bằng numpy + OpenCV (đường nét khử răng cưa LINE_AA) + Pillow (chữ, font Be Vietnam Pro), mỗi khung 1080×1920 đẩy
thẳng vào FFmpeg qua ống (rawvideo) — không ghi khung hình ra đĩa. Phần tử đã vẽ xong được dán vào "nền" cố định, mỗi
khung chỉ vẽ phần tử đang chạy hiệu ứng -> nhanh; khung đứng yên gửi lại đúng bộ đệm cũ.

Hiệu ứng: vạch nối / đường cong "vẽ dần", chữ hiện mờ + thu nhỏ dần về đúng cỡ, đáp án nảy lên. Tiếng "pop" khi mỗi
phần tử hiện, "tích" lúc đếm ngược, "ding" khi ra đáp án (tự tổng hợp bằng numpy, không dùng file âm thanh ngoài).
"""
from __future__ import annotations

import math
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
SR = 44100
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"

BG_TOP, BG_BOT = (48, 50, 56), (26, 27, 31)
LINE = (214, 214, 210)
YELLOW = "#FFE14D"
# Hệ màu chung mọi dạng (người dùng 2026-12-11 "chữ nhiều màu quá" — skill colour-palette 60-30-10): chữ chính INK,
# nhãn / vạch phụ MUTED, 1 màu nhấn ACCENT duy nhất (số liệu đề toán đố, đếm ngược, đáp án).
INK = "#ECEDEF"
MUTED = "#8E949C"
ACCENT = "#FFD54A"
HEAD_Y, HEAD_X = 300, 104       # hàng đầu trang: tên dạng bài (trái) · watermark (phải)
ANIM = 0.45                  # giây hiệu ứng mỗi phần tử
THINK = 3                    # giây đếm ngược "suy nghĩ"
GAP = 0.3                    # lặng giữa 2 lượt đọc (đoạn đọc đã cắt lặng đầu / cuối — studio._trim)


def hexrgb(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


@lru_cache(maxsize=64)
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / f"BeVietnamPro-{weight}.ttf"), size)


@lru_cache(maxsize=512)
def sprite(text: str, weight: str, size: int, color: str, box: str = "") -> np.ndarray:
    """Chữ -> ảnh RGBA (numpy) vừa khít. box = màu viền khung (nhãn tên quy luật)."""
    f = font(weight, size)
    l, t, r, b = f.getbbox(text)
    pad = 22 if box else 4
    w, h = r - l + pad * 2, b - t + pad * 2
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if box:
        d.rectangle([1, 1, w - 2, h - 2], outline=hexrgb(box) + (255,), width=2, fill=(44, 46, 52, 235))
    d.text((pad - l, pad - t), text, font=f, fill=hexrgb(color) + (255,))
    return np.asarray(im).copy()


def background(watermark: str = "") -> np.ndarray:
    y = np.linspace(0, 1, H)[:, None, None]
    top, bot = np.array(BG_TOP, float), np.array(BG_BOT, float)
    img = top * (1 - y) + bot * y
    img = np.broadcast_to(img, (H, W, 3)).copy()
    # tối dần ra mép (vignette nhẹ)
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - H * 0.42) / (H * 0.7)) ** 2)
    img *= (1 - 0.35 * np.clip(r, 0, 1) ** 2)[..., None]
    img = img.clip(0, 255).astype(np.uint8)
    if watermark:                       # watermark = góc phải hàng đầu trang, xám nhỏ (trước: chữ to mờ giữa khung)
        sp = sprite(watermark, "Medium", 36, MUTED)
        blit(img, sp, W - HEAD_X - sp.shape[1] / 2, HEAD_Y, 0.85)
    return img


def head_title(text: str) -> np.ndarray:
    """Tên dạng bài ở hàng đầu trang (trái), xám nhỏ — cùng kiểu mọi dạng."""
    return sprite(text, "Medium", 40, MUTED)


def blit(dst: np.ndarray, sp: np.ndarray, cx: float, cy: float, alpha: float = 1.0, scale: float = 1.0) -> None:
    if alpha <= 0:
        return
    if abs(scale - 1) > 1e-3:
        sp = cv2.resize(sp, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    h, w = sp.shape[:2]
    x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    xa, ya, xb, yb = max(x0, 0), max(y0, 0), min(x0 + w, W), min(y0 + h, H)
    if xa >= xb or ya >= yb:
        return
    s = sp[ya - y0:yb - y0, xa - x0:xb - x0]
    a = (s[..., 3:4].astype(np.float32) / 255.0) * alpha
    roi = dst[ya:yb, xa:xb]
    roi[:] = (roi * (1 - a) + s[..., :3] * a).astype(np.uint8)


def ease(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


# ---------------------------------------------------------------- bố cục


class Layout:
    def __init__(self, p: dict):
        self.p = p
        n = len(p["terms"])
        self.n = n
        has_up = any(e["kind"] == "arc" and e.get("above") for e in p["els"])
        self.y0 = 640 if has_up else 580
        self.title_y, self.ask_y = 300, (450 if has_up else 420)
        xl, xr = 120, 960
        self.slot = (xr - xl) / (n - 1)
        self.xl = xl
        rows = max(e["row"] for e in p["els"])
        # giãn hàng cho khối lời giải dùng hết phần giữa khung (đáy ~1380 px: dưới đó là chữ / nút của TikTok)
        self.gap = max(160, min(240, (1380 - self.y0) / (rows + 0.4)))
        biggest = max(len(str(t)) for t in p["terms"])
        self.num_size = 66 if biggest <= 3 else 56
        self.by = {e["id"]: e for e in p["els"]}

    def x(self, col: float) -> float:
        return self.xl + col * self.slot

    def y(self, row: int) -> float:
        return self.y0 + row * self.gap

    @staticmethod
    def col(e: dict) -> str:
        """Màu theo VAI TRÒ (bỏ màu từng phần tử của puzzles.py): đáp án vàng, nhãn quy luật / cung xám, còn lại INK."""
        if e.get("answer"):
            return ACCENT
        if e["kind"] in ("tag", "arc"):
            return MUTED
        return INK

    def spr(self, e: dict) -> np.ndarray:
        if e["kind"] == "tag":
            return sprite(e["text"], "Medium", 40, INK, box=MUTED)
        if e["kind"] == "comma":
            return sprite(",", "Bold", self.num_size, "#F4F4F2")
        if e["row"] == 0:
            return sprite(e["text"], "Bold", self.num_size, self.col(e))
        size = 46
        while size > 26:
            sp = sprite(e["text"], "Bold", size, self.col(e))
            if sp.shape[1] <= self.slot * 0.98 or e["col"] % 1:
                return sp
            size -= 2
        return sprite(e["text"], "Bold", size, self.col(e))

    def center(self, e: dict) -> tuple[float, float]:
        if e["kind"] == "tag":
            return W / 2, self.y(e["row"]) + 10
        if e["kind"] == "comma":          # ngay sau số đứng trước (số rộng hẹp khác nhau)
            i = int(e["col"])
            right = self.box(self.by[f"t{i}"])[2]
            nxt = self.by.get(f"t{i + 1}")
            left = self.box(nxt)[0] if nxt else self.x(i + 1) - 40      # trước ô trống (gạch dưới rộng 80 px)
            return max(right + 8, (right + left) / 2 - 4), self.y0 + self.num_size * 0.08
        return self.x(e["col"]), self.y(e["row"])

    def box(self, e: dict) -> tuple[float, float, float, float]:
        sp = self.spr(e)
        cx, cy = self.center(e)
        h, w = sp.shape[:2]
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def path(self, e: dict) -> list[np.ndarray]:
        """Đường nối của phần tử (để vẽ dần), mỗi phần là mảng điểm."""
        link = e.get("link")
        if e["kind"] == "arc":
            par = self.by.get("t0")
            hh = (self.box(par)[3] - self.box(par)[1]) / 2 if par else 30
            x1, x2, y = self.x(e["col"]), self.x(e["col2"]), self.y0
            sgn = -1 if e.get("above") else 1
            ys = y + sgn * (hh + 6)
            t = np.linspace(0, 1, 40)
            px = x1 + (x2 - x1) * t
            py = ys + sgn * 64 * np.sin(np.pi * t)
            return [np.stack([px, py], 1)]
        if not link or not e.get("parents"):
            return []
        _, top, _, _ = self.box(e)
        cx, _ = self.center(e)
        pts = []
        if link in ("split", "drop"):
            par = self.by[e["parents"][0]]
            px, _ = self.center(par)
            pb = self.box(par)[3] + 6
            if link == "drop":
                return [np.array([[px, pb], [cx, top - 8]], float)]
            w = min((self.box(e)[2] - self.box(e)[0]) * 0.32, 34)
            apex = np.array([px, pb])
            return [np.array([apex, [cx - w, top - 6]], float), np.array([apex, [cx + w, top - 6]], float)]
        if link == "cup":
            a, b = self.by[e["parents"][0]], self.by[e["parents"][1]]
            ax, bx = self.center(a)[0], self.center(b)[0]
            ay, by = self.box(a)[3] + 6, self.box(b)[3] + 6
            y0 = max(ay, by)
            ymid = min(top - 6, y0 + 58)          # cong nông; chữ ở xa thì nối thêm 1 vạch thẳng
            yc = 2 * ymid - y0
            t = np.linspace(0, 1, 40)[:, None]
            p0, p1, p2 = np.array([ax + 10, y0]), np.array([(ax + bx) / 2, yc]), np.array([bx - 10, y0])
            curve = (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2
            if top - 6 - ymid > 12:
                mid = np.array([(ax + bx) / 2, ymid])
                curve = np.vstack([curve[:20], [mid, [cx, top - 6], mid], curve[20:]])
            pts.append(curve)
        return pts

    def label_pos(self, e: dict) -> tuple[float, float]:
        """Chữ của cung (kind arc) nằm trên đỉnh / dưới đáy cung."""
        par = self.by.get("t0")
        hh = (self.box(par)[3] - self.box(par)[1]) / 2 if par else 30
        x = (self.x(e["col"]) + self.x(e["col2"])) / 2
        sgn = -1 if e.get("above") else 1
        return x, self.y0 + sgn * (hh + 6 + 64 + 26)


def draw_path(img: np.ndarray, parts: list[np.ndarray], p: float, color=LINE, width: int = 4) -> None:
    if p <= 0:
        return
    for pts in parts:
        seg = np.diff(pts, axis=0)
        lens = np.hypot(seg[:, 0], seg[:, 1])
        total = lens.sum()
        want = total * min(p, 1.0)
        acc, out = 0.0, [pts[0]]
        for i, L in enumerate(lens):
            if acc + L >= want:
                f = (want - acc) / L if L else 0
                out.append(pts[i] + seg[i] * f)
                break
            out.append(pts[i + 1])
            acc += L
        arr = (np.array(out) * 16).round().astype(np.int32).reshape(-1, 1, 2)
        cv2.polylines(img, [arr], False, color, width, cv2.LINE_AA, shift=4)


def draw_el(img: np.ndarray, L: Layout, e: dict, p: float) -> None:
    """Vẽ phần tử ở tiến độ p (0..1; ≥1 = xong). Vạch vẽ trong 60 % đầu, chữ hiện trong 60 % cuối."""
    parts = L.path(e)
    if parts:
        draw_path(img, parts, (p / 0.6) if p < 1 else 1.0,
                  hexrgb(MUTED) if e["kind"] == "arc" else LINE)
    q = (p - (0.4 if parts else 0.0)) / (0.6 if parts else 1.0)
    if q <= 0:
        return
    sp = L.spr(e) if e["kind"] != "arc" else sprite(e["text"], "Medium", 38, MUTED)
    cx, cy = L.label_pos(e) if e["kind"] == "arc" else L.center(e)
    if e.get("answer"):
        k = ease(q)
        scale = 1 + 0.45 * math.sin(math.pi * min(q * 1.2, 1)) * (1 - k * 0.3) if q < 1 else 1.0
        blit(img, sp, cx, cy, min(1.0, q * 2.5), scale)
    else:
        k = ease(q)
        blit(img, sp, cx, cy, k, 1.18 - 0.18 * k if q < 1 else 1.0)


# ---------------------------------------------------------------- dòng thời gian


def pre_time(pre: str, say: str, dur: float) -> float:
    """Giây giọng đọc xong câu dẫn `pre` (phần đầu của `say`, lượt đọc dài `dur`): tỉ lệ thời lượng đọc tự nhiên
    (âm tiết + nghỉ ở dấu câu — cùng cách studio xin thời lượng cho giọng đọc)."""
    from .. import phrasing
    from ..vi_numbers import spoken
    whole = phrasing.natural_duration(spoken(say))
    part = phrasing.natural_duration(spoken(pre)) + phrasing.SENT_PAUSE
    return dur * min(0.9, part / max(whole, 0.1))


def timeline(p: dict, durs: list[float], think: float = THINK) -> dict:
    """Mốc thời gian: lời đọc từng bước (start, dur), lúc mỗi phần tử bắt đầu hiện, đếm ngược, tổng thời lượng."""
    t = 1.6                                     # sau khi tiêu đề + dãy số hiện ra
    if p.get("format") == "word":
        t = 0.5                                 # toán đố: đề hiện ngay, giọng vào luôn — 1,6 s im lặng đầu video = mất người xem
    say, show = [], {}
    count_at = None
    for i, (s, d) in enumerate(zip(p["steps"], durs)):
        say.append((t, d))
        ids = s["show"]
        if ids:
            lead = 0.15
            if "_sol" not in show and any(not str(x).startswith("_") for x in ids) and i > p.get("count_after", 0):
                show["_sol"] = t                # nhãn "Lời giải" hiện TRƯỚC, khi giọng bắt đầu bước giải đầu
            if s.get("pre"):                    # câu dẫn ở đầu bước ("Hết giờ! Bạn ra bao nhiêu?…"): chờ đọc xong
                lead = max(lead, pre_time(s["pre"], s["say"], d) + 0.1)
            a = t + lead
            b = max(a, t + max(0.5, d * 0.85 - ANIM))
            for j, eid in enumerate(ids):
                show[eid] = a + (b - a) * (j / max(len(ids) - 1, 1)) if len(ids) > 1 else a
        t += d + GAP
        if i == p.get("count_after", 0) and think:
            count_at = t
            t += think + TIMEUP + 0.05          # giọng đọc tiếp khi màn "Hết giờ!" đã tắt hẳn
    if show.get("ans") is not None:            # đáp án nảy lên đúng lúc đọc tới số cuối (gần cuối câu)
        st = next(i for i, s in enumerate(p["steps"]) if "ans" in s["show"])
        k = p["steps"][st]
        at = say[st][0] + say[st][1] * 0.72
        if k.get("pre"):                        # sau "Và đáp án là…": 0,72 của PHẦN CÒN LẠI
            pt = pre_time(k["pre"], k["say"], say[st][1])
            at = say[st][0] + pt + (say[st][1] - pt) * 0.72
        show["ans"] = max(show["ans"], at)
    return {"say": say, "show": show, "count": count_at, "think": think, "total": t + 1.0}


# ---------------------------------------------------------------- âm thanh


def _tone(freqs, dur, decay, vol) -> np.ndarray:
    n = int(SR * dur)
    tt = np.arange(n) / SR
    env = np.exp(-tt * decay) * np.minimum(1, tt / 0.004)
    sig = sum(np.sin(2 * np.pi * f * tt) for f in freqs) / len(freqs)
    return (sig * env * vol).astype(np.float32)


def _pop() -> np.ndarray:
    n = int(SR * 0.07)
    tt = np.arange(n) / SR
    f = 700 + 900 * tt / 0.07
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 45) * 0.16).astype(np.float32)


def read_audio(path: Path) -> np.ndarray:
    """Bất kỳ file âm thanh -> float32 mono 44,1 kHz (qua FFmpeg)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32)


def build_audio(tl: dict, clips: list[Path | None], out: Path, sfx: bool = True) -> None:
    buf = np.zeros(int(SR * (tl["total"] + 0.5)), np.float32)

    def put(sig: np.ndarray, at: float) -> None:
        i = int(at * SR)
        j = min(len(buf), i + len(sig))
        if j > i:
            buf[i:j] += sig[:j - i]
    for (start, _d), clip in zip(tl["say"], clips):
        if clip:
            put(read_audio(clip) * 0.95, start)
    if sfx:
        pop = _pop()
        for eid, at in tl["show"].items():
            if eid != "ans" and not eid.startswith("_"):
                put(pop, at)
        if tl["count"] is not None:
            tick = _tone([1500], 0.07, 45, 0.10)
            for k in range(int(tl["think"])):
                put(tick, tl["count"] + k)
            end = tl["count"] + tl["think"]                 # chuông "Hết giờ!": 2 nốt đi xuống
            put(_tone([1046.5, 1568], 0.45, 7, 0.22), end)
            put(_tone([784, 1174.7], 0.8, 4.5, 0.22), end + 0.17)
        if "ans" in tl["show"]:
            put(_tone([1318.5, 1760, 2637], 1.2, 3.5, 0.22), tl["show"]["ans"])
    peak = float(np.abs(buf).max() or 1)
    if peak > 0.98:
        buf *= 0.98 / peak
    pcm = (buf * 32767).astype(np.int16)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ---------------------------------------------------------------- khung hình


TIMEUP = 0.9                 # giây màn "Hết giờ!" sau đếm ngược — tắt HẲN trước khi giọng đọc tiếp
ORANGE = ACCENT              # 1 màu nhấn cho đếm ngược / Hết giờ (trùng màu số liệu đề — skill colour-palette)


def _back(x: float) -> float:
    """Ease-out-back: vượt quá 1 chút rồi về — nảy."""
    x = min(max(x, 0.0), 1.0) - 1
    return 1 + 2.4 * x ** 3 + 1.4 * x ** 2


def countdown(img: np.ndarray, t: float, tl: dict, cx: int, cy: int) -> bool:
    """Đếm ngược + màn "Hết giờ!" (người dùng 2026-12-11: đoạn hết giờ "giật giật khựng" — vòng cũ làm lại từ đầu
    mỗi giây rồi biến mất ngay). Vòng cạn LIỀN suốt `think` giây, số nảy nhẹ khi đổi, giây cuối chuyển cam; hết giờ:
    chữ "Hết giờ!" nảy ra + vòng loé lan ra rồi mờ đi trong TIMEUP giây. True = đang vẽ (khung có chuyển động)."""
    c, think = tl.get("count"), tl.get("think") or 0
    if c is None or not think or not (c <= t < c + think + TIMEUP):
        return False
    r = 80
    if t < c + think:
        e = t - c
        left = think - e
        num = int(math.ceil(left - 1e-6))
        into = 1 - (left - (num - 1))                    # 0 -> 1 trong giây của số hiện tại
        col = ORANGE
        appear = min(1.0, e / 0.25)
        cv2.circle(img, (cx, cy), r, (62, 64, 70), 10, cv2.LINE_AA)
        if left > 0.02:
            cv2.ellipse(img, (cx, cy), (r, r), -90, 0, 360 * left / think, hexrgb(col), 10, cv2.LINE_AA)
        sc = 1 + 0.28 * (1 - _back(into / 0.28)) if into < 0.28 else 1.0
        blit(img, sprite(str(num), "Bold", 88, col), cx, cy - 4, appear, max(0.6, sc))
        blit(img, sprite("Dừng lại đoán thử!", "Medium", 40, "#8E949C"), cx, cy + r + 56, appear)
        return True
    e = t - (c + think)
    fade = 1.0 if e < TIMEUP - 0.22 else max(0.0, (TIMEUP - e) / 0.22)
    k = min(1.0, e / 0.45)                               # vòng loé lan ra
    rr = int(r + 140 * (1 - (1 - k) ** 2))
    a = (1 - k) * fade
    if a > 0.02:
        ov = img.copy()
        cv2.circle(ov, (cx, cy), rr, hexrgb(ORANGE), max(2, int(10 * (1 - k))), cv2.LINE_AA)
        cv2.addWeighted(ov, a, img, 1 - a, 0, img)
    blit(img, sprite("Hết giờ!", "Bold", 100, ORANGE), cx, cy, fade, max(0.3, _back(e / 0.32)))
    return True



class Scene:
    def __init__(self, p: dict, tl: dict, opts: dict | None = None):
        self.p, self.tl, self.o = p, tl, opts or {}
        self.L = Layout(p)
        self.base = background(self.o.get("watermark", ""))
        self.title = head_title(p["title"])
        self.tx = HEAD_X + self.title.shape[1] / 2
        self.ask = sprite(p["ask"], "Medium", 40, MUTED)
        # phần tử + lúc hiện: hàng 0 hiện ngay đầu video (trừ đáp án)
        self.items = []
        for i, e in enumerate(self.p["els"]):
            if e["row"] == 0 and e["kind"] == "num" and not e.get("answer"):
                at = 0.55 + 0.11 * e["col"]
            else:
                at = tl["show"].get(e["id"])
            if at is not None:
                self.items.append((at, e))
        for i in range(self.L.n - 1):          # dấu phẩy giữa các số, hiện cùng số đứng sau
            self.items.append((0.55 + 0.11 * (i + 1), {"id": f"comma{i}", "kind": "comma", "row": 0,
                                                       "col": i + 0.5, "text": ","}))
        self.items.sort(key=lambda x: x[0])
        self.canvas = self.base.copy()
        self.done: set = set()
        self.intro_done = False
        self.blank_on = True
        self._had = False

    def _blank(self, img: np.ndarray) -> None:
        cx, cy = self.L.x(self.L.n - 1), self.L.y0
        hh = self.L.num_size * 0.45
        cv2.line(img, (int(cx - 40), int(cy + hh)), (int(cx + 40), int(cy + hh)), hexrgb(ACCENT), 5, cv2.LINE_AA)

    def _countdown(self, img: np.ndarray, t: float) -> bool:
        return countdown(img, t, self.tl, W // 2, int(self.L.y(3) + 40))

    def frame(self, t: float) -> np.ndarray | None:
        """Khung ở thời điểm t; None = giống khung trước (không có gì chuyển động)."""
        moving = False
        # tiêu đề + câu hỏi hiện dần trong 0,5 s đầu
        if not self.intro_done:
            k = ease(t / 0.5)
            img = self.base.copy()
            blit(img, self.title, self.tx, HEAD_Y, k)
            blit(img, self.ask, HEAD_X + self.ask.shape[1] / 2, self.L.ask_y, ease((t - 0.25) / 0.4))
            if t >= 0.7:
                self.canvas = img
                blit(self.canvas, self.title, self.tx, HEAD_Y)
                blit(self.canvas, self.ask, HEAD_X + self.ask.shape[1] / 2, self.L.ask_y)
                self.intro_done = True
            else:
                return img
        img = None
        changed = False
        for at, e in self.items:
            if e["id"] in self.done or t < at:
                continue
            prog = (t - at) / ANIM
            if prog >= 1:
                draw_el(self.canvas, self.L, e, 1.0)
                self.done.add(e["id"])
                if e.get("answer"):
                    self.blank_on = False
                changed = True
                continue
            if img is None:
                img = self.canvas.copy()
                if self.blank_on and not e.get("answer"):
                    self._blank(img)
            draw_el(img, self.L, e, prog)
            moving = True
        if img is None:
            img = self.canvas.copy()
        if self.blank_on and t >= 1.2:
            self._blank(img)
        if self._countdown(img, t):
            moving = True
        outro = self.o.get("outro_text")
        if outro and t >= self.tl["say"][-1][0]:
            k = ease((t - self.tl["say"][-1][0]) / 0.5)
            blit(img, sprite(outro, "Medium", 40, MUTED), W / 2, min(H - 420, self.L.y(5) + 60), k)
            moving = moving or k < 1
        if not (moving or changed) and t >= 1.3 and self._had:
            return None
        self._had = True
        return img

    def still(self, t: float) -> np.ndarray:
        """1 khung bất kỳ (ảnh xem trước / cover) — dựng lại từ đầu tới t."""
        s = Scene(self.p, self.tl, self.o)
        img = None
        for ti in np.arange(0, t + 1e-6, 1 / FPS):
            f = s.frame(float(ti))
            img = f if f is not None else img
        return img.copy()


def scene(p: dict, tl: dict, opts: dict | None = None):
    """Dãy số (puzzles.py) = Scene; các dạng bảng (formats.py) = board.BoardScene."""
    if p.get("format", "seq") != "seq":
        from .board import BoardScene
        return BoardScene(p, tl, opts)
    return Scene(p, tl, opts)


def cover(p: dict, tl: dict, out: Path, opts: dict | None = None) -> None:
    """Ảnh cover: đề bài đầy đủ + dấu "?" cam to ở ô trống + lời thách đố (không lộ đáp án)."""
    if p.get("format", "seq") != "seq":
        from .board import cover as bcover
        return bcover(p, tl, out, opts)
    s = Scene(p, {**tl, "count": None}, opts)
    img = s.still(1.6)
    L = s.L
    blit(img, sprite("?", "Bold", 110, ACCENT), L.x(L.n - 1), L.y0 - 6)
    blit(img, sprite("Bạn tìm ra không?", "Bold", 68, INK), W / 2, L.y(2) + 40)
    Image.fromarray(img).save(out, quality=92)


def encode(p: dict, tl: dict, audio: Path, out: Path, opts: dict | None = None, on_progress=None) -> None:
    """Vẽ từng khung -> FFmpeg (H.264 crf 18 + AAC). on_progress(phần trăm) để báo tiến độ / Dừng."""
    sc = scene(p, tl, opts)
    n = int(math.ceil(tl["total"] * FPS))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", str(audio), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-af", f"loudnorm=I=-14:TP=-1.5,aresample={SR}", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        last = None
        for i in range(n):
            img = sc.frame(i / FPS)
            if img is not None:
                last = img.tobytes()
            proc.stdin.write(last)
            if on_progress and i % 15 == 0:
                on_progress(i * 100 // n)
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        if proc.wait() != 0:
            raise RuntimeError(f"FFmpeg lỗi khi dựng video: {err[-400:]}")
    except BaseException:
        proc.kill()
        raise
