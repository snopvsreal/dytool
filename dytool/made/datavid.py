"""Mẫu số liệu của Create (đợt 3 D, bàn với Codex 2026-12-15): Biểu đồ cột ngang và Xếp hạng.

Python làm hết, KHÔNG AI: đọc bảng người dùng dán (parse), viết lời đọc từ mẫu câu (script), vẽ hình HTML / CSS / GSAP (parts).
Dự án vẫn là dự án "Theo mô tả" (format hyper) — kịch bản có thêm khoá "data", hyper.build thấy khoá này thì lấy hình ở đây thay
vì nhờ AI vẽ; giọng, phát thử, các bản, xuất MP4 dùng chung.

data = {"kind": "bar" | "rank", "title", "unit", "source", "dec": số chữ số thập phân, "rows": [{"name", "value"}]}
"""
from __future__ import annotations

import html as _html
import json
import re

KINDS = {"bar": "Biểu đồ", "rank": "Xếp hạng"}
LIMITS = {"bar": (2, 12), "rank": (3, 10)}
NAME_MAX = 48


class DataError(ValueError):
    pass


# ---------------------------------------------------------------- đọc bảng

_NUM = r"[+\-−]?\d[\d.,]*"


def _cells(line: str) -> tuple[str, str] | None:
    """1 dòng -> (tên, ô giá trị). Thứ tự: Tab (dán từ Excel / Sheets) > | > ; > số cuối dòng."""
    for sep in ("\t", "|", ";"):
        if sep in line:
            c = [x.strip() for x in line.split(sep) if x.strip()]
            return (c[0], c[1] if len(c) > 1 else "") if c else None
    m = re.match(rf"^(.*\S)\s*(?:[:=]\s*|\s[-–]\s+|\s+)({_NUM}(?:\s*[^\d\s][^\d]*)?)$", line.strip())    # số CUỐI dòng ("Quận 7 12")
    if m and re.search(r"\d", m.group(2)):
        return m.group(1).rstrip(" :=-–"), m.group(2)
    return (line.strip(), "") if line.strip() else None


def _split_value(cell: str) -> tuple[str, str] | None:
    """"8,4 triệu người" -> ("8,4", "triệu người"); không phải số -> None."""
    m = re.fullmatch(rf"\s*({_NUM})\s*(.*?)\s*", cell or "")
    if not m or not re.search(r"\d", m.group(1)):
        return None
    return re.sub(r"\s+", "", m.group(1)).replace("−", "-"), " ".join(m.group(2).split())


def _style(nums: list[str]) -> str:
    """Cả bảng 1 kiểu viết số: "vi" = 1.234,5 / "en" = 1,234.5. Mặc định kiểu Việt; chỉ đổi khi có dấu hiệu rõ của kiểu Anh."""
    for s in nums:
        t = s.lstrip("+-")
        if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", t) or re.fullmatch(r"\d{1,3}(,\d{3}){2,}", t) or re.fullmatch(r"\d+\.(\d{1,2}|\d{4,})", t):
            return "en"
    return "vi"


_FORM = {"vi": r"[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?", "en": r"[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?"}
MAX_ABS = 1e15


def _to_float(s: str, style: str) -> float | None:
    """Đúng cú pháp của kiểu đã chọn cho cả bảng mới nhận (bảng trộn kiểu -> báo dòng sai, không đoán)."""
    if not re.fullmatch(_FORM[style], s):
        return None
    t = s.replace(",", "") if style == "en" else s.replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if abs(v) < MAX_ABS else None


def parse(text: str, kind: str = "bar", unit: str = "") -> dict:
    """Bảng dán -> {"rows", "unit", "dec", "header", "style", "errors": [{"line", "msg"}]}. Có lỗi thì không tạo dự án."""
    kind = kind if kind in KINDS else "bar"
    lines = [(i + 1, x) for i, x in enumerate(str(text or "").splitlines()) if x.strip()]
    errs, raw, header = [], [], ""
    for k, (ln, line) in enumerate(lines):
        c = _cells(line)
        if not c:
            continue
        v = _split_value(c[1])
        if v is None:
            if k == 0 and not raw:                           # dòng đầu không có số = tên cột ("Tỉnh | Dân số (triệu người)")
                header = c[1] or c[0]
                continue
            errs.append({"line": ln, "msg": f"Không thấy số ở dòng này: “{line.strip()[:40]}”"})
            continue
        raw.append((ln, c[0], v[0], v[1]))
    style = _style([x[2] for x in raw])
    unit = " ".join(str(unit or "").split())[:24]
    hu = re.search(r"\(([^()]{1,24})\)", header)
    if not unit and hu:
        unit = hu.group(1).strip()
    sufs = {x[3] for x in raw if x[3]}
    if not unit and len(sufs) == 1:
        unit = next(iter(sufs))
    if not unit and len({x.lower() for x in sufs}) > 1:      # "8 triệu" lẫn "900 nghìn": so 8 với 900 là sai
        errs.append({"line": 0, "msg": "Các dòng ghi đơn vị khác nhau (" + ", ".join(sorted(sufs))[:60] + ") — đổi về cùng 1 đơn vị"})
    rows, dec = [], 0
    for ln, name, num, suf in raw:
        val = _to_float(num, style)
        if val is None:
            errs.append({"line": ln, "msg": f"Không đọc được số “{num}” (bảng này viết số kiểu {'1,234.5' if style == 'en' else '1.234,5'})"})
            continue
        if suf and unit and suf.lower() != unit.lower():
            errs.append({"line": ln, "msg": f"Đơn vị “{suf}” khác đơn vị chung “{unit}”"})
            continue
        if len(name) > NAME_MAX:
            errs.append({"line": ln, "msg": f"Tên dài quá (tối đa {NAME_MAX} chữ)"})
            continue
        frac = re.search(r"[.,](\d+)$", num.replace(",", "") if style == "en" else num.replace(".", ""))
        if frac and len(frac.group(1)) > 2:
            errs.append({"line": ln, "msg": "Tối đa 2 chữ số sau dấu thập phân (video hiện số đã làm tròn)"})
            continue
        dec = max(dec, len(frac.group(1)) if frac else 0)
        rows.append({"name": name, "value": val, "line": ln})
    lo, hi = LIMITS[kind]
    if not errs:
        if len(rows) < lo:
            errs.append({"line": 0, "msg": f"{KINDS[kind]} cần ít nhất {lo} dòng có số"})
        elif len(rows) > hi:
            errs.append({"line": 0, "msg": f"{KINDS[kind]} tối đa {hi} dòng (đang có {len(rows)})"})
        elif kind == "rank" and any(r["value"] < 0 for r in rows):
            errs.append({"line": next(r["line"] for r in rows if r["value"] < 0), "msg": "Xếp hạng không nhận số âm — chọn Biểu đồ"})
        elif all(r["value"] == 0 for r in rows):
            errs.append({"line": 0, "msg": "Mọi giá trị đều bằng 0"})
        names = [r["name"].lower() for r in rows]
        dup = next((r for k, r in enumerate(rows) if r["name"].lower() in names[:k]), None)
        if dup:
            errs.append({"line": dup["line"], "msg": f"Tên “{dup['name']}” bị trùng"})
    return {"rows": rows, "unit": unit, "dec": dec, "header": header, "style": style, "errors": errs}


def clean(d: dict) -> dict:
    """Số liệu đã lưu / từ form -> dạng chuẩn (cắt độ dài, ép kiểu)."""
    s = lambda v, n: " ".join(str(v or "").split())[:n]      # noqa: E731
    rows = []
    for r in d.get("rows") or []:
        try:
            v = float(r.get("value"))
            if abs(v) < MAX_ABS:
                rows.append({"name": s(r.get("name"), NAME_MAX), "value": v})
        except (TypeError, ValueError):
            continue
    return {"kind": d.get("kind") if d.get("kind") in KINDS else "bar", "title": s(d.get("title"), 90), "unit": s(d.get("unit"), 24),
            "source": s(d.get("source"), 120), "dec": max(0, min(2, int(d.get("dec") or 0))), "rows": [r for r in rows if r["name"]]}


# ---------------------------------------------------------------- viết số

def fmt(v: float, dec: int = 0) -> str:
    """Số kiểu Việt: 1.234,5 (âm dùng dấu trừ thường để giọng đọc "âm")."""
    t = f"{abs(v):,.{dec}f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    if dec and "," in t:
        t = t.rstrip("0").rstrip(",")
    return ("-" if v < 0 else "") + t


def with_unit(v: float, d: dict) -> str:
    u = d.get("unit") or ""
    return fmt(v, d.get("dec", 0)) + ("%" if u == "%" else f" {u}" if u else "")


def ranked(d: dict) -> list[dict]:
    """Xếp hạng kiểu thi đấu: bằng nhau cùng hạng (1, 1, 3)."""
    rows = sorted(d["rows"], key=lambda r: -r["value"])
    out, rk = [], 0
    for i, r in enumerate(rows):
        if i == 0 or r["value"] != rows[i - 1]["value"]:
            rk = i + 1
        out.append({**r, "rank": rk})
    return out


# ---------------------------------------------------------------- lời đọc

def _join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " và " + xs[-1]


def _ratio(d: dict) -> str:
    """"gấp K lần Y" — chỉ khi mọi số dương, K làm tròn 1 chữ số vẫn > 1 (không nói "gấp 1 lần")."""
    vals = [r["value"] for r in d["rows"]]
    if min(vals) <= 0:
        return ""
    lo = min(d["rows"], key=lambda r: r["value"])
    k = round(max(vals) / lo["value"], 1)
    if k < 1.2 or [r["value"] for r in d["rows"]].count(lo["value"]) > 1:
        return ""
    return f", gấp {fmt(k, 1)} lần {lo['name']}"


def script(d: dict, outro: str = "") -> dict:
    """Số liệu -> kịch bản (title, scenes [{id, say, show}], caption, data). show = mô tả phần hình (để biết bản nào đã cũ)."""
    d = clean(d)
    title = d["title"] or ("Bảng xếp hạng" if d["kind"] == "rank" else "Số liệu")
    sc, n = [], len(d["rows"])
    data_s = "; ".join(f"{r['name']} {fmt(r['value'], d['dec'])}" for r in d["rows"])
    if d["kind"] == "bar":
        say_rows = d["rows"] if n <= 6 else sorted(d["rows"], key=lambda r: -r["value"])[:3]
        head = "" if n <= 6 else "Ba mục cao nhất: "
        top = [r for r in d["rows"] if r["value"] == max(x["value"] for x in d["rows"])]
        low = min(d["rows"], key=lambda r: r["value"])
        concl = (f"{_join([r['name'] for r in top])} cùng cao nhất, {with_unit(top[0]['value'], d)}." if len(top) > 1
                 else f"Cao nhất là {top[0]['name']} với {with_unit(top[0]['value'], d)}{_ratio(d)}.")
        if low["value"] < 0:
            concl += f" Thấp nhất là {low['name']}, {with_unit(low['value'], d)}."
        sc = [{"id": "s1", "say": title.rstrip(".?!") + ".", "show": f"Tiêu đề + biểu đồ cột ngang: {data_s}"},
              {"id": "s2", "say": head + _join([f"{r['name']} {with_unit(r['value'], d)}" for r in say_rows]) + ".",
               "show": "Hiện số từng cột"},
              {"id": "s3", "say": concl, "show": "Làm nổi cột cao nhất"}]
    else:
        rk = ranked(d)
        t = title if re.match(r"(?i)top\s*\d", title) else f"Top {n} {title[0].lower() + title[1:]}"
        sc = [{"id": "s1", "say": t.rstrip(".?!") + ".", "show": f"Tiêu đề + xếp hạng: {data_s}"}]
        groups: dict = {}
        for r in rk:
            groups.setdefault(r["rank"], []).append(r)
        for i, (k, g) in enumerate(sorted(groups.items(), key=lambda x: -x[0])):
            lead = "Và hạng 1" if k == 1 else f"Hạng {k}"
            sc.append({"id": f"s{i + 2}", "say": f"{lead}: {_join([r['name'] for r in g])}, {with_unit(g[0]['value'], d)}.",
                       "show": f"Hiện hạng {k}"})
    sc.append({"id": f"s{len(sc) + 1}", "say": (outro or "Bạn có bất ngờ với con số này không?").rstrip(".?!") + ("?" if not outro or outro.rstrip().endswith("?") else "."),
               "show": "Câu kết"})
    return {"title": title, "way": "", "look": "", "scenes": sc, "last": len(sc), "facts": [],
            "caption": title + (f" (Nguồn: {d['source']})" if d["source"] else ""), "data": d}


# ---------------------------------------------------------------- hình

# Vùng an toàn TikTok của HyperFrames (core/safeAreas.js, khung 1080×1920): y 240–840 x 120–960; y 840–1260 x 120–780 (nút bên phải)
X0, X1, TX1, Y1 = 120, 780, 940, 1230
TOP = 290


def cover_scene(sc: dict) -> int:
    """Cảnh lấy ảnh bìa (cuối cảnh đó): biểu đồ đã hiện đủ số, chưa làm mờ."""
    return 1 if (sc.get("data") or {}).get("kind") == "bar" else max(0, len(sc["scenes"]) - 2)


def _w(text: str, size: int, weight: str = "Bold") -> float:
    """Bề rộng chữ đo bằng đúng font dựng (Be Vietnam Pro)."""
    from functools import lru_cache
    from .hyper import FONTS

    @lru_cache(maxsize=16)
    def font(w: str, z: int):
        from PIL import ImageFont
        return ImageFont.truetype(str(FONTS / f"BeVietnamPro-{w}.ttf"), z)
    try:
        return font(weight, size).getlength(text)
    except OSError:
        return len(text) * size * 0.62


def _lines(text: str, size: int, width: int) -> int:
    """Số dòng khi trình duyệt xuống dòng theo từ (từ dài hơn cả dòng thì bị bẻ)."""
    n, cur = 1, 0.0
    sp = _w(" ", size, "ExtraBold")
    for word in text.split():
        ww = _w(word, size, "ExtraBold")
        if cur and cur + sp + ww > width:
            n, cur = n + 1, 0.0
        while ww > width:
            n, ww = n + 1, ww - width
        cur = cur + (sp if cur else 0) + ww
    return n


def _js(s: str) -> str:
    """Chuỗi đặt trong <script>: JSON + thoát < (tên dòng không đóng được thẻ script)."""
    return json.dumps(s, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def parts(sc: dict) -> dict:
    """Kịch bản có "data" -> {"BACKGROUND", "CSS", "JS", "scenes"} cho hyper.assemble. Biểu đồ nằm ở #bg (suốt video),
    các cảnh chỉ là mốc giờ + câu kết."""
    d = clean(sc["data"])
    esc = lambda s: _html.escape(str(s), quote=True)        # noqa: E731
    ids = [x["id"] for x in sc["scenes"]]
    last = ids[-1]
    n, unit = len(d["rows"]), d["unit"]
    sub = " · ".join(x for x in (("Đơn vị: " + unit) if unit and unit != "%" else "", ("Nguồn: " + d["source"]) if d["source"] else "") if x)
    tfs = next((z for z in (60, 52, 44, 38) if _lines(sc["title"], z, TX1 - X0) <= 3), 34)
    th = int(_lines(sc["title"], tfs, TX1 - X0) * tfs * 1.18) + 4
    Y0 = TOP + th + (60 if sub else 0) + 44                 # biểu đồ bắt đầu ngay dưới tiêu đề (1–3 dòng)
    head = (f'<div id="dv-title">{esc(sc["title"])}</div>' + (f'<div id="dv-sub">{esc(sub)}</div>' if sub else ""))
    pct = "%" if unit == "%" else ""
    css = f"""
#dv-title{{position:absolute;left:{X0}px;width:{TX1 - X0}px;top:{TOP}px;font-weight:800;font-size:{tfs}px;line-height:1.18;letter-spacing:-.01em}}
#dv-sub{{position:absolute;left:{X0}px;width:{TX1 - X0}px;top:{TOP + th + 12}px;font-weight:500;font-size:32px;color:rgba(255,255,255,.55);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
#dv-chart{{position:absolute;left:0;top:0;width:1080px;height:1920px}}
.dv-row{{position:absolute;left:{X0}px;width:{X1 - X0}px}}
.dv-name{{position:absolute;font-weight:600;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:1.3;padding-top:2px}}
.dv-bar{{position:absolute;background:rgba(255,255,255,.28)}}
.dv-bar.top{{background:var(--dy-accent)}}
.dv-val{{position:absolute;font-weight:700;white-space:nowrap;line-height:1.2;font-variant-numeric:tabular-nums}}
.dv-zero{{position:absolute;width:3px;background:rgba(255,255,255,.5)}}
.dv-rk{{position:absolute;left:0;font-weight:800;color:rgba(255,255,255,.5);line-height:1.2}}
.dv-rk.one{{color:var(--dy-accent)}}
#dv-end{{position:absolute;left:{X0}px;width:{TX1 - X0}px;top:700px;text-align:center;font-weight:800;font-size:76px;line-height:1.2}}
"""
    vals = [r["value"] for r in d["rows"]]
    top = max(vals)
    rows_html, js = [], []
    js.append(f'tl.fromTo("#dv-title", {{opacity:0, y:30}}, {{opacity:1, y:0, duration:.5, ease:"power2.out"}}, S.s1.at + .05);')
    if sub:
        js.append('tl.fromTo("#dv-sub", {opacity:0}, {opacity:1, duration:.4}, S.s1.at + .3);')
    if d["kind"] == "bar":
        lo, hi = min(0.0, min(vals)), max(0.0, max(vals))
        neg = lo < 0
        stacked = n <= 7
        rh = min(150 if stacked else 92, (Y1 - Y0) // n)
        fs = min(46 if stacked else 32, int(rh * (0.32 if stacked else 0.5)))
        vw = int(max(_w(fmt(v, d["dec"]) + pct, fs) for v in vals)) + 26      # chỗ cho số ở đầu cột (đo nhãn dài nhất)
        nw = 230                                             # cột tên (kiểu 1 hàng, > 7 dòng)
        if stacked:
            ax0, ax1 = (X0 + vw if neg else X0), X1 - vw
        else:
            ax0, ax1 = (X0 + nw + 12 + (vw if neg else 0)), X1 - vw
        span = (hi - lo) or 1
        zx = ax0 + (0 - lo) / span * (ax1 - ax0)
        bh = max(18, min(48, rh - (fs + 34 if stacked else 34)))
        said = {r["name"] for r in (d["rows"] if n <= 6 else sorted(d["rows"], key=lambda r: -r["value"])[:3])}
        for i, r in enumerate(d["rows"]):
            y = Y0 + i * rh
            by = y + (fs + 14 if stacked else (rh - bh) // 2)
            w = abs(r["value"]) / span * (ax1 - ax0)
            bx = zx if r["value"] >= 0 else zx - w
            vx = (bx + w + 14) if r["value"] >= 0 else bx - 14
            name_box = (f'left:0;top:{y - Y0 + 0}px;width:{X1 - X0}px;font-size:{fs}px' if stacked
                        else f'left:0;top:{y - Y0 + (rh - fs * 1.2) / 2:.0f}px;width:{nw}px;font-size:{fs}px')
            va = "" if r["value"] >= 0 else "transform-origin:right center;"
            rows_html.append(
                f'<div class="dv-row" style="top:{Y0}px">'
                f'<div class="dv-name" id="dv-n{i}" style="{name_box}">{esc(r["name"])}</div>'
                f'<div class="dv-bar{" top" if r["value"] == top else ""}" id="dv-b{i}" style="left:{bx - X0:.1f}px;top:{by - Y0}px;'
                f'width:{max(w, 3):.1f}px;height:{bh}px;transform-origin:{"left" if r["value"] >= 0 else "right"} center"></div>'
                f'<div class="dv-val" id="dv-v{i}" data-v="{r["value"]}" style="{va}{"left" if r["value"] >= 0 else "right"}:'
                f'{(vx - X0) if r["value"] >= 0 else (X1 - vx):.1f}px;top:{by - Y0 + (bh - fs * 1.2) / 2:.0f}px;font-size:{fs}px">'
                f'{esc(fmt(r["value"], d["dec"]) + pct)}</div></div>')
            t_bar = f"S.s1.at + {0.25 + 0.5 * i / max(1, n):.2f}"
            js.append(f'tl.fromTo("#dv-n{i}", {{opacity:0, x:-16}}, {{opacity:1, x:0, duration:.35}}, {t_bar});')
            js.append(f'tl.fromTo("#dv-b{i}", {{scaleX:0}}, {{scaleX:1, duration:.7, ease:"power3.out"}}, {t_bar} + .1);')
            t_val = f'at("s2", {_js(r["name"])})' if r["name"] in said else f"S.s2.say_at + {0.15 * i:.2f}"
            js.append(f'count("#dv-v{i}", {r["value"]}, {t_val});')
        if neg:
            rows_html.append(f'<div class="dv-zero" id="dv-zero" style="left:{zx - 1.5:.1f}px;top:{Y0 - 10}px;height:{n * rh + 10}px"></div>')
            js.append('tl.fromTo("#dv-zero", {opacity:0}, {opacity:1, duration:.3}, S.s1.at + .3);')
        others = [f"#dv-b{i}, #dv-n{i}, #dv-v{i}" for i, r in enumerate(d["rows"]) if r["value"] != top]
        tops = [f"#dv-v{i}" for i, r in enumerate(d["rows"]) if r["value"] == top]
        if others:
            js.append(f'tl.to("{", ".join(others)}", {{opacity:.35, duration:.4}}, S.s3.say_at);')
        js.append(f'tl.fromTo("{", ".join(tops)}", {{scale:1}}, {{scale:1.25, duration:.35, ease:"back.out(3)", transformOrigin:"left center"}}, S.s3.say_at + .1);')
        js.append(f'tl.to("{", ".join(tops)}", {{scale:1.12, duration:4, ease:"sine.inOut"}}, S.s3.say_at + .5);')
    else:
        rk = ranked(d)
        rh = min(140, (Y1 - Y0) // n)
        fs = min(44, int(rh * 0.34))
        vw = int(max(_w(fmt(v, d["dec"]) + pct, fs) for v in vals)) + 40
        order = sorted({r["rank"] for r in rk}, reverse=True)
        sid = {k: ids[i + 1] for i, k in enumerate(order)}
        for i, r in enumerate(rk):
            y = Y0 + i * rh
            w = r["value"] / (top or 1) * (X1 - X0 - 84)
            ty = (rh - fs * 1.2) / 2
            rows_html.append(
                f'<div class="dv-row" id="dv-r{i}" style="top:{y}px;height:{rh}px">'
                f'<div class="dv-bar{" top" if r["rank"] == 1 else ""}" style="left:84px;top:{rh * .12:.0f}px;width:{max(w, 3):.1f}px;'
                f'height:{rh * .76:.0f}px;opacity:{0.9 if r["rank"] == 1 else 0.16}"></div>'
                f'<div class="dv-rk{" one" if r["rank"] == 1 else ""}" style="top:{ty:.0f}px;font-size:{fs + 6}px">#{r["rank"]}</div>'
                f'<div class="dv-name" style="left:104px;top:{ty:.0f}px;width:{X1 - X0 - 104 - vw}px;font-size:{fs}px;'
                f'{"color:#14171c;" if r["rank"] == 1 else ""}">{esc(r["name"])}</div>'
                f'<div class="dv-val" id="dv-v{i}" style="right:16px;top:{ty:.0f}px;font-size:{fs}px{";color:#14171c" if r["rank"] == 1 else ""}">{esc(fmt(r["value"], d["dec"]) + pct)}</div></div>')
            s = sid[r["rank"]]
            js.append(f'tl.fromTo("#dv-r{i}", {{opacity:0, x:60}}, {{opacity:1, x:0, duration:.45, ease:"power3.out"}}, S.{s}.say_at);')
            js.append(f'count("#dv-v{i}", {r["value"]}, S.{s}.say_at + .1);')
            if r["rank"] == 1:
                js.append(f'tl.fromTo("#dv-r{i}", {{scale:1}}, {{scale:1.04, duration:.4, ease:"back.out(3)", transformOrigin:"left center"}}, S.{s}.say_at + .45);')
    js.append(f'tl.to("#dv-chart, #dv-sub", {{opacity:.1, duration:.4}}, S.{last}.at);')
    js.append(f'tl.fromTo("#dv-end", {{opacity:0, y:24}}, {{opacity:1, y:0, duration:.45, ease:"power2.out"}}, S.{last}.say_at);')
    js.append(f'tl.to("#dv-end", {{scale:1.04, duration:3, ease:"sine.inOut"}}, S.{last}.say_at + .5);')
    count = (f"""const DEC = {d["dec"]}, PCT = {_js(pct)};
const vn = (v) => {{ const s = Math.abs(v).toFixed(DEC).split("."); s[0] = s[0].replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, ".");
  let t = s[1] && +s[1] ? s[0] + "," + s[1].replace(/0+$/, "") : s[0]; return (v < 0 ? "-" : "") + t + PCT; }};
function count(sel, v, t) {{
  const el = document.querySelector(sel), o = {{v: 0}};
  tl.fromTo(sel, {{opacity:0}}, {{opacity:1, duration:.2}}, t);
  tl.fromTo(o, {{v: 0}}, {{v: v, duration:.6, ease:"power2.out", onUpdate: () => {{ el.textContent = vn(o.v); }}}}, t);
}}
""")
    end = next(x["say"] for x in sc["scenes"] if x["id"] == last)
    scenes = {i: "" for i in ids}
    scenes[last] = f'<div id="dv-end">{esc(end)}</div>'
    return {"BACKGROUND": head + '<div id="dv-chart">' + "".join(rows_html) + "</div>", "CSS": css, "JS": count + "\n".join(js),
            "scenes": scenes}
