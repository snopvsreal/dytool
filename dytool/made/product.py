"""Mẫu quảng cáo quần áo (Create): ảnh sản phẩm của shop -> AI đọc ảnh -> người dùng duyệt -> video dựng bằng HyperFrames.

Người dùng 2026-12-15: "ảnh sản phẩm gốc gửi vào tool tự phân tích ảnh và dựng video quảng cáo, phải có mẫu riêng dùng đi dùng
lại", "quảng cáo quần áo". Bàn với Codex: AI chỉ tả điều NHÌN thấy, chất liệu / giá / ưu đãi do người dùng nhập; mẫu = thứ tự
cảnh + kiểu (không chứa ảnh / lời / giá), bản chụp của mẫu nằm trong dự án để sửa mẫu sau không đổi video cũ; cảnh thiếu dữ
liệu tự bỏ.

Dữ liệu sản phẩm (`clean`): name, kind, material, colors, sizes, size_note, fit, hook, cta, mix, price, old_price, until,
photos [{f, w, h}] (file trong <dự án>/photos), points [{img, x, y, label, say}] (x, y = 0..1 trên ảnh đã xoay đúng chiều).
Kịch bản giữ khoá "product" (như "data" của datavid) -> hyper.build vẽ bằng `parts`, không gọi AI vẽ."""
from __future__ import annotations

import html as _html
import json
import re
import threading
import time
from pathlib import Path

from .datavid import _js, _lines

# ---------------------------------------------------------------- mẫu

SCENES = {"hook": "Mở đầu", "detail": "Chi tiết", "mix": "Gợi ý phối", "colors": "Các màu", "sizes": "Size", "price": "Giá & ưu đãi",
          "cta": "Kêu gọi mua"}
BGS = {"blur": "Nền mờ từ ảnh", "dark": "Nền tối", "light": "Nền sáng"}
BUILTIN = [
    {"id": "detail", "name": "Chi tiết đáng tiền", "scenes": ["hook", "detail", "mix", "price", "cta"], "bg": "blur", "points": 3, "subs": True},
    {"id": "sale", "name": "Ưu đãi nhanh", "scenes": ["hook", "price", "sizes", "cta"], "bg": "dark", "points": 1, "subs": True},
    {"id": "colors", "name": "Nhiều màu", "scenes": ["hook", "colors", "detail", "sizes", "cta"], "bg": "light", "points": 1, "subs": True},
    {"id": "short", "name": "15 giây", "scenes": ["hook", "detail", "price", "cta"], "bg": "blur", "points": 2, "subs": False},
]
MAX_PHOTOS, MAX_POINTS = 8, 4
CTA = "Bấm vào giỏ hàng để chọn size nhé"


def clean_tpl(t: dict) -> dict:
    sc = [x for x in (t.get("scenes") or []) if x in SCENES]
    sc = list(dict.fromkeys(sc)) or ["hook", "detail", "cta"]
    if "hook" in sc:                                         # mở đầu luôn đứng đầu, kêu gọi luôn cuối
        sc = ["hook"] + [x for x in sc if x != "hook"]
    if "cta" in sc:
        sc = [x for x in sc if x != "cta"] + ["cta"]
    try:
        pts = max(1, min(MAX_POINTS, int(t.get("points") or 3)))
    except (TypeError, ValueError):
        pts = 3
    tid = str(t.get("id") or "")
    return {"id": tid if re.fullmatch(r"[a-z0-9]{1,16}", tid) else "", "name": " ".join(str(t.get("name") or "Mẫu").split())[:40] or "Mẫu",
            "scenes": sc, "bg": t.get("bg") if t.get("bg") in BGS else "blur", "points": pts, "subs": bool(t.get("subs", True))}


class Templates:
    """Mẫu có sẵn (không sửa / xoá) + mẫu người dùng lưu ở data/made/product_templates.json."""

    def __init__(self, root: Path):
        self.f, self._lock = root / "product_templates.json", threading.Lock()

    def _mine(self) -> list[dict]:
        try:
            return [clean_tpl(x) for x in json.loads(self.f.read_text("utf-8-sig"))]
        except (OSError, ValueError, TypeError):
            return []

    def all(self) -> list[dict]:
        return [dict(clean_tpl(x), builtin=True) for x in BUILTIN] + [dict(x, builtin=False) for x in self._mine() if x["id"]]

    def get(self, tid: str) -> dict:
        return next((x for x in self.all() if x["id"] == tid), dict(clean_tpl(BUILTIN[0]), builtin=True))

    def _save(self, rows: list[dict]) -> None:
        tmp = self.f.with_name(self.f.name + ".tmp")
        tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.f)

    def save(self, t: dict, tid: str = "") -> dict:
        """Lưu mẫu của người dùng: tid rỗng / là mẫu có sẵn = mẫu mới."""
        with self._lock:
            rows = self._mine()
            t = clean_tpl(t)
            if tid and any(x["id"] == tid for x in rows):
                t["id"] = tid
                rows = [t if x["id"] == tid else x for x in rows]
            else:
                if any(x["name"].lower() == t["name"].lower() for x in rows + [clean_tpl(b) for b in BUILTIN]):
                    raise ValueError(f"Đã có mẫu tên {t['name']} — đặt tên khác")
                if len(rows) >= 30:
                    raise ValueError("Đã có 30 mẫu — xoá bớt mẫu không dùng")
                import secrets
                t["id"] = "u" + secrets.token_hex(5)
                while any(x["id"] == t["id"] for x in rows):
                    t["id"] = "u" + secrets.token_hex(5)
                rows.append(t)
            self._save(rows)
            return t

    def remove(self, tid: str) -> None:
        with self._lock:
            self._save([x for x in self._mine() if x["id"] != tid])


# ---------------------------------------------------------------- dữ liệu sản phẩm

def _s(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def _money(v) -> int:
    """'199k', '199.000đ', '1tr2' -> 199000 / 1200000; rỗng / sai = 0."""
    t = str(v or "").lower().replace(" ", "").replace("đ", "").replace("vnd", "").replace("₫", "")
    if not t:
        return 0
    m = re.fullmatch(r"(\d+)(?:tr|triệu)(\d{0,3})", t)
    if m:
        return int(m.group(1)) * 1_000_000 + (int(m.group(2).ljust(3, "0")) * 1000 if m.group(2) else 0)
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)k", t)
    if m:
        return int(round(float(m.group(1).replace(",", ".")) * 1000))
    t = t.replace(".", "").replace(",", "")
    return int(t) if t.isdigit() and len(t) <= 10 else 0


def vnd(v: int) -> str:
    return f"{v:,}".replace(",", ".") + "đ"


def clean(d: dict) -> dict:
    photos = []
    for p in (d.get("photos") or [])[:MAX_PHOTOS]:
        if isinstance(p, dict) and re.fullmatch(r"p\d{1,2}\.jpg", str(p.get("f") or "")):
            photos.append({"f": p["f"], "w": max(1, int(p.get("w") or 1)), "h": max(1, int(p.get("h") or 1))})
    pts = []
    for p in (d.get("points") or [])[:MAX_POINTS]:
        if not isinstance(p, dict) or not _s(p.get("label"), 28):
            continue
        try:
            img, x, y = int(p.get("img") or 0), float(p.get("x")), float(p.get("y"))
        except (TypeError, ValueError):
            continue
        if 0 <= img < len(photos) and 0 <= x <= 1 and 0 <= y <= 1:
            pts.append({"img": img, "x": round(x, 4), "y": round(y, 4), "label": _s(p["label"], 28), "say": _s(p.get("say"), 140)})
    colors = [c[0].upper() + c[1:] for c in (_s(x, 20) for x in (d.get("colors") or []) if x) if c][:6]
    price, old = _money(d.get("price")), _money(d.get("old_price"))
    return {"name": _s(d.get("name"), 60), "kind": _s(d.get("kind"), 40), "material": _s(d.get("material"), 40), "colors": colors,
            "sizes": _s(d.get("sizes"), 40), "size_note": _s(d.get("size_note"), 120), "fit": _s(d.get("fit"), 60),
            "hook": _s(d.get("hook"), 100), "cta": _s(d.get("cta"), 90), "mix": _s(d.get("mix"), 140),
            "price": price, "old_price": old if old > price > 0 else 0, "until": _s(d.get("until"), 30),
            "photos": photos, "points": pts, "tpl": clean_tpl(d.get("tpl") or BUILTIN[0])}


# ---------------------------------------------------------------- AI đọc ảnh

PROMPT = """Bạn là người viết quảng cáo quần áo cho shop online Việt Nam. Xem {n} ảnh sản phẩm ({names}) — cùng 1 sản phẩm.
Trả về DUY NHẤT 1 đối tượng JSON (không markdown), tiếng Việt có dấu:
{{"name": tên ngắn ≤ 6 từ (vd "Áo sơ mi linen cổ tàu"), "kind": loại đồ, "colors": [các màu THẤY trong ảnh],
 "surface": tả bề mặt vải nhìn thấy (vd "vải dệt thô, có độ rủ") — KHÔNG khẳng định chất liệu,
 "fit": dáng (vd "rộng, dài qua hông"),
 "points": [tối đa 4 chi tiết THẤY RÕ đáng khoe: {{"img": số thứ tự ảnh từ 1, "x": 0-100 (% từ trái), "y": 0-100 (% từ trên),
            "label": nhãn ≤ 4 từ, "say": 1 câu đọc ≤ 18 từ nêu lợi ích của chi tiết đó}}],
 "hook": câu mở ≤ 14 từ gây tò mò, nói với người xem,
 "mix": 1 câu gợi ý phối đồ + dịp mặc ≤ 22 từ,
 "cta": câu kêu gọi ≤ 12 từ (vd "Bấm giỏ hàng chọn size ngay nhé"),
 "caption": caption ≤ 150 ký tự + 3-5 hashtag}}
Luật: chỉ nói điều nhìn thấy trong ảnh; KHÔNG bịa chất liệu, giá, khuyến mãi, số lượng bán, đánh giá, thương hiệu, "hàng
hiệu", "chính hãng", "bán chạy"; không dùng chữ viết hoa toàn bộ, không emoji trong câu đọc; x, y là toạ độ đúng chỗ chi tiết."""


def _json_obj(txt: str) -> dict:
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("AI không trả về JSON")
    return json.loads(txt[a:b + 1])


def analyze(photos: list[Path], provider: str | None = None) -> dict:
    """Ảnh (đã xoay đúng chiều, thu nhỏ) -> gợi ý điền form. Lỗi AI -> AIError / ValueError."""
    from .. import ai
    names = ", ".join(f"{i + 1}.jpg" for i in range(len(photos)))
    try:
        d = _json_obj(ai.ask(PROMPT.format(n=len(photos), names=names), provider=provider, images=photos, timeout=300))
    except ValueError:
        d = _json_obj(ai.ask(PROMPT.format(n=len(photos), names=names) + "\nNHẮC LẠI: chỉ 1 đối tượng JSON.",
                             provider=provider, images=photos, timeout=300))
    pts = []
    for p in d.get("points") or []:
        try:
            pts.append({"img": int(p.get("img") or 1) - 1, "x": float(p.get("x")) / 100, "y": float(p.get("y")) / 100,
                        "label": p.get("label"), "say": p.get("say")})
        except (TypeError, ValueError, AttributeError):
            continue
    caption = _s(d.get("caption"), 600)
    return {"name": d.get("name"), "kind": d.get("kind"), "colors": d.get("colors") or [], "surface": _s(d.get("surface"), 120),
            "fit": d.get("fit"), "points": pts, "hook": d.get("hook"), "mix": d.get("mix"), "cta": d.get("cta"), "caption": caption}


def prepare_photo(src: Path, dst: Path, side: int = 1600) -> tuple[int, int]:
    """Xoay theo EXIF, bỏ trong suốt (nền trắng), thu cạnh dài ≤ side, JPG. -> (w, h). Không phải ảnh -> ValueError."""
    from PIL import Image, ImageOps
    try:
        with Image.open(src) as im:
            if im.width * im.height > 60_000_000:              # kiểm tra trước khi giải mã: ảnh quá nhiều điểm ảnh làm hết RAM
                raise ValueError(f"{src.name}: ảnh quá lớn ({im.width}×{im.height})")
            im.draft("RGB", (side * 2, side * 2))              # JPEG: giải mã sẵn ở cỡ nhỏ
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            im = im.convert("RGB")
            im.thumbnail((side, side), Image.LANCZOS)
            dst.parent.mkdir(parents=True, exist_ok=True)
            im.save(dst, quality=90)
            return im.size
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError(f"{src.name}: không phải ảnh đọc được") from e


# ---------------------------------------------------------------- kịch bản

def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " và " + xs[-1]


def script(d: dict, outro: str = "") -> dict:
    """Sản phẩm + mẫu -> kịch bản {title, scenes [{id, say, show}], caption, product}. Cảnh thiếu dữ liệu tự bỏ."""
    d = clean(d)
    t, out = d["tpl"], []
    name = d["name"] or d["kind"] or "Sản phẩm mới"
    add = lambda kind, say, show, **kw: out.append({"id": f"s{len(out) + 1}", "say": say.strip(), "show": show, "kind": kind, **kw})   # noqa: E731
    for k in t["scenes"]:
        if k == "hook":
            add("hook", d["hook"] or f"{name}, xem kỹ nhé.", f"Ảnh chính + tên: {name}")
        elif k == "detail":
            for i, p in enumerate(d["points"][:t["points"]]):
                add("detail", p["say"] or f"Nhìn kỹ {p['label'][0].lower() + p['label'][1:]} nhé, rất đáng tiền.", f"Phóng vào chi tiết {p['label']} (ảnh {p['img'] + 1}, {p['x']:.2f},{p['y']:.2f})", pt=i)
        elif k == "mix" and d["mix"]:
            add("mix", d["mix"], f"Gợi ý phối: {d['mix']}")
        elif k == "colors" and len(d["colors"]) >= 2:
            add("colors", f"Có {len(d['colors'])} màu: {_join(d['colors'])}.", f"Lưới ảnh + màu: {', '.join(d['colors'])}")
        elif k == "sizes" and d["sizes"]:
            add("sizes", f"Size {d['sizes']}." + (f" {d['size_note']}" if d["size_note"] else ""), f"Size: {d['sizes']} {d['size_note']}")
        elif k == "price" and d["price"]:
            say = (f"Giá chỉ {vnd(d['price'])}, thay vì {vnd(d['old_price'])}." if d["old_price"] else f"Giá chỉ {vnd(d['price'])}.")
            add("price", say + (f" Ưu đãi đến {d['until']}." if d["until"] else ""), f"Giá {d['price']} cũ {d['old_price']} hạn {d['until']}")
        elif k == "cta":
            add("cta", d["cta"] or CTA, "Kêu gọi mua")       # không lấy câu kết của bộ nhận diện (thường là câu cho video kiến thức)
    if len(out) < 2:                                         # mẫu toàn cảnh thiếu dữ liệu: vẫn đủ 2 cảnh (mở đầu + kêu gọi)
        kinds = [x["kind"] for x in out]
        if "hook" not in kinds:
            out.insert(0, {"id": "", "say": d["hook"] or f"{name}, xem kỹ nhé.", "show": f"Ảnh chính + tên: {name}", "kind": "hook"})
        if "cta" not in kinds and len(out) < 2:
            out.append({"id": "", "say": d["cta"] or CTA, "show": "Kêu gọi mua", "kind": "cta"})
        for i, x in enumerate(out):
            x["id"] = f"s{i + 1}"
    for x in out:
        x["say"] = x["say"] if x["say"].endswith((".", "?", "!", "…")) else x["say"] + "."
    import unicodedata
    flat = lambda w: re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFD", w.lower().replace("đ", "d")).encode("ascii", "ignore").decode())  # noqa: E731
    tags = " ".join(dict.fromkeys("#" + flat(w) for w in (d["kind"], "thoitrang", "outfit") if w and flat(w)))
    return {"title": name, "way": "", "look": "", "scenes": [{k: v for k, v in x.items()} for x in out], "last": len(out), "facts": [],
            "caption": f"{name}{' — ' + d['mix'] if d['mix'] else ''} {tags}".strip()[:600], "product": d}


def cover_scene(sc: dict) -> int:
    return 0


# ---------------------------------------------------------------- hình

STAGE = (60, 380, 960, 900)       # x, y, w, h — dưới tiêu đề, trên phụ đề (y 1330); vùng an toàn TikTok
ZOOM = 2.3


def _fit(p: dict) -> tuple[float, float, float, float]:
    """Ảnh vừa khung (contain) -> left, top, w, h trong khung."""
    x0, y0, W, H = STAGE
    s = min(W / p["w"], H / p["h"])
    w, h = p["w"] * s, p["h"] * s
    return (W - w) / 2, (H - h) / 2, w, h


def parts(sc: dict) -> dict:
    """Kịch bản có "product" -> {"BACKGROUND", "CSS", "JS", "scenes"} cho hyper.assemble. Ảnh ở assets/<f>."""
    d = clean(sc["product"])
    esc = lambda s: _html.escape(str(s), quote=True)        # noqa: E731
    t, ph = d["tpl"], d["photos"]
    x0, y0, W, H = STAGE
    light = t["bg"] == "light"
    ink, sub = ("#14171c", "rgba(20,23,28,.6)") if light else ("#fff", "rgba(255,255,255,.6)")
    bgc = "#f3f1ec" if light else "#14171c"
    blur = (f'<div id="pv-blur" style="background-image:url(assets/{ph[0]["f"]})"></div>' if ph and t["bg"] == "blur" else "")
    imgs = []
    for i, p in enumerate(ph):
        l, tp, w, h = _fit(p)
        first = i == 0 and (sc["scenes"][0].get("kind") or "hook") != "colors"      # khung 0 đã có ảnh (cover / ảnh xem trước không đen)
        imgs.append(f'<div class="pv-ph" id="pv-ph{i}" style="{"opacity:1;" if first else ""}left:{l:.1f}px;top:{tp:.1f}px;width:{w:.1f}px;height:{h:.1f}px">'
                    f'<img src="assets/{p["f"]}" alt=""></div>')
    tfs = next((z for z in (64, 56, 48, 40) if _lines(sc["title"], z, W) <= 2), 36)
    css = f"""
#root{{background:{bgc};color:{ink}}}
#pv-blur{{position:absolute;inset:-60px;background-size:cover;background-position:center;filter:blur(48px) brightness(.45) saturate(1.1)}}
#pv-stage{{position:absolute;left:{x0}px;top:{y0}px;width:{W}px;height:{H}px;overflow:hidden}}
.pv-ph{{position:absolute;opacity:0;transform-origin:0 0}}
.pv-ph img{{display:block;width:100%;height:100%}}
#pv-title{{position:absolute;left:{x0}px;width:{W}px;top:262px;text-align:center;font-weight:800;font-size:{tfs}px;line-height:1.15}}
.pv-ring{{position:absolute;left:{x0 + W / 2 - 54:.0f}px;top:{y0 + H / 2 - 54:.0f}px;width:108px;height:108px;border-radius:50%;
  border:5px solid var(--dy-accent);box-shadow:0 0 0 4px rgba(0,0,0,.25)}}
.pv-line{{position:absolute;left:{x0 + W / 2 - 2.5:.0f}px;top:{y0 + 150}px;width:5px;height:{H / 2 - 150 - 54:.0f}px;background:var(--dy-accent);transform-origin:50% 100%}}
.pv-label{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + 56}px;text-align:center}}
.pv-label span{{display:inline-block;padding:14px 30px 18px;background:var(--dy-accent);color:#14171c;font-weight:800;font-size:54px;line-height:1.15}}
.pv-panel{{position:absolute;left:{x0 + 40}px;width:{W - 80}px;top:{y0 + 140}px;padding:48px 40px;text-align:center;
  background:{"rgba(255,255,255,.92)" if light else "rgba(12,14,18,.82)"}}}
.pv-k{{font-weight:600;font-size:36px;color:{sub};margin-bottom:18px}}
.pv-big{{font-weight:800;font-size:110px;line-height:1.05;color:var(--dy-accent)}}
.pv-old{{font-weight:600;font-size:52px;color:{sub};text-decoration:line-through;margin-top:10px}}
.pv-off{{display:inline-block;margin-top:22px;padding:8px 22px;background:var(--dy-accent);color:#14171c;font-weight:800;font-size:44px}}
.pv-until{{font-weight:600;font-size:38px;margin-top:22px}}
.pv-chips{{display:flex;flex-wrap:wrap;gap:16px;justify-content:center}}
.pv-chips b{{padding:12px 30px;border:3px solid currentColor;font-size:52px;font-weight:800}}
.pv-note{{font-weight:500;font-size:38px;line-height:1.3;margin-top:28px}}
.pv-mix{{font-weight:700;font-size:54px;line-height:1.25}}
.pv-grid{{position:absolute;left:{x0}px;top:{y0}px;width:{W}px;height:{H - 150}px;display:grid;gap:12px}}
.pv-grid div{{background-size:cover;background-position:center}}
.pv-cols{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + H - 118}px}}
.pv-cta{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + H - 260}px;text-align:center}}
.pv-cta span{{display:inline-block;padding:24px 44px 28px;background:var(--dy-accent);color:#14171c;font-weight:800;font-size:60px;line-height:1.2;max-width:{W}px}}
"""
    js, scenes = [], {}
    js.append('tl.fromTo("#pv-title", {opacity:0, y:24}, {opacity:1, y:0, duration:.5, ease:"power2.out"}, .05);')
    cur, ids = -1, [x["id"] for x in sc["scenes"]]

    def show(k: int, at: str) -> None:
        nonlocal cur
        if k == cur:
            return
        if cur >= 0:
            js.append(f'tl.to("#pv-ph{cur}", {{opacity:0, duration:.35}}, {at});')
        js.append(f'tl.to("#pv-ph{k}", {{opacity:1, duration:.35}}, {at});')
        cur = k

    if ph and (sc["scenes"][0].get("kind") or "hook") != "colors":
        cur = 0                                              # ảnh chính hiện sẵn từ khung đầu
    for x in sc["scenes"]:
        sid, kind = x["id"], x.get("kind") or ""
        at, end = f"S.{sid}.at", f"S.{sid}.end"
        html = ""
        if not ph:
            scenes[sid] = ""
            continue
        if kind == "detail" and d["points"]:
            p = d["points"][min(x.get("pt", 0), len(d["points"]) - 1)]
            q = ph[p["img"]]
            l, tp, w, h = _fit(q)
            z = ZOOM
            tx, ty = W / 2 - l - z * p["x"] * w, H / 2 - tp - z * p["y"] * h
            show(p["img"], at)
            js.append(f'tl.to("#pv-ph{p["img"]}", {{x:{tx:.1f}, y:{ty:.1f}, scale:{z}, opacity:1, duration:.7, ease:"power2.inOut"}}, {at});')
            html = (f'<div class="pv-ring" id="pv-r-{sid}"></div><div class="pv-line" id="pv-l-{sid}"></div>'
                    f'<div class="pv-label" id="pv-t-{sid}"><span>{esc(p["label"])}</span></div>')
            js.append(f'tl.fromTo("#pv-r-{sid}", {{opacity:0, scale:.4}}, {{opacity:1, scale:1, duration:.4, ease:"back.out(2.5)"}}, {at} + .6);')
            js.append(f'tl.fromTo("#pv-l-{sid}", {{scaleY:0}}, {{scaleY:1, duration:.25}}, {at} + .75);')
            js.append(f'tl.fromTo("#pv-t-{sid}", {{opacity:0, y:20}}, {{opacity:1, y:0, duration:.3, ease:"power2.out"}}, {at} + .85);')
        elif kind == "colors":
            show(0, at)
            js.append(f'tl.to("#pv-ph{cur}", {{opacity:0, duration:.3}}, {at});')
            cur = -1
            n = len(ph)
            cols = 1 if n == 1 else 2 if n <= 4 else 3
            tiles = "".join(f'<div id="pv-g-{sid}-{i}" style="background-image:url(assets/{p["f"]})"></div>' for i, p in enumerate(ph))
            chips = "".join(f"<b>{esc(c)}</b>" for c in d["colors"])
            html = (f'<div class="pv-grid" style="grid-template-columns:repeat({cols},1fr)">{tiles}</div>'
                    f'<div class="pv-cols pv-chips" id="pv-c-{sid}">{chips}</div>')
            for i in range(n):
                js.append(f'tl.fromTo("#pv-g-{sid}-{i}", {{opacity:0, scale:.9}}, {{opacity:1, scale:1, duration:.4, ease:"power2.out"}}, {at} + {0.12 * i:.2f});')
            js.append(f'tl.fromTo("#pv-c-{sid}", {{opacity:0, y:20}}, {{opacity:1, y:0, duration:.4}}, S.{sid}.say_at);')
        else:
            if cur < 0:
                show(0, at)
            js.append(f'tl.to("#pv-ph{cur}", {{x:0, y:0, scale:1, opacity:{1 if kind in ("hook", "cta") else .35}, duration:.6, ease:"power2.inOut"}}, {at});')
            if kind == "hook":
                l, tp, w, h = _fit(ph[cur])
                js.append(f'tl.to("#pv-ph{cur}", {{x:{-w * .04:.1f}, y:{-h * .04:.1f}, scale:1.08, duration:Math.max(.5, {end} - {at} - .6), ease:"none"}}, {at} + .6);')
            elif kind == "price":
                pct = round(100 - d["price"] * 100 / d["old_price"]) if d["old_price"] else 0
                html = (f'<div class="pv-panel" id="pv-p-{sid}"><div class="pv-k">Giá</div><div class="pv-big">{esc(vnd(d["price"]))}</div>'
                        + (f'<div class="pv-old">{esc(vnd(d["old_price"]))}</div><div class="pv-off">-{pct}%</div>' if pct > 0 else "")
                        + (f'<div class="pv-until">Ưu đãi đến {esc(d["until"])}</div>' if d["until"] else "") + "</div>")
            elif kind == "sizes":
                chips = "".join(f"<b>{esc(s)}</b>" for s in re.split(r"[\s,/;]+", d["sizes"]) if s)
                html = (f'<div class="pv-panel" id="pv-p-{sid}"><div class="pv-k">Size</div><div class="pv-chips">{chips}</div>'
                        + (f'<div class="pv-note">{esc(d["size_note"])}</div>' if d["size_note"] else "") + "</div>")
            elif kind == "mix":
                html = f'<div class="pv-panel" id="pv-p-{sid}"><div class="pv-k">Gợi ý phối</div><div class="pv-mix">{esc(d["mix"])}</div></div>'
            elif kind == "cta":
                html = f'<div class="pv-cta" id="pv-p-{sid}"><span>{esc(x["say"].rstrip("."))}</span></div>'
            if html:
                js.append(f'tl.fromTo("#pv-p-{sid}", {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.45, ease:"power2.out"}}, {at} + .2);')
        scenes[sid] = html
    bg = blur + f'<div id="pv-title">{esc(sc["title"])}</div><div id="pv-stage">{"".join(imgs)}</div>'
    return {"BACKGROUND": bg, "CSS": css, "JS": "\n".join(js), "scenes": {i: scenes.get(i, "") for i in ids}}


def copy_assets(sc: dict, home: Path, proj: Path) -> None:
    """Ảnh sản phẩm (<dự án>/photos) -> proj/assets (trang dựng chỉ đọc trong thư mục của nó)."""
    import shutil
    for p in clean(sc["product"])["photos"]:
        src, dst = home / "photos" / p["f"], proj / "assets" / p["f"]
        if not src.is_file():
            raise ValueError(f"Thiếu ảnh {p['f']} — tải lại ảnh sản phẩm")
        if not dst.is_file() or dst.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dst)
