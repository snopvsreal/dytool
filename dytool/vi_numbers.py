"""Đọc số kiểu Việt cho lồng tiếng (người dùng 2026-12-02: "2024", "3,5kg" đọc chưa chuẩn).

`spoken(text)` đổi số / đơn vị / giờ / ngày / phần trăm thành chữ ĐỂ ĐỌC — phụ đề vẫn giữ chữ số. Tự viết (vài chục
dòng quy tắc) thay cho num2words: gói đó LGPL, cách đọc tiếng Việt của nó thiếu "lăm / mốt / tư / linh" và không xử lý
đơn vị. Chỉ đổi khi chắc chắn là số; chuỗi lạ (mã, số dài > 15 chữ số) đọc từng chữ số."""
from __future__ import annotations

import re

DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]


def _two(n: int, full: bool) -> list[str]:
    """0..99. full = đứng sau hàng trăm (05 -> "linh năm")."""
    t, u = divmod(n, 10)
    if t == 0:
        if u == 0:
            return []
        return (["linh"] if full else []) + [DIGITS[u]]
    out = ["mười"] if t == 1 else [DIGITS[t], "mươi"]
    if u == 1 and t > 1:
        out.append("mốt")
    elif u == 4 and t > 1:
        out.append("tư")
    elif u == 5:
        out.append("lăm")
    elif u:
        out.append(DIGITS[u])
    return out


def _three(n: int, full: bool) -> list[str]:
    """0..999. full = không phải nhóm đầu tiên (đọc cả "không trăm")."""
    h, r = divmod(n, 100)
    if h == 0 and not full:
        return _two(r, False)
    if n == 0:
        return []
    return [DIGITS[h], "trăm"] + _two(r, True)


UNITS = ["", "nghìn", "triệu", "tỷ"]


def read_int(n: int) -> str:
    if n < 0:
        return "âm " + read_int(-n)
    if n == 0:
        return "không"
    if n >= 10 ** 15:
        return " ".join(DIGITS[int(c)] for c in str(n))
    groups = []
    while n:
        n, g = divmod(n, 1000)
        groups.append(g)
    words: list[str] = []
    top = len(groups) - 1
    for i in range(top, -1, -1):
        g = groups[i]
        if g == 0:
            # "một tỷ" / "hai nghìn tỷ": nhóm tỷ = 0 mà còn nghìn tỷ phía trên vẫn phải nói "tỷ"
            if i == 3 and top > 3:
                words.append("tỷ")
            continue
        unit = UNITS[i] if i < 4 else UNITS[i - 3]
        words += _three(g, i != top)
        if unit:
            words.append(unit)
    return " ".join(w for w in words if w)


def _num(s: str) -> str:
    """Chuỗi số kiểu Việt: "1.000.000" (dấu chấm hàng nghìn), "3,5" (dấu phẩy thập phân), "3.5" (2 chữ số sau dấu chấm
    trở xuống = thập phân)."""
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        return read_int(int(s.replace(".", "")))
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{3})+),(\d+)", s)          # "1.234,5" = nghìn chấm + thập phân phẩy
    if m:
        return _num(m.group(1).replace(".", "") + "," + m.group(2))
    m = re.fullmatch(r"(\d+)[,.](\d+)", s)
    if m:
        frac = m.group(2)
        # phần thập phân: "3,05" -> "ba phẩy không năm"; "3,5" -> "ba phẩy năm"; "3,25" -> "ba phẩy hai mươi lăm"
        tail = " ".join(DIGITS[int(c)] for c in frac) if frac.startswith("0") or len(frac) > 2 else read_int(int(frac))
        return f"{read_int(int(m.group(1)))} phẩy {tail}"
    if s.isdecimal():
        if len(s) > 1 and s.startswith("0"):
            return " ".join(DIGITS[int(c)] for c in s)      # số điện thoại / mã: đọc từng số
        return read_int(int(s))
    return s


NUM = r"\d+(?:[.,]\d+)*"
# đơn vị đứng ngay sau số (có hoặc không dấu cách) — chỉ những đơn vị không nhầm với chữ thường
UNIT_WORDS = {
    "kg": "ki lô gam", "g": "gam", "mg": "mi li gam", "km": "ki lô mét", "m": "mét", "cm": "xen ti mét",
    "mm": "mi li mét", "ml": "mi li lít", "l": "lít", "km/h": "ki lô mét trên giờ", "m²": "mét vuông",
    "m2": "mét vuông", "ha": "héc ta", "°c": "độ xê", "°": "độ", "h": "giờ", "p": "phút", "s": "giây",
    "tr": "triệu", "k": "nghìn", "đ": "đồng", "vnđ": "đồng", "vnd": "đồng", "usd": "đô la", "$": "đô la",
    "¥": "tệ", "元": "tệ", "tỷ": "tỷ", "x": "lần",
}
_UNIT_RE = "|".join(sorted((re.escape(u) for u in UNIT_WORDS), key=len, reverse=True))


def spoken(text: str) -> str:
    """Câu tiếng Việt -> câu để máy đọc (số thành chữ). Không có chữ số thì trả nguyên."""
    if not text or not re.search(r"\d", text):
        return text
    t = text
    # giờ 7:30 / 7h30 -> "bảy giờ ba mươi"
    def clock(m):
        h, mi = int(m.group(1)), int(m.group(2))
        if h > 24 or mi > 59:
            return m.group(0)
        return f"{read_int(h)} giờ" + (f" {read_int(mi)}" if mi else "")
    t = re.sub(r"\b(\d{1,2})[:h](\d{2})\b", clock, t)
    # ngày 2/9/2024 -> "ngày hai tháng chín năm hai nghìn không trăm hai mươi tư" (phải có năm: "1/2" có thể là phân số)
    def date(m):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= d <= 31 and 1 <= mo <= 12):
            return m.group(0)
        return f"{read_int(d)} tháng {read_int(mo)} năm {read_int(y)}"
    t = re.sub(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", date, t)
    # phân số / tỉ lệ còn lại 1/2 -> "một phần hai"
    t = re.sub(r"\b(\d{1,3})/(\d{1,3})\b", lambda m: f"{read_int(int(m.group(1)))} phần {read_int(int(m.group(2)))}", t)
    # khoảng 3-5 -> "ba đến năm"
    t = re.sub(rf"(?<![\w.,])({NUM})\s*[-–]\s*({NUM})(?![\w.,])", lambda m: f"{_num(m.group(1))} đến {_num(m.group(2))}", t)
    # phần trăm
    # số âm: dấu trừ đứng đầu / sau khoảng trắng / dấu ngoặc (khoảng "3-5" đã đọc ở trên) — "-5 độ" -> "âm năm độ"
    t = re.sub(rf"(?:(?<=^)|(?<=[\s(]))[-−–]({NUM})(\s*%)?(?![\w])",
               lambda m: f"âm {_num(m.group(1))}" + (" phần trăm" if m.group(2) else ""), t)
    t = re.sub(rf"({NUM})\s*%", lambda m: f"{_num(m.group(1))} phần trăm", t)
    # "thứ 1 / thứ 4" -> "thứ nhất / thứ tư"
    t = re.sub(r"\b(thứ|hạng)\s+(\d+)\b", lambda m: f"{m.group(1)} " + (
        "nhất" if m.group(2) == "1" else "tư" if m.group(2) == "4" else read_int(int(m.group(2)))), t, flags=re.I)
    # số + đơn vị: 3,5kg -> "ba phẩy năm ki lô gam"; 50k -> "năm mươi nghìn"
    def unit(m):
        u = m.group(2).lower()
        word = UNIT_WORDS.get(u, u)
        return f"{_num(m.group(1))} {word}"
    t = re.sub(rf"({NUM})\s?({_UNIT_RE})(?![\w²])", unit, t, flags=re.I)
    # $5 -> "năm đô la"
    t = re.sub(rf"\$\s?({NUM})", lambda m: f"{_num(m.group(1))} đô la", t)
    # số còn lại
    t = re.sub(rf"(?<![\w]){NUM}(?![\w])", lambda m: _num(m.group(0)), t)
    t = re.sub(r"(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)", " ", t)   # "iPhone15" -> tách để chữ số kế tiếp được đọc
    t = re.sub(r"\d+", lambda m: _num(m.group(0)), t)
    return re.sub(r"\s{2,}", " ", t).strip()
