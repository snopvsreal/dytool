"""Webhook của API giọng nói (người dùng 2026-12-23, đợt 3): việc nền kết thúc thì POST về `webhook_url` app gửi kèm lúc giao việc.

Ký theo chuẩn Standard Webhooks (header webhook-id / webhook-timestamp / webhook-signature, có thư viện sẵn cho mọi ngôn ngữ) bằng mã ký riêng
của từng khoá. Nội dung chỉ có trạng thái + địa chỉ tải (cần khoá), không có chữ của bài. Trạng thái gửi nằm trong job.json nên mở lại app thì
gửi tiếp; mã sự kiện giữ nguyên qua các lần thử để bên nhận bỏ bản trùng.

Địa chỉ nhận: gọi từ chính máy này thì trỏ được localhost / mạng nhà / internet; máy khác trong mạng chỉ trỏ được về chính nó hoặc https ngoài
internet — không thì khoá trên máy khác mượn được dytool để gọi vào dịch vụ nội bộ của máy này. Phân giải tên, kiểm IP rồi nối ĐÚNG IP đó."""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .voice_api_jobs import ACTIVE

TRIES = (0, 10, 60, 300)            # giây chờ trước mỗi lần thử
TIMEOUT = 10
FIELDS = ("id", "type", "status", "created_at", "finished_at", "expires_at", "error", "result", "url")


def new_secret() -> str:
    return "whsec_" + base64.b64encode(secrets.token_bytes(24)).decode()


def sign(secret: str, mid: str, ts: int, body: bytes) -> str:
    k = base64.b64decode(secret.removeprefix("whsec_"))
    return "v1," + base64.b64encode(hmac.new(k, f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()


def target(url: str, caller: str, closed: set[int]) -> tuple[str, str, int]:
    """Kiểm địa chỉ nhận -> (IP sẽ nối, tên máy, cổng). Không được phép thì ValueError có lời giải thích."""
    try:
        u = urlsplit(url)
        host, port = u.hostname or "", u.port or (443 if u.scheme == "https" else 80)
    except ValueError as e:
        raise ValueError("webhook_url không hợp lệ") from e
    if u.scheme not in ("http", "https") or not host or u.username is not None or len(url) > 1000 or any(ord(c) < 33 for c in url):
        raise ValueError("webhook_url phải là địa chỉ http:// hoặc https://, không kèm tên / mật khẩu")
    try:
        ips = {x[4][0].split("%")[0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError) as e:
        raise ValueError(f"webhook_url: không tìm thấy máy '{host[:80]}'") from e
    plain = lambda s: getattr(a := ipaddress.ip_address(s), "ipv4_mapped", None) or a
    me, good = plain(caller), []
    for s in sorted(ips, key=lambda s: ":" in s):          # IPv4 trước: app trên máy này thường chỉ nghe IPv4
        a = plain(s)
        inside = a.is_loopback or a.is_private
        if a.is_link_local or a.is_multicast or a.is_unspecified or (a.is_reserved and not a.is_loopback) or not (inside or a.is_global):
            raise ValueError("webhook_url trỏ tới địa chỉ không dùng được")
        if inside and port in closed:
            raise ValueError("webhook_url không được trỏ về cổng của dytool")
        if not me.is_loopback and a != me and not (a.is_global and u.scheme == "https"):
            raise ValueError("Gọi từ máy khác: webhook_url chỉ được là chính máy đó, hoặc địa chỉ https:// ngoài internet")
        good.append(str(a))
    return good[0], host, port


class Hooks:
    """Luồng gửi webhook. Việc đã kết thúc mà hook còn "wait" / "pending" tới giờ thì gửi."""

    def __init__(self, api):
        self.api = api
        self._go = threading.Event()
        self._t: threading.Thread | None = None
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(4, "voice-api-hook")        # 1 đích chậm không giữ chân các đích khác
        self._busy: set[str] = set()

    def make(self, url, caller: str, base: str) -> dict | None:
        """webhook_url app gửi -> phần lưu trong việc. None = không xin."""
        if url in (None, ""):
            return None
        if not isinstance(url, str):
            raise ValueError("webhook_url phải là chữ")
        target(url, caller, self.api.closed_ports())
        return {"url": url, "from": caller, "base": base, "state": "wait", "tries": 0, "next": 0, "id": "msg_" + secrets.token_hex(12)}

    def wake(self) -> None:
        with self._lock:
            if not (self._t and self._t.is_alive()):
                self._t = threading.Thread(target=self._loop, daemon=True, name="voice-api-hooks")
                self._t.start()
        self._go.set()

    def _due(self) -> tuple[list, float]:
        rows = [r for r in self.api.box.all() if r.get("hook") and r["status"] not in ACTIVE and r["hook"]["state"] in ("wait", "pending") and r["id"] not in self._busy]
        now = time.time()
        return [r for r in rows if r["hook"]["next"] <= now], min((r["hook"]["next"] for r in rows), default=now + 3600)

    def _loop(self) -> None:
        while True:
            self._go.clear()
            due, nxt = self._due() if self.api._srv else ([], time.time() + 3600)
            for r in due:
                self._busy.add(r["id"])
                self._pool.submit(self._one, r)
            if not due:
                self._go.wait(max(0.5, min(60, nxt - time.time())))

    def _one(self, r: dict) -> None:
        try:
            self._send(r)
        except Exception as e:              # noqa: BLE001 — lỗi lạ (ổ đĩa…): thôi, đừng gửi mãi
            r["hook"].update(state="failed", error=type(e).__name__)
            try:
                self.api.box.save(r)
            except OSError:
                pass
        finally:
            self._busy.discard(r["id"])
            self._go.set()

    def _send(self, r: dict) -> None:
        import httpx
        h, key = r["hook"], next((k for k in self.api.keys if k["id"] == r["key"]), None)
        h["tries"] += 1
        err = ""
        if key is None:                     # khoá đã thu hồi: không còn ai nhận hợp lệ
            h.update(state="failed", error="Khoá API đã bị thu hồi")
            return self.api.box.save(r)
        try:
            ip, host, port = target(h["url"], h["from"], self.api.closed_ports())
            v, ts = self.api.view(r, h["base"], False), int(time.time())
            body = json.dumps({"type": "job." + r["status"], "timestamp": datetime.fromtimestamp(ts, timezone.utc).isoformat(),
                               "data": {k: v[k] for k in FIELDS}}, ensure_ascii=False).encode()
            u = httpx.URL(h["url"])
            at = u.netloc.decode("latin-1")
            with httpx.Client(timeout=TIMEOUT, trust_env=False, follow_redirects=False) as c, \
                    c.stream("POST", u.copy_with(host=ip, port=port), content=body, extensions={"sni_hostname": host}, headers={
                        "host": at, "content-type": "application/json", "user-agent": "dytool-webhook/1", "webhook-id": h["id"],
                        "webhook-timestamp": str(ts), "webhook-signature": sign(self.api.hook_secret(key["id"]), h["id"], ts, body)}) as x:
                if not 200 <= x.status_code < 300:          # không đọc nội dung trả về
                    err = f"HTTP {x.status_code}"
        except ValueError as e:
            err = str(e)
        except httpx.HTTPError as e:
            err = type(e).__name__
        if not err:
            h.update(state="delivered", error="")
        elif h["tries"] >= len(TRIES):
            h.update(state="failed", error=err)
            self.api.note({"at": time.time(), "key": r["key_name"], "ip": "", "status": 502, "what": f"Webhook tới {urlsplit(h['url']).hostname}",
                           "note": f"Gửi {h['tries']} lần không được: {err}"})
        else:
            h.update(state="pending", error=err, next=time.time() + TRIES[h["tries"]])
        self.api.box.save(r)
