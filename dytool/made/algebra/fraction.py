"""RÚT GỌN PHÂN THỨC (lớp 8) — chuyên đề cuối của kế hoạch (docs/math-video-plan.md).

Đề N/D (đa thức theo x) -> bước:
  s0  (x² − 9)/(x² + 3x)                         đề
  s1  ((x − 3)(x + 3))/(x(x + 3))   + ĐKXĐ       phân tích tử và mẫu thành nhân tử (dòng ghi chú x ≠ 0, x ≠ −3 đứng
                                                yên tới hết video; dòng công thức gợi ý nếu dùng hằng đẳng thức)
  s2  (x − 3)/x                                  chia tử và mẫu cho nhân tử chung (mảnh nhân tử chung bị gạch chéo)
Bẫy: gạch số hạng thay vì nhân tử (x² ở tử và mẫu), rút gọn tiếp sai ("gạch x" ở (x − 3)/x ra −3), quên dấu khi đổi
dấu (3 − x = −(x − 3)). Mọi bước Python tính bằng sympy (factor_list / cancel), kiểm lại bằng mathcheck.

Mã đề "R" + mức + dạng + bẫy + "-" + seed (vd RB1G-310577). ĐỪNG đổi thứ tự rút số ngẫu nhiên (tăng GEN_VERSION).
"""
from __future__ import annotations

import hashlib
import random
import re

import sympy as sp

from .. import mathcheck as mc
from . import linear as L
from . import speak as S
from .identity import X, poly, _n

KINDS = {
    "pt_diff": "Rút gọn (x² − a²)/(x² + ax)",
    "pt_square": "Rút gọn (x² + 2ax + a²)/(x² − a²)",
    "pt_common": "Rút gọn (kx² + kax)/(x² − a²)",
    "pt_opposite": "Rút gọn (a − x)/(x² − a²)",
}
TRAPS = {
    "gach_so_hang": "Gạch số hạng thay vì nhân tử",
    "gach_x": "Rút gọn tiếp sai (gạch x)",
    "doi_dau": "Đổi dấu quên dấu trừ",
}
LEVEL_KINDS = {"mat_goc": ["pt_diff", "pt_square"], "co_ban": ["pt_diff", "pt_square", "pt_common", "pt_opposite"],
               "kha": ["pt_square", "pt_common", "pt_opposite"]}
GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"gach_so_hang": "G", "gach_x": "X", "doi_dau": "D", None: "0"}
TAGS = "#toan8 #phanthuc #hoctoan #meohoctoan"
PROMPT = "Rút gọn phân thức"
HOOK = {
    "gach_so_hang": ["Phân thức này mười bạn thì bảy bạn gạch sai. Bạn có gạch đúng không?",
                     "Gạch cái gì mới đúng? Rất nhiều bạn rút gọn sai ngay bước đầu."],
    "gach_x": ["Rút gọn xong rồi, nhưng nhiều bạn còn gạch thêm một lần nữa — và sai."],
    "doi_dau": ["Tử và mẫu nhìn gần giống nhau, chỉ khác một dấu trừ. Bạn có rút gọn đúng không?"],
}
OUTRO = {
    "gach_so_hang": "Nhớ: chỉ rút gọn NHÂN TỬ chung, không gạch số hạng. Lưu lại và theo dõi kênh nhé!",
    "gach_x": "Muốn rút gọn thì tử và mẫu phải là tích. Lưu lại để ôn và theo dõi kênh!",
    "doi_dau": "A trừ B bằng trừ của B trừ A, nhớ giữ dấu trừ nhé. Theo dõi kênh để luyện thêm!",
}


class GenError(L.GenError):
    pass


def is_fraction(s: str) -> bool:
    from .. import mathtok as mt
    s = s.replace(" ", "")
    i = mt._top_slash(s)
    return i > 0 and len(mt._split_terms(s)) == 1 and bool(re.search(r"[a-zA-Z]", s))


def _split(s: str):
    from .. import mathtok as mt
    s = s.replace(" ", "")
    i = mt._top_slash(s)
    return mt._unwrap(s[:i]), mt._unwrap(s[i + 1:])


def _fac_str(e) -> tuple[str, list]:
    """Đa thức -> chuỗi tích nhân tử 'x*(x + 3)' / '-(x - 3)' / '3*x*(x + 2)' + danh sách (nhân tử, bậc)."""
    c, fl = sp.factor_list(sp.expand(e), X)
    items = []
    for f, m in fl:
        lc = sp.Poly(f, X).LC()
        if lc < 0:                                   # nhân tử viết với hệ số đầu dương
            f, c = sp.expand(-f), c * (-1) ** m
        items.append((sp.expand(f), m))
    items.sort(key=lambda fm: (sp.Poly(fm[0], X).degree() != 1 or fm[0] != X, fm[0].subs(X, 0)))
    parts = []
    for f, m in items:
        fs = poly(f)
        body = fs if f == X else f"({fs})"
        parts.append(body + (f"^{m}" if m > 1 else ""))
    c = sp.nsimplify(c)
    if not parts:
        return _n(c), items
    head = "" if c == 1 else ("-" if c == -1 else f"{_n(c)}*")
    if head == "-" and len(parts) == 1 and not parts[0].startswith("("):
        return "-" + parts[0], items
    if head == "-" and len(parts) > 1:
        return "-" + "*".join(parts), items
    return head + "*".join(parts), items


def _side(e) -> str:
    """Tử / mẫu sau rút gọn: 1 nhân tử bậc 1 -> viết thường (x + 3, không ngoặc); tích -> chuỗi nhân tử."""
    e = sp.expand(e)
    if not e.free_symbols:
        return _n(e)
    fac, items = _fac_str(e)
    if len(items) == 1 and items[0][1] == 1 and not fac.startswith(("-", "(")) is False and "*" not in fac:
        return poly(e)
    return fac


def _fac_side(e) -> str:
    """Tử / mẫu ở bước phân tích: tích nhân tử; chỉ 1 nhân tử bậc 1 thì không ngoặc."""
    fac, items = _fac_str(e)
    if "*" not in fac and fac.startswith("(") and fac.endswith(")") and fac.count("(") == 1:
        return fac[1:-1]
    return fac


def _num_text(N) -> str:
    """a − x viết đúng thứ tự (không thành −x + a)."""
    p = sp.Poly(sp.expand(N), X)
    if p.degree() == 1 and p.LC() < 0 and p.coeff_monomial(1) > 0:
        a, c = -p.LC(), p.coeff_monomial(1)
        return f"{_n(c)} - " + ("x" if a == 1 else f"{_n(a)}*x")
    return poly(N)


def _frac(n: str, d: str) -> str:
    return f"({n})/({d})"


def _hint(N, D) -> str | None:
    for e in (N, D):
        e = sp.expand(e)
        p = sp.Poly(e, X)
        k = sp.gcd_list(p.all_coeffs())
        q = sp.Poly(sp.expand(e / k), X)
        if q.degree() == 2:
            c2, c1, c0 = q.all_coeffs()
            if c1 == 0 and c0 < 0 and sp.sqrt(c2).is_Rational and sp.sqrt(-c0).is_Rational:
                return "A^2 - B^2 = (A - B)(A + B)"
            if c0 > 0 and c1 != 0 and sp.sqrt(c2).is_Rational and sp.sqrt(c0).is_Rational and \
                    abs(c1) == 2 * sp.sqrt(c2) * sp.sqrt(c0):
                return "A^2 + 2AB + B^2 = (A + B)^2" if c1 > 0 else "A^2 - 2AB + B^2 = (A - B)^2"
    return None


def _cond(D) -> tuple[str, str, list]:
    roots = sorted({sp.nsimplify(r) for r in sp.solve(sp.Eq(D, 0), X) if r.is_real})
    tex = r",\ ".join(f"x \\ne {sp.latex(r)}" for r in roots)
    words = " và ".join(f"x khác {S.num(_n(r))}" for r in roots)
    return tex, words, roots


def build(N, D, trap: str | None, text: str = "", s0: str | None = None) -> dict:
    """N, D: biểu thức sympy theo x (tử, mẫu). Phải có nhân tử chung bậc ≥ 1."""
    N, D = sp.expand(N), sp.expand(D)
    common = sp.gcd(N, D)
    if sp.Poly(common, X).degree() < 1:
        raise GenError("Phân thức này không có nhân tử chung — đã tối giản")
    s0 = s0 or _frac(_num_text(N), poly(D))
    nf, nitems = _fac_str(N)
    df, ditems = _fac_str(D)
    s1 = _frac(_fac_side(N), _fac_side(D))
    r = sp.cancel(N / D)
    rn, rd = sp.fraction(sp.together(r))
    rn, rd = sp.expand(rn), sp.expand(rd)
    if sp.Poly(rd, X).LC() < 0 if rd.free_symbols else rd < 0:
        rn, rd = -rn, -rd
    if rd == 1:
        fin = poly(rn)
    else:
        fin = _frac(_fac_side(rn) if rn.free_symbols else _n(rn), _fac_side(rd) if rd.free_symbols else _n(rd))
    # nhân tử chung để gạch: các nhân tử (không kể hằng số) có ở cả tử và mẫu
    dset = {f for f, _m in ditems}
    common_f = [poly(f) for f, _m in nitems if f in dset]
    tex, words, roots = _cond(D)
    hint = _hint(N, D)
    steps = [{"math": s0, "label": "Đề bài", "say": f"{PROMPT}: {say(s0)}."},
             {"math": s1, "label": "Phân tích tử và mẫu thành nhân tử",
              "say": f"Phân tích tử và mẫu thành nhân tử: {say(s1)}. Điều kiện: {words}.",
              "note": tex, **({"hint": hint} if hint else {})},
             {"math": fin, "label": "Chia tử và mẫu cho nhân tử chung",
              "say": f"Chia cả tử và mẫu cho nhân tử chung {say(common_f[0]) if common_f else ''}: {say(fin)}.",
              "cancel": common_f or [poly(common)]}]
    if _neg_opposite(N):
        steps[1]["label"] = "Đổi dấu, phân tích nhân tử"
    mis = None
    if trap == "gach_so_hang":
        w = _cross_terms(N, D)
        if w:
            mis = (0, w, "")
    elif trap == "gach_x":
        a_, b_ = _drop_x(rn), _drop_x(rd)
        if a_ is not None and b_ is not None and b_ != 0:
            mm = poly(a_) if b_ == 1 else _frac(_side(a_), _side(b_))
            if not mc.same_expr(mc.expr(mm), r):
                mis = (2, mm, "")
    elif trap == "doi_dau" and _neg_opposite(N):
        mm = _frac(_n(-rn) if not rn.free_symbols else poly(-rn), _fac_side(rd))
        mis = (1, mm, "")
    if not mis:
        trap = None
    return _script(s0, steps, fin, trap, mis, roots, text)


def _drop_x(e):
    """'Gạch x' kiểu sai: 3x -> 3, x + 3 -> 3, x -> 1; không có x để gạch -> None."""
    e = sp.expand(e)
    if not e.free_symbols:
        return None
    terms = sp.Add.make_args(e)
    if len(terms) == 1:
        c = sp.Poly(e, X)
        return sp.expand(e / X) if c.degree() == 1 else None
    if X in terms:
        return sp.expand(e - X)
    return None


def _neg_opposite(N) -> bool:
    p = sp.Poly(sp.expand(N), X)
    return p.degree() == 1 and p.LC() < 0


def _cross_terms(N, D) -> str | None:
    """Bẫy "gạch số hạng": bỏ cùng 1 số hạng (đơn thức) có ở cả tử và mẫu khai triển."""
    tn = sp.Add.make_args(sp.expand(N))
    td = sp.Add.make_args(sp.expand(D))
    for t in tn:
        if t in td and t.free_symbols:
            n2, d2 = sp.expand(N - t), sp.expand(D - t)
            if d2 == 0 or n2 == 0:
                continue
            return _frac(poly(n2), poly(d2))
    return None


def say(m: str) -> str:
    return S.expr(m)


def _script(s0, steps, fin, trap, mis, roots, text="") -> dict:
    out = []
    for i, st in enumerate(steps):
        out.append(dict(st, id=f"s{i}"))
        if mis and mis[0] == i:
            mm = mis[1]
            why = {"gach_so_hang": "Chỉ được rút gọn nhân tử chung, không được gạch số hạng",
                   "gach_x": "x ở tử là số hạng chứ không phải nhân tử, không gạch được",
                   "doi_dau": "Quên dấu trừ khi đổi dấu"}[trap]
            out.append({"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap],
                        "stamp": "SAI", "say": f"Khoan! Nhiều bạn làm thế này: {say(mm)}. {why} — sai rồi!"})
    e0, ef = mc.expr(s0), mc.expr(fin)
    v = next(v for v in (1, 2, 4, 5, -2, 3, 6, 7) if sp.nsimplify(v) not in roots and
             not e0.subs(X, v).has(sp.zoo, sp.nan))
    val = sp.nsimplify(e0.subs(X, v))
    assert mc.same_expr(e0, ef)
    chk = {"substitute": {"x": str(v)},
           "say": f"Thử lại: thay x bằng {S.num(str(v))}, đề bằng {S.num(_n(val))}, kết quả cũng bằng {S.num(_n(val))}. "
                  f"Chuẩn!"}
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or ["Rút gọn phân thức này trong mười giây, bạn làm được không?",
                               "Phân thức nhìn rối, nhưng chỉ cần một mẹo là gọn ngay."]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    pretty = s0.replace("*", "").replace("^2", "²").replace("^3", "³")
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "rational_simplify", "kind": "", "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": fin, "why_nice": "nhân tử chung"},
        "problem": {"prompt": PROMPT, "math": s0, "unknowns": ["x"]},
        "answer": {"kind": "expression", "math": fin},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Phân tích tử và mẫu thành nhân tử trước, rồi mới rút gọn. Theo dõi kênh nhé!")},
        "caption": f"{PROMPT} {pretty} — bạn làm được không? {TAGS}",
    }


# ---------------------------------------------------------------- sinh đề theo chủ đề (Mode B)

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r = random.Random(f"pt:{seed}")
    kind = kind if kind in KINDS else r.choice(LEVEL_KINDS[level])
    a = r.randint(1, 9 if level != "mat_goc" else 6)
    k = r.choice([2, 3, 4, 5])
    flip = r.random() < 0.5                        # đổi vai x + a / x − a
    s = -1 if flip else 1
    if kind == "pt_diff":
        N, D = X ** 2 - a ** 2, X ** 2 + s * a * X
        cand = ["gach_so_hang", "gach_x"]
    elif kind == "pt_square":
        N, D = (X + s * a) ** 2, X ** 2 - a ** 2
        cand = ["gach_so_hang", "gach_x"]
    elif kind == "pt_common":
        N, D = k * X ** 2 + s * k * a * X, X ** 2 - a ** 2
        cand = ["gach_x"]
    else:
        N, D = a - X, X ** 2 - a ** 2
        cand = ["doi_dau"]
    pick = r.choice(cand)
    trap = (trap if trap in cand else pick) if mistake else None
    sc = build(N, D, trap)
    meta = sc["source_meta"]
    meta.update(kind=kind, level=level, generator="template", seed=seed,
                code=code(level, kind, meta.get("focus_mistake"), seed), gen_version=GEN_VERSION,
                tags=[KINDS[kind]] + ([TRAPS[meta["focus_mistake"]]] if meta.get("focus_mistake") else []))
    meta.pop("input", None)
    sc["mode"] = "topic"
    return sc


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"R{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"R([MBK])(\d)([A-Z0])-(\d{1,12})", t)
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
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd RB1G-310577)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])


def solve_text(s: str, trap: str | None = None, mistake: bool = True) -> dict:
    from . import solve as SV
    n, d = _split(s)
    try:
        N, D = mc.expr(n), mc.expr(d)
    except mc.MathError as e:
        raise SV.SolveError(str(e)) from None
    if (N.free_symbols | D.free_symbols) - {X}:
        raise SV.SolveError("Phân thức hiện dùng ẩn x — đổi chữ cái của ẩn thành x")
    for e in (N, D):
        if not e.is_polynomial(X):
            raise SV.SolveError("Tử và mẫu phải là đa thức")
    if sp.expand(D) == 0:
        raise SV.SolveError("Mẫu bằng 0")
    t = trap if mistake else None
    if mistake and not t:
        t = "doi_dau" if _neg_opposite(N) else ("gach_so_hang" if _cross_terms(N, D) else "gach_x")
    try:
        sc = build(N, D, t, text=s, s0=_frac(n, d))
        if mistake and not sc["source_meta"].get("focus_mistake"):
            for t2 in ("gach_x", "gach_so_hang"):
                sc2 = build(N, D, t2, text=s, s0=_frac(n, d))
                if sc2["source_meta"].get("focus_mistake"):
                    sc = sc2
                    break
    except GenError as e:
        raise SV.SolveError(str(e)) from None
    sc["mode"] = "problem"
    return sc
