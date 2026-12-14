"""Menu chuột phải của trình duyệt trong khung, vẽ theo dytool (người dùng 2026-12-15).

Menu gốc chỉ mở khi trang KHÔNG tự lo chuột phải -> nó mở là dấu hiệu tới lượt mình: native_ui giấu nó ngay, ở đây xem chỗ bấm là gì (đọc
trong thế giới riêng của CDP, trang không biết), khung vẽ menu dytool. Khung nhúng của trang khác thì không đọc được -> để menu gốc hiện.
"""
from __future__ import annotations

import base64
import ctypes
import io
import os
import re
import sys
import time
import urllib.parse
from ctypes import wintypes as W

HIT = r"""((fx, fy) => {
  let x = fx * innerWidth, y = fy * innerHeight, d = document, e = d.elementFromPoint(x, y);
  for (let n = 0; e && n < 20; n++) {
    if (e.shadowRoot) { const t = e.shadowRoot.elementFromPoint(x, y); if (!t || t === e) break; e = t; continue; }
    if (/^I?FRAME$/.test(e.tagName)) {
      let c = null; try { c = e.contentDocument; } catch (_) {}
      if (!c) return { cross: true };
      const r = e.getBoundingClientRect(); x -= r.left + e.clientLeft; y -= r.top + e.clientTop; d = c; const t = c.elementFromPoint(x, y); if (!t) break; e = t; continue;
    }
    break;
  }
  const o = { link: '', img: '', sel: '', edit: false, page: location.href, at: [fx * innerWidth, fy * innerHeight] };
  if (!e) return o;
  for (let p = e; p; p = p.parentNode || p.host) if (p.tagName === 'A' || p.tagName === 'AREA' || p.tagName === 'a') { const h = typeof p.href === 'string' ? p.href : p.href?.baseVal; if (h) { o.link = new URL(h, d.baseURI).href; break; } }
  const media = (t) => t.tagName === 'IMG' || (t.tagName === 'INPUT' && t.type === 'image') ? t.currentSrc || t.src : t.tagName === 'VIDEO' || t.tagName === 'AUDIO' ? t.currentSrc : '';
  // ảnh hay bị lớp trong suốt đè lên (Facebook, Instagram…): xem cả các lớp dưới chỗ bấm
  const under = [e, ...(e.getRootNode().elementsFromPoint?.(x, y) || [])];
  for (const t of under.slice(0, 8)) { const u = media(t); if (u) { o.img = u; o.kind = /^(VIDEO|AUDIO)$/.test(t.tagName) ? 'video' : 'img'; break; } }
  const f = /^(INPUT|TEXTAREA)$/.test(e.tagName) && !/^(button|submit|checkbox|radio|image|file|range|color|reset)$/.test(e.type) ? e : null;
  o.edit = !!(f ? !f.readOnly && !f.disabled : e.isContentEditable);
  try { o.sel = f ? (f.type === 'password' ? '' : f.value.slice(f.selectionStart, f.selectionEnd)) : String(d.getSelection()); } catch (_) {}
  o.sel = o.sel.slice(0, 2000);
  return o;
})"""

# việc -> tổ hợp phím thật (đưa con trỏ về trang rồi bấm): đúng như người dùng tự bấm
KEYS = {"undo": (0x11, 0x5A), "cut": (0x11, 0x58), "copy": (0x11, 0x43), "paste": (0x11, 0x56), "plain": (0x11, 0x10, 0x56),
        "all": (0x11, 0x41), "print": (0x11, 0x50), "save": (0x11, 0x53)}

_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif", "image/svg+xml": ".svg", "image/bmp": ".bmp"}


async def hit(cdp, sid: str, fx: float, fy: float) -> dict:
    frame = (await cdp.send("Page.getFrameTree", sid=sid, reply=True))["frameTree"]["frame"]["id"]
    ctx = (await cdp.send("Page.createIsolatedWorld", {"frameId": frame, "worldName": "dy"}, sid=sid, reply=True))["executionContextId"]
    r = await cdp.send("Runtime.evaluate", {"expression": f"{HIT}({fx:.6f}, {fy:.6f})", "contextId": ctx, "returnByValue": True}, sid=sid, reply=True)
    v = (r.get("result") or {}).get("value")
    if not isinstance(v, dict):
        raise RuntimeError("không đọc được chỗ bấm")
    return v


async def image(cdp, sid: str, url: str) -> tuple[bytes, str]:
    """Ảnh đúng như trang đang hiện (lấy từ bộ nhớ của trang, không tải lại nên không bị chặn) -> (dữ liệu, kiểu)."""
    if url.startswith("data:"):
        head, _, body = url[5:].partition(",")
        mime = head.split(";")[0] or "image/png"
        return (base64.b64decode(body) if head.endswith("base64") else urllib.parse.unquote_to_bytes(body)), mime
    tree = (await cdp.send("Page.getResourceTree", sid=sid, reply=True))["frameTree"]

    def walk(t):
        for r in t.get("resources") or []:
            if r.get("url") == url:
                yield t["frame"]["id"], r.get("mimeType") or ""
        for c in t.get("childFrames") or []:
            yield from walk(c)
    fid, mime = next(walk(tree), (tree["frame"]["id"], ""))
    r = await cdp.send("Page.getResourceContent", {"frameId": fid, "url": url}, sid=sid, reply=True)
    return (base64.b64decode(r["content"]) if r.get("base64Encoded") else r["content"].encode()), mime


def downloads_dir() -> str:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
        except OSError:
            pass
    return os.path.join(os.path.expanduser("~"), "Downloads")


def save_image(data: bytes, mime: str, url: str) -> str:
    name = urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]) if not url.startswith("data:") else ""
    stem, ext = os.path.splitext(re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name))
    # tên lấy từ địa chỉ của trang -> đuôi chỉ theo kiểu ảnh thật, không nhận đuôi lạ (.exe…)
    ext = _EXT.get(mime) or (ext.lower() if ext.lower() in (*_EXT.values(), ".jpeg") else ".png")
    stem = stem.strip(" .")[:80] or "anh"
    d = downloads_dir()
    os.makedirs(d, exist_ok=True)
    for n in range(1000):
        p = os.path.join(d, stem + (f" ({n})" if n else "") + ext)
        try:
            with open(p, "xb") as f:
                f.write(data)
            return p
        except FileExistsError:
            continue
    raise OSError("không đặt được tên file")


def copy_image(data: bytes) -> None:
    """Đưa ảnh vào bộ nhớ tạm của Windows (PNG giữ nền trong suốt + DIB cho app cũ)."""
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    png, bmp = io.BytesIO(), io.BytesIO()
    im.convert("RGBA").save(png, "PNG")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im.convert("RGBA"), mask=im.convert("RGBA").getchannel("A"))
    flat.save(bmp, "BMP")
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    k.GlobalAlloc.argtypes, k.GlobalAlloc.restype = [W.UINT, ctypes.c_size_t], W.HGLOBAL
    k.GlobalLock.argtypes, k.GlobalLock.restype = [W.HGLOBAL], ctypes.c_void_p
    k.GlobalUnlock.argtypes = k.GlobalFree.argtypes = [W.HGLOBAL]
    u.OpenClipboard.argtypes = [W.HWND]
    u.SetClipboardData.argtypes, u.SetClipboardData.restype = [W.UINT, W.HANDLE], W.HANDLE
    u.RegisterClipboardFormatW.argtypes, u.RegisterClipboardFormatW.restype = [W.LPCWSTR], W.UINT
    for _i in range(20):
        if u.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        raise OSError("bộ nhớ tạm đang bận")
    try:
        u.EmptyClipboard()
        for fmt, raw in ((8, bmp.getvalue()[14:]), (u.RegisterClipboardFormatW("PNG"), png.getvalue())):
            h = k.GlobalAlloc(2, len(raw))
            ctypes.memmove(k.GlobalLock(h), raw, len(raw))
            k.GlobalUnlock(h)
            if not u.SetClipboardData(fmt, h):
                k.GlobalFree(h)
    finally:
        u.CloseClipboard()


def press(hwnd: int, act: str) -> bool:
    """Bấm tổ hợp phím vào trang; chỉ khi đúng cửa sổ trang đang ở trước."""
    from . import native_pane
    u, _ = native_pane._api()
    if act not in KEYS or u.GetForegroundWindow() != hwnd:
        return False
    for vk in KEYS[act]:
        u.keybd_event(vk, 0, 0, 0)
    for vk in reversed(KEYS[act]):
        u.keybd_event(vk, 0, 2, 0)
    return True

