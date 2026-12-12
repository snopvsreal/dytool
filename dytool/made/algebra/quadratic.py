"""PHƯƠNG TRÌNH BẬC HAI ĐƯA VỀ PHƯƠNG TRÌNH TÍCH (lớp 8–9) — làm thêm đêm 12/12 (docs/math-video-plan.md).

  s0  x² − 9 = 0
  s1  (x − 3)(x + 3) = 0               phân tích thành nhân tử (dòng công thức gợi ý)
  s2  (x − 3)(x + 3) = 0   + ghi chú "S = {−3; 3}"   "tích bằng 0 khi một thừa số bằng 0"
Dạng: hiệu hai bình phương, đặt nhân tử chung x, bình phương (nghiệm kép), tam thức tách hạng tử (mức Khó).
Bẫy kinh điển: chia hai vế cho x (mất nghiệm 0), x² = 9 chỉ lấy x = 3 (mất nghiệm âm), nhầm hằng đẳng thức, sai dấu
khi tách. Kiểm chứng: mathcheck (mỗi bước cùng tập nghiệm với đề).

Mã đề "D" + mức + dạng + bẫy + "-" + seed (vd DB2X-3301). ĐỪNG đổi thứ tự rút số ngẫu nhiên (tăng GEN_VERSION).
"""
from __future__ import annotations

import hashlib
import random
import re

import sympy as sp

from .. import mathcheck as mc
from . import linear as L
from . import speak as S

KINDS = {
    "qd_diff": "x² − a² = 0",
    "qd_common": "x² − ax = 0",
    "qd_square": "x² − 2ax + a² = 0",
    "qd_split": "x² − (p + q)x + pq = 0",
}
TRAPS = {
    "chia_cho_x": "Chia hai vế cho x (mất nghiệm 0)",
    "chi_lay_duong": "Chỉ lấy nghiệm dương",
    "nham_hdt_bh": "Nhầm hằng đẳng thức",
    "sai_dau_tach": "Tách hạng tử sai dấu",
}
LEVEL_KINDS = {"mat_goc": ["qd_diff", "qd_common"], "co_ban": ["qd_diff", "qd_common", "qd_square"],
               "kha": ["qd_square", "qd_split", "qd_common"]}
GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"chia_cho_x": "X", "chi_lay_duong": "D", "nham_hdt_bh": "H", "sai_dau_tach": "T", None: "0"}
TAGS = "#toan8 #toan9 #phuongtrinhtich #hoctoan"
X = sp.Symbol("x")
HOOK = {
    "chia_cho_x": ["Chia hai vế cho x thì sai ở đâu? Rất nhiều bạn mất nghiệm mà không biết.",
                   "Phương trình này có mấy nghiệm? Phần lớn học sinh trả lời thiếu."],
    "chi_lay_duong": ["x bình phương bằng một số dương thì x bằng mấy? Đáp án nhiều hơn bạn nghĩ đấy."],
    "nham_hdt_bh": ["Phương trình này có mấy nghiệm? Nhầm hằng đẳng thức là sai ngay."],
    "sai_dau_tach": ["Tách hạng tử để phân tích, chỉ sai một dấu là hỏng cả bài."],
}
OUTRO = {
    "chia_cho_x": "Đừng chia hai vế cho biểu thức chứa x — đặt nhân tử chung để không mất nghiệm. Theo dõi kênh nhé!",
    "chi_lay_duong": "x bình phương bằng một số dương thì luôn có hai nghiệm đối nhau. Lưu lại nhé!",
    "nham_hdt_bh": "Bình phương bằng không thì chỉ có một nghiệm. Lưu lại và theo dõi kênh nhé!",
    "sai_dau_tach": "Tách hạng tử xong nhớ kiểm tra lại dấu. Theo dõi kênh để luyện thêm!",
}


class GenError(L.GenError):
    pass


def say(m: str) -> str:
    return S.expr(m)


def _lin(p: int) -> str:
    return f"x - {p}" if p > 0 else (f"x + {-p}" if p < 0 else "x")


def _poly(e) -> str:
    from .identity import poly
    return poly(sp.expand(e))


def _set_tex(roots) -> str:
    rs = sorted(set(roots))
    return r"S = \{" + r";\ ".join(sp.latex(r) for r in rs) + r"\}"


def _set_say(roots) -> str:
    rs = sorted(set(roots))
    if len(rs) == 1:
        return f"Phương trình có nghiệm x bằng {S.num(str(rs[0]))}"
    return "Phương trình có hai nghiệm: " + " và ".join(f"x bằng {S.num(str(r))}" for r in rs)


def build(kind: str, e, steps_mid: list, roots: list, trap: str | None, mis, text: str = "") -> dict:
    s0 = f"{_poly(e)} = 0"
    steps = [{"math": s0, "label": "Đề bài", "say": f"Giải phương trình: {say(s0)}."}] + steps_mid
    fin = steps[-1]["math"]
    if len(set(roots)) > 1:
        steps.append({"math": fin, "label": "Tích bằng 0 ⇔ một thừa số bằng 0",
                      "say": f"Tích bằng không khi một thừa số bằng không. {_set_say(roots)}.",
                      "note": _set_tex(roots)})
    else:
        v = roots[0]
        inner = f"{_lin(v)} = 0"
        steps.append({"math": inner, "label": "Bình phương bằng 0",
                      "say": f"Bình phương bằng không khi biểu thức bên trong bằng không: {say(inner)}."})
        steps.append({"math": f"x = {v}", "label": "Nghiệm kép",
                      "say": f"{_set_say(roots)}, đây là nghiệm kép."})
    if not mis:
        trap = None
    out = []
    for i, st in enumerate(steps):
        out.append(dict(st, id=f"s{i}"))
        if mis and mis[0] == i:
            out.append({"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mis[1], "label": TRAPS[trap],
                        "stamp": "SAI", "say": mis[2]})
    v = max(roots, key=lambda r: (r != 0, abs(r)))
    el = mc.expr(_poly(e))
    chk = {"substitute": {"x": str(v)},
           "say": f"Thử lại với x bằng {S.num(str(v))}: vế trái bằng không. Chuẩn!"}
    assert sp.simplify(el.subs(X, v)) == 0
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or ["Phương trình bậc hai mà không cần công thức nghiệm, bạn có biết mẹo không?",
                               "Giải phương trình này trong mười giây, bạn làm được không?"]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    rs = sorted(set(roots))
    ans = "{" + ", ".join(str(r) for r in rs) + "}"
    pretty = re.sub(r"(\d)\*x", r"\1x", s0).replace("^2", "²")
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "quadratic_product", "kind": kind, "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": ans, "text": "S = {" + "; ".join(str(r) for r in rs) + "}",
                         "why_nice": "phương trình tích"},
        "problem": {"prompt": "Giải phương trình", "math": s0, "unknowns": ["x"]},
        "answer": {"kind": "solution_set", "math": ans},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Đưa về phương trình tích là giải được ngay. Theo dõi kênh nhé!")},
        "caption": f"Giải phương trình {pretty} — có mấy nghiệm? {TAGS}",
    }


def _diff(a: int, k: int, trap):
    """k(x² − a²) = 0 (k = 1 thường)."""
    e = k * (X ** 2 - a * a)
    mid = []
    if k != 1:
        mid.append({"math": f"{k}*(x^2 - {a * a}) = 0", "label": f"Đặt {k} ra ngoài",
                    "say": f"Đặt {S.num(str(k))} ra ngoài: {say(f'{k}*(x^2 - {a * a}) = 0')}."})
    prod = f"(x - {a})*(x + {a}) = 0" if k == 1 else f"{k}*(x - {a})*(x + {a}) = 0"
    mid.append({"math": prod, "label": "Hiệu hai bình phương", "say": f"Dùng hiệu hai bình phương: {say(prod)}.",
                "hint": "A^2 - B^2 = (A - B)(A + B)"})
    mis = None
    if trap == "chi_lay_duong":
        mis = (0, f"x = {a}", f"Khoan! Nhiều bạn chuyển vế: x bình phương bằng {S.num(str(a * a))}, rồi kết luận x "
                              f"bằng {S.num(str(a))}. Thiếu mất nghiệm âm {S.num(str(a))} — sai rồi!")
    return e, mid, [a, -a], mis


def _common(a: int, trap):
    e = X ** 2 - a * X
    prod = f"x*({_lin(a)}) = 0"
    mid = [{"math": prod, "label": "Đặt nhân tử chung x", "say": f"Đặt x làm nhân tử chung: {say(prod)}."}]
    mis = None
    if trap == "chia_cho_x":
        mis = (0, f"{_lin(a)} = 0", f"Khoan! Nhiều bạn chia cả hai vế cho x, còn {say(_lin(a) + ' = 0')}. "
                                     f"Mất luôn nghiệm x bằng không — sai rồi!")
    return e, mid, [0, a], mis


def _square(a: int, trap):
    e = (X - a) ** 2
    sq = f"({_lin(a)})^2 = 0"
    hint = "A^2 - 2AB + B^2 = (A - B)^2" if a > 0 else "A^2 + 2AB + B^2 = (A + B)^2"
    mid = [{"math": sq, "label": "Bình phương của một hiệu" if a > 0 else "Bình phương của một tổng",
            "say": f"Đây là hằng đẳng thức: {say(sq)}.", "hint": hint}]
    mis = None
    if trap == "nham_hdt_bh":
        mm = f"(x - {abs(a)})*(x + {abs(a)}) = 0"
        mis = (0, mm, f"Khoan! Nhiều bạn phân tích thành {say(mm)}, ra hai nghiệm. Nhầm hằng đẳng thức — sai rồi!")
    return e, mid, [a], mis


def _split(p: int, q: int, trap):
    e = sp.expand((X - p) * (X - q))
    def cx(c):
        return "x" if c == 1 else f"{c}*x"
    s1 = (f"x^2 {'-' if p > 0 else '+'} {cx(abs(p))} {'-' if q > 0 else '+'} {cx(abs(q))} "
          f"{'+' if p * q > 0 else '-'} {abs(p * q)} = 0")
    g = f"({_lin(p)})"
    s2 = f"x*{g} {'-' if q > 0 else '+'} {g if abs(q) == 1 else f'{abs(q)}*{g}'} = 0"
    s3 = f"({_lin(p)})*({_lin(q)}) = 0"
    mid = [{"math": s1, "label": "Tách hạng tử", "say": f"Tách hạng tử ở giữa: {say(s1)}."},
           {"math": s2, "label": "Nhóm hạng tử", "say": f"Nhóm hai hạng tử đầu và hai hạng tử cuối: {say(s2)}."},
           {"math": s3, "label": "Đặt nhân tử chung", "say": f"Đặt nhân tử chung: {say(s3)}."}]
    mis = None
    if trap == "sai_dau_tach":
        mm = f"({_lin(-p)})*({_lin(-q)}) = 0"
        mis = (3, mm, f"Khoan! Nhiều bạn viết thành {say(mm)} — sai dấu rồi!")
    return e, mid, [p, q], mis


# ---------------------------------------------------------------- sinh đề theo chủ đề (Mode B)

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r = random.Random(f"qd:{seed}")
    kind = kind if kind in KINDS else r.choice(LEVEL_KINDS[level])
    big = 6 if level == "mat_goc" else 12
    if kind == "qd_diff":
        a = r.randint(2, big)
        k = r.choice([2, 3]) if level == "kha" else 1
        cand = ["chi_lay_duong"]
        tr = (trap if trap in cand else r.choice(cand)) if mistake else None
        e, mid, roots, mis = _diff(a, k, tr)
    elif kind == "qd_common":
        a = r.randint(1, big) * r.choice([1, -1])
        cand = ["chia_cho_x"]
        tr = (trap if trap in cand else r.choice(cand)) if mistake else None
        e, mid, roots, mis = _common(a, tr)
    elif kind == "qd_square":
        a = r.randint(1, 9) * r.choice([1, -1])
        cand = ["nham_hdt_bh"]
        tr = (trap if trap in cand else r.choice(cand)) if mistake else None
        e, mid, roots, mis = _square(a, tr)
    else:
        while True:
            p = r.randint(1, 9) * r.choice([1, -1])
            q = r.randint(1, 9) * r.choice([1, -1])
            if p != q and p != -q:
                break
        cand = ["sai_dau_tach"]
        tr = (trap if trap in cand else r.choice(cand)) if mistake else None
        e, mid, roots, mis = _split(p, q, tr)
    sc = build(kind, e, mid, roots, tr, mis)
    meta = sc["source_meta"]
    meta.update(kind=kind, level=level, generator="template", seed=seed,
                code=code(level, kind, meta.get("focus_mistake"), seed), gen_version=GEN_VERSION,
                tags=[KINDS[kind]] + ([TRAPS[meta["focus_mistake"]]] if meta.get("focus_mistake") else []))
    meta.pop("input", None)
    sc["mode"] = "topic"
    return sc


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"D{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"D([MBK])(\d)([A-Z0])-(\d{1,12})", t)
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
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd DB2X-3301)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])


def is_quadratic(s: str) -> bool:
    try:
        rel = mc.relation(s)
    except mc.MathError:
        return False
    if not isinstance(rel, sp.core.relational.Relational) or not isinstance(rel, sp.Eq):
        return False
    e = sp.expand(rel.lhs - rel.rhs)
    syms = e.free_symbols
    return len(syms) == 1 and e.is_polynomial(*syms) and sp.Poly(e, *syms).degree() == 2


def solve_text(s: str, trap: str | None = None, mistake: bool = True) -> dict:
    """ax² + bx + c = 0 (đưa vế phải về 0 trước) có nghiệm nguyên -> dạng tương ứng."""
    from . import solve as SV
    rel = mc.relation(s)
    e = sp.expand(rel.lhs - rel.rhs)
    sym = list(e.free_symbols)[0]
    e = e.subs(sym, X)
    a2, a1, a0 = (int(c) for c in sp.Poly(e, X).all_coeffs())
    if a2 < 0:
        a2, a1, a0 = -a2, -a1, -a0
    roots = [r for r in sp.solve(e, X)]
    if not all(r.is_Integer for r in roots):
        raise SV.SolveError("Nghiệm không nguyên — dạng này cần công thức nghiệm, chưa làm")
    t = trap if mistake else None
    if a1 == 0 and a0 < 0:
        a = int(sp.sqrt(sp.Rational(-a0, a2)))
        if a2 == 1 or a2 in (2, 3, 4, 5):
            ee, mid, rs, mis = _diff(a, a2, t or "chi_lay_duong")
            return _fix(build("qd_diff", ee, mid, rs, t or ("chi_lay_duong" if mistake else None), mis, s), s)
    if a2 == 1 and a0 == 0:
        ee, mid, rs, mis = _common(-a1, "chia_cho_x" if mistake else None)
        return _fix(build("qd_common", ee, mid, rs, "chia_cho_x" if mistake else None, mis, s), s)
    if a2 == 1 and len(roots) == 1:
        ee, mid, rs, mis = _square(int(roots[0]), "nham_hdt_bh" if mistake else None)
        return _fix(build("qd_square", ee, mid, rs, "nham_hdt_bh" if mistake else None, mis, s), s)
    if a2 == 1 and len(roots) == 2:
        p, q = sorted((int(r) for r in roots), key=abs)
        ee, mid, rs, mis = _split(p, q, "sai_dau_tach" if mistake else None)
        return _fix(build("qd_split", ee, mid, rs, "sai_dau_tach" if mistake else None, mis, s), s)
    raise SV.SolveError("Dạng này chưa làm (làm được: x² − 9 = 0, x² − 5x = 0, x² − 6x + 9 = 0, x² − 5x + 6 = 0)")


def _fix(sc, s):
    sc["mode"] = "problem"
    return sc
