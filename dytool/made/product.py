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

from . import product_styles as PS
from .datavid import _lines

# ---------------------------------------------------------------- mẫu

SCENES = {"hook": "Mở đầu", "detail": "Chi tiết", "mix": "Gợi ý phối", "colors": "Các màu", "sizes": "Size", "price": "Giá & ưu đãi",
          "cta": "Kêu gọi mua"}
# mẫu có sẵn: mỗi mẫu 1 phong cách (product_styles.py) + thứ tự cảnh hợp với phong cách đó; dùng được cho mọi loại sản phẩm
BUILTIN = [
    {"id": "soft", "name": "Tối giản", "style": "soft", "scenes": ["hook", "detail", "colors", "sizes", "price", "cta"], "points": 3, "subs": True},
    {"id": "sale", "name": "Sale sôi động", "style": "sale", "scenes": ["hook", "price", "detail", "sizes", "cta"], "points": 2, "subs": True},
    {"id": "lux", "name": "Sang trọng", "style": "lux", "scenes": ["hook", "detail", "mix", "price", "cta"], "points": 3, "subs": False},
    {"id": "street", "name": "Đường phố", "style": "street", "scenes": ["hook", "detail", "mix", "colors", "cta"], "points": 2, "subs": True},
    {"id": "mag", "name": "Tạp chí", "style": "mag", "scenes": ["hook", "mix", "detail", "colors", "price", "cta"], "points": 2, "subs": True},
    {"id": "spec", "name": "Soi kỹ thuật", "style": "spec", "scenes": ["hook", "detail", "sizes", "price", "cta"], "points": 4, "subs": True},
]
OLD_BG = {"light": "soft", "dark": "lux", "blur": "soft"}     # mẫu lưu trước khi có phong cách
OLD_ID = {"detail": "soft", "colors": "soft", "short": "soft"}   # mẫu có sẵn của bản đầu -> mẫu có sẵn mới (giữ cảnh / số điểm đã lưu)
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
    tid = OLD_ID.get(str(t.get("id") or ""), str(t.get("id") or ""))
    return {"id": tid if re.fullmatch(r"[a-z0-9]{1,16}", tid) else "", "name": " ".join(str(t.get("name") or "Mẫu").split())[:40] or "Mẫu",
            "scenes": sc, "style": t.get("style") if t.get("style") in PS.STYLES else OLD_BG.get(t.get("bg"), PS.DEFAULT),
            "points": pts, "subs": bool(t.get("subs", True))}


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
            pts.append({"img": img, "x": round(x, 4), "y": round(y, 4), "label": _s(p["label"], 28), "say": _s(p.get("say"), 140),
                        "fact": _s(p.get("fact"), 120)})
    from .product_ai import CATEGORIES
    facts = []
    for f in (d.get("facts") if isinstance(d.get("facts"), list) else [])[:8]:
        if isinstance(f, dict) and _s(f.get("text"), 120):
            try:
                k = int(f.get("img"))
            except (TypeError, ValueError):
                k = -1
            facts.append({"img": k if 0 <= k < len(photos) else -1, "text": _s(f["text"], 120)})
    colors = [c[0].upper() + c[1:] for c in (_s(x, 20) for x in (d.get("colors") or []) if x) if c][:6]
    price, old = _money(d.get("price")), _money(d.get("old_price"))
    cat = d.get("category")
    return {"category": cat if isinstance(cat, str) and cat in CATEGORIES else "khac", "facts": facts,
            "surface": _s(d.get("surface"), 120), "name": _s(d.get("name"), 60), "kind": _s(d.get("kind"), 40), "material": _s(d.get("material"), 40), "colors": colors,
            "sizes": _s(d.get("sizes"), 40), "size_note": _s(d.get("size_note"), 120), "fit": _s(d.get("fit"), 60),
            "hook": _s(d.get("hook"), 100), "cta": _s(d.get("cta"), 90), "mix": _s(d.get("mix"), 140),
            "price": price, "old_price": old if old > price > 0 else 0, "until": _s(d.get("until"), 30),
            "photos": photos, "points": pts, "tpl": clean_tpl(d.get("tpl") or BUILTIN[0])}


# ---------------------------------------------------------------- ảnh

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
    tags = " ".join(dict.fromkeys("#" + flat(w) for w in (d["kind"], "giaydep" if d["category"] in ("giay", "dep") else "thoitrang", "outfit") if w and flat(w)))
    return {"title": name, "way": "", "look": "", "scenes": [{k: v for k, v in x.items()} for x in out], "last": len(out), "facts": [],
            "caption": f"{name}{' — ' + d['mix'] if d['mix'] else ''} {tags}".strip()[:600], "product": d}


def cover_scene(sc: dict) -> int:
    return 0


# ---------------------------------------------------------------- hình

def _fit(p: dict, stage: tuple) -> tuple[float, float, float, float]:
    """Ảnh vừa khung (contain) -> left, top, w, h trong khung."""
    x0, y0, W, H = stage
    s = min(W / p["w"], H / p["h"])
    w, h = p["w"] * s, p["h"] * s
    return (W - w) / 2, (H - h) / 2, w, h


# cách bảng (giá / size / phối) và nút kêu gọi hiện ra — mỗi phong cách 1 kiểu
PANEL_IN = {
    "soft": ("{opacity:0, y:30}", "{opacity:1, y:0, duration:.6, ease:\"power2.out\"}"),
    "sale": ("{opacity:0, scale:.4, rotation:-10}", "{opacity:1, scale:1, rotation:-2, duration:.45, ease:\"back.out(2.4)\"}"),
    "lux": ("{opacity:0}", "{opacity:1, duration:1.1, ease:\"power1.out\"}"),
    "street": ("{opacity:0, x:-160}", "{opacity:1, x:0, duration:.3, ease:\"power4.out\"}"),
    "mag": ("{opacity:0, y:60}", "{opacity:1, y:0, duration:.8, ease:\"power3.out\"}"),
    "spec": ("{opacity:0, x:40}", "{opacity:1, x:0, duration:.5, ease:\"power2.out\"}"),
}


def parts(sc: dict) -> dict:
    """Kịch bản có "product" -> {"BACKGROUND", "CSS", "JS", "scenes"} cho hyper.assemble. Ảnh ở assets/<f>.
    Hình theo phong cách của mẫu (product_styles.py). Chuyển động (người dùng 2026-12-15 "mượt, đẹp, gây ấn tượng"): ảnh đổi
    bằng mờ + thu nhẹ, sau khi phóng vào chi tiết vẫn đẩy máy chậm, vòng ngắm lan sóng, nhãn lộ dần như bị kéo, giá đếm số chạy
    lên, nút mua thở + vệt sáng lướt, mọi lớp phủ rời cảnh mềm trước khi cắt cảnh (section bị cắt cứng ở S.end)."""
    d = clean(sc["product"])
    esc = lambda s: _html.escape(str(s), quote=True)        # noqa: E731
    t, ph = d["tpl"], d["photos"]
    sid = t["style"]
    st = PS.get(sid)
    stage, mo = st["stage"], st["motion"]
    x0, y0, W, H = stage
    p_from, p_to = PANEL_IN.get(sid, PANEL_IN["soft"])
    calm = sid in ("lux", "soft", "mag")                     # phong cách êm: ít nảy, chậm hơn
    imgs = []
    first_kind = (sc["scenes"][0].get("kind") or "hook") if sc["scenes"] else "hook"
    for i, p in enumerate(ph):
        l, tp, w, h = _fit(p, stage)
        first = i == 0 and first_kind != "colors"            # khung 0 đã có ảnh (cover / ảnh xem trước không đen)
        imgs.append(f'<div class="pv-ph" id="pv-ph{i}" style="{"opacity:1;" if first else ""}left:{l:.1f}px;top:{tp:.1f}px;width:{w:.1f}px;height:{h:.1f}px">'
                    f'<img src="assets/{p["f"]}" alt=""></div>')
    tfs = next((z for z in (64, 56, 48, 40) if _lines(sc["title"], z, 900) <= 2), 36)
    css = PS.css(sid, tfs) + """
.pv-ph{position:absolute;opacity:0;transform-origin:0 0}
.pv-ph img{display:block;width:100%;height:100%}
.pv-pulse{position:absolute;border-radius:50%;border:3px solid var(--pv-acc);opacity:0}
.pv-label span{will-change:clip-path}
.pv-cta span{position:relative;overflow:hidden}
.pv-shine{position:absolute;top:-20%;bottom:-20%;left:0;width:34%;background:linear-gradient(100deg,transparent,rgba(255,255,255,.55),transparent);transform:translateX(-160%) skewX(-18deg)}
"""
    js, scenes = [PS.title_in(sid)], {}
    cur, ids, cut = -1, [x["id"] for x in sc["scenes"]], mo["cut"]
    soft_ease = "power2.inOut" if calm else "power3.inOut"

    def show(k: int, at: str) -> None:
        """Đổi ảnh: ảnh cũ mờ + phóng nhẹ ra, ảnh mới từ nhoè về nét (crossfade có chiều sâu)."""
        nonlocal cur
        if k == cur:
            return
        dur = max(.35, cut)
        if cur >= 0:
            js.append(f'tl.to("#pv-ph{cur}", {{opacity:0, filter:"blur(10px)", duration:{dur}, ease:"power1.in"}}, {at});')
        js.append(f'tl.set("#pv-ph{k}", {{filter:"blur(14px)"}}, {at});')
        js.append(f'tl.to("#pv-ph{k}", {{opacity:1, filter:"blur(0px)", duration:{dur + .15:.2f}, ease:"power2.out"}}, {at});')
        cur = k

    def leave(sel: str, end: str) -> None:
        """Lớp phủ rời cảnh mềm 0,3 s trước khi section bị cắt."""
        js.append(f'tl.to("{sel}", {{opacity:0, y:-18, duration:.26, ease:"power2.in"}}, {end} - .3);')

    if ph and first_kind != "colors":
        cur = 0                                              # ảnh chính hiện sẵn từ khung đầu
    for x in sc["scenes"]:
        sc_id, kind = x["id"], x.get("kind") or ""
        at, end = f"S.{sc_id}.at", f"S.{sc_id}.end"
        html = ""
        if not ph:
            scenes[sc_id] = ""
            continue
        if kind == "detail" and d["points"]:
            pi = min(x.get("pt", 0), len(d["points"]) - 1)
            p = d["points"][pi]
            l, tp, w, h = _fit(ph[p["img"]], stage)
            z, z2 = mo["zoom"], mo["zoom"] * 1.07
            tx, ty = W / 2 - l - z * p["x"] * w, H / 2 - tp - z * p["y"] * h
            tx2, ty2 = W / 2 - l - z2 * p["x"] * w, H / 2 - tp - z2 * p["y"] * h
            show(p["img"], at)
            zd = mo["zd"] + (.25 if calm else .1)
            js.append(f'tl.to("#pv-ph{p["img"]}", {{x:{tx:.1f}, y:{ty:.1f}, scale:{z}, opacity:1, duration:{zd:.2f}, ease:"{"expo.inOut" if not calm else "power3.inOut"}"}}, {at});')
            js.append(f'tl.to("#pv-ph{p["img"]}", {{x:{tx2:.1f}, y:{ty2:.1f}, scale:{z2:.3f}, duration:Math.max(.4, {end} - {at} - {zd:.2f}), ease:"none"}}, {at} + {zd:.2f});')
            rx, ry = x0 + W / 2, y0 + H / 2
            pulse = "".join(f'<div class="pv-pulse" id="pv-q{j}-{sc_id}" style="left:{rx - 60:.0f}px;top:{ry - 60:.0f}px;width:120px;height:120px"></div>' for j in (0, 1))
            html = (f'{pulse}<div class="pv-ring" id="pv-r-{sc_id}"></div><div class="pv-line" id="pv-l-{sc_id}"></div>'
                    f'<div class="pv-label" id="pv-t-{sc_id}">{PS.label_html(sid, pi, p["label"], esc)}</div>')
            pin = zd - .1
            js.append(f'tl.fromTo("#pv-r-{sc_id}", {{opacity:0, scale:2.2, rotation:{-90 if sid == "spec" else 0}}}, {{opacity:1, scale:1, rotation:0, duration:.5, ease:"{"power3.out" if calm else "back.out(2.2)"}"}}, {at} + {pin:.2f});')
            for j in (0, 1):                                 # 2 sóng lan ra từ vòng ngắm
                js.append(f'tl.fromTo("#pv-q{j}-{sc_id}", {{opacity:.8, scale:.9}}, {{opacity:0, scale:2.6, duration:1.1, ease:"power1.out"}}, {at} + {pin + .35 + j * .45:.2f});')
            js.append(f'tl.fromTo("#pv-l-{sc_id}", {{scaleY:0}}, {{scaleY:1, duration:.3, ease:"power2.out"}}, {at} + {pin + .2:.2f});')
            js.append(f'tl.fromTo("#pv-t-{sc_id} span", {{clipPath:"inset(0 100% 0 0)", x:-24}}, {{clipPath:"inset(0 0% 0 0)", x:0, duration:.5, ease:"power3.out"}}, {at} + {pin + .35:.2f});')
            leave(f"#pv-r-{sc_id}, #pv-l-{sc_id}, #pv-t-{sc_id}", end)
        elif kind == "colors":
            if cur >= 0:
                js.append(f'tl.to("#pv-ph{cur}", {{opacity:0, scale:.94, duration:{max(.3, cut)}, ease:"power2.in"}}, {at});')
            cur = -1
            n = len(ph)
            cols = 1 if n == 1 else 2 if n <= 4 else 3
            tiles = "".join(f'<div id="pv-g-{sc_id}-{i}" style="background-image:url(assets/{p["f"]})"></div>' for i, p in enumerate(ph))
            chips = "".join(f'<b id="pv-cc-{sc_id}-{i}">{esc(c)}</b>' for i, c in enumerate(d["colors"]))
            html = (f'<div class="pv-grid" style="grid-template-columns:repeat({cols},1fr)">{tiles}</div>'
                    f'<div class="pv-cols pv-chips" id="pv-c-{sc_id}">{chips}</div>')
            for i in range(n):
                rot = 0 if calm else (-4 if i % 2 else 4)
                js.append(f'tl.fromTo("#pv-g-{sc_id}-{i}", {{opacity:0, y:80, scale:.85, rotation:{rot}}}, {{opacity:1, y:0, scale:1, rotation:0, duration:.6, ease:"{"power3.out" if calm else "back.out(1.6)"}"}}, {at} + {0.1 * i:.2f});')
            for i in range(len(d["colors"])):
                js.append(f'tl.fromTo("#pv-cc-{sc_id}-{i}", {{opacity:0, y:30, scale:.7}}, {{opacity:1, y:0, scale:1, duration:.4, ease:"back.out(2)"}}, S.{sc_id}.say_at + {0.12 * i:.2f});')
            leave(f"#pv-c-{sc_id}, .pv-grid", end)
        else:
            if cur < 0:
                show(0, at)
            dim = 1 if kind in ("hook", "cta") else (.2 if sid in ("lux", "spec") else .35)
            js.append(f'tl.to("#pv-ph{cur}", {{x:0, y:0, scale:1, opacity:{dim}, duration:{max(.45, mo["zd"] * .9):.2f}, ease:"{soft_ease}"}}, {at});')
            if kind in ("hook", "cta"):                       # đẩy máy chậm (Ken Burns) suốt cảnh
                l, tp, w, h = _fit(ph[cur], stage)
                k = 1.04 if sid == "lux" else 1.08
                js.append(f'tl.to("#pv-ph{cur}", {{x:{-w * (k - 1) / 2:.1f}, y:{-h * (k - 1) / 2:.1f}, scale:{k}, duration:Math.max(.5, {end} - {at} - .5), ease:"sine.inOut"}}, {at} + .5);')
            if kind == "price":
                pct = round(100 - d["price"] * 100 / d["old_price"]) if d["old_price"] else 0
                html = (f'<div class="pv-panel" id="pv-p-{sc_id}"><div class="pv-k">Giá</div><div class="pv-big" id="pv-pr-{sc_id}">{esc(vnd(d["price"]))}</div>'
                        + (f'<div class="pv-old">{esc(vnd(d["old_price"]))}</div><div class="pv-off" id="pv-off-{sc_id}">-{pct}%</div>' if pct > 0 else "")
                        + (f'<div class="pv-until">Ưu đãi đến {esc(d["until"])}</div>' if d["until"] else "") + "</div>")
                # giá đếm chạy lên (onUpdate chạy cả khi tua -> tất định); làm tròn nghìn, dừng đúng giá
                js.append(f'(() => {{ const o = {{v: {d["price"] * .35:.0f}}}, el = document.getElementById("pv-pr-{sc_id}"), P = {d["price"]};'
                          f' const f = (v) => (v >= P ? P : Math.round(v / 1000) * 1000).toLocaleString("vi-VN").replace(/,/g, ".") + "đ";'
                          f' tl.to(o, {{v: P, duration: 1, ease: "power3.out", onUpdate: () => {{ el.textContent = f(o.v); }}}}, {at} + .35); }})();')
                if pct > 0:
                    js.append(f'tl.fromTo("#pv-off-{sc_id}", {{scale:2.4, opacity:0, rotation:-20}}, {{scale:1, opacity:1, rotation:{-6 if sid == "sale" else 0}, duration:.45, ease:"back.out(2.6)"}}, {at} + 1.3);')
                if sid == "sale":                            # Sale: giá đập nhịp
                    js.append(f'tl.to("#pv-pr-{sc_id}", {{scale:1.1, duration:.25, yoyo:true, repeat:5, ease:"sine.inOut"}}, {at} + 1.5);')
            elif kind == "sizes":
                chips = "".join(f'<b id="pv-sz-{sc_id}-{i}">{esc(s)}</b>' for i, s in enumerate(x_ for x_ in re.split(r"[\s,/;]+", d["sizes"]) if x_))
                html = (f'<div class="pv-panel" id="pv-p-{sc_id}"><div class="pv-k">Size</div><div class="pv-chips">{chips}</div>'
                        + (f'<div class="pv-note">{esc(d["size_note"])}</div>' if d["size_note"] else "") + "</div>")
                n_sz = len([x_ for x_ in re.split(r"[\s,/;]+", d["sizes"]) if x_])
                for i in range(n_sz):
                    js.append(f'tl.fromTo("#pv-sz-{sc_id}-{i}", {{opacity:0, y:24, scale:.8}}, {{opacity:1, y:0, scale:1, duration:.35, ease:"back.out(2)"}}, {at} + {.45 + .06 * i:.2f});')
            elif kind == "mix":
                html = f'<div class="pv-panel" id="pv-p-{sc_id}"><div class="pv-k">Gợi ý phối</div><div class="pv-mix" id="pv-mx-{sc_id}">{esc(d["mix"])}</div></div>'
                js.append(f'tl.fromTo("#pv-mx-{sc_id}", {{opacity:0, y:20, filter:"blur(6px)"}}, {{opacity:1, y:0, filter:"blur(0px)", duration:.7, ease:"power2.out"}}, {at} + .45);')
            elif kind == "cta":
                html = f'<div class="pv-cta" id="pv-p-{sc_id}"><span id="pv-cs-{sc_id}">{esc(x["say"].rstrip("."))}<i class="pv-shine" id="pv-sh-{sc_id}"></i></span></div>'
                js.append(f'tl.to("#pv-cs-{sc_id}", {{scale:1.05, duration:.45, yoyo:true, repeat:5, ease:"sine.inOut"}}, {at} + .8);')
                js.append(f'tl.fromTo("#pv-sh-{sc_id}", {{xPercent:-160}}, {{xPercent:420, duration:.9, ease:"power2.inOut", repeat:2, repeatDelay:.6}}, {at} + .7);')
            if html:
                js.append(f'tl.fromTo("#pv-p-{sc_id}", {p_from}, {p_to}, {at} + .2);')
                if kind != "cta":
                    leave(f"#pv-p-{sc_id}", end)
        scenes[sc_id] = html
    deco, title = PS.extra_html(sid, sc["title"], esc)
    bg = deco + title + f'<div id="pv-stage">{"".join(imgs)}</div>'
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
