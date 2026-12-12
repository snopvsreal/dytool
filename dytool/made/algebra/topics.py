"""Cửa chung cho các chuyên đề "Giải toán hoạt họa" theo chủ đề (Mode B) và đề có sẵn (Mode A):
phương trình bậc nhất (linear.py), bất phương trình (ineq.py), hằng đẳng thức (identity.py), rút gọn phân thức
(fraction.py). Dạng nhóm "bpt" / "hdt" / "pt" = tự chọn kiểu trong chuyên đề. Mã đề: chữ đầu I = bất phương trình,
H = hằng đẳng thức, R = phân thức, còn lại = phương trình."""
from __future__ import annotations

import re

from .. import mathcheck as mc
from . import fraction, identity, ineq, linear, minmax, quadratic, rational_eq, solve

KINDS = {**linear.KINDS, **ineq.KINDS, **identity.KINDS, **fraction.KINDS, **minmax.KINDS, **rational_eq.KINDS, **quadratic.KINDS}
TRAPS = {**solve.TRAPS, **identity.TRAPS, **fraction.TRAPS, **minmax.TRAPS, **rational_eq.TRAPS, **quadratic.TRAPS}
GenError = linear.GenError
GROUPS = [("Phương trình", "", linear.KINDS), ("Bất phương trình", "bpt", ineq.KINDS),
          ("Hằng đẳng thức", "hdt", identity.KINDS), ("Rút gọn phân thức", "pt", fraction.KINDS),
          ("Giá trị nhỏ nhất / lớn nhất", "mm", minmax.KINDS), ("Ẩn ở mẫu", "qe", rational_eq.KINDS),
          ("Bậc hai đưa về tích", "qd", quadratic.KINDS)]
TRAP_GROUPS = [("Phương trình · bất phương trình", "", solve.TRAPS), ("Hằng đẳng thức", "hdt", identity.TRAPS),
               ("Phân thức", "pt", fraction.TRAPS), ("Giá trị nhỏ nhất / lớn nhất", "mm", minmax.TRAPS),
               ("Ẩn ở mẫu", "qe", rational_eq.TRAPS), ("Bậc hai đưa về tích", "qd", quadratic.TRAPS)]
GROUP_ALL = {"": "Phương trình: tự chọn", "bpt": "Bất phương trình: tự chọn", "hdt": "Hằng đẳng thức: tự chọn",
             "pt": "Phân thức: tự chọn", "mm": "Nhỏ nhất / lớn nhất: tự chọn",
             "qe": "Ẩn ở mẫu: tự chọn", "qd": "Bậc hai: tự chọn"}


def module_of(kind: str | None):
    k = kind or ""
    if ineq.is_kind(k):
        return ineq
    if k == "hdt" or k in identity.KINDS:
        return identity
    if k == "pt" or k in fraction.KINDS:
        return fraction
    if k == "mm" or k in minmax.KINDS:
        return minmax
    if k == "qe" or k in rational_eq.KINDS:
        return rational_eq
    if k == "qd" or k in quadratic.KINDS:
        return quadratic
    return linear


def traps_of(kind: str | None) -> dict:
    return module_of(kind).TRAPS


def make(kind: str | None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True) -> dict:
    m = module_of(kind)
    k = None if kind in ("bpt", "hdt", "pt", "mm", "qe", "qd", "", None) else kind
    return m.make(k, level, seed=seed, trap=trap if trap in m.TRAPS else None, mistake=mistake)


def _mod_code(text: str):
    t = (text or "").strip().upper()
    return {"I": ineq, "H": identity, "R": fraction, "G": minmax, "Q": rational_eq, "D": quadratic}.get(t[:1], linear)


def _spot_code(text: str) -> str | None:
    """Mã "Tìm chỗ sai" = "S" + mã đề thường (vd SHB1N-12)."""
    t = (text or "").strip().upper()
    return t[1:] if t.startswith("S") and len(t) > 3 else None


def parse_code(text: str) -> dict | None:
    inner = _spot_code(text)
    if inner:
        c = _mod_code(inner).parse_code(inner)
        return dict(c, spot=True) if c else None
    return _mod_code(text).parse_code(text)


def from_code(text: str) -> dict:
    inner = _spot_code(text)
    if inner:
        from . import spot
        return spot.transform(_mod_code(inner).from_code(inner))
    return _mod_code(text).from_code(text)


def solve_text(text: str, trap: str | None = None, mistake: bool = True) -> dict:
    """Đề có sẵn: có dấu = / < … -> giải phương trình / bất phương trình; phân thức -> rút gọn phân thức; biểu thức còn
    lại -> hằng đẳng thức (khai triển / tính nhanh / phân tích nhân tử / rút gọn)."""
    if re.match(r"\s*(min|max|gtnn|gtln|tìm\s*giá\s*trị|giá\s*trị|nhỏ\s*nhất|lớn\s*nhất)", text or "", re.I):
        t = re.sub(r"(?i)^\s*tìm\s*", "", text.strip())
        t = re.sub(r"(?i)^giá\s*trị\s*", "", t)
        t = re.sub(r"(?i)\s*của\s*(biểu\s*thức\s*)?", " ", t, count=1)
        head = "max " if re.match(r"(?i)\s*(max|gtln|lớn)", t) else "min "
        t = re.sub(r"(?i)^\s*(min|max|gtnn|gtln|nhỏ\s*nhất|lớn\s*nhất)\s*[:]?\s*", "", t)
        t = solve.normalize(t.replace("A =", "").replace("A=", ""), allow_expr=True)
        return minmax.solve_text(head + t.replace("**", "^"), trap=trap, mistake=mistake)
    s = solve.normalize(text, allow_expr=True)
    if mc.split_rel(s)[1] is not None:
        if rational_eq.has_x_denominator(s):
            return rational_eq.solve_text(s, trap=trap, mistake=mistake)
        if quadratic.is_quadratic(s):
            return quadratic.solve_text(s, trap=trap, mistake=mistake)
        return solve.solve(text, trap=trap, mistake=mistake)
    s = s.replace("**", "^")
    if fraction.is_fraction(s):
        return fraction.solve_text(s, trap=trap, mistake=mistake)
    return identity.solve_text(s, trap=trap, mistake=mistake)
