"""Sinh đề "Tìm quy luật dãy số" + lời giải từng bước.

Đề và đáp án do PYTHON tính theo công thức của từng dạng, rồi `verify` kiểm tra lại bằng cách khác (không dùng lại
công thức sinh) — video sai đáp án là hỏng kênh (người xem soi bình luận). AI chỉ được viết lại câu chữ (script.py),
không được đổi số.

Mô hình hình vẽ (render.py vẽ theo):
- hàng 0 = dãy số (`t0`…), cột n = ô trống, phần tử `ans` = đáp án (hiện ở bước cuối).
- phần tử khác: {id, kind: num | tag | arc, row, col, text, color, link, parents, col2, above}
  link "cup" = đường cong nối 2 phần tử phía trên, chữ nằm dưới đáy cong (khoảng cách giữa 2 số);
  link "split" = hình chữ Λ từ 1 phần tử phía trên xuống chữ (tách 1 số thành phép tính);
  link "drop" = 1 vạch thẳng xuống; kind "arc" = cung nối col -> col2 trên (above) / dưới hàng, nhãn ở giữa.
- bước: {say: lời đọc, show: [id…]} — các phần tử hiện dần trong lúc đọc câu đó.
"""
from __future__ import annotations

import math
import random

TITLE = "Tìm quy luật dãy số"
ASK = "Tìm số còn thiếu:"
N = 7                     # số hạng (6 số hiện + 1 cần tìm) — vừa 1 hàng ở khung 1080 px
MAX_TERM = 999          # 4 chữ số thì 7 số không còn vừa 1 hàng

C_LABEL = "#8BE38F"       # nhãn phép tính (xanh lá)
C_DIFF = "#5BD7FF"        # khoảng cách (xanh dương)
C_STEP2 = "#FFD54A"       # tầng thứ 2 (vàng)
C_BASE = "#F4F4F2"        # dãy phụ (trắng)
C_PINK = "#FF8FC4"
C_TAG = "#8BE38F"
C_ANS = "#FF8A3D"         # đáp án (cam)

HOOKS = [
    "Tìm số còn thiếu trong dãy số này. Nhìn lướt qua thì tưởng không có quy luật gì, bạn thử dừng video lại và đoán xem nhé!",
    "Dãy số này làm khó rất nhiều người lớn. Bạn có tìm được số tiếp theo không? Dừng video lại thử xem!",
    "Học sinh tiểu học giải được bài này, còn bạn thì sao? Hãy tìm số còn thiếu nhé!",
    "Thử thách tư duy hôm nay đây. Bạn có tìm ra số tiếp theo không?",
]
OUTROS = [
    "Bạn đã đoán đúng chưa? Bình luận đáp án của bạn nhé!",
    "Bạn giải ra trong bao lâu? Để lại bình luận cho mình biết nhé!",
    "Nếu thấy hay thì lưu lại để làm cùng con nhé!",
]

LEVELS = {"easy": "Dễ", "medium": "Vừa", "hard": "Khó"}


def _j(xs) -> str:
    return ", ".join(str(x) for x in xs)


class _B:
    """Gom phần tử + bước cho 1 đề."""

    def __init__(self, terms: list[int]):
        self.terms = terms
        self.n = len(terms) - 1
        self.els: list[dict] = []
        self.steps: list[dict] = []
        for i, t in enumerate(terms[:-1]):
            self.els.append({"id": f"t{i}", "kind": "num", "row": 0, "col": i, "text": str(t), "color": C_BASE})
        self.els.append({"id": "ans", "kind": "num", "row": 0, "col": self.n, "text": str(terms[-1]),
                         "color": C_ANS, "answer": True})

    def add(self, eid: str, row: int, col: float, text: str, color: str, link: str = "", parents=(), **kw) -> str:
        self.els.append({"id": eid, "kind": "num", "row": row, "col": col, "text": text, "color": color,
                         "link": link, "parents": list(parents), **kw})
        return eid

    def tag(self, eid: str, row: int, text: str, color: str = C_TAG) -> str:
        self.els.append({"id": eid, "kind": "tag", "row": row, "col": self.n / 2, "text": text, "color": color})
        return eid

    def arc(self, eid: str, col: float, col2: float, text: str, color: str, above: bool) -> str:
        self.els.append({"id": eid, "kind": "arc", "row": 0, "col": col, "col2": col2, "text": text, "color": color,
                         "above": above})
        return eid

    def say(self, text: str, show=()) -> None:
        self.steps.append({"say": text, "show": list(show)})

    def out(self, kind: str, rule: str, level: str) -> dict:
        return {"kind": kind, "name": KINDS[kind][0], "rule": rule, "level": level, "title": TITLE, "ask": ASK,
                "terms": self.terms, "answer": self.terms[-1], "els": self.els, "steps": self.steps}


def _diffs(b: _B, row: int, vals: list[int], prefix: str = "+", parent_ids=None, color=C_DIFF, tag="d") -> list[str]:
    """Hàng khoảng cách: phần tử ở giữa 2 cột, cong nối 2 phần tử phía trên."""
    ids = []
    pids = parent_ids or [f"t{i}" for i in range(b.n)] + ["ans"]
    base_col = 0.5 if parent_ids is None else None
    for i, v in enumerate(vals):
        col = (i + 0.5) if base_col is not None else None
        if col is None:
            pa = next(e for e in b.els if e["id"] == pids[i])
            pb = next(e for e in b.els if e["id"] == pids[i + 1])
            col = (pa["col"] + pb["col"]) / 2
        txt = f"{prefix}{v}" if prefix != "+" or v >= 0 else f"−{-v}"
        ids.append(b.add(f"{tag}{i}", row, col, txt, color, "cup", (pids[i], pids[i + 1])))
    return ids


# ---------------------------------------------------------------- các dạng


def sq_fib(rng: random.Random) -> dict:
    a, c = rng.choice([(1, 1), (1, 1), (1, 2), (1, 3)])
    base = [a, c]
    while len(base) < N:
        base.append(base[-1] + base[-2])
    terms = [x * x for x in base]
    b = _B(terms)
    lab = [b.add(f"l{i}", 1, i, f"{x}×{x}", C_LABEL, "split", (f"t{i}" if i < b.n else "ans",))
           for i, x in enumerate(base)]
    bas = [b.add(f"b{i}", 2, i, str(x), C_BASE, "drop", (lab[i],)) for i, x in enumerate(base)]
    sums = [b.add(f"s{i}", 3, i, f"{base[i - 2]}+{base[i - 1]}", C_STEP2, "drop", (bas[i],)) for i in range(2, N)]
    fib = (a, c) == (1, 1)
    tg = b.tag("tag", 4, "Dãy Fibonacci" if fib else "Số sau = tổng 2 số trước")
    b.say(rng.choice(HOOKS))
    b.say("Để ý nhé, các số này đều là một số nhân với chính nó. "
          + ", ".join(f"{x * x} bằng {x} nhân {x}" for x in base[2:5]) + ".", lab[:-1])
    b.say(f"Giờ mình viết riêng các số được nhân ra: {_j(base[:-1])}.", bas[:-1])
    # "Phi bô na xi" = đọc kiểu Việt (viết "Fibonacci" thì máy đọc thành "Fivonacci"); nhãn trên hình vẫn ghi Fibonacci
    b.say("Mỗi số bằng tổng hai số đứng ngay trước nó. "
          + ", ".join(f"{base[i - 2]} cộng {base[i - 1]} bằng {base[i]}" for i in range(2, 5)) + "."
          + (" Đây chính là dãy Phi bô na xi nổi tiếng." if fib else ""), sums[:-1] + [tg])
    b.say(f"Vậy số tiếp theo là {base[-3]} cộng {base[-2]} bằng {base[-1]}.", [sums[-1], bas[-1]])
    b.say(f"Và số cần tìm là {base[-1]} nhân {base[-1]}, bằng {terms[-1]}.", [lab[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("sq_fib", f"bình phương của dãy {_j(base)}", "hard")


def quad(rng: random.Random) -> dict:
    a0, d0, c = rng.randint(1, 12), rng.randint(1, 5), rng.randint(2, 5)
    diffs = [d0 + i * c for i in range(N - 1)]
    terms = [a0]
    for d in diffs:
        terms.append(terms[-1] + d)
    b = _B(terms)
    d = _diffs(b, 1, diffs)
    e = _diffs(b, 2, [c] * (N - 2), "+", d, C_STEP2, "e")
    tg = b.tag("tag", 3, f"Khoảng cách tăng thêm {c}")
    b.say(rng.choice(HOOKS))
    b.say("Mình tính khoảng cách giữa hai số liền nhau: " + ", ".join(f"cộng {x}" for x in diffs[:-1]) + ".", d[:-1])
    b.say(f"Các khoảng cách này lại tăng đều, mỗi lần thêm {c}.", e[:-1] + [tg])
    b.say(f"Vậy khoảng cách tiếp theo là {diffs[-2]} cộng {c} bằng {diffs[-1]}.", [e[-1], d[-1]])
    b.say(f"Số cần tìm là {terms[-2]} cộng {diffs[-1]}, bằng {terms[-1]}.", ["ans"])
    b.say(rng.choice(OUTROS))
    return b.out("quad", f"khoảng cách {d0}, tăng thêm {c} mỗi lần", "easy")


def diff_sq(rng: random.Random) -> dict:
    a0, k0 = rng.randint(1, 9), rng.randint(1, 3)
    ks = [k0 + i for i in range(N - 1)]
    diffs = [k * k for k in ks]
    terms = [a0]
    for x in diffs:
        terms.append(terms[-1] + x)
    b = _B(terms)
    d = _diffs(b, 1, diffs)
    lab = [b.add(f"l{i}", 2, i + 0.5, f"{k}×{k}", C_STEP2, "split", (d[i],)) for i, k in enumerate(ks)]
    tg = b.tag("tag", 3, "Khoảng cách là số chính phương")
    b.say(rng.choice(HOOKS))
    b.say("Mình tính khoảng cách giữa các số: " + ", ".join(f"cộng {x}" for x in diffs[:-1]) + ".", d[:-1])
    b.say("Nhìn kỹ các khoảng cách nhé: " + ", ".join(f"{k * k} bằng {k} nhân {k}" for k in ks[:-1]) + ".",
          lab[:-1] + [tg])
    b.say(f"Vậy khoảng cách tiếp theo là {ks[-1]} nhân {ks[-1]}, bằng {diffs[-1]}.", [lab[-1], d[-1]])
    b.say(f"Số cần tìm là {terms[-2]} cộng {diffs[-1]}, bằng {terms[-1]}.", ["ans"])
    b.say(rng.choice(OUTROS))
    return b.out("diff_sq", f"khoảng cách là {_j(diffs)}", "hard")


def diff_mul(rng: random.Random) -> dict:
    a0, d0, r = rng.randint(1, 9), rng.randint(1, 3), rng.choice([2, 2, 3])
    if r == 3:
        d0 = 1
    diffs = [d0 * r ** i for i in range(N - 1)]
    terms = [a0]
    for x in diffs:
        terms.append(terms[-1] + x)
    b = _B(terms)
    d = _diffs(b, 1, diffs)
    e = _diffs(b, 2, [r] * (N - 2), "×", d, C_STEP2, "e")
    tg = b.tag("tag", 3, f"Khoảng cách gấp {r} lần")
    b.say(rng.choice(HOOKS))
    b.say("Mình tính khoảng cách giữa hai số liền nhau: " + ", ".join(f"cộng {x}" for x in diffs[:-1]) + ".", d[:-1])
    b.say(f"Khoảng cách sau luôn gấp {r} lần khoảng cách trước.", e[:-1] + [tg])
    b.say(f"Vậy khoảng cách tiếp theo là {diffs[-2]} nhân {r} bằng {diffs[-1]}.", [e[-1], d[-1]])
    b.say(f"Số cần tìm là {terms[-2]} cộng {diffs[-1]}, bằng {terms[-1]}.", ["ans"])
    b.say(rng.choice(OUTROS))
    return b.out("diff_mul", f"khoảng cách gấp {r} lần", "medium")


def mul_add(rng: random.Random) -> dict:
    for _ in range(50):
        a0, m, k = rng.randint(1, 5), rng.choice([2, 2, 3]), rng.choice([1, 2, 3, -1])
        terms = [a0]
        while len(terms) < N:
            terms.append(terms[-1] * m + k)
        if terms[-1] <= MAX_TERM and all(y > x for x, y in zip(terms, terms[1:])):
            break
    b = _B(terms)
    op = f"×{m}{'+' if k > 0 else '−'}{abs(k)}"
    say_op = f"nhân {m} rồi {'cộng' if k > 0 else 'trừ'} {abs(k)}"
    d = _diffs(b, 1, [0] * (N - 1), "", None, C_DIFF)
    for e in b.els:
        if e["id"].startswith("d"):
            e["text"] = op
    tg = b.tag("tag", 2, f"Số sau = số trước {op}")
    b.say(rng.choice(HOOKS))
    b.say(f"Cộng hay trừ đều không ra quy luật. Thử lấy mỗi số {say_op} xem sao.", [])
    b.say(", ".join(f"{terms[i]} {say_op} được {terms[i + 1]}" for i in range(3)) + ".", d[:3])
    b.say("Các số sau cũng đúng như vậy.", d[3:-1] + [tg])
    b.say(f"Vậy số cần tìm là {terms[-2]} {say_op}, bằng {terms[-1]}.", [d[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("mul_add", f"số sau = số trước {say_op}", "medium")


def interleave(rng: random.Random) -> dict:
    a0, da = rng.randint(1, 9), rng.randint(2, 5)
    b0, db = rng.randint(10, 30), rng.choice([5, 10, 3, 4, 6])
    A = [a0 + i * da for i in range(4)]            # vị trí 1, 3, 5, 7
    Bq = [b0 + i * db for i in range(3)]           # vị trí 2, 4, 6
    terms = [A[0], Bq[0], A[1], Bq[1], A[2], Bq[2], A[3]]
    b = _B(terms)
    pa = [b.arc(f"a{i}", 2 * i, 2 * i + 2, f"+{da}", C_DIFF, True) for i in range(3)]
    pb = [b.arc(f"c{i}", 2 * i + 1, 2 * i + 3, f"+{db}", C_PINK, False) for i in range(2)]
    tg = b.tag("tag", 2, "Hai dãy xen kẽ nhau")
    b.say(rng.choice(HOOKS))
    b.say("Bí quyết ở đây là đừng nhìn các số đứng cạnh nhau. Dãy này thật ra là hai dãy xen kẽ.", [])
    b.say(f"Các số ở vị trí thứ nhất, thứ ba, thứ năm: {_j(A[:3])}. Cứ mỗi lần thêm {da}.", pa[:2])
    b.say(f"Các số ở vị trí thứ hai, thứ tư, thứ sáu: {_j(Bq)}. Cứ mỗi lần thêm {db}.", pb + [tg])
    b.say(f"Số cần tìm ở vị trí thứ bảy, thuộc dãy thứ nhất: {A[2]} cộng {da} bằng {A[3]}.", [pa[2], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("interleave", f"xen kẽ 2 dãy: thêm {da} và thêm {db}", "medium")


def prod_consec(rng: random.Random) -> dict:
    k0, g = rng.randint(1, 3), rng.choice([1, 1, 2])
    ks = [k0 + i for i in range(N)]
    terms = [k * (k + g) for k in ks]
    b = _B(terms)
    lab = [b.add(f"l{i}", 1, i, f"{k}×{k + g}", C_LABEL, "split", (f"t{i}" if i < b.n else "ans",))
           for i, k in enumerate(ks)]
    tg = b.tag("tag", 2, "Tích hai số liền nhau" if g == 1 else "Tích hai số cách nhau 2")
    b.say(rng.choice(HOOKS))
    b.say("Thử tách mỗi số thành một phép nhân nhé. "
          + ", ".join(f"{k * (k + g)} bằng {k} nhân {k + g}" for k in ks[:3]) + ".", lab[:3])
    b.say("Các số sau cũng vậy." + (" Đó là tích của hai số tự nhiên liền nhau." if g == 1 else
                                    " Đó là tích của hai số hơn kém nhau 2."), lab[3:-1] + [tg])
    b.say(f"Vậy số cần tìm là {ks[-1]} nhân {ks[-1] + g}, bằng {terms[-1]}.", [lab[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("prod_consec", f"k × (k + {g})", "easy")


def cubes(rng: random.Random) -> dict:
    ks = list(range(1, N + 1))
    terms = [k ** 3 for k in ks]
    b = _B(terms)
    lab = [b.add(f"l{i}", 1, i, f"{k}×{k}×{k}", C_LABEL, "split", (f"t{i}" if i < b.n else "ans",))
           for i, k in enumerate(ks)]
    tg = b.tag("tag", 2, "Lập phương của 1, 2, 3, …")
    b.say(rng.choice(HOOKS))
    b.say("Các số tăng rất nhanh, nên chắc chắn có phép nhân. "
          + ", ".join(f"{k ** 3} bằng {k} nhân {k} nhân {k}" for k in ks[1:4]) + ".", lab[:4])
    b.say("Mỗi số là một số nhân với chính nó ba lần.", lab[4:-1] + [tg])
    b.say(f"Vậy số cần tìm là {ks[-1]} nhân {ks[-1]} nhân {ks[-1]}, bằng {terms[-1]}.", [lab[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("cubes", "lập phương", "easy")


def sq_plus(rng: random.Random) -> dict:
    k0, c = rng.randint(1, 3), rng.choice([1, 2, 3, -1])
    ks = [k0 + i for i in range(N)]
    terms = [k * k + c for k in ks]
    if terms[0] <= 0:
        ks = [k + 1 for k in ks]
        terms = [k * k + c for k in ks]
    b = _B(terms)
    sgn, w = ("+", "cộng") if c > 0 else ("−", "trừ")
    lab = [b.add(f"l{i}", 1, i, f"{k}×{k}{sgn}{abs(c)}", C_LABEL, "split", (f"t{i}" if i < b.n else "ans",))
           for i, k in enumerate(ks)]
    tg = b.tag("tag", 2, f"Bình phương {sgn} {abs(c)}")
    b.say(rng.choice(HOOKS))
    b.say("Các số này rất gần với số chính phương. "
          + ", ".join(f"{k * k + c} bằng {k} nhân {k} {w} {abs(c)}" for k in ks[:3]) + ".", lab[:3])
    b.say(f"Mỗi số đều là một số nhân với chính nó rồi {w} {abs(c)}.", lab[3:-1] + [tg])
    b.say(f"Vậy số cần tìm là {ks[-1]} nhân {ks[-1]} {w} {abs(c)}, bằng {terms[-1]}.", [lab[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("sq_plus", f"k×k {sgn} {abs(c)}", "medium")


def fib_plain(rng: random.Random) -> dict:
    a, c = rng.randint(1, 6), rng.randint(2, 8)
    terms = [a, c]
    while len(terms) < N:
        terms.append(terms[-1] + terms[-2])
    b = _B(terms)
    sums = [b.add(f"s{i}", 1, i, f"{terms[i - 2]}+{terms[i - 1]}", C_STEP2, "split",
                  (f"t{i}" if i < b.n else "ans",)) for i in range(2, N)]
    tg = b.tag("tag", 2, "Số sau = tổng 2 số trước")
    b.say(rng.choice(HOOKS))
    b.say("Khoảng cách giữa các số không đều, vậy thử cộng hai số liền nhau xem. "
          + ", ".join(f"{terms[i - 2]} cộng {terms[i - 1]} bằng {terms[i]}" for i in range(2, 4)) + ".", sums[:2])
    b.say("Mỗi số đều bằng tổng hai số đứng ngay trước nó.", sums[2:-1] + [tg])
    b.say(f"Vậy số cần tìm là {terms[-3]} cộng {terms[-2]}, bằng {terms[-1]}.", [sums[-1], "ans"])
    b.say(rng.choice(OUTROS))
    return b.out("fib_plain", "tổng 2 số trước", "easy")


# khoá -> (tên hiển thị, hàm, độ khó)
KINDS = {
    "sq_fib": ("Bình phương dãy Fibonacci", sq_fib, "hard"),
    "diff_sq": ("Khoảng cách là số chính phương", diff_sq, "hard"),
    "quad": ("Khoảng cách tăng đều", quad, "easy"),
    "diff_mul": ("Khoảng cách gấp lên", diff_mul, "medium"),
    "mul_add": ("Nhân rồi cộng", mul_add, "medium"),
    "interleave": ("Hai dãy xen kẽ", interleave, "medium"),
    "prod_consec": ("Tích hai số liền nhau", prod_consec, "easy"),
    "cubes": ("Lập phương", cubes, "easy"),
    "sq_plus": ("Bình phương cộng / trừ", sq_plus, "medium"),
    "fib_plain": ("Tổng hai số trước", fib_plain, "easy"),
}


# ---------------------------------------------------------------- kiểm tra độc lập


def _is_sq(x: int) -> int | None:
    r = math.isqrt(x) if x >= 0 else -1
    return r if r >= 0 and r * r == x else None


def verify(p: dict) -> None:
    """Kiểm tra đáp án bằng cách khác với lúc sinh. Sai -> ValueError (không dựng video)."""
    t, k = [int(x) for x in p["terms"]], p["kind"]
    if len(t) != N or t[-1] != int(p["answer"]):
        raise ValueError("số hạng / đáp án không khớp")
    if any(x <= 0 or x > MAX_TERM for x in t):
        raise ValueError("số ngoài khoảng cho phép")
    d1 = [b - a for a, b in zip(t, t[1:])]
    ok = False
    if k == "sq_fib":
        r = [_is_sq(x) for x in t]
        ok = all(r) and all(r[i] == r[i - 1] + r[i - 2] for i in range(2, N))
    elif k == "quad":
        d2 = {b - a for a, b in zip(d1, d1[1:])}
        ok = len(d2) == 1 and d2.pop() > 0
    elif k == "diff_sq":
        r = [_is_sq(x) for x in d1]
        ok = all(r) and all(b == a + 1 for a, b in zip(r, r[1:]))
    elif k == "diff_mul":
        q = {b / a for a, b in zip(d1, d1[1:])}
        ok = len(q) == 1 and q.pop() in (2.0, 3.0)
    elif k == "mul_add":
        # tìm m, c từ 2 số đầu rồi kiểm tra cả dãy
        ok = any(all(t[i + 1] == t[i] * m + (t[1] - t[0] * m) for i in range(N - 1)) for m in (2, 3))
    elif k == "interleave":
        a, b = t[0::2], t[1::2]
        ok = len({y - x for x, y in zip(a, a[1:])}) == 1 and len({y - x for x, y in zip(b, b[1:])}) == 1
    elif k == "prod_consec":
        ok = any(all(any(j * (j + g) == x for j in range(1, 100)) for x in t) for g in (1, 2))
    elif k == "cubes":
        ok = all(round(x ** (1 / 3)) ** 3 == x for x in t) and t == sorted(t)
    elif k == "sq_plus":
        ok = any(all(_is_sq(x - c) for x in t) and
                 all(_is_sq(t[i + 1] - c) == _is_sq(t[i] - c) + 1 for i in range(N - 1)) for c in (1, 2, 3, -1))
    elif k == "fib_plain":
        ok = all(t[i] == t[i - 1] + t[i - 2] for i in range(2, N))
    if not ok:
        raise ValueError(f"đề dạng {k} không đúng quy luật: {t}")
    ids = {e["id"] for e in p["els"]}
    for s in p["steps"]:
        for e in s["show"]:
            if e not in ids:
                raise ValueError(f"bước nhắc phần tử không có: {e}")


def make(kind: str = "", level: str = "", seed: int | None = None, avoid: set | None = None) -> dict:
    """Sinh 1 đề. kind trống = chọn ngẫu nhiên (theo level nếu có). avoid = tập dãy số đã dùng (tránh trùng)."""
    rng = random.Random(seed)
    pool = [k for k, v in KINDS.items() if (not level or v[2] == level)] or list(KINDS)
    for _ in range(40):
        k = kind if kind in KINDS else rng.choice(pool)
        p = KINDS[k][1](rng)
        key = ",".join(map(str, p["terms"]))
        if avoid and key in avoid:
            continue
        verify(p)
        p["seed"] = seed
        return p
    raise ValueError("Không sinh được đề mới (dạng này đã dùng hết các biến thể gần đây)")
