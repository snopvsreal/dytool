"""Thông báo của dytool: thẻ nổi góc dưới bên phải mọi trang (người dùng 2026-12-23: "đăng nhập xong không thấy hiện thông báo gì,
thiết kế thanh thông báo ở góc dưới bên phải cho các thông báo của dytool").

Chỉ báo KẾT QUẢ (xong / lỗi / cần bạn xử lý); tiến độ vẫn chỉ ở thanh trạng thái dưới đáy. `push()` gọi được từ luồng bất kỳ; trang
đang mở nhận kèm phản hồi của /partials/runcard (2 s / lần, header X-Dy-Notices), không thêm lượt hỏi nào. Nhớ trong bộ nhớ, tắt app là
hết; lịch sử đầy đủ là Nhật ký. `observe()` tự đổi việc vừa xong / lỗi của activity.build thành thông báo -> nguồn việc nền mới đã khai
ở activity.py thì không cần gọi push."""
from __future__ import annotations

import json
import threading
import time
from collections import deque

LEVELS = ("ok", "warn", "err")
KEEP_S = 600                    # trang ẩn lâu rồi mở lại: chỉ nhận tin trong 10 phút gần nhất
QUIET = {"scan", "download"}    # chạy tự động làm liên tục -> xong thì không báo (lỗi vẫn báo)

_lock = threading.Lock()
_items: deque[dict] = deque(maxlen=40)
_seq = int(time.time() * 1000)  # tăng dần cả khi app khởi động lại -> trang đang mở không bỏ sót tin mới
_seen: set | None = None


def _cut(s: str, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def push(title: str, text: str = "", level: str = "ok", *, key: str = "", href: str = "", vview: str = "") -> None:
    """key: tin cùng key thay thẻ cũ (đếm ×N) thay vì xếp thêm. href / vview "<kênh>:<video>": nút mở trên thẻ."""
    global _seq
    with _lock:
        _seq += 1
        _items.append({"id": _seq, "at": time.time(), "level": level if level in LEVELS else "ok", "title": _cut(title, 90),
                       "text": _cut(text, 180), "key": key or title, "href": href, "vview": vview})


def seq() -> int:
    return _seq


def since(n: int) -> list[dict]:
    old = time.time() - KEEP_S
    with _lock:
        return [x for x in _items if x["id"] > n and x["at"] > old]


def header(n: int) -> str:
    """JSON chỉ ASCII cho header HTTP; tối đa 6 tin mới nhất (header không được quá dài)."""
    xs = since(n)[-6:]
    return json.dumps([{k: v for k, v in x.items() if k != "at" and v} for x in xs]) if xs else ""


def observe(acts: list[dict]) -> None:
    """Việc vừa kết thúc trong activity.build -> thông báo. Lần đầu chỉ ghi nhớ (việc cũ từ trước không báo lại)."""
    global _seen
    now, new = time.time(), []
    with _lock:
        first, cur = _seen is None, set()
        for a in acts:
            for r in a["recent"]:
                k = (a["key"], r["title"], r["at"])
                cur.add(k)
                if first or k in _seen or r.get("quiet") or r.get("text") == "Đã dừng":
                    continue
                if r["ok"] and r.get("kind") in QUIET or a["key"] == "edit" and now - r["at"] > 60:
                    continue
                new.append((a["key"], r))
        _seen = cur if first else (_seen | cur if len(_seen) < 2000 else cur)
    for app, r in new:
        t = _cut(r["title"], 70)
        push(f"{t}: {'xong' if r['ok'] else 'lỗi'}", r.get("text") or "", "ok" if r["ok"] else "err",
             key=f"{app}:{t}:{r['ok']}", vview=r.get("vview") or "")
