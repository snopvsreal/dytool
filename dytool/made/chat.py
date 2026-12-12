"""Khung chat ý tưởng của dytool Create (người dùng 2026-12-10: "làm giao diện giống kiểu khung chat như các app AI",
"mở rộng được các ý tưởng khác").

- Mỗi cuộc trò chuyện = data/made/chats/<id>.json {id, title, created, updated, provider, messages}.
  Tin AI: {role: "ai", text, ideas: [...], state: pending | done | error}.
- AI CLI không nhớ hội thoại (mỗi lần gọi là 1 tiến trình mới) -> đề bài gửi kèm 12 tin gần nhất + danh mục dạng bài +
  tiêu đề ý tưởng đã lưu (không lặp).
- AI được nghĩ TỰ DO, kể cả ngoài danh mục (format "new" + `desc` = video trông thế nào) — ý tưởng loại này lưu được
  nhưng chưa dựng được video (cần viết thêm dạng bài trong formats.py). Ý tưởng thuộc danh mục: Tạo video = backend
  sinh đề / số / lời giải như mọi video khác; AI không viết số (ideas._clean bỏ câu mở có chữ số).
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
from pathlib import Path

from . import ideas as I

_ID_RE = re.compile(r"^c[0-9a-f]{10}$")
HISTORY = 12
MAX_CHATS = 200


class ChatError(RuntimeError):
    pass


def _rid(p: str) -> str:
    return p + "".join(random.choice("0123456789abcdef") for _ in range(10))


RULES = """Bạn là đồng biên tập của một kênh TikTok / Facebook Reels Việt Nam về TOÁN (khán giả: phụ huynh, học sinh
tiểu học – THCS, người lớn thích đố vui). Bạn trò chuyện với chủ kênh để nghĩ ý tưởng video ngắn 30–60 giây.

Cách trả lời:
- Viết tiếng Việt tự nhiên, thân thiện, ngắn gọn (tối đa khoảng 120 từ), như đang bàn ý tưởng với đồng nghiệp. Không
  dùng tiêu đề Markdown, không dùng bảng.
- Khi chủ kênh muốn ý tưởng, đưa ra ý tưởng HAY và ĐỘC LẠ: góc nhìn bất ngờ, cái bẫy thú vị, nghịch lý, bối cảnh đời
  thường Việt Nam (chợ, Tết, trường học, gia đình, xe máy, trà sữa…). Tránh đề sáo mòn. Câu mở phải khiến người xem
  dừng lướt trong 2 giây đầu, không câu view rẻ tiền, không nói sai sự thật toán học.
- Ý tưởng KHÔNG bị giới hạn trong danh mục: toán học có rất nhiều mảng (hình học, xác suất, nghịch lý, que diêm, đếm
  hình, logic, lịch sử toán, mẹo đời sống…). Nếu ý tưởng thuộc danh mục bên dưới thì chọn đúng format / kind (phần mềm
  dựng được video ngay); nếu không thì dùng format "new" và mô tả trong "desc" video trông thế nào (trên màn hình có gì,
  từng bước ra sao) để sau này làm thêm dạng mới.
- Phần mềm tự sinh con số, đề và lời giải cho ý tưởng thuộc danh mục — KHÔNG nêu con số cụ thể trong tiêu đề hay câu mở.
- Khi chủ kênh xin ý tưởng mà không nói số lượng, đưa 5–6 ý tưởng khác nhau, trộn cả ý tưởng dựng được ngay (thuộc
  danh mục) lẫn ý tưởng mới lạ.
- Nếu chủ kênh chỉ hỏi / bàn (không cần ý tưởng mới) thì trả lời, không cần đưa ý tưởng.

Định dạng BẮT BUỘC: viết lời trả lời trước, rồi xuống dòng ghi đúng chữ IDEAS: và 1 mảng JSON (mảng rỗng [] nếu không
có ý tưởng mới). Mỗi phần tử: """


def _strip_md(t: str) -> str:
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"^#+\s*", "", t, flags=re.M)
    return t.strip()


def parse_reply(raw: str) -> tuple[str, list[dict]]:
    """'lời trả lời … IDEAS: [ … ]' -> (lời, ý tưởng đã lọc). Không có IDEAS: thì lấy mảng JSON cuối nếu có."""
    raw = (raw or "").strip()
    text, arr = raw, None
    m = re.search(r"IDEAS\s*:\s*", raw)
    if m:
        text, rest = raw[:m.start()], raw[m.end():]
        j = re.search(r"\[.*\]", rest, re.S)
        if j:
            try:
                arr = json.loads(j.group(0))
            except ValueError:
                arr = None
    else:
        j = None
        for j in re.finditer(r"\[\s*\{.*\}\s*\]", raw, re.S):
            pass
        if j:
            try:
                arr = json.loads(j.group(0))
                text = raw[:j.start()]
            except ValueError:
                arr = None
    text = re.sub(r"```(?:json)?\s*$", "", text.strip()).strip()
    out = []
    for x in arr or []:
        c = I._clean(x)
        if c:
            c["iid"] = _rid("k")            # khoá trong tin (lưu / tạo video theo khoá này)
            out.append(c)
    return _strip_md(text), out


class Chats:
    def __init__(self, root: Path, ideas: I.Ideas):
        self.dir = Path(root) / "chats"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.ideas = ideas
        self._lock = threading.Lock()
        self._recover()

    # ---------------- dữ liệu

    def _path(self, cid: str) -> Path:
        if not _ID_RE.match(cid or ""):
            raise ChatError("Mã cuộc trò chuyện không hợp lệ")
        return self.dir / f"{cid}.json"

    def get(self, cid: str) -> dict | None:
        try:
            return json.loads(self._path(cid).read_text("utf-8"))
        except (OSError, ValueError, ChatError):
            return None

    def _put(self, c: dict) -> None:
        c["updated"] = time.time()
        p = self._path(c["id"])
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(p)

    def all(self) -> list[dict]:
        out = []
        for f in self.dir.glob("c*.json"):
            try:
                c = json.loads(f.read_text("utf-8"))
                out.append({k: c.get(k) for k in ("id", "title", "updated", "created")}
                           | {"n_ideas": sum(len(m.get("ideas") or []) for m in c.get("messages", [])),
                              "pending": any(m.get("state") == "pending" for m in c.get("messages", []))})
            except (OSError, ValueError):
                continue
        out.sort(key=lambda c: -(c.get("updated") or 0))
        return out

    def delete(self, cid: str) -> None:
        self._path(cid).unlink(missing_ok=True)

    def _recover(self) -> None:
        """App tắt lúc AI đang nghĩ -> tin đó thành lỗi (không treo 'đang nghĩ' mãi)."""
        for f in self.dir.glob("c*.json"):
            try:
                c = json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            bad = False
            for m in c.get("messages", []):
                if m.get("state") == "pending":
                    m.update(state="error", text="Bị ngắt vì app đã tắt — gửi lại tin nhắn.")
                    bad = True
            if bad:
                self._put(c)
        old = sorted(self.dir.glob("c*.json"), key=lambda f: f.stat().st_mtime)[:-MAX_CHATS]
        for f in old:
            f.unlink(missing_ok=True)

    # ---------------- gửi tin

    def send(self, cid: str, text: str, provider: str = "") -> str:
        from .. import ai
        text = str(text or "").strip()[:2000]
        if not text:
            raise ChatError("Chưa nhập nội dung")
        provider = provider if provider in ai.PROVIDERS else ""
        with self._lock:
            c = self.get(cid) if cid else None
            if c is None:
                c = {"id": _rid("c"), "title": " ".join(text.split())[:60], "created": time.time(), "messages": []}
            if any(m.get("state") == "pending" for m in c["messages"]):
                raise ChatError("AI đang trả lời tin trước — chờ một chút")
            c["provider"] = provider or c.get("provider") or ai.active() or ""
            c["messages"].append({"role": "user", "text": text, "at": time.time()})
            c["messages"].append({"role": "ai", "text": "", "ideas": [], "state": "pending", "at": time.time(),
                                  "provider": c["provider"]})
            self._put(c)
        threading.Thread(target=self._answer, args=(c["id"],), daemon=True, name="made-chat").start()
        return c["id"]

    def retry(self, cid: str) -> None:
        """Gửi lại tin cuối của người dùng (tin AI cuối bị lỗi)."""
        with self._lock:
            c = self.get(cid)
            if not c or not c["messages"] or c["messages"][-1].get("state") != "error":
                raise ChatError("Không có tin nào để gửi lại")
            c["messages"][-1].update(state="pending", text="", at=time.time())
            self._put(c)
        threading.Thread(target=self._answer, args=(cid,), daemon=True, name="made-chat").start()

    def _prompt(self, c: dict) -> str:
        hist = []
        for m in c["messages"][:-1][-HISTORY:]:
            if m["role"] == "user":
                hist.append(f"CHỦ KÊNH: {m['text']}")
            elif m.get("state") == "done":
                t = m.get("text") or ""
                if m.get("ideas"):
                    t += "\n(Ý tưởng đã đưa: " + "; ".join(x["title"] for x in m["ideas"]) + ")"
                hist.append(f"BẠN: {t}")
        saved = [x["title"] for x in self.ideas.all()][:60]
        return (RULES + I.SCHEMA.replace('"why":', '"desc": "chỉ với format new: video trông thế nào, 1–3 câu", "why":')
                + "\n\nDANH MỤC phần mềm dựng được:\n" + I.catalog()
                + ("\n\nÝ tưởng chủ kênh ĐÃ LƯU (đừng lặp):\n- " + "\n- ".join(saved) if saved else "")
                + "\n\nHỘI THOẠI:\n" + "\n".join(hist))

    def _answer(self, cid: str) -> None:
        from .. import ai
        c = self.get(cid)
        if not c:
            return
        try:
            raw = ai.ask(self._prompt(c), c.get("provider") or None, timeout=600)
            text, xs = parse_reply(raw)
            if not text and not xs:
                raise ChatError("AI không trả lời gì")
            upd = {"state": "done", "text": text, "ideas": xs}
        except Exception as e:      # noqa: BLE001
            upd = {"state": "error", "text": str(e)[:400] or type(e).__name__}
        with self._lock:
            c = self.get(cid)
            if c and c["messages"] and c["messages"][-1].get("state") == "pending":
                c["messages"][-1].update(upd, done_at=time.time())
                self._put(c)

    # ---------------- ý tưởng trong tin

    def find_idea(self, cid: str, key: str) -> tuple[dict, dict]:
        c = self.get(cid)
        if not c:
            raise ChatError("Không thấy cuộc trò chuyện")
        for m in c["messages"]:
            for x in m.get("ideas") or []:
                if x.get("iid") == key:
                    return c, x
        raise ChatError("Không thấy ý tưởng này")

    def mark(self, cid: str, key: str, **kw) -> None:
        with self._lock:
            c = self.get(cid)
            if not c:
                return
            for m in c["messages"]:
                for x in m.get("ideas") or []:
                    if x.get("iid") == key:
                        x.update(kw)
            self._put(c)

    def save_idea(self, cid: str, key: str) -> dict:
        c, x = self.find_idea(cid, key)
        idea = {k: v for k, v in x.items() if k not in ("iid", "saved_id", "made")}
        saved = self.ideas.add(idea, source=cid)
        self.mark(cid, key, saved_id=saved["id"])
        return saved
