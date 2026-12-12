"""Các DẠNG video toán của dytool Create (ngoài "Tìm quy luật dãy số" ở puzzles.py).

Nguyên tắc (người dùng 2026-12-10: "AI CLI chỉ để lấy ý tưởng, video vẫn dùng backend"): đề, lời đọc, đáp án đều do
PYTHON sinh theo khuôn của từng dạng; `verify_*` tính lại đáp án bằng cách KHÁC (vét cạn / mô phỏng / eval biểu thức)
— sai thì không dựng. Ý tưởng của AI (ideas.py) chỉ chọn dạng + kiểu + "chủ đề" (tên người, con vật, đồ vật — lọc theo
danh sách cho phép) + câu mở đầu không có chữ số.

Mô hình "bảng" (board.py vẽ):
- phần tử {id, zone: "q" (đề — hiện ngay đầu video) | "s" (lời giải — hiện theo lời đọc), type: "text" | "para"
  (đoạn văn tự xuống dòng) | "eq" (dãy token: hình khối + chữ), text / tokens, size, color, weight, answer}
- bước {say, show: [id…]} như puzzles.py; phần tử "ans" = đáp án (nảy lên + tiếng ding).
"""
from __future__ import annotations

import itertools
import random
import re

from . import puzzles

C_Q = "#F4F4F2"
C_A = "#5BD7FF"
C_B = "#FFD54A"
C_C = "#8BE38F"
C_P = "#FF8FC4"
C_ANS = puzzles.C_ANS

OUTROS = puzzles.OUTROS
from .algebra import linear as _lin  # noqa: E402
from .algebra import ineq as _ineq  # noqa: E402
from .algebra import identity as _idt  # noqa: E402
from .algebra import fraction as _frc  # noqa: E402
from .algebra import minmax as _mm  # noqa: E402
from .algebra import rational_eq as _qe  # noqa: E402
from .algebra import quadratic as _qd  # noqa: E402

LEVELS = puzzles.LEVELS


class _P:
    """Gom phần tử + bước cho 1 đề dạng bảng."""

    def __init__(self, fmt: str, kind: str, title: str, ask: str = ""):
        self.fmt, self.kind, self.title, self.ask = fmt, kind, title, ask
        self.els: list[dict] = []
        self.steps: list[dict] = []
        self._n = 0

    def q(self, text: str, size: int = 96, color: str = C_Q, weight: str = "Bold", type_: str = "text", **kw) -> str:
        return self._add("q", type_, text=text, size=size, color=color, weight=weight, **kw)

    def s(self, text: str, size: int = 62, color: str = C_Q, weight: str = "Bold", **kw) -> str:
        return self._add("s", "text", text=text, size=size, color=color, weight=weight, **kw)

    def eq(self, zone: str, tokens: list, size: int = 86, **kw) -> str:
        return self._add(zone, "eq", tokens=tokens, size=size, **kw)

    def ans(self, text: str, size: int = 92) -> str:
        self.els.append({"id": "ans", "zone": "s", "type": "text", "text": text, "size": size, "color": C_ANS,
                         "weight": "ExtraBold", "answer": True})
        return "ans"

    def _add(self, zone: str, type_: str, **kw) -> str:
        eid = f"{zone}{self._n}"
        self._n += 1
        self.els.append({"id": eid, "zone": zone, "type": type_, **kw})
        return eid

    def say(self, text: str, show=()) -> None:
        self.steps.append({"say": text, "show": list(show)})

    def problem(self, rng: random.Random, sentences: list[str]) -> None:
        """Đề dài (toán đố): đề hiện ĐỦ ngay khung đầu (như kênh toán tham khảo), giọng đọc câu mở gây tò mò rồi đọc
        từng câu đề; đề giữ nguyên suốt lúc giải -> đếm ngược sau câu hỏi (count_after) -> lời giải.
        Đã bỏ: thẻ Tóm tắt, màn thẻ mở đầu riêng (người dùng 2026-12-10 / 12-11)."""
        for i, t in enumerate(sentences):
            last = i == len(sentences) - 1
            self.els.append({"id": f"qs{i}", "zone": "q", "type": "para", "text": t, "size": 54,
                             "color": C_A if last else C_Q, "weight": "Bold" if last else "SemiBold", "hl": True})
        # câu mở + cả đề = 1 lần đọc: đọc từng câu riêng thì câu nào cũng lên giọng / hạ giọng như lấy hơi lại
        # (người dùng 2026-12-11 "hết dòng là giọng đọc lại như kiểu lấy hơi")
        self.say(" ".join([rng.choice(W_HOOKS)] + sentences))
        self.count_after = len(self.steps) - 1

    def out(self, name: str, rule: str, level: str, answer, key: str, cover_q: str = "") -> dict:
        return {"format": self.fmt, "kind": self.kind, "name": name, "rule": rule, "level": level,
                "title": self.title, "ask": self.ask, "answer": answer, "els": self.els, "steps": self.steps,
                "key": key, "cover_q": cover_q, "count_after": getattr(self, "count_after", 0)}


# =====================================================================================================================
#  MẸO TÍNH NHẨM
# =====================================================================================================================

M_HOOKS = [
    "Phép tính này bấm máy cũng mất vài giây, nhưng có một mẹo tính nhẩm chỉ mất ba giây. Bạn thử tính trước xem!",
    "Học sinh giỏi toán tính bài này trong nháy mắt. Bạn có tính nhẩm được không?",
    "Đừng đặt tính nhé! Thử nhẩm trong đầu xem bạn ra bao nhiêu.",
    "Mẹo tính nhẩm mà ở trường ít khi dạy. Bạn thử tính nhanh xem!",
]


def _pad2(x: int) -> str:
    return f"{x:02d}"


def m_x11(rng: random.Random, level: str) -> dict:
    carry = level == "hard" or (level != "easy" and rng.random() < 0.6)
    while True:
        a, b = rng.randint(1, 9), rng.randint(0, 9)
        if (a + b >= 10) == carry and not (a == b):
            break
    n, s = 10 * a + b, a + b
    ans = n * 11
    p = _P("mental", "x11", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n} × 11 = ?", 120)
    p.say(rng.choice(M_HOOKS))
    l1 = p.s(f"{a}   _   {b}", 80, C_A)
    p.say(f"Nhân một số có hai chữ số với 11, ta tách hai chữ số ra hai bên: {a} và {b}.", [l1])
    l2 = p.s(f"{a} + {b} = {s}", 66, C_B)
    if s < 10:
        p.say(f"Ở giữa, ta viết tổng của hai chữ số: {a} cộng {b} bằng {s}.", [l2])
    else:
        l3 = p.s(f"{a} + 1 = {a + 1}   ·   viết {s - 10}", 58, C_C)
        p.say(f"Ở giữa là tổng hai chữ số: {a} cộng {b} bằng {s}. Tổng lớn hơn 9 nên viết {s - 10}, nhớ 1 sang đầu: "
              f"{a} cộng 1 bằng {a + 1}.", [l2, l3])
    p.ans(f"{n} × 11 = {ans}")
    p.say(f"Vậy {n} nhân 11 bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Nhân với 11", "tách 2 chữ số, ở giữa là tổng", "medium" if carry else "easy", ans, f"x11:{n}",
                 f"{n} × 11")


def m_sq5(rng: random.Random, level: str) -> dict:
    a = rng.randint(1, 4) if level == "easy" else rng.randint(5, 9) if level == "medium" else rng.randint(10, 13)
    n = 10 * a + 5
    ans = n * n
    p = _P("mental", "sq5", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n}² = ?", 130)
    p.say(rng.choice(M_HOOKS))
    l1 = p.s(f"{a} × {a + 1} = {a * (a + 1)}", 70, C_A)
    p.say(f"Số tận cùng là 5 bình phương có mẹo rất nhanh. Lấy phần đứng trước số 5 là {a}, nhân với số liền sau nó là "
          f"{a + 1}, được {a * (a + 1)}.", [l1])
    l2 = p.s(f"{a * (a + 1)}  |  25", 76, C_B)
    p.say("Rồi viết thêm 25 vào cuối.", [l2])
    p.ans(f"{n}² = {ans}")
    p.say(f"Vậy {n} bình phương bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Bình phương số tận cùng 5", "a×(a+1) rồi viết 25", level or "medium", ans, f"sq5:{n}", f"{n}²")


def m_x5(rng: random.Random, level: str) -> dict:
    n = 2 * (rng.randint(6, 49) if level == "easy" else rng.randint(50, 499))
    ans = n * 5
    p = _P("mental", "x5", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n} × 5 = ?", 120)
    p.say(rng.choice(M_HOOKS))
    l1 = p.s(f"{n} : 2 = {n // 2}", 70, C_A)
    p.say(f"Nhân với 5 cũng chính là chia đôi rồi nhân 10. {n} chia 2 bằng {n // 2}.", [l1])
    l2 = p.s(f"{n // 2} × 10 = {ans}", 70, C_B)
    p.say(f"Thêm một số 0 vào cuối, được {ans}.", [l2])
    p.ans(f"{n} × 5 = {ans}")
    p.say(f"Vậy {n} nhân 5 bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Nhân với 5", "chia 2 rồi nhân 10", "easy", ans, f"x5:{n}", f"{n} × 5")


def m_x9(rng: random.Random, level: str) -> dict:
    big = level == "hard" or (level == "medium" and rng.random() < 0.5)
    m = 99 if big else 9
    n = rng.randint(13, 98)
    ans = n * m
    p = _P("mental", "x99" if big else "x9", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n} × {m} = ?", 120)
    p.say(rng.choice(M_HOOKS))
    t = m + 1
    l1 = p.s(f"{n} × {t} = {n * t}", 70, C_A)
    p.say(f"Nhân với {m} thì coi như nhân với {t} rồi bớt đi chính nó. {n} nhân {t} bằng {n * t}.", [l1])
    l2 = p.s(f"{n * t} − {n} = {ans}", 70, C_B)
    p.say(f"Rồi trừ đi {n}: {n * t} trừ {n} bằng {ans}.", [l2])
    p.ans(f"{n} × {m} = {ans}")
    p.say(f"Vậy {n} nhân {m} bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out(f"Nhân với {m}", f"nhân {t} rồi trừ chính nó", "medium" if big else "easy", ans, f"x{m}:{n}",
                 f"{n} × {m}")


def m_x25(rng: random.Random, level: str) -> dict:
    n = 4 * (rng.randint(3, 24) if level == "easy" else rng.randint(25, 99))
    ans = n * 25
    p = _P("mental", "x25", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n} × 25 = ?", 120)
    p.say(rng.choice(M_HOOKS))
    l1 = p.s(f"{n} : 4 = {n // 4}", 70, C_A)
    p.say(f"25 là một trăm chia 4. Vậy nhân 25 thì chia 4 rồi nhân 100. {n} chia 4 bằng {n // 4}.", [l1])
    l2 = p.s(f"{n // 4} × 100 = {ans}", 70, C_B)
    p.say(f"Thêm hai số 0, được {ans}.", [l2])
    p.ans(f"{n} × 25 = {ans}")
    p.say(f"Vậy {n} nhân 25 bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Nhân với 25", "chia 4 rồi nhân 100", "medium", ans, f"x25:{n}", f"{n} × 25")


def m_near100(rng: random.Random, level: str) -> dict:
    lo = 95 if level == "easy" else 91
    a, b = rng.randint(lo, 99), rng.randint(lo, 99)
    da, db = 100 - a, 100 - b
    left, pp = a - db, da * db
    ans = a * b
    p = _P("mental", "near100", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{a} × {b} = ?", 120)
    p.say(rng.choice(M_HOOKS))
    l1 = p.s(f"{a} thiếu {da}   ·   {b} thiếu {db}", 58, C_A)
    p.say(f"Cả hai số đều gần 100. {a} còn thiếu {da}, {b} còn thiếu {db} nữa là tròn 100.", [l1])
    l2 = p.s(f"{a} − {db} = {left}", 70, C_B)
    p.say(f"Lấy {a} trừ đi phần thiếu của số kia là {db}, được {left}. Đây là hai chữ số đầu.", [l2])
    l3 = p.s(f"{da} × {db} = {_pad2(pp)}", 70, C_C)
    p.say(f"Nhân hai phần thiếu: {da} nhân {db} bằng {pp}"
          + (f", viết thành hai chữ số là không {pp}." if pp < 10 else ".") + " Đây là hai chữ số cuối.", [l3])
    p.ans(f"{a} × {b} = {ans}")
    p.say(f"Ghép lại, {a} nhân {b} bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Nhân hai số gần 100", "trừ chéo phần thiếu, nhân 2 phần thiếu", "hard" if level == "hard" else
                 "medium", ans, f"near100:{min(a, b)}x{max(a, b)}", f"{a} × {b}")


def m_tens10(rng: random.Random, level: str) -> dict:
    t = rng.randint(1, 9)
    u = rng.choice([1, 2, 3, 4, 6, 7, 8, 9])
    n1, n2 = 10 * t + u, 10 * t + (10 - u)
    left, right = t * (t + 1), u * (10 - u)
    ans = n1 * n2
    p = _P("mental", "tens10", "Mẹo tính nhẩm", "Tính nhanh:")
    p.q(f"{n1} × {n2} = ?", 120)
    p.say(rng.choice(M_HOOKS))
    l0 = p.s(f"cùng hàng chục {t}  ·  {u} + {10 - u} = 10", 54, C_A)
    p.say(f"Để ý: hai số cùng hàng chục là {t}, còn hai chữ số hàng đơn vị cộng lại bằng 10.", [l0])
    l1 = p.s(f"{t} × {t + 1} = {left}", 70, C_B)
    p.say(f"Lấy {t} nhân với số liền sau nó là {t + 1}, được {left}.", [l1])
    l2 = p.s(f"{u} × {10 - u} = {_pad2(right)}", 70, C_C)
    p.say(f"Nhân hai chữ số hàng đơn vị: {u} nhân {10 - u} bằng {right}"
          + (f", viết thành không {right}." if right < 10 else ".") + " Viết nối vào sau.", [l2])
    p.ans(f"{n1} × {n2} = {ans}")
    p.say(f"Vậy {n1} nhân {n2} bằng {ans}.", ["ans"])
    p.say(rng.choice(OUTROS))
    return p.out("Cùng hàng chục, hàng đơn vị cộng bằng 10", "a×(a+1) nối với tích hàng đơn vị", "medium", ans,
                 f"tens10:{n1}x{n2}", f"{n1} × {n2}")


MENTAL = {
    "x11": ("Nhân với 11", m_x11), "sq5": ("Bình phương số tận cùng 5", m_sq5), "x5": ("Nhân với 5", m_x5),
    "x9": ("Nhân với 9 / 99", m_x9), "x25": ("Nhân với 25", m_x25), "near100": ("Nhân hai số gần 100", m_near100),
    "tens10": ("Cùng hàng chục, đơn vị cộng 10", m_tens10),
}


def verify_mental(p: dict) -> None:
    """Đáp án = tích / bình phương tính thẳng từ biểu thức trên đề (đọc từ chữ trên hình)."""
    q = next(e["text"] for e in p["els"] if e["zone"] == "q")
    m = re.fullmatch(r"(\d+)\s*(?:×\s*(\d+)|²)\s*=\s*\?", q)
    if not m:
        raise ValueError(f"đề tính nhẩm lạ: {q}")
    a = int(m.group(1))
    val = a * (int(m.group(2)) if m.group(2) else a)
    if val != int(p["answer"]) or not next(e for e in p["els"] if e["id"] == "ans")["text"].endswith(f"= {val}"):
        raise ValueError(f"đáp án tính nhẩm sai: {q} -> {p['answer']}")


# =====================================================================================================================
#  PHƯƠNG TRÌNH HÌNH KHỐI
# =====================================================================================================================

SHAPES = {"tri": ("tam giác", "#FFD54A"), "sq": ("hình vuông", "#5BD7FF"), "cir": ("hình tròn", "#FF8FC4"),
          "star": ("ngôi sao", "#8BE38F"), "dia": ("hình thoi", "#B79CFF")}
S_HOOKS = [
    "Mỗi hình là một con số. Chín mươi phần trăm người làm sai câu cuối cùng. Bạn thử xem!",
    "Bài đố hình này nhìn thì dễ nhưng có một cái bẫy ở dòng cuối. Bạn có nhận ra không?",
    "Thử thách cho người tinh mắt: tìm giá trị của mỗi hình rồi tính dòng cuối nhé!",
]


def _shape_tokens(expr: list, rhs) -> list:
    """['A','+','A'] -> token cho board.py: ('s', khoá hình) / ('t', chữ)."""
    out = []
    for x in expr:
        out.append(("s", x) if x in SHAPES else ("t", f" {x} "))
    out.append(("t", f" = {rhs}"))
    return out


def shapes(rng: random.Random, level: str) -> dict:
    keys = rng.sample(list(SHAPES), 3)
    A, B, C = keys
    while True:
        a, b, c = rng.randint(2, 12), rng.randint(2, 12), rng.randint(1, 9)
        if len({a, b, c}) == 3:
            break
    nA, nB, nC = (SHAPES[k][0] for k in keys)
    if level == "easy":
        qx, val, qsay = [A, "+", B, "+", C], a + b + c, f"{a} cộng {b} cộng {c} bằng {a + b + c}"
        qtrap = ""
    elif level == "hard":
        val = c + c * a - b
        if val <= 0:
            return shapes(rng, level)
        qx, qsay = [C, "+", C, "×", A, "−", B], f"{c} nhân {a} bằng {c * a}, cộng {c} được {c + c * a}, trừ {b} còn {val}"
        qtrap = "Cẩn thận nhé, phải nhân trước: "
    else:
        qx, val, qsay = [A, "+", B, "×", C], a + b * c, f"{b} nhân {c} bằng {b * c}, rồi cộng {a} được {a + b * c}"
        qtrap = "Cẩn thận nhé, phải làm phép nhân trước: "
    p = _P("shapes", level or "medium", "Giải đố hình khối", "Mỗi hình là một số:")
    e1 = p.eq("q", _shape_tokens([A, "+", A, "+", A], 3 * a), 84)
    e2 = p.eq("q", _shape_tokens([A, "+", B, "+", B], a + 2 * b), 84)
    e3 = p.eq("q", _shape_tokens([B, "+", C, "+", C], b + 2 * c), 84)
    e4 = p.eq("q", _shape_tokens(qx, "?"), 84)
    p.say(rng.choice(S_HOOKS))
    s1 = p.eq("s", [("s", A), ("t", f" = {3 * a} : 3 = {a}")], 64)
    p.say(f"Dòng đầu: ba {nA} bằng {3 * a}, vậy mỗi {nA} là {a}.", [s1])
    s2 = p.eq("s", [("s", B), ("t", f" = ({a + 2 * b} − {a}) : 2 = {b}")], 64)
    p.say(f"Dòng hai: {nA} cộng hai {nB} bằng {a + 2 * b}. Bỏ đi {a} còn {2 * b}, vậy mỗi {nB} là {b}.", [s2])
    s3 = p.eq("s", [("s", C), ("t", f" = ({b + 2 * c} − {b}) : 2 = {c}")], 64)
    p.say(f"Dòng ba: {nB} cộng hai {nC} bằng {b + 2 * c}. Bỏ đi {b} còn {2 * c}, vậy mỗi {nC} là {c}.", [s3])
    p.ans(f"= {val}", 110)
    p.say(f"Dòng cuối. {qtrap}{qsay}. Đáp án là {val}.", ["ans"])
    p.say(rng.choice(OUTROS))
    sym = {"+": "+", "×": "×", "−": "−"}
    q_txt = " ".join(SHAPES[x][0] if x in SHAPES else sym[x] for x in qx) + " = ?"
    p_ = p.out("Phương trình hình khối", f"{nA}={a}, {nB}={b}, {nC}={c}", level or "medium", val,
               f"shapes:{a},{b},{c}:{level}", q_txt)
    p_["system"] = {"vars": keys, "eqs": [[A, "+", A, "+", A, 3 * a], [A, "+", B, "+", B, a + 2 * b],
                                          [B, "+", C, "+", C, b + 2 * c]], "question": qx}
    return p_


def verify_shapes(p: dict) -> None:
    """Vét cạn giá trị 1..30 cho 3 hình (độc lập với lúc sinh): phải có ĐÚNG 1 nghiệm, câu hỏi tính bằng eval Python
    (đúng thứ tự phép tính) phải ra đáp án."""
    sy = p["system"]
    vs = sy["vars"]
    ops = {"+": "+", "×": "*", "−": "-"}

    def expr(xs, env):
        return "".join(str(env[x]) if x in env else ops[x] for x in xs)
    sols = []
    for vals in itertools.product(range(1, 31), repeat=3):
        env = dict(zip(vs, vals))
        if all(eval(expr(e[:-1], env)) == e[-1] for e in sy["eqs"]):      # noqa: S307 — chỉ số + toán tử tự sinh
            sols.append(env)
    if len(sols) != 1:
        raise ValueError(f"hệ hình khối có {len(sols)} nghiệm")
    if eval(expr(sy["question"], sols[0])) != int(p["answer"]):            # noqa: S307
        raise ValueError("đáp án hình khối sai")


# =====================================================================================================================
#  TOÁN ĐỐ CÓ LỜI
# =====================================================================================================================

TWO_LEGS = ["gà", "vịt", "ngỗng", "chim cánh cụt", "đà điểu"]
FOUR_LEGS = ["chó", "mèo", "thỏ", "lợn", "cừu", "dê"]
OBJECTS = ["viên bi", "cái kẹo", "quyển truyện", "bông hoa", "quả táo", "con tem", "chiếc bánh", "tấm thẻ"]
NAMES = ["An", "Bình", "Chi", "Dũng", "Hà", "Khoa", "Lan", "Minh", "Nam", "Mai", "Tùng", "Vy"]
PARENTS = ["bố", "mẹ"]
W_HOOKS = [   # câu mở gây tò mò / thách thức, ≤ 3 giây (chỉ đọc, không có màn chữ riêng)
    "Mười người thì chín người giải sai bài này. Bạn có phải người thứ mười không?",
    "Đề bài này có một cái bẫy rất nhỏ. Nghe kỹ từng chữ nhé.",
    "Đây là bài toán lớp ba, nhưng rất nhiều người lớn phải bó tay.",
    "Câu trả lời đầu tiên bật ra trong đầu bạn gần như chắc chắn là sai.",
    "Bài toán này từng làm cả nhóm phụ huynh tranh cãi suốt một buổi tối.",
]
_NAME_RE = re.compile(r"^[A-Za-zÀ-ỹ]{1,10}$")


def _theme(theme: dict | None, rng: random.Random) -> dict:
    """Chủ đề từ ý tưởng AI -> chỉ nhận giá trị trong danh sách cho phép (tên người: chữ cái, ≤ 10 ký tự)."""
    t = theme or {}
    names = [n.strip().title() for n in (t.get("names") or []) if isinstance(n, str) and _NAME_RE.match(n.strip())]
    names = list(dict.fromkeys(names))
    while len(names) < 2:
        c = rng.choice(NAMES)
        if c not in names:
            names.append(c)
    pick = lambda key, pool: t.get(key) if t.get(key) in pool else rng.choice(pool)   # noqa: E731
    return {"names": names[:2], "two": pick("two_legs", TWO_LEGS), "four": pick("four_legs", FOUR_LEGS),
            "obj": pick("object", OBJECTS), "parent": pick("parent", PARENTS)}


def w_legs(rng: random.Random, level: str, th: dict) -> dict:
    hi = 20 if level == "easy" else 40
    x, y = rng.randint(3, hi), rng.randint(3, hi)        # x con 2 chân, y con 4 chân
    H, L = x + y, 2 * x + 4 * y
    two, four = th["two"], th["four"]
    p = _P("word", "legs", "Bài toán đố")
    p.problem(rng, [f"Trong sân có {two} và {four}.", f"Đếm được {H} cái đầu và {L} cái chân.",
                    f"Hỏi có bao nhiêu con {four}?"])
    s1 = p.s(f"Giả sử cả {H} con là {two}: {H} × 2 = {2 * H} chân", 52, C_A)
    p.say(f"Mẹo là giả sử tất cả đều là {two}. Khi đó có {H} nhân 2 bằng {2 * H} cái chân.", [s1])
    s2 = p.s(f"Thiếu: {L} − {2 * H} = {L - 2 * H} chân", 56, C_B)
    p.say(f"Nhưng thực tế có {L} cái chân, thiếu mất {L - 2 * H} cái.", [s2])
    s3 = p.s(f"Mỗi con {four} hơn 2 chân: {L - 2 * H} : 2 = {y}", 52, C_C)
    p.say(f"Mỗi con {four} có nhiều hơn {two} 2 cái chân, nên số {four} là {L - 2 * H} chia 2 bằng {y}.", [s3])
    p.ans(f"{y} con {four}", 96)
    p.say(f"Vậy có {y} con {four} và {x} con {two}.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out(f"{two.capitalize()} và {four}", "giả sử tất cả 2 chân", "easy" if level == "easy" else "medium", y,
                f"legs:{H}:{L}", f"{H} đầu, {L} chân")
    out["check"] = {"H": H, "L": L}
    return out


def w_sumdiff(rng: random.Random, level: str, th: dict) -> dict:
    small = rng.randint(5, 30 if level == "easy" else 120)
    D = rng.randint(2, 20 if level == "easy" else 60)
    big, S = small + D, 2 * small + D
    n1, n2 = th["names"]
    obj = th["obj"]
    p = _P("word", "sumdiff", "Bài toán đố")
    p.problem(rng, [f"{n1} và {n2} có tất cả {S} {obj}.", f"{n1} có nhiều hơn {n2} {D} {obj}.",
                    f"Hỏi {n1} có bao nhiêu {obj}?"])
    s1 = p.s(f"{n1} = ({S} + {D}) : 2", 60, C_A)
    p.say(f"Đây là bài tổng hiệu. Số lớn bằng tổng cộng hiệu, rồi chia 2.", [s1])
    s2 = p.s(f"= {S + D} : 2 = {big}", 64, C_B)
    p.say(f"{S} cộng {D} bằng {S + D}, chia 2 được {big}.", [s2])
    p.ans(f"{n1}: {big} {obj}", 84)
    p.say(f"Vậy {n1} có {big} {obj}, còn {n2} có {small} {obj}.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out("Tổng và hiệu", "số lớn = (tổng + hiệu) : 2", "easy", big, f"sumdiff:{S}:{D}", f"tổng {S}, hơn {D}")
    out["check"] = {"S": S, "D": D}
    return out


def w_age(rng: random.Random, level: str, th: dict) -> dict:
    for _ in range(200):
        k = rng.choice([2, 2, 3])
        c = rng.randint(3, 14)
        n = rng.randint(2, 20)
        b = k * (c + n) - n
        if 22 <= b - c <= 40 and b <= 60:
            break
    par = th["parent"]
    p = _P("word", "age", "Bài toán đố")
    p.problem(rng, [f"Năm nay {par} {b} tuổi, con {c} tuổi.",
                    f"Hỏi sau bao nhiêu năm nữa thì tuổi {par} gấp {k} lần tuổi con?"])
    s1 = p.s(f"{par.capitalize()} luôn hơn con: {b} − {c} = {b - c} tuổi", 52, C_A)
    p.say(f"Mẹo là: hiệu số tuổi không bao giờ thay đổi. {par.capitalize()} luôn hơn con {b - c} tuổi.", [s1])
    s2 = p.s(f"Lúc đó tuổi con: {b - c} : ({k} − 1) = {c + n}", 52, C_B)
    p.say(f"Khi tuổi {par} gấp {k} lần tuổi con thì hiệu số tuổi bằng {k - 1} lần tuổi con. "
          f"Vậy lúc đó con {c + n} tuổi.", [s2])
    s3 = p.s(f"{c + n} − {c} = {n}", 62, C_C)
    p.say(f"{c + n} trừ {c} bằng {n}.", [s3])
    p.ans(f"Sau {n} năm", 96)
    p.say(f"Vậy sau {n} năm nữa thì tuổi {par} gấp {k} lần tuổi con.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out("Bài toán tuổi", "hiệu số tuổi không đổi", "medium", n, f"age:{b}:{c}:{k}", f"{par} {b}, con {c}")
    out["check"] = {"b": b, "c": c, "k": k}
    return out


def w_handshake(rng: random.Random, level: str, th: dict) -> dict:
    n = rng.randint(5, 8) if level == "easy" else rng.randint(9, 25)
    ans = n * (n - 1) // 2
    p = _P("word", "handshake", "Bài toán đố")
    p.problem(rng, [f"Có {n} bạn gặp nhau.", "Mỗi bạn bắt tay mỗi bạn khác đúng một lần.",
                    "Hỏi có tất cả bao nhiêu cái bắt tay?"])
    s1 = p.s(f"Mỗi bạn bắt tay {n - 1} bạn: {n} × {n - 1} = {n * (n - 1)}", 50, C_A)
    p.say(f"Mỗi bạn bắt tay với {n - 1} bạn còn lại. {n} nhân {n - 1} bằng {n * (n - 1)}.", [s1])
    s2 = p.s(f"Mỗi cái bắt tay bị đếm 2 lần: {n * (n - 1)} : 2 = {ans}", 48, C_B)
    p.say(f"Nhưng khoan, mỗi cái bắt tay có hai người, nên đã bị đếm hai lần. Chia 2, được {ans}.", [s2])
    p.ans(f"{ans} cái bắt tay", 90)
    p.say(f"Vậy có tất cả {ans} cái bắt tay.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out("Bắt tay", "n×(n−1):2", "medium", ans, f"handshake:{n}", f"{n} bạn bắt tay")
    out["check"] = {"n": n}
    return out


def w_trees(rng: random.Random, level: str, th: dict) -> dict:
    d = rng.choice([2, 3, 4, 5, 6, 8, 10])
    k = rng.randint(6, 30 if level == "easy" else 90)
    L = d * k
    ans = k + 1
    p = _P("word", "trees", "Bài toán đố")
    p.problem(rng, [f"Một con đường dài {L} mét.", f"Người ta trồng cây cách nhau {d} mét, cả hai đầu đường đều có cây.",
                    "Hỏi trồng được bao nhiêu cây?"])
    s1 = p.s(f"Số khoảng: {L} : {d} = {k}", 62, C_A)
    p.say(f"{L} chia {d} bằng {k}. Nhưng đây là số khoảng cách, chưa phải số cây.", [s1])
    s2 = p.s(f"Hai đầu đều có cây: {k} + 1 = {ans}", 56, C_B)
    p.say(f"Hai đầu đều có cây nên số cây nhiều hơn số khoảng 1. {k} cộng 1 bằng {ans}.", [s2])
    p.ans(f"{ans} cây", 100)
    p.say(f"Vậy trồng được {ans} cây, không phải {k} cây đâu nhé.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out("Trồng cây", "số cây = số khoảng + 1", "easy", ans, f"trees:{L}:{d}", f"đường {L} m")
    out["check"] = {"L": L, "d": d}
    return out


def w_snail(rng: random.Random, level: str, th: dict) -> dict:
    for _ in range(200):
        u = rng.randint(3, 7)
        dn = rng.randint(1, u - 1)
        k = rng.randint(4, 14)
        Hh = u + k * (u - dn)
        if Hh <= 60:
            break
    ans = k + 1
    p = _P("word", "snail", "Bài toán đố")
    p.problem(rng, [f"Một con ốc sên ở đáy giếng sâu {Hh} mét.",
                    f"Ban ngày nó bò lên {u} mét, ban đêm lại tụt xuống {dn} mét.",
                    "Hỏi sau bao nhiêu ngày ốc sên lên tới miệng giếng?"])
    s1 = p.s(f"Mỗi ngày đêm lên được: {u} − {dn} = {u - dn} mét", 52, C_A)
    p.say(f"Mỗi ngày đêm ốc sên lên được {u} trừ {dn} bằng {u - dn} mét.", [s1])
    s2 = p.s(f"Ngày cuối bò {u} mét là tới, không tụt nữa", 50, C_B)
    p.say(f"Nhưng đây là cái bẫy: ngày cuối cùng ốc sên bò {u} mét là tới miệng giếng, không còn tụt xuống nữa.", [s2])
    s3 = p.s(f"({Hh} − {u}) : {u - dn} = {k} ngày, + 1 ngày cuối", 50, C_C)
    p.say(f"Trước ngày cuối, nó cần lên {Hh} trừ {u} bằng {Hh - u} mét, mất {k} ngày. Cộng thêm ngày cuối.", [s3])
    p.ans(f"{ans} ngày", 100)
    p.say(f"Vậy sau {ans} ngày ốc sên lên tới miệng giếng.", ["ans"])
    p.say(rng.choice(OUTROS))
    out = p.out("Ốc sên leo giếng", "ngày cuối không tụt", "hard", ans, f"snail:{Hh}:{u}:{dn}", f"giếng {Hh} m")
    out["check"] = {"H": Hh, "u": u, "d": dn}
    return out


WORD = {
    "legs": ("Gà và chó (đầu, chân)", w_legs), "sumdiff": ("Tổng và hiệu", w_sumdiff), "age": ("Bài toán tuổi", w_age),
    "handshake": ("Bắt tay", w_handshake), "trees": ("Trồng cây", w_trees), "snail": ("Ốc sên leo giếng", w_snail),
}


def verify_word(p: dict) -> None:
    """Vét cạn / mô phỏng lại từ số liệu trên đề (check)."""
    c, k, a = p["check"], p["kind"], int(p["answer"])
    if k == "legs":
        sol = [y for y in range(c["H"] + 1) if 2 * (c["H"] - y) + 4 * y == c["L"]]
        ok = sol == [a]
    elif k == "sumdiff":
        sol = [x for x in range(c["S"] + 1) if x + (x - c["D"]) == c["S"] and x - c["D"] >= 0]
        ok = sol == [a]
    elif k == "age":
        sol = [n for n in range(1, 101) if c["b"] + n == c["k"] * (c["c"] + n)]
        ok = sol == [a]
    elif k == "handshake":
        ok = len(list(itertools.combinations(range(c["n"]), 2))) == a
    elif k == "trees":
        ok = len(range(0, c["L"] + 1, c["d"])) == a
    elif k == "snail":
        pos, day = 0, 0
        while True:
            day += 1
            pos += c["u"]
            if pos >= c["H"]:
                break
            pos -= c["d"]
        ok = day == a
    else:
        ok = False
    if not ok:
        raise ValueError(f"đáp án bài toán đố {k} sai: {a}")


# =====================================================================================================================
#  DANH MỤC
# =====================================================================================================================

FORMATS = {
    "seq": {"name": "Quy luật dãy số", "kinds": {k: v[0] for k, v in puzzles.KINDS.items()}},
    "mental": {"name": "Mẹo tính nhẩm", "kinds": {k: v[0] for k, v in MENTAL.items()}},
    "shapes": {"name": "Phương trình hình khối", "kinds": {}},
    "word": {"name": "Toán đố có lời", "kinds": {k: v[0] for k, v in WORD.items()}},
    # Giải toán hoạt họa (KaTeX + MathFX, docs/math-video-plan.md): sinh đề ở made/algebra, dựng ở studio._make_algebra
    # — KHÔNG đi qua make() / verify() của file này
    "algebra": {"name": "Giải toán hoạt họa", "kinds": dict(_lin.KINDS, **_ineq.KINDS, **_idt.KINDS, **_frc.KINDS, **_mm.KINDS, **_qe.KINDS, **_qd.KINDS)},
}


def verify(p: dict) -> None:
    f = p.get("format", "seq")
    if f == "seq":
        puzzles.verify(p)
    elif f == "mental":
        verify_mental(p)
    elif f == "shapes":
        verify_shapes(p)
    elif f == "word":
        verify_word(p)
    else:
        raise ValueError(f"dạng lạ: {f}")
    ids = {e["id"] for e in p["els"]}
    if "ans" not in ids:
        raise ValueError("thiếu đáp án")
    for s in p["steps"]:
        for e in s["show"]:
            if e not in ids:
                raise ValueError(f"bước nhắc phần tử không có: {e}")
        if re.search(r"[×÷²−]", s["say"]):
            raise ValueError(f"lời đọc còn ký hiệu: {s['say']}")


def make(fmt: str = "seq", kind: str = "", level: str = "", seed: int | None = None, avoid: set | None = None,
         theme: dict | None = None) -> dict:
    """Sinh 1 đề của dạng fmt. kind trống = ngẫu nhiên; avoid = tập khoá đề đã dùng; theme = chủ đề từ ý tưởng."""
    if fmt not in FORMATS:
        fmt = "seq"
    rng = random.Random(seed)
    level = level if level in LEVELS else ""
    for _ in range(60):
        if fmt == "seq":
            p = puzzles.make(kind, level, seed=rng.randrange(1 << 30))
            p["format"], p["key"] = "seq", "seq:" + ",".join(map(str, p["terms"]))
            p["cover_q"] = ""
        elif fmt == "mental":
            k = kind if kind in MENTAL else rng.choice(list(MENTAL))
            p = MENTAL[k][1](rng, level)
        elif fmt == "shapes":
            p = shapes(rng, level or rng.choice(["easy", "medium", "hard"]))
        else:
            k = kind if kind in WORD else rng.choice(list(WORD))
            p = WORD[k][1](rng, level, _theme(theme, rng))
        if avoid and p["key"] in avoid:
            continue
        verify(p)
        p["seed"] = seed
        return p
    raise ValueError("Không sinh được đề mới (dạng này đã dùng hết các biến thể gần đây)")
