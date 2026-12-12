"""Mode A (P1.7, docs/math-video-plan.md): đề CÓ SẴN (gõ chữ / LaTeX / đọc từ ảnh) -> kịch bản giải từng bước.

normalize(text) — chữ người dùng gõ / LaTeX / chữ AI đọc từ ảnh -> chuỗi sympy ("2x" -> "2*x", "\\frac{x}{2}" -> "(x)/(2)",
"−" -> "-", "6 : 2" -> "6/2", bỏ "Giải phương trình:" ở đầu).
solve(text, trap, mistake) — phương trình bậc nhất MỘT ẩn (ẩn là chữ cái bất kỳ) -> kịch bản dytool.mathscript/1 cùng
dạng với linear.make (màn duyệt, mathcheck, mathtok, Studio dùng chung). Bước theo cách giải ở trường:
  khử mẫu (nhân 2 vế với BCNN) -> phá ngoặc -> chuyển vế (ẩn sang trái, số sang phải) -> thu gọn -> chia / đổi dấu.
Mỗi bước chỉ có khi cần. Bước sai cố ý theo bẫy hợp với đề (quên đổi dấu khi chuyển vế, nhân thiếu, bỏ ngoặc sai,
quên nhân số hạng không có mẫu). Mọi số do Python tính; kịch bản phải qua mathcheck.check_script.

Chưa làm (báo lỗi rõ): bất phương trình, bậc 2 trở lên, nhiều ẩn, ngoặc lồng nhau, vô nghiệm / vô số nghiệm.
"""
from __future__ import annotations

import hashlib
import math
import re
from fractions import Fraction

import sympy as sp

from .. import mathcheck as mc
from .. import mathtok as mt
from . import linear as L
from . import speak as sp_


class SolveError(ValueError):
    pass


TRAPS = dict(L.TRAPS, quen_nhan_mau="Khử mẫu quên nhân số không có mẫu",
             quen_doi_chieu="Chia số âm quên đổi chiều")
HOOK = dict(L.HOOK, quen_nhan_mau=["Khử mẫu kiểu gì cho đúng? Nhiều bạn quên mất một số hạng đấy.",
                                    "Phương trình có mẫu — bẫy nằm ở bước đầu tiên. Thử nhé!"])
HOOK["quen_doi_chieu"] = ["Bất phương trình này mười bạn thì sáu bạn sai ở bước cuối. Bạn thì sao?",
                          "Chia hai vế cho số âm — bẫy kinh điển của bất phương trình. Thử nhé!",
                          "Bước cuối cùng mới là bẫy. Bạn có nhớ quy tắc này không?"]
OUTRO = dict(L.OUTRO, quen_doi_chieu="Nhớ nhé: nhân hay chia hai vế với số âm thì phải đổi chiều bất đẳng thức. "
                                     "Lưu lại để ôn, và theo dõi kênh nhé!")
OUTRO.update(quen_nhan_mau="Nhớ nhé: nhân hai vế với mẫu chung là nhân TẤT CẢ số hạng, cả số không có mẫu. "
                                    "Lưu lại để ôn nhé!")

# ---------------------------------------------------------------- chuẩn hoá chữ / LaTeX

_LEAD = re.compile(r"^\s*(?:bài\s*\d*\s*[:.)]?\s*)?(?:[^=<>:]*?(?:giải|tìm|biết|phương\s*trình|pt|khai\s*triển|rút\s*gọn|tính|phân\s*tích|biểu\s*thức)[^=<>:]*:)\s*", re.I)
_UNI = {"−": "-", "–": "-", "—": "-", "‐": "-", "×": "*", "·": "*", "∙": "*", "⋅": "*", "÷": "/", "＝": "=",
        "（": "(", "）": ")", "［": "(", "］": ")", "[": "(", "]": ")", "≤": "<=", "≥": ">=", "²": "^2", "³": "^3"}


def _frac(s: str) -> str:
    """\\frac{a}{b} (cả lồng nhau, \\dfrac, \\tfrac) -> ((a)/(b))."""
    s = re.sub(r"\\[dt]?frac\s*", r"\\frac", s)
    while True:
        i = s.find("\\frac")
        if i < 0:
            return s
        j = i + 5
        args = []
        for _ in range(2):
            while j < len(s) and s[j] == " ":
                j += 1
            if j < len(s) and s[j] == "{":
                d, k = 0, j
                while k < len(s):
                    d += s[k] == "{"
                    d -= s[k] == "}"
                    if d == 0:
                        break
                    k += 1
                if d:
                    raise SolveError("LaTeX thiếu dấu } trong \\frac")
                args.append(s[j + 1:k])
                j = k + 1
            elif j < len(s):                      # \frac12
                args.append(s[j])
                j += 1
            else:
                raise SolveError("\\frac thiếu tử hoặc mẫu")
        s = s[:i] + f"(({args[0]})/({args[1]}))" + s[j:]


def normalize(text: str, allow_expr: bool = False) -> str:
    """Đề gõ / LaTeX / AI chép -> chuỗi máy đọc. allow_expr: nhận cả BIỂU THỨC (không dấu =) — hằng đẳng thức,
    phân thức."""
    s = (text or "").strip()
    if not s:
        raise SolveError("Chưa có đề — gõ phương trình, vd 3(x − 2) = x + 4")
    if len(s) > 300:
        raise SolveError("Đề dài quá — mỗi lần 1 phương trình")
    for a, b in _UNI.items():
        s = s.replace(a, b)
    s = re.sub(r"\$+|\\\(|\\\)|\\\[|\\\]", "", s)
    s = _LEAD.sub("", s)
    s = re.sub(r"\\(?:left|right|displaystyle|,|;|!|:|quad|qquad)|\\ ", " ", s)
    s = _frac(s)
    s = re.sub(r"\\(?:cdot|times|ast)", "*", s)
    s = s.replace("\\div", "/").replace("\\le", "<=").replace("\\ge", ">=").replace("\\neq", "!=")
    s = s.replace("{", "(").replace("}", ")")
    if "\\" in s:
        cmd = re.search(r"\\[a-zA-Z]*", s).group()
        raise SolveError(f"Chưa hiểu ký hiệu LaTeX “{cmd}”")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)                     # 2,5 -> 2.5 (cách viết Việt)
    s = s.rstrip(" .;")
    s = re.sub(r"(?<=[\w)])\s*:\s*(?=[\w(])", "/", s)          # 6 : 2 -> 6/2 (chia kiểu Việt)
    s = re.sub(r"\s+", "", s)
    s = s.replace("==", "=")
    if re.search(r"[^0-9a-zA-Z.+\-*/^()=<>!]", s):
        bad = re.search(r"[^0-9a-zA-Z.+\-*/^()=<>!]", s).group()
        raise SolveError(f"Có ký tự lạ “{bad}” trong đề")
    if re.search(r"[a-zA-Z]{2,}", s):
        raise SolveError(f"Chưa hiểu “{re.search(r'[a-zA-Z]{2,}', s).group()}” — ẩn là 1 chữ cái, nhân viết liền (2x) hoặc *")
    # nhân ngầm: 2x, 2(, )(, )x, x(
    s = re.sub(r"(?<=[\d.)])(?=[a-zA-Z(])", "*", s)
    s = re.sub(r"(?<=[a-zA-Z])(?=[(\d])", "*", s)
    s = s.replace("^", "**")
    for _ in range(3):                                       # (3) -> 3, (x) -> x  (LaTeX \frac{2x-1}{3} -> (2x-1)/(3))
        s = re.sub(r"(?<![\w)])\((\d+(?:\.\d+)?|[a-zA-Z])\)", r"\1", s)
    s = s.replace("=<", "<=").replace("=>", ">=")
    if "!" in s:
        raise SolveError("Dấu ≠ chưa làm được — đề phải là phương trình (=) hoặc bất phương trình (<, >, ≤, ≥)")
    rels = re.findall(r"<=|>=|<|>|=", s)
    if not rels and allow_expr:
        if not re.search(r"[\d a-zA-Z]", s):
            raise SolveError("Chưa có biểu thức")
        return s
    if len(rels) != 1:
        raise SolveError("Đề phải có đúng 1 dấu =, <, >, ≤ hoặc ≥ (vd 2x + 3 = 7, 2x − 1 > 5)" if rels else
                         "Đề thiếu dấu = (hoặc <, >, ≤, ≥)")
    l, r = s.split(rels[0])
    if not l or not r:
        raise SolveError("Thiếu một vế")
    return f"{l} {rels[0]} {r}"


# ---------------------------------------------------------------- tách vế thành số hạng (giữ thứ tự viết)

class T:
    """Số hạng có dấu. lin: c·v (v = ẩn hoặc '' = hằng). grp: k·(inner…)/d."""

    def __init__(self, c=Fraction(0), v="", k=None, inner=None, d=1):
        self.c, self.v, self.k, self.inner, self.d = Fraction(c), v, k, inner, d

    @property
    def grp(self):
        return self.inner is not None

    def value(self, var):
        """(hệ số ẩn, hằng) của cả số hạng."""
        if not self.grp:
            return (self.c, Fraction(0)) if self.v else (Fraction(0), self.c)
        a = sum((t.c for t in self.inner if t.v), Fraction(0))
        b = sum((t.c for t in self.inner if not t.v), Fraction(0))
        return self.k * a / self.d, self.k * b / self.d

    def den(self):
        if self.grp:
            return Fraction(self.k / self.d).denominator
        return self.c.denominator


def _q(v) -> Fraction:
    v = sp.nsimplify(v, rational=True)
    if not v.is_Rational:
        raise SolveError(f"Hệ số {v} không phải số hữu tỉ")
    return Fraction(int(v.p), int(v.q))


def _lin(body: str, var: str, sign: int) -> T:
    e = sp.expand(sign * mc.expr(body))
    if e.free_symbols - {sp.Symbol(var)}:
        raise SolveError("Đề có nhiều hơn 1 ẩn")
    try:
        p = sp.Poly(e, sp.Symbol(var))
    except sp.PolynomialError as ex:
        raise SolveError("Ẩn nằm ở mẫu số — chưa làm được dạng này (chỉ phương trình bậc nhất)") from ex
    if p.degree() > 1:
        raise SolveError("Đây không phải phương trình bậc nhất (có ẩn bậc 2 trở lên / ẩn nhân ẩn)")
    a, b = (_q(p.coeff_monomial(sp.Symbol(var))), _q(p.coeff_monomial(1)))
    if a and b:
        raise SolveError(f"Chưa tách được số hạng “{body}”")
    return T(a, var) if a else T(b, "")


_GDIV = re.compile(r"^\((.*)\)/(\d+)$")


def _side(s: str, var: str) -> list[T]:
    out = []
    for sg, body in mt._split_terms(s):
        while body.startswith("(") and body.endswith(")") and mt._outer_group(body) == ("", body[1:-1]) \
                and len(mt._split_terms(body[1:-1])) == 1:
            body = body[1:-1]                                  # ((x)) / ((3)/(4)) -> bỏ ngoặc thừa
        g = mt._outer_group(body)
        d = 1
        m = _GDIV.match(body) if g is None else None
        if m and mt._outer_group("(" + m.group(1) + ")") is not None:
            g, d = ("", m.group(1)), int(m.group(2))
        if g is None:
            m = re.match(r"^(\d+(?:\.\d+)?)\*\((.*)\)/(\d+)$", body)
            if m and mt._outer_group("(" + m.group(2) + ")") is not None:
                g, d = (m.group(1), m.group(2)), int(m.group(3))
        if g is not None:
            coef, inner_s = g
            inner = _side(inner_s, var)
            if len(inner) < 2:                                 # (3x) / 2(x) — không phải ngoặc thật
                out.append(_lin(body, var, sg))
                continue
            if any(t.grp for t in inner):
                raise SolveError("Ngoặc lồng nhau chưa làm được — mở bớt một lớp ngoặc giúp mình")
            if any(t.c.denominator != 1 for t in inner):
                raise SolveError("Phân số trong ngoặc chưa làm được")
            k = _q(coef) if coef else Fraction(1)
            if k.denominator != 1:
                raise SolveError("Hệ số trước ngoặc nên là số nguyên")
            out.append(T(k=sg * k, inner=inner, d=d))
            continue
        out.append(_lin(body, var, sg))
    return out


def _unknown(s: str) -> str:
    vs = sorted(set(re.findall(r"[a-zA-Z]", s)))
    if not vs:
        raise SolveError("Đề không có ẩn")
    if len(vs) > 1:
        raise SolveError(f"Đề có nhiều ẩn ({', '.join(vs)}) — hiện chỉ giải phương trình 1 ẩn")
    return vs[0]


# ---------------------------------------------------------------- in lại

def _atom(c: Fraction, v: str) -> str:
    """Thân số hạng (không dấu): 3*x, x, x/2, 3*x/4, 5, 7/2."""
    a = abs(c)
    if v:
        n = "" if a.numerator == 1 else f"{a.numerator}*"
        return f"{n}{v}" + (f"/{a.denominator}" if a.denominator != 1 else "")
    return L.num(a)


def _sgn(c) -> int:
    return -1 if c < 0 else 1


def _write(side: list[T]) -> str:
    out = ""
    for t in side:
        if t.grp:
            sg = _sgn(t.k)
            k = abs(t.k)
            inner = _write(t.inner)
            body = ("" if k == 1 else f"{L.num(k)}*") + f"({inner})" + (f"/{t.d}" if t.d != 1 else "")
        else:
            if t.c == 0:
                continue
            sg, body = _sgn(t.c), _atom(t.c, t.v)
        if not out:
            out = ("-" if sg < 0 else "") + body
        else:
            out += f" {'-' if sg < 0 else '+'} {body}"
    return out or "0"


def _eq(l, r, rel: str = "=") -> str:
    return f"{_write(l)} {rel} {_write(r)}"


FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
REL_TEX = {"<": "<", ">": ">", "<=": "\\le", ">=": "\\ge"}


def set_text(sset, var: str) -> str | None:
    """Tập nghiệm sympy -> 'x = 4' / 'x > 6' / 'x <= 7/2' (None nếu không phải 1 điểm / 1 tia)."""
    if isinstance(sset, sp.FiniteSet) and len(sset) == 1:
        return f"{var} = {L.num(_q(list(sset)[0]))}"
    if isinstance(sset, sp.Interval):
        a, b = sset.start, sset.end
        if a == -sp.oo and b.is_finite:
            return f"{var} {'<' if sset.right_open else '<='} {L.num(_q(b))}"
        if b == sp.oo and a.is_finite:
            return f"{var} {'>' if sset.left_open else '>='} {L.num(_q(a))}"
    return None


# ---------------------------------------------------------------- giải từng bước

def _mul(side: list[T], m: Fraction) -> list[T]:
    out = []
    for t in side:
        if t.grp:
            k = t.k * m / t.d
            out.append(T(k=k, inner=t.inner) if k.denominator == 1 else T(k=t.k * m, inner=t.inner, d=t.d))
        else:
            out.append(T(t.c * m, t.v))
    return out


def _expand(side: list[T], wrong: str = "") -> list[T]:
    out = []
    for t in side:
        if not t.grp:
            out.append(t)
            continue
        for i, u in enumerate(t.inner):
            if wrong == "nhan_thieu" and i > 0 and abs(t.k) != 1:
                out.append(T(u.c * _sgn(t.k), u.v))          # chỉ nhân số hạng đầu
            elif wrong == "bo_ngoac_sai" and i > 0 and t.k < 0:
                out.append(T(u.c, u.v))                       # chỉ đổi dấu số hạng đầu
            else:
                out.append(T(u.c * t.k, u.v))
    return out


def _say_expand(sides) -> str:
    gs = [t for s in sides for t in s if t.grp]
    if len(gs) > 1:
        return "Phá ngoặc"
    k = gs[0].k
    if k == -1:
        return "Bỏ ngoặc — đổi dấu cả ngoặc"
    return f"Nhân {L.num(k).replace('-', '−')} vào ngoặc"


def solve(text: str, trap: str | None = None, mistake: bool = True, prompt: str = "Giải phương trình") -> dict:
    """Đề có sẵn -> kịch bản đã kiểm chứng. trap None = tự chọn bẫy hợp với đề (mistake False = không bước sai)."""
    s = normalize(text)
    var = _unknown(s)
    ls, rel, rs = mc.split_rel(s)
    ineq = rel != "="
    if ineq and prompt == "Giải phương trình":
        prompt = "Giải bất phương trình"

    def _eq(l_, r_, rel_=None):                              # in 1 bước với dấu quan hệ của đề
        return f"{_write(l_)} {rel_ or rel} {_write(r_)}"
    try:
        left, right = _side(ls, var), _side(rs, var)
    except mc.MathError as e:
        raise SolveError(f"Chưa đọc được đề: {e}") from e
    X = sp.Symbol(var)
    try:
        truth = mc.solution_set(s, X)
    except mc.MathError as e:
        raise SolveError(f"Chưa đọc được đề: {e}") from e
    a = sum((t.value(var)[0] for t in left), Fraction(0)) - sum((t.value(var)[0] for t in right), Fraction(0))
    b = sum((t.value(var)[1] for t in right), Fraction(0)) - sum((t.value(var)[1] for t in left), Fraction(0))
    if a == 0:
        raise SolveError(("Bất phương trình" if ineq else "Phương trình") + " này không còn ẩn sau khi rút gọn "
                         "(vô nghiệm hoặc nghiệm đúng mọi x) — dạng này chưa làm được video")
    x = b / a
    s0 = _eq(left, right)
    if not mc.same_set(mc.solution_set(s0, X), truth):         # chốt chặn: in lại sai -> không dựng
        raise SolveError("Lỗi khi đọc đề (in lại không khớp) — thử viết lại đề")
    rd = sp_.expr
    steps = [{"math": s0, "label": "Đề bài", "say": "", "op": ""}]
    traps_ok = []

    def add(math_, label, say, op):
        steps.append({"math": math_, "label": label, "say": say, "op": op})

    mis = {}
    # 1. khử mẫu
    dens = [t.den() for t in left + right]
    lcm = math.lcm(*dens)
    if lcm > 1:
        if lcm > 60:
            raise SolveError(f"Mẫu chung {lcm} lớn quá cho video ngắn")
        nl, nr = _mul(left, Fraction(lcm)), _mul(right, Fraction(lcm))
        m1 = _eq(nl, nr)
        add(m1, f"Nhân hai vế với {lcm}", f"Nhân cả hai vế với {sp_.num(str(lcm))} để bỏ mẫu: {rd(m1)}.", "multiply")
        if any(t.den() == 1 and not t.grp for t in left + right):
            # bẫy: chỉ nhân các số hạng có mẫu
            wl = [T(t.c, t.v) if (not t.grp and t.den() == 1) else u for t, u in zip(left, nl)]
            wr = [T(t.c, t.v) if (not t.grp and t.den() == 1) else u for t, u in zip(right, nr)]
            mis["quen_nhan_mau"] = (len(steps) - 2, _eq(wl, wr))
            traps_ok.append("quen_nhan_mau")
        left, right = nl, nr
    # 2. phá ngoặc
    if any(t.grp for t in left + right):
        lab = _say_expand((left, right))
        el, er = _expand(left), _expand(right)
        e1 = _eq(el, er)
        gs = [t for t in left + right if t.grp]
        if len(gs) > 1:
            say = f"Phá ngoặc cả hai vế: {rd(e1)}."
        elif gs[0].k == -1:
            say = f"Trước ngoặc là dấu trừ, nên đổi dấu mọi số hạng trong ngoặc: {rd(e1)}."
        else:
            say = f"Nhân {sp_.num(L.num(gs[0].k))} vào từng số hạng trong ngoặc: {rd(e1)}."
        add(e1, lab, say, "expand")
        if any(abs(t.k) != 1 for t in gs):
            w = _eq(_expand(left, "nhan_thieu"), _expand(right, "nhan_thieu"))
            if w != e1:
                mis["nhan_thieu"] = (len(steps) - 2, w)
                traps_ok.append("nhan_thieu")
        if any(t.k < 0 for t in gs):
            w = _eq(_expand(left, "bo_ngoac_sai"), _expand(right, "bo_ngoac_sai"))
            if w != e1:
                mis["bo_ngoac_sai"] = (len(steps) - 2, w)
                traps_ok.append("bo_ngoac_sai")
        left, right = el, er
    # 3. chuyển vế (ẩn chỉ ở vế phải, vd 7 = 2x − 5 -> giữ ẩn bên phải: 7 + 5 = 2x, không ra −2x = −12)
    flip = not ineq and not any(t.v for t in left) and any(t.v for t in right)
    if flip:
        left, right = right, left

    def E(l_, r_):
        return _eq(r_, l_) if flip else _eq(l_, r_)
    lx = [t for t in left if t.v]
    lc = [t for t in left if not t.v and t.c]
    rx = [t for t in right if t.v]
    rc = [t for t in right if not t.v and t.c]
    if rx or lc:
        nl = lx + [T(-t.c, t.v) for t in rx]
        nr = rc + [T(-t.c, t.v) for t in lc]
        m2 = E(nl, nr)
        moved = rx + lc
        if len(moved) == 1:
            t = moved[0]
            body = _atom(t.c, t.v)
            where = ("trái" if t.v else "phải") if not flip else ("phải" if t.v else "trái")
            say = (f"Chuyển {sp_._body(body)} sang vế {where}, nhớ đổi dấu thành "
                   f"{sp_.term(-_sgn(t.c), body)}. Ta được {rd(m2)}.")
        else:
            say = (f"Đưa các số hạng chứa {var} sang {'phải' if flip else 'trái'}, các số sang "
                   f"{'trái' if flip else 'phải'}, nhớ đổi dấu: {rd(m2)}.")
        add(m2, "Chuyển vế — đổi dấu", say, "move")
        w = E(lx + rx, rc + lc)
        if not mc.same_set(mc.solution_set(w, X), mc.solution_set(m2, X)):
            mis["quen_doi_dau"] = (len(steps) - 2, w)
            traps_ok.append("quen_doi_dau")
        left, right = nl, nr
    # 4. thu gọn
    if len(left) > 1 or len(right) > 1 or not left or not right:
        k = sum((t.c for t in left if t.v), Fraction(0))
        m = sum((t.c for t in right if not t.v), Fraction(0))
        m3 = E([T(k, var)], [T(m, "")])
        add(m3, "Thu gọn", f"Thu gọn hai vế: {rd(m3)}.", "combine")
    else:
        k, m = left[0].c, right[0].c
    # 5. chia / đổi dấu (bất phương trình: chia / nhân số ÂM thì ĐỔI CHIỀU)
    rel2 = FLIP[rel] if ineq and k < 0 else rel
    fin = f"{var} {rel2} {L.num(x)}"
    said = f"{var} {sp_.REL[rel2]} {sp_.num(L.num(x))}"
    if k == -1:
        if ineq:
            add(fin, "Đổi dấu hai vế — đổi chiều",
                f"Đổi dấu hai vế. Nhân với âm một nên phải đổi chiều: {said}.", "negate")
        else:
            add(fin, "Đổi dấu hai vế", f"Đổi dấu hai vế, {var} bằng {sp_.num(L.num(x))}.", "negate")
    elif k != 1:
        if ineq and k < 0:
            add(fin, f"Chia hai vế cho {L.num(k).replace('-', '−')} — đổi chiều",
                f"Chia hai vế cho {sp_.num(L.num(k))}. Chia cho số âm thì phải đổi chiều: {said}.", "divide")
        elif ineq:
            add(fin, f"Chia hai vế cho {L.num(k)}",
                f"Chia hai vế cho {sp_.num(L.num(k))}, số dương nên giữ nguyên chiều: {said}.", "divide")
        else:
            add(fin, f"Chia hai vế cho {L.num(k).replace('-', '−')}",
                f"Chia hai vế cho {sp_.num(L.num(k))}, {var} bằng {sp_.num(L.num(x))}.", "divide")
        if k.denominator == 1 and abs(k) > 1:
            w = f"{var} {rel2} {L.num(m - k)}"
            if m - k != x:
                mis["chia_thanh_tru"] = (len(steps) - 2, w)
                traps_ok.append("chia_thanh_tru")
    if ineq and k < 0:                                        # bẫy kinh điển: chia số âm quên đổi chiều
        mis["quen_doi_chieu"] = (len(steps) - 2, f"{var} {rel} {L.num(x)}")
        traps_ok.append("quen_doi_chieu")
    if len(steps) < 2:
        raise SolveError(f"Đề đã ở dạng {var} {rel} số — không cần giải")

    if not mistake:
        trap = None
    elif trap not in mis:
        order = ["quen_doi_chieu", "quen_doi_dau", "bo_ngoac_sai", "nhan_thieu", "quen_nhan_mau", "chia_thanh_tru"]
        trap = next((t for t in order if t in mis), None)
    sc = _script(steps, var, x, s0, trap, mis.get(trap), prompt, text, fin)
    sc["source_meta"]["traps_ok"] = traps_ok
    iss = mc.errors(mc.check_script(sc))
    if iss and trap:                                          # bước sai không hợp lệ -> bỏ bước sai
        sc = _script(steps, var, x, s0, None, None, prompt, text, fin)
        sc["source_meta"]["traps_ok"] = traps_ok
        iss = mc.errors(mc.check_script(sc))
    if iss:
        raise SolveError("Kiểm chứng không qua: " + iss[0]["msg"])
    return sc


def _script(steps, var, x, s0, trap, mis, prompt, text, fin=None) -> dict:
    _l, rel, _r = mc.split_rel(s0)
    ineq = rel != "="
    fin = fin or f"{var} = {L.num(x)}"
    out = []
    for i, st in enumerate(steps):
        say = st["say"] or f"{prompt}: {sp_.expr(s0)}."
        out.append({"id": f"s{i}", "math": st["math"], "label": st["label"], "say": say,
                    **({"op": {"kind": st["op"]}} if st["op"] else {})})
        if mis and mis[0] == i:
            mm = mis[1]
            try:
                rtxt = set_text(mc.solution_set(mm, sp.Symbol(var)), var)
            except Exception:                                 # noqa: BLE001
                rtxt = None
            ra = f" Ra {sp_.expr(rtxt)} — sai rồi!" if rtxt and rtxt != mm else " Sai rồi!"
            if trap == "quen_doi_chieu":
                ra = " Quên đổi chiều — sai rồi!"
            m = {"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap],
                 "say": f"Khoan! Nhiều bạn làm thế này: {sp_.expr(mm)}." + ra, "stamp": "SAI"}
            if rtxt:
                m["result"] = rtxt
            out.append(m)
    if ineq:
        # thử 1 giá trị NGUYÊN thuộc tập nghiệm (gần mốc), so 2 vế
        r2 = mc.split_rel(fin)[1]
        up = r2.startswith(">")
        v = math.floor(x) + 1 if up else math.ceil(x) - 1
        if r2 in (">=", "<=") and x.denominator == 1:
            v = int(x) + (1 if up else -1)
        X = sp.Symbol(var)
        va, vb = (_q(mc.expr(e).subs({X: v})) for e in (_l, _r))
        cmp = sp_.REL["<" if va < vb else ">" if va > vb else "="]
        chk = {"substitute": {var: str(v)},
               "say": f"Thử lại: lấy {var} bằng {sp_.num(str(v))} trong tập nghiệm, vế trái bằng {sp_.num(L.num(va))}, "
                      f"vế phải bằng {sp_.num(L.num(vb))}, đúng là {cmp}. Chuẩn!"}
    else:
        lv = mc.expr(_l).subs({sp.Symbol(var): sp.nsimplify(str(x))})
        chk = {"substitute": {var: L.num(x)},
               "say": f"Thử lại: thay {var} bằng {sp_.num(L.num(x))}, hai vế đều bằng {sp_.num(L.num(_q(lv)))}. Chuẩn!"}
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or [f"{prompt} này trong ba mươi giây, bạn làm được không?",
                               "Bài này nhìn thì dễ — nhưng bạn có làm đúng từng bước không?"]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "linear_inequality" if ineq else "linear_equation",
                        "kind": "", "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": fin,
                         "why_nice": "nghiệm nguyên" if x.denominator == 1 else f"phân số mẫu {x.denominator}"},
        "problem": {"prompt": prompt, "math": s0, "unknowns": [var]},
        "answer": {"kind": "solution_set", "math": fin if ineq else "{" + L.num(x) + "}"},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Lưu lại để ôn, và theo dõi kênh để luyện thêm nhé!")},
        "caption": f"{prompt} {pretty(s0)} — bạn ra bao nhiêu? " +
                   ("#toan8 #batphuongtrinh #hoctoan #meohoctoan" if ineq else L.TAGS),
    }


def pretty(s: str) -> str:
    """'2*x - 1 <= 5' -> '2x - 1 ≤ 5' (caption, tên)."""
    return (s.replace("**", "^").replace("*", "").replace("<=", "≤").replace(">=", "≥")
             .replace("^2", "²").replace("^3", "³").replace("/(x)", "/x"))


# ---------------------------------------------------------------- đọc đề từ ảnh (AI CLI chỉ CHÉP đề, không giải)

OCR_PROMPT = """Ảnh 1.png là một vùng ảnh chụp đề toán (đã cắt sẵn). Hãy CHÉP LẠI phương trình / bất phương trình trong ảnh, KHÔNG giải.
Trả lời đúng 1 dòng JSON, không thêm gì khác:
{"math": "<phương trình>", "note": "<chỗ nhìn không rõ, nếu có; không thì để trống>"}
Cách viết <phương trình>: cú pháp máy tính — nhân dùng * (vd 3*(x-2)), chia / phân số dùng / và ngoặc (vd (x+1)/2),
mũ dùng ^, dấu trừ là -, đúng 1 dấu = hoặc < > <= >=. Giữ nguyên thứ tự, số và chữ cái của ẩn như trong ảnh. Nếu ảnh có nhiều phương
trình thì chỉ chép phương trình đầu tiên / to nhất. Không thấy phương trình nào thì "math" để trống."""


def read_image(path, provider: str | None = None) -> dict:
    """Ảnh (đã cắt vùng) -> {"math": chuỗi đã chuẩn hoá, "raw": chữ AI chép, "note"}. Lỗi -> SolveError."""
    import json
    from ... import ai
    try:
        reply = ai.ask(OCR_PROMPT, provider=provider, timeout=240, images=[path])
    except ai.AIError as e:
        raise SolveError(str(e)) from e
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        d = json.loads(m.group()) if m else {}
    except ValueError:
        d = {}
    raw = str(d.get("math") or "").strip()
    if not raw:
        raise SolveError("AI không thấy phương trình nào trong vùng ảnh đã chọn" +
                         (f" ({d.get('note')})" if d.get("note") else ""))
    return {"raw": raw, "note": str(d.get("note") or "")[:200]}
