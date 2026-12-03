"""Gợi ý nguồn video tốt hơn cho 1 kênh (người dùng 2026-12-02: "nguồn video chất lượng hơn với từ khoá"):

- keyword_ideas: AI đề xuất cụm từ khoá Douyin (tiếng Trung + nghĩa) theo chủ đề kênh, khác các từ đang dùng — người
  dùng tick chọn rồi mới thêm (không tự thêm nguồn);
- author_ideas: tác giả Douyin có ≥ 2 video được duyệt / đăng ở kênh này -> gợi ý theo dõi cả kênh của họ (nguồn kênh
  thường ổn định chất lượng hơn từ khoá);
- block_ideas: học từ video bị Bỏ — tác giả có ≥ 3 video bị bỏ mà chưa video nào được duyệt, hashtag xuất hiện ở ≥ 3 video
  bị bỏ mà không có ở video được duyệt -> gợi ý thêm vào danh sách chặn.
Chỉ đọc CSDL (nhanh), riêng keyword_ideas hỏi AI (~10–30 s)."""
from __future__ import annotations

import json
import re
from collections import Counter

GOOD = ("approved", "publish_now", "schedule_pending", "uploading", "scheduled", "uploaded")
TAG = re.compile(r"#([^#\s@]{2,24})")


def _lines(text: str) -> set[str]:
    return {x.strip().lower() for x in (text or "").replace(",", "\n").splitlines() if x.strip()}


def author_ideas(store, pid: int, s: dict, limit: int = 8) -> list[dict]:
    marks = ",".join("?" * len(GOOD))
    rows = store.q(
        "SELECT json_extract(meta, '$.author_sec') sec, MAX(json_extract(meta, '$.nickname')) nick, "
        f"SUM(status IN ({marks})) good, SUM(status='rejected') bad, COUNT(*) n, MAX(likes) top "
        "FROM videos WHERE page_id=? AND json_extract(meta, '$.author_sec') > '' "
        "GROUP BY sec HAVING good >= 2 ORDER BY good DESC, top DESC LIMIT 40", (*GOOD, pid))
    have = " ".join(r["value"] for r in store.q("SELECT value FROM sources WHERE page_id=? AND kind='channel'", (pid,)))
    blocked = _lines(s.get("block_authors", ""))
    out = []
    for r in rows:
        if r["sec"] in have or (r["nick"] or "").lower() in blocked or r["sec"].lower() in blocked:
            continue
        out.append({"sec": r["sec"], "nick": r["nick"] or "Tác giả Douyin", "good": r["good"], "bad": r["bad"],
                    "n": r["n"]})
        if len(out) >= limit:
            break
    return out


def block_ideas(store, pid: int, s: dict, limit: int = 8) -> list[dict]:
    marks = ",".join("?" * len(GOOD))
    out = []
    blocked = _lines(s.get("block_authors", ""))
    for r in store.q(
            "SELECT json_extract(meta, '$.author_sec') sec, MAX(json_extract(meta, '$.nickname')) nick, "
            f"SUM(status='rejected') bad, SUM(status IN ({marks})) good FROM videos WHERE page_id=? "
            "AND json_extract(meta, '$.nickname') > '' GROUP BY sec HAVING bad >= 3 AND good = 0 "
            "ORDER BY bad DESC LIMIT 20", (*GOOD, pid)):
        nick = r["nick"] or ""
        if nick.lower() in blocked or (r["sec"] or "").lower() in blocked:
            continue
        out.append({"kind": "author", "value": nick, "label": f"Tác giả “{nick}”", "why": f"{r['bad']} video bị bỏ, chưa video nào được duyệt"})
    bad_tags, good_tags = Counter(), Counter()
    for r in store.q("SELECT desc, status FROM videos WHERE page_id=? AND (status='rejected' OR status IN "
                     f"({marks})) ORDER BY updated_at DESC LIMIT 800", (pid, *GOOD)):
        tags = {t.lower() for t in TAG.findall(r["desc"] or "")}
        (bad_tags if r["status"] == "rejected" else good_tags).update(tags)
    words = _lines(s.get("block_words", ""))
    for t, n in bad_tags.most_common(30):
        if n < 3 or good_tags.get(t) or t in words or f"#{t}" in words:
            continue
        out.append({"kind": "word", "value": t, "label": f"#{t}", "why": f"có ở {n} video bị bỏ, không có ở video được duyệt"})
    return out[:limit]


def keyword_ideas(topic: str, existing: list[str], cfg: dict, n: int = 15) -> list[dict]:
    """AI đề xuất cụm từ khoá Douyin. Trả [{zh, vi}] (đã bỏ cụm trùng nguồn đang có). Lỗi -> ném RuntimeError."""
    from . import ai
    from .keywords import is_chinese
    topic = " ".join((topic or "").split())[:300]
    prompt = (
        "Mình làm kênh Facebook / TikTok tiếng Việt, đăng lại video ngắn tìm trên Douyin (TikTok Trung Quốc). "
        f"Chủ đề kênh: {topic or 'chưa rõ'}.\n"
        + (f"Từ khoá đang dùng: {', '.join(existing[:30])}.\n" if existing else "")
        + f"Đề xuất {n} cụm từ khoá TÌM KIẾM trên Douyin (tiếng Trung giản thể, 2–4 từ, đúng kiểu người Trung hay gõ / "
        "hashtag phổ biến) để ra nhiều video HOT, nhiều like, hợp chủ đề — KHÁC các từ đang dùng; đa dạng góc (đối tượng "
        "cụ thể, tình huống hài, cảm xúc, trào lưu). Không dấu câu, không #. Kèm nghĩa tiếng Việt ngắn.\n"
        'Chỉ trả về mảng JSON: [{"zh": "...", "vi": "..."}]')
    try:
        text = ai.ask(prompt)
        res = json.loads(text[text.find("["): text.rfind("]") + 1])
    except Exception as e:      # noqa: BLE001
        raise RuntimeError(f"AI chưa gợi ý được: {e}") from e
    have = {x.strip() for x in existing}
    out, seen = [], set()
    for it in res if isinstance(res, list) else []:
        if not isinstance(it, dict):
            continue
        zh = re.sub(r"[#，。！？、,.!?\s]+", " ", str(it.get("zh") or "")).strip()[:40]
        vi = " ".join(str(it.get("vi") or "").split())[:80]
        if not zh or not is_chinese(zh) or zh in have or zh in seen:
            continue
        seen.add(zh)
        out.append({"zh": zh, "vi": vi})
    return out[:n]
