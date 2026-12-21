"""Đăng nhập Hugging Face trong trình duyệt của tool -> tự lấy token + tự đồng ý điều khoản model khoá (G-OmniVoice).

Người dùng 2026-12-12: "login Hugging Face hãy làm tự động lấy key và chấp nhận như cách đã làm" (như ElevenLabs).
Chạy bằng `dytool hf-login` (tiến trình riêng); trạng thái ở data/hf_login.json (loginstate.HF_STEPS).

Token lấy bằng luồng OAuth "device code" chính thức của huggingface_hub (giống lệnh `hf auth login`): xin mã thiết bị,
mở trang xác nhận trong hồ sơ trình duyệt riêng (data/huggingface), người dùng tự đăng nhập (tool không đọc mật khẩu),
tool bấm nút cho phép trên trang đó; token (có làm mới tự động) lưu vào HF_HOME bằng huggingface_hub. Sau đó mở trang
model, bấm "Agree and access repository" (form …/ask-access) nếu model hỏi; model bắt điền thông tin thì để người dùng
điền + bấm, tool chờ tới khi tải được."""
from __future__ import annotations

import threading
import time
from pathlib import Path

SITE = "https://huggingface.co"


class HFError(RuntimeError):
    pass


_ALLOW_JS = r"""([code, byUser]) => {
  // 2 trang của Hugging Face, trả {did, note}: did = 'code' đã điền mã / chọn xong, lượt sau bấm · 'click' đã bấm · '' chưa làm được gì
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const raw = code.replace(/[^a-zA-Z0-9]/g, '');
  const ok = /^(authorize|allow|approve|confirm|continue|submit|grant|cho phép|xác nhận|tiếp tục)/i;
  const no = /(deny|cancel|reject|decline|từ chối|huỷ|hủy)/i;
  const err = [...document.querySelectorAll('form [class*="red"], form .alert-error')].filter(vis)
    .map(e => e.innerText.trim()).filter(Boolean)[0] || '';
  const btn = [...document.querySelectorAll('button, input[type=submit]')].find(b => {
    const t = (b.innerText || b.value || '').trim(); return vis(b) && ok.test(t) && !no.test(t); });
  // trang 1: mã 8 ký tự = 8 ô rời, mỗi ô 1 chữ, không tên / id; đủ 8 ô thì nút Continue mới mở
  const form = document.querySelector('form[action*="/oauth/device/verify"]');
  const boxes = form ? [...form.querySelectorAll('input[type=text]')].filter(vis) : [];
  const typed = boxes.map(i => i.value).join('').replace(/[^a-zA-Z0-9]/g, '').toUpperCase();
  if (form && (!btn || btn.disabled || typed !== raw.toUpperCase())) {
    if (byUser && typed) return {did: '', note: 'người dùng đang nhập mã'};      // đã nhờ người dùng nhập -> không ghi đè
    const put = (i, v) => { i.focus(); i.value = v; i.dispatchEvent(new Event('input', {bubbles: true})); };
    if (boxes.length === raw.length) {
      for (const i of boxes) put(i, '');            // trang gộp chữ cũ với chữ mới -> xoá hết rồi mới điền
      boxes.forEach((i, k) => put(i, raw[k]));
    } else if (boxes.length === 1) put(boxes[0], code);
    else return {did: '', note: boxes.length + ' ô mã ' + err};
    return {did: 'code', note: err};
  }
  // trang 2: tài khoản có tổ chức -> bắt chọn quyền với tổ chức; chưa chọn thì trình duyệt chặn nút Authorize. dytool chỉ tải
  // model công khai -> luôn chọn "không cấp quyền tổ chức nào", kể cả khi trang chọn sẵn mục khác
  const orgs = [...document.querySelectorAll('input[type=radio][name=orgAccess]')];
  if (orgs.length) {
    const n = orgs.find(o => o.value === 'none');
    if (n && !n.checked) { n.click(); return {did: 'code', note: 'chọn không cấp quyền tổ chức'}; }   // lượt sau mới bấm: chờ trang vẽ lại
    if (!n || !n.checked) return {did: '', note: 'không chọn được mục quyền tổ chức'};
  }
  if (btn && !btn.disabled) { btn.click(); return {did: 'click', note: err}; }
  return {did: '', note: (btn ? 'nút đang khoá ' : 'không thấy nút ') + err};
}"""

_AGREE_JS = r"""() => {
  // model khoá: form …/ask-access. Có ô bắt buộc chưa điền -> để người dùng điền
  const f = document.querySelector('form[action$="/ask-access"]');
  if (!f) return 'none';
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  for (const i of f.querySelectorAll('input, select, textarea')) {
    if (!vis(i) || i.type === 'hidden' || i.type === 'submit') continue;
    if (i.type === 'checkbox') { if (i.required && !i.checked) return 'fields'; continue; }
    if (i.required && !i.value) return 'fields';
  }
  const b = f.querySelector('button[type=submit], button:not([type]), input[type=submit]');
  if (!b || b.disabled) return 'none';
  b.click();
  return 'clicked';
}"""

_WHO_JS = """async () => { try { const r = await fetch('/api/whoami-v2', {credentials: 'include'});
  if (!r.ok) return null; const j = await r.json(); return j && j.name ? String(j.name) : null; } catch (e) { return null; } }"""


def _pause(page, ms: int) -> None:
    try:
        page.wait_for_timeout(ms)          # không time.sleep: chặn xử lý sự kiện của Playwright
    except Exception:
        time.sleep(ms / 1000)


def _live_page(ctx):
    pages = [p for p in ctx.pages if not p.is_closed()]
    if not pages:
        raise HFError("Cửa sổ Hugging Face đã bị đóng — bấm Đăng nhập Hugging Face để thử lại")
    own = [p for p in pages if p.url.startswith(SITE)]
    return (own or pages)[-1]


def _who(page) -> str | None:
    try:
        return page.evaluate(_WHO_JS)
    except Exception:
        return None


def browser_login(data_dir: Path, timeout_min: int = 10) -> str:
    """Trả câu kết quả; lỗi -> HFError."""
    from huggingface_hub._login import _save_oauth_token
    from huggingface_hub.utils._oauth_device import poll_device_token, request_device_code
    from playwright.sync_api import sync_playwright

    from . import browsers, voice_model
    from . import loginstate as ls
    st = data_dir / "hf_login.json"
    steps = ls.HF_STEPS
    model = voice_model.G

    def fail(msg: str):
        ls.fail(st, msg)
        raise HFError(msg)

    ls.write(st, steps, steps[0])
    # đã có token dùng được -> chỉ còn bước đồng ý điều khoản
    token = voice_model.hf_token()
    if token and _access(model, token) == "token":
        token = ""
    got: dict = {}

    def new_code() -> dict:
        """Mã thiết bị chỉ sống 5 phút (đo 2026-12-12) -> xin SAU khi người dùng đã đăng nhập, hết hạn thì xin mã mới."""
        got.clear()
        try:
            d = request_device_code()
        except Exception as e:
            fail(f"Không xin được mã đăng nhập từ Hugging Face: {e}")

        def poll():
            try:
                got["resp"] = poll_device_token(d)
            except Exception as e:
                got["err"] = str(e)
        threading.Thread(target=poll, daemon=True, name="hf-poll").start()
        return d

    with sync_playwright() as pw:
        try:
            ctx = browsers.attach(pw, data_dir / "huggingface", headless=False)
        except browsers.BrowserError as e:
            fail(str(e))
        try:
            page = browsers.login_page(ctx)
            deadline = time.time() + timeout_min * 60
            if not token:
                ls.write(st, steps, "Tải huggingface.co", wait_sec=90)
                try:    # chưa đăng nhập -> trang đăng nhập; đã đăng nhập (hồ sơ dùng lần trước) -> trang chủ
                    page.goto(f"{SITE}/login", wait_until="domcontentloaded", timeout=90_000)
                except Exception as e:
                    print(f"Trang Hugging Face tải chậm ({type(e).__name__}) — cứ đăng nhập trong cửa sổ đang mở", flush=True)
                ls.write(st, steps, "Chờ bạn đăng nhập Hugging Face", wait_sec=timeout_min * 60)
                user, dev, clicks, last_click, opened, told = None, None, 0, 0.0, 0.0, False
                while "resp" not in got and time.time() < deadline:
                    try:
                        page = _live_page(ctx)
                    except HFError as e:
                        fail(str(e))
                    if user is None:
                        user = _who(page)
                        if user:
                            ls.write(st, steps, "Cấp quyền cho dytool", wait_sec=max(60, int(deadline - time.time())))
                    if user and (dev is None or "err" in got):
                        if dev is not None and "expired" not in got.get("err", "").lower():
                            fail(f"Hugging Face từ chối cấp quyền: {got['err']} — bấm Đăng nhập Hugging Face để thử lại")
                        dev, clicks = new_code(), 0     # lần đầu / mã hết hạn -> mã mới, mở lại trang xác nhận
                        try:
                            page.goto(dev["verification_uri"], wait_until="domcontentloaded", timeout=60_000)
                        except Exception:
                            pass
                        last_click = opened = time.time()
                        if told:        # đang nhờ người dùng bấm hộ -> mã trên thanh tiến trình phải là mã mới
                            told = False
                            opened -= 30
                    elif dev and "/login" in page.url:
                        pass            # Hugging Face bắt đăng nhập lại: để người dùng gõ, xong trang tự quay về bước xác nhận
                    elif dev and "/oauth" not in page.url and time.time() - last_click > 15:
                        try:    # trang không ở bước xác nhận (người dùng bấm đi chỗ khác) -> mở lại
                            page.goto(dev["verification_uri"], wait_until="domcontentloaded", timeout=60_000)
                        except Exception:
                            pass
                        last_click = time.time()
                    elif dev and "/oauth" in page.url and clicks < 6 and time.time() - last_click > 3:
                        try:    # điền mã thiết bị + bấm cho phép (2 trang: nhập mã, rồi xác nhận quyền)
                            r = page.evaluate(_ALLOW_JS, [dev["user_code"], told])
                            clicks += r["did"] == "click"
                            print(f"Cấp quyền: {page.url.split('?')[0]} — {r['did'] or 'chưa bấm được'} {r['note']}".rstrip(),
                                  flush=True)
                            if r["did"] == "code":      # nút Continue vừa mở khoá -> bấm ngay lượt kế
                                last_click = time.time() - 2
                            else:
                                last_click = time.time()
                        except Exception:
                            last_click = time.time()    # trang đang chuyển
                    if dev and not told and time.time() - opened > 30:
                        told = True     # trang đổi giao diện, tool không tự bấm được -> người dùng tự làm được với mã này
                        ls.write(st, steps, "Cấp quyền cho dytool", wait_sec=max(60, int(deadline - time.time())),
                                 msg=f"Tool chưa tự bấm được — trong cửa sổ: nhập mã {dev['user_code']} → Continue → "
                                     "Authorize (có hỏi quyền tổ chức thì chọn “Do not grant”)")
                    _pause(page, 1500)
                if "resp" not in got:
                    fail(f"Hết {timeout_min} phút mà chưa đăng nhập / cấp quyền Hugging Face — bấm Đăng nhập Hugging "
                         "Face để thử lại")
                ls.write(st, steps, "Lưu token")
                try:
                    _save_oauth_token(got["resp"])
                except Exception as e:
                    fail(f"Không lưu được token Hugging Face: {e}")
                voice_model.set_hf_token("")       # bỏ token dán tay cũ (nếu có) để dùng token vừa lấy
                token = voice_model.hf_token() or got["resp"]["access_token"]

            ls.write(st, steps, "Đồng ý điều khoản G-OmniVoice", wait_sec=max(60, int(deadline - time.time())))
            url = f"{SITE}/{model.repo}"
            asked, told = 0, False
            while time.time() < deadline:
                a = _access(model, token)
                if a == "ok":
                    break
                if a == "token":
                    fail("Token Hugging Face không dùng được — bấm Đăng nhập Hugging Face để thử lại")
                try:
                    page = _live_page(ctx)
                    if not page.url.startswith(url):
                        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                        _pause(page, 1500)
                    r = page.evaluate(_AGREE_JS) if asked < 3 else ""
                    if r == "clicked":
                        asked += 1
                        _pause(page, 3000)
                    elif r == "fields" and not told:
                        told = True
                        ls.write(st, steps, "Đồng ý điều khoản G-OmniVoice", wait_sec=max(60, int(deadline - time.time())),
                                 msg="Model hỏi thêm thông tin — điền trong cửa sổ rồi bấm nút đồng ý, tool tự nhận")
                except HFError as e:
                    fail(str(e))
                except Exception:
                    pass
                _pause(page, 2500)
            else:
                fail("Chưa được cấp quyền G-OmniVoice — mở trang model, bấm đồng ý điều khoản rồi thử lại")
            try:        # tên tài khoản cho trang Tài khoản (chỉ tên, không lưu gì khác)
                import json
                from huggingface_hub import HfApi
                name = str(HfApi().whoami(token=token).get("name") or "")
                if name:
                    (data_dir / "huggingface_account.json").write_text(json.dumps({"name": name}), "utf-8")
            except Exception:
                pass
            msg = "Đã đăng nhập Hugging Face và được cấp quyền G-OmniVoice"
            ls.write(st, steps, "Đồng ý điều khoản G-OmniVoice", state="done", msg=msg)
            return msg
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def _access(model, token: str) -> str:
    """'ok' tải được · 'token' token sai / hết hạn · 'terms' chưa được cấp quyền · 'net' lỗi mạng."""
    import httpx
    try:
        r = httpx.get(f"{SITE}/{model.repo}/resolve/{model.revision}/config.json",
                      headers={"Authorization": f"Bearer {token}"}, follow_redirects=True, timeout=30)
    except httpx.HTTPError:
        return "net"
    return {200: "ok", 401: "token", 403: "terms"}.get(r.status_code, "net")


def access() -> str:
    """Trạng thái quyền tải G-OmniVoice cho giao diện: 'ok' · 'token' (chưa đăng nhập) · 'terms' · 'net'."""
    from . import voice_model
    tok = voice_model.hf_token()
    return _access(voice_model.G, tok) if tok else "token"
