"""Passkey (WebAuthn) cho trình duyệt trong khung bên phải (người dùng 2026-12-12: "hỗ trợ quét passkey trong trình
duyệt đó" — đăng nhập Google bằng passkey trong khung bị kẹt ở "Verifying it's you…").

Hồ sơ no1tdBrowser trong khung chạy ẨN: Chromium ẩn KHÔNG có giao diện WebAuthn — navigator.credentials.get() chờ mãi, không
báo lỗi (đã đo 2026-12-12). Cách làm: thay navigator.credentials.get / create trong trang ĐANG XEM bằng hàm gửi yêu cầu
về dytool (Runtime.addBinding), dytool gọi API WebAuthn của Windows (webauthn.dll, qua thư viện fido2 của Yubico,
BSD-2) -> hộp "Windows Security" THẬT hiện lên trên cửa sổ dytool: Windows Hello (PIN / vân tay / khuôn mặt), khoá
bảo mật USB; Windows 11 23H2+ có thêm "điện thoại" (quét QR). Kết quả trả lại trang như trình duyệt thật.

An toàn: nguồn (origin) lấy từ CDP (ngữ cảnh chạy của khung chính), KHÔNG tin chữ trang gửi lên; rpId phải thuộc
origin đó (`fido2.rpid.verify_rp_id`, như trình duyệt). Chỉ khung chính của trang đang xem, 1 yêu cầu / lần. Hộp của
Windows luôn đòi người dùng xác nhận — dytool không bao giờ tự bấm / tự xác nhận.
"""
from __future__ import annotations

import json
import sys
import threading

AVAILABLE = False
if sys.platform == "win32":
    try:
        from fido2.client.windows import WindowsClient
        AVAILABLE = WindowsClient.is_available()
    except Exception:       # noqa: BLE001 — thiếu thư viện / Windows cũ: trang thấy "không hỗ trợ passkey"
        AVAILABLE = False

BINDING = "__dyPasskey"

# chạy trong trang (thế giới chính), trước mọi script của trang. Gửi yêu cầu qua binding, chờ __dyPasskeyDone.
HOOK = r"""(() => {
  if (window.__dyPasskeyHook || !window.PublicKeyCredential || !navigator.credentials) return;
  window.__dyPasskeyHook = 1;
  const bind = window.__dyPasskey; if (typeof bind !== 'function') return;
  try { delete window.__dyPasskey; } catch (e) {}
  const ON = __ON__;
  const C = navigator.credentials, oGet = C.get.bind(C), oCreate = C.create.bind(C);
  const wait = new Map(); let n = 0;
  const b64 = (buf) => { const u = buf instanceof ArrayBuffer ? new Uint8Array(buf) : new Uint8Array(buf.buffer, buf.byteOffset, buf.byteLength);
    let s = ''; for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
    return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); };
  const unb = (s) => { s = String(s).replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '=';
    const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
  const js = (v) => (v instanceof ArrayBuffer || ArrayBuffer.isView(v)) ? b64(v)
    : Array.isArray(v) ? v.map(js)
    : (v && typeof v === 'object') ? Object.fromEntries(Object.entries(v).filter(([, x]) => x !== undefined).map(([k, x]) => [k, js(x)]))
    : v;
  const put = (o, props) => { for (const [k, v] of Object.entries(props)) Object.defineProperty(o, k, { value: v, enumerable: true, configurable: true }); return o; };
  const cred = (j) => {
    const r = j.response || {}; let resp;
    if (r.attestationObject) {
      resp = put(Object.create(AuthenticatorAttestationResponse.prototype), {
        clientDataJSON: unb(r.clientDataJSON), attestationObject: unb(r.attestationObject),
        getTransports: () => r.transports || [], getAuthenticatorData: () => r.authenticatorData ? unb(r.authenticatorData) : new ArrayBuffer(0),
        getPublicKey: () => r.publicKey ? unb(r.publicKey) : null, getPublicKeyAlgorithm: () => r.publicKeyAlgorithm ?? -7 });
    } else {
      resp = put(Object.create(AuthenticatorAssertionResponse.prototype), {
        clientDataJSON: unb(r.clientDataJSON), authenticatorData: unb(r.authenticatorData), signature: unb(r.signature),
        userHandle: r.userHandle ? unb(r.userHandle) : null });
    }
    return put(Object.create(PublicKeyCredential.prototype), { id: j.id, rawId: unb(j.rawId || j.id), type: 'public-key',
      response: resp, authenticatorAttachment: j.authenticatorAttachment || null,
      getClientExtensionResults: () => j.clientExtensionResults || {}, toJSON: () => j });
  };
  window.__dyPasskeyDone = (id, res) => { const w = wait.get(id); if (!w) return; wait.delete(id);
    if (res.ok) w.ok(cred(res.cred)); else w.no(new DOMException(res.msg || 'The operation either timed out or was not allowed.', res.name || 'NotAllowedError')); };
  const ask = (op, pk, signal) => new Promise((ok, no) => {
    if (signal && signal.aborted) return no(signal.reason ?? new DOMException('Aborted', 'AbortError'));
    const id = ++n; wait.set(id, { ok, no });
    if (signal) signal.addEventListener('abort', () => { if (wait.delete(id)) { bind(JSON.stringify({ id, op: 'cancel' })); no(signal.reason ?? new DOMException('Aborted', 'AbortError')); } }, { once: true });
    bind(JSON.stringify({ id, op, pk: js(pk) }));
  });
  C.get = function (o) {
    if (!o || !o.publicKey) return oGet(o);
    if (o.mediation === 'conditional') {   // gợi ý passkey trong ô nhập (autofill): không có -> chờ tới khi trang huỷ
      return new Promise((ok, no) => { o.signal?.addEventListener('abort', () => no(o.signal.reason ?? new DOMException('Aborted', 'AbortError')), { once: true }); });
    }
    return ON ? ask('get', o.publicKey, o.signal) : Promise.reject(new DOMException('Passkey not supported here', 'NotSupportedError'));
  };
  C.create = function (o) {
    if (!o || !o.publicKey) return oCreate(o);
    return ON ? ask('create', o.publicKey, o.signal) : Promise.reject(new DOMException('Passkey not supported here', 'NotSupportedError'));
  };
  const P = PublicKeyCredential;
  P.isConditionalMediationAvailable = () => Promise.resolve(false);
  P.isUserVerifyingPlatformAuthenticatorAvailable = () => Promise.resolve(ON);
  if (P.getClientCapabilities) P.getClientCapabilities = () => Promise.resolve({ conditionalGet: false, conditionalCreate: false,
    hybridTransport: false, passkeyPlatformAuthenticator: ON, userVerifyingPlatformAuthenticator: ON });
})();"""


def hook_js() -> str:
    return HOOK.replace("__ON__", "true" if AVAILABLE else "false")


_ERR = {  # mã lỗi fido2 -> DOMException của trang
    "BAD_REQUEST": ("SecurityError", "The relying party ID is not valid for this page."),
    "CONFIGURATION_UNSUPPORTED": ("NotSupportedError", "This request is not supported."),
    "DEVICE_INELIGIBLE": ("InvalidStateError", "This authenticator is not eligible."),
    "TIMEOUT": ("NotAllowedError", "The operation timed out."),
}


def run(op: str, origin: str, pk: dict, cancel: threading.Event) -> dict:
    """Gọi hộp WebAuthn của Windows (chặn tới khi người dùng xong / huỷ). Trả {ok, cred} hoặc {ok: False, name, msg}.
    origin phải lấy từ CDP (không phải từ trang)."""
    if not AVAILABLE:
        return {"ok": False, "name": "NotSupportedError", "msg": "Windows WebAuthn API is not available."}
    from fido2.client import ClientError, DefaultClientDataCollector
    from fido2.client.windows import WindowsClient
    if not origin.startswith("https://") and not origin.startswith("http://localhost"):
        return {"ok": False, "name": "SecurityError", "msg": "Passkeys need a secure page."}
    client = WindowsClient(DefaultClientDataCollector(origin))
    try:
        if op == "get":
            res = client.get_assertion(pk, event=cancel).get_response(0)
        else:
            res = client.make_credential(pk, event=cancel)
        return {"ok": True, "cred": json.loads(json.dumps(dict(res), default=str))}
    except ClientError as e:
        name, msg = _ERR.get(e.code.name, ("NotAllowedError", "The operation either timed out or was not allowed."))
        return {"ok": False, "name": name, "msg": msg}
    except Exception as e:      # noqa: BLE001 — người dùng huỷ hộp Windows -> OSError / lỗi ctypes
        return {"ok": False, "name": "NotAllowedError", "msg": f"The operation was not allowed ({type(e).__name__})."}
