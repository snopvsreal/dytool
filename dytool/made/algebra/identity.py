"""HẰNG ĐẲNG THỨC ĐÁNG NHỚ (lớp 8) — sau bất phương trình trong docs/math-video-plan.md.

4 dạng, mỗi dạng sinh từng bước bằng Python (không AI), mọi bước kiểm lại bằng mathcheck (bằng đề trên mọi x):
  hdt_expand   Khai triển        (2x + 3)² -> (2x)² + 2·2x·3 + 3² -> 4x² + 12x + 9   (cả (A − B)², (A + B)(A − B), lập phương)
  hdt_fast     Tính nhanh        101² -> (100 + 1)² -> 100² + 2·100·1 + 1² -> 10000 + 200 + 1 -> 10201;  99·101
  hdt_factor   Phân tích nhân tử x² − 9 -> x² − 3² -> (x − 3)(x + 3);  x² + 6x + 9 -> (x + 3)²  (có đặt nhân tử chung)
  hdt_simplify Rút gọn biểu thức (x + 3)² − (x − 3)² -> … -> 12x
Bước "áp dụng hằng đẳng thức" có dòng công thức gợi ý (hint) dưới dòng chính. Bẫy: quên 2AB, (2x)² thành 2x², (A − B)²
thành A² − B², nhầm hằng đẳng thức, bỏ ngoặc quên đổi dấu.

Mã đề "H" + mức + dạng + bẫy + "-" + seed (vd HB1Q-204511). ĐỪNG đổi thứ tự rút số ngẫu nhiên (tăng GEN_VERSION).
`solve_text` = đề có sẵn (gõ biểu thức) -> nhận dạng rồi dùng cùng bộ dựng bước.
"""
from __future__ import annotations

import hashlib
import random
import re

import sympy as sp

from .. import mathcheck as mc
from . import linear as L
from . import speak as S

X = sp.Symbol("x")
KINDS = {
    "hdt_expand": "Khai triển hằng đẳng thức",
    "hdt_fast": "Tính nhanh bằng hằng đẳng thức",
    "hdt_factor": "Phân tích thành nhân tử",
    "hdt_simplify": "Rút gọn biểu thức",
}
PROMPT = {"hdt_expand": "Khai triển", "hdt_fast": "Tính nhanh", "hdt_factor": "Phân tích thành nhân tử",
          "hdt_simplify": "Rút gọn biểu thức"}
TRAPS = {
    "quen_2ab": "Quên 2AB",
    "he_so_binh_phuong": "(2x)² thành 2x²",
    "hieu_binh_phuong": "(A − B)² thành A² − B²",
    "quen_giua": "Quên hạng tử ở giữa",
    "nham_hdt": "Nhầm hằng đẳng thức",
    "quen_doi_dau_ngoac": "Bỏ ngoặc quên đổi dấu",
}
LEVEL_KINDS = {"mat_goc": ["hdt_expand", "hdt_fast", "hdt_factor"],
               "co_ban": ["hdt_expand", "hdt_fast", "hdt_factor", "hdt_simplify"],
               "kha": ["hdt_expand", "hdt_factor", "hdt_simplify"]}
GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"quen_2ab": "Q", "he_so_binh_phuong": "S", "hieu_binh_phuong": "H", "quen_giua": "G", "nham_hdt": "N",
             "quen_doi_dau_ngoac": "D", None: "0"}
TAGS = "#toan8 #hangdangthuc #hoctoan #meohoctoan"

FORM = {   # công thức gợi ý (KaTeX) + đọc
    "sq+": ("(A + B)^2 = A^2 + 2AB + B^2", "bình phương của một tổng"),
    "sq-": ("(A - B)^2 = A^2 - 2AB + B^2", "bình phương của một hiệu"),
    "diff": ("A^2 - B^2 = (A - B)(A + B)", "hiệu hai bình phương"),
    "cube+": ("(A + B)^3 = A^3 + 3A^2B + 3AB^2 + B^3", "lập phương của một tổng"),
    "cube-": ("(A - B)^3 = A^3 - 3A^2B + 3AB^2 - B^3", "lập phương của một hiệu"),
}
HOOK = {
    "quen_2ab": ["Rất nhiều học sinh làm sai bài này vì quên đúng một thứ. Bạn thì sao?",
                 "Bài này nhìn dễ, nhưng rất nhiều bạn quên mất một hạng tử ở giữa."],
    "he_so_binh_phuong": ["Có một lỗi nhỏ xíu khiến cả bài sai, bạn có mắc không?"],
    "hieu_binh_phuong": ["Bình phương của một hiệu, nhiều bạn viết sai ngay dòng đầu."],
    "quen_giua": ["Lập phương của một tổng, nhiều bạn chỉ nhớ hai đầu mà quên khúc giữa."],
    "nham_hdt": ["Phân tích thành nhân tử: bạn có chọn đúng hằng đẳng thức không?"],
    "quen_doi_dau_ngoac": ["Rút gọn biểu thức này, chỉ một dấu trừ thôi mà nhiều bạn sai cả bài."],
}
OUTRO = {
    "quen_2ab": "Nhớ: bình phương một tổng luôn có hạng tử hai A B ở giữa. Lưu lại và theo dõi kênh nhé!",
    "he_so_binh_phuong": "Bình phương cả hệ số nữa nhé. Lưu lại để ôn và theo dõi kênh!",
    "hieu_binh_phuong": "A trừ B tất cả bình phương có ba hạng tử, đừng quên hai A B. Theo dõi kênh nhé!",
    "quen_giua": "Lập phương có đủ bốn hạng tử. Lưu lại để ôn và theo dõi kênh!",
    "nham_hdt": "Hiệu hai bình phương ra tích của tổng và hiệu. Lưu lại và theo dõi kênh nhé!",
    "quen_doi_dau_ngoac": "Trước ngoặc có dấu trừ thì đổi dấu mọi hạng tử trong ngoặc. Theo dõi kênh nhé!",
}


class GenError(L.GenError):
    pass


# ---------------------------------------------------------------- viết biểu thức

def poly(e, var=X) -> str:
    """Đa thức theo x, bậc giảm dần: 4*x^2 + 12*x + 9; hằng số -> '9'."""
    e = sp.expand(e)
    p = sp.Poly(e, var) if e.free_symbols else None
    if p is None:
        return _n(e)
    out = []
    for (k,), c in sorted(p.terms(), key=lambda t: -t[0][0]):
        c = sp.nsimplify(c)
        if c == 0:
            continue
        neg = c < 0
        a = abs(c)
        if k == 0:
            body = _n(a)
        else:
            v = var.name + (f"^{k}" if k > 1 else "")
            body = v if a == 1 else f"{_n(a)}*{v}"
        out.append(("-" if neg else "+", body))
    if not out:
        return "0"
    s = ("-" if out[0][0] == "-" else "") + out[0][1]
    for sg, b in out[1:]:
        s += f" {sg} {b}"
    return s


def _n(v) -> str:
    v = sp.nsimplify(v)
    if v.is_Integer:
        return str(int(v))
    return f"{v.p}/{v.q}"


def mono(a: int, var="x") -> str:
    """A = a·x: '2*x' / 'x'."""
    return var if a == 1 else f"{a}*{var}"


def A_sq(a: int, p: int = 2) -> str:
    return f"x^{p}" if a == 1 else f"({a}*x)^{p}"


def A_f(a: int) -> str:
    """A trong tích: 'x' hoặc '(2*x)' (mathtok vẽ 2·2x·3)."""
    return "x" if a == 1 else f"({a}*x)"


def say(m: str) -> str:
    return S.expr(m)


# ---------------------------------------------------------------- bộ dựng từng dạng

def _st(math, label="", say_="", **kw):
    d = {"math": math, "label": label, "say": say_}
    d.update({k: v for k, v in kw.items() if v})
    return d


def build_expand(a: int, b: int, form: str, trap: str | None) -> dict:
    """(ax ± b)², (ax + b)(ax − b), (ax ± b)³."""
    sg = "-" if form in ("sq-", "cube-") else "+"
    A, B = sp.Integer(a) * X, sp.Integer(b)
    if form in ("sq+", "sq-"):
        s0 = f"({mono(a)} {sg} {b})^2"
        e0 = (A + B) ** 2 if sg == "+" else (A - B) ** 2
        s1 = f"{A_sq(a)} {sg} 2*{A_f(a)}*{b} + {b}^2"
        wrong = {"quen_2ab": A ** 2 + B ** 2, "he_so_binh_phuong": a * X ** 2 + (2 if sg == "+" else -2) * A * B + B ** 2,
                 "hieu_binh_phuong": A ** 2 - B ** 2}
    elif form == "diff":
        s0 = f"({mono(a)} + {b})*({mono(a)} - {b})"
        e0 = (A + B) * (A - B)
        s1 = f"{A_sq(a)} - {b}^2"
        wrong = {"quen_2ab": None, "he_so_binh_phuong": a * X ** 2 - B ** 2, "nham_hdt": (A - B) ** 2}
    else:
        s0 = f"({mono(a)} {sg} {b})^3"
        e0 = (A + B) ** 3 if sg == "+" else (A - B) ** 3
        s1 = (f"{A_sq(a, 3)} {sg} 3*{A_sq(a)}*{b} + 3*{A_f(a)}*{b}^2 {sg} {b}^3")
        wrong = {"quen_giua": A ** 3 + (B ** 3 if sg == "+" else -B ** 3),
                 "he_so_binh_phuong": a * X ** 3 + (1 if sg == "+" else -1) * 3 * A ** 2 * B + 3 * A * B ** 2 +
                 (B ** 3 if sg == "+" else -B ** 3)}
    fin = poly(e0)
    if trap and wrong.get(trap) is None:
        trap = None
    hint, fname = FORM[form]
    if form == "diff":                                   # khai triển: viết công thức theo chiều tích -> hiệu
        hint = "(A + B)(A - B) = A^2 - B^2"
    steps = [_st(s0, "Đề bài", f"Khai triển: {say(s0)}."),
             _st(s1, "Áp dụng " + fname, f"Đây là {fname}, với A là {say(mono(a))}, B là {say(str(b))}: {say(s1)}.",
                 hint=hint)]
    if fin != s1.replace(" ", ""):
        steps.append(_st(fin, "Tính từng hạng tử", f"Tính từng hạng tử: {say(fin)}."))
    mis = (1, poly(wrong[trap])) if trap else None
    return _script("hdt_expand", s0, steps, fin, trap, mis, check=True)


def build_fast(n: int | tuple, trap: str | None) -> dict:
    """n: số cần bình phương (101, 99, 49…) hoặc (m, k) = m·k với m + k chẵn (99·101, 47·53)."""
    if isinstance(n, tuple):
        m, k = n
        c, d = (m + k) // 2, abs(k - m) // 2
        lo, hi = (m, k) if m < k else (k, m)
        s0 = f"{m}*{k}"
        s1 = f"({c} - {d})*({c} + {d})" if m < k else f"({c} + {d})*({c} - {d})"
        s2 = f"{c}^2 - {d}^2"
        s3 = f"{c * c} - {d * d}"
        fin = str(m * k)
        steps = [_st(s0, "Đề bài", f"Tính nhanh: {say(s0)}."),
                 _st(s1, f"Tách {lo} = {c} − {d}, {hi} = {c} + {d}", f"Để ý: {say(s1)}."),
                 _st(s2, "Áp dụng hiệu hai bình phương", f"Đây là hiệu hai bình phương: {say(s2)}.",
                     hint=FORM["diff"][0].replace("A^2 - B^2 = (A - B)(A + B)", "(A - B)(A + B) = A^2 - B^2")),
                 _st(s3, "Tính", f"Tính: {say(s3)}."),
                 _st(fin, "Kết quả", f"Vậy kết quả là {say(fin)}.")]
        if trap not in (None, "nham_hdt"):
            trap = "nham_hdt"
        mis = (2, f"{c}^2 + {d}^2") if trap else None
        return _script("hdt_fast", s0, steps, fin, trap, mis, check=False)
    c = round(n, -1) if abs(n - round(n, -1)) <= 3 else round(n, -2)
    d = n - c
    sg = "+" if d > 0 else "-"
    d = abs(d)
    s0 = f"{n}^2"
    s1 = f"({c} {sg} {d})^2"
    s2 = f"{c}^2 {sg} 2*{c}*{d} + {d}^2"
    s3 = f"{c * c} {sg} {2 * c * d} + {d * d}"
    fin = str(n * n)
    form = "sq+" if sg == "+" else "sq-"
    steps = [_st(s0, "Đề bài", f"Tính nhanh: {say(s0)}."),
             _st(s1, f"Tách {n} = {c} {'+' if sg == '+' else '−'} {d}", f"Mẹo: tách {say(str(n))} thành {say(f'{c} {sg} {d}')}: "
                 f"{say(s1)}."),
             _st(s2, "Áp dụng " + FORM[form][1], f"Áp dụng {FORM[form][1]}: {say(s2)}.", hint=FORM[form][0]),
             _st(s3, "Tính từng hạng tử", f"Tính từng hạng tử: {say(s3)}."),
             _st(fin, "Kết quả", f"Vậy kết quả là {say(fin)}.")]
    if trap not in (None, "quen_2ab", "hieu_binh_phuong") or (trap == "hieu_binh_phuong" and sg == "+"):
        trap = "quen_2ab"
    mis = (1, f"{c}^2 {'+' if trap == 'quen_2ab' else '-'} {d}^2") if trap else None
    return _script("hdt_fast", s0, steps, fin, trap, mis, check=False)


def build_factor(a: int, b: int, form: str, k: int, trap: str | None) -> dict:
    """k·(A² − B²) hoặc k·(A ± B)² với A = ax, B = b, k = nhân tử chung (1 = không có)."""
    A, B = sp.Integer(a) * X, sp.Integer(b)
    sg = "-" if form == "sq-" else "+"
    if form == "diff":
        inner, fac = A ** 2 - B ** 2, f"({mono(a)} - {b})*({mono(a)} + {b})"
        writ = f"{A_sq(a)} - {b}^2"
        wrong = {"nham_hdt": f"({mono(a)} - {b})^2"}
    else:
        inner = (A + B) ** 2 if sg == "+" else (A - B) ** 2
        fac = f"({mono(a)} {sg} {b})^2"
        writ = f"{A_sq(a)} {sg} 2*{A_f(a)}*{b} + {b}^2"
        wrong = {"nham_hdt": f"({mono(a)} + {b})*({mono(a)} - {b})"}
    s0 = poly(k * inner)
    steps = [_st(s0, "Đề bài", f"Phân tích thành nhân tử: {say(s0)}.")]
    pre = ""
    if k != 1:
        s_k = f"{k}*({poly(inner)})"
        steps.append(_st(s_k, f"Đặt nhân tử chung {k}", f"Trước hết đặt nhân tử chung {say(str(k))}: {say(s_k)}."))
        pre = f"{k}*"
        writ = f"{k}*({writ})"
    hint, fname = FORM[form]
    if form == "sq+":
        hint = "A^2 + 2AB + B^2 = (A + B)^2"
    elif form == "sq-":
        hint = "A^2 - 2AB + B^2 = (A - B)^2"
    steps.append(_st(writ, "Viết thành dạng " + fname, f"Viết lại cho thấy {fname}: {say(writ)}."))
    fin = pre + fac
    steps.append(_st(fin, "Áp dụng " + fname, f"Áp dụng hằng đẳng thức: {say(fin)}.", hint=hint))
    if trap and trap not in wrong:
        trap = "nham_hdt"
    mis = (len(steps) - 2, pre + wrong[trap]) if trap else None
    return _script("hdt_factor", s0, steps, fin, trap, mis, check=True)


SIMPLIFY = {   # (đề theo a, b) — mỗi mẫu: chuỗi các số hạng (dấu, biểu thức con)
    "t1": lambda a, b: [(1, f"(x + {a})^2"), (-1, f"(x - {a})^2")],
    "t2": lambda a, b: [(1, f"(x + {a})^2"), (1, f"(x - {a})^2")],
    "t3": lambda a, b: [(1, f"(x + {a})*(x - {a})"), (-1, f"(x - {b})^2")],
    "t4": lambda a, b: [(1, f"(x + {a})^2"), (-1, f"x*(x + {2 * a})")],
    "t5": lambda a, b: [(1, f"(2*x + {a})^2"), (-1, f"4*x*(x + {a})")],
}


def _join(parts) -> str:
    s = ""
    for i, (sg, t) in enumerate(parts):
        if i == 0:
            s = ("-" if sg < 0 else "") + t
        else:
            s += (" - " if sg < 0 else " + ") + t
    return s


def build_simplify(parts: list, trap: str | None) -> dict:
    s0 = _join(parts)
    e0 = sum(sg * mc.expr(t) for sg, t in parts)
    exp = []
    forms = []
    for sg, t in parts:
        pe = poly(mc.expr(t))
        if sg > 0 and pe.startswith("-"):
            exp.append((-1, pe[1:]))
        elif sg > 0:
            exp.append((1, pe))
        else:
            exp.append((-1, f"({pe})" if len(sp.Add.make_args(sp.expand(mc.expr(t)))) > 1 else pe))
        f = _form_of(t)
        if f:
            forms.append(f)
    s1 = _join(exp)
    flat = []
    for sg, t in parts:
        for term in _ordered_terms(mc.expr(t)):
            flat.append(sg * term)
    s2 = _join_terms(flat)
    fin = poly(e0)
    steps = [_st(s0, "Đề bài", f"Rút gọn biểu thức: {say(s0)}."),
             _st(s1, "Khai triển từng phần", f"Khai triển từng phần: {say(s1)}.",
                 hint=FORM[forms[0]][0] if forms else None)]
    if s2.replace(" ", "") != s1.replace(" ", ""):
        steps.append(_st(s2, "Bỏ ngoặc — đổi dấu", f"Bỏ ngoặc, trước ngoặc có dấu trừ thì đổi dấu: {say(s2)}."))
    const = not sp.sympify(e0).free_symbols
    steps.append(_st(fin, "Thu gọn", f"Thu gọn: {say(fin)}." + (" Kết quả không phụ thuộc vào x!" if const else "")))
    mis = None
    if trap == "quen_doi_dau_ngoac" and any(sg < 0 for sg, _ in parts):
        bad = []
        for sg, t in parts:
            for n_, term in enumerate(_ordered_terms(mc.expr(t))):
                bad.append(term * (sg if n_ == 0 else 1))
        wrong = _join_terms(bad)
        if not mc.same_expr(mc.expr(wrong), e0):
            mis = (1, wrong)
    if not mis:
        trap = None
    return _script("hdt_simplify", s0, steps, fin, trap, mis, check=True)


def _ordered_terms(e) -> list:
    """Số hạng của đa thức đã khai triển, bậc giảm dần."""
    e = sp.expand(e)
    if not e.free_symbols:
        return [e]
    p = sp.Poly(e, X)
    return [sp.nsimplify(c) * X ** k for (k,), c in sorted(p.terms(), key=lambda t: -t[0][0]) if c != 0]


def _join_terms(terms) -> str:
    """Giữ nguyên thứ tự (không gộp): [x^2, 6x, 9, -x^2, …] -> 'x^2 + 6*x + 9 - x^2 …'."""
    out = []
    for t in terms:
        c, k = _ck(t)
        if c == 0:
            continue
        v = "x" + (f"^{k}" if k > 1 else "")
        body = (v if abs(c) == 1 else f"{_n(abs(c))}*{v}") if k else _n(abs(c))
        out.append(("-" if c < 0 else "+", body))
    if not out:
        return "0"
    s = ("-" if out[0][0] == "-" else "") + out[0][1]
    for sg, b in out[1:]:
        s += f" {sg} {b}"
    return s


def _ck(u):
    u = sp.expand(u)
    if not u.free_symbols:
        return sp.nsimplify(u), 0
    p = sp.Poly(u, X)
    (k,), c = p.terms()[0]
    return sp.nsimplify(c), k


def _form_of(t: str) -> str | None:
    t = t.replace(" ", "")
    if t.endswith(")^2"):
        return "sq-" if "-" in t else "sq+"
    if t.endswith(")^3"):
        return "cube-" if "-" in t else "cube+"
    if ")*(" in t and "+" in t and "-" in t:
        return "diff"
    return None


# ---------------------------------------------------------------- kịch bản chung

def _script(kind: str, s0: str, steps: list, fin: str, trap: str | None, mis, check: bool, text: str = "") -> dict:
    out = []
    for i, st in enumerate(steps):
        d = dict(st, id=f"s{i}")
        out.append(d)
        if mis and mis[0] == i:
            mm = mis[1]
            m = {"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap], "stamp": "SAI",
                 "say": f"Khoan! Nhiều bạn làm thế này: {say(mm)}. {_why(trap)} — sai rồi!"}
            out.append(m)
    chk = {}
    if check:
        e0, ef = mc.expr(s0), mc.expr(fin)
        v = next((v for v in (1, 2, -1, 3) if not mc.expr(s0).subs(X, v).has(sp.zoo, sp.nan)), 1)
        val = sp.nsimplify(e0.subs(X, v))
        chk = {"substitute": {"x": str(v)},
               "say": f"Thử lại: thay x bằng {S.num(str(v))}, đề bằng {S.num(_n(val))}, kết quả cũng bằng "
                      f"{S.num(_n(val))}. Chuẩn!"}
        assert mc.same_expr(e0, ef)
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or [f"{PROMPT[kind]} trong mười giây, bạn làm được không?",
                               "Dùng hằng đẳng thức, bài này chỉ cần vài dòng. Thử nhé!"]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    pretty = s0.replace("*", "·").replace("^2", "²").replace("^3", "³")
    pretty = re.sub(r"(\d)·x", r"\1x", pretty).replace(")·(", ")(")
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "identity", "kind": kind, "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": fin, "why_nice": "hằng đẳng thức"},
        "problem": {"prompt": PROMPT[kind], "math": s0, "unknowns": ["x"] if mc.expr(s0).free_symbols else []},
        "answer": {"kind": "expression", "math": fin},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Thuộc hằng đẳng thức là tính nhanh như máy. Lưu lại và theo dõi kênh nhé!")},
        "caption": f"{PROMPT[kind]} {pretty} — bạn làm được không? {TAGS}",
    }


def _why(trap: str) -> str:
    return {"quen_2ab": "Quên mất hai A B ở giữa", "he_so_binh_phuong": "Quên bình phương cả hệ số",
            "hieu_binh_phuong": "A trừ B tất cả bình phương không phải A bình phương trừ B bình phương",
            "quen_giua": "Quên hai hạng tử ở giữa", "nham_hdt": "Nhầm hằng đẳng thức",
            "quen_doi_dau_ngoac": "Trước ngoặc có dấu trừ mà quên đổi dấu"}.get(trap, "Sai")


# ---------------------------------------------------------------- sinh đề theo chủ đề (Mode B)

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r = random.Random(f"hdt:{seed}")
    kind = kind if kind in KINDS else r.choice(LEVEL_KINDS[level])
    hard = level == "kha"
    easy = level == "mat_goc"
    if kind == "hdt_expand":
        form = r.choice(["sq+", "sq-", "diff"] + (["cube+", "cube-"] if hard else []))
        a = 1 if easy else r.choice([1, 2, 3] if not hard else [2, 3, 4])
        b = r.randint(1, 5 if form.startswith("cube") else 9)
        cand = {"sq+": ["quen_2ab", "he_so_binh_phuong"], "sq-": ["hieu_binh_phuong", "quen_2ab", "he_so_binh_phuong"],
                "diff": ["nham_hdt", "he_so_binh_phuong"], "cube+": ["quen_giua"], "cube-": ["quen_giua"]}[form]
        if a == 1:
            cand = [c for c in cand if c != "he_so_binh_phuong"]
        trap = _pick_trap(r, trap, cand, mistake)
        sc = build_expand(a, b, form, trap)
    elif kind == "hdt_fast":
        if r.random() < 0.5:
            base = r.choice([100, 100, 50, 1000] if not easy else [100, 10 * r.randint(2, 9)])
            d = r.choice([1, 2, 3]) * r.choice([1, -1])
            n = base + d
            trap = _pick_trap(r, trap, ["quen_2ab"] + (["hieu_binh_phuong"] if d < 0 else []), mistake)
            sc = build_fast(n, trap)
        else:
            c = r.choice([100, 50, 40, 60, 30, 20, 1000] if not easy else [100, 50, 20])
            d = r.randint(1, 3 if c >= 100 else 4)
            trap = _pick_trap(r, trap, ["nham_hdt"], mistake)
            sc = build_fast((c - d, c + d) if r.random() < 0.6 else (c + d, c - d), trap)
    elif kind == "hdt_factor":
        form = r.choice(["diff", "diff", "sq+", "sq-"])
        a = 1 if easy else r.choice([1, 2, 3])
        b = r.randint(1, 9)
        if sp.gcd(a, b) != 1:                      # 4x² + 8x + 4 = 4(x + 1)²: tránh, b lẻ với a
            b = next(v for v in range(b, b + 9) if sp.gcd(a, v) == 1)
        k = r.choice([2, 3, 5]) if hard and r.random() < 0.6 else 1
        trap = _pick_trap(r, trap, ["nham_hdt"], mistake)
        sc = build_factor(a, b, form, k, trap)
    else:
        key = r.choice(["t1", "t2", "t3", "t4"] + (["t5"] if hard else []))
        a, b = r.randint(1, 6), r.randint(1, 6)
        while b == a:
            b = r.randint(1, 6)
        trap = _pick_trap(r, trap, ["quen_doi_dau_ngoac"], mistake)
        sc = build_simplify(SIMPLIFY[key](a, b), trap)
    meta = sc["source_meta"]
    meta.update(kind=kind, level=level, generator="template", seed=seed,
                code=code(level, kind, meta.get("focus_mistake"), seed), gen_version=GEN_VERSION,
                tags=[KINDS[kind]] + ([TRAPS[meta["focus_mistake"]]] if meta.get("focus_mistake") else []))
    meta.pop("input", None)
    sc["mode"] = "topic"
    return sc


def _pick_trap(r, trap, cand, mistake):
    pick = r.choice(cand)                      # luôn rút để thứ tự số ngẫu nhiên không đổi theo lựa chọn bẫy
    if not mistake:
        return None
    return trap if trap in cand else pick


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"H{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"H([MBK])(\d)([A-Z0])-(\d{1,12})", t)
    if not m:
        return None
    lv = {v: k for k, v in L.LEVEL_CODE.items()}.get(m.group(1))
    kd = {v: k for k, v in KIND_CODE.items()}.get(m.group(2))
    tr_map = {v: k for k, v in TRAP_CODE.items()}
    if not lv or not kd or m.group(3) not in tr_map:
        return None
    tr = tr_map[m.group(3)]
    return {"level": lv, "kind": kd, "trap": tr, "mistake": tr is not None, "seed": int(m.group(4))}


def from_code(text: str) -> dict:
    c = parse_code(text)
    if c is None:
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd HB1Q-204511)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])


# ---------------------------------------------------------------- đề có sẵn (Mode A)

class SolveError(ValueError):
    pass


def _lin(s: str):
    """'2*x + 3' -> (2, 3); không phải bậc nhất hệ số nguyên -> None."""
    try:
        e = sp.expand(mc.expr(s))
    except mc.MathError:
        return None
    if e.free_symbols - {X}:
        return None
    p = sp.Poly(e, X) if e.free_symbols else None
    if p is None or p.degree() != 1:
        return None
    a, b = p.coeff_monomial(X), p.coeff_monomial(1)
    if not (a.is_Integer and b.is_Integer) or a <= 0 or b == 0:
        return None
    return int(a), int(b)


def solve_text(s: str, trap: str | None = None, mistake: bool = True) -> dict:
    """Biểu thức đã chuẩn hoá (solve.normalize(allow_expr=True), luỹ thừa '^') -> kịch bản hằng đẳng thức."""
    from . import solve as SV
    s = s.replace("**", "^").replace(" ", "")
    try:
        e = mc.expr(s)
    except mc.MathError as err:
        raise SV.SolveError(str(err)) from None
    syms = e.free_symbols
    if syms - {X}:
        raise SV.SolveError("Hằng đẳng thức hiện dùng ẩn x — đổi chữ cái của ẩn thành x")
    tr = trap if mistake else None

    def fix(sc):
        sc["source_meta"]["input"] = {"kind": "problem", "text": s[:300]}
        sc["mode"] = "problem"
        if not mistake:
            for scn in sc["scenes"]:
                scn["steps"] = [x for x in scn["steps"] if x.get("kind") != "mistake"]
            sc["source_meta"]["focus_mistake"] = None
        return sc
    if not syms:                                                    # tính nhanh
        m = re.fullmatch(r"\(?(\d+)\)?\^2", s)
        if m and 11 <= int(m.group(1)) <= 100000:
            n = int(m.group(1))
            c = round(n, -1) if abs(n - round(n, -1)) <= 3 else round(n, -2)
            if 0 < abs(n - c) <= 9:
                return fix(build_fast(n, tr or "quen_2ab"))
        m = re.fullmatch(r"(\d+)\*(\d+)", s)
        if m:
            a_, b_ = int(m.group(1)), int(m.group(2))
            if (a_ + b_) % 2 == 0 and a_ != b_ and ((a_ + b_) // 2) % 10 == 0 and abs(a_ - b_) <= 20:
                return fix(build_fast((a_, b_), tr or "nham_hdt"))
        raise SV.SolveError("Chưa tính nhanh được dạng này — dạng làm được: 101², 99², 99·101, 47·53…")
    m = re.fullmatch(r"\((.+)\)\^([23])", s)
    if m and _lin(m.group(1)):
        a, b = _lin(m.group(1))
        form = ("sq" if m.group(2) == "2" else "cube") + ("+" if b > 0 else "-")
        cand = {"sq+": "quen_2ab", "sq-": "hieu_binh_phuong", "cube+": "quen_giua", "cube-": "quen_giua"}[form]
        return fix(build_expand(a, abs(b), form, tr if tr in TRAPS else cand))
    m = re.fullmatch(r"\((.+)\)\*\((.+)\)", s)
    if m and _lin(m.group(1)) and _lin(m.group(2)):
        (a1, b1), (a2, b2) = _lin(m.group(1)), _lin(m.group(2))
        if a1 == a2 and b1 == -b2:
            sc = build_expand(a1, abs(b1), "diff", tr if tr in TRAPS else "nham_hdt")
            if b1 < 0:                                              # (x − 3)(x + 3): giữ đúng thứ tự đề
                sc = _reorder_diff(sc, s)
            return fix(sc)
    if "(" not in s:                                                # đa thức -> phân tích nhân tử
        p = sp.Poly(e, X)
        if p.degree() == 2:
            k = sp.gcd_list([int(c) for c in p.all_coeffs()])
            q = sp.expand(e / k)
            c2, c1, c0 = (int(v) for v in sp.Poly(q, X).all_coeffs())
            a = sp.sqrt(c2)
            if a.is_Integer and c2 > 0:
                a = int(a)
                if c1 == 0 and c0 < 0 and sp.sqrt(-c0).is_Integer:
                    return fix(build_factor(a, int(sp.sqrt(-c0)), "diff", int(k), tr or "nham_hdt"))
                if c0 > 0 and sp.sqrt(c0).is_Integer and abs(c1) == 2 * a * int(sp.sqrt(c0)):
                    return fix(build_factor(a, int(sp.sqrt(c0)), "sq+" if c1 > 0 else "sq-", int(k), tr or "nham_hdt"))
        raise SV.SolveError("Đa thức này không phân tích được bằng hằng đẳng thức (dạng làm được: x² − 9, x² + 6x + 9, "
                            "2x² − 18…)")
    from .. import mathtok as mt
    parts = [(sg, b) for sg, b in mt._split_terms(s)]
    if len(parts) < 2:
        raise SV.SolveError("Chưa làm được dạng này — thử (2x + 3)², x² − 9, (x + 3)² − (x − 3)²…")
    return fix(build_simplify(parts, tr if tr == "quen_doi_dau_ngoac" else ("quen_doi_dau_ngoac" if tr else None)))


def _reorder_diff(sc: dict, s: str) -> dict:
    """Đề viết (ax − b)(ax + b): đổi chuỗi đề / bước đầu cho đúng thứ tự người dùng gõ."""
    st = sc["scenes"][0]["steps"]
    st[0]["math"] = s.replace("*", "*")
    st[0]["say"] = f"Khai triển: {say(s)}."
    sc["problem"]["math"] = s
    return sc
