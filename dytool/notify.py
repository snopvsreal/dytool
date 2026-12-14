"""Báo qua Telegram (người dùng 2026-11-30, gợi ý tính năng số 6): có video chờ duyệt, Douyin đòi xác minh, đăng lỗi.

Người dùng tự tạo bot bằng @BotFather (lấy token), nhắn /start cho bot, rồi ở Cài đặt › Thông báo bấm "Tìm chat"
(getUpdates lấy chat_id) — dytool chỉ gửi tới đúng chat đó. Cấu hình ở data/telegram.json (data/ không lên git, không
phục vụ tĩnh). Chưa cấu hình / tắt -> mọi hàm im lặng.

Gửi ở luồng nền, không chặn worker. Video chờ duyệt gộp lại: tối đa 1 tin / REVIEW_EVERY giây ("Có N video mới chờ duyệt")."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "telegram.json"
API = "https://api.telegram.org"
TOKEN_RE = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{30,50}$")
EVENTS = {"review": "Video mới chờ duyệt", "captcha": "Douyin đòi xác minh (captcha)", "failed": "Đăng lỗi"}
REVIEW_EVERY = 15 * 60

_lock = threading.Lock()
_pending = {"review": 0, "names": []}
_last_review = 0.0
_flusher: threading.Thread | None = None


class NotifyError(RuntimeError):
    pass


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def masked(token: str) -> str:
    return (token.split(":")[0] + ":…" + token[-4:]) if token and ":" in token else ""


def enabled(event: str = "") -> bool:
    d = load()
    if not (d.get("token") and d.get("chat_id") and d.get("on", True)):
        return False
    return not event or (d.get("events") or {}).get(event, True)


def _call(token: str, method: str, **params) -> dict:
    import httpx
    if not TOKEN_RE.match(token or ""):
        raise NotifyError("Token bot không đúng dạng — chép nguyên token @BotFather gửi (dạng 123456:ABC…)")
    try:
        r = httpx.post(f"{API}/bot{token}/{method}", json=params, timeout=15)
        js = r.json()
    except Exception as e:      # noqa: BLE001
        raise NotifyError(f"Không kết nối được Telegram: {e}") from e
    if not js.get("ok"):
        desc = str(js.get("description") or r.status_code)
        if r.status_code == 401 or "Unauthorized" in desc:
            raise NotifyError("Token bot không đúng hoặc đã bị thu hồi — lấy lại token ở @BotFather")
        if "chat not found" in desc:
            raise NotifyError("Không thấy cuộc trò chuyện — nhắn 1 tin cho bot trước rồi bấm lấy chat lại")
        raise NotifyError(f"Telegram báo lỗi: {desc}")
    return js


def send(text: str, token: str = "", chat_id: str = "") -> None:
    d = load()
    token, chat_id = token or d.get("token", ""), chat_id or d.get("chat_id", "")
    if not token or not chat_id:
        raise NotifyError("Chưa có token bot / chat — làm theo hướng dẫn ở Cài đặt › Thông báo")
    _call(token, "sendMessage", chat_id=chat_id, text=text[:3900], disable_web_page_preview=True)


def find_chat(token: str) -> tuple[str, str]:
    """Chat mới nhất đã nhắn bot (getUpdates). -> (chat_id, tên). Chưa nhắn -> NotifyError."""
    js = _call(token, "getUpdates", limit=20)
    for u in reversed(js.get("result") or []):
        chat = ((u.get("message") or u.get("my_chat_member") or {}).get("chat")) or {}
        if chat.get("id"):
            name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) \
                or chat.get("username") or str(chat["id"])
            return str(chat["id"]), name
    raise NotifyError("Chưa thấy tin nhắn nào — mở Telegram, tìm bot của bạn, bấm Start (hoặc gửi /start) rồi thử lại")


def _bg(text: str) -> None:
    def run():
        try:
            send(text)
        except Exception as e:      # noqa: BLE001
            print("Gửi Telegram lỗi:", e, flush=True)
    threading.Thread(target=run, daemon=True, name="telegram").start()


def event(kind: str, text: str) -> None:
    """Báo 1 sự kiện (captcha / failed) ngay; "review" thì gộp (review_ready)."""
    if enabled(kind):
        _bg(f"dytool · {EVENTS.get(kind, kind)}\n{text}")


def review_ready(channel: str) -> None:
    """1 video edit xong chờ duyệt -> gộp, gửi tối đa 1 tin / REVIEW_EVERY."""
    global _flusher
    if not enabled("review"):
        return
    with _lock:
        _pending["review"] += 1
        if channel not in _pending["names"]:
            _pending["names"].append(channel)
        if _flusher is None or not _flusher.is_alive():
            _flusher = threading.Thread(target=_flush_loop, daemon=True, name="telegram-review")
            _flusher.start()


def _flush_loop() -> None:
    global _last_review, _flusher
    while True:
        wait = _last_review + REVIEW_EVERY - time.time()
        if wait > 0:
            time.sleep(min(wait, 60))
            continue
        with _lock:
            n, names = _pending["review"], list(_pending["names"])
            _pending["review"], _pending["names"] = 0, []
            if not n:
                # thôi chạy NGAY TRONG khoá: review_ready gọi sát lúc này sẽ thấy _flusher = None và bật luồng mới
                # (trước: nó thấy luồng còn sống, không bật -> tin bị giữ tới lần có video chờ duyệt kế)
                _flusher = None
                return
        _last_review = time.time()
        _bg(f"dytool · Có {n} video mới chờ duyệt ({', '.join(names)[:200]}) — mở dytool › Reup › Tổng quan để duyệt.")
