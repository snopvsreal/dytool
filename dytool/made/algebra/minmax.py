"""TÌM GIÁ TRỊ NHỎ NHẤT / LỚN NHẤT bằng hằng đẳng thức (lớp 8) — ý tưởng mới 2026-12-12 (docs/math-video-plan.md).

  s0  x² − 6x + 10                     đề ("Tìm giá trị nhỏ nhất của A")
  s1  x² − 2·x·3 + 3² + 1              tách 10 = 9 + 1
  s2  (x − 3)² + 1                     gom thành bình phương (dòng công thức gợi ý)
  s3  (x − 3)² + 1   + ghi chú "(x − 3)² ≥ 0 ⇒ A ≥ 1"   (dòng ghi chú đứng yên tới hết)
  thử lại thay x = 3 -> A = 1 (dấu bằng xảy ra) -> "Vậy A nhỏ nhất bằng 1 khi x = 3".
Mọi bước là BIỂU THỨC bằng đề (mathcheck._check_expr). Bẫy: lấy hệ số tự do làm GTNN (thay x = 0), tách quên trừ b²,
lấy dấu trừ ra ngoài quên đổi dấu (dạng lớn nhất).

Mã đề "G" + mức + dạng + bẫy + "-" + seed (vd GB1C-120533). ĐỪNG đổi thứ tự rút số ngẫu nhiên (tăng GEN_VERSION).
"""
from __future__ import annotations

import hashlib
import random
import re

import sympy as sp

from .. import mathcheck as mc
from . import linear as L
from . import speak as S
from .identity import X, _n, poly

KINDS = {
    "mm_min": "Giá trị nhỏ nhất x² − 2bx + c",
    "mm_max": "Giá trị lớn nhất −x² + 2bx + c",
    "mm_coef": "Giá trị nhỏ nhất ax² + bx + c",
}
TRAPS = {
    "he_so_tu_do": "Thay x = 0 rồi kết luận",
    "quen_tru": "Tách quên trừ bình phương",
    "doi_dau_ngoac": "Đưa dấu trừ ra ngoài quên đổi dấu",
}
LEVEL_KINDS = {"mat_goc": ["mm_min"], "co_ban": ["mm_min", "mm_max"], "kha": ["mm_max", "mm_coef"]}
GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"he_so_tu_do": "C", "quen_tru": "T", "doi_dau_ngoac": "D", None: "0"}
TAGS = "#toan8 #giatrinhonhat #hangdangthuc #hoctoan"
HOOK = {
    "he_so_tu_do": ["Biểu thức này nhỏ nhất bằng bao nhiêu? Đáp án đầu tiên bạn nghĩ ra thường là sai.",
                    "Nhiều bạn thay x bằng không rồi kết luận ngay. Bạn có làm vậy không?"],
    "quen_tru": ["Mẹo hằng đẳng thức tìm giá trị nhỏ nhất, nhưng chỉ cần quên một bước là sai cả bài."],
    "doi_dau_ngoac": ["Giá trị lớn nhất của biểu thức này là bao nhiêu? Cẩn thận dấu trừ đằng trước."],
}
OUTRO = {
    "he_so_tu_do": "Muốn tìm nhỏ nhất, hãy gom thành bình phương cộng một số. Lưu lại và theo dõi kênh nhé!",
    "quen_tru": "Thêm bao nhiêu để có bình phương thì phải bớt đi đúng bấy nhiêu. Theo dõi kênh nhé!",
    "doi_dau_ngoac": "Đưa dấu trừ ra ngoài ngoặc thì đổi dấu mọi hạng tử bên trong. Lưu lại để ôn nhé!",
}


class GenError(L.GenError):
    pass


def say(m: str) -> str:
    return S.expr(m)


def _st(math, label="", say_="", **kw):
    d = {"math": math, "label": label, "say": say_}
    d.update({k: v for k, v in kw.items() if v})
    return d


def _sq(b: int) -> str:
    """(x − b)² / (x + b)²."""
    return f"(x - {b})^2" if b > 0 else f"(x + {-b})^2"


def build(kind: str, a: int, b: int, c: int, trap: str | None, text: str = "") -> dict:
    """A = a(x − b)² + k với a > 0 (nhỏ nhất) hoặc a = −1 (lớn nhất). b ≠ 0 nguyên, c = hệ số tự do."""
    e0 = sp.expand(a * X ** 2 - 2 * a * b * X + c)
    k = c - a * b * b
    s0 = poly(e0)
    bb, sgn = abs(b), "-" if b > 0 else "+"
    is_max = a < 0
    word = "lớn nhất" if is_max else "nhỏ nhất"
    rel, rel_w = (r"\le", "nhỏ hơn hoặc bằng") if is_max else (r"\ge", "lớn hơn hoặc bằng")
    steps = [_st(s0, "Đề bài", f"Tìm giá trị {word} của A bằng {say(s0)}.")]
    mis = None
    if not is_max and a == 1:
        s1 = f"x^2 {sgn} 2*x*{bb} + {bb}^2 " + (f"+ {k}" if k >= 0 else f"- {-k}")
        steps.append(_st(s1, f"Tách {_n(c)} = {bb * bb} {'+' if k >= 0 else '−'} {abs(k)}",
                         f"Tách {S.num(_n(c))} thành {S.num(str(bb * bb))} {'cộng' if k >= 0 else 'trừ'} "
                         f"{S.num(str(abs(k)))}: {say(s1)}."))
        if trap == "quen_tru":
            mis = (1, f"{_sq(b)} + {c}" if c >= 0 else f"{_sq(b)} - {-c}")
        hint = "A^2 - 2AB + B^2 = (A - B)^2" if b > 0 else "A^2 + 2AB + B^2 = (A + B)^2"
    elif is_max:
        s1 = f"-(x^2 {sgn} {2 * bb}*x) + {c}" if c >= 0 else f"-(x^2 {sgn} {2 * bb}*x) - {-c}"
        steps.append(_st(s1, "Đưa dấu trừ ra ngoài", f"Đưa dấu trừ ra ngoài ngoặc: {say(s1)}."))
        if trap == "doi_dau_ngoac":
            wrong_s = "+" if sgn == "-" else "-"
            mis = (0, f"-(x^2 {wrong_s} {2 * bb}*x) + {c}" if c >= 0 else f"-(x^2 {wrong_s} {2 * bb}*x) - {-c}")
        s2 = f"-(x^2 {sgn} 2*x*{bb} + {bb}^2) + {bb * bb} " + (f"+ {c}" if c >= 0 else f"- {-c}")
        steps.append(_st(s2, f"Thêm bớt {bb * bb}", f"Thêm và bớt {S.num(str(bb * bb))}: {say(s2)}."))
        if trap == "quen_tru":
            mis = (2, f"-{_sq(b)} + {c}" if c >= 0 else f"-{_sq(b)} - {-c}")
        hint = "A^2 - 2AB + B^2 = (A - B)^2" if b > 0 else "A^2 + 2AB + B^2 = (A + B)^2"
    else:                                                     # a ≥ 2: đặt a ra ngoài
        s1 = f"{a}*(x^2 {sgn} {2 * bb}*x) " + (f"+ {c}" if c >= 0 else f"- {-c}")
        steps.append(_st(s1, f"Đặt {a} ra ngoài", f"Đặt {S.num(str(a))} ra ngoài: {say(s1)}."))
        s2 = f"{a}*(x^2 {sgn} 2*x*{bb} + {bb}^2) - {a * bb * bb} " + (f"+ {c}" if c >= 0 else f"- {-c}")
        steps.append(_st(s2, f"Thêm bớt {bb * bb} trong ngoặc",
                         f"Thêm {S.num(str(bb * bb))} trong ngoặc thì bớt {S.num(str(a * bb * bb))} ở ngoài: "
                         f"{say(s2)}."))
        if trap == "quen_tru":
            mis = (2, f"{a}*{_sq(b)} " + (f"+ {c}" if c >= 0 else f"- {-c}"))
        hint = "A^2 - 2AB + B^2 = (A - B)^2" if b > 0 else "A^2 + 2AB + B^2 = (A + B)^2"
    lead = "-" if is_max else ("" if a == 1 else f"{a}*")
    fin = f"{lead}{_sq(b)} " + (f"+ {k}" if k >= 0 else f"- {-k}")
    steps.append(_st(fin, "Gom thành bình phương", f"Gom thành bình phương: {say(fin)}.", hint=hint))
    note = (rf"{'-' if is_max else ''}{sp.latex(sp.sympify(_sq(b).replace('^', '**')))} {rel} 0 \Rightarrow "
            rf"A {rel} {k}")
    sq_w = say(_sq(b))
    if is_max:
        steps.append(_st(fin, "Vì trừ bình phương luôn ≤ 0",
                         f"Vì {sq_w} luôn lớn hơn hoặc bằng không, nên trừ {sq_w} luôn nhỏ hơn hoặc bằng không. "
                         f"Vậy A {rel_w} {S.num(str(k))}.", note=note))
    else:
        steps.append(_st(fin, "Vì bình phương luôn ≥ 0",
                         f"Vì {sq_w} luôn lớn hơn hoặc bằng không, nên A {rel_w} {S.num(str(k))}.", note=note))
    if trap == "he_so_tu_do" and c != k:
        mis = (0, str(c))
    if not mis:
        trap = None
    return _script(kind, s0, steps, fin, trap, mis, b, k, is_max, text)


def _script(kind, s0, steps, fin, trap, mis, b, k, is_max, text="") -> dict:
    word = "lớn nhất" if is_max else "nhỏ nhất"
    out = []
    for i, st in enumerate(steps):
        out.append(dict(st, id=f"s{i}"))
        if mis and mis[0] == i:
            mm = mis[1]
            if trap == "he_so_tu_do":
                why = (f"Nhiều bạn thay x bằng không, thấy A bằng {say(mm)} rồi kết luận A {word} bằng {say(mm)}. "
                       f"Sai rồi! Thử x bằng {S.num(str(b))} xem, A chỉ còn {S.num(str(k))} thôi.")
                if is_max:
                    why = why.replace("chỉ còn", "lên tới")
            else:
                why = f"Khoan! Nhiều bạn làm thế này: {say(mm)}. " + \
                      {"quen_tru": "Thêm bình phương mà quên bớt đi — sai rồi!",
                       "doi_dau_ngoac": "Đưa dấu trừ ra ngoài mà quên đổi dấu — sai rồi!"}[trap]
            out.append({"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap],
                        "stamp": "SAI", "say": why})
    e0 = mc.expr(s0)
    assert mc.same_expr(e0, mc.expr(fin))
    chk = {"substitute": {"x": str(b)},
           "say": f"Dấu bằng xảy ra khi x bằng {S.num(str(b))}: thay vào, A bằng {S.num(str(k))}. "
                  f"Vậy A {word} bằng {S.num(str(k))} khi x bằng {S.num(str(b))}."}
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or [f"Biểu thức này {word} bằng bao nhiêu? Không cần đạo hàm, chỉ cần hằng đẳng thức.",
                               f"Tìm giá trị {word} trong mười giây, bạn làm được không?"]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    pretty = re.sub(r"(\d)\*x", r"\1x", s0).replace("^2", "²")
    ans_text = f"A {'max' if is_max else 'min'} = {k} khi x = {b}"
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "minmax", "kind": kind, "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": fin, "text": ans_text, "why_nice": "bình phương ≥ 0"},
        "problem": {"prompt": f"Tìm giá trị {word} của A", "math": s0, "unknowns": ["x"]},
        "answer": {"kind": "expression", "math": fin, "text": ans_text},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Gom thành bình phương là ra giá trị nhỏ nhất, lớn nhất. Theo dõi kênh nhé!")},
        "caption": f"Tìm giá trị {word} của A = {pretty} — bạn làm được không? {TAGS}",
    }


# ---------------------------------------------------------------- sinh đề theo chủ đề (Mode B)

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r = random.Random(f"mm:{seed}")
    kind = kind if kind in KINDS else r.choice(LEVEL_KINDS[level])
    b = r.randint(1, 5 if level == "mat_goc" else 9) * r.choice([1, -1])
    k = r.randint(1, 9) * (1 if level == "mat_goc" or r.random() < 0.7 else -1)
    a = 1
    if kind == "mm_max":
        a = -1
        cand = ["he_so_tu_do", "doi_dau_ngoac", "quen_tru"]
    elif kind == "mm_coef":
        a = r.choice([2, 3])
        b = r.randint(1, 4) * r.choice([1, -1])
        cand = ["quen_tru", "he_so_tu_do"]
    else:
        cand = ["he_so_tu_do", "quen_tru"]
    c = k + a * b * b
    pick = r.choice(cand)
    trap = (trap if trap in cand else pick) if mistake else None
    sc = build(kind, a, b, c, trap)
    meta = sc["source_meta"]
    meta.update(kind=kind, level=level, generator="template", seed=seed,
                code=code(level, kind, meta.get("focus_mistake"), seed), gen_version=GEN_VERSION,
                tags=[KINDS[kind]] + ([TRAPS[meta["focus_mistake"]]] if meta.get("focus_mistake") else []))
    meta.pop("input", None)
    sc["mode"] = "topic"
    return sc


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"G{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"G([MBK])(\d)([A-Z0])-(\d{1,12})", t)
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
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd GB1C-120533)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])


def solve_text(s: str, trap: str | None = None, mistake: bool = True) -> dict:
    """Đề "min x^2-6x+10" / "max -x^2+4x+1": tam thức bậc 2 hệ số nguyên, b chẵn theo a (đỉnh nguyên)."""
    from . import solve as SV
    want = "max" if re.match(r"\s*(max|lớn\s*nhất|gtln)", s, re.I) else "min"
    s = re.sub(r"^\s*(min|max|gtnn|gtln|nhỏ\s*nhất|lớn\s*nhất)\s*[:]?\s*", "", s, flags=re.I)
    s = re.sub(r"^\s*A\s*=\s*", "", s)
    try:
        e = sp.expand(mc.expr(s.replace("^", "**")))
    except mc.MathError as err:
        raise SV.SolveError(str(err)) from None
    if e.free_symbols - {X} or not e.is_polynomial(X) or sp.Poly(e, X).degree() != 2:
        raise SV.SolveError("Cần tam thức bậc hai theo x, vd x² − 6x + 10")
    a, p, c = (int(v) for v in sp.Poly(e, X).all_coeffs())
    if p % (2 * a):
        raise SV.SolveError("Đỉnh không nguyên — dạng này chưa làm (vd x² − 6x + 10, −x² + 4x + 1, 2x² − 8x + 3)")
    b = -p // (2 * a)
    if b == 0:
        raise SV.SolveError("Không có hạng tử bậc nhất — giá trị nhỏ nhất thấy ngay")
    if a < 0 and a != -1:
        raise SV.SolveError("Dạng lớn nhất hiện làm với hệ số −1 (vd −x² + 4x + 1)")
    if (a < 0) != (want == "max"):
        raise SV.SolveError("Hệ số x² dương thì chỉ có giá trị nhỏ nhất, âm thì chỉ có giá trị lớn nhất")
    kind = "mm_max" if a < 0 else ("mm_min" if a == 1 else "mm_coef")
    t = trap if mistake else None
    if mistake and t not in TRAPS:
        t = "he_so_tu_do"
    sc = build(kind, a, b, c, t, text=s)
    sc["mode"] = "problem"
    return sc
