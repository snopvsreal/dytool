"""Trình duyệt trong khung bên phải (người dùng 2026-12-07: "tích hợp trình duyệt sang phần tab bên phải giống Claude").

Hồ sơ no1tdBrowser chạy ẨN (headless=new — giữ nguyên cookie, proxy, dấu vân tay của hồ sơ), dytool nối vào cổng điều khiển
CDP của nó: hình trang (Page.startScreencast, JPEG) chuyển qua WebSocket tới khung, chuột / phím / cuộn / gõ chữ từ khung
chuyển lại bằng Input.dispatch*. Hồ sơ đang mở sẵn (cửa sổ thật, hoặc worker đang đăng bài) -> nối vào phiên đó, không
mở lần 2. Đóng tab = tắt hồ sơ nếu chính khung mở nó và không còn việc tự động nào đang dùng.

Kết nối: 1 WebSocket tới trình duyệt (`webSocketDebuggerUrl`), Target.attachToTarget flatten -> lệnh của trang mang
sessionId.

CÁCH CHẠY TRỰC TIẾP (native_pane.py, bật ở Cài đặt › Gỡ lỗi, chỉ app desktop): hồ sơ mở bằng CỬA SỔ THẬT ngoài màn hình rồi
ghim vào khung; chuột / phím / hình đi thẳng, kênh WebSocket chỉ còn địa chỉ, lùi / tới, vị trí khung. Hồ sơ đang chạy ẩn sẵn
(worker đang đăng bài) không đổi thành cửa sổ thật được -> khung đó chiếu ảnh như cũ.
Trang mở cửa sổ mới (đăng nhập Google…) -> khung chuyển sang trang đó; trang đó đóng -> về trang cũ.
"""
from __future__ import annotations

import asyncio
import base64
import json
import threading
import time
import urllib.parse
import urllib.request

from . import browsers, native_pane, passkey
from .browsers import BrowserError

_viewers: dict[str, int] = {}
_vlock = threading.Lock()

# phím không phải chữ: tên phím (KeyboardEvent.key) -> mã Windows
_VK = {"Backspace": 8, "Tab": 9, "Enter": 13, "Shift": 16, "Control": 17, "Alt": 18, "Escape": 27, " ": 32,
       "PageUp": 33, "PageDown": 34, "End": 35, "Home": 36, "ArrowLeft": 37, "ArrowUp": 38, "ArrowRight": 39,
       "ArrowDown": 40, "Delete": 46, "Insert": 45, "F5": 116}


def ensure(pid: str) -> str:
    """Địa chỉ CDP (browser) của hồ sơ; chưa chạy thì mở ẨN. Gọi ở luồng phụ (có thể mất vài chục giây)."""
    d = browsers.profile_dir(pid)            # kiểm tra mã hồ sơ
    with browsers._profile_lock(pid):
        ws = browsers._running_cdp(d)
        if ws:
            return ws
        if not browsers.engine_installed():
            raise BrowserError("Nhân trình duyệt đang tải — đợi tải xong rồi mở")
        s = browsers.sdk()
        browsers.fresh_session(pid)
        try:
            with browsers._quiet():
                kw = browsers._launch_kwargs(pid)
                real = native_pane.available()
                off = f"--window-position={native_pane.OFFSCREEN},{native_pane.OFFSCREEN}"
                kw["extra_args"] = [*kw.get("extra_args", []), "--window-size=1280,800", *([off] if real else [])]
                sess = s.launch(s.open_profile(pid), cdp=True, headless=not real, **kw)
        except BrowserError:
            raise
        except Exception as e:
            raise BrowserError(f"Không mở được hồ sơ: {e}") from e
        if not sess.cdp_url and sess.process and sess.process.poll() is None and sess.user_data_dir:
            try:
                from pathlib import Path
                from shardx.browser import _read_cdp_endpoint
                sess.cdp_url = _read_cdp_endpoint(Path(sess.user_data_dir), timeout=45.0)
            except Exception:
                pass
        if not sess.cdp_url:
            sess.stop()
            raise BrowserError("Nhân trình duyệt không mở cổng điều khiển — thử lại")
        sess._dy_embed = True
        browsers._opened[pid] = sess        # nút Đóng ở trang Trình duyệt tắt được
        return sess.cdp_url


def _release(pid: str, only=None) -> None:
    """Khung cuối cùng của hồ sơ đóng -> tắt hồ sơ nếu chính khung mở nó và không có việc tự động nào đang dùng.
    only: chỉ tắt nếu phiên đang chạy đúng là phiên này (đăng nhập cũ kết thúc không tắt nhầm phiên mở lại sau đó)."""
    def run():
        time.sleep(3)                       # bấm lại tab / mở lại ngay thì không tắt
        with _vlock:
            if _viewers.get(pid):
                return
        with browsers._profile_lock(pid):          # cùng khoá với lúc mở / worker nối vào -> không tắt giữa chừng
            with _vlock:
                if _viewers.get(pid):
                    return
            s = browsers._opened.get(pid)
            if s is None or not getattr(s, "_dy_embed", False) or browsers.in_use(pid) or (only is not None and s is not only):
                return
            if only is None and getattr(s, "_dy_hold", False):
                return      # tiến trình đăng nhập (tiến trình khác) đang dùng -> đóng khung không tắt, _unhold tắt khi xong
            browsers._opened.pop(pid, None)
            try:
                s.stop()
            except Exception:
                pass
    threading.Thread(target=run, daemon=True, name="bview-release").start()


def _http(ws_url: str, path: str, method: str = "GET"):
    port = urllib.parse.urlparse(ws_url).port
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"null")


def _norm_url(u: str) -> str:
    u = (u or "").strip()
    if not u:
        return ""
    if "://" in u or u.startswith(("about:", "chrome:", "data:")):
        return u
    if " " in u or "." not in u:
        return "https://www.google.com/search?q=" + urllib.parse.quote(u)
    return "https://" + u


class _CDP:
    def __init__(self, conn):
        self.conn, self.n, self.wait = conn, 0, {}

    async def send(self, method: str, params: dict | None = None, sid: str | None = None, reply: bool = False):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params or {}}
        if sid:
            msg["sessionId"] = sid
        fut, n = None, self.n
        if reply:
            fut = asyncio.get_running_loop().create_future()
            self.wait[n] = fut
        try:
            await self.conn.send(json.dumps(msg))
            if fut:
                return await asyncio.wait_for(fut, 15)
        finally:
            self.wait.pop(n, None)


_find: dict = {}


def _find_lock() -> asyncio.Lock:
    """Nhận cửa sổ bằng cách dời nó -> mỗi lúc 1 khung (2 cửa sổ cùng dời thì không biết cái nào). 1 khoá / vòng lặp asyncio."""
    return _find.setdefault(id(asyncio.get_running_loop()), asyncio.Lock())


def _rect_of(m: dict) -> dict:
    """Tin 'rect' của trang (điểm ảnh thật, gốc = góc ô WebView2) -> số nguyên, chặn số vô lý."""
    def n(v):
        return max(-20000, min(20000, round(float(v or 0))))
    return {"x": n(m.get("x")), "y": n(m.get("y")), "w": n(m.get("w")), "h": n(m.get("h")), "show": bool(m.get("show")),
            "holes": [tuple(n(v) for v in h[:4]) for h in (m.get("holes") or [])[:24] if isinstance(h, list) and len(h) >= 4]}


FLY = 2             # số ảnh trên đường tới khung cùng lúc


async def serve(client, pid: str, first_url: str = "", hold: bool = False, native: bool = False) -> None:
    """Phục vụ 1 khung (WebSocket của trang dytool) cho tới khi khung đóng."""
    import websockets

    async def say(**m):
        try:
            await client.send_text(json.dumps(m, ensure_ascii=False))
        except Exception:
            pass

    with _vlock:
        _viewers[pid] = _viewers.get(pid, 0) + 1
    pane = None
    native = native and native_pane.available()
    try:
        await say(t="status", msg="Đang mở hồ sơ…")
        try:
            bws = await asyncio.to_thread(ensure, pid)
        except BrowserError as e:
            await say(t="error", msg=str(e))
            return
        async with websockets.connect(bws, max_size=None, ping_interval=None) as conn:
            cdp = _CDP(conn)
            st = {"sid": None, "tid": None, "stack": [], "vw": 1280, "vh": 800, "dw": 0, "dh": 0, "fix": None,
                  "url": "", "title": "", "ctx": {}, "main": None, "pk": None, "win": None, "want": None}

            async def attach(tid: str):
                old = st["sid"]
                if old:                                  # thôi chiếu + rời trang cũ (không tích phiên CDP)
                    try:
                        await cdp.send("Page.stopScreencast", sid=old)
                        await cdp.send("Target.detachFromTarget", {"sessionId": old})
                    except Exception:
                        pass
                    st["sid"] = None
                r = await cdp.send("Target.attachToTarget", {"targetId": tid, "flatten": True}, reply=True)
                sid = r["sessionId"]
                st.update(sid=sid, tid=tid)
                st["ctx"], st["main"] = {}, None
                # passkey: trang gọi navigator.credentials -> binding -> hộp WebAuthn của Windows (passkey.py)
                await cdp.send("Runtime.addBinding", {"name": passkey.BINDING}, sid=sid)
                await cdp.send("Page.addScriptToEvaluateOnNewDocument", {"source": passkey.hook_js()}, sid=sid)
                for m in ("Page.enable", "Runtime.enable"):
                    await cdp.send(m, sid=sid)
                await cdp.send("Runtime.evaluate", {"expression": passkey.hook_js()}, sid=sid)
                try:
                    ft = await cdp.send("Page.getFrameTree", sid=sid, reply=True)
                    st["main"] = ft["frameTree"]["frame"]["id"]
                except Exception:
                    pass
                if await pin():
                    await cdp.send("Target.activateTarget", {"targetId": tid})
                    await state()
                    return
                await resize()
                await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 72, "everyNthFrame": 1}, sid=sid)
                await cdp.send("Target.activateTarget", {"targetId": tid})
                await state()

            async def pin() -> bool:
                """Ghim cửa sổ chứa trang đang xem vào khung. False = hồ sơ đang chạy ẩn / không nhận ra cửa sổ -> chiếu ảnh."""
                nonlocal pane
                if not native:
                    return False
                try:
                    w = await cdp.send("Browser.getWindowForTarget", {"targetId": st["tid"]}, reply=True)
                    if pane and st["win"] == w["windowId"]:
                        return True
                    # mã cửa sổ của CDP không phải HWND: dời cửa sổ 1 chút qua CDP rồi xem cửa sổ nào vừa dời
                    async with _find_lock():
                        before = await asyncio.to_thread(native_pane.chrome_windows)
                        left = native_pane.OFFSCREEN + 40 + w["windowId"] % 200
                        if (w.get("bounds") or {}).get("left") == left:
                            left += 300
                        await cdp.send("Browser.setWindowBounds", {"windowId": w["windowId"],
                                       "bounds": {"left": left, "top": native_pane.OFFSCREEN}}, reply=True)
                        hwnd = await asyncio.to_thread(native_pane.find_moved, before)
                except Exception as e:      # noqa: BLE001
                    print("Ghim trình duyệt:", e, flush=True)
                    hwnd = 0
                if not hwnd:
                    if pane:
                        pane.close()
                        pane = None
                    await say(t="native", on=False)
                    return False
                if pane is None:
                    pane = native_pane.Pane()
                st["win"] = w["windowId"]
                if st.get("want"):
                    pane.place(st["want"])
                pane.bind(hwnd)
                await say(t="native", on=True)
                return True

            async def resize():
                if not st["tid"]:
                    return
                try:
                    w = await cdp.send("Browser.getWindowForTarget", {"targetId": st["tid"]}, reply=True)
                    await cdp.send("Browser.setWindowBounds", {"windowId": w["windowId"],
                                   "bounds": {"width": st["vw"] + st["dw"], "height": st["vh"] + st["dh"]}})
                except Exception:
                    pass
                # cửa sổ ẩn: cỡ trang = cỡ cửa sổ; cửa sổ thật (hồ sơ đang mở sẵn) có thanh công cụ -> cỡ trang nhỏ hơn,
                # khung vẫn vẽ đúng tỉ lệ theo hình nhận được

            async def state():
                try:
                    h = await cdp.send("Page.getNavigationHistory", sid=st["sid"], reply=True)
                    i, ent = h["currentIndex"], h["entries"]
                    cur = ent[i] if 0 <= i < len(ent) else {}
                    st["url"], st["title"] = cur.get("url", ""), cur.get("title", "")
                    await say(t="state", url=st["url"], title=st["title"], back=i > 0, fwd=i < len(ent) - 1)
                except Exception:
                    pass

            async def hist(step: int):
                h = await cdp.send("Page.getNavigationHistory", sid=st["sid"], reply=True)
                j = h["currentIndex"] + step
                if 0 <= j < len(h["entries"]):
                    await cdp.send("Page.navigateToHistoryEntry", {"entryId": h["entries"][j]["id"]}, sid=st["sid"])

            async def on_passkey(sid: str, ctx_id: int, payload: str):
                """Yêu cầu passkey từ trang (khung chính, nguồn theo CDP) -> hộp Windows ở luồng phụ -> trả kết quả."""
                try:
                    req = json.loads(payload)
                    rid, op = int(req["id"]), str(req.get("op") or "")
                except Exception:
                    return
                if op == "cancel":
                    if st["pk"] and st["pk"][0] == rid:
                        st["pk"][1].set()
                    return
                ctx = st["ctx"].get(ctx_id) or {}
                if op not in ("get", "create") or not (ctx.get("default") and st["main"] and ctx.get("frame") == st["main"]):
                    res = {"ok": False, "name": "NotAllowedError", "msg": "Passkeys only work in the main page here."}
                elif st["pk"]:
                    res = {"ok": False, "name": "NotAllowedError", "msg": "Another passkey request is open."}
                else:
                    ev = threading.Event()
                    st["pk"] = (rid, ev)
                    await say(t="passkey", st="wait", host=urllib.parse.urlparse(ctx["origin"]).hostname or "")
                    try:
                        res = await asyncio.to_thread(passkey.run, op, ctx["origin"], req.get("pk") or {}, ev)
                    finally:
                        st["pk"] = None
                    await say(t="passkey", st="ok" if res.get("ok") else ("off" if ev.is_set() else "err"),
                              msg="" if res.get("ok") else res.get("msg", ""))
                if sid != st["sid"]:
                    return              # đã sang trang khác
                expr = f"window.__dyPasskeyDone && window.__dyPasskeyDone({rid}, {json.dumps(res)})"
                asyncio.create_task(cdp.send("Runtime.evaluate", {"expression": expr, "contextId": ctx_id}, sid=sid))

            async def reader():
                async for raw in conn:
                    m = json.loads(raw)
                    if "id" in m:
                        f = cdp.wait.pop(m["id"], None)
                        if f and not f.done():
                            if "error" in m:
                                f.set_exception(RuntimeError(m["error"].get("message", "lỗi CDP")))
                            else:
                                f.set_result(m.get("result") or {})
                        continue
                    meth, p, sid = m.get("method"), m.get("params") or {}, m.get("sessionId")
                    if meth == "Page.screencastFrame":
                        await cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]}, sid=sid)
                        if sid != st["sid"]:
                            continue
                        md = p.get("metadata") or {}
                        # cỡ trang = cỡ cửa sổ trừ phần khung (thanh cuộn, viền…) -> học phần chênh từ ảnh nhận được rồi
                        # đặt lại cửa sổ 1 lần cho trang khớp đúng khung
                        pw_, ph_ = md.get("deviceWidth") or 0, md.get("deviceHeight") or 0
                        want = (st["vw"], st["vh"])
                        if pw_ and (abs(pw_ - want[0]) > 2 or abs(ph_ - want[1]) > 2) and st["fix"] != want:
                            st["fix"] = want
                            st["dw"] = max(0, min(400, round(st["vw"] + st["dw"] - pw_)))
                            st["dh"] = max(0, min(400, round(st["vh"] + st["dh"] - ph_)))
                            asyncio.create_task(resize())
                        # gửi ở task riêng, chỉ giữ ảnh MỚI NHẤT: khung nhận chậm không làm kẹt vòng đọc CDP
                        st["frame"] = (p["data"], md.get("deviceWidth"), md.get("deviceHeight"))
                        fr_ev.set()
                    elif meth in ("Page.frameNavigated", "Page.navigatedWithinDocument", "Page.loadEventFired") and sid == st["sid"]:
                        if meth != "Page.frameNavigated" or not (p.get("frame") or {}).get("parentId"):
                            asyncio.create_task(state())     # KHÔNG await: câu trả lời do chính vòng đọc này nhận
                    elif meth == "Page.frameStartedLoading" and sid == st["sid"]:
                        await say(t="loading", on=True)
                    elif meth == "Page.frameStoppedLoading" and sid == st["sid"]:
                        await say(t="loading", on=False)
                        asyncio.create_task(state())
                    elif meth == "Runtime.executionContextCreated" and sid == st["sid"]:
                        c = p.get("context") or {}
                        aux = c.get("auxData") or {}
                        st["ctx"][c.get("id")] = {"origin": c.get("origin") or "", "frame": aux.get("frameId"),
                                                  "default": bool(aux.get("isDefault"))}
                    elif meth == "Runtime.executionContextDestroyed" and sid == st["sid"]:
                        st["ctx"].pop(p.get("executionContextId"), None)
                    elif meth == "Runtime.bindingCalled" and sid == st["sid"] and p.get("name") == passkey.BINDING:
                        asyncio.create_task(on_passkey(sid, p.get("executionContextId"), p.get("payload") or ""))
                    elif meth == "Target.targetCreated":
                        ti = p.get("targetInfo") or {}
                        if ti.get("type") == "page" and st["tid"] and ti.get("openerId") == st["tid"] and ti["targetId"] != st["tid"]:
                            st["stack"].append(st["tid"])        # cửa sổ mới mở từ trang đang xem -> xem cửa sổ đó
                            asyncio.create_task(attach(ti["targetId"]))
                    elif meth == "Target.targetDestroyed" and p.get("targetId") == st["tid"]:
                        prev = None
                        while st["stack"] and not prev:
                            prev = st["stack"].pop()
                        if prev:
                            asyncio.create_task(attach(prev))
                        else:
                            await say(t="error", msg="Trang đã đóng")

            fr_ev = asyncio.Event()
            room, flying = asyncio.Event(), [0]      # ảnh đã gửi mà khung chưa vẽ xong (tối đa FLY)

            async def sender():
                while True:
                    # chờ khung vẽ xong mới gửi tiếp: đẩy liên tục thì lúc máy bận ảnh cũ xếp hàng -> trễ hơn 1 giây (đo 2026-12-14).
                    # Khung đang ẩn không vẽ: 1 giây / ảnh cho đỡ tốn máy
                    if flying[0] >= FLY:
                        room.clear()
                        try:
                            await asyncio.wait_for(room.wait(), 1)
                        except asyncio.TimeoutError:
                            flying[0] = 0
                    await fr_ev.wait()
                    fr_ev.clear()
                    f, st["frame"] = st.get("frame"), None
                    if not f:
                        continue
                    flying[0] += 1
                    await say(t="meta", w=f[1], h=f[2])
                    await client.send_bytes(base64.b64decode(f[0]))

            rtask = asyncio.create_task(reader())
            stask = asyncio.create_task(sender())
            await cdp.send("Target.setDiscoverTargets", {"discover": True})
            # trang để xem: trang thường đầu tiên (không phải trang tiện ích / devtools); không có thì mở mới
            pages = [t for t in await asyncio.to_thread(_http, bws, "/json/list")
                     if t.get("type") == "page" and not str(t.get("url", "")).startswith(("devtools:", "chrome-extension:"))]
            # hồ sơ không do khung mở (cửa sổ riêng / worker đang đăng bài) -> tab RIÊNG của khung, không đụng trang
            # đang làm việc; đóng khung thì đóng tab đó
            with _vlock:
                many = _viewers.get(pid, 0) > 1            # khung thứ 2 cùng hồ sơ (cửa sổ app khác) -> tab riêng
            shared = many or not getattr(browsers._opened.get(pid), "_dy_embed", False) or browsers.in_use(pid)
            if pages and not shared:
                tid = pages[0]["id"]
            else:
                # ghim: mỗi tab của khung 1 cửa sổ riêng (cùng hồ sơ), mở sẵn ngoài màn hình
                own = {"newWindow": True, "left": native_pane.OFFSCREEN, "top": native_pane.OFFSCREEN} if native else {}
                tid = (await cdp.send("Target.createTarget", {"url": "about:blank", **own}, reply=True))["targetId"]
                st["own"] = tid
            await attach(tid)
            if first_url:
                await cdp.send("Page.navigate", {"url": _norm_url(first_url)}, sid=st["sid"])
            elif not hold and (not st["url"] or st["url"] in ("about:blank", *browsers.NEW_TABS)):
                # hold: tiến trình đăng nhập đang điều khiển tab này — không chen trang chủ (ngắt goto của nó)
                await cdp.send("Page.navigate", {"url": browsers.home_url() or "https://www.google.com/"}, sid=st["sid"])
            await say(t="status", msg="")

            async def inputs():
                while True:
                    m = await client.receive_json()
                    t, sid = m.get("t"), st["sid"]
                    if t == "rect":
                        st["want"] = _rect_of(m)
                        if pane:
                            pane.place(st["want"])
                        continue
                    if t == "focus":
                        if pane:
                            pane.focus()
                        continue
                    if t == "drawn":
                        flying[0] = max(0, flying[0] - 1)
                        room.set()
                        continue
                    if not sid:
                        continue
                    mods = int(m.get("mods") or 0)
                    if t == "mouse":
                        await cdp.send("Input.dispatchMouseEvent", {
                            "type": m["type"], "x": float(m["x"]), "y": float(m["y"]), "modifiers": mods,
                            "button": m.get("button", "none"), "buttons": int(m.get("buttons") or 0),
                            "clickCount": int(m.get("count") or 0)}, sid=sid)
                    elif t == "wheel":
                        await cdp.send("Input.dispatchMouseEvent", {
                            "type": "mouseWheel", "x": float(m["x"]), "y": float(m["y"]), "modifiers": mods,
                            "deltaX": float(m.get("dx") or 0), "deltaY": float(m.get("dy") or 0)}, sid=sid)
                    elif t == "key":
                        key = str(m.get("key") or "")
                        ev = {"type": m["type"], "key": key, "code": str(m.get("code") or ""), "modifiers": mods,
                              "windowsVirtualKeyCode": int(m.get("kc") or _VK.get(key, 0)),
                              "nativeVirtualKeyCode": int(m.get("kc") or _VK.get(key, 0))}
                        if m["type"] == "keyDown" and key == "Enter":
                            ev.update(type="keyDown", text="\r", unmodifiedText="\r")
                        elif m["type"] == "keyDown" and m.get("text"):
                            ev.update(text=m["text"], unmodifiedText=m["text"])
                        elif m["type"] == "keyDown":
                            ev["type"] = "rawKeyDown"
                        await cdp.send("Input.dispatchKeyEvent", ev, sid=sid)
                    elif t == "text":
                        await cdp.send("Input.insertText", {"text": str(m.get("text") or "")[:20000]}, sid=sid)
                    elif t == "size":
                        if pane:
                            continue
                        st["vw"] = max(320, min(int(m.get("w") or 1280), 3840))
                        st["vh"] = max(240, min(int(m.get("h") or 800), 2400))
                        await resize()
                    elif t == "go":
                        u = _norm_url(m.get("url", ""))
                        if u:
                            await cdp.send("Page.navigate", {"url": u}, sid=sid)
                    elif t == "back":
                        await hist(-1)
                    elif t == "fwd":
                        await hist(1)
                    elif t == "reload":
                        await cdp.send("Page.reload", {}, sid=sid)
                    elif t == "stop":
                        await cdp.send("Page.stopLoading", {}, sid=sid)

            itask = asyncio.create_task(inputs())
            done, _ = await asyncio.wait({rtask, itask, stask}, return_when=asyncio.FIRST_COMPLETED)
            if st["pk"]:
                st["pk"][1].set()           # khung đóng giữa lúc hộp passkey đang mở -> huỷ hộp Windows
            for tk in (rtask, itask, stask):
                tk.cancel()
            if rtask in done and not itask.done():
                await say(t="error", msg="Hồ sơ đã đóng")
            try:
                await cdp.send("Page.stopScreencast", sid=st["sid"])
            except Exception:
                pass
            if st.get("own"):
                try:
                    await cdp.send("Target.closeTarget", {"targetId": st["own"]})   # vòng đọc đã dừng: không chờ trả lời
                except Exception:
                    pass
    except Exception as e:      # noqa: BLE001 — khung đóng giữa chừng / CDP mất kết nối
        if type(e).__name__ not in ("WebSocketDisconnect", "CancelledError"):
            await say(t="error", msg=f"Mất kết nối trình duyệt: {e}")
    finally:
        if pane:
            pane.close()
        with _vlock:
            _viewers[pid] = max(0, _viewers.get(pid, 1) - 1)
            last = not _viewers[pid]
        if last:
            _release(pid)


browsers._idle_hook = _release      # worker thôi dùng hồ sơ khung mở ẩn, khung cũng đã đóng -> tắt


def _viewing(pid: str) -> bool:
    with _vlock:
        return bool(_viewers.get(pid))


browsers._viewing = _viewing
