"""AI cho mẫu quảng cáo quần áo / giày dép (product.py) — 2 bước, theo góp ý của Codex (2026-12-15):

1. `read_photos` (có ảnh, chạy 1 lần / bộ ảnh): nhận LOẠI sản phẩm theo danh mục CATEGORIES (mỗi loại có danh sách chỗ cần
   soi — giày: mũi, thân, cổ, dây, lót, đế, gót…), trả `facts` (chỉ điều NHÌN thấy, kèm ảnh nào), điểm chi tiết + toạ độ,
   và xếp hạng phong cách hợp nhất dựa trên hồ sơ `product_styles.catalog()`.
2. `write_lines` (chỉ chữ, không gửi lại ảnh): viết lời theo GIỌNG + giới hạn số từ của phong cách đang chọn, từ facts đã
   được người dùng duyệt. Đổi mẫu -> chỉ chạy lại bước 2. Câu vượt giới hạn -> hỏi lại đúng các câu đó 1 lần.

Backend "dễ cho AI": mọi thứ AI cần biết đều là dữ liệu có cấu trúc gửi kèm đề bài (CATEGORIES, catalog phong cách, giới hạn
từ), AI chỉ trả JSON theo khuôn; Python kiểm tra lại (loại lạ -> "khac", phong cách lạ -> bỏ, điểm ngoài ảnh -> bỏ)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import product_styles as PS

CATEGORIES: dict[str, dict] = {
    "ao": {"name": "Áo", "look": ["cổ áo", "tay áo / bo tay", "hàng cúc / khoá", "túi", "vạt / gấu áo", "đường may", "hoạ tiết / in / thêu"], "size": "S M L XL"},
    "quan": {"name": "Quần", "look": ["cạp / lưng", "khoá kéo / cúc", "túi", "ống quần", "gấu", "đường may", "đỉa quần"], "size": "S M L XL hoặc 28–34"},
    "vay": {"name": "Váy / đầm", "look": ["cổ / vai", "eo / chiết eo", "chân váy / xếp ly", "tay", "nơ / phụ kiện đi kèm", "khoá lưng", "độ dài"], "size": "S M L"},
    "khoac": {"name": "Áo khoác", "look": ["mũ", "cổ", "khoá kéo / cúc", "túi", "bo tay / bo gấu", "lớp lót", "đường may chần"], "size": "S M L XL"},
    "giay": {"name": "Giày", "look": ["mũi giày", "thân giày", "cổ giày", "dây buộc / quai dán", "lưỡi gà", "lót trong", "đế giữa", "đế ngoài / rãnh chống trượt", "gót", "logo / chi tiết trang trí"], "size": "36–44 (EU)"},
    "dep": {"name": "Dép / sandal", "look": ["quai", "khoá / khuy", "lót chân", "đế", "gót", "đường viền"], "size": "36–44 (EU)"},
    "tui": {"name": "Túi / balo", "look": ["quai", "khoá", "ngăn trong / ngoài", "đáy", "đường may", "logo / phụ kiện kim loại"], "size": "kích thước (cm)"},
    "phukien": {"name": "Phụ kiện", "look": ["chi tiết nổi bật", "chất liệu bề mặt", "khoá / móc", "hoạ tiết"], "size": ""},
    "khac": {"name": "Sản phẩm khác", "look": ["chi tiết nổi bật"], "size": ""},
}

READ = """Bạn là chuyên viên đọc ảnh sản phẩm cho shop thời trang online Việt Nam. Xem {n} ảnh ({names}) — cùng 1 sản phẩm.
Bước 1: xác định LOẠI sản phẩm theo danh mục dưới (chọn đúng 1 id). Bước 2: soi các chỗ trong danh sách "look" của loại đó,
chỉ ghi chỗ NHÌN RÕ (khuất / mờ thì bỏ). Bước 3: xếp các phong cách video hợp với sản phẩm này nhất (dựa trên "fits").
DANH MỤC LOẠI: {cats}
PHONG CÁCH VIDEO: {styles}
Trả về DUY NHẤT 1 đối tượng JSON (không markdown), tiếng Việt có dấu:
{{"category": id loại, "name": tên ngắn ≤ 6 từ (vd "Sneaker da trắng đế bằng"), "kind": loại cụ thể (vd "giày sneaker cổ thấp"),
 "colors": [màu THẤY], "fit": dáng / phom (≤ 8 từ), "surface": tả bề mặt nhìn thấy (KHÔNG khẳng định chất liệu),
 "facts": [tối đa 8 điều nhìn thấy, mỗi điều {{"img": số ảnh từ 1, "text": ≤ 15 từ}}],
 "points": [tối đa 4 chi tiết đáng khoe nhất, {{"img": số ảnh từ 1, "x": 0-100 (% từ trái), "y": 0-100 (% từ trên), "label": ≤ 4 từ,
            "fact": điều nhìn thấy ở chỗ đó ≤ 15 từ}}],
 "styles": [id phong cách, hợp nhất trước, đủ cả {k} id], "why": 1 câu ≤ 20 từ vì sao phong cách đầu hợp}}
Luật: KHÔNG bịa chất liệu, độ êm, chống nước, thương hiệu, giá, khuyến mãi, số lượng bán, đánh giá; x, y đặt đúng chỗ chi tiết."""

WRITE = """Bạn viết lời đọc cho video quảng cáo {cat} của shop online Việt Nam (giọng đọc máy, ~4 tiếng / giây).
PHONG CÁCH: {style}
Giọng: {tone}. Tránh: {avoid}.
SẢN PHẨM (chỉ dùng thông tin này, không thêm gì): {facts}
Trả về DUY NHẤT 1 đối tượng JSON, tiếng Việt có dấu, không emoji, không viết hoa toàn bộ:
{{"hook": câu mở ≤ {w_hook} từ, gây tò mò, nói với người xem,
 "says": [{n} câu, câu thứ i nói về chi tiết thứ i trong "chi_tiet", mỗi câu ≤ {w_detail} từ, nêu điều thấy được + lợi ích khi mặc / đi],
 "mix": 1 câu gợi ý phối đồ / dịp dùng ≤ {w_mix} từ,
 "cta": câu kêu gọi mua ≤ {w_cta} từ,
 "caption": caption ≤ 150 ký tự + 3–5 hashtag không dấu}}
Luật: không bịa chất liệu / độ êm / chống nước / thương hiệu / bán chạy; chỉ nói giá, ưu đãi, size khi có trong SẢN PHẨM."""


def _json_obj(txt: str) -> dict:
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("AI không trả về JSON")
    return json.loads(txt[a:b + 1])


def _ask(prompt: str, provider: str | None, images: list[Path] | None = None) -> dict:
    from .. import ai
    try:
        return _json_obj(ai.ask(prompt, provider=provider, images=images, timeout=300))
    except ValueError:
        return _json_obj(ai.ask(prompt + "\nNHẮC LẠI: chỉ trả 1 đối tượng JSON.", provider=provider, images=images, timeout=300))


def _s(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def words(t: str) -> int:
    return len(re.findall(r"\w+", t or ""))


def read_photos(photos: list[Path], provider: str | None = None) -> dict:
    """Bước 1 (ảnh đã thu nhỏ) -> {category, name, kind, colors, fit, surface, facts, points, styles, why}."""
    cats = json.dumps({k: {"ten": v["name"], "look": v["look"]} for k, v in CATEGORIES.items()}, ensure_ascii=False)
    styles = json.dumps(PS.catalog(), ensure_ascii=False)
    d = _ask(READ.format(n=len(photos), names=", ".join(f"{i + 1}.jpg" for i in range(len(photos))), cats=cats, styles=styles,
                         k=len(PS.STYLES)), provider, photos)
    n = len(photos)

    def img(v) -> int:
        try:
            k = int(v) - 1
        except (TypeError, ValueError):
            return -1
        return k if 0 <= k < n else -1
    lst = lambda v: v if isinstance(v, list) else []      # noqa: E731 — JSON đúng cú pháp nhưng sai kiểu
    facts = [{"img": img(f.get("img")), "text": _s(f.get("text"), 120)} for f in lst(d.get("facts")) if isinstance(f, dict) and f.get("text")]
    pts = []
    for p in lst(d.get("points")):
        try:
            k, x, y = img(p.get("img")), float(p.get("x")) / 100, float(p.get("y")) / 100
        except (TypeError, ValueError, AttributeError):
            continue
        if k >= 0 and 0 <= x <= 1 and 0 <= y <= 1 and p.get("label"):          # điểm ngoài ảnh / ảnh không có -> bỏ
            pts.append({"img": k, "x": x, "y": y, "label": _s(p["label"], 28), "fact": _s(p.get("fact"), 120), "say": ""})
    sty = [s for s in dict.fromkeys(str(x) for x in lst(d.get("styles"))) if s in PS.STYLES]
    sty += [s for s in PS.STYLES if s not in sty]
    cat = d.get("category") if isinstance(d.get("category"), str) and d.get("category") in CATEGORIES else "khac"
    return {"category": cat, "name": _s(d.get("name"), 60), "kind": _s(d.get("kind"), 40), "colors": [_s(c, 20) for c in lst(d.get("colors")) if c][:6],
            "fit": _s(d.get("fit"), 60), "surface": _s(d.get("surface"), 120), "facts": [f for f in facts if f["text"]][:8],
            "points": pts[:4], "styles": sty, "why": _s(d.get("why"), 160)}


def _brief(p: dict) -> dict:
    """Những gì AI được phép nói (đã qua người dùng duyệt)."""
    from .product import vnd
    b = {"ten": p["name"], "loai": p["kind"] or CATEGORIES.get(p.get("category") or "khac", CATEGORIES["khac"])["name"],
         "mau": p["colors"], "dang": p["fit"], "dieu_thay_duoc": [f["text"] for f in p.get("facts") or []],
         "chi_tiet": [{"nhan": x["label"], "thay": x.get("fact") or ""} for x in p["points"]]}
    if p.get("material"):
        b["chat_lieu_shop_xac_nhan"] = p["material"]
    if p.get("price"):
        b["gia"] = vnd(p["price"]) + (f" (giá cũ {vnd(p['old_price'])})" if p.get("old_price") else "")
    if p.get("until"):
        b["han_uu_dai"] = p["until"]
    if p.get("sizes"):
        b["size"] = p["sizes"]
    return b


def write_lines(p: dict, style: str, provider: str | None = None) -> dict:
    """Bước 2 (chỉ chữ): sản phẩm đã duyệt + phong cách -> {hook, says[], mix, cta, caption}. Câu quá dài -> hỏi lại 1 lần."""
    s = PS.get(style)
    w = s["words"]
    cat = CATEGORIES.get(p.get("category") or "khac", CATEGORIES["khac"])["name"].lower()
    n = len(p["points"])
    prompt = WRITE.format(cat=cat, style=f'{s["name"]} — {s["feature"]}', tone=s["tone"], avoid=s["avoid"],
                          facts=json.dumps(_brief(p), ensure_ascii=False), n=n, w_hook=w["hook"], w_detail=w["detail"], w_mix=w["mix"], w_cta=w["cta"])
    d = _ask(prompt, provider)
    raw = d.get("says") if isinstance(d.get("says"), list) else []
    says = ([_s(x, 160) for x in raw] + [""] * n)[:n]
    out = {"hook": _s(d.get("hook"), 120), "says": says, "mix": _s(d.get("mix"), 160), "cta": _s(d.get("cta"), 100), "caption": _s(d.get("caption"), 300)}
    over = [k for k in ("hook", "mix", "cta") if words(out[k]) > w[k] + 2] + [f"says[{i}]" for i, x in enumerate(says) if words(x) > w["detail"] + 2]
    if over:                                                 # vượt số từ: viết lại đúng các câu đó (giữ ý), không cắt cụt
        fix = _ask(prompt + "\nBản trước:\n" + json.dumps(out, ensure_ascii=False) + f"\nCác câu QUÁ DÀI: {', '.join(over)}. Viết lại cho đúng giới hạn "
                   "số từ, giữ nguyên ý và các câu khác. Trả lại đủ JSON.", provider)
        for k in ("hook", "mix", "cta"):
            if k in over and fix.get(k):
                out[k] = _s(fix[k], 120)
        fs = fix.get("says") if isinstance(fix.get("says"), list) else []
        for i in range(n):
            if f"says[{i}]" in over and i < len(fs) and fs[i]:
                out["says"][i] = _s(fs[i], 160)
    return out
