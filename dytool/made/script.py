"""Kịch bản giữ chân + caption cho video dytool Create — KHÔNG dùng AI (người dùng 2026-12-10: "AI CLI chỉ để lấy ý tưởng"): câu mở =
tiêu đề / câu mở của ý tưởng (nếu video tạo từ ý tưởng) hoặc mẫu câu theo dạng, + hashtag. Không bao giờ lộ đáp án.
"""
from __future__ import annotations

import random
import re

DEFAULT_TAGS = "#toantuduy #hoctoan #toantieuhoc #daycon #meohay #math"

CAP_HOOKS = {
    "seq": ["Nhìn qua tưởng không có quy luật, bạn tìm ra số tiếp theo không? 🧠",
            "Bài này nhiều người lớn chịu thua đấy, thử sức xem nào! 💡",
            "Rèn độ nhạy bén của não bộ với bài toán dãy số nhé 🧠💡"],
    "mental": ["Không cần máy tính, bạn nhẩm được trong 3 giây không? ⚡",
               "Mẹo tính nhẩm ở trường ít khi dạy, lưu lại dạy con nhé 📌",
               "Thử nhẩm trước khi xem lời giải nhé 🧠"],
    "shapes": ["Câu cuối có bẫy, bạn có bị lừa không? 👀",
               "Mỗi hình là một số — bạn giải được không? 🔺🟦⭐",
               "Nhìn thì dễ nhưng nhiều người sai dòng cuối đấy 😅"],
    "word": ["Bài toán đố này làm khó cả phụ huynh, bạn thử xem! 🤔",
             "Đọc kỹ đề nhé, có bẫy đấy 👀",
             "Bài toán kinh điển — bạn giải ra bao nhiêu? 👇"],
}
TAIL = "Bình luận đáp án của bạn nhé 👇"


def caption(p: dict, tags: str = "", idea: dict | None = None) -> str:
    tags = " ".join(t if t.startswith("#") else "#" + t for t in (tags or DEFAULT_TAGS).split())
    hook = ""
    if idea:
        hook = (idea.get("title") or "").strip()
        if not hook or re.search(r"\d", hook):          # tiêu đề có số có thể lệch / lộ đáp án -> mẫu câu
            hook = ""
    if not hook:
        hook = random.choice(CAP_HOOKS.get(p.get("format", "seq"), CAP_HOOKS["seq"]))
    else:
        hook = f"{hook} — {TAIL}"
    return f"{hook}\n{tags}".strip()


# =====================================================================================================================
#  KỊCH BẢN GIỮ CHÂN (người dùng 2026-12-10: "kịch bản dẫn dắt phải thật lôi cuốn từ những giây đầu, đưa ra những câu
#  làm người xem nán lại xem hết video"). KHÔNG dùng AI: câu chọn ngẫu nhiên từ kho theo khung video ngắn:
#  câu mở gây tò mò / thách thức (≤ 3 s) -> hứa hẹn ở cuối (vòng mở) -> thử thách trước đếm ngược -> "Hết giờ!" ->
#  báo hiệu bước mấu chốt -> nhịp dừng trước đáp án -> kêu gọi bình luận / lưu / theo dõi. Không câu nào nêu đáp án.
# =====================================================================================================================

OPEN = {   # câu mở (đề dài dùng formats.W_HOOKS — thẻ chữ đi kèm lời đọc)
    "seq": ["Chín mươi chín phần trăm người nhìn dãy số này đều đoán sai số tiếp theo. Bạn thì sao?",
            "Dãy số này giấu một quy luật mà chỉ người tinh mắt mới nhìn ra.",
            "Nhìn lướt thì tưởng ngẫu nhiên. Nhưng dãy số này có một quy luật rất đẹp.",
            "Học sinh tiểu học giải bài này trong mười giây. Người lớn thì mất cả phút."],
    "mental": ["Đừng đặt tính! Có một mẹo khiến phép tính này dễ như ăn kẹo.",
               "Máy tính cần vài giây. Bạn chỉ cần một giây, nếu biết mẹo này.",
               "Học sinh giỏi toán nhẩm phép này trong nháy mắt. Xem hết video, bạn cũng làm được.",
               "Mẹo tính nhẩm này ở trường gần như không ai dạy."],
    "shapes": ["Chín mươi phần trăm người sai ở dòng cuối cùng. Bạn có bị lừa không?",
               "Mỗi hình là một con số. Nhìn thì dễ, nhưng dòng cuối là một cái bẫy.",
               "Bài đố hình này từng làm cả lớp tranh cãi. Bạn đứng về phía nào?"],
}
PROMISE = ["Xem đến cuối để biết bạn có đúng không nhé.", "Đáp án có thể khiến bạn bất ngờ đấy.",
           "Nghe hết đề rồi hẵng trả lời nhé."]
TEASE = {3: ["Bạn có ba giây. Bắt đầu!", "Dừng lại ba giây và thử giải nhé!",
             "Đoán nhanh trong ba giây, rồi xem mình có đúng không."],
         0: ["Thử đoán trước khi xem lời giải nhé!", "Tạm dừng video và thử giải trước nhé!"]}
AFTER = ["Bạn ra bao nhiêu? Cùng kiểm tra nhé.", "Bạn ra bao nhiêu? Giờ mình giải từng bước nhé.",
         "Cùng xem bạn có đúng không nhé."]
# KHÔNG đọc "Hết giờ!": OmniVoice đọc cụm này không ổn định (đo 2026-12-11: trong câu dài "Hết" chỉ 0,14 s rồi nghỉ
# 0,84 s; đọc riêng Whisper nghe thành "It's off"; "Hết giờ rồi" -> "Mấy giờ rồi") — màn chữ "Hết giờ!" + chuông đủ báo.
KEY = ["Và đây là mấu chốt.", "Đây là bước quan trọng nhất.", "Để ý bước này nhé."]
DRUM = ["Và đáp án là…", "Vậy đáp án chính xác là…", "Và kết quả là…"]
CLOSE = ["Bạn giải đúng không? Bình luận đáp án của bạn nhé. Theo dõi kênh, mai có bài khó hơn!",
         "Nếu bạn ra đúng mà không cần xem lời giải, bình luận chữ dễ nhé. Lưu lại để đố bạn bè!",
         "Gửi video này cho người bạn tự tin giỏi toán nhất xem họ giải được không nhé!",
         "Bạn mất bao nhiêu giây? Bình luận cho mình biết, và theo dõi để không bỏ lỡ bài sau nhé!"]


def _lead(step: dict, text: str) -> None:
    """Thêm câu dẫn vào ĐẦU 1 bước, ghi lại vào `pre` (cộng dồn) để timeline cho phần tử của bước chỉ hiện SAU khi
    giọng đọc xong câu dẫn (người dùng 2026-12-11: "đang nói bạn ra bao nhiêu thì lời giải đã hiện ra mất rồi")."""
    step["say"] = f"{text} {step['say']}"
    step["pre"] = f"{text} {step.get('pre', '')}".strip()


def engage(p: dict, rng: random.Random, think: float = 3, keep_open: bool = False) -> None:
    """Viết lại lời dẫn của 1 đề (puzzles.py / formats.py) cho lôi cuốn — chỉ đổi / thêm CÂU CHỮ, không đổi phép tính.
    keep_open = giữ câu mở hiện có (câu mở của ý tưởng AI)."""
    st = p["steps"]
    fmt = p.get("format", "seq")
    if not keep_open and fmt in OPEN:                              # toán đố: câu mở đã chọn từ W_HOOKS
        st[0]["say"] = rng.choice(OPEN[fmt])
    ca = p.get("count_after", 0)
    if fmt == "word":                           # đề dài: hứa hẹn ngay sau câu mở (đề ngắn đã có câu thử thách liền sau)
        q0 = next((e["text"] for e in p["els"] if e.get("id") == "qs0"), "")
        k = st[0]["say"].find(q0) if q0 else -1
        if k > 0:                               # [câu mở] [hứa hẹn] [đề…] — cả câu mở của ý tưởng AI
            st[0]["say"] = f"{st[0]['say'][:k].rstrip()} {rng.choice(PROMISE)} {st[0]['say'][k:]}"
    st[ca]["say"] = f"{st[ca]['say']} {rng.choice(TEASE[3 if think == 3 else 0])}" if think else st[ca]["say"]
    ans = next((i for i, x in enumerate(st) if "ans" in x["show"]), None)
    if think and ca + 1 < len(st):
        _lead(st[ca + 1], rng.choice(AFTER))
    if ans is not None:
        if ans - 1 > ca + 1:                                       # ≥ 2 bước giải: báo bước cuối là mấu chốt
            _lead(st[ans - 1], rng.choice(KEY))
        if st[ans]["say"].startswith("Vậy "):                      # câu chốt thuần đáp án: "Và đáp án là…" đọc LIỀN
            rest = st[ans]["say"][4:]
            st[ans]["say"] = f"{rest[:1].upper()}{rest[1:]}"
            _lead(st[ans], rng.choice(DRUM))
    if st and not st[-1]["show"]:
        st[-1]["say"] = rng.choice(CLOSE)
