"""Vẽ các dạng "bảng" của dytool Create (formats.py: mẹo tính nhẩm, hình khối, toán đố) — cùng phong cách với
render.py (nền tối, tiêu đề vàng, đếm ngược "Dừng lại đoán thử!", đáp án cam nảy lên), khác ở phần giữa:

- vùng ĐỀ (zone q): các dòng xếp dọc từ dưới tiêu đề, hiện dần ngay đầu video;
- vùng LỜI GIẢI (zone s): mỗi dòng hiện theo lời đọc, xếp dưới đề (đếm ngược nằm đúng chỗ này lúc chưa giải);
- dòng "eq" = token hình khối (vẽ bằng Pillow, khử răng cưa bằng vẽ to rồi thu nhỏ) + chữ.
Không đủ chỗ thì thu nhỏ cả vùng lời giải (rồi vùng đề) tới khi vừa khung an toàn (đáy ~1560 px — dưới đó là chữ /
nút của TikTok).
"""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import formats
from .render import ANIM, H, HEAD_X, HEAD_Y, W, YELLOW, background, blit, ease, font, head_title, hexrgb, sprite

LEFT, RIGHT = 70, W - 70
INK = "#ECEDEF"
MUTED = "#8E949C"
ACCENT = "#FFD54A"
PX0, PX1, PAD = 56, W - 56, 48      # khung đề + đệm trong
TX, TW = PX0 + PAD, W - 2 * (56 + 48)
BOTTOM = 1560


@lru_cache(maxsize=64)
def shape_sprite(key: str, size: int) -> np.ndarray:
    """Hình khối màu (RGBA), vẽ gấp 4 lần rồi thu nhỏ cho mép mịn."""
    k = 4
    s = size * k
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = hexrgb(INK) + (255,)          # hình khối cùng 1 màu, phân biệt bằng hình dạng (1 màu nhấn — colour-palette)
    m = s * 0.08
    if key == "tri":
        d.polygon([(s / 2, m), (s - m, s - m * 1.4), (m, s - m * 1.4)], fill=col)
    elif key == "sq":
        d.rectangle([m * 1.4, m * 1.4, s - m * 1.4, s - m * 1.4], fill=col)
    elif key == "cir":
        d.ellipse([m, m, s - m, s - m], fill=col)
    elif key == "dia":
        d.polygon([(s / 2, m), (s - m * 1.6, s / 2), (s / 2, s - m), (m * 1.6, s / 2)], fill=col)
    else:                                                       # ngôi sao 5 cánh
        cx = cy = s / 2
        R, r = s / 2 - m, (s / 2 - m) * 0.45
        pts = [(cx + (R if i % 2 == 0 else r) * math.sin(math.pi * i / 5),
                cy - (R if i % 2 == 0 else r) * math.cos(math.pi * i / 5) + s * 0.04) for i in range(10)]
        d.polygon(pts, fill=col)
    return np.asarray(im.resize((size, size), Image.LANCZOS)).copy()


def _hcat(parts: list[np.ndarray], gap: int = 6) -> np.ndarray:
    h = max(p.shape[0] for p in parts)
    w = sum(p.shape[1] for p in parts) + gap * (len(parts) - 1)
    out = np.zeros((h, w, 4), np.uint8)
    x = 0
    for p in parts:
        y = (h - p.shape[0]) // 2
        out[y:y + p.shape[0], x:x + p.shape[1]] = p
        x += p.shape[1] + gap
    return out


def eq_sprite(tokens: tuple, size: int, color: str = INK) -> np.ndarray:
    parts = []
    for kind, v in tokens:
        if kind == "s":
            parts.append(shape_sprite(v, int(size * 1.05)))
        else:
            parts.append(sprite(v.strip(), "Bold", size, color))
    return _hcat(parts, gap=int(size * 0.22))


HL = "#FFD54A"         # số trong câu đề
# Hệ màu / chữ cho toán đố (người dùng 2026-12-11 "chữ nhiều màu quá, xấu" — skill colour-palette 60-30-10, typography
# ≤ 3 độ đậm, spacing lưới 8px): nền 60 % · khung đề 30 % (sáng hơn nền 1 bậc + viền mảnh) · 1 màu nhấn 10 % (vàng) CHỈ
# cho số liệu đề, đếm ngược, đáp án. Còn lại 2 màu trung tính: INK (chữ chính) và MUTED (nhãn). Độ đậm: Medium (thân),
# SemiBold (câu hỏi), Bold (đáp án).
CARD = (38, 40, 46)


def _wrap(f, words: list[str], width: int) -> list[list[str]]:
    lines, cur = [], []
    for w in words:
        if cur and f.getlength(" ".join(cur + [w])) > width:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def _glue(text: str) -> list[str]:
    """Tách từ, nhưng giữ số dính với từ ngay sau ("132 cái", "8 mét") và dấu phép tính dính 2 bên
    ("50 × 2", "= 100") để không ngắt dòng giữa chừng."""
    out: list[str] = []
    for w in text.split():
        prev = out[-1] if out else ""
        if out and (any(c.isdigit() for c in prev.split(" ")[-1]) and len(prev) < 14
                    or prev.split(" ")[-1] in ("×", "−", "+", "=", ":", "-")
                    or w in ("×", "−", "+", "=", ":", "-")):
            out[-1] = f"{prev} {w}"
        else:
            out.append(w)
    return out


def balanced(f, text: str, width: int, by_clause: bool = False) -> list[str]:
    """Ngắt dòng cân bằng `subtitles.wrap_line` (dùng chung với phụ đề Reup): ít dòng nhất, dòng dài gần bằng nhau,
    không cắt đôi từ ghép ("ốc sên"), ưu tiên ngắt sau dấu phẩy / trước chữ nối, số không tách khỏi chữ sau.
    by_clause (căn trái) = mỗi vế câu 1 dòng nếu vừa khổ (người dùng 2026-12-11 "không cân đối")."""
    from ..subtitles import wrap_line
    if by_clause and ", " in text:
        parts = [c + "," for c in text.split(", ")]
        parts[-1] = parts[-1][:-1]
        if all(f.getlength(c) <= width for c in parts):
            return parts
    glued = " ".join(_glue(text))
    meas = lambda t: f.getlength(t.replace(" ", " "))     # noqa: E731
    return [ln.replace(" ", " ") for ln in wrap_line(glued, width, meas, max_lines=5)]


def para_sprite(text: str, size: int, color: str, weight: str = "SemiBold", width: int = RIGHT - LEFT,
                hl: bool = False, center: bool = True, line: float = 1.32, by_clause: bool = False,
                under: bool = True) -> np.ndarray:
    """Đoạn văn ngắt dòng cân. hl = số liệu của đề: chữ vàng + gạch chân (cụm số + đơn vị ngay sau)."""
    f = font(weight, size)
    lines = balanced(f, text, width, by_clause)
    lh = int(size * (line + (0.08 if hl else 0)))
    asc, desc = f.getmetrics()
    wid = int(max(f.getlength(ln) for ln in lines)) + 4
    im = Image.new("RGBA", (wid, lh * (len(lines) - 1) + asc + desc + 12), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    sp_w = f.getlength(" ")
    uy = asc + max(3, size // 10)
    for i, ln in enumerate(lines):
        x = (wid - f.getlength(ln)) / 2 if center else 0
        ws = ln.split(" ")
        for j, w in enumerate(ws):
            num = hl and any(ch.isdigit() for ch in w)
            unit = False
            c = HL if (num or unit) else color
            d.text((x, i * lh), w, font=f, fill=hexrgb(c) + (255,))
            wl = f.getlength(w.rstrip(".,?"))
            if (num or unit) and under:                      # gạch chân cả khoảng trắng giữa số và đơn vị
                x0 = x - (sp_w if unit else 0)
                d.rectangle([x0, i * lh + uy, x + wl, i * lh + uy + max(3, size // 16)], fill=hexrgb(HL) + (255,))
            x += f.getlength(w) + sp_w
    return np.asarray(im).copy()


def hook_sprite(text: str, size: int) -> np.ndarray:
    """Thẻ mở đầu: chữ to căn giữa, vạch vàng phía trên (đề dài — người dùng 2026-12-10 "mở đầu ấn tượng")."""
    body = para_sprite(text, size, "#FFFFFF", "ExtraBold", width=820, line=1.22)
    bar_h, gap = 12, int(size * 0.55)
    out = np.zeros((bar_h + gap + body.shape[0], body.shape[1], 4), np.uint8)
    bw = 160
    x0 = (body.shape[1] - bw) // 2
    out[:bar_h, x0:x0 + bw] = hexrgb(YELLOW) + (255,)
    out[bar_h + gap:] = body
    return out


def facts_sprite(facts: list[str], find: str, size: int, width: int = RIGHT - LEFT) -> np.ndarray:
    """Thẻ TÓM TẮT đề: nhãn + các ô số liệu (viền xanh) + dòng cần tìm (vàng). Nền thẻ tối, góc vuông."""
    pad, gap = int(size * 0.5), int(size * 0.32)
    lab = sprite("Tóm tắt", "SemiBold", int(size * 0.62), "#9AA0A8")
    chips = []
    for t in facts:
        tx = sprite(t, "Bold", size, "#F4F4F2")
        cp = int(size * 0.32)
        ch = np.zeros((tx.shape[0] + 2 * cp, tx.shape[1] + 2 * cp + 8, 4), np.uint8)
        b = 4
        ch[:, :] = (0, 0, 0, 0)
        ch[:b, :] = ch[-b:, :] = hexrgb("#5BD7FF") + (255,)
        ch[:, :b] = ch[:, -b:] = hexrgb("#5BD7FF") + (255,)
        y0, x0 = cp, cp + 4
        ch[y0:y0 + tx.shape[0], x0:x0 + tx.shape[1]] = tx
        chips.append(ch)
    inner = width - 2 * pad
    rows, cur, cw = [], [], 0
    for c in chips:
        if cur and cw + gap + c.shape[1] > inner:
            rows.append(cur)
            cur, cw = [], 0
        cw += (gap if cur else 0) + c.shape[1]
        cur.append(c)
    if cur:
        rows.append(cur)
    fd = _fit(lambda z: sprite(find, "ExtraBold", z, YELLOW), int(size * 1.08), inner)
    h = pad + lab.shape[0] + gap + sum(max(c.shape[0] for c in r) for r in rows) + gap * (len(rows) - 1) \
        + int(gap * 1.4) + fd.shape[0] + pad
    out = np.zeros((h, width, 4), np.uint8)
    out[:, :] = CARD + (235,)
    out[:, :6] = hexrgb(YELLOW) + (255,)

    def put(sp, x, y):
        a = sp[..., 3:4].astype(np.float32) / 255
        reg = out[y:y + sp.shape[0], x:x + sp.shape[1]]
        reg[..., :3] = (sp[..., :3] * a + reg[..., :3] * (1 - a)).astype(np.uint8)
        reg[..., 3] = np.maximum(reg[..., 3], sp[..., 3])
    y = pad
    put(lab, pad + 6, y)
    y += lab.shape[0] + gap
    for r in rows:
        x = pad + 6
        rh = max(c.shape[0] for c in r)
        for c in r:
            put(c, x, y + (rh - c.shape[0]) // 2)
            x += c.shape[1] + gap
        y += rh + gap
    y += int(gap * 0.4)
    put(fd, pad + 6, y)
    return out


def _fit(make, size: int, maxw: int = RIGHT - LEFT) -> np.ndarray:
    sp = make(size)
    while sp.shape[1] > maxw and size > 24:
        size -= 3
        sp = make(size)
    return sp


class Board:
    """Bố cục: sprite + toạ độ tâm từng phần tử, vị trí đếm ngược. k = hệ số phóng chữ + khoảng cách.
    Vùng đề q có 2 chồng cùng bắt đầu ở y0: phần tử TẠM (`until`: câu đề, ẩn khi thẻ tóm tắt hiện) và phần tử GIỮ
    LẠI (thẻ tóm tắt, phép tính…). Lời giải xếp dưới chồng giữ lại; thẻ mở đầu (zone hook) giữa màn hình."""

    def __init__(self, p: dict, k: float = 1.0):
        self.p, self.k = p, k
        self.title = head_title(p["title"])
        self.title_y = HEAD_Y
        self.ask = sprite(p["ask"], "Medium", 40, MUTED) if p.get("ask") else None
        top = HEAD_Y + 44                                   # khung đề ngay dưới hàng đầu trang
        self.ask_y = top + PAD + 22
        y0 = top + PAD + (68 if self.ask is not None else 0)
        self.sp, self.pos = {}, {}
        # đề dài (toán đố): đề + lời giải căn trái theo CÙNG 1 lề, như vở / bảng (người dùng 2026-12-11 "không cân
        # đối" — trước đề căn trái, lời giải căn giữa, mỗi dòng 1 cỡ). Tiêu đề vẫn giữa.
        self.left = any(e.get("type") == "para" and e["zone"] == "q" for e in p["els"])
        self.title_x = HEAD_X + self.title.shape[1] / 2
        self.panel = None
        self.sol_label = None
        if self.left:
            self._layout_word(k)
            return
        self._top = top
        ytmp = ykeep = y0
        for e in p["els"]:
            if e["zone"] == "hook":
                sp = hook_sprite(e["text"], max(56, int(92 * min(k, 1.1))))
                self.sp[e["id"]] = sp
                self.pos[e["id"]] = (W / 2, H * 0.46)
                continue
            if e["zone"] != "q":
                continue
            sp = self._sprite(e, k)
            self.sp[e["id"]] = sp
            tmp = bool(e.get("until"))
            y = ytmp if tmp else ykeep
            cx = LEFT + sp.shape[1] / 2 if (e.get("type") == "facts" or self.left) else W / 2
            self.pos[e["id"]] = (cx, y + sp.shape[0] / 2)
            y += sp.shape[0] + int((44 if e.get("type") == "eq" else 30) * k)
            if tmp:
                ytmp = y
            else:
                ykeep = y
        last_gap = int((44 if any(e.get("type") == "eq" for e in p["els"] if e["zone"] == "q") else 30) * k)
        pb = ykeep - last_gap + PAD
        self.panel = (PX0, self._top, PX1, pb)               # khung đề như toán đố
        ytmp = max(ytmp, pb)
        ykeep = pb
        self.tmp_bottom = ytmp
        self.q_bottom = ykeep
        has_s = any(e["zone"] == "s" for e in p["els"])
        paras = any(e.get("type") == "para" and e["zone"] == "q" for e in p["els"])
        self.div_y = None
        y = ykeep + 48
        if has_s:                               # nhãn "Lời giải" (xám, giữa) — hiện trước các dòng giải
            self.sol_label = sprite("Lời giải", "Medium", 40, MUTED)
            self.sol_pos = (W / 2, y + self.sol_label.shape[0] / 2)
            y += self.sol_label.shape[0] + 24
        self.s_top = y
        steps = [e for e in p["els"] if e["zone"] == "s" and e.get("type", "text") == "text" and not e.get("answer")]
        same = min((e.get("size", 60) for e in steps), default=0) if paras else 0
        for e in p["els"]:
            if e["zone"] != "s":
                continue
            if same and e in steps:
                e = {**e, "size": same}
            sp = self._sprite(e, k)
            self.sp[e["id"]] = sp
            y += int(14 * k) if e.get("answer") else 0
            self.pos[e["id"]] = (LEFT + sp.shape[1] / 2 if self.left else W / 2, y + sp.shape[0] / 2)
            y += sp.shape[0] + int(34 * k)
        self.bottom = max(y, ytmp)
        # đếm ngược: giữa khoảng trống dưới phần đề còn lại (lúc đó lời giải chưa hiện)
        self.count_y = min((self.q_bottom + max(y, self.q_bottom + 500)) / 2, BOTTOM - 160)

    def _layout_word(self, k: float) -> None:
        """Toán đố: nhãn "Bài toán đố" xám nhỏ -> khung đề (chữ INK, số vàng, câu hỏi SemiBold) -> nhãn "Lời giải" ->
        các dòng giải cùng cỡ, cùng màu INK -> đáp án Bold vàng. Mọi chữ thẳng 1 lề trái TX; khoảng cách lưới 8px."""
        p = self.p
        g = lambda v: int(round(v * k / 8) * 8) or 8        # noqa: E731 — bội số 8px
        self.title = sprite(p["title"], "Medium", 40, MUTED)
        self.title_x = TX + self.title.shape[1] / 2
        self.title_y = 300
        top = self.title_y + self.title.shape[0] // 2 + 24
        y = top + PAD
        qs = [e for e in p["els"] if e["zone"] == "q"]
        for i, e in enumerate(qs):
            last = i == len(qs) - 1
            sp = para_sprite(e["text"], max(30, int(52 * k)), INK, "SemiBold" if last else "Medium", width=TW,
                             hl=True, center=False, by_clause=True, line=1.45, under=False)
            self.sp[e["id"]] = sp
            self.pos[e["id"]] = (TX + sp.shape[1] / 2, y + sp.shape[0] / 2)
            y += sp.shape[0] + (g(24) if not last else 0)
        bottom = y + PAD
        self.panel = (PX0, top, PX1, bottom)
        self.tmp_bottom = self.q_bottom = bottom
        self.div_y = None
        y = bottom + g(48)
        self.sol_label = sprite("Lời giải", "Medium", 40, MUTED)
        self.sol_pos = (TX + self.sol_label.shape[1] / 2, y + self.sol_label.shape[0] / 2)
        y += self.sol_label.shape[0] + g(24)
        size = max(28, int(48 * k))
        for e in p["els"]:
            if e["zone"] != "s":
                continue
            if e.get("answer"):
                y += g(16)
                z = max(40, int(84 * k))
                while font("Bold", z).getlength(e["text"]) > TW and z > 40:
                    z -= 4
                sp = para_sprite(e["text"], z, ACCENT, "Bold", width=TW, center=False)
            elif e.get("type") == "eq":
                sp = self._sprite(e, k)
            else:
                sp = para_sprite(e["text"], size, INK, "Medium", width=TW, center=False, line=1.3)   # cùng 1 cách vẽ = cùng mép trái
            self.sp[e["id"]] = sp
            self.pos[e["id"]] = (TX + sp.shape[1] / 2, y + sp.shape[0] / 2)
            y += sp.shape[0] + g(24)
        self.bottom = y
        self.count_y = min((bottom + max(y, bottom + 520)) / 2, BOTTOM - 160)

    def _sprite(self, e: dict, k: float) -> np.ndarray:
        size = max(26, int(e.get("size", 60) * k))
        t = e.get("type")
        if not self.left:                       # màu theo vai trò: đáp án vàng, còn lại INK; ≤ Bold
            e = {**e, "color": ACCENT if e.get("answer") else INK,
                 "weight": "Bold" if e.get("weight", "Bold") in ("Bold", "ExtraBold") else e.get("weight")}
        if t == "eq":
            return _fit(lambda z: eq_sprite(tuple(map(tuple, e["tokens"])), z, e.get("color", INK)), size)
        if t == "para":
            return para_sprite(e["text"], size, e.get("color", "#F4F4F2"), e.get("weight", "SemiBold"), hl=e.get("hl"),
                               center=not self.left, by_clause=self.left)
        if t == "facts":
            return facts_sprite(e["facts"], e["find"], size)
        sp = _fit(lambda z: sprite(e["text"], e.get("weight", "Bold"), z, e.get("color", "#F4F4F2")), size)
        full = font(e.get("weight", "Bold"), size).getlength(e["text"])
        if e["zone"] == "s" and not e.get("answer") and full > 1.08 * (RIGHT - LEFT):
            # dòng giải dài: xuống dòng cân, giữ cỡ chữ (thu nhỏ thì mỗi dòng 1 cỡ, nhìn lệch)
            sp = para_sprite(e["text"], size, e.get("color", "#F4F4F2"), e.get("weight", "Bold"), line=1.22,
                             center=not self.left)
        return sp


FILL = 1440          # đáy khối nội dung mong muốn (chừa chỗ cho chữ cuối video phía dưới)


def layout(p: dict) -> Board:
    """Phóng / thu cả bố cục cho khối nội dung kín khung: k lớn nhất mà đáy ≤ FILL (tối đa 1,6 lần)."""
    k = 1.6
    while k > 0.55:
        b = Board(p, k)
        if b.bottom <= FILL:
            return b
        k -= 0.05
    return Board(p, 0.55)


class BoardScene:
    """Mỗi khung: nền cố định (tiêu đề + phần tử đã hiện xong, chưa bị ẩn) dựng lại khi tập đó đổi, phần tử đang hiện /
    đang ẩn vẽ đè lên. Khung không đổi gì -> None (encode gửi lại khung cũ)."""

    def __init__(self, p: dict, tl: dict, opts: dict | None = None):
        self.p, self.tl, self.o = p, tl, opts or {}
        self.B = layout(p)
        self.base = background(self.o.get("watermark", ""))
        self.at: dict = {}
        qi = 0
        said = {i for st in p["steps"] for i in st["show"]}     # phần tử hiện theo lời đọc
        for e in p["els"]:
            if e["id"] in tl["show"]:
                self.at[e["id"]] = tl["show"][e["id"]]
            elif e["zone"] == "q" and e["id"] not in said:       # đề hiện ngay đầu video (tính nhẩm, hình khối)
                self.at[e["id"]] = 0.55 + 0.3 * qi
                qi += 1
        self.els = [e for e in p["els"] if e["id"] in self.at and e["id"] in self.B.sp]
        self.gone = {e["id"]: self.at[e["until"]] for e in self.els if e.get("until") in self.at}
        self._sol_at = tl["show"].get("_sol")
        self.head = None            # nền + tiêu đề (+ câu hỏi) sau phần mở
        self.canvas = None
        self.key = None
        self._had = False

    def _draw(self, img: np.ndarray, e: dict, q: float, out: bool = False) -> None:
        sp = self.B.sp[e["id"]]
        cx, cy = self.B.pos[e["id"]]
        k = ease(q)
        if out:                                     # đang ẩn: mờ dần + trôi lên nhẹ
            blit(img, sp, cx, cy - 30 * k, 1 - k, 1.0 + (0.06 * k if e["zone"] == "hook" else 0))
            return
        if q >= 1:
            blit(img, sp, cx, cy)
        elif e.get("answer"):
            scale = 1 + 0.4 * math.sin(math.pi * min(q * 1.2, 1)) * (1 - k * 0.3)
            blit(img, sp, cx, cy, min(1.0, q * 2.5), scale)
        elif e.get("type") in ("para", "facts"):
            blit(img, sp, cx, cy + 28 * (1 - k), k)
        elif e["zone"] == "hook":
            blit(img, sp, cx, cy, k, 1.18 - 0.18 * k)
        else:
            blit(img, sp, cx, cy, k, 1.12 - 0.12 * k)

    def _panel(self, img: np.ndarray, a: float) -> None:
        """Khung đề: nền sáng hơn 1 bậc (trắng 4 %) + viền 1px trắng 10 %, góc vuông."""
        if not self.B.panel or a <= 0:
            return
        x0, y0, x1, y1 = self.B.panel
        reg = img[y0:y1, x0:x1].astype(np.float32)
        reg = reg * (1 - 0.045 * a) + 255 * 0.045 * a
        img[y0:y1, x0:x1] = reg.clip(0, 255).astype(np.uint8)
        ov = img.copy()
        cv2.rectangle(ov, (x0, y0), (x1 - 1, y1 - 1), (255, 255, 255), 2)
        cv2.addWeighted(ov, 0.10 * a, img, 1 - 0.10 * a, 0, img)

    def _divider(self, img: np.ndarray, k: float) -> None:
        """Toán đố: nhãn "Lời giải" hiện cùng dòng giải đầu. Dạng khác: vạch ngắn giữa đề và lời giải."""
        if self.B.sol_label is not None:
            blit(img, self.B.sol_label, *self.B.sol_pos, k)
            return
        if self.B.div_y is None:
            return
        half = int(90 * k)
        if half > 2:
            y = int(self.B.div_y)
            cv2.line(img, (W // 2 - half, y), (W // 2 + half, y), (88, 92, 100), 4, cv2.LINE_AA)

    def _countdown(self, img: np.ndarray, t: float) -> bool:
        from .render import countdown
        return countdown(img, t, self.tl, W // 2, int(min(self.B.count_y, BOTTOM - 140)))

    def frame(self, t: float) -> np.ndarray | None:
        if self.head is None:
            k = ease(t / 0.5)
            img = self.base.copy()
            self._panel(img, k)
            blit(img, self.B.title, self.B.title_x, self.B.title_y, k, 1.1 - 0.1 * k)
            if self.B.ask is not None:
                blit(img, self.B.ask, TX + self.B.ask.shape[1] / 2, self.B.ask_y, ease((t - 0.25) / 0.4))
            if t < 0.7:
                return img
            self.head = self.base.copy()
            self._panel(self.head, 1.0)
            blit(self.head, self.B.title, self.B.title_x, self.B.title_y)
            if self.B.ask is not None:
                blit(self.head, self.B.ask, TX + self.B.ask.shape[1] / 2, self.B.ask_y)
        settled, live = [], []
        for e in self.els:
            a, g = self.at[e["id"]], self.gone.get(e["id"], math.inf)
            if t < a or t >= g + ANIM:
                continue
            if t >= g:
                live.append((e, (t - g) / ANIM, True))
            elif t >= a + ANIM:
                settled.append(e)
            else:
                live.append((e, (t - a) / ANIM, False))
        key = tuple(e["id"] for e in settled) + (self._sol_at is not None and t >= self._sol_at + ANIM,)
        changed = key != self.key
        if changed:
            self.canvas = self.head.copy()
            if self._sol_at is not None and t >= self._sol_at + ANIM:
                self._divider(self.canvas, 1.0)
            for e in settled:
                self._draw(self.canvas, e, 1.0)
            self.key = key
        img = self.canvas.copy()
        if self._sol_at is not None and self._sol_at <= t < self._sol_at + ANIM:
            self._divider(img, ease((t - self._sol_at) / ANIM))
            changed = True
        for e, q, out in live:
            self._draw(img, e, q, out)
        moving = bool(live)
        if self._countdown(img, t):
            moving = True
        outro = self.o.get("outro_text")
        if outro and t >= self.tl["say"][-1][0]:
            k = ease((t - self.tl["say"][-1][0]) / 0.5)
            osp = sprite(outro, "Medium", 40, MUTED)
            ox = TX + osp.shape[1] / 2 if self.B.left else W / 2
            blit(img, osp, ox, min(H - 300, self.B.bottom + 70), k)
            moving = moving or k < 1
        if not (moving or changed) and self._had:
            return None
        self._had = True
        return img

    def still(self, t: float) -> np.ndarray:
        from .render import FPS
        s = BoardScene(self.p, self.tl, self.o)
        img = None
        for ti in np.arange(0, t + 1e-6, 1 / FPS):
            f = s.frame(float(ti))
            img = f if f is not None else img
        return img.copy()


def cover(p: dict, tl: dict, out, opts: dict | None = None) -> None:
    """Cover: tiêu đề + đề bài đầy đủ + dấu ? + lời thách đố."""
    said = {i for st in p["steps"] for i in st["show"]}
    qs = [e["id"] for e in p["els"] if e["zone"] == "q" and e["id"] in said]     # đề dài: các câu đề đọc từng câu
    if qs and all(i in tl.get("show", {}) for i in qs):
        show = {i: tl["show"][i] for i in qs}
        s = BoardScene(p, {**tl, "count": None, "show": show, "say": [(1e9, 0)]}, opts)
        img = s.still(max(show.values()) + 0.6)
        y = max(s.B.tmp_bottom, s.B.q_bottom) + 140
    else:
        s = BoardScene(p, {**tl, "count": None, "show": {}, "say": [(1e9, 0)]}, opts)
        n_q = sum(1 for e in p["els"] if e["zone"] == "q")
        img = s.still(0.55 + 0.3 * n_q + 0.6)
        y = min(s.B.count_y, BOTTOM - 120)
    y = min(y, BOTTOM - 160)
    blit(img, sprite("?", "Bold", 140, ACCENT), W / 2, y - 40)
    blit(img, sprite("Bạn tìm ra không?", "Bold", 68, INK), W / 2, y + 100)
    Image.fromarray(img).save(out, quality=92)
