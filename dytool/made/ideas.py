"""Ý tưởng video cho dytool Create — phần DUY NHẤT dùng AI CLI (Claude / Codex / Gemini qua ai.ask).

Người dùng 2026-12-10: "ý tưởng phải hay, phải độc lạ xíu", "AI CLI chỉ để lấy ý tưởng, video vẫn dùng backend".
- 2 lượt hỏi AI: (1) nghĩ nhiều gấp đôi số cần, (2) tự chấm (độc lạ, câu mở gây tò mò, hợp người xem Việt) và chỉ giữ
  phần tốt nhất. Kèm danh sách ý tưởng đã có để không lặp; Python lọc thêm bằng độ giống chữ (difflib).
- Ý tưởng chỉ CHỌN dạng + kiểu + chủ đề (tên người / con vật / đồ vật trong danh sách cho phép) trong danh mục backend
  dựng được (formats.FORMATS). Ý tưởng cho dạng chưa có -> format "new" (gợi ý làm thêm, chưa dựng được video).
- Câu mở có chữ số bị bỏ (số do backend sinh, câu của AI không được nói số) — câu mở được đọc thành câu đầu video.
Lưu ở data/made/ideas.json; việc nghĩ ý tưởng chạy luồng nền (không giữ khoá GPU), trạng thái ở `job`.
"""
from __future__ import annotations

import difflib
import json
import random
import re
import threading
import time
from pathlib import Path

from . import formats

MAX_KEEP = 500
SIMILAR = 0.72
_ID_RE = re.compile(r"^i[0-9a-f]{10}$")


class IdeaError(RuntimeError):
    pass


def _json_block(text: str):
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        raise IdeaError("AI không trả về danh sách ý tưởng")
    try:
        return json.loads(m.group(0))
    except ValueError as e:
        raise IdeaError(f"AI trả về sai dạng JSON: {e}") from None


def catalog() -> str:
    """Danh mục cho AI: dạng -> kiểu -> mô tả; chủ đề dùng được cho toán đố."""
    lines = []
    for fk, f in formats.FORMATS.items():
        kinds = "; ".join(f"{k} = {v}" for k, v in f["kinds"].items()) or "(không có kiểu con, chỉ chọn độ khó)"
        lines.append(f'- format "{fk}" ({f["name"]}): kind: {kinds}')
    lines.append('- format "new": ý tưởng toán hay nhưng KHÔNG thuộc các dạng trên (gợi ý để làm thêm dạng mới).')
    lines.append(f'Chủ đề cho format "word": two_legs ∈ {formats.TWO_LEGS}, four_legs ∈ {formats.FOUR_LEGS}, '
                 f'object ∈ {formats.OBJECTS}, parent ∈ {formats.PARENTS}, names = 2 tên người Việt 1 âm tiết.')
    return "\n".join(lines)


SCHEMA = ('{"title": "tiêu đề video ngắn, gây tò mò (≤ 60 ký tự)", "hook": "câu mở đầu đọc to, 1–2 câu, KHÔNG có '
          'chữ số nào (viết chữ nếu cần)", "format": "seq|mental|shapes|word|new", "kind": "kiểu con hoặc \\"\\"", '
          '"level": "easy|medium|hard", "theme": {"names": [], "two_legs": "", "four_legs": "", "object": "", '
          '"parent": ""}, "angle": "điểm độc lạ / góc nhìn bất ngờ (1 câu)", "why": "vì sao người xem sẽ dừng lại '
          'xem + bình luận (1 câu)"}')


def _brainstorm_prompt(direction: str, n: int, level: str, avoid: list[str]) -> str:
    return (
        "Bạn là biên tập viên nội dung của một kênh TikTok / Facebook Reels Việt Nam về TOÁN TƯ DUY, khán giả là phụ "
        "huynh và học sinh tiểu học – THCS. Hãy nghĩ ý tưởng video ngắn (30–60 giây, dạng đố: nêu đề, đếm ngược cho "
        "người xem đoán, rồi giải từng bước).\n"
        "Yêu cầu: ý tưởng phải HAY và ĐỘC LẠ — có góc nhìn bất ngờ, cái bẫy thú vị, bối cảnh đời thường gần gũi "
        "với người Việt (chợ, Tết, trường học, gia đình…), tránh kiểu đề sáo mòn ai cũng làm. Câu mở đầu phải khiến "
        "người xem dừng lướt trong 2 giây đầu (thách thức, nghịch lý, so sánh bất ngờ), nhưng không câu view rẻ tiền, "
        "không nói sai sự thật.\n"
        "Video được dựng bằng phần mềm theo DANH MỤC dạng dưới đây — phần mềm tự sinh con số, đề và lời giải, nên ý "
        "tưởng chỉ cần chọn dạng / kiểu / chủ đề + viết tiêu đề và câu mở (KHÔNG nêu con số cụ thể). Phần lớn ý tưởng "
        "phải thuộc danh mục; được thêm tối đa 2 ý tưởng format \"new\" cho bài toán hay chưa có trong danh mục.\n\n"
        f"DANH MỤC:\n{catalog()}\n\n"
        + (f"Hướng người dùng muốn: {direction}\n" if direction else "Hướng: tuỳ bạn chọn, đa dạng các dạng.\n")
        + (f"Độ khó ưu tiên: {level}\n" if level else "")
        + ("Ý tưởng ĐÃ CÓ (không lặp lại, không na ná):\n- " + "\n- ".join(avoid[:80]) + "\n" if avoid else "")
        + f"\nHãy nghĩ {n} ý tưởng khác nhau. Trả về DUY NHẤT 1 mảng JSON, mỗi phần tử: {SCHEMA}")


def _critic_prompt(cands: list[dict], n: int) -> str:
    return (
        "Dưới đây là các ý tưởng video toán tư duy ngắn cho kênh Việt Nam. Hãy chấm từng ý tưởng theo 3 tiêu chí "
        "(0–10): độc lạ (không sáo mòn), sức hút của câu mở 2 giây đầu, hợp người xem Việt. Sửa câu chữ tiêu đề / câu "
        "mở cho sắc hơn nếu cần (giữ nguyên format / kind / theme, câu mở vẫn KHÔNG có chữ số). Chỉ giữ "
        f"{n} ý tưởng tốt nhất, sắp xếp từ hay nhất. Thêm trường \"score\" (0–10, trung bình 3 tiêu chí).\n"
        f"Trả về DUY NHẤT 1 mảng JSON cùng dạng các phần tử đầu vào (+ score).\n\n"
        + json.dumps(cands, ensure_ascii=False))


def _clean(x: dict) -> dict | None:
    if not isinstance(x, dict):
        return None
    fmt = x.get("format") if x.get("format") in (*formats.FORMATS, "new") else None
    if not fmt:
        return None
    title = " ".join(str(x.get("title") or "").split())[:80]
    if not title:
        return None
    kinds = formats.FORMATS.get(fmt, {}).get("kinds", {})
    kind = x.get("kind") if x.get("kind") in kinds else ""
    level = x.get("level") if x.get("level") in formats.LEVELS else ""
    hook = " ".join(str(x.get("hook") or "").split())[:240]
    if re.search(r"\d", hook):              # câu mở được đọc thành tiếng: không cho AI nói số
        hook = ""
    th = x.get("theme") if isinstance(x.get("theme"), dict) else {}
    theme = {}
    if fmt == "word":
        names = [n for n in (th.get("names") or []) if isinstance(n, str)][:2]
        if names:
            theme["names"] = names
        for k, pool in (("two_legs", formats.TWO_LEGS), ("four_legs", formats.FOUR_LEGS),
                        ("object", formats.OBJECTS), ("parent", formats.PARENTS)):
            if th.get(k) in pool:
                theme[k] = th[k]
    try:
        score = max(0.0, min(10.0, float(x.get("score", 0))))
    except (TypeError, ValueError):
        score = 0.0
    return {"title": title, "hook": hook, "format": fmt, "kind": kind, "level": level, "theme": theme,
            "angle": " ".join(str(x.get("angle") or "").split())[:240],
            "why": " ".join(str(x.get("why") or "").split())[:240], "score": round(score, 1),
            "desc": " ".join(str(x.get("desc") or "").split())[:600] if fmt == "new" else ""}


class Ideas:
    def __init__(self, root: Path):
        self.path = Path(root) / "ideas.json"
        self._lock = threading.Lock()
        self.job: dict = {"state": "idle"}

    # ---------------- dữ liệu

    def all(self) -> list[dict]:
        try:
            v = json.loads(self.path.read_text("utf-8"))
            return v if isinstance(v, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        items = items[:MAX_KEEP]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.path)

    def get(self, iid: str) -> dict | None:
        return next((x for x in self.all() if x["id"] == iid), None)

    def update(self, iid: str, **kw) -> dict:
        if not _ID_RE.match(iid or ""):
            raise IdeaError("Mã ý tưởng không hợp lệ")
        with self._lock:
            items = self.all()
            for x in items:
                if x["id"] == iid:
                    x.update(kw, updated=time.time())
                    self._save(items)
                    return x
        raise IdeaError("Không thấy ý tưởng này")

    def add(self, idea: dict, source: str = "") -> dict:
        """Lưu 1 ý tưởng (từ khung chat). Đã lưu (cùng tiêu đề) thì trả bản cũ."""
        with self._lock:
            items = self.all()
            for x in items:
                if x.get("title") == idea.get("title"):
                    return x
            x = {**idea, "id": "i" + "".join(random.choice("0123456789abcdef") for _ in range(10)),
                 "created": time.time(), "status": "new", "videos": [], "source": source}
            self._save([x] + items)
            return x

    def delete(self, iid: str) -> None:
        with self._lock:
            self._save([x for x in self.all() if x["id"] != iid])

    def _similar(self, a: str, pool: list[str]) -> bool:
        a = a.lower()
        return any(difflib.SequenceMatcher(None, a, b.lower()).ratio() >= SIMILAR for b in pool)

    # ---------------- nghĩ ý tưởng (luồng nền)

    def busy(self) -> bool:
        return self.job.get("state") == "running"

    def start(self, direction: str = "", count: int = 8, level: str = "", provider: str = "") -> None:
        from .. import ai
        if self.busy():
            raise IdeaError("Đang nghĩ ý tưởng — chờ xong lượt này")
        provider = provider if provider in ai.PROVIDERS else ""
        count = max(3, min(20, int(count or 8)))
        direction = " ".join(str(direction or "").split())[:400]
        self.job = {"state": "running", "msg": "Đang nghĩ ý tưởng…", "started": time.time(), "added": 0,
                    "provider": provider or (ai.active() or "")}
        threading.Thread(target=self._run, args=(direction, count, level, provider), daemon=True,
                         name="made-ideas").start()

    def _run(self, direction: str, count: int, level: str, provider: str) -> None:
        from .. import ai
        try:
            old = self.all()
            avoid = [x["title"] for x in old]
            self.job["msg"] = f"Lượt 1/2: nghĩ {count * 2} ý tưởng…"
            raw = _json_block(ai.ask(_brainstorm_prompt(direction, count * 2, level, avoid), provider or None,
                                     timeout=600))
            cands = [c for c in (_clean(x) for x in raw) if c]
            if not cands:
                raise IdeaError("AI không đưa ra ý tưởng nào dùng được")
            self.job["msg"] = f"Lượt 2/2: chấm và chọn {count} ý tưởng hay nhất…"
            try:
                best = _json_block(ai.ask(_critic_prompt(cands, count), provider or None, timeout=600))
                picked = [c for c in (_clean(x) for x in best) if c] or cands
            except Exception:       # noqa: BLE001 — lượt chấm lỗi thì giữ lượt 1
                picked = cands
            fresh, seen = [], list(avoid)
            for c in picked:
                if self._similar(c["title"], seen):
                    continue
                seen.append(c["title"])
                c.update(id="i" + "".join(random.choice("0123456789abcdef") for _ in range(10)),
                         created=time.time(), status="new", direction=direction, videos=[],
                         by=provider or ai.active() or "")
                fresh.append(c)
                if len(fresh) >= count:
                    break
            with self._lock:
                self._save(fresh + self.all())
            self.job.update(state="done", msg=f"Có {len(fresh)} ý tưởng mới", added=len(fresh), ended=time.time())
        except Exception as e:      # noqa: BLE001
            self.job.update(state="error", msg=str(e)[:300] or type(e).__name__, ended=time.time())
