"""Biên dịch kịch bản toán (dytool.mathscript/1) -> cảnh cho bộ biến hình (static/mathfx) — P1.3.

Mỗi bước "5*x - 3 = 2*x + 9" được tách thành MẢNH theo đúng thứ tự viết: dấu (+ / − 2 ngôi, − 1 ngôi), thân số hạng
(hệ số và ẩn tách riêng: "3" "x" — KaTeX không chèn khoảng giữa 2 ký hiệu thường nên nhìn y như "3x"), ngoặc, dấu
quan hệ. Hai bước liền nhau được GHÉP theo GIÁ TRỊ (sympy) chứ không theo chữ:
  1. cùng vế, cùng giá trị                      -> giữ id (trượt; chữ đổi thì hoà hình)
  2. sang vế kia, giá trị đổi dấu               -> giữ id thân, dấu lật (fx flip) — "chuyển vế đổi dấu"
  3. phá ngoặc k(a ± b) -> ka ± kb              -> mảnh mới mọc từ [k, a] (k nhân bản vào từng số hạng)
  4. gộp: 1 số hạng mới = tổng 1 nhóm số hạng cũ (cả 2 vế, vế kia tính đổi dấu) -> mọc từ cả nhóm
  5. chia 2 vế cho hệ số: "3x = 12" -> "x = 12/3": x giữ id, số 3 bay sang làm mẫu
  6. còn lại: mọc từ cả vế cũ / hiện mới.
Dấu quan hệ giữ id "eq"; đổi chiều (< thành >) = lật + nhấn.

Bước sai cố ý: dòng phụ (aside) dưới dòng chính, mảnh nhân bản từ dòng chính, gạch + dấu "SAI". Thử lại: dòng phụ
"5·4 − 3 = 17 = 2·4 + 9". Mỗi mảnh có thêm `py` (đoạn chuỗi sympy) để kiểm tra ghép lại đúng biểu thức gốc.
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

import sympy as sp

from . import mathcheck as mc

REL_TEX = {"=": "=", "<": "<", ">": ">", "<=": "\\le", ">=": "\\ge"}
_COEF_VAR = re.compile(r"^(\d+(?:\.\d+)?)\*?([a-zA-Z])$")
_NUM = re.compile(r"^\d+(?:\.\d+)?$")


@dataclass
class Tok:
    tex: str
    role: str = "ord"
    py: str = ""
    id: str = ""
    src: list = field(default_factory=list)     # from
    fx: str = ""

    def out(self) -> dict:
        d = {"id": self.id, "tex": self.tex}
        if self.role != "ord":
            d["role"] = self.role
        if self.src:
            d["from"] = list(dict.fromkeys(self.src))
        if self.fx:
            d["fx"] = self.fx
        d["py"] = self.py
        return d


@dataclass
class Term:
    side: int
    sign: int                     # +1 / -1
    body_s: str                   # chuỗi thân (không dấu)
    sign_tok: Tok | None
    body: list                    # Tok của thân (atom: 1–2 mảnh; nhóm: hệ số?, (, …, ))
    val: object = None            # giá trị CÓ dấu (sympy)
    group: dict | None = None     # {"coef": Tok|None, "k": sympy, "open": Tok, "close": Tok, "inner": [Term]}
    used: bool = False
    factors: list | None = None   # tích / luỹ thừa: [{"val", "base", "toks", "inner": [Term] | None}] (biểu thức)

    def toks(self) -> list:
        return ([self.sign_tok] if self.sign_tok else []) + self.body

    def ids(self) -> list:
        return [t.id for t in self.toks() if t.id]


@dataclass
class Line:
    sides: list                   # [[Term], [Term]] (bất đẳng thức / phương trình) hoặc [[Term]]; phân thức: [tử, mẫu]
    rel: Tok | None
    frac: bool = False            # phân thức N/D: sides = [tử, mẫu], vẽ \frac (mảnh thanh phân số "bar" + mảnh thô)
    extra: dict = field(default_factory=dict)

    def terms(self, side=None) -> list:
        if side is None:
            return [t for s in self.sides for t in s]
        return self.sides[side] if side < len(self.sides) else []

    def tokens(self) -> list:
        if self.frac:
            num = [t for x in self.sides[0] for t in x.toks()]
            den = [t for x in self.sides[1] for t in x.toks()]
            bar = self.extra.get("bar")
            if bar is None:
                bar = self.extra["bar"] = Tok("", "lap", "", "bar")
                self.extra["raw"] = [Tok("\\frac{", "raw", "(", "rf1"), Tok("}{", "raw", ")/(", "rf2"),
                                     Tok("}", "raw", ")", "rf3")]
            bar.tex = ("\\frac{\\phantom{" + line_tex(num) + "}}{\\phantom{" + line_tex(den) + "}}")
            r1, r2, r3 = self.extra["raw"]
            return [bar, r1] + num + [r2] + den + [r3]
        out = []
        for k, side in enumerate(self.sides):
            if k == 1:
                out.append(self.rel)
            for t in side:
                out += t.toks()
        return out


# ---------------------------------------------------------------- tách chuỗi

def _split_terms(s: str) -> list[tuple[int, str]]:
    """'5*x - 3 + 2*(x-1)' -> [(1,'5*x'), (-1,'3'), (1,'2*(x-1)')] — chỉ tách ở + / − cấp ngoài cùng."""
    s = s.replace(" ", "")
    out, depth, cur, sign = [], 0, "", 1
    i = 0
    if s.startswith("+"):
        s = s[1:]
    while i < len(s):
        ch = s[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch in "+-" and depth == 0 and cur and cur[-1] not in "*/^(":
            out.append((sign, cur))
            sign, cur = (1 if ch == "+" else -1), ""
        elif ch == "-" and depth == 0 and not cur and not out:
            sign = -sign
        elif ch in "+-" and depth == 0 and not cur and out:
            sign = sign * (1 if ch == "+" else -1)
        else:
            cur += ch
        i += 1
    if cur:
        out.append((sign, cur))
    if depth != 0:
        raise mc.MathError(f"Ngoặc không khớp: {s}")
    return out


def _outer_group(body: str):
    """'2*(x-3)' / '(x-3)' -> ('2', 'x-3'); không phải nhóm -> None."""
    i = body.find("(")
    if i < 0 or not body.endswith(")"):
        return None
    depth = 0
    for j in range(i, len(body)):
        depth += body[j] == "("
        depth -= body[j] == ")"
        if depth == 0 and j != len(body) - 1:
            return None
    coef = body[:i].rstrip("*")
    if coef and not _NUM.match(coef):
        return None
    return coef, body[i + 1:-1]


def _latex(s: str) -> str:
    e = mc.expr(s, evaluate=False)
    return sp.latex(e)


def _terms(s: str, side: int) -> list[Term]:
    out = []
    for n, (sg, body) in enumerate(_split_terms(s)):
        val = sg * mc.expr(body)
        if n == 0:
            st = Tok("-", "ord", "-") if sg < 0 else None
        else:
            st = Tok("+" if sg > 0 else "-", "bin", "+" if sg > 0 else "-")
        g = _outer_group(body)
        if g is not None:
            coef_s, inner_s = g
            coef = Tok(coef_s, "ord", coef_s + "*") if coef_s else None
            inner = _terms(inner_s, side)
            op, cl = Tok("(", "open", "("), Tok(")", "close", ")")
            toks = ([coef] if coef else []) + [op]
            for t in inner:
                toks += t.toks()
            toks.append(cl)
            k = sp.nsimplify(coef_s) if coef_s else sp.Integer(1)
            out.append(Term(side, sg, body, st, toks, val,
                            {"coef": coef, "k": k, "open": op, "close": cl, "inner": inner}))
            continue
        m = _COEF_VAR.match(body)
        if m:
            toks = [Tok(m.group(1), "ord", m.group(1) + "*"), Tok(m.group(2), "ord", m.group(2))]
            out.append(Term(side, sg, body, st, toks, val))
            continue
        facs = _factor_parts(body)
        if facs is not None:
            toks, factors = _factor_toks(facs, side)
            out.append(Term(side, sg, body, st, toks, val, factors=factors))
            continue
        toks = [Tok(_latex(body), "ord", "(" + body + ")")]
        out.append(Term(side, sg, body, st, toks, val))
    return out


def _split_factors(body: str) -> list[str]:
    """'2*(2*x)*3' -> ['2', '(2*x)', '3'] — chỉ tách ở * cấp ngoài cùng (luỹ thừa viết ^)."""
    out, depth, cur = [], 0, ""
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "*" and depth == 0:
            out.append(cur)
            cur = ""
            continue
        cur += ch
    out.append(cur)
    return out


def _group_pow(f: str):
    """'(x+3)^2' -> ('x+3', '2'); '(2*x)' -> ('2*x', ''); không phải nhóm -> None."""
    if not f.startswith("("):
        return None
    depth = 0
    for j, ch in enumerate(f):
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0:
            rest = f[j + 1:]
            if rest == "" or re.fullmatch(r"\^\d+", rest):
                return f[1:j], rest[1:]
            return None
    return None


def _top_slash(s: str) -> int:
    depth = 0
    for i, ch in enumerate(s):
        depth += ch == "("
        depth -= ch == ")"
        if ch == "/" and depth == 0:
            return i
    return -1


def _factor_parts(body: str) -> list[str] | None:
    """Thân số hạng là tích / luỹ thừa có ngoặc -> các thừa số; còn lại (số, x^2, phân số…) -> None (1 mảnh)."""
    body = body.replace("**", "^")
    if _top_slash(body) >= 0:
        return None
    facs = _split_factors(body)
    if any(not f for f in facs):
        return None
    if len(facs) == 1:
        g = _group_pow(facs[0])
        return facs if g is not None and g[1] else None       # (x+3)^2; nhóm không mũ đã xử lý ở _outer_group
    return facs


def _factor_toks(facs: list[str], side: int) -> tuple[list, list]:
    toks, factors = [], []
    for n, f in enumerate(facs):
        suffix = "" if n == len(facs) - 1 else "*"
        g = _group_pow(f)
        inner = _terms(g[0], side) if g else None
        mono = bool(g) and not g[1] and len(facs) > 1 and len(inner) == 1 and inner[0].sign > 0 \
            and inner[0].group is None and inner[0].factors is None
        lead_digit = (inner[0].body_s[:1].isdigit() if mono else f[:1].isdigit())
        if n > 0 and lead_digit:
            toks.append(Tok("\\cdot", "bin", ""))            # 2·2x·3, (2x)·3
        if g and mono:                                      # đơn thức trong tích: 2·2x·3 (không ngoặc)
            ft = list(inner[0].body)
            ft[0].py = "(" + ft[0].py
            ft[-1].py = ft[-1].py + ")" + suffix
        elif g:
            pw = g[1]
            op = Tok("(", "open", "(")
            cl = Tok(")" + (f"^{{{pw}}}" if pw else ""), "close", ")" + (f"**{pw}" if pw else "") + suffix)
            ft = [op] + [t for it in inner for t in it.toks()] + [cl]
        else:
            ft = [Tok(_latex(f), "ord", "(" + f + ")" + suffix)]
        factors.append({"val": mc.expr(f), "base": mc.expr(g[0]) if g else mc.expr(f), "toks": ft,
                        "inner": inner if (g and not mono) else None, "s": f})
        toks += ft
    return toks, factors


def _unwrap(s: str) -> str:
    s = s.strip()
    if s.startswith("(") and _group_pow(s) == (s[1:-1], ""):
        return s[1:-1]
    return s


def parse_line(math: str) -> Line:
    l, r, rr = mc.split_rel(math)
    if r is None:
        ls = l.replace(" ", "")
        i = _top_slash(ls)
        parts = _split_terms(ls)
        if i > 0 and len(parts) == 1 and parts[0][0] > 0 and re.search(r"[a-zA-Z]", ls) \
                and _top_slash(ls[i + 1:]) < 0:
            return Line([_terms(_unwrap(ls[:i]), 0), _terms(_unwrap(ls[i + 1:]), 1)], None, frac=True)
        return Line([_terms(l, 0)], None)
    return Line([_terms(l, 0), _terms(rr, 1)], Tok(REL_TEX[r], "rel", r))


def line_py(line: Line) -> str:
    return "".join(t.py for t in line.tokens())


def line_tex(tokens) -> str:
    out = []
    for t in tokens:
        role = t.role if isinstance(t, Tok) else t.get("role", "ord")
        tex = t.tex if isinstance(t, Tok) else t["tex"]
        if role == "lap":
            continue
        out.append(tex)
    return " ".join(out)


# ---------------------------------------------------------------- ghép bước trước -> bước sau

class Ids:
    def __init__(self):
        self.n = 0

    def new(self, p="t") -> str:
        self.n += 1
        return f"{p}{self.n}"


def fresh(line: Line, ids: Ids) -> None:
    for t in line.tokens():
        if t is line.rel:
            t.id = "eq"
        elif t.role not in ("raw", "lap"):
            t.id = ids.new()


def _same(a, b) -> bool:
    try:
        return sp.simplify(a - b) == 0
    except Exception:       # noqa: BLE001
        return False


def _sign_link(bt: Term, at: Term | None, ids: Ids, emph: set) -> None:
    if not bt.sign_tok:
        return
    if at is not None and at.sign_tok:
        bt.sign_tok.id = at.sign_tok.id
        if at.sign_tok.tex != bt.sign_tok.tex:
            bt.sign_tok.fx = "flip"
            emph.add(bt.sign_tok.id)
    else:
        bt.sign_tok.id = ids.new()
        if at is not None and bt.sign_tok.tex == "-":       # số hạng dương đứng đầu chuyển vế -> dấu − mới hiện
            emph.add(bt.sign_tok.id)


def _body_link(bt: Term, at: Term, ids: Ids) -> None:
    if bt.body_s == at.body_s and len(bt.body) == len(at.body):
        for x, y in zip(bt.body, at.body):
            x.id = y.id
    elif len(bt.body) == 1 and len(at.body) == 1:
        bt.body[0].id = at.body[0].id                       # cùng giá trị, chữ khác: hoà hình
    else:
        src = [t.id for t in at.body]
        for x in bt.body:
            x.id, x.src = ids.new(), src


def link(A: Line, B: Line, ids: Ids, mistake: bool = False) -> tuple[set, dict]:
    """Gán id / from / fx cho mảnh của B theo A. Trả (tập id cần nhấn, thao tác nhận ra được) — thao tác:
    {"move": n, "expand": n, "divide": "hệ số", "negate": n, "combine": n, "flip_rel": 1, "other": n}."""
    emph: set = set()
    ops: dict = {}

    def op(k, v=1):
        ops[k] = v if isinstance(v, str) else ops.get(k, 0) + v
    for t in A.terms():
        t.used = False
    if B.rel is not None:
        B.rel.id = "eq"
        if A.rel is not None and A.rel.py != B.rel.py:
            B.rel.fx = "flip"
            emph.add("eq")
            op("flip_rel")
    pending = list(B.terms())

    def take(bt, at):
        at.used = True
        pending.remove(bt)

    # 1. cùng vế, cùng giá trị (ưu tiên cùng chữ)
    for strict in (True, False):
        for bt in list(pending):
            for at in A.terms(bt.side):
                if at.used or not _same(at.val, bt.val):
                    continue
                if strict and at.body_s != bt.body_s:
                    continue
                _sign_link(bt, at, ids, emph)
                _body_link(bt, at, ids)
                take(bt, at)
                break
    # 2. chuyển vế: giá trị đổi dấu ở vế kia
    for bt in list(pending):
        for at in A.terms(1 - bt.side) if len(A.sides) == 2 else []:
            if at.used or not _same(at.val, -bt.val):
                continue
            _sign_link(bt, at, ids, emph)
            _body_link(bt, at, ids)
            if not bt.sign_tok or not at.sign_tok:
                emph.update(t.id for t in bt.body)
            op("move")
            take(bt, at)
            break
    # 2b. sang vế kia mà KHÔNG đổi dấu (chỉ gặp ở bước sai cố ý "chuyển vế quên đổi dấu")
    if mistake:
        for bt in list(pending):
            for at in A.terms(1 - bt.side) if len(A.sides) == 2 else []:
                if at.used or not _same(at.val, bt.val):
                    continue
                _sign_link(bt, at, ids, emph)
                _body_link(bt, at, ids)
                op("move")
                take(bt, at)
                break
    # 3. phá ngoặc (bước sai: được phép quên nhân 1 số hạng — số hạng đó lấy nguyên giá trị trong ngoặc)
    for at in A.terms():
        if at.used or not at.group:
            continue
        g = at.group
        f = at.sign * g["k"]
        hits = []
        for it in g["inner"]:
            for factor in (dict.fromkeys((f, at.sign, 1)) if mistake else (f,)):
                bt = next((b for b in pending if b.side == at.side and _same(b.val, factor * it.val)
                           and b not in [h[0] for h in hits]), None)
                if bt is not None:
                    hits.append((bt, it))
                    break
        if len(hits) != len(g["inner"]):
            continue
        k_ids = [g["coef"].id] if g["coef"] else []
        if at.sign_tok and (not g["coef"] or at.sign < 0):
            k_ids.append(at.sign_tok.id)
        for n, (bt, it) in enumerate(hits):
            src = k_ids + [t.id for t in it.body]
            if len(it.body) == 1 and bt.body[-1].tex == it.body[0].tex and it.body[0].tex.isalpha():
                bt.body[-1].id = it.body[0].id          # ẩn x trượt nguyên, hệ số mọc từ số trước ngoặc
                for x in bt.body[:-1]:
                    x.id, x.src = ids.new(), k_ids + [it.body[0].id]
            else:
                for x in bt.body:
                    x.id, x.src = ids.new(), src
            if bt.sign_tok:
                # dấu: lấy từ dấu của số hạng trong ngoặc (hoặc dấu trước ngoặc với số hạng đầu)
                base = it if it.sign_tok else (at if n == 0 else None)
                if base is not None and base.sign_tok and base.sign_tok.id not in [h.sign_tok.id for h, _ in hits[:n] if h.sign_tok]:
                    bt.sign_tok.id = base.sign_tok.id
                    if base.sign_tok.tex != bt.sign_tok.tex:
                        bt.sign_tok.fx = "flip"
                        emph.add(bt.sign_tok.id)
                else:
                    bt.sign_tok.id = ids.new()
            pending.remove(bt)
        at.used = True
        op("expand")
    if A.rel is None and B.rel is None:
        _expr_rules(A, B, pending, ids, emph, op)
    # 4. chia 2 vế cho hệ số: vế có đúng 1 số hạng "k·x" -> "x"
    moving = []
    if len(A.sides) == 2 and len(B.sides) == 2:
        for side in (0, 1):
            bs, as_ = [t for t in B.terms(side) if t in pending], [t for t in A.terms(side) if not t.used]
            if len(bs) == 1 and len(as_) == 1 and len(as_[0].body) == 2 and len(bs[0].body) == 1 \
                    and bs[0].body[0].tex == as_[0].body[1].tex and bs[0].sign == 1:
                bs[0].body[0].id = as_[0].body[1].id
                moving.append(as_[0].body[0].id)          # hệ số (kèm dấu − nếu âm) bay sang vế kia làm số chia
                if as_[0].sign_tok:
                    moving.append(as_[0].sign_tok.id)
                op("divide", ("-" if as_[0].sign < 0 else "") + as_[0].body[0].tex)
                take(bs[0], as_[0])
            elif len(bs) == 1 and len(as_) == 1 and as_[0].sign < 0 and bs[0].sign > 0 and len(as_[0].body) == 1 \
                    and len(bs[0].body) == 1 and bs[0].body_s == as_[0].body_s and as_[0].sign_tok:
                # "−x = 8" -> "x = −8": x đứng yên, dấu − bay sang vế kia
                bs[0].body[0].id = as_[0].body[0].id
                take(bs[0], as_[0])
                op("negate")
                o = 1 - side
                ob, oa = [t for t in B.terms(o) if t in pending], [t for t in A.terms(o) if not t.used]
                if len(ob) == 1 and len(oa) == 1 and _same(ob[0].val, -oa[0].val) and ob[0].body_s == oa[0].body_s:
                    for x, y in zip(ob[0].body, oa[0].body):
                        x.id = y.id
                    if ob[0].sign_tok:
                        ob[0].sign_tok.id = as_[0].sign_tok.id
                        emph.add(as_[0].sign_tok.id)
                    take(ob[0], oa[0])
                else:
                    moving.append(as_[0].sign_tok.id)
    # 5. gộp: tổng 1 nhóm số hạng cũ (vế kia tính đổi dấu)
    for bt in list(pending):
        pool = [(at, at.val if at.side == bt.side else -at.val) for at in A.terms() if not at.used
                and (at.side == bt.side or A.rel is not None)]
        best = None
        for size in range(1, min(4, len(pool)) + 1):
            for combo in itertools.combinations(pool, size):
                if size == 1 and combo[0][0].side == bt.side:
                    continue          # 1 số hạng cùng vế mà khác giá trị: không phải gộp
                if _same(sum(v for _, v in combo), bt.val):
                    cross = sum(at.side != bt.side for at, _ in combo)
                    if best is None or cross < best[0]:
                        best = (cross, combo)
            if best:
                break
        if best:
            src = []
            for at, _ in best[1]:
                src += at.ids()
                at.used = True
            for x in bt.toks():
                x.id, x.src = ids.new(), src
            pending.remove(bt)
            op("combine")
    if A.rel is None and B.rel is None:
        rest = [at for at in A.terms() if not at.used]
        gone = []
        for a_, b_ in itertools.combinations(rest, 2):
            if a_.side == b_.side and a_ not in gone and b_ not in gone and _same(a_.val, -b_.val):
                gone += [a_, b_]
        if gone:
            ops["_cancel"] = [i for at in gone for i in at.ids()]
            for at in gone:
                at.used = True
    # 6. còn lại: mọc từ phần còn lại của vế cũ (+ hệ số đang bay sang làm mẫu)
    for bt in list(pending):
        rest = [at for at in A.terms(bt.side) if not at.used] if bt.side < len(A.sides) else []
        src = [i for at in rest for i in at.ids()] + moving
        for x in bt.toks():
            x.id, x.src = ids.new(), list(src)
        pending.remove(bt)
        op("other")
    return emph, ops


def _pieces(A: Line) -> list:
    """Mảnh của dòng trước để ghép theo giá trị: số hạng trong ngoặc, thừa số, cả số hạng — (giá trị, Term | None,
    token, số hạng chứa nó)."""
    out = []
    for at in A.terms():
        for f in at.factors or []:
            if f["inner"]:
                out += [(it.val, it, it.toks(), at) for it in f["inner"]]
            else:
                out.append((f["val"], None, f["toks"], at))
        if at.group:
            out += [(it.val, it, it.toks(), at) for it in at.group["inner"]]
        out.append((at.val, "whole", at.toks(), at))
    return out


def _kin(v, w) -> bool:
    """w (mảnh cũ) sinh ra v (mảnh mới): bằng nhau / trái dấu / w = v² / v³ (9 -> 3, x² -> x)."""
    for c in (v, -v, v ** 2, -(v ** 2), v ** 3, -(v ** 3)):
        if _same(w, c):
            return True
    return False


def _expr_rules(A: Line, B: Line, pending: list, ids: Ids, emph: set, op) -> None:
    """Biểu thức (hằng đẳng thức, phân thức) — sau 'cùng giá trị' và 'phá ngoặc':
    E1. số hạng mới = 1 số hạng trong ngoặc / 1 thừa số của dòng trước (rút gọn phân thức, bỏ ngoặc): giữ id
    E2. tích / luỹ thừa mới: từng thừa số mọc từ mảnh cũ cùng giá trị / bình phương ((2x + 3)² -> (2x)² + 2·2x·3 + 3²;
        x² − 9 -> (x − 3)(x + 3)) — mảnh cũ còn ở lại thì nhân bản
    E3. nhiều số hạng mới liền nhau có tổng = 1 số hạng cũ: khai triển số hạng đó (mọc từ nó)."""
    pieces = _pieces(A)
    taken, touched = set(), []
    for bt in list(pending):
        for val, it, toks, at in pieces:
            if at.used or id(toks) in taken or it == "whole" or (it is None and len(toks) != 1) or at.side != bt.side:
                continue
            if not _same(val, bt.val):
                continue
            if it is not None:
                _sign_link(bt, it, ids, emph)
                _body_link(bt, it, ids)
            else:
                if bt.sign_tok:
                    bt.sign_tok.id = ids.new()
                if len(bt.body) == 1:
                    bt.body[0].id = toks[0].id
                else:
                    for x in bt.body:
                        x.id, x.src = ids.new(), [toks[0].id]
            taken.add(id(toks))
            touched.append(at)
            pending.remove(bt)
            op("keep")
            break
    for at in touched:
        at.used = True
    def piece_clone(atoms: bool) -> None:
        for bt in list(pending):
            facs = bt.factors if not atoms else None
            if not facs:
                m = re.fullmatch(r"(.+)\^(\d+)", bt.body_s.replace("**", "^"))
                if not atoms or not m or len(bt.body) != 1:
                    continue
                facs = [{"val": bt.val, "base": mc.expr(m.group(1)), "toks": bt.body, "inner": None}]   # 3², x²
            hit = False

            def src_for(v):
                for val, _it, toks, at in pieces:
                    if _kin(v, val):
                        return [t.id for t in toks if t.id]
                return []
            for f in facs:
                if f["inner"]:
                    for it in f["inner"]:
                        sr = src_for(it.val)
                        for x in it.toks():
                            x.id = ids.new()
                            x.src = list(sr)
                        hit = hit or bool(sr)
                else:
                    sr = src_for(f["base"])
                    for x in f["toks"]:
                        x.id = ids.new()
                        x.src = list(sr)
                    hit = hit or bool(sr)
            if not hit:
                continue
            for x in bt.toks():
                if not x.id:
                    x.id = ids.new()
            pending.remove(bt)
            op("apply")

    piece_clone(False)
    for at in A.terms():
        if at.used:
            continue
        side = [b for b in B.terms(at.side) if b in pending]
        for i in range(len(side)):
            for j in range(i + 2, len(side) + 1):
                run = side[i:j]
                if _same(sum(b.val for b in run), at.val):
                    for b in run:
                        for x in b.toks():
                            x.id, x.src = ids.new(), at.ids()
                        pending.remove(b)
                    at.used = True
                    op("expand_term")
                    break
            if at.used:
                break
    piece_clone(True)


def auto_label(ops: dict) -> str:
    """Nhãn thao tác ngắn cho 1 bước, theo những gì link() nhận ra."""
    if ops.get("divide"):
        k = ops["divide"]
        return f"Chia hai vế cho {k.replace('-', '−')}" + (" — đổi chiều" if ops.get("flip_rel") else "")
    if ops.get("negate"):
        return "Đổi dấu hai vế" + (" — đổi chiều" if ops.get("flip_rel") else "")
    if ops.get("flip_rel"):
        return "Đổi chiều bất đẳng thức"
    if ops.get("expand"):
        return "Phá ngoặc"
    if ops.get("move") and ops.get("combine"):
        return "Chuyển vế rồi thu gọn"
    if ops.get("move"):
        return "Chuyển vế — đổi dấu"
    if ops.get("combine"):
        return "Thu gọn"
    if ops.get("apply"):
        return "Áp dụng hằng đẳng thức"
    if ops.get("expand_term"):
        return "Khai triển"
    if ops.get("_cancel"):
        return "Rút gọn"
    return "Biến đổi"


# ---------------------------------------------------------------- cả kịch bản -> scene

def _check_line(problem: str, sub: dict, ids: Ids, final: str = "") -> list[dict] | None:
    l, r, rr = mc.split_rel(problem)
    if r is None:
        if not final or mc.split_rel(final)[1]:
            return None
        l, r, rr = l, "=", final                 # biểu thức: (2·1 + 3)² = 25 = 4·1² + 12·1 + 9
    vals = {sp.Symbol(k): sp.nsimplify(mc.expr(str(v))) for k, v in sub.items()}

    def put(side: str) -> str:
        s = re.sub(r"(\d)\s*([A-Za-z(])", r"\1*\2", side.replace(" ", ""))   # "5x" -> "5*x" trước khi thay số
        for k, v in sub.items():
            vv = str(v).strip()

            def rep(m, vv=vv):
                head = m.start() == 0 or s[m.start() - 1] == "("      # đầu vế / đầu ngoặc: −6 không cần ngoặc
                if s[m.end():m.end() + 1] == "^":                     # (−1)², không phải −1²
                    head = False
                return f"({vv})" if ("/" in vv or vv.startswith("-")) and not (head and "/" not in vv) else vv
            s = re.sub(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", rep, s)
        return s
    va, vb = mc.expr(l).subs(vals), mc.expr(rr).subs(vals)

    def side_toks(s: str) -> list:
        # tách bằng bộ tách của mình (sympy in biểu thức tự xếp lại thứ tự: "-5·1 + 3" thành "3 − 5·1")
        ss = s.replace(" ", "")
        i = _top_slash(ss)
        if i > 0 and len(_split_terms(ss)) == 1 and ss[:1] != "-":     # phân thức thay số: (2² − 9)/(2² + 3·2)
            def part(x):
                tk = [t for tt in _terms(_unwrap(x), 0) for t in tt.toks()]
                for n, t in enumerate(tk):
                    if t.tex.isdigit() and t.py.endswith("*") and (n + 1 >= len(tk) or tk[n + 1].tex != "\\cdot"):
                        t.tex += " \\cdot"
                return line_tex(tk)
            return [Tok("\\frac{" + part(ss[:i]) + "}{" + part(ss[i + 1:]) + "}", "ord", "(" + s + ")")]
        out = []
        for t in _terms(s, 0):
            out += t.toks()
        for n, t in enumerate(out):
            nxt = out[n + 1].tex if n + 1 < len(out) else ""
            if t.tex.isdigit() and t.py.endswith("*") and nxt != "\\cdot":
                t.tex += " \\cdot"                   # hệ số đứng trước số thay vào: 5·4
        return out

    def val_tok(v) -> list:
        v = sp.nsimplify(v)
        return ([Tok("-", "ord", "-")] if v < 0 else []) + [Tok(sp.latex(abs(v)), "ord", f"({abs(v)})")]

    eq = lambda: Tok("=", "rel", "=")      # noqa: E731
    const_l = not mc.expr(l).free_symbols        # vế không có ẩn: "7 = 7 < 9" -> "7 < 9 = …"
    out = (val_tok(va) if const_l else side_toks(put(l)) + [eq()] + val_tok(va))
    if r != "=":                             # bất phương trình: 2·7 − 1 = 13 > 5 = …  (dấu so sánh thật của 2 vế)
        c = "<" if va < vb else ">" if va > vb else "="
        out += [Tok(REL_TEX[c], "rel", c)] + val_tok(vb)
    elif not _same(va, vb):
        out += [eq()] + val_tok(vb)
    if mc.expr(rr).free_symbols:
        out += [eq()] + side_toks(put(rr))      # 5·4 − 3 = 17 = 2·4 + 9
    for t in out:
        t.id = ids.new("k")
    return [t.out() for t in out]


def compile_script(sc: dict) -> dict:
    """Kịch bản -> scene cho MathFX.create. Bước đúng = dòng chính, bước sai = dòng phụ dưới dòng chính hiện tại."""
    prob = (sc.get("problem") or {})
    ids = Ids()
    states = []
    main = None
    note = None                     # dòng ghi chú đứng yên (ĐKXĐ) từ bước có "note" trở đi
    for scn in sc.get("scenes") or []:
        steps = scn.get("steps") or []
        for n, st in enumerate(steps):
            sid = st.get("id") or f"s{len(states)}"
            line = parse_line(st["math"])
            base = {"id": sid, "label": st.get("label") or "", "say": st.get("say") or ""}
            if st.get("kind") == "mistake":
                if main is None:
                    raise mc.MathError("Bước sai cố ý không được đứng đầu")
                link(main, line, ids, mistake=True)   # bước sai luôn nhân bản từ dòng chính đang hiện
                if not base["label"]:
                    base["label"] = "Nhiều bạn làm thế này…"
                # nhân bản: mảnh lấy id từ dòng chính -> id mới + from [id cũ]
                main_ids = {t.id for t in main.tokens()}
                for t in line.tokens():
                    if t.id in main_ids:
                        t.src, t.id = [t.id], ids.new("w")
                    elif not t.src and t.id:
                        t.id = ids.new("w")
                states.append(dict(base, lines=[{"kind": "main", "tokens": [t.out() for t in main.tokens()]},
                                                {"kind": "aside", "tone": "bad",
                                                 "tokens": [t.out() for t in line.tokens()]}] + _notes(None, note),
                                   strike=[1], stamp={"text": st.get("stamp") or "SAI", "line": 1}, hold=1.6))
                # dòng chính không đổi: id của nó dùng lại ở bước sau
                for t in main.tokens():
                    t.src, t.fx = [], ""
                continue
            cancel = []
            if main is None:
                fresh(line, ids)
                emph = set()
                base["label"] = base["label"] or "Đề bài"
            else:
                emph, ops = link(main, line, ids)
                base["label"] = base["label"] or auto_label(ops)
                cancel = list(ops.get("_cancel") or [])
                if st.get("cancel"):
                    cancel += _cancel_ids(main, st["cancel"])
            if st.get("note"):
                note = {"kind": "aside", "tone": "muted", "tokens": [{"id": "note", "tex": st["note"], "py": ""}]}
            main = line
            item = dict(base, lines=[{"kind": "main", "tokens": [t.out() for t in line.tokens()]}] +
                        _notes(st.get("hint"), note))
            if cancel:
                item["cancel"] = sorted(set(cancel))
            if emph:
                item["emph"] = sorted(emph)
            if any(t.fx == "flip" for t in line.tokens()):
                item["dur"] = 1.2
            states.append(item)
            # bước sau: mảnh không còn from / fx của bước này
            for t in line.tokens():
                t.src, t.fx = [], ""
        chk = scn.get("check") or {}
        if chk.get("substitute") and main is not None and prob.get("math"):
            last = next((x["math"] for x in reversed(steps) if x.get("kind") != "mistake"), "")
            k = _check_line(prob["math"], chk["substitute"], ids, last)
            if k:
                states.append({"id": "check", "label": chk.get("label") or "Thử lại", "say": chk.get("say") or "",
                               "hold": 2, "lines": [{"kind": "main", "tokens": [t.out() for t in main.tokens()]},
                                                    {"kind": "aside", "tone": "good", "tokens": k}] +
                               _notes(None, note)})
    # nhấn đáp án ở bước đúng cuối cùng
    for s in reversed(states):
        if s["id"] == "check" or s.get("stamp") or any(ln.get("tone") in ("bad", "good") for ln in s["lines"]):
            continue
        toks = s["lines"][0]["tokens"]
        rel = next((i for i, t in enumerate(toks) if t.get("role") == "rel"), None)
        if rel is not None:
            l, r = toks[:rel], toks[rel + 1:]
            num = r if len(l) == 1 else l
            s["emph"] = sorted(set(s.get("emph", [])) | {t["id"] for t in num})
        elif len(states) > 1:                   # biểu thức: cả kết quả cuối màu nhấn
            s["emph"] = sorted(set(s.get("emph", [])) | {t["id"] for t in toks if t.get("role") not in ("raw", "lap")})
        break
    pin_tex = ""
    if prob.get("math"):
        pin_tex = line_tex(parse_line(prob["math"]).tokens())
    out = {"pin": {"prompt": prob.get("prompt") or "Giải phương trình", "tex": pin_tex}, "states": states}
    nl = _numberline(sc, states)
    if nl:
        out["numberline"] = nl
    return out


def _notes(hint: str | None, note: dict | None) -> list:
    """Dòng phụ màu nhạt dưới dòng chính: công thức gợi ý của bước (chỉ bước đó) + ghi chú đứng yên (ĐKXĐ)."""
    out = []
    if hint:
        out.append({"kind": "aside", "tone": "muted", "tokens": [{"id": "hint", "tex": hint, "py": ""}]})
    if note:
        out.append(note)
    return out


def _cancel_ids(A: Line, what) -> list:
    """Nhân tử chung bị gạch ở tử và mẫu (bước rút gọn phân thức): mọi mảnh của thừa số có giá trị = nhân tử đó."""
    out = []
    for w in ([what] if isinstance(what, str) else list(what)):
        v = mc.expr(w)
        for side in A.sides:
            if len(side) > 1 and _same(sum(t.val for t in side), v):      # cả tử / cả mẫu là nhân tử đó
                out += [i for t in side for i in t.ids()]
                continue
            for at in side:
                for f in at.factors or []:
                    if _same(f["val"], v) or _same(f["base"], v) and not f["inner"] is None:
                        out += [t.id for t in f["toks"] if t.id]
                if at.group and _same(at.val / at.sign, v * at.group["k"]) and at.group["k"] == 1:
                    g = at.group                                  # −(x − 3): gạch ngoặc, giữ dấu −
                    out += [g["open"].id, g["close"].id] + [i for it in g["inner"] for i in it.ids()]
                elif not at.factors and not at.group and _same(at.val, v):
                    out += at.ids()
    return out


def _numberline(sc: dict, states: list) -> dict | None:
    """Bất phương trình: trục số tập nghiệm ngay sau bước ra đáp án (bước đúng cuối dạng x < số)."""
    steps = {s.get("id"): s for scn in sc.get("scenes") or [] for s in scn.get("steps") or []}
    for st in reversed(states):
        src = steps.get(st["id"])
        if not src or src.get("kind") == "mistake":
            continue
        l, r, rr = mc.split_rel(src["math"])
        if r in (None, "="):
            return None
        a, b = mc.expr(l), mc.expr(rr)
        if isinstance(a, sp.Symbol) and not b.free_symbols:
            var, v, rel = a, b, r
        elif isinstance(b, sp.Symbol) and not a.free_symbols:
            var, v, rel = b, a, {"<": ">", ">": "<", "<=": ">=", ">=": "<="}[r]
        else:
            return None
        v = sp.nsimplify(v)
        return {"state": st["id"], "tex": sp.latex(v), "rel": rel,
                "set": f"S = \\{{ {sp.latex(var)} \\mid {sp.latex(var)} {REL_TEX[rel]} {sp.latex(v)} \\}}"}
    return None


def verify_scene(sc: dict, scene: dict) -> list[str]:
    """Kiểm tra scene: mỗi dòng chính ghép `py` lại phải đúng biểu thức của bước; id trong 1 dòng không trùng;
    from chỉ trỏ tới id có ở trạng thái trước."""
    errs = []
    steps = [s for scn in sc.get("scenes") or [] for s in scn.get("steps") or []]
    by = {s.get("id"): s for s in steps}
    prev_ids: set = set()
    for st in scene["states"]:
        for ln in st["lines"]:
            ids = [t["id"] for t in ln["tokens"]]
            if len(ids) != len(set(ids)):
                errs.append(f"{st['id']}: id trùng {ids}")
            for t in ln["tokens"]:
                for f in t.get("from", []):
                    if f not in prev_ids:
                        errs.append(f"{st['id']}: {t['id']} from {f} không có ở trạng thái trước")
        src = by.get(st["id"])
        if src:
            ln = st["lines"][1] if src.get("kind") == "mistake" else st["lines"][0]
            py = "".join(t["py"] for t in ln["tokens"])
            try:
                a, b = mc.relation(py), mc.relation(src["math"])
                if not isinstance(b, sp.core.relational.Relational):
                    if isinstance(a, sp.core.relational.Relational) or not _same(a, b):
                        errs.append(f"{st['id']}: ghép lại ra {py} ≠ {src['math']}")
                elif type(a) is not type(b) or not (_same(a.lhs, b.lhs) and _same(a.rhs, b.rhs)):
                    errs.append(f"{st['id']}: ghép lại ra {py} ≠ {src['math']}")
            except Exception as e:      # noqa: BLE001
                errs.append(f"{st['id']}: ghép lại ra {py} không đọc được ({e})")
        prev_ids = {t["id"] for ln in st["lines"] for t in ln["tokens"]}
    return errs
