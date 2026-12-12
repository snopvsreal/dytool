"""Sinh đề phương trình bậc nhất 1 ẩn (Mode B, P1.4 của docs/math-video-plan.md) — CHỐT NGHIỆM TRƯỚC, dựng đề ngược.

make(kind, level, seed, trap) -> kịch bản dytool.mathscript/1 (problem, answer, scenes[0].steps với math / label / say,
bước sai cố ý, thử lại, hook, outro, caption). Mọi số do Python tính; kịch bản phải qua mathcheck.check_script không
lỗi (không qua thì thử seed con kế tiếp). "Đổi đề khác cùng dạng" = cùng kind / level / trap, seed khác.

Lời đọc ở đây là lời MẪU (đủ dùng khi không có AI); made/algebra/narrate.py cho AI viết lại cho tự nhiên hơn.
"""
from __future__ import annotations

import random
from fractions import Fraction

from .. import mathcheck as mc
from . import speak as sp_

KINDS = {
    "ax_b_c": "ax + b = c",
    "ax_b_cx_d": "ax + b = cx + d",
    "paren": "a(x + b) = c",
    "paren_x": "a(x + b) = cx + d",
    "neg_paren": "−(x − b) + c = d",
    "frac": "x/a + b = c",
    "two_paren": "a(x + b) = c(x + d)",
}
LEVELS = {"mat_goc": "Mất gốc", "co_ban": "Cơ bản", "kha": "Khá"}
# độ khó chung của khu Create (puzzles.LEVELS: Dễ / Vừa / Khó) -> mức của dạng này
LEVEL_MAP = {"easy": "mat_goc", "medium": "co_ban", "hard": "kha"}
LEVEL_KINDS = {"mat_goc": ["ax_b_c", "ax_b_cx_d", "paren"],
               "co_ban": ["ax_b_c", "ax_b_cx_d", "paren", "paren_x", "neg_paren"],
               "kha": ["ax_b_cx_d", "paren_x", "neg_paren", "frac", "two_paren"]}
TRAPS = {
    "quen_doi_dau": "Chuyển vế quên đổi dấu",
    "nhan_thieu": "Nhân thiếu số hạng trong ngoặc",
    "bo_ngoac_sai": "Bỏ ngoặc chỉ đổi dấu số đầu",
    "chia_thanh_tru": "Chia mà lại đem trừ",
    "chia_thay_nhan": "Nhân mà lại đem chia",
}
KIND_TRAPS = {"ax_b_c": ["quen_doi_dau", "chia_thanh_tru"], "ax_b_cx_d": ["quen_doi_dau"],
              "paren": ["nhan_thieu", "quen_doi_dau"], "paren_x": ["nhan_thieu", "quen_doi_dau"],
              "neg_paren": ["bo_ngoac_sai", "quen_doi_dau"], "frac": ["chia_thay_nhan", "quen_doi_dau"],
              "two_paren": ["nhan_thieu", "quen_doi_dau"]}
HOOK = {
    "quen_doi_dau": ["Bài này nhiều bạn mất điểm chỉ vì một dấu trừ. Bạn thì sao?",
                     "Dễ thôi, nhưng mười bạn thì bảy bạn sai đúng một dấu. Thử xem nào!",
                     "Chỉ một lần chuyển vế thôi, mà sai là sai cả bài. Cẩn thận nhé!"],
    "nhan_thieu": ["Phá ngoặc thế nào cho đúng? Nhiều bạn quên mất một số hạng đấy.",
                   "Bẫy kinh điển khi phá ngoặc — bạn có dính không?"],
    "bo_ngoac_sai": ["Dấu trừ trước ngoặc — bẫy làm bao nhiêu bạn mất điểm. Thử nhé!",
                     "Bỏ ngoặc có dấu trừ phía trước, bạn làm đúng không?"],
    "chia_thanh_tru": ["Bước cuối cùng mà nhiều bạn vẫn làm sai. Xem bạn có không nhé!",
                       "Tìm x đơn giản thôi — nhưng bước cuối là bẫy đấy."],
    "chia_thay_nhan": ["Phân số trong phương trình — bước cuối dễ nhầm lắm. Thử xem!",
                       "Gặp x chia cho một số thì làm sao? Nhiều bạn nhầm đấy."],
}
OUTRO = {
    "quen_doi_dau": "Nhớ nhé: chuyển vế là phải đổi dấu. Lưu lại để khỏi quên, và theo dõi kênh để luyện thêm!",
    "nhan_thieu": "Nhớ nhé: nhân vào ngoặc là nhân với TẤT CẢ số hạng bên trong. Lưu lại để ôn nhé!",
    "bo_ngoac_sai": "Nhớ nhé: trước ngoặc có dấu trừ thì đổi dấu mọi số hạng trong ngoặc. Lưu lại nhé!",
    "chia_thanh_tru": "Nhớ nhé: hệ số đứng trước x thì chia, không phải trừ. Theo dõi kênh để luyện thêm!",
    "chia_thay_nhan": "Nhớ nhé: x chia cho một số thì nhân ngược lại số đó. Lưu lại nhé!",
}
TAGS = "#toan8 #phuongtrinh #hoctoan #meohoctoan"


class GenError(RuntimeError):
    pass


# ---------------------------------------------------------------- viết biểu thức

def num(v) -> str:
    v = Fraction(v)
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


def poly(terms) -> str:
    """[(hệ số, 'x'|''), …] -> '5*x - 3' giữ đúng thứ tự, số hạng 0 bị bỏ."""
    out = ""
    for c, v in terms:
        c = Fraction(c)
        if c == 0:
            continue
        a = abs(c)
        if v:
            body = v if a == 1 else (f"{num(a)}*{v}" if a.denominator == 1 else f"{num(a)}*{v}")
        else:
            body = num(a) if a.denominator == 1 else f"({num(a)})"
        if not out:
            out = ("-" if c < 0 else "") + body
        else:
            out += f" {'-' if c < 0 else '+'} {body}"
    return out or "0"


def eq(l, r) -> str:
    return f"{l} = {r}"


# ---------------------------------------------------------------- dựng đề theo dạng

def _rng_vals(r: random.Random, level: str):
    if level == "mat_goc":
        return dict(x=lambda: r.randint(1, 9), coef=lambda: r.randint(2, 9), const=lambda: r.randint(1, 15),
                    sgn=lambda: 1)
    if level == "co_ban":
        return dict(x=lambda: r.choice([v for v in range(-9, 13) if v]), coef=lambda: r.randint(2, 9),
                    const=lambda: r.randint(1, 20), sgn=lambda: r.choice([1, 1, -1]))
    return dict(x=lambda: r.choice([v for v in range(-12, 16) if v]), coef=lambda: r.randint(2, 12),
                const=lambda: r.randint(1, 30), sgn=lambda: r.choice([1, -1]))


def _build(kind: str, level: str, r: random.Random, trap: str) -> dict:
    """1 lần thử: trả {problem, x, steps:[(math, label, say, op)], mistake:(sau bước i, math, result-math, say)}."""
    V = _rng_vals(r, level)
    x = Fraction(V["x"]())
    if level == "kha" and kind in ("ax_b_cx_d", "two_paren") and r.random() < 0.35:
        x = Fraction(r.choice([v for v in range(-9, 10) if v]), r.randint(2, 5))
        if x.denominator == 1:
            x = Fraction(x.numerator, 2)
    steps, mis = [], None
    rd = sp_.expr

    def add(math, label, say, op=""):
        steps.append({"math": math, "label": label, "say": say, "op": op})

    if kind == "ax_b_c":
        a, b = V["coef"]() * V["sgn"](), V["const"]() * V["sgn"]()
        c = a * x + b
        if c.denominator != 1 or c == 0:
            raise GenError("số không đẹp")
        add(eq(poly([(a, "x"), (b, "")]), num(c)), "Đề bài", "")
        m1 = eq(poly([(a, "x")]), poly([(c, ""), (-b, "")]))
        add(m1, "Chuyển vế — đổi dấu",
            f"Chuyển {sp_.num(num(abs(b)))} sang vế phải, nhớ đổi dấu thành {sp_.term(-1 if b > 0 else 1, num(abs(b)))}. "
            f"Ta được {rd(m1)}.", "move")
        if trap == "quen_doi_dau":
            mis = (0, eq(poly([(a, "x")]), poly([(c, ""), (b, "")])))
        add(eq(poly([(a, "x")]), num(c - b)), "Thu gọn", f"Thu gọn vế phải: {rd(eq(poly([(a, 'x')]), num(c - b)))}.", "combine")
        if trap == "chia_thanh_tru":
            mis = (len(steps) - 1, eq("x", num(c - b - a)))
        add(eq("x", num(x)), f"Chia hai vế cho {num(a).replace('-', '−')}",
            f"Chia hai vế cho {sp_.num(num(a))}, ta được x bằng {sp_.num(num(x))}.", "divide")
    elif kind == "ax_b_cx_d":
        a = V["coef"]() + r.randint(1, 4)
        c = r.randint(1, a - 1) if level == "mat_goc" else V["coef"]() * V["sgn"]()
        if a == c:
            raise GenError("a = c")
        b = V["const"]() * V["sgn"]()
        d = (a - c) * x + b
        if d.denominator != 1 or d == 0:
            raise GenError("số không đẹp")
        add(eq(poly([(a, "x"), (b, "")]), poly([(c, "x"), (d, "")])), "Đề bài", "")
        m1 = eq(poly([(a, "x"), (-c, "x")]), poly([(d, ""), (-b, "")]))
        add(m1, "Chuyển vế — đổi dấu",
            f"Đưa {_x(c)} sang trái thành {_signed_x(-c)}, đưa {sp_.num(num(abs(b)))} sang phải thành "
            f"{sp_.term(-1 if b > 0 else 1, num(abs(b)))}. Ta được {rd(m1)}.", "move")
        if trap == "quen_doi_dau":
            mis = (0, eq(poly([(a, "x"), (c, "x")]), poly([(d, ""), (b, "")])))
        k = a - c
        m2 = eq(poly([(k, "x")]), num(d - b))
        add(m2, "Thu gọn", f"Thu gọn hai vế: {rd(m2)}.", "combine")
        _last(add, k, x)
    elif kind in ("paren", "paren_x"):
        a, b = V["coef"](), V["const"]() * V["sgn"]()
        if kind == "paren":
            c = a * (x + b)
            if c.denominator != 1 or c == 0:
                raise GenError("số không đẹp")
            rhs, rhs_t = num(c), [(c, "")]
            lhs_after = [(a, "x"), (a * b, "")]
        else:
            cc = r.randint(1, a - 1) if level == "mat_goc" else V["coef"]() * V["sgn"]()
            if cc == a:
                raise GenError("a = c")
            d = a * (x + b) - cc * x
            if d.denominator != 1 or d == 0:
                raise GenError("số không đẹp")
            rhs, rhs_t = poly([(cc, "x"), (d, "")]), [(cc, "x"), (d, "")]
            lhs_after = [(a, "x"), (a * b, "")]
        add(eq(f"{a}*({poly([(1, 'x'), (b, '')])})", rhs), "Đề bài", "")
        e1 = eq(poly(lhs_after), rhs)
        add(e1, f"Nhân {a} vào ngoặc",
            f"Nhân {sp_.num(num(a))} vào từng số hạng trong ngoặc: {rd(e1)}.", "expand")
        if trap == "nhan_thieu":
            mis = (0, eq(poly([(a, "x"), (b, "")]), rhs))
        if kind == "paren":
            m2 = eq(poly([(a, "x")]), poly([(c, ""), (-a * b, "")]))
            add(m2, "Chuyển vế — đổi dấu", f"Chuyển {sp_.num(num(abs(a * b)))} sang phải, đổi dấu: {rd(m2)}.", "move")
            if trap == "quen_doi_dau":
                mis = (1, eq(poly([(a, "x")]), poly([(c, ""), (a * b, "")])))
            k, rest = a, c - a * b
        else:
            m2 = eq(poly([(a, "x"), (-cc, "x")]), poly([(d, ""), (-a * b, "")]))
            add(m2, "Chuyển vế — đổi dấu", f"Đưa số hạng chứa x sang trái, số sang phải, nhớ đổi dấu: {rd(m2)}.",
                "move")
            if trap == "quen_doi_dau":
                mis = (1, eq(poly([(a, "x"), (cc, "x")]), poly([(d, ""), (a * b, "")])))
            k, rest = a - cc, d - a * b
        m3 = eq(poly([(k, "x")]), num(rest))
        add(m3, "Thu gọn", f"Thu gọn: {rd(m3)}.", "combine")
        _last(add, k, x)
    elif kind == "neg_paren":
        b, c = V["const"](), V["const"]() * r.choice([1, -1])
        d = -(x - b) + c
        if d == 0:
            raise GenError("d = 0")
        add(eq(f"-({poly([(1, 'x'), (-b, '')])})" + (f" + {num(c)}" if c > 0 else f" - {num(-c)}"), num(d)),
            "Đề bài", "")
        e1 = eq(poly([(-1, "x"), (b, ""), (c, "")]), num(d))
        add(e1, "Bỏ ngoặc — đổi dấu cả ngoặc",
            f"Trước ngoặc là dấu trừ, nên đổi dấu mọi số hạng trong ngoặc: {rd(e1)}.", "expand")
        if trap == "bo_ngoac_sai":
            mis = (0, eq(poly([(-1, "x"), (-b, ""), (c, "")]), num(d)))
        m2 = eq(poly([(-1, "x")]), poly([(d, ""), (-b, ""), (-c, "")]))
        add(m2, "Chuyển vế — đổi dấu", f"Chuyển các số sang vế phải, đổi dấu: {rd(m2)}.", "move")
        if trap == "quen_doi_dau":
            mis = (1, eq(poly([(-1, "x")]), poly([(d, ""), (b, ""), (c, "")])))
        m3 = eq("-x", num(d - b - c))
        add(m3, "Thu gọn", f"Thu gọn: {rd(m3)}.", "combine")
        add(eq("x", num(x)), "Đổi dấu hai vế", f"Đổi dấu hai vế, x bằng {sp_.num(num(x))}.", "negate")
    elif kind == "frac":
        a, b = V["coef"](), V["const"]() * V["sgn"]()
        if x.denominator != 1 or (x % a) != 0:
            x = Fraction(a * r.choice([v for v in range(-6, 8) if v]))
        c = x / a + b
        if c.denominator != 1 or c == 0:
            raise GenError("số không đẹp")
        add(eq(f"x/{a}" + (f" + {num(b)}" if b > 0 else f" - {num(-b)}"), num(c)), "Đề bài", "")
        m1 = eq(f"x/{a}", poly([(c, ""), (-b, "")]))
        add(m1, "Chuyển vế — đổi dấu", f"Chuyển {sp_.num(num(abs(b)))} sang phải, đổi dấu: {rd(m1)}.", "move")
        if trap == "quen_doi_dau":
            mis = (0, eq(f"x/{a}", poly([(c, ""), (b, "")])))
        m2 = eq(f"x/{a}", num(c - b))
        add(m2, "Thu gọn", f"Thu gọn: {rd(m2)}.", "combine")
        if trap == "chia_thay_nhan":
            mis = (len(steps) - 1, eq("x", num(Fraction(c - b, a))))
        add(eq("x", num(x)), f"Nhân hai vế với {a}",
            f"Nhân hai vế với {sp_.num(num(a))}, x bằng {sp_.num(num(x))}.", "multiply")
    elif kind == "two_paren":
        a, c = V["coef"](), V["coef"]()
        if a == c:
            raise GenError("a = c")
        b = V["const"]() * V["sgn"]()
        # a(x+b) = c(x+d) -> d = (a(x+b) - c x)/c phải nguyên
        d = (a * (x + b) - c * x) / c
        if d.denominator != 1 or d == 0:
            raise GenError("số không đẹp")
        add(eq(f"{a}*({poly([(1, 'x'), (b, '')])})", f"{c}*({poly([(1, 'x'), (d, '')])})"), "Đề bài", "")
        e1 = eq(poly([(a, "x"), (a * b, "")]), poly([(c, "x"), (c * d, "")]))
        add(e1, "Phá hai ngoặc", f"Phá ngoặc cả hai vế: {rd(e1)}.", "expand")
        if trap == "nhan_thieu":
            mis = (0, eq(poly([(a, "x"), (b, "")]), poly([(c, "x"), (d, "")])))
        m2 = eq(poly([(a, "x"), (-c, "x")]), poly([(c * d, ""), (-a * b, "")]))
        add(m2, "Chuyển vế — đổi dấu", f"Đưa x sang trái, số sang phải, đổi dấu: {rd(m2)}.", "move")
        if trap == "quen_doi_dau":
            mis = (1, eq(poly([(a, "x"), (c, "x")]), poly([(c * d, ""), (a * b, "")])))
        k = a - c
        m3 = eq(poly([(k, "x")]), num(c * d - a * b))
        add(m3, "Thu gọn", f"Thu gọn: {rd(m3)}.", "combine")
        _last(add, k, x)
    else:
        raise GenError(f"Không có dạng {kind}")
    if trap and mis is None:
        raise GenError("dạng này không có bẫy đó")
    return {"x": x, "steps": steps, "mistake": mis}


def _last(add, k, x) -> None:
    """Bước cuối kx = m -> x: chia (k khác ±1), đổi dấu (k = −1), không gì (k = 1)."""
    if k == -1:
        add(eq("x", num(x)), "Đổi dấu hai vế", f"Đổi dấu hai vế, x bằng {sp_.num(num(x))}.", "negate")
    elif k != 1:
        add(eq("x", num(x)), f"Chia hai vế cho {num(k).replace('-', '−')}",
            f"Chia hai vế cho {sp_.num(num(k))}, x bằng {sp_.num(num(x))}.", "divide")


def _x(c) -> str:
    c = Fraction(c)
    return ("trừ " if c < 0 else "") + (("" if abs(c) == 1 else sp_.num(num(abs(c))) + " ") + "x")


def _signed_x(c) -> str:
    c = Fraction(c)
    return ("trừ " if c < 0 else "cộng ") + ("" if abs(c) == 1 else sp_.num(num(abs(c))) + " ") + "x"


# ---------------------------------------------------------------- ráp kịch bản

def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True, prompt: str = "Giải phương trình", tries: int = 200) -> dict:
    """Kịch bản đã kiểm chứng. seed None = ngẫu nhiên (ghi lại vào source_meta.seed để "Đổi đề khác" / dựng lại)."""
    if level not in LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r0 = random.Random(seed)
    kind = kind if kind in KINDS else r0.choice(LEVEL_KINDS[level])
    traps = KIND_TRAPS[kind]
    if trap not in traps:
        trap = r0.choice(traps) if mistake else None
    if not mistake:
        trap = None
    last = None
    for k in range(tries):
        r = random.Random(f"{seed}:{k}")
        try:
            b = _build(kind, level, r, trap)
        except GenError as e:
            last = str(e)
            continue
        sc = _script(b, kind, level, seed, trap, prompt, r)
        iss = mc.errors(mc.check_script(sc))
        if iss:
            last = iss[0]["msg"]
            continue
        nums = [abs(v) for s in b["steps"] for v in mc._numbers_in(s["math"])]
        if nums and max(nums) > 200:
            last = "số quá lớn"
            continue
        return sc
    raise GenError(f"Không sinh được đề dạng {KINDS[kind]} ({last})")


def _script(b: dict, kind, level, seed, trap, prompt, r: random.Random) -> dict:
    x = b["x"]
    steps = []
    s0 = b["steps"][0]["math"]
    for i, st in enumerate(b["steps"]):
        say = st["say"] or (f"Giải phương trình: {sp_.expr(s0)}." if i == 0 else "")
        steps.append({"id": f"s{i}", "math": st["math"], "label": st["label"], "say": say,
                      **({"op": {"kind": st["op"]}} if st["op"] else {})})
        if b["mistake"] and b["mistake"][0] == i:
            mm = b["mistake"][1]
            try:
                res = mc.solution_set(mm, mc.unknowns(mm)[0])
                rv = list(res)[0] if len(res) == 1 else None
            except Exception:       # noqa: BLE001
                rv = None
            rtxt = f"x = {num(rv)}" if rv is not None else None
            say = (f"Khoan! Nhiều bạn làm thế này: {sp_.expr(mm)}." +
                   (f" Ra x bằng {sp_.num(num(rv))} — sai rồi!" if rv is not None else " Sai rồi!"))
            m = {"id": f"m{i}", "kind": "mistake", "from": f"s{i}", "math": mm, "label": TRAPS[trap],
                 "say": say, "stamp": "SAI"}
            if rtxt:
                m["result"] = rtxt
            steps.append(m)
    # thử lại
    l, _, rr = mc.split_rel(s0)
    vals = {mc.sp.Symbol("x"): mc.sp.nsimplify(str(x))}
    lv = mc.expr(l).subs(vals)
    chk = {"substitute": {"x": num(x)},
           "say": f"Thử lại: thay x bằng {sp_.num(num(x))}, hai vế đều bằng {sp_.num(num(lv))}. Chuẩn!"}
    hook = r.choice(HOOK.get(trap) or ["Giải phương trình này trong ba mươi giây, bạn làm được không?"])
    title = {"quen_doi_dau": "Chuyển vế quên đổi dấu — lỗi mất điểm phổ biến nhất",
             "nhan_thieu": "Phá ngoặc nhân thiếu — bẫy kinh điển",
             "bo_ngoac_sai": "Dấu trừ trước ngoặc — bạn bỏ ngoặc đúng chưa?",
             "chia_thanh_tru": "Bước cuối: chia chứ không phải trừ!",
             "chia_thay_nhan": "x chia cho một số — nhân ngược lại!"}.get(trap, "Giải phương trình bậc nhất")
    return {
        "schema": "dytool.mathscript/1", "mode": "topic",
        "source_meta": {"domain": "algebra", "topic": "linear_equation", "kind": kind, "level": level,
                        "focus_mistake": trap, "tags": [KINDS[kind]] + ([TRAPS[trap]] if trap else []),
                        "generator": "template", "seed": seed, "code": code(level, kind, trap, seed),
                        "gen_version": GEN_VERSION, "variant_of": None},
        "answer_first": {"answer": f"x = {num(x)}",
                         "why_nice": "nghiệm nguyên" if x.denominator == 1 else f"phân số mẫu {x.denominator}"},
        "problem": {"prompt": prompt, "math": s0, "unknowns": ["x"]},
        "answer": {"kind": "solution_set", "math": "{" + num(x) + "}"},
        "options": {"mistake": bool(trap), "countdown": {"on": True, "sec": 3, "before": "mistake" if trap else "final"},
                    "watermark": True},
        "hook": hook,
        "scenes": [{"type": "algebra", "id": "solve", "steps": steps, "check": chk}],
        "outro": {"say": OUTRO.get(trap, "Lưu lại để ôn, và theo dõi kênh để luyện thêm nhé!")},
        "caption": f"{title} {TAGS}",
    }


# ---------------------------------------------------------------- mã đề (như seed bản đồ Minecraft)
# Mã = mức + dạng + bẫy + seed, vd "B4N-494096": nhập lại mã -> đúng đề đó (cùng số, cùng bước, cùng lời mẫu).
# ĐỪNG đổi thứ tự rút số ngẫu nhiên trong _build / make: mã cũ sẽ ra đề khác. Đổi thật thì tăng GEN_VERSION.
GEN_VERSION = 1
LEVEL_CODE = {"mat_goc": "M", "co_ban": "B", "kha": "K"}
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"quen_doi_dau": "D", "nhan_thieu": "N", "bo_ngoac_sai": "G", "chia_thanh_tru": "T",
             "chia_thay_nhan": "C", None: "0"}


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"{LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE[trap]}-{seed}"


def parse_code(text: str) -> dict | None:
    """'B4N-494096' -> {level, kind, trap, mistake, seed}; chuỗi chỉ có số -> {seed} (mức / dạng / bẫy theo ô chọn).
    Sai dạng -> None."""
    import re
    t = (text or "").strip().upper().replace(" ", "")
    if re.fullmatch(r"\d{1,12}", t):
        return {"seed": int(t)}
    m = re.fullmatch(r"([MBK])(\d)([A-Z0])-(\d{1,12})", t)
    if not m:
        return None
    lv = {v: k for k, v in LEVEL_CODE.items()}.get(m.group(1))
    kd = {v: k for k, v in KIND_CODE.items()}.get(m.group(2))
    tr_map = {v: k for k, v in TRAP_CODE.items()}
    if not lv or not kd or m.group(3) not in tr_map:
        return None
    tr = tr_map[m.group(3)]
    if tr is not None and tr not in KIND_TRAPS[kd]:
        return None
    return {"level": lv, "kind": kd, "trap": tr, "mistake": tr is not None, "seed": int(m.group(4))}


def from_code(text: str, **kw) -> dict:
    c = parse_code(text)
    if c is None:
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd B4N-494096)")
    return make(c.get("kind"), c.get("level", "co_ban"), seed=c["seed"], trap=c.get("trap"),
                mistake=c.get("mistake", True), **kw)


def batch(kind, level, n: int, seed: int | None = None, trap=None, mistake=True) -> list[dict]:
    """n đề cùng dạng, seed liên tiếp, bỏ đề trùng."""
    seed = seed or random.randrange(1, 10 ** 9)
    out, seen = [], set()
    k = 0
    while len(out) < n and k < n * 6:
        sc = make(kind, level, seed + k, trap, mistake)
        k += 1
        key = sc["problem"]["math"]
        if key in seen:
            continue
        seen.add(key)
        out.append(sc)
    return out
