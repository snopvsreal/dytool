"""Phong cách của mẫu quảng cáo quần áo / giày dép (product.py) — MỖI phong cách 1 đặc trưng nhìn là nhận ra.

Người dùng 2026-12-15: "vài mẫu dùng đi dùng lại, mỗi mẫu 1 đặc trưng riêng để giới thiệu quần áo giày dép; 1 mẫu dùng được cho
tất cả sản phẩm; viết backend sao cho AI dễ nhận ra mẫu". Mỗi phong cách là 1 HỒ SƠ có cấu trúc:
  - phần cho người: name, feature (đặc trưng 1 dòng)
  - phần cho AI: tone (giọng viết lời), fits (hợp sản phẩm nào), avoid, words (số từ tối đa từng loại câu)  -> `catalog()`
  - phần vẽ: geometry (khung ảnh), màu, motion (nhịp), css riêng + html trang trí riêng
Dùng được cho MỌI loại sản phẩm: bố cục không phụ thuộc loại; loại sản phẩm chỉ đổi chỗ cần soi + lời (product_ai.py).
Thêm phong cách mới = thêm 1 mục STYLES + 1 nhánh `extra_css` / `extra_html` (nếu cần) — không đụng product.py."""
from __future__ import annotations

STYLES: dict[str, dict] = {
    "soft": {
        "name": "Tối giản", "feature": "Nền kem như studio, chữ đen thanh, chuyển cảnh trượt nhẹ",
        "tone": "nhẹ nhàng, tinh tế, như người bạn tư vấn; câu ngắn, rõ, không hô hào",
        "fits": "mọi sản phẩm; hợp nhất đồ basic, công sở, màu trung tính, ảnh nền trắng",
        "avoid": "từ cảm thán, chữ 'siêu', 'cực'",
        "words": {"hook": 12, "detail": 14, "mix": 18, "cta": 10},
        "stage": (90, 400, 900, 880), "bg": "#f3efe8", "ink": "#1b1b1d", "sub": "rgba(27,27,29,.55)", "panel": "rgba(255,255,255,.94)",
        "accent": None, "motion": {"ease": "power2.inOut", "zoom": 2.2, "zd": .8, "cut": .45, "pin": .7},
    },
    "sale": {
        "name": "Sale sôi động", "feature": "Nền màu nhấn có sọc chéo, chữ to nghiêng, nhãn sticker nảy, giá nổi bật",
        "tone": "hào hứng, dồn dập, nhấn vào lợi ích và giá trị; được dùng 1 từ cảm thán mỗi câu",
        "fits": "sản phẩm đang giảm giá, đồ giá tốt, combo, flash sale, dép / áo thun nhiều màu",
        "avoid": "câu dài, giọng trầm buồn",
        "words": {"hook": 9, "detail": 10, "mix": 14, "cta": 8},
        "stage": (110, 420, 860, 860), "bg": "var(--dy-accent)", "ink": "#121212", "sub": "rgba(18,18,18,.6)", "panel": "#121212",
        "accent": "#121212", "motion": {"ease": "back.out(1.7)", "zoom": 2.4, "zd": .5, "cut": .2, "pin": .45},
    },
    "lux": {
        "name": "Sang trọng", "feature": "Nền đen, viền vàng mảnh, chữ thưa viết hoa, chuyển cảnh chậm",
        "tone": "chậm rãi, sang trọng, chọn từ gợi cảm giác (đường nét, phom dáng, hoàn thiện); không hô hào, không nói giá rẻ",
        "fits": "đầm dự tiệc, áo khoác dạ, vest, giày da, giày cao gót, túi xách, đồ màu tối",
        "avoid": "từ 'rẻ', 'sale', cảm thán, tiếng lóng",
        "words": {"hook": 12, "detail": 14, "mix": 18, "cta": 10},
        "stage": (120, 420, 840, 860), "bg": "#0c0c0e", "ink": "#f3ece0", "sub": "rgba(243,236,224,.55)", "panel": "rgba(12,12,14,.9)",
        "accent": "#c9a96e", "motion": {"ease": "power1.inOut", "zoom": 1.8, "zd": 1.3, "cut": .9, "pin": 1.1},
    },
    "street": {
        "name": "Đường phố", "feature": "Nền bê tông, ảnh kiểu polaroid nghiêng, nhãn băng dính, cắt nhanh",
        "tone": "trẻ trung, cá tính, nói thẳng; được dùng từ của giới trẻ vừa phải (chất, đỉnh, auto đẹp)",
        "fits": "áo thun in hình, hoodie, jean, quần túi hộp, sneaker, đồ oversize, phụ kiện cá tính",
        "avoid": "giọng trang trọng, câu dài",
        "words": {"hook": 10, "detail": 12, "mix": 16, "cta": 9},
        "stage": (110, 470, 860, 820), "bg": "#3a3a3c", "ink": "#ffffff", "sub": "rgba(255,255,255,.6)", "panel": "rgba(20,20,22,.88)",
        "accent": None, "motion": {"ease": "power4.out", "zoom": 2.4, "zd": .45, "cut": .08, "pin": .4},
    },
    "mag": {
        "name": "Tạp chí", "feature": "Bố cục bìa tạp chí: tên sản phẩm dọc thật lớn, số trang, đường kẻ mảnh",
        "tone": "như biên tập viên thời trang: gợi cảm hứng, kể cách mặc / phối, dịp dùng",
        "fits": "váy, đầm, set đồ, đồ theo mùa, sản phẩm có nhiều ảnh mặc thử / phối",
        "avoid": "liệt kê khô khan, hô hào mua",
        "words": {"hook": 12, "detail": 14, "mix": 20, "cta": 10},
        "stage": (230, 360, 790, 940), "bg": "#ece5d9", "ink": "#181818", "sub": "rgba(24,24,24,.55)", "panel": "rgba(236,229,217,.95)",
        "accent": None, "motion": {"ease": "power3.inOut", "zoom": 2.0, "zd": .9, "cut": .6, "pin": .8},
    },
    "spec": {
        "name": "Soi kỹ thuật", "feature": "Nền xanh bản vẽ có lưới, khung ngắm vuông, nhãn đánh số 01 02 kiểu thông số",
        "tone": "rõ ràng, nêu cấu tạo từng phần và công dụng của nó, ít tính từ; như người bán am hiểu sản phẩm",
        "fits": "giày, sneaker, dép, sandal, túi, balo, áo khoác — sản phẩm có nhiều chi tiết cấu tạo",
        "avoid": "tính từ sáo rỗng (đẹp xuất sắc, tuyệt vời)",
        "words": {"hook": 11, "detail": 14, "mix": 16, "cta": 10},
        "stage": (90, 420, 900, 860), "bg": "#0e1a26", "ink": "#dbe7f3", "sub": "rgba(219,231,243,.55)", "panel": "rgba(14,26,38,.92)",
        "accent": None, "motion": {"ease": "power2.inOut", "zoom": 2.1, "zd": .7, "cut": .3, "pin": .6},
    },
}
DEFAULT = "soft"


def catalog() -> list[dict]:
    """Hồ sơ gọn gửi cho AI (chọn phong cách hợp ảnh / viết lời đúng giọng)."""
    return [{"id": k, "name": v["name"], "look": v["feature"], "tone": v["tone"], "fits": v["fits"], "avoid": v["avoid"]} for k, v in STYLES.items()]


def get(sid: str) -> dict:
    return STYLES.get(sid) or STYLES[DEFAULT]


def css(sid: str, tfs: int) -> str:
    """CSS riêng từng phong cách (chung: biến màu; riêng: tiêu đề, nhãn chi tiết, bảng, nền trang trí)."""
    s = get(sid)
    x0, y0, W, H = s["stage"]
    acc = s["accent"] or "var(--dy-accent)"
    base = f"""
#root{{background:{s["bg"]};color:{s["ink"]};--pv-acc:{acc};--pv-sub:{s["sub"]};--pv-panel:{s["panel"]}}}
#pv-stage{{position:absolute;left:{x0}px;top:{y0}px;width:{W}px;height:{H}px;overflow:hidden}}
#pv-title{{position:absolute;left:90px;width:900px;top:258px;text-align:center;font-weight:800;font-size:{tfs}px;line-height:1.15}}
.pv-k{{font-weight:600;font-size:34px;color:var(--pv-sub);margin-bottom:18px}}
.pv-big{{font-weight:800;font-size:110px;line-height:1.05;color:var(--pv-acc)}}
.pv-old{{font-weight:600;font-size:52px;color:var(--pv-sub);text-decoration:line-through;margin-top:10px}}
.pv-off{{display:inline-block;margin-top:22px;padding:8px 22px;background:var(--pv-acc);color:{s["bg"] if not s["bg"].startswith("var") else "#fff"};font-weight:800;font-size:44px}}
.pv-until{{font-weight:600;font-size:38px;margin-top:22px}}
.pv-chips{{display:flex;flex-wrap:wrap;gap:16px;justify-content:center}}
.pv-chips b{{padding:12px 30px;border:3px solid currentColor;font-size:50px;font-weight:800}}
.pv-note{{font-weight:500;font-size:38px;line-height:1.3;margin-top:28px}}
.pv-mix{{font-weight:700;font-size:52px;line-height:1.28}}
.pv-panel{{position:absolute;left:{x0 + 30}px;width:{W - 60}px;top:{y0 + 140}px;padding:48px 40px;text-align:center;background:var(--pv-panel)}}
.pv-grid{{position:absolute;left:{x0}px;top:{y0}px;width:{W}px;height:{H - 150}px;display:grid;gap:12px}}
.pv-grid div{{background-size:cover;background-position:center}}
.pv-cols{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + H - 118}px}}
.pv-cta{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + H - 270}px;text-align:center}}
.pv-cta span{{display:inline-block;padding:24px 44px 28px;background:var(--pv-acc);color:{s["bg"] if not s["bg"].startswith("var") else "#fff"};font-weight:800;font-size:58px;line-height:1.2;max-width:{W}px}}
.pv-ring{{position:absolute;left:{x0 + W / 2 - 54:.0f}px;top:{y0 + H / 2 - 54:.0f}px;width:108px;height:108px;border-radius:50%;border:5px solid var(--pv-acc)}}
.pv-line{{position:absolute;left:{x0 + W / 2 - 2.5:.0f}px;top:{y0 + 150}px;width:5px;height:{H / 2 - 150 - 54:.0f}px;background:var(--pv-acc);transform-origin:50% 100%}}
.pv-label{{position:absolute;left:{x0}px;width:{W}px;top:{y0 + 56}px;text-align:center}}
.pv-label span{{display:inline-block;padding:14px 30px 18px;background:var(--pv-acc);color:#14171c;font-weight:800;font-size:54px;line-height:1.15}}
"""
    if sid == "soft":
        return base + f"""
#pv-title{{font-weight:700;letter-spacing:-.01em}}
.pv-label span{{background:#1b1b1d;color:#f3efe8;font-weight:600;font-size:48px}}
.pv-ring{{border-color:#1b1b1d;border-width:3px;box-shadow:0 0 0 10px rgba(255,255,255,.55)}}
.pv-line{{background:#1b1b1d;width:3px}}
.pv-panel{{box-shadow:0 20px 60px rgba(0,0,0,.08)}}
.pv-big{{color:#1b1b1d}} .pv-off{{background:#1b1b1d;color:#f3efe8}} .pv-cta span{{background:#1b1b1d;color:#f3efe8}}
#pv-shadow{{position:absolute;left:{x0 + 40}px;top:{y0 + H - 30}px;width:{W - 80}px;height:40px;border-radius:50%;background:rgba(0,0,0,.12);filter:blur(18px)}}
"""
    if sid == "sale":
        return base + f"""

.pv-stripes{{position:absolute;left:-240px;right:-240px;height:70px;background:repeating-linear-gradient(-45deg,#121212 0 26px,transparent 26px 52px);opacity:.9}}
#pv-title{{text-transform:uppercase;font-style:italic;transform:skewX(-6deg);font-size:{int(tfs * 1.1)}px;letter-spacing:-.02em}}
#pv-stage{{background:#fff;outline:12px solid #fff;box-shadow:16px 16px 0 #121212}}
.pv-label span{{background:#fff;color:#121212;border:5px solid #121212;transform:rotate(-4deg);box-shadow:8px 8px 0 #121212;font-size:56px}}
.pv-ring{{border-color:#121212;border-width:7px}} .pv-line{{background:#121212}}
.pv-panel{{color:#fff;transform:rotate(-2deg);box-shadow:14px 14px 0 rgba(0,0,0,.25)}}
.pv-panel .pv-k{{color:rgba(255,255,255,.7)}} .pv-big{{color:var(--dy-accent);font-size:130px;font-style:italic}}
.pv-old{{color:rgba(255,255,255,.6)}} .pv-off{{background:var(--dy-accent);color:#121212;font-size:56px;transform:rotate(-6deg)}}
.pv-cta span{{background:#121212;color:var(--dy-accent);font-style:italic;text-transform:uppercase;font-size:60px}}
"""
    if sid == "lux":
        return base + f"""
#pv-frame{{position:absolute;left:44px;top:200px;right:44px;bottom:520px;border:1px solid rgba(201,169,110,.65)}}
#pv-kicker{{position:absolute;left:0;right:0;top:226px;text-align:center;font-weight:500;font-size:24px;letter-spacing:.5em;color:var(--pv-acc)}}
#pv-title{{top:272px;font-weight:400;text-transform:uppercase;letter-spacing:.22em;font-size:{max(34, int(tfs * .72))}px}}
.pv-label span{{background:transparent;color:var(--pv-acc);border:1px solid var(--pv-acc);font-weight:500;text-transform:uppercase;letter-spacing:.2em;font-size:36px;padding:16px 34px}}
.pv-ring{{border-width:1.5px;width:150px;height:150px;left:{x0 + W / 2 - 75:.0f}px;top:{y0 + H / 2 - 75:.0f}px}}
.pv-line{{width:1.5px}}
.pv-panel{{border:1px solid rgba(201,169,110,.5)}} .pv-k{{text-transform:uppercase;letter-spacing:.3em;font-size:26px}}
.pv-big{{font-weight:500;letter-spacing:.04em}} .pv-mix{{font-weight:400;font-size:46px;line-height:1.45}}
.pv-off{{background:transparent;border:1px solid var(--pv-acc);color:var(--pv-acc);font-weight:500}}
.pv-cta span{{background:transparent;border:1px solid var(--pv-acc);color:var(--pv-acc);font-weight:500;text-transform:uppercase;letter-spacing:.14em;font-size:40px}}
.pv-chips b{{border-width:1px;font-weight:500}}
"""
    if sid == "street":
        return base + f"""
#root{{background:radial-gradient(circle at 20% 30%,rgba(255,255,255,.06),transparent 40%),radial-gradient(circle at 80% 70%,rgba(0,0,0,.25),transparent 45%),
  repeating-radial-gradient(circle at 50% 50%,rgba(255,255,255,.025) 0 2px,transparent 2px 5px),#3a3a3c}}
#pv-stage{{background:#fff;outline:18px solid #fff;box-shadow:0 30px 60px rgba(0,0,0,.45);transform:rotate(-2deg)}}
#pv-title{{text-transform:uppercase;letter-spacing:-.01em;font-size:{min(tfs, 52)}px;top:250px}}
#pv-title span{{display:inline;background:var(--pv-acc);color:#121212;padding:4px 18px;box-decoration-break:clone;-webkit-box-decoration-break:clone;line-height:1.35}}
.pv-label span{{background:rgba(240,228,196,.92);color:#222;transform:rotate(3deg);font-weight:800;text-transform:uppercase;font-size:50px;
  box-shadow:0 6px 14px rgba(0,0,0,.35)}}
.pv-ring{{border-style:dashed;border-width:6px}}
.pv-panel{{transform:rotate(1.5deg)}} .pv-cta span{{text-transform:uppercase;transform:rotate(-2deg);color:#121212}}
"""
    if sid == "mag":
        return base + f"""
#pv-vert{{position:absolute;left:36px;top:300px;height:1020px;writing-mode:vertical-rl;transform:rotate(180deg);font-weight:800;font-size:150px;
  line-height:1;letter-spacing:-.03em;white-space:nowrap;overflow:hidden;text-transform:uppercase;color:{s["ink"]}}}
#pv-issue{{position:absolute;right:60px;top:236px;font-weight:600;font-size:28px;letter-spacing:.2em}}
#pv-rule{{position:absolute;left:230px;right:60px;top:284px;height:2px;background:{s["ink"]}}}
#pv-title{{left:230px;width:790px;text-align:left;top:300px;font-size:{max(30, int(tfs * .6))}px;font-weight:600;font-style:italic}}
.pv-label{{text-align:left;left:{x0 + 24}px}}
.pv-label span{{background:{s["ink"]};color:{s["bg"]};font-style:italic;font-weight:700;font-size:46px}}
.pv-ring{{border-color:{s["ink"]};border-width:3px}} .pv-line{{background:{s["ink"]};width:3px}}
.pv-panel{{text-align:left;border-top:3px solid {s["ink"]}}} .pv-mix{{font-style:italic;font-weight:600}}
.pv-big{{color:{s["ink"]}}} .pv-off{{background:{s["ink"]};color:{s["bg"]}}} .pv-cta span{{background:{s["ink"]};color:{s["bg"]};font-style:italic}}
"""
    if sid == "spec":
        return base + f"""
#root{{background:linear-gradient(rgba(219,231,243,.07) 1px,transparent 1px) 0 0/60px 60px,
  linear-gradient(90deg,rgba(219,231,243,.07) 1px,transparent 1px) 0 0/60px 60px,#0e1a26}}
#pv-sheet{{position:absolute;left:90px;top:222px;font-weight:600;font-size:24px;letter-spacing:.3em;color:var(--pv-acc)}}
#pv-title{{text-align:left;left:90px;top:262px;text-transform:uppercase;letter-spacing:.04em;font-size:{max(34, int(tfs * .82))}px}}
#pv-stage{{outline:2px solid rgba(219,231,243,.35)}}
.pv-ring{{border-radius:0;border-width:3px;width:140px;height:140px;left:{x0 + W / 2 - 70:.0f}px;top:{y0 + H / 2 - 70:.0f}px;
  background:linear-gradient(var(--pv-acc),var(--pv-acc)) 50% 0/3px 22px no-repeat,linear-gradient(var(--pv-acc),var(--pv-acc)) 50% 100%/3px 22px no-repeat,
  linear-gradient(var(--pv-acc),var(--pv-acc)) 0 50%/22px 3px no-repeat,linear-gradient(var(--pv-acc),var(--pv-acc)) 100% 50%/22px 3px no-repeat}}
.pv-line{{display:none}}
.pv-label{{top:auto;bottom:{1920 - (y0 + H) + 24}px;left:{x0 + 24}px;width:auto;text-align:left}}
.pv-label span{{background:var(--pv-panel);color:{s["ink"]};border-left:8px solid var(--pv-acc);font-weight:700;text-transform:uppercase;letter-spacing:.06em;font-size:44px}}
.pv-label b{{color:var(--pv-acc);margin-right:18px}}
.pv-panel{{text-align:left;border:2px solid rgba(219,231,243,.3)}} .pv-k{{text-transform:uppercase;letter-spacing:.25em;font-size:26px}}
.pv-chips{{justify-content:flex-start}} .pv-chips b{{border-width:2px}}
.pv-cta span{{color:#0e1a26}}
"""
    return base


def extra_html(sid: str, title: str, esc) -> tuple[str, str]:
    """(trang trí phía sau khung ảnh, tiêu đề) riêng từng phong cách."""
    t = f'<div id="pv-title">{esc(title)}</div>'
    if sid == "soft":
        return '<div id="pv-shadow"></div>', t
    if sid == "sale":
        return '<div class="pv-stripes" style="top:150px"></div><div class="pv-stripes" style="top:1290px"></div>', t
    if sid == "lux":
        return '<div id="pv-frame"></div><div id="pv-kicker">NEW COLLECTION</div>', t
    if sid == "street":
        return "", f'<div id="pv-title"><span>{esc(title)}</span></div>'
    if sid == "mag":
        ws, v = title.split(), ""
        for w_ in ws:
            if len((v + " " + w_).strip()) > 14 and v:
                break
            v = (v + " " + w_).strip()
        fs = max(70, min(150, int(1000 / (0.68 * max(1, len(v))))))
        return (f'<div id="pv-vert" style="font-size:{fs}px">{esc(v)}</div><div id="pv-issue">NO. 01</div><div id="pv-rule"></div>', t)
    if sid == "spec":
        return '<div id="pv-sheet">SPEC SHEET</div>', t
    return "", t


def title_in(sid: str) -> str:
    """Hiệu ứng hiện tiêu đề (GSAP) — mỗi phong cách 1 kiểu."""
    return {
        "soft": 'tl.fromTo("#pv-title", {opacity:0, y:24}, {opacity:1, y:0, duration:.7, ease:"power2.out"}, .05);',
        "sale": 'tl.fromTo("#pv-title", {opacity:0, scale:1.5}, {opacity:1, scale:1, duration:.45, ease:"back.out(2.6)"}, .05);'
                'tl.fromTo(".pv-stripes", {x:-200}, {x:0, duration:4, ease:"none"}, 0);',
        "lux": 'tl.fromTo("#pv-kicker", {opacity:0, letterSpacing:"1.2em"}, {opacity:1, letterSpacing:".5em", duration:1.4, ease:"power2.out"}, .05);'
               'tl.fromTo("#pv-title", {opacity:0}, {opacity:1, duration:1.2, ease:"power1.out"}, .35);'
               'tl.fromTo("#pv-frame", {opacity:0, scale:1.03}, {opacity:1, scale:1, duration:1.6, ease:"power2.out"}, 0);',
        "street": 'tl.fromTo("#pv-title", {opacity:0, x:-120}, {opacity:1, x:0, duration:.35, ease:"power4.out"}, .05);'
                  'tl.fromTo("#pv-stage", {rotation:-8, scale:.9}, {rotation:-2, scale:1, duration:.45, ease:"back.out(2)"}, 0);',
        "mag": 'tl.fromTo("#pv-vert", {opacity:0, y:120}, {opacity:1, y:0, duration:.9, ease:"power3.out"}, .05);'
               'tl.fromTo("#pv-rule", {scaleX:0, transformOrigin:"0 50%"}, {scaleX:1, duration:.8, ease:"power2.inOut"}, .2);'
               'tl.fromTo("#pv-title, #pv-issue", {opacity:0}, {opacity:1, duration:.6}, .5);',
        "spec": 'tl.fromTo("#pv-sheet", {opacity:0}, {opacity:1, duration:.3}, .05);'
                'tl.fromTo("#pv-title", {opacity:0, x:-30}, {opacity:1, x:0, duration:.5, ease:"power2.out"}, .2);',
    }.get(sid, "")


def label_html(sid: str, i: int, label: str, esc) -> str:
    """Nội dung nhãn chi tiết (Soi kỹ thuật có số thứ tự 01 02…)."""
    return f"<span><b>{i + 1:02d}</b>{esc(label)}</span>" if sid == "spec" else f"<span>{esc(label)}</span>"
