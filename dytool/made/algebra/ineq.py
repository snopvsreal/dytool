"""Sinh đề BẤT PHƯƠNG TRÌNH bậc nhất 1 ẩn theo chủ đề (Mode B) — docs/math-video-plan.md, sau Phase 1.

Dựng ngược như linear.py: mượn bộ dựng đề phương trình (`linear._build`, nghiệm chốt trước, số đẹp) làm "mốc", đổi
dấu = thành < > ≤ ≥, có khi đảo 2 vế (để hệ số của ẩn sau khi chuyển vế ra ÂM — chỗ bẫy kinh điển "chia số âm quên đổi
chiều"), rồi để bộ giải từng bước `solve.solve` lo các bước + bước sai + thử lại + trục số. Mọi số do Python tính, kịch
bản qua mathcheck.

Mã đề như seed bản đồ: "I" + mức + dạng + bẫy + "-" + seed, vd "IB2R-551203" (I = bất phương trình). ĐỪNG đổi thứ tự rút
số ngẫu nhiên (tăng GEN_VERSION nếu buộc phải đổi).
"""
from __future__ import annotations

import random
import re

from .. import mathcheck as mc
from . import linear as L
from . import solve as S

KINDS = {
    "bpt_ax_b": "ax + b < c",
    "bpt_ax_cx": "ax + b > cx + d",
    "bpt_paren": "a(x + b) ≤ cx + d",
    "bpt_frac": "x/a + b ≥ c",
}
BASE = {"bpt_ax_b": "ax_b_c", "bpt_ax_cx": "ax_b_cx_d", "bpt_paren": "paren_x", "bpt_frac": "frac"}
LEVEL_KINDS = {"mat_goc": ["bpt_ax_b", "bpt_ax_cx"], "co_ban": ["bpt_ax_b", "bpt_ax_cx", "bpt_paren"],
               "kha": ["bpt_ax_cx", "bpt_paren", "bpt_frac"]}
TRAPS = {k: S.TRAPS[k] for k in ("quen_doi_chieu", "quen_doi_dau", "nhan_thieu", "quen_nhan_mau")}
KIND_TRAPS = {"bpt_ax_b": ["quen_doi_chieu", "quen_doi_dau"], "bpt_ax_cx": ["quen_doi_chieu", "quen_doi_dau"],
              "bpt_paren": ["quen_doi_chieu", "nhan_thieu", "quen_doi_dau"],
              "bpt_frac": ["quen_nhan_mau", "quen_doi_chieu", "quen_doi_dau"]}
RELS = ["<", ">", "<=", ">="]

GEN_VERSION = 1
KIND_CODE = {k: str(i + 1) for i, k in enumerate(KINDS)}
TRAP_CODE = {"quen_doi_chieu": "R", "quen_doi_dau": "D", "nhan_thieu": "N", "quen_nhan_mau": "M", None: "0"}


class GenError(L.GenError):
    pass


def is_kind(kind: str | None) -> bool:
    return bool(kind) and (kind in KINDS or kind == "bpt")


def make(kind: str | None = None, level: str = "co_ban", seed: int | None = None, trap: str | None = None,
         mistake: bool = True, tries: int = 300) -> dict:
    if level not in L.LEVELS:
        level = "co_ban"
    if seed is None:
        seed = random.randrange(100000, 1000000)
    r0 = random.Random(f"bpt:{seed}")
    kind = kind if kind in KINDS else r0.choice(LEVEL_KINDS[level])
    traps = KIND_TRAPS[kind]
    if trap not in traps:
        trap = r0.choice(traps) if mistake else None
    if not mistake:
        trap = None
    last = None
    for k in range(tries):
        r = random.Random(f"bpt:{seed}:{k}")
        try:
            b = L._build(BASE[kind], level, r, None)
        except L.GenError as e:
            last = str(e)
            continue
        if b["x"].denominator != 1 and level != "kha":
            last = "nghiệm phân số"
            continue
        rel = r.choice(RELS)
        l, _, rr = mc.split_rel(b["steps"][0]["math"])
        # quên đổi chiều cần hệ số ÂM ở bước cuối: đảo 2 vế cho ẩn sang vế phải (chuyển vế về trái thành −kx)
        swap = r.random() < (0.85 if trap == "quen_doi_chieu" else 0.35)
        text = f"{rr} {S.FLIP[rel]} {l}" if swap else f"{l} {rel} {rr}"
        try:
            sc = S.solve(text, trap=trap, mistake=bool(trap))
        except S.SolveError as e:
            last = str(e)
            continue
        if trap and sc["source_meta"].get("focus_mistake") != trap:
            last = "không có bẫy đó"
            continue
        nums = [abs(v) for st in sc["scenes"][0]["steps"] for v in mc._numbers_in(st["math"])]
        if nums and max(nums) > 200:
            last = "số quá lớn"
            continue
        meta = sc["source_meta"]
        meta.update(kind=kind, level=level, generator="template", seed=seed, code=code(level, kind, trap, seed),
                    gen_version=GEN_VERSION, tags=[KINDS[kind]] + ([TRAPS[trap]] if trap else []))
        meta.pop("input", None)
        sc["mode"] = "topic"
        return sc
    raise GenError(f"Không sinh được đề dạng {KINDS[kind]} ({last})")


def code(level: str, kind: str, trap: str | None, seed: int) -> str:
    return f"I{L.LEVEL_CODE[level]}{KIND_CODE[kind]}{TRAP_CODE.get(trap, '0')}-{seed}"


def parse_code(text: str) -> dict | None:
    t = (text or "").strip().upper().replace(" ", "")
    m = re.fullmatch(r"I([MBK])(\d)([A-Z0])-(\d{1,12})", t)
    if not m:
        return None
    lv = {v: k for k, v in L.LEVEL_CODE.items()}.get(m.group(1))
    kd = {v: k for k, v in KIND_CODE.items()}.get(m.group(2))
    tr_map = {v: k for k, v in TRAP_CODE.items()}
    if not lv or not kd or m.group(3) not in tr_map:
        return None
    tr = tr_map[m.group(3)]
    if tr is not None and tr not in KIND_TRAPS[kd]:
        return None
    return {"level": lv, "kind": kd, "trap": tr, "mistake": tr is not None, "seed": int(m.group(4))}


def from_code(text: str) -> dict:
    c = parse_code(text)
    if c is None:
        raise GenError(f"Mã đề “{text}” không đúng dạng (vd IB2R-551203)")
    return make(c["kind"], c["level"], seed=c["seed"], trap=c["trap"], mistake=c["mistake"])
