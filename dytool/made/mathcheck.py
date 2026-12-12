"""Kiểm chứng kịch bản video toán (P1.3, docs/math-video-plan.md §3.1) — KHÔNG tin AI: mọi bước tính lại bằng sympy.

check_script(script) -> danh sách vấn đề [{"level": "error"|"warn", "where": id bước / mục, "msg": …}]:
- đề đọc được, đáp án đúng bằng tập nghiệm của đề;
- mỗi bước giải TƯƠNG ĐƯƠNG với đề (cùng tập nghiệm trên R; điều kiện xác định do sympy tự tính — không đọc
  `domain_note` của AI); bước cuối phải là dạng đáp án (x = số / x < số …);
- bước sai cố ý (`kind: mistake`) phải KHÔNG tương đương với bước nó xuất phát; `result` (nếu có) đúng là nghiệm của bước sai;
- thử lại (`check.substitute`) hai vế bằng nhau;
- số "đẹp": nghiệm nguyên hoặc phân số mẫu ≤ 5, hệ số không quá lớn (chỉ cảnh báo);
- lời đọc: số đọc thành chữ trong `say` / `hook` phải có trong toán của kịch bản (trừ cụm chỉ ngữ cảnh: "hai vế",
  "bước một", "bình phương"…) — chỉ cảnh báo; câu mở (`hook`) không được lộ đáp án.

Cú pháp toán: chuỗi kiểu sympy "5*x - 3 = 2*x + 9" (nhận cả "5x", dấu quan hệ = < > <= >= ≤ ≥).
"""
from __future__ import annotations

import re
from functools import lru_cache

import sympy as sp
from sympy.parsing.sympy_parser import (implicit_multiplication_application, parse_expr,
                                        standard_transformations)

_T = standard_transformations + (implicit_multiplication_application,)
RELS = ("<=", ">=", "<", ">", "=")
_REL_NORM = {"≤": "<=", "≥": ">=", "==": "="}
MAX_COEF = 999


class MathError(ValueError):
    pass


def _norm(s: str) -> str:
    s = str(s or "").strip().replace("−", "-").replace("·", "*").replace("×", "*").replace(":", "/")
    for a, b in _REL_NORM.items():
        s = s.replace(a, b)
    return s


def split_rel(s: str) -> tuple[str, str | None, str | None]:
    """'5*x - 3 = 2*x + 9' -> ('5*x - 3', '=', '2*x + 9'); biểu thức không có dấu quan hệ -> (s, None, None)."""
    s = _norm(s)
    m = re.search(r"<=|>=|<|>|=", s)
    if not m:
        return s, None, None
    rest = s[m.end():]
    if re.search(r"<=|>=|<|>|=", rest):
        raise MathError(f"Chỉ được 1 dấu quan hệ: {s}")
    return s[:m.start()].strip(), m.group(), rest.strip()


@lru_cache(maxsize=4096)
def expr(s: str, evaluate: bool = True):
    s = _norm(s)
    if not s:
        raise MathError("Biểu thức rỗng")
    if re.search(r"[^0-9a-zA-Z_+\-*/^(). ]", s):
        raise MathError(f"Có ký tự lạ trong biểu thức: {s}")
    try:
        return parse_expr(s.replace("^", "**"), transformations=_T, evaluate=evaluate)
    except Exception as e:      # noqa: BLE001
        raise MathError(f"Không đọc được biểu thức “{s}”: {e}") from None


def relation(s: str):
    """Chuỗi -> sympy Eq / bất đẳng thức / biểu thức."""
    l, r, rr = split_rel(s)
    if r is None:
        return expr(l)
    a, b = expr(l), expr(rr)
    return {"=": sp.Eq, "<": sp.Lt, ">": sp.Gt, "<=": sp.Le, ">=": sp.Ge}[r](a, b, evaluate=False)


def unknowns(*items: str) -> list[sp.Symbol]:
    syms = set()
    for s in items:
        rel = relation(s)
        syms |= rel.free_symbols
    return sorted(syms, key=lambda x: x.name)


def solution_set(s: str, var: sp.Symbol):
    rel = relation(s)
    if not isinstance(rel, sp.core.relational.Relational):
        raise MathError(f"Bước “{s}” không phải phương trình / bất phương trình")
    try:
        return sp.solveset(rel, var, domain=sp.S.Reals)
    except Exception as e:      # noqa: BLE001
        raise MathError(f"sympy không giải được “{s}”: {e}") from None


def same_set(a, b) -> bool:
    if a == b:
        return True
    try:
        return bool(sp.simplify(sp.Complement(a, b)) == sp.S.EmptySet and
                    sp.simplify(sp.Complement(b, a)) == sp.S.EmptySet)
    except Exception:       # noqa: BLE001
        return False


def answer_set(ans: str, var: sp.Symbol):
    """'{4}', '4', 'x = 4', 'x < 3', '∅' / 'vô nghiệm', 'R' / 'vô số nghiệm' -> tập."""
    a = _norm(ans).strip()
    low = a.lower()
    if low in ("∅", "{}", "vo nghiem", "vô nghiệm", "emptyset"):
        return sp.S.EmptySet
    if low in ("r", "reals", "vô số nghiệm", "vo so nghiem", "mọi x"):
        return sp.S.Reals
    if a.startswith("{") and a.endswith("}"):
        parts = [p for p in a[1:-1].split(",") if p.strip()]
        return sp.FiniteSet(*(sp.nsimplify(expr(p)) for p in parts))
    if split_rel(a)[1]:
        return solution_set(a, var)
    return sp.FiniteSet(sp.nsimplify(expr(a)))


def is_final_form(s: str, var: sp.Symbol) -> bool:
    """x = 4 / x < 3 / 4 = x … : 1 vế chỉ là ẩn, vế kia là số."""
    l, r, rr = split_rel(s)
    if r is None:
        return False
    a, b = expr(l), expr(rr)
    return (a == var and not b.free_symbols) or (b == var and not a.free_symbols)


# ---------------------------------------------------------------- số trong lời đọc

_DIG = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
# cụm có chữ số nhưng KHÔNG phải số trong bài (ngữ cảnh / cách nói)
CONTEXT = ["hai vế", "cả hai", "hai bên", "một vế", "vế một", "bước một", "bước hai", "bước ba", "bước bốn",
           "bước năm", "bình phương", "lập phương", "một chút", "một lần", "một cái", "một số", "một bước",
           "thứ nhất", "thứ hai", "thứ ba", "một mẹo", "một lỗi", "một dấu", "một nghiệm", "hai nghiệm",
           "ba giây", "năm giây", "mười giây", "một giây", "lớp", "năm học", "một nửa",
           "đúng một", "chỉ một", "một ẩn", "bậc một", "bậc nhất", "bậc hai", "một phát", "một cách", "hai cách",
           "hai ngoặc", "cả ngoặc", "một dòng", "hai dòng", "một chiều"]


def _read(n: int) -> str:
    from ..vi_numbers import read_int
    return read_int(n)


@lru_cache(maxsize=1)
def _phrases() -> list[tuple[list[str], int]]:
    seen = {}
    for n in range(0, 1000):              # nghìn / triệu ghép ở spoken_numbers
        seen.setdefault(_read(n), n)
    # cách nói khác hay gặp
    extra = {"mười năm": 15, "hai mươi lăm": 25, "một trăm": 100, "trăm": 100}
    for k, v in extra.items():
        seen.setdefault(k, v)
    out = [(k.split(), v) for k, v in seen.items()]
    out.sort(key=lambda kv: -len(kv[0]))
    return out


# số đứng ngay trước các từ này là số đếm ngữ cảnh ("10 bạn thì 7 bạn", "3 giây"), không phải số trong bài
COUNT_NOUNS = {"thừa", "nghiệm", "bạn", "người", "giây", "phút", "lần", "bước", "cách", "em", "học", "điểm", "lớp", "tuổi", "ngày",
               "video", "bài", "câu", "dạng", "mẹo", "lỗi", "%", "tổng", "hiệu", "hạng", "thứ", "dấu", "đầu", "chút", "phần", "tích", "nhân", "mẹo"}


def spoken_numbers(text: str) -> list[int]:
    """Các số đọc bằng chữ (và chữ số) trong câu. Bỏ cụm ngữ cảnh trong CONTEXT và số đếm đứng trước COUNT_NOUNS.
    "không" không tính (trùng từ phủ định). Phân số "sáu phần bảy" -> 6, 7."""
    t = re.sub(r"[,;:.!?…]+", " · ", str(text or "").lower())     # dấu câu ngắt số: "âm mười, hai vế"
    t = " " + re.sub(r"[^\w\s%·]", " ", t) + " "
    t = re.sub(r"(\d+)", r" \1 ", t)          # "3x" -> " 3 x"
    t = re.sub(r"\s+", " ", t)
    for c in CONTEXT:                         # "mười hai vế phải": "hai" thuộc số mười hai, không phải "hai vế"
        t = re.sub(r"(?<!mười)(?<!mươi)(?<!trăm)(?<!linh)(?<!lẻ) " + re.escape(c) + " ", " · ", t)
    words = t.split()
    ph = _phrases()
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        hit = None
        if w.isdecimal():
            hit = (1, int(w))
        else:
            for seq, v in ph:
                if v != 0 and words[i:i + len(seq)] == seq:
                    hit = (len(seq), v)
                    break
        if hit:
            i += hit[0]
            v = hit[1]
            # số lớn: "mười nghìn không trăm linh một", "một triệu không trăm linh sáu nghìn không trăm linh chín"
            total, grp = 0, v
            while i < len(words) and words[i] in ("nghìn", "ngàn", "triệu"):
                scale = 1000000 if words[i] == "triệu" else 1000
                total += grp * scale
                grp = 0
                i += 1
                if words[i:i + 2] == ["không", "trăm"]:
                    i += 2
                    if i < len(words) and words[i] in ("linh", "lẻ"):
                        i += 1
                for seq, w in ph:
                    if w != 0 and words[i:i + len(seq)] == seq:
                        grp = w
                        i += len(seq)
                        break
            v = total + grp
            if i < len(words) and words[i] in COUNT_NOUNS:
                continue
            out.append(v)
        else:
            i += 1
    return out


def _numbers_in(s: str) -> set:
    out = set()
    for m in re.findall(r"\d+(?:\.\d+)?", _norm(s)):
        v = sp.nsimplify(m)
        out.add(v)
    return out


def _value_numbers(v) -> set:
    v = sp.nsimplify(v)
    out = {abs(v)}
    if v.is_Rational and not v.is_Integer:
        out |= {abs(v.p), v.q}
    return out


# ---------------------------------------------------------------- kiểm cả kịch bản

def check_script(sc: dict) -> list[dict]:
    issues: list[dict] = []

    def add(level, where, msg):
        issues.append({"level": level, "where": where, "msg": msg})

    prob = (sc.get("problem") or {}).get("math", "")
    try:
        rel0 = relation(prob)
    except MathError as e:
        add("error", "problem", str(e))
        return issues
    if not isinstance(rel0, sp.core.relational.Relational):
        _check_expr(sc, rel0, add)          # biểu thức (hằng đẳng thức, rút gọn phân thức)
        return issues
    names = (sc.get("problem") or {}).get("unknowns") or []
    var = sp.Symbol(names[0]) if names else None
    syms = sorted(rel0.free_symbols, key=lambda x: x.name)
    if var is None:
        if len(syms) != 1:
            add("error", "problem", f"Đề phải có đúng 1 ẩn (thấy: {', '.join(map(str, syms)) or 'không có'})")
            return issues
        var = syms[0]
    elif var not in rel0.free_symbols:
        add("error", "problem", f"Ẩn {var} không có trong đề")
        return issues
    try:
        truth = solution_set(prob, var)
    except MathError as e:
        add("error", "problem", str(e))
        return issues

    # đáp án
    ans = sc.get("answer") or {}
    ans_m = ans.get("math") if isinstance(ans, dict) else ans
    if ans_m:
        try:
            if not same_set(answer_set(str(ans_m), var), truth):
                add("error", "answer", f"Đáp án {ans_m} sai — nghiệm đúng: {sp.pretty(truth, use_unicode=True)}")
        except MathError as e:
            add("error", "answer", str(e))
    af = (sc.get("answer_first") or {}).get("answer")
    if af:
        try:
            if not same_set(answer_set(str(af), var), truth):
                add("error", "answer_first", f"Đáp án chốt trước ({af}) không khớp đề")
        except MathError as e:
            add("error", "answer_first", str(e))

    # số đẹp
    if isinstance(truth, sp.FiniteSet):
        for v in truth:
            v = sp.nsimplify(v)
            if not v.is_Rational:
                add("warn", "answer", f"Nghiệm {v} không phải số hữu tỉ — khó cho video")
            elif v.q > 5:
                add("warn", "answer", f"Nghiệm {v} có mẫu {v.q} > 5 — không “đẹp”")
            elif abs(v) > 100:
                add("warn", "answer", f"Nghiệm {v} quá lớn")
    for n in _numbers_in(prob):
        if n > MAX_COEF:
            add("warn", "problem", f"Số {n} quá lớn cho video ngắn")

    allowed = set()
    for s in _all_math(sc):
        try:
            allowed |= _numbers_in(s)
        except MathError:
            pass
    if isinstance(truth, sp.FiniteSet):
        for v in truth:
            allowed |= _value_numbers(v)

    # điều kiện xác định của ĐỀ: sau khi khử mẫu (ẩn ở mẫu) bước mới có thể thêm nghiệm làm mẫu bằng 0 — so tập nghiệm
    # của bước TRÊN tập xác định của đề (bước "x = 1" rồi loại vẫn đúng). Bước sai cố ý so trên R.
    poles = set()
    try:
        for side in (rel0.lhs, rel0.rhs):
            for t in sp.preorder_traversal(side):
                if isinstance(t, sp.Pow) and t.exp.is_negative and t.base.has(var):
                    poles |= {r for r in sp.solveset(t.base, var, domain=sp.S.Reals)}
    except Exception:       # noqa: BLE001
        poles = set()
    dom = sp.FiniteSet(*poles) if poles else sp.S.EmptySet

    # từng bước
    for scn in sc.get("scenes") or []:
        steps = scn.get("steps") or []
        by_id = {}
        last_ok = None
        for st in steps:
            sid = st.get("id") or "?"
            m = st.get("math", "")
            by_id[sid] = st
            try:
                sset = solution_set(m, var)
            except MathError as e:
                add("error", sid, str(e))
                continue
            if var not in relation(m).free_symbols and st.get("kind") not in ("mistake", "wrong"):
                add("error", sid, f"Bước “{m}” mất ẩn {var}")
                continue
            if st.get("kind") == "wrong":       # "Tìm chỗ sai": lời giải sai chiếu như thật — phải KHÁC đề
                if same_set(sset, truth):
                    add("error", sid, f"Bước “sai” “{m}” lại đúng — không dùng làm lời giải sai được")
                if isinstance(sset, sp.FiniteSet):
                    for v in sset:
                        allowed |= _value_numbers(v)
                allowed |= _numbers_in(m) | {sp.Integer(1)}       # "nhân với âm một" khi giải tiếp theo cái sai
                continue
            if st.get("kind") == "mistake":
                src = by_id.get(st.get("from")) if st.get("from") else last_ok
                if src is None:
                    add("error", sid, "Bước sai cố ý phải có bước xuất phát (from)")
                    continue
                if same_set(sset, truth):
                    add("error", sid, f"Bước “sai” này lại ĐÚNG (cùng nghiệm với đề) — không dùng làm bẫy được")
                res = st.get("result")
                if res:
                    try:
                        if not same_set(answer_set(str(res), var), sset):
                            add("error", sid, f"Kết quả của bước sai ({res}) không khớp: bước đó cho "
                                              f"{sp.pretty(sset, use_unicode=True)}")
                    except MathError as e:
                        add("error", sid, str(e))
                    if isinstance(sset, sp.FiniteSet):
                        for v in sset:
                            allowed |= _value_numbers(v)
                continue
            if poles:
                sset = sp.Complement(sset, dom)
            if not same_set(sset, truth):
                add("error", sid, f"Bước “{m}” KHÔNG tương đương đề (nghiệm {sp.pretty(sset, use_unicode=True)}, "
                                  f"đúng phải là {sp.pretty(truth, use_unicode=True)})")
            last_ok = st
        ok_steps = [s for s in steps if s.get("kind") not in ("mistake", "wrong")]
        if ok_steps:
            try:
                if not is_final_form(ok_steps[-1].get("math", ""), var) and isinstance(truth, sp.FiniteSet)                         and len(truth) == 1:          # 2 nghiệm: bước cuối là phương trình tích + ghi chú S
                    add("warn", ok_steps[-1].get("id") or "?", "Bước cuối chưa ở dạng đáp án (x = số)")
            except MathError:
                pass
        chk = scn.get("check") or {}
        sub = chk.get("substitute") or {}
        if sub:
            try:
                l, r, rr = split_rel(prob)
                vals = {sp.Symbol(k): sp.nsimplify(expr(str(v))) for k, v in sub.items()}
                a, b = expr(l).subs(vals), expr(rr).subs(vals)
                holds = bool(relation(prob).subs(vals))
                if not holds:
                    add("error", "check", f"Thử lại sai: vế trái {a}, vế phải {b}")
                allowed |= _value_numbers(a) | _value_numbers(b) | {abs(v) for v in vals.values()}
            except Exception as e:      # noqa: BLE001
                add("error", "check", f"Không thử lại được: {e}")

    _check_say(sc, allowed, add)
    hook = sc.get("hook") or ""
    if hook and isinstance(truth, sp.FiniteSet) and len(truth) == 1:
        v = sp.nsimplify(list(truth)[0])
        if v.is_Integer and int(v) in spoken_numbers(hook) and sp.Integer(abs(int(v))) not in _numbers_in(prob):
            add("warn", "hook", f"Câu mở có thể lộ đáp án ({v})")
    return issues


def _check_say(sc: dict, allowed: set, add) -> None:
    # lời đọc
    texts = [("hook", sc.get("hook")), ("outro", (sc.get("outro") or {}).get("say"))]
    for scn in sc.get("scenes") or []:
        for st in scn.get("steps") or []:
            texts.append((st.get("id") or "?", st.get("say")))
            texts.append((st.get("id") or "?", st.get("label")))
        texts.append(("check", (scn.get("check") or {}).get("say")))
    for where, tx in texts:
        if not tx:
            continue
        for n in spoken_numbers(tx):
            if n != 0 and sp.Integer(n) not in allowed:            # 0: "≥ 0", "x = 0" — luôn được
                add("warn", where, f"Lời có số {n} không có trong bài: “{tx[:80]}”")


def same_expr(a, b, tries: int = 20) -> bool:
    """2 biểu thức bằng nhau (trên tập xác định chung): simplify(a − b) = 0 VÀ thử 20 bộ số hữu tỉ ngẫu nhiên (bắt lỗi
    simplify). Chỗ mẫu bằng 0 bỏ qua."""
    import random
    try:
        if sp.simplify(a - b) != 0:
            return False
    except Exception:       # noqa: BLE001
        return False
    syms = sorted((a.free_symbols | b.free_symbols), key=lambda x: x.name)
    rng = random.Random(7)
    ok = 0
    for _ in range(tries * 3):
        vals = {x: sp.Rational(rng.randint(-40, 40), rng.randint(1, 7)) for x in syms}
        try:
            va, vb = a.subs(vals), b.subs(vals)
        except Exception:   # noqa: BLE001
            continue
        if not (va.is_finite and vb.is_finite) or va.has(sp.zoo, sp.nan) or vb.has(sp.zoo, sp.nan):
            continue
        if sp.simplify(va - vb) != 0:
            return False
        ok += 1
        if ok >= tries or not syms:
            break
    return True


def _check_expr(sc: dict, e0, add) -> None:
    """Kịch bản biến đổi BIỂU THỨC: mỗi bước đúng = đề (cùng giá trị trên tập xác định), bước sai cố ý phải KHÁC,
    đáp án = bước cuối = đề, thử lại bằng thay số đúng."""
    prob = (sc.get("problem") or {}).get("math", "")
    for n in _numbers_in(prob):
        if n > 99999:
            add("warn", "problem", f"Số {n} quá lớn cho video ngắn")
    allowed = set()
    for s_ in _all_math(sc):
        try:
            allowed |= _numbers_in(s_)
        except MathError:
            pass
    ans = sc.get("answer") or {}
    ans_m = ans.get("math") if isinstance(ans, dict) else ans
    for where, a in (("answer", ans_m), ("answer_first", (sc.get("answer_first") or {}).get("answer"))):
        if not a:
            continue
        try:
            if not same_expr(expr(str(a)), e0):
                add("error", where, f"Đáp án {a} không bằng đề")
            allowed |= _numbers_in(str(a))
        except MathError as e:
            add("error", where, str(e))
    for scn in sc.get("scenes") or []:
        steps = scn.get("steps") or []
        last_ok = None
        for st in steps:
            sid = st.get("id") or "?"
            m = st.get("math", "")
            try:
                e = relation(m)
            except MathError as err:
                add("error", sid, str(err))
                continue
            if isinstance(e, sp.core.relational.Relational):
                add("error", sid, f"Bước “{m}” phải là biểu thức (không có dấu = / <)")
                continue
            if st.get("kind") == "wrong":
                if same_expr(e, e0):
                    add("error", sid, f"Bước “sai” “{m}” lại đúng — không dùng làm lời giải sai được")
                continue
            if st.get("kind") == "mistake":
                if last_ok is None:
                    add("error", sid, "Bước sai cố ý phải có bước xuất phát")
                elif same_expr(e, e0):
                    add("error", sid, "Bước “sai” này lại ĐÚNG (bằng đề) — không dùng làm bẫy được")
                if st.get("result"):
                    try:
                        allowed |= _numbers_in(str(st["result"]))
                        if not same_expr(expr(str(st["result"])), e):
                            add("error", sid, f"Kết quả của bước sai ({st['result']}) không khớp bước đó")
                    except MathError as err:
                        add("error", sid, str(err))
                continue
            if not same_expr(e, e0):
                add("error", sid, f"Bước “{m}” KHÔNG bằng đề")
            last_ok = st
        chk = scn.get("check") or {}
        sub = chk.get("substitute") or {}
        if sub and last_ok is not None:
            try:
                vals = {sp.Symbol(k): sp.nsimplify(expr(str(v))) for k, v in sub.items()}
                a, b = e0.subs(vals), expr(last_ok["math"]).subs(vals)
                if a.has(sp.zoo, sp.nan) or sp.simplify(a - b) != 0:
                    add("error", "check", f"Thử lại sai: đề ra {a}, kết quả ra {b}")
                allowed |= _value_numbers(a) | _value_numbers(b) | {abs(v) for v in vals.values()}
            except Exception as e:      # noqa: BLE001
                add("error", "check", f"Không thử lại được: {e}")
    for x in list(allowed):
        if isinstance(x, sp.Integer) or (isinstance(x, sp.Rational) and x.q == 1):
            allowed.add(sp.Integer(int(x) ** 2))                # "ba bình phương bằng chín"
    _check_say(sc, allowed, add)


def _all_math(sc: dict) -> list[str]:
    out = [(sc.get("problem") or {}).get("math", "")]
    for scn in sc.get("scenes") or []:
        for st in scn.get("steps") or []:
            out.append(st.get("math", ""))
            if st.get("result"):
                out.append(str(st["result"]))
    return [s for s in out if s]


def errors(issues: list[dict]) -> list[dict]:
    return [i for i in issues if i["level"] == "error"]
