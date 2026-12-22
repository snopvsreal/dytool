"""Mở dytool trên điện thoại / máy khác cùng wifi (người dùng 2026-11-30, gợi ý tính năng số 7: duyệt trên điện thoại).

Máy chủ chính vẫn chỉ nghe 127.0.0.1 (app desktop). Bật ở Cài đặt › Điện thoại -> thêm 1 máy chủ uvicorn THỨ 2 nghe
0.0.0.0:PORT (mặc định 8010) bọc app bằng `Gate`:
- chỉ nhận máy trong mạng riêng (10.x, 172.16–31.x, 192.168.x, 169.254.x, IPv6 fc00::/7 / fe80::/10) — không mở ra Internet
  kể cả khi router chuyển cổng;
- bắt đăng nhập mật khẩu (PBKDF2-SHA256, lưu băm trong data/remote.json), phiên = cookie ngẫu nhiên HttpOnly
  SameSite=Strict, giữ trong bộ nhớ (tắt app = đăng nhập lại); sai 5 lần / 5 phút / IP -> chặn 5 phút;
- chống CSRF như máy chủ chính: POST có Origin / Referer phải trùng Host thật;
- rồi đổi Host / Origin / Referer thành 127.0.0.1 để lớp `_request_guard` của app (chỉ nhận localhost) cho qua.
Windows sẽ hỏi cho phép python qua tường lửa lần đầu bật — bấm Cho phép (mạng riêng)."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "remote.json"
DEFAULT_PORT = 8010
COOKIE = "dy_remote"
_sessions: dict[str, float] = {}         # token -> hết hạn (unix)
SESSION_S = 30 * 86400
_fails: dict[str, list[float]] = {}
_server = {"srv": None, "thread": None, "port": 0}
_lock = threading.Lock()


def load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d, indent=2), encoding="utf-8")


def hash_pw(pw: str, salt: str = "") -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000)
    return f"{salt}${dk.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        salt, _ = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_pw(pw, salt), stored)


def private_ip(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_link_local or a.is_loopback


def lan_ips() -> list[str]:
    """Địa chỉ IPv4 của máy trong mạng nhà (để ghi link mở trên điện thoại)."""
    ips, primary = set(), ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))        # không gửi gì — chỉ để hệ điều hành chọn card mạng
        primary = s.getsockname()[0]            # card mạng chính (đường ra mặc định)
        ips.add(primary)
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    # wifi / mạng dây nhà thường là 192.168.x — xếp trước card ảo (Hyper-V / WSL hay là 172.x)
    ips = sorted((ip for ip in ips if private_ip(ip) and not ip.startswith("127.")),
                 key=lambda ip: (ip != primary, not ip.startswith("192.168."), ip))
    # 172.16–31.x thường là card ảo (Hyper-V / WSL / Docker) — điện thoại không vào được -> bỏ, TRỪ khi đó là card mạng
    # chính (có mạng nhà dùng dải 172.x — Codex soát 2026-12-05)
    virt = [ip for ip in ips if ip != primary and ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31]
    return [ip for ip in ips if ip not in virt] or ips


LOGIN_HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>dytool · Đăng nhập</title>
<style>body{font-family:system-ui,sans-serif;background:#f2f3f1;margin:0;display:grid;place-items:center;min-height:100vh}
form{background:#fff;border:1px solid #dfe2dd;padding:28px;width:min(340px,90vw)}h1{font-size:20px;margin:0 0 4px}
p{color:#5b625e;font-size:14px;margin:0 0 16px}input{width:100%;box-sizing:border-box;font-size:16px;padding:10px;border:1px solid #c9cec8;margin:0 0 12px}
button{width:100%;font-size:16px;padding:11px;background:#0f766e;color:#fff;border:0}.e{color:#a3241d}</style></head>
<body><form method="post" action="/remote-login"><h1>dytool</h1><p>Nhập mật khẩu đã đặt ở Cài đặt › Điện thoại trên máy tính.</p>
{err}<input type="password" name="pw" autocomplete="current-password" autofocus aria-label="Mật khẩu">
<input type="hidden" name="next" value="{next}"><button>Vào dytool</button></form></body></html>"""


class Gate:
    """ASGI: lớp bảo vệ trước app cho máy chủ mạng nhà (xem đầu file)."""

    def __init__(self, app, local_host: str):
        self.app = app
        self.local_host = local_host        # "127.0.0.1:8000"

    async def _send(self, send, status: int, body: str, headers: list | None = None, ctype="text/html; charset=utf-8"):
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", ctype.encode()), (b"cache-control", b"no-store")] + (headers or [])})
        await send({"type": "http.response.body", "body": body.encode("utf-8")})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ip = (scope.get("client") or ("", 0))[0]
        if not private_ip(ip):
            return await self._send(send, 403, "dytool chỉ mở cho máy trong cùng mạng nhà", ctype="text/plain; charset=utf-8")
        hdrs = {k.decode().lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        host = hdrs.get("host", "")
        # chống DNS rebinding: chỉ nhận địa chỉ IP mạng nhà (điện thoại mở bằng http://192.168.x.x:8010), không tên miền
        if not private_ip(urlsplit("//" + host).hostname or ""):
            return await self._send(send, 400, "Mở dytool bằng địa chỉ IP trong mạng nhà (vd http://192.168.1.5:8010)",
                                    ctype="text/plain; charset=utf-8")
        method = scope.get("method", "GET")
        if method not in ("GET", "HEAD", "OPTIONS"):
            src = hdrs.get("origin") or hdrs.get("referer")
            if src is not None and (src == "null" or urlsplit(src).netloc.lower() != host.lower()):
                return await self._send(send, 403, "Yêu cầu đến từ trang khác — đã chặn", ctype="text/plain; charset=utf-8")
        path = scope.get("path", "/")
        if path == "/remote-login":
            return await self._login(scope, receive, send, ip, hdrs)
        if not path.startswith("/static/") and not self._authed(hdrs.get("cookie", "")):
            nxt = path + ("?" + scope["query_string"].decode() if scope.get("query_string") else "")
            if hdrs.get("hx-request"):      # htmx: tải lại cả trang để hiện ô mật khẩu
                return await self._send(send, 401, "", headers=[(b"hx-refresh", b"true")])
            return await self._send(send, 200, LOGIN_HTML.replace("{err}", "").replace("{next}", _esc(nxt)))
        if path.startswith(("/host/", "/edit-app")) or path == "/edit":      # trình edit: file + AI của máy tính, không mở qua mạng nhà
            return await self._send(send, 404, "dytool Edit chỉ mở được trên máy tính", ctype="text/plain; charset=utf-8")
        if path.startswith("/voicestudio/api"):       # tạo / thu hồi khoá API, mở mạng nhà: chỉ làm trên máy tính
            return await self._send(send, 403, "Cài đặt API giọng nói chỉ đổi được trên máy tính", ctype="text/plain; charset=utf-8")
        # vào app: Host / Origin / Referer -> địa chỉ máy chủ chính để _request_guard (chỉ nhận localhost) cho qua
        new = []
        for k, v in scope.get("headers") or []:
            kl = k.decode().lower()
            if kl == "host":
                v = self.local_host.encode()
            elif kl in ("origin", "referer"):
                u = urlsplit(v.decode("latin-1"))
                v = u._replace(netloc=self.local_host).geturl().encode("latin-1")
            new.append((k, v))
        return await self.app({**scope, "headers": new}, receive, send)

    def _authed(self, cookie: str) -> bool:
        now = time.time()
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE and _sessions.get(v, 0) > now:
                return True
        return False

    async def _login(self, scope, receive, send, ip, hdrs):
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        form = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
        nxt = form.get("next") or "/"
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        now = time.time()
        recent = [t for t in _fails.get(ip, []) if now - t < 300]
        _fails[ip] = recent
        stored = load().get("password", "")
        if len(recent) >= 5:
            err = '<p class="e">Sai quá nhiều lần — thử lại sau 5 phút.</p>'
        elif stored and check_pw(form.get("pw", ""), stored):
            token = secrets.token_urlsafe(32)
            _sessions[token] = now + SESSION_S
            cookie = f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_S}"
            return await self._send(send, 303, "", headers=[(b"location", nxt.encode()), (b"set-cookie", cookie.encode())])
        else:
            _fails[ip].append(now)
            import asyncio
            await asyncio.sleep(1)      # chậm lại khi đoán mật khẩu
            err = '<p class="e">Sai mật khẩu.</p>'
        return await self._send(send, 200, LOGIN_HTML.replace("{err}", err).replace("{next}", _esc(nxt)))


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def running() -> int:
    s = _server["srv"]
    return _server["port"] if s is not None and _server["thread"] and _server["thread"].is_alive() else 0


def port_free(port: int) -> bool:
    """Cổng còn trống để máy chủ mạng nhà nghe (0.0.0.0)? Chương trình khác đang giữ -> False."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
        try:
            sk.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def serving_on(port: int) -> bool:
    """Máy chủ mạng nhà của chính dytool đang nghe đúng cổng này."""
    return running() and _server.get("port") == port


def start(app, local_port: int) -> int:
    """Bật máy chủ mạng nhà nếu đã bật trong cài đặt + có mật khẩu. Trả cổng (0 = không bật)."""
    import uvicorn
    d = load()
    if not (d.get("on") and d.get("password")):
        return 0
    with _lock:
        if running():
            return _server["port"]
        port = int(d.get("port") or DEFAULT_PORT)
        srv = uvicorn.Server(uvicorn.Config(Gate(app, f"127.0.0.1:{local_port}"), host="0.0.0.0", port=port,
                                            log_level="warning"))
        srv.install_signal_handlers = lambda: None      # chạy trong luồng phụ
        t = threading.Thread(target=srv.run, daemon=True, name="remote-server")
        t.start()
        _server.update(srv=srv, thread=t, port=port)
    return port


def stop() -> None:
    with _lock:
        s = _server["srv"]
        if s is not None:
            s.should_exit = True
        _server.update(srv=None, thread=None, port=0)
    _sessions.clear()
