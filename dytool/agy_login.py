"""Đăng nhập Antigravity CLI (`agy`) ngay trong khung trình duyệt của dytool, không cửa sổ đen (người dùng 2026-12-23).

Chạy bằng `dytool agy-login` (tiến trình riêng); trạng thái ở data/antigravity_login.json (loginstate.AGY_STEPS).

Dùng đúng cách Google viết sẵn cho máy không tự mở được trình duyệt: `agy login --no-browser` in ra đường dẫn đăng nhập rồi chờ
dán lại địa chỉ trang kết quả. dytool mở đường dẫn đó trong hồ sơ riêng (data/antigravity), người dùng tự đăng nhập + tự bấm cho
phép (tool không đọc mật khẩu, không bấm hộ), trang kết quả hiện thì chuyển địa chỉ của nó cho agy. Phiên đăng nhập do agy tự
giữ (Windows Credential Manager); dytool không thấy token, không ghi địa chỉ / mã ra nhật ký.
Google chặn trình duyệt trong khung -> mở cách cũ (`ai.login`: trình duyệt mặc định của máy)."""
from __future__ import annotations

import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

CALLBACK = ("antigravity.google", "/oauth-callback")
URL_RE = re.compile(r"https://accounts\.google\.com/\S+")


class AgyError(RuntimeError):
    pass


def callback(url: str, state: str) -> str:
    """'ok' = trang kết quả đúng lần đăng nhập này, có mã · 'denied' = người dùng bấm từ chối · 'error' = Google báo lỗi khác · '' = trang khác."""
    u = urlsplit(url)
    if u.scheme != "https" or (u.hostname, u.path.rstrip("/")) != CALLBACK:
        return ""
    q = parse_qs(u.query)
    if q.get("state") != [state]:
        return ""
    return "ok" if q.get("code") else "denied" if q.get("error") == ["access_denied"] else "error"


def blocked(url: str) -> bool:
    """Trang "Trình duyệt hoặc ứng dụng này có thể không an toàn" của Google."""
    u = urlsplit(url)
    return u.hostname == "accounts.google.com" and "/signin/rejected" in u.path


class Agy:
    """1 lần `agy login --no-browser`: đọc đường dẫn, rồi nhận địa chỉ trang kết quả qua stdin."""

    def __init__(self, exe: str, env: dict):
        self.lines: list[str] = []
        self.p = subprocess.Popen([exe, "login", "--no-browser"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                  env=env, cwd=str(Path.home()))
        self._t = threading.Thread(target=self._read, daemon=True, name="agy-read")
        self._t.start()

    def _read(self):
        for ln in self.p.stdout:
            self.lines.append(ln.strip())

    def url(self, wait: float = 60) -> str:
        end = time.time() + wait
        while time.time() < end:
            for ln in list(self.lines):
                if m := URL_RE.search(ln):
                    return m.group(0)
            if self.p.poll() is not None and not self._t.is_alive():
                break
            time.sleep(0.2)
        raise AgyError("Antigravity CLI không đưa ra trang đăng nhập — bấm Đăng nhập để thử lại")

    def finish(self, url: str, wait: float = 90) -> None:
        try:
            self.p.stdin.write(url + "\n")
            self.p.stdin.close()
            rc = self.p.wait(wait)
        except (OSError, ValueError):
            rc = 1
        except subprocess.TimeoutExpired:
            raise AgyError("Antigravity CLI không xác nhận được đăng nhập (mạng chậm?) — bấm Đăng nhập để thử lại") from None
        if rc != 0:
            self._t.join(5)
            err = next((ln for ln in reversed(self.lines) if ln.startswith("Error:")), "")
            code = (parse_qs(urlsplit(url).query).get("code") or [""])[0]
            err = re.sub(r"https?://\S+", "…", err.replace(code, "…") if code else err)[:200]     # mã không ra nhật ký
            raise AgyError(f"Antigravity CLI từ chối: {err or f'mã {rc}'} — bấm Đăng nhập để thử lại")

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.kill()


def browser_login(data_dir: Path, timeout_min: int = 10) -> str:
    """Trả câu kết quả; lỗi -> AgyError (đã ghi vào thanh tiến trình)."""
    from playwright.sync_api import sync_playwright

    from . import ai, browsers
    from . import loginstate as ls
    st, steps = data_dir / "antigravity_login.json", ls.AGY_STEPS
    ls.write(st, steps, steps[0])
    agy = None
    try:
        exe = ai.exe("gemini")
        if not exe:
            raise AgyError("Chưa cài Antigravity CLI — bấm Cài trước")
        with sync_playwright() as pw:
            try:
                ctx = browsers.attach(pw, data_dir / "antigravity", headless=False)
            except browsers.BrowserError as e:
                raise AgyError(str(e)) from e
            try:
                agy = Agy(exe, ai._env())
                url = agy.url()
                state = (parse_qs(urlsplit(url).query).get("state") or [""])[0]
                if not state:
                    raise AgyError("Trang đăng nhập của Antigravity khác cấu trúc quen thuộc — dùng ⋯ › Đăng nhập bằng "
                                   "trình duyệt thường")
                seen: list[str] = []            # trang kết quả có thể tự đổi địa chỉ ngay -> bắt từ lúc trang được gọi
                ctx.on("request", lambda r: seen.append(r.url) if callback(r.url, state) else None)
                page = browsers.login_page(ctx)
                ls.write(st, steps, steps[1], wait_sec=90)
                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=90_000)
                except Exception as e:          # noqa: BLE001 — tải chậm: người dùng vẫn đăng nhập được trong khung
                    print(f"Trang đăng nhập Google tải chậm ({type(e).__name__})", flush=True)
                ls.write(st, steps, steps[2], wait_sec=timeout_min * 60)
                end = time.time() + timeout_min * 60
                while not seen:
                    pages = [p for p in ctx.pages if not p.is_closed()]
                    if not pages:
                        raise AgyError("Cửa sổ đăng nhập đã bị đóng — bấm Đăng nhập để thử lại")
                    urls = [p.url for p in pages]
                    seen += [u for u in urls if callback(u, state)]
                    if not seen and any(blocked(u) for u in urls):
                        ai.login("gemini")
                        raise AgyError("Google không cho đăng nhập trong khung này — dytool đã mở trình duyệt thường của máy, "
                                       "đăng nhập tiếp ở đó")
                    if time.time() > end:
                        raise AgyError(f"Hết {timeout_min} phút mà chưa đăng nhập xong — bấm Đăng nhập để thử lại")
                    if agy.p.poll() is not None:
                        raise AgyError("Antigravity CLI đã dừng giữa chừng — bấm Đăng nhập để thử lại")
                    try:
                        pages[0].wait_for_timeout(500)      # không time.sleep: chặn xử lý sự kiện của Playwright
                    except Exception:           # noqa: BLE001 — tab vừa đóng
                        time.sleep(0.3)
                got = callback(seen[0], state)
                if got == "error":
                    raise AgyError("Google báo lỗi khi đăng nhập — bấm Đăng nhập để thử lại")
                if got != "ok":
                    raise AgyError("Bạn chưa cho phép Antigravity dùng tài khoản Google — bấm Đăng nhập để thử lại")
                ls.write(st, steps, steps[3])
                agy.finish(seen[0])
                if not ai.logged_in("gemini", fresh=True):
                    raise AgyError("Antigravity CLI vẫn báo chưa đăng nhập — bấm Đăng nhập để thử lại")
            finally:
                try:
                    ctx.close()
                except Exception:               # noqa: BLE001
                    pass
    except (AgyError, ai.AIError) as e:
        ls.fail(st, str(e))
        raise AgyError(str(e)) from e
    except Exception as e:                      # noqa: BLE001 — trình duyệt mất kết nối…; không in chi tiết (có thể chứa địa chỉ)
        msg = f"Trình duyệt đăng nhập gặp lỗi ({type(e).__name__}) — bấm Đăng nhập để thử lại"
        ls.fail(st, msg)
        raise AgyError(msg) from e
    finally:
        if agy:
            agy.close()
    msg = "Đã đăng nhập Antigravity CLI"
    ls.write(st, steps, steps[3], state="done", msg=msg)
    return msg
