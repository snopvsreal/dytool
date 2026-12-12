"""KIỂU VIDEO "TÌM CHỖ SAI" — ý tưởng mới đêm 12/12 (docs/math-video-plan.md). Dùng lại MỌI chuyên đề có bẫy:

  đề → các bước đúng tới bước X → bước SAI chiếu như thật (kind "wrong", không đóng dấu) → làm tiếp theo cái sai tới
  đáp án sai → đếm ngược "Lời giải này sai ở một bước. Bạn tìm ra chưa?" → "Hết giờ!" → quay lại bước X → dòng sai
  gạch + dấu SAI (kind "mistake" như video thường) → giải tiếp cho đúng → thử lại.
Toán vẫn do bộ sinh đề của chuyên đề + mathcheck kiểm (bước "wrong" phải KHÁC đề). Không AI.
"""
from __future__ import annotations

import copy

from .. import mathcheck as mc

HOOK = "Lời giải này có chỗ sai. Bạn tìm ra trong ba giây không?"
TEASE = "Lời giải này sai ở bước nào? Bạn tìm ra chưa?"
LEAD = "Đáp án đây!"


def _continue_wrong(math: str) -> list[dict]:
    """Làm tiếp theo dòng sai cho tới đáp án sai (phương trình / bất phương trình bậc nhất). Không làm được -> []."""
    from . import solve as SV
    try:
        rel = mc.relation(math)
    except mc.MathError:
        return []
    if not hasattr(rel, "lhs"):
        return []
    try:
        var = sorted(rel.free_symbols, key=lambda s: s.name)
        if len(var) != 1 or mc.is_final_form(math, var[0]):
            return []
        sc = SV.solve(math, mistake=False)
    except Exception:       # noqa: BLE001 — dòng sai không giải tiếp được (vd mất ẩn): dừng ở dòng sai
        return []
    return [{k: v for k, v in st.items() if k in ("math", "label", "say")} for st in sc["scenes"][0]["steps"][1:]]


def transform(sc: dict) -> dict:
    """Kịch bản thường (có bước sai cố ý) -> kịch bản "Tìm chỗ sai". Không có bước sai -> trả nguyên."""
    out = copy.deepcopy(sc)
    scn = out["scenes"][0]
    steps = scn["steps"]
    mi = next((i for i, s in enumerate(steps) if s.get("kind") == "mistake"), None)
    if mi is None:
        return out
    mis = steps[mi]
    src_i = next(i for i, s in enumerate(steps) if s["id"] == mis.get("from")) if mis.get("from") else mi - 1
    before = [s for s in steps[:src_i + 1] if s.get("kind") != "mistake"]
    after = [s for s in steps[mi + 1:] if s.get("kind") != "mistake"]
    wrong = [{"math": mis["math"], "label": "Biến đổi",          # nhãn trung tính: nhãn thật lộ chỗ sai
              "say": f"Tiếp theo: {_plain(mis)}."}]
    wrong += _continue_wrong(mis["math"])
    for w in wrong:
        w["kind"] = "wrong"
    src = steps[src_i]
    back = {"math": src["math"], "label": "Quay lại bước này",
            "say": "Cùng xem lại nhé. Lời giải đúng tới đây."}
    if src.get("note"):
        back["note"] = src["note"]
    reveal = dict(mis, label="Sai ở đây!", stamp="SAI")
    new = [dict(s) for s in before] + wrong + [back, reveal] + [dict(s) for s in after]
    for i, s in enumerate(new):
        old = s.get("id")
        s["id"] = f"s{i}"
        if s is reveal:
            s["from"] = new[i - 1]["id"]
    scn["steps"] = new
    last_wrong = new[len(before) + len(wrong) - 1]["id"]
    out.setdefault("options", {})["countdown"] = dict((out["options"].get("countdown") or {}), on=True,
                                                      after=last_wrong, tease=TEASE, lead=LEAD)
    out["options"]["style"] = "spot"
    out["hook"] = HOOK
    meta = out.setdefault("source_meta", {})
    meta["style"] = "spot"
    if meta.get("code"):
        meta["code"] = "S" + meta["code"]
    cap = out.get("caption") or ""
    out["caption"] = "Tìm chỗ sai: " + cap.split(" — ")[0] + " — sai ở bước nào? " + \
        " ".join(w for w in cap.split() if w.startswith("#"))
    return out


def _plain(st: dict) -> str:
    """Lời đọc dòng sai, bỏ phần "Khoan! Nhiều bạn làm thế này:" / lời giải thích."""
    from . import speak as S
    try:
        return S.expr(st["math"])
    except Exception:       # noqa: BLE001
        return st["math"]


def is_code(text: str) -> bool:
    t = (text or "").strip().upper()
    return t.startswith("S") and len(t) > 2
