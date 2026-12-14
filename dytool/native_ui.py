"""Hộp của nhân trình duyệt (xin quyền, hộp nhắc, tải xuống) -> hộp vẽ theo dytool (người dùng 2026-12-15).

Chỉ dùng khi trình duyệt ghim trong khung (native_pane.py). KHÔNG chèn gì vào trang web: hộp gốc vẫn mở như thường, dytool giấu nó đi,
đọc chữ / bấm nút của nó qua UI Automation của Windows (giống trình đọc màn hình), rồi vẽ hộp của mình lên.

- Hộp xin quyền (và hộp chỉ có chữ + nút): nhân mở thành cửa sổ riêng -> làm trong suốt + không có vùng bấm; không hiểu thì trả lại như cũ.
- Hộp nhắc alert / confirm: nhân vẽ ngay trong cửa sổ trang, không tắt được mà không sửa trang -> khoét chỗ đó ra TRƯỚC khi nó kịp hiện
  (Pane.masks), hộp dytool nằm đúng chỗ đó.
- Tìm trong trang: không mở thanh gốc, dytool tự tìm (page_find.py).
- Cửa sổ nhân vừa tạo: bỏ nút ở thanh tác vụ trước khi nó hiện (không thì nháy nửa giây).

2 luồng: "native-hook" nhận tin cửa sổ của Windows (phải nhẹ), "native-ui" hỏi UI Automation (có thể chậm vài chục ms).
"""
from __future__ import annotations

import ctypes
import queue
import re
import threading
import time
from ctypes import wintypes as W

from . import native_pane as np

CREATE, DESTROY, SHOW, HIDE = 0x8000, 0x8001, 0x8002, 0x8003
WM_DO = 0x8000 + 7
WS_EX_TRANSPARENT, WS_EX_TOPMOST = 0x20, 0x8

_q: "queue.Queue[tuple]" = queue.Queue()
_todo: "queue.Queue" = queue.Queue()            # việc phải làm ở luồng hook (gắn / gỡ hook)
_lock = threading.Lock()
_native_menu = [0.0]                              # tới lúc này thì menu chuột phải gốc được hiện (mục "Menu đầy đủ")
_hook = {"tid": 0, "launch": 0, "all": None}
_pids: dict[int, list] = {}                      # tiến trình nhân -> hook đã gắn
_bubbles: dict[int, dict] = {}                   # cửa sổ hộp đang giấu -> {"main": cửa sổ trang, "btn": [nút], "kind"}
_live: dict[int, dict] = {}                      # cửa sổ trang đang có hộp nhắc -> {"rect": chỗ đã báo}


def _cls(h: int) -> str:
    b = ctypes.create_unicode_buffer(64)
    np._api()[0].GetClassNameW(h, b, 64)
    return b.value


def _pid(h: int) -> int:
    d = W.DWORD()
    np._api()[0].GetWindowThreadProcessId(h, ctypes.byref(d))
    return d.value


def _pane(h: int):
    return next((p for p in tuple(np._panes) if h and p.hwnd == h), None)


# ---------- luồng hook ----------
def _start() -> None:
    with _lock:
        if _hook["tid"]:
            return
        _hook["tid"] = -1
    u, _ = np._api()
    u.GetWindowThreadProcessId.argtypes, u.GetWindowThreadProcessId.restype = [W.HWND, ctypes.POINTER(W.DWORD)], W.DWORD
    u.GetWindowTextLengthW.argtypes, u.GetWindowTextLengthW.restype = [W.HWND], ctypes.c_int
    ready = threading.Event()
    threading.Thread(target=_hook_run, args=(ready,), daemon=True, name="native-hook").start()
    threading.Thread(target=_ui_run, daemon=True, name="native-ui").start()
    ready.wait(3)


def _do(fn) -> None:
    _todo.put(fn)
    if _hook["tid"] > 0:
        np._api()[0].PostThreadMessageW(_hook["tid"], WM_DO, 0, 0)


class launching:
    """Bao quanh lúc mở nhân: nghe cửa sổ mới của cả máy, cửa sổ nào sinh ra ở chỗ OFFSCREEN là của nhân mình."""

    def __enter__(self):
        _start()

        def on():
            _hook["launch"] += 1
            if not _hook["all"]:
                _hook["all"] = np._api()[0].SetWinEventHook(CREATE, SHOW, None, _cb, 0, 0, 0)
        _do(on)

    def __exit__(self, *_a):
        def off():
            _hook["launch"] -= 1
            if _hook["launch"] <= 0 and _hook["all"]:
                np._api()[0].UnhookWinEvent(_hook["all"])
                _hook["all"] = None
        threading.Timer(2, lambda: _do(off)).start()


def watch(hwnd: int) -> None:
    """Cửa sổ vừa ghim: theo dõi tiến trình của nó (cả khi dytool không phải bên mở)."""
    _start()
    pid = _pid(hwnd)
    _do(lambda: _follow(pid))


def _follow(pid: int) -> None:
    if not pid or pid in _pids:
        return
    u, _ = np._api()
    _pids[pid] = [u.SetWinEventHook(CREATE, HIDE, None, _cb, pid, 0, 0)]


def _event(e: int, h: int, obj: int) -> None:
    u, _ = np._api()
    if obj:
        return          # phần tử bên trong cửa sổ, không phải cửa sổ
    if e in (HIDE, DESTROY):
        if h in _bubbles:
            _q.put(("gone", h))
        return
    if e not in (CREATE, SHOW) or _cls(h) != "Chrome_WidgetWin_1":
        return
    pid = _pid(h)
    if pid not in _pids:
        if _hook["launch"] > 0 and np._rect(h)[0] <= np.OFFSCREEN:
            _follow(pid)
        else:
            return
    owner, ex = u.GetWindowLongPtrW(h, np.GWLP_OWNER), u.GetWindowLongPtrW(h, np.GWL_EXSTYLE)
    if not owner:
        if e == CREATE and not ex & np.WS_EX_TOOLWINDOW:
            u.SetWindowLongPtrW(h, np.GWL_EXSTYLE, (ex | np.WS_EX_TOOLWINDOW) & ~np.WS_EX_APPWINDOW)
        return
    if e == SHOW and h not in _bubbles and _pane(owner):
        if ex & WS_EX_TRANSPARENT:
            _q.put(("fly", h))                  # hình bay lúc tải file xuống, vẽ lên thanh của dytool
        elif ex & WS_EX_TOPMOST:                # menu chuột phải (danh sách xổ xuống của trang không có dấu này)
            if _ui["ok"] and time.monotonic() > _native_menu[0]:
                _conceal(h)
                _bubbles[h] = {"main": owner, "btn": [], "kind": "menu", "at": time.monotonic()}
                _q.put(("menu", h))
        elif u.GetWindowTextLengthW(h) and _ui["ok"]:
            _conceal(h)
            _bubbles[h] = {"main": owner, "btn": [], "kind": "", "at": time.monotonic()}
            _q.put(("pop", h))


@ctypes.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
def _cb(_h, e, h, obj, _child, _t, _ms):
    if not h:
        return
    try:
        _event(e, int(h), obj)
    except Exception as x:      # noqa: BLE001 — cửa sổ vừa đóng
        print("native_ui hook:", x, flush=True)


def _hook_run(ready: threading.Event) -> None:
    np._per_monitor()
    u, _ = np._api()
    m = W.MSG()
    u.PeekMessageW(ctypes.byref(m), None, 0, 0, 0)      # tạo hàng đợi tin trước khi ai gửi tới
    _hook["tid"] = ctypes.windll.kernel32.GetCurrentThreadId()
    ready.set()
    while True:
        while not _todo.empty():
            try:
                _todo.get()()
            except Exception as x:      # noqa: BLE001
                print("native_ui:", x, flush=True)
        if u.GetMessageW(ctypes.byref(m), None, 0, 0) <= 0:
            return
        if m.message != WM_DO:
            u.DispatchMessageW(ctypes.byref(m))


def _conceal(h: int) -> None:
    u, g = np._api()
    u.SetWindowLongPtrW(h, np.GWL_EXSTYLE, u.GetWindowLongPtrW(h, np.GWL_EXSTYLE) | np.WS_EX_LAYERED)
    u.SetLayeredWindowAttributes(h, 0, 0, 2)
    u.SetWindowRgn(h, g.CreateRectRgn(0, 0, 0, 0), False)


def _reveal(h: int) -> None:
    u, _ = np._api()
    u.SetWindowRgn(h, None, True)
    u.SetLayeredWindowAttributes(h, 0, 255, 2)
    u.SetWindowLongPtrW(h, np.GWL_EXSTYLE, u.GetWindowLongPtrW(h, np.GWL_EXSTYLE) & ~np.WS_EX_LAYERED)


# ---------- chữ của nhân -> tiếng Việt ----------
_VI = [(r"Show notifications", "Gửi thông báo cho bạn"), (r"Know your (precise )?location", "Biết vị trí của bạn"),
       (r"Use (your|available) (camera|video).*(microphone|audio).*", "Dùng camera và micro"),
       (r"Use (your|available) microphones?.*", "Dùng micro của bạn"), (r"Use (your|available) cameras?.*", "Dùng camera của bạn"),
       (r"(See|Read) text and images (copied to|on) (the|your) clipboard", "Đọc chữ và hình bạn vừa chép"),
       (r"Control and reprogram your MIDI devices", "Điều khiển thiết bị MIDI"),
       (r"Manage windows on all your displays", "Đặt cửa sổ trên mọi màn hình"),
       (r"Use the fonts on your computer.*", "Dùng phông chữ trên máy bạn"), (r"Download multiple files", "Tải nhiều file cùng lúc"),
       (r"Know when you('|’)re actively using (this|your) device", "Biết khi nào bạn đang dùng máy"),
       (r"Store files on this device|Permanently store.*", "Lưu dữ liệu trên máy này"),
       (r"Look for and connect to any device on your local network|Access other apps and services.*|.*local network.*", "Kết nối thiết bị trong mạng nhà"),
       (r"Move and zoom your camera.*", "Dùng và điều khiển camera"), (r"Share your screen.*", "Xem màn hình của bạn"),
       (r"Allow", "Cho phép"), (r"Block|Don('|’)t allow", "Chặn"), (r"Allow while visiting the site", "Cho phép khi ở trang này"),
       (r"Allow (this time|once)", "Chỉ lần này"), (r"Never allow", "Không cho phép"), (r"Not now|No thanks", "Để sau"), (r"Got it|OK", "Đã hiểu"),
       (r"Cancel", "Huỷ"), (r"Save", "Lưu"), (r"Never", "Không bao giờ"), (r"Continue", "Tiếp tục")]
_VI_RE = [(re.compile(a + r"\Z", re.I), b) for a, b in _VI]


def vi(s: str) -> str:
    s = (s or "").strip()
    m = re.match(r"(?:https?://)?(\S+) wants to\Z", s)
    if m:
        return f"{m[1]} muốn"
    return next((b for a, b in _VI_RE if a.match(s)), s)


# ---------- luồng UI Automation ----------
_ui: dict = {"ok": False}


def _load() -> None:
    import clr
    for n in ("UIAutomationClient", "UIAutomationTypes"):
        clr.AddReference(f"{n}, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
    from System import IntPtr
    from System.Windows.Automation import AutomationElement as AE, Condition, InvokePattern, PropertyCondition, TreeScope
    _ui.update(AE=AE, ptr=IntPtr, scope=TreeScope, any=Condition.TrueCondition, inv=InvokePattern.Pattern,
               cond=lambda c: PropertyCondition(AE.ClassNameProperty, c))
    _ui["AE"].RootElement.Current.Name          # hỏi thử 1 lần: nạp sẵn, lần đầu chậm ~0,1 s
    _ui["ok"] = True


def _all(el) -> list:
    r = el.FindAll(_ui["scope"].Descendants, _ui["any"])
    return [r[i] for i in range(r.Count)]


def _inner(h: int, cls: str):
    """Hộp nhân vẽ trong cửa sổ trang: chỉ tìm trong các RootView phụ, KHÔNG đi vào cây của trang web (to, và bật chế độ trợ năng của trang)."""
    top = _ui["AE"].FromHandle(_ui["ptr"](h)).FindFirst(_ui["scope"].Children, _ui["cond"]("BrowserRootView"))
    if not top:
        return None, None
    r = top.FindAll(_ui["scope"].Children, _ui["cond"]("RootView"))
    for i in range(r.Count):
        v = r[i].FindFirst(_ui["scope"].Descendants, _ui["cond"](cls))
        if v:
            return v, r[i]
    return None, None


def _place(h: int, el) -> dict | None:
    """Chỗ của phần tử so với góc trang (điểm ảnh thật)."""
    p, b = _pane(h), el.Current.BoundingRectangle
    if not p or b.IsEmpty or b.Width < 20 or b.Height < 10:
        return None
    wl, wt, *_ = np._rect(h)
    L, T = p._inset[:2]
    return {"x": round(b.X - wl - L), "y": round(b.Y - wt - T), "w": round(b.Width), "h": round(b.Height)}


def _tell(h: int, every: bool = False, /, **m) -> None:
    p = _pane(h)
    if p:
        p.tell(m, every)


def _look(h: int) -> None:
    """Hộp nhắc đang mở ở đâu (đổi cỡ khung thì nó dời) -> báo khung đặt hộp dytool đúng chỗ."""
    st = _live.get(h)
    if not st or not _pane(h):
        _live.pop(h, None)
        return
    _v, root = _inner(h, "JavaScriptTabModalDialogViewViews")
    r = root and _place(h, root)
    if r and r != st["rect"]:
        st["rect"] = r
        _tell(h, t="dialog-at", **r)


def _pop(h: int) -> None:
    """Hộp nhân vừa mở ở cửa sổ riêng: chỉ có chữ + nút -> vẽ lại theo dytool; còn lại trả về như cũ."""
    b = _bubbles.get(h)
    if not b:
        return
    els = _all(_ui["AE"].FromHandle(_ui["ptr"](h)))
    info = [(e, e.Current.ClassName or "", e.Current.Name or "", e.Current.ControlType.ProgrammaticName.split(".")[-1]) for e in els]
    if any(c.startswith("Download") for _e, c, _n, _k in info):
        b["kind"] = "dl"                        # tải xuống: khung có danh sách riêng (tin của CDP)
        return
    btn = [(e, n) for e, c, n, k in info if k == "Button" and c == "MdTextButton" and n]
    txt = [n for _e, c, n, k in info if k == "Text" and n]
    other = [k for _e, c, _n, k in info if k not in ("Pane", "Window", "Text", "Button", "Image", "Separator", "Group")]
    if not btn or not txt or other:
        _bubbles.pop(h, None)
        _reveal(h)
        return
    b.update(kind="ask", btn=[e for e, _n in btn], close=next((e for e, c, n, k in info if k == "Button" and c == "ImageButton"), None))
    _tell(b["main"], t="ask", id=h, on=True, title=vi(txt[0]), lines=[vi(x) for x in txt[1:]], btn=[vi(n) for _e, n in btn])


def _menu(h: int) -> None:
    b, u = _bubbles.get(h), np._api()[0]
    if not b:
        return
    p = _pane(b["main"])
    ok = p and _ui["AE"].FromHandle(_ui["ptr"](h)).FindFirst(_ui["scope"].Children, _ui["cond"]("MenuHostRootView"))
    if ok:
        at, r, w = W.POINT(), np._rect(h), p.want
        u.GetCursorPos(ctypes.byref(at))
        x, y = (at.x, at.y) if r[0] - 4 <= at.x <= r[2] + 4 and r[1] - 4 <= at.y <= r[3] + 4 else (r[0] + 24, r[1] + 12)    # mở bằng phím Menu
        wl, wt, *_ = np._rect(p.hwnd)
        ok = w and p.tell({"t": "_menu", "h": h, "x": x - wl - p._inset[0], "y": y - wt - p._inset[1], "w": w["w"], "hh": w["h"]})
    if not ok:
        _show(h)
        return
    threading.Timer(1.5, lambda: _q.put(("show", h))).start()       # khung không trả lời -> đừng để kẹt menu vô hình


def _show(h: int) -> None:
    if _bubbles.pop(h, None):
        _reveal(h)


def _gone(h: int) -> None:
    b = _bubbles.pop(h, None)
    if b and b["kind"] == "ask":
        _tell(b["main"], True, t="ask", id=h, on=False)


def _answer(h: int, i: int) -> None:
    b = _bubbles.get(h)
    if not b or b["kind"] != "ask":
        return
    e = b["btn"][i] if 0 <= i < len(b["btn"]) else b.get("close")
    if not e:
        return

    def press():
        # nhân bỏ qua cú bấm lúc hộp vừa hiện (chống bấm nhầm), bấm dồn thì nó tính giờ lại -> chờ đủ rồi mới bấm
        for _i in range(4):
            time.sleep(max(0.0, b["at"] + 1.2 - time.monotonic()))
            if _bubbles.get(h) is not b:
                return
            e.GetCurrentPattern(_ui["inv"]).Invoke()
            b["at"] = time.monotonic()
            time.sleep(0.3)
    threading.Thread(target=_safe, args=(press,), daemon=True, name="native-press").start()


def _fly(h: int) -> None:
    u, _ = np._api()
    p = _pane(u.GetWindowLongPtrW(h, np.GWLP_OWNER))
    for _i in range(6):
        if not p or not p.hwnd or not u.IsWindow(h):
            return
        r = np._rect(h)
        if r[2] > r[0]:
            if r[1] < np._rect(p.hwnd)[1] + p._inset[1] - 4:
                _conceal(h)
            return
        time.sleep(0.01)


def _ui_run() -> None:
    np._per_monitor()
    try:
        _load()
    except Exception as x:      # noqa: BLE001 — thiếu thành phần của Windows: hộp gốc hiện như cũ
        print("native_ui: không dùng được UI Automation, giữ hộp gốc:", x, flush=True)
        return
    do = {"pop": _pop, "gone": _gone, "answer": _answer, "fly": _fly, "menu": _menu, "show": _show, "look": _look}
    while True:
        try:
            k, *a = _q.get(timeout=0.15 if _live else None)
        except queue.Empty:
            for h in tuple(_live):                  # hộp nhắc đang mở: khung đổi cỡ thì chỗ của nó đổi theo
                _safe(_look, h)
            continue
        if k == "dialog":
            _live.pop(a[0], None)
            if not a[1]:
                continue
            _live[a[0]] = {"rect": None}
            k, a = "look", a[:1]
        if not _safe(do[k], *a) and k in ("pop", "menu"):
            _bubbles.pop(a[0], None)
            _safe(_reveal, a[0])                    # đọc lỗi -> trả hộp gốc, không để người dùng kẹt với hộp vô hình


def _safe(fn, *a) -> bool:
    try:
        fn(*a)
        return True
    except Exception as x:      # noqa: BLE001 — phần tử vừa mất
        if "ElementNotAvailable" not in type(x).__name__:
            print(f"native_ui {fn.__name__}:", x, flush=True)
        return False


# ---------- browser_view gọi ----------
def dialog(hwnd: int, on: bool) -> None:
    if hwnd:
        _q.put(("dialog", hwnd, on))


def show(menu: int) -> None:
    """Trả menu gốc ra (chỗ bấm không đọc được)."""
    _q.put(("show", menu))


def native_menu_next() -> None:
    _native_menu[0] = time.monotonic() + 1.5


def answer(bubble: int, i: int) -> None:
    _q.put(("answer", bubble, i))
