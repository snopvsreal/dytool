"""PHƯƠNG TRÌNH CHỨA ẨN Ở MẪU (lớp 8) — làm thêm đêm 12/12 (docs/math-video-plan.md).

  s0  2/(x − 1) = 3/(x + 2)        đề + ghi chú ĐKXĐ "x ≠ 1, x ≠ −2" (đứng yên tới hết)
  s1  2(x + 2) = 3(x − 1)          khử mẫu (nhân chéo / quy đồng)
  …   bộ giải phương trình bậc nhất (solve.solve) làm tiếp: phá ngoặc → chuyển vế → thu gọn → chia
  sN  x = 7                        "x = 7 thoả ĐKXĐ"  — hoặc "x = 1 không thoả ĐKXĐ, loại" -> vô nghiệm
Kiểm chứng: mathcheck so tập nghiệm từng bước TRÊN tập xác định của đề (bước "x = 1" rồi loại vẫn đúng).
Bẫy: quên đối chiếu ĐKXĐ (nhận nghiệm làm mẫu bằng 0), nhân chéo nhầm, quy đồng quên nhân số với mẫu, nhân thiếu.

Mã đề "Q" + mức + dạng + bẫy + "-" + seed (vd QB3K-4410). ĐỪNG đổi thứ tự rút số ngẫu nhiên (tăng GEN_VERSION).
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
    "qe_simple": "a/(x − p) = b",
    "qe_cross": "a/(x − p) = b/(x − q)",
    "qe_sum": "a/(x − p) + 1 = b/(x − p)",
    "qe_reject": "Nghiệm bị loại (vô nghiệm)",
}
TRAPS = {
    "quen_dkxd": "Quên đối chiếu điều kiện",
    "nhan_cheo_sai": "Nhân chéo nhầm",
    "quy_dong_thieu": "Quy đồng quên nhân với mẫu",
    "nhan_thieu_mau": "Nhân mẫu thiếu",
}
LEVEL_KINDS = {"mat_goc": ["qe_simple", "qe_reject"], "co_ban": ["qe_simple", "qe_cross", "qe_reject"],
               "kha": ["qe_cross", "qe_sum", "qe_reject"]}
GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"quen_dkxd": "K", "nhan_cheo_sai": "C", "quy_dong_thieu": "Q", "nhan_thieu_mau": "N", None: "0"}
TAGS = "#toan8 #phuongtrinh #dieukienxacdinh #hoctoan"
X = sp.Symbol("x")
HOOK = {
    "quen_dkxd": ["Giải ra nghiệm rồi mà vẫn sai. Bạn có biết vì sao không?",
                  "Phương trình này mười bạn thì chín bạn kết luận sai ở dòng cuối."],
    "nhan_cheo_sai": ["Nhân chéo thì ai cũng biết, nhưng nhân nhầm chéo thì sao?"],
    "quy_dong_thieu": ["Quy đồng mẫu, chỉ thiếu đúng một chỗ là sai cả bài."],
    "nhan_thieu_mau": ["Bỏ mẫu đi rồi, nhưng nhiều bạn nhân thiếu ngay bước đầu."],
}
OUTRO = {
    "quen_dkxd": "Ẩn ở mẫu thì luôn đặt điều kiện trước và đối chiếu ở cuối. Lưu lại và theo dõi kênh nhé!",
    "nhan_cheo_sai": "Nhân chéo: tử bên này nhân mẫu bên kia. Lưu lại để ôn nhé!",
    "quy_dong_thieu": "Quy đồng thì mọi số hạng đều phải nhân với mẫu chung. Theo dõi kênh nhé!",
    "nhan_thieu_mau": "Nhân hai vế với mẫu thì nhân với cả biểu thức. Theo dõi kênh nhé!",
}


class GenError(L.GenError):
    pass


def say(m: str) -> str:
    return S.expr(m)


def _lin(p: int) -> str:
    """x − p / x + p."""
    return f"x - {p}" if p > 0 else (f"x + {-p}" if p < 0 else "x")


def _mul(a: int, lin: str) -> str:
    return lin if a == 1 else f"{a}*({lin})"


def _cond(poles: list[int]) -> tuple[str, str]:
    poles = sorted(set(poles))
    return (r",\ ".join(f"x \\ne {p}" for p in poles),
            " và ".join(f"x khác {S.num(str(p))}" for p in poles))


def build(kind: str, s0: str, cleared: str, clear_label: str, clear_say: str, poles: list[int], trap: str | None,
          mis_math: str | None, text: str = "") -> dict:
    from . import solve as SV
    try:
        inner = SV.solve(cleared, mistake=False)["scenes"][0]["steps"][1:]
    except SV.SolveError:
        if not mc.is_final_form(cleared, X):
            raise
        inner = []                                     # khử mẫu xong đã là x = số
    tex, words = _cond(poles)
    steps = [{"math": s0, "label": "Đề bài", "say": f"Giải phương trình: {say(s0)}. Điều kiện: {words}.",
              "note": tex},
             {"math": cleared, "label": clear_label, "say": f"{clear_say}: {say(cleared)}."}]
    for st in inner:
        steps.append({k: v for k, v in st.items() if k in ("math", "label", "say", "op")})
    rl = mc.relation(steps[-1]["math"])
    v = sp.nsimplify(list(sp.solveset(rl, list(rl.free_symbols)[0], domain=sp.S.Reals))[0])
    reject = v in [sp.Integer(p) for p in poles]
    if reject:
        steps.append({"math": steps[-1]["math"], "label": f"x = {_num(v).replace('-', '−')} không thoả điều kiện — loại",
                      "say": f"Nhưng x bằng {S.num(str(v))} làm mẫu bằng không, không thoả điều kiện. Loại! "
                             f"Vậy phương trình vô nghiệm.", "hint": r"S = \varnothing", "cancel": [str(v)]})
    else:
        steps.append({"math": steps[-1]["math"], "label": f"x = {_num(v).replace('-', '−')} thoả điều kiện",
                      "say": f"x bằng {S.num(str(v))} thoả điều kiện, nhận."})
    mis = None
    if trap == "quen_dkxd" and reject:
        mis = (len(steps) - 2, steps[-2]["math"], "Kết luận nghiệm luôn mà quên đối chiếu điều kiện — sai rồi!")
    elif trap in ("nhan_cheo_sai", "quy_dong_thieu", "nhan_thieu_mau") and mis_math:
        why = {"nhan_cheo_sai": "Nhân nhầm tử với mẫu của chính nó — sai rồi!",
               "quy_dong_thieu": "Số một cũng phải nhân với mẫu chứ — sai rồi!",
               "nhan_thieu_mau": "Nhân vế phải với mẫu mà chỉ nhân một số hạng — sai rồi!"}[trap]
        mis = (0, mis_math, why)
    if not mis:
        trap = None
    return _script(kind, s0, steps, v, reject, trap, mis, text)


def _script(kind, s0, steps, v, reject, trap, mis, text="") -> dict:
    out = []
    for i, st in enumerate(steps):
        out.append(dict(st, id=f"s{i}"))
        if mis and mis[0] == i:
            mm = mis[1]
            lead = (f"Khoan! Nhiều bạn kết luận luôn {say(mm)}. " if trap == "quen_dkxd"
                    else f"Khoan! Nhiều bạn làm thế này: {say(mm)}. ")
            out.append({"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap],
                        "stamp": "SAI", "say": lead + mis[2]})
    chk = {}
    if not reject:
        l, r, rr = mc.split_rel(s0)
        el = mc.expr(l)
        val = sp.nsimplify(sp.simplify(el.subs({s_: v for s_ in el.free_symbols})))
        chk = {"substitute": {"x": str(v)},
               "say": f"Thử lại: thay x bằng {S.num(str(v))}, hai vế đều bằng {S.num(_num(val))}. Chuẩn!"}
    digest = hashlib.md5(s0.encode()).hexdigest()
    hooks = HOOK.get(trap) or ["Phương trình có ẩn ở mẫu, bạn giải được trong mười giây không?",
                               "Ẩn nằm dưới mẫu, nhiều bạn sợ, nhưng thật ra rất dễ."]
    hook = hooks[int(digest[:4], 16) % len(hooks)]
    pretty = re.sub(r"(\d)\*x", r"\1x", s0).replace("*", "")
    ans = "∅" if reject else f"{{{v}}}"
    return {
        "schema": "dytool.mathscript/1", "mode": "problem",
        "source_meta": {"domain": "algebra", "topic": "rational_equation", "kind": kind, "level": "",
                        "focus_mistake": trap, "tags": [TRAPS[trap]] if trap else [],
                        "generator": "solver", "seed": int(digest[:6], 16), "code": "",
                        "input": {"kind": "problem", "text": (text or "")[:300]}, "variant_of": None},
        "answer_first": {"answer": "vô nghiệm" if reject else f"x = {v}",
                         "text": "Vô nghiệm" if reject else f"x = {v}", "why_nice": "điều kiện xác định"},
        "problem": {"prompt": "Giải phương trình", "math": s0, "unknowns": ["x"]},
        "answer": {"kind": "solution_set", "math": ans},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": out, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Ẩn ở mẫu: đặt điều kiện, khử mẫu, giải, rồi đối chiếu. Theo dõi kênh nhé!")},
        "caption": f"Giải phương trình {pretty} — bạn làm được không? {TAGS}",
    }


def _num(v) -> str:
    v = sp.nsimplify(v)
    return str(v) if v.is_Integer else f"{v.p}/{v.q}"


# ---------------------------------------------------------------- sinh đề theo chủ đề (Mode B)

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r = random.Random(f"qe:{seed}")
    kind = kind if kind in KINDS else r.choice(LEVEL_KINDS[level])
    big = 9 if level != "mat_goc" else 5
    p = r.randint(1, big) * r.choice([1, -1])
    mis_math = None
    if kind == "qe_simple":
        b = r.randint(1, 4)
        v = p + r.choice([d for d in range(-6, 7) if d not in (0,)])
        a = b * (v - p)
        s0 = f"{a}/({_lin(p)}) = {b}"
        cleared = f"{a} = {b}*({_lin(p)})" if b != 1 else f"{a} = {_lin(p)}"
        lab, sy = f"Nhân hai vế với {_lin(p).replace('-', '−')}", f"Nhân hai vế với {say(_lin(p))}"
        poles = [p]
        cand = ["nhan_thieu_mau"] if b != 1 else []
        if b != 1:
            mis_math = f"{a} = {b}*x - {p}" if p > 0 else f"{a} = {b}*x + {-p}"
    elif kind == "qe_cross":
        while True:
            q = r.randint(1, big) * r.choice([1, -1])
            a, b = r.randint(1, 6), r.randint(1, 6)
            if q == p or a == b:
                continue
            v = sp.Rational(a * q - b * p, a - b)
            if v.is_Integer and v not in (p, q) and abs(v) <= 30:
                break
        s0 = f"{a}/({_lin(p)}) = {b}/({_lin(q)})"
        cleared = f"{_mul(a, _lin(q))} = {_mul(b, _lin(p))}"
        lab, sy = "Nhân chéo", "Nhân chéo"
        poles = [p, q]
        cand = ["nhan_cheo_sai"]
        mis_math = f"{_mul(a, _lin(p))} = {_mul(b, _lin(q))}"
        if sp.solveset(mc.relation(mis_math), X) == sp.solveset(mc.relation(cleared), X):
            cand = []
    elif kind == "qe_sum":
        while True:
            a, b = r.randint(1, 9), r.randint(1, 12)
            v = b - a + p
            if v != p and a != b and b != a + 1:
                break
        s0 = f"{a}/({_lin(p)}) + 1 = {b}/({_lin(p)})"
        cleared = f"{a} + {_lin(p)} = {b}" if p >= 0 else f"{a} + ({_lin(p)}) = {b}"
        cleared = f"{a} + x - {p} = {b}" if p > 0 else f"{a} + x + {-p} = {b}"
        lab, sy = f"Quy đồng rồi khử mẫu", f"Quy đồng mẫu {say(_lin(p))} rồi khử mẫu"
        poles = [p]
        cand = ["quy_dong_thieu"]
        mis_math = f"{a} + 1 = {b}"
    else:                                              # qe_reject: (x + c)/(x − p) = (p + c)/(x − p)
        c = r.randint(1, 9) * r.choice([1, -1])
        while c == -p:
            c += 1
        num = f"x + {c}" if c > 0 else f"x - {-c}"
        s0 = f"({num})/({_lin(p)}) = {p + c}/({_lin(p)})"
        cleared = f"{num} = {p + c}"
        lab, sy = "Khử mẫu", "Hai vế cùng mẫu, khử mẫu"
        poles = [p]
        cand = ["quen_dkxd"]
    pick = r.choice(cand) if cand else None
    trap = (trap if trap in cand else pick) if mistake else None
    sc = build(kind, s0, cleared, lab, sy, poles, trap, mis_math)
    meta = sc["source_meta"]
    meta.update(kind=kind, level=level, generator="template", seed=seed,
                code=code(level, kind, meta.get("focus_mistake"), seed), gen_version=GEN_VERSION,
                tags=[KINDS[kind]] + ([TRAPS[meta["focus_mistake"]]] if meta.get("focus_mistake") else []))
    meta.pop("input", None)
    sc["mode"] = "topic"
    return sc


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"Q{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"Q([MBK])(\d)([A-Z0])-(\d{1,12})", t)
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
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd QB2C-4410)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])


def has_x_denominator(s: str) -> bool:
    try:
        rel = mc.relation(s)
    except mc.MathError:
        return False
    if not isinstance(rel, sp.core.relational.Relational):
        return False
    return any(isinstance(t, sp.Pow) and t.exp.is_negative and t.base.has(X)
               for side in (rel.lhs, rel.rhs) for t in sp.preorder_traversal(side))


def solve_text(s: str, trap: str | None = None, mistake: bool = True) -> dict:
    """Đề có sẵn có ẩn ở mẫu: chỉ dạng mỗi vế 1 phân thức (hoặc số) với mẫu bậc nhất — nhân chéo / khử mẫu."""
    from . import solve as SV
    l, rel, rr = mc.split_rel(s)
    if rel != "=":
        raise SV.SolveError("Bất phương trình có ẩn ở mẫu chưa làm")
    sides = []
    for side in (l, rr):
        e = sp.together(mc.expr(side))
        n, d = sp.fraction(e)
        if d.has(X) and sp.Poly(d, X).degree() != 1:
            raise SV.SolveError("Mẫu chứa ẩn bậc cao hơn một chưa làm")
        sides.append((sp.expand(n), sp.expand(d)))
    (n1, d1), (n2, d2) = sides
    poles = sorted({int(r) for d in (d1, d2) if d.has(X) for r in sp.solve(d, X) if r.is_Integer})
    if not poles:
        raise SV.SolveError("Không thấy ẩn ở mẫu (hoặc nghiệm của mẫu không nguyên)")

    def p(e):
        return str(e).replace("**", "^")

    def prod(n, d):
        if d == 1:
            return p(n)
        if n == 1:
            return p(d)
        a = p(n) if (n.is_Number or n.is_Symbol) else f"({p(n)})"
        return f"{a}*({p(d)})" if not d.is_Symbol else f"{a}*{p(d)}"
    if d1 == d2:
        cleared, lab, sy = f"{p(n1)} = {p(n2)}", "Khử mẫu", "Hai vế cùng mẫu, khử mẫu"
    elif d1.has(X) and d2.has(X):
        cleared = f"{prod(n1, d2)} = {prod(n2, d1)}"
        lab, sy = "Nhân chéo", "Nhân chéo"
    else:
        cleared = f"{prod(n1, d2)} = {prod(n2, d1)}"
        lab = "Nhân hai vế với mẫu"
        sy = lab
        if (sp.expand(n1 * d2) == 0) or (sp.expand(n2 * d1) == 0):
            raise SV.SolveError("Chưa giải được dạng này")
    try:
        sc = build("", s, cleared, lab, sy, poles, "quen_dkxd" if mistake else None, None, text=s)
    except SV.SolveError:
        raise
    except Exception as e:      # noqa: BLE001
        raise SV.SolveError(f"Chưa giải được dạng này: {e}") from None
    sc["mode"] = "problem"
    return sc
