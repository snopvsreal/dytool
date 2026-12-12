"""Đọc biểu thức thành lời tiếng Việt cho giọng đọc: "5*x - 3 = 2*x + 9" -> "năm x trừ ba bằng hai x cộng chín".

Viết số bằng CHỮ (không để giọng đọc tự đoán "5x" / "-3"), phân số "sáu phần bảy", ngoặc "mở ngoặc … đóng ngoặc".
Dùng chung bộ tách số hạng của mathtok (đúng thứ tự viết)."""
from __future__ import annotations

import re

from ...vi_numbers import read_int
from .. import mathcheck as mc
from .. import mathtok as mt

REL = {"=": "bằng", "<": "nhỏ hơn", ">": "lớn hơn", "<=": "nhỏ hơn hoặc bằng", ">=": "lớn hơn hoặc bằng"}
VAR = {"x": "x", "y": "y", "t": "t"}


def num(s) -> str:
    """'12' -> 'mười hai'; '6/7' -> 'sáu phần bảy'; '-3' -> 'âm ba'."""
    s = str(s).strip().replace(" ", "")
    if s.startswith("-"):
        return "âm " + num(s[1:])
    if s.startswith("(") and s.endswith(")"):
        return num(s[1:-1])
    if "/" in s:
        a, b = s.split("/", 1)
        return f"{num(a)} phần {num(b)}"
    if re.fullmatch(r"\d+", s):
        return read_int(int(s))
    return s


POW = {"2": "bình phương", "3": "lập phương"}


def _pow(p: str) -> str:
    return POW.get(p) or f"mũ {num(p)}"


def _atom(f: str) -> str:
    m = re.fullmatch(r"([a-zA-Z]|\d+)\^(\d+)", f)
    if m:
        return f"{_atom(m.group(1))} {_pow(m.group(2))}"
    m = re.fullmatch(r"(\d+)\*?([a-zA-Z])(?:\^(\d+))?", f)
    if m:
        return f"{num(m.group(1))} {VAR.get(m.group(2), m.group(2))}" + (f" {_pow(m.group(3))}" if m.group(3) else "")
    if re.fullmatch(r"\d+", f):
        return num(f)
    if re.fullmatch(r"[a-zA-Z]", f):
        return VAR.get(f, f)
    return ""


def _factors(facs: list[str]) -> str:
    out = []
    for n, f in enumerate(facs):
        g = mt._group_pow(f)
        if g:
            inner, pw = g
            terms = mt._split_terms(inner)
            if len(terms) == 1 and terms[0][0] > 0 and not pw and len(facs) > 1:
                w = _body(terms[0][1])                        # 2·2x·3: đơn thức đọc không ngoặc
            else:
                w = f"mở ngoặc {side(inner)} đóng ngoặc" + (f" {_pow(pw)}" if pw else "")
        else:
            w = _atom(f) or _body(f)
        if n > 0 and (f[:1].isdigit() or (g and g[0][:1].isdigit() and not g[1])):
            out.append("nhân")
        out.append(w)
    return " ".join(out)


def _body(body: str) -> str:
    body = body.replace("**", "^")
    g = mt._outer_group(body)
    if g is None:
        facs = mt._factor_parts(body)
        if facs:
            return _factors(facs)
        a = _atom(body)
        if a:
            return a
    if g is not None:
        coef, inner = g
        inner_s = side(inner)
        return (f"{num(coef)} nhân " if coef else "") + f"mở ngoặc {inner_s} đóng ngoặc"
    m = re.fullmatch(r"(\d+)\*?([a-zA-Z])", body)
    if m:
        return f"{num(m.group(1))} {VAR.get(m.group(2), m.group(2))}"
    m = re.fullmatch(r"([a-zA-Z])/(\d+)", body)
    if m:
        return f"{VAR.get(m.group(1), m.group(1))} phần {num(m.group(2))}"
    m = re.fullmatch(r"(\d+)\*?([a-zA-Z])/(\d+)", body)
    if m:
        return f"{num(m.group(1))} {m.group(2)} phần {num(m.group(3))}"
    m = re.fullmatch(r"\(?(\d+)/(\d+)\)?", body)
    if m:
        return f"{num(m.group(1))} phần {num(m.group(2))}"
    if re.fullmatch(r"\d+", body):
        return num(body)
    if re.fullmatch(r"[a-zA-Z]", body):
        return VAR.get(body, body)
    # còn lại: đọc từng phần
    out = re.sub(r"\d+", lambda m: " " + num(m.group()) + " ", body)
    out = out.replace("*", " nhân ").replace("/", " phần ").replace("(", " mở ngoặc ").replace(")", " đóng ngoặc ")
    out = re.sub(r"\^\s*(\S+)", lambda m: " " + _pow_word(m.group(1)) + " ", out)
    return re.sub(r"\s+", " ", out).strip()


def _pow_word(w: str) -> str:
    return {"hai": "bình phương", "ba": "lập phương"}.get(w, "mũ " + w)


def side(s: str) -> str:
    out = []
    for i, (sg, body) in enumerate(mt._split_terms(s)):
        b = _body(body)
        if i == 0:
            neg = "trừ " if b.startswith("mở ngoặc") else "âm "     # "trừ mở ngoặc …", "âm ba", "âm x"
            out.append((neg if sg < 0 else "") + b)
        else:
            out.append(("cộng " if sg > 0 else "trừ ") + b)
    return " ".join(out)


def expr(math: str) -> str:
    l, r, rr = mc.split_rel(math)
    if r is None:
        ln = mt.parse_line(l)
        if ln.frac:                                       # phân thức: "<tử> trên <mẫu>"
            ls = l.replace(" ", "")
            i = mt._top_slash(ls)
            return f"{side(mt._unwrap(ls[:i]))} trên {side(mt._unwrap(ls[i + 1:]))}"
        return side(l)
    return f"{side(l)} {REL[r]} {side(rr)}"


def term(sign: int, body: str) -> str:
    """1 số hạng có dấu: (−1, '3') -> 'trừ ba'; (1, '2*x') -> 'cộng hai x'."""
    return ("trừ " if sign < 0 else "cộng ") + _body(body)
