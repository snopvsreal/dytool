"""AI viết lại LỜI ĐỌC cho kịch bản đã sinh (P1.4) — AI không được đổi toán: chỉ hook, lời từng bước, lời thử lại,
outro, caption. 1 lượt `ai.ask`. Mỗi câu AI viết qua mathcheck: câu có số không có trong bài (đọc bằng chữ) / câu mở
có số -> bỏ, giữ lời mẫu của linear.py. AI lỗi / không trả JSON -> giữ nguyên lời mẫu (không làm hỏng việc tạo video).
"""
from __future__ import annotations

import copy
import json
import re

from .. import mathcheck as mc

PROMPT = """Bạn viết LỜI ĐỌC cho 1 video TikTok dọc ~40 giây dạy toán đại số cho học sinh lớp 7–8 ({topic}) (nhiều bạn mất gốc).
Toán đã có sẵn và ĐÃ KIỂM CHỨNG — KHÔNG đổi, không thêm bước, không tự tính lại.

Đề: {problem}
Đáp án: {answer}
Bẫy của video: {trap}
Các bước (id | biểu thức | nhãn trên màn hình | lời mẫu):
{steps}
Thử lại: {check}

Viết lại cho tự nhiên, cuốn, như giáo viên trẻ nói chuyện với học sinh:
- MỌI con số viết bằng CHỮ tiếng Việt (năm, mười hai, âm ba, sáu phần bảy), ẩn viết "x". Chỉ dùng số có trong bài.
- Mỗi câu lời bước ≤ 28 chữ, đọc đúng biểu thức của bước đó (có thể rút gọn, không đọc sai).
- Bất phương trình: đọc dấu là "lớn hơn", "nhỏ hơn", "lớn hơn hoặc bằng", "nhỏ hơn hoặc bằng"; bước chia / nhân
  số âm phải nói rõ "đổi chiều".
- Biểu thức: luỹ thừa đọc "bình phương" / "lập phương", ngoặc đọc "mở ngoặc … đóng ngoặc", phân thức đọc "<tử> trên
  <mẫu>"; bước rút gọn phân thức phải nói "chia cả tử và mẫu cho nhân tử chung"; nhắc điều kiện "x khác …" nếu có.
- Bước có id bắt đầu bằng "m" là bước SAI cố ý: nói nhiều bạn làm thế này, đọc biểu thức sai, rồi nói sai ở đâu.
- "hook": 1 câu mở ≤ 20 chữ gây tò mò, KHÔNG có số, KHÔNG lộ đáp án.
- "outro": nhắc lại mẹo tránh bẫy + kêu gọi lưu / theo dõi, ≤ 30 chữ.
- "caption": tiêu đề ngắn + 3–4 hashtag (#toan8 …), không lộ đáp án.

Chỉ trả về 1 khối JSON, không giải thích:
{{"hook": "...", "say": {{"<id>": "...", ...}}, "check": "...", "outro": "...", "caption": "..."}}"""


def _extract(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group())
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def prompt(sc: dict) -> str:
    steps = sc["scenes"][0]["steps"]
    lines = "\n".join(f"{s['id']} | {s['math']} | {s.get('label', '')} | {s.get('say', '')}" for s in steps)
    trap = (sc.get("source_meta") or {}).get("focus_mistake") or "không có"
    chk = (sc["scenes"][0].get("check") or {}).get("say", "")
    topic = {"identity": "hằng đẳng thức đáng nhớ", "rational_simplify": "rút gọn phân thức",
             "minmax": "tìm giá trị nhỏ nhất / lớn nhất bằng hằng đẳng thức",
             "rational_equation": "phương trình chứa ẩn ở mẫu (nhắc điều kiện xác định và đối chiếu)",
             "quadratic_product": "phương trình bậc hai đưa về phương trình tích (nói đủ các nghiệm)"}.get(
        (sc.get("source_meta") or {}).get("topic"), "phương trình / bất phương trình")
    return PROMPT.format(topic=topic, problem=sc["problem"]["math"], answer=sc["answer"]["math"], trap=trap, steps=lines, check=chk)


def apply(sc: dict, reply: dict) -> tuple[dict, list[str]]:
    """Ghép lời AI vào bản sao kịch bản, câu nào không qua kiểm chứng thì giữ lời mẫu. Trả (kịch bản, ghi chú)."""
    out = copy.deepcopy(sc)
    notes = []
    scn = out["scenes"][0]
    by = {s["id"]: s for s in scn["steps"]}

    def ok_len(t, n):
        return isinstance(t, str) and 0 < len(t.split()) <= n

    says = reply.get("say") if isinstance(reply.get("say"), dict) else {}
    for k, v in says.items():
        if k in by and ok_len(v, 40):
            by[k]["say"] = v.strip()
    if ok_len(reply.get("hook"), 26):
        out["hook"] = reply["hook"].strip()
    if ok_len(reply.get("check"), 40) and scn.get("check"):
        scn["check"]["say"] = reply["check"].strip()
    if ok_len(reply.get("outro"), 40):
        out["outro"] = {"say": reply["outro"].strip()}
    cap = reply.get("caption")
    if isinstance(cap, str) and 0 < len(cap) <= 200:
        out["caption"] = cap.strip()
    # kiểm chứng: câu có số lạ / câu mở có số -> lời mẫu
    for _ in range(2):
        bad = {i["where"] for i in mc.check_script(out) if i["level"] == "warn" and i["msg"].startswith("Lời có số")}
        if mc.spoken_numbers(out.get("hook", "")) or re.search(r"\d", out.get("hook", "")):
            bad.add("hook")
        if re.search(r"\d", out.get("caption", "").split("#")[0]):
            out["caption"] = sc["caption"]
            notes.append("caption có chữ số — giữ caption mẫu")
        if not bad:
            break
        for w in bad:
            if w == "hook":
                out["hook"] = sc["hook"]
            elif w == "outro":
                out["outro"] = sc["outro"]
            elif w == "check":
                scn["check"]["say"] = sc["scenes"][0]["check"]["say"]
            elif w in by:
                by[w]["say"] = next(s["say"] for s in sc["scenes"][0]["steps"] if s["id"] == w)
            notes.append(f"{w}: lời AI có số không có trong bài — giữ lời mẫu")
    out.setdefault("source_meta", {})["narration"] = "ai"
    return out, notes


def narrate(sc: dict, provider: str | None = None) -> tuple[dict, list[str]]:
    from ... import ai
    try:
        text = ai.ask(prompt(sc), provider=provider, timeout=240)
    except ai.AIError as e:
        return sc, [f"AI không viết được lời ({e}) — dùng lời mẫu"]
    reply = _extract(text)
    if not reply:
        return sc, ["AI không trả JSON — dùng lời mẫu"]
    return apply(sc, reply)
