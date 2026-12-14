"""Ghim CỬA SỔ THẬT của no1tdBrowser vào khung bên phải (người dùng 2026-12-14: "làm native, chạy trực tiếp chứ chụp ảnh gì
cho chậm, giống kiểu Claude"). Kế hoạch + số đo: docs/native-browser-plan.md.

Cửa sổ trình duyệt vẫn là cửa sổ riêng của Windows nhưng thuộc sở hữu (owner) cửa sổ dytool: luôn nằm trên dytool, không có
nút ở taskbar, mất theo khi dytool tắt. Vùng hiện (SetWindowRgn) chỉ chừa đúng phần trang web — thanh tab, thanh địa chỉ và
viền của nhân nằm ngoài vùng đó — trừ thêm những chỗ menu / hộp thoại của dytool đang đè lên.

Ai làm gì:
- trang dytool (base.html) báo khung ở đâu trong trang, có hiện không, chỗ nào bị đè -> `Pane.want`;
- cửa sổ dytool dời / đổi cỡ / thu nhỏ (winchrome) -> `host_changed`;
- MỖI cửa sổ trình duyệt 1 luồng riêng gọi Win32. Không gọi từ luồng giao diện: trình duyệt treo thì SetWindowPos đứng
  chờ nó (đo: 4 giây, kể cả SWP_ASYNCWINDOWPOS) -> chỉ luồng đó đứng, dytool vẫn dùng được.

Chỉ Windows + app desktop; ngoài ra khung dùng cách chiếu ảnh cũ (browser_view.py).
"""
from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes as W

OFFSCREEN = -30000          # chỗ mở cửa sổ trước khi ghim: ngoài mọi màn hình
SIDE = -7000                 # cửa sổ làm việc của việc tự động: ngoài màn hình, khác chỗ OFFSCREEN để find_moved không nhận nhầm
TICK = 0.5                  # giây: soi lại (nhân hiện thêm thanh thông báo, tự đặt lại vùng hiện, hết treo…)

GWL_STYLE, GWL_EXSTYLE, GWLP_OWNER = -16, -20, -8
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x80000, 0x08000000
HWND_BOTTOM = 1
WS_CAPTION, WS_THICKFRAME, WS_MINIMIZEBOX, WS_MAXIMIZEBOX = 0x00C00000, 0x00040000, 0x00020000, 0x00010000
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_FRAMECHANGED, SWP_NOOWNERZORDER = 0x20, 0x200
SWP_BASE = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
RGN_DIFF = 4
GW_HWNDPREV = 3
SMTO_ABORTIFHUNG = 2

_host: dict = {"form": 0, "web": 0}
_panes: set["Pane"] = set()
_lock = threading.Lock()
_u = _g = None


def _api():
    global _u, _g
    if _u is None:
        u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
        I, H = ctypes.c_int, W.HWND
        for fn, args, res in (
                (u.SetLayeredWindowAttributes, [H, W.DWORD, ctypes.c_ubyte, W.DWORD], W.BOOL),
                (u.SetWindowPos, [H, H, I, I, I, I, W.UINT], W.BOOL),
                (u.SetWindowLongPtrW, [H, I, ctypes.c_ssize_t], ctypes.c_ssize_t),
                (u.GetWindowLongPtrW, [H, I], ctypes.c_ssize_t),
                (u.SetWindowRgn, [H, W.HRGN, W.BOOL], I),
                (u.GetWindowRgnBox, [H, ctypes.POINTER(W.RECT)], I),
                (u.GetWindowRect, [H, ctypes.POINTER(W.RECT)], W.BOOL),
                (u.ClientToScreen, [H, ctypes.POINTER(W.POINT)], W.BOOL),
                (u.ShowWindow, [H, I], W.BOOL), (u.ShowWindowAsync, [H, I], W.BOOL),
                (u.IsWindow, [H], W.BOOL), (u.IsWindowVisible, [H], W.BOOL), (u.IsIconic, [H], W.BOOL),
                (u.GetWindow, [H, W.UINT], H), (u.SetForegroundWindow, [H], W.BOOL), (u.GetForegroundWindow, [], H),
                (u.PostMessageW, [H, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
                (u.PostThreadMessageW, [W.DWORD, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
                (u.RegisterHotKey, [H, I, W.UINT, W.UINT], W.BOOL), (u.UnregisterHotKey, [H, I], W.BOOL),
                (u.SetWinEventHook, [W.DWORD, W.DWORD, W.HMODULE, ctypes.c_void_p, W.DWORD, W.DWORD, W.DWORD], W.HANDLE),
                (u.GetMessageW, [ctypes.POINTER(W.MSG), H, W.UINT, W.UINT], I),
                (u.GetClassNameW, [H, W.LPWSTR, I], I),
                (u.FindWindowExW, [H, H, W.LPCWSTR, W.LPCWSTR], H),
                (u.SendMessageTimeoutW, [H, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t)],
                 ctypes.c_ssize_t),
                (g.CreateRectRgn, [I, I, I, I], W.HRGN), (g.CombineRgn, [W.HRGN, W.HRGN, W.HRGN, I], I),
                (g.DeleteObject, [W.HANDLE], W.BOOL)):
            fn.argtypes, fn.restype = args, res
        _u, _g = u, g
    return _u, _g


def _rect(h: int) -> tuple[int, int, int, int]:
    r = W.RECT()
    _api()[0].GetWindowRect(h, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _per_monitor() -> None:
    """Toạ độ điểm ảnh thật trong luồng này, dù tiến trình khai báo kiểu phóng to nào."""
    try:
        f = _api()[0].SetThreadDpiAwarenessContext
        f.argtypes, f.restype = [ctypes.c_void_p], ctypes.c_void_p
        f(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass


# ---------- cửa sổ dytool ----------
def set_host(form: int, web: int, focus=None) -> None:
    """desktop.py gọi 1 lần: cửa sổ chính + ô WebView2 trong nó + hàm đưa con trỏ phím về giao diện dytool."""
    _host.update(form=int(form), web=int(web), focus=focus)


def available() -> bool:
    """Ghim được không: app desktop trên Windows + bật ở Cài đặt › Gỡ lỗi."""
    from . import debugmode
    return sys.platform == "win32" and bool(_host["form"]) and debugmode.native_browser()


def host_changed() -> None:
    """Cửa sổ dytool vừa dời / đổi cỡ / ẩn / hiện (luồng giao diện — chỉ đánh thức, không chờ)."""
    for p in tuple(_panes):
        p.wake.set()


def before_minimize() -> None:
    """Sắp thu nhỏ / mở lại dytool: Windows báo cho từng cửa sổ con sở hữu và CHỜ trả lời -> trình duyệt đang treo thì dytool đứng
    theo (đo: 5 giây). Cái nào không trả lời thì thôi sở hữu trước; hết treo luồng của nó nhận lại."""
    for p in tuple(_panes):
        if p.hwnd and not p.alive(120):
            _api()[0].SetWindowLongPtrW(p.hwnd, GWLP_OWNER, 0)
            p.owned = False
            _api()[0].ShowWindowAsync(p.hwnd, SW_HIDE)


# ---------- phím tắt ----------
# Con trỏ đang ở trong trang thì phím đi thẳng vào nhân: Ctrl+L đưa con trỏ vào thanh địa chỉ đang bị giấu, Ctrl+T / Ctrl+Tab đổi tab mà
# hàng tab của dytool không biết. Đăng ký đúng các tổ hợp này với Windows (RegisterHotKey) CHỈ trong lúc cửa sổ trình duyệt ghim đang ở
# trước — không nghe lén bàn phím (không dùng hook), sang app khác là nhả ngay. Ctrl+K / Ctrl+E không lấy: nhiều trang (Google Docs…) dùng.
_ALT, _CTRL, _SHIFT = 1, 2, 4
_HOTKEYS = [(_CTRL, 0x54, "new"), (_CTRL, 0x4E, "new"), (_CTRL | _SHIFT, 0x4E, "new"), (_CTRL, 0x57, "close"), (_CTRL, 0x73, "close"), (_CTRL | _SHIFT, 0x57, "close"),
            (_CTRL, 0x4C, "addr"), (_ALT, 0x44, "addr"), (0, 0x75, "addr"),
            (_CTRL, 0x09, "next"), (_CTRL, 0x22, "next"), (_CTRL | _SHIFT, 0x09, "prev"), (_CTRL, 0x21, "prev"),
            *[(_CTRL, 0x30 + n, f"tab{n}") for n in range(1, 9)], (_CTRL, 0x39, "last"), (_CTRL, 0x46, "find"), (_CTRL, 0x47, "find"), (0, 0x72, "find"), (0, 0x7A, "max"), (_ALT, 0x73, "quit")]
WM_HOTKEY, WM_CLOSE, WM_POKE = 0x0312, 0x0010, 0x8000 + 1
EVENT_SYSTEM_FOREGROUND = 3
_keys = {"tid": 0}


def _start_keys() -> None:
    with _lock:
        if _keys["tid"]:
            return
        _keys["tid"] = -1
    threading.Thread(target=_keys_run, daemon=True, name="native-keys").start()


def _poke_keys() -> None:
    if _keys["tid"] > 0:
        _api()[0].PostThreadMessageW(_keys["tid"], WM_POKE, 0, 0)


def _front() -> "Pane | None":
    h = _api()[0].GetForegroundWindow()
    return next((p for p in tuple(_panes) if h and p.hwnd == h), None)


def _keys_run() -> None:
    u, _ = _api()
    _keys["tid"] = ctypes.windll.kernel32.GetCurrentThreadId()
    was = [None]            # cửa sổ trình duyệt đang ở trước
    on = [None]             # None = không giữ phím nào; True / False = đang giữ, có / không kèm phím tìm

    def sync():
        p = _front()
        if p and p is not was[0]:
            p.tell({"t": "front"})          # người dùng vừa bấm vào trang -> khung đóng menu đang mở
        was[0] = p
        want = (p.top() not in p.nofind) if p else None
        if want == on[0]:
            return
        on[0] = want
        for i, (mod, vk, name) in enumerate(_HOTKEYS):
            if want is not None and (want or name != "find"):
                u.RegisterHotKey(None, i + 1, mod, vk)      # app khác đã giữ tổ hợp đó -> thôi, nhân tự xử lý
            else:
                u.UnregisterHotKey(None, i + 1)

    @ctypes.WINFUNCTYPE(None, W.HANDLE, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
    def changed(*_a):
        sync()
    hook = u.SetWinEventHook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, changed, 0, 0, 0)
    sync()
    m = W.MSG()
    while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        try:
            if m.message == WM_HOTKEY:
                p, name = _front(), _HOTKEYS[m.wParam - 1][2]
                if not p:
                    continue
                if name == "quit":
                    u.PostMessageW(_host["form"], WM_CLOSE, 0, 0)       # Alt+F4 trong trang = của dytool (thu xuống khay)
                    continue
                if name in ("addr", "new", "find"):
                    focus_host()
                p.key(name)
            elif m.message == WM_POKE:
                sync()
            else:
                u.DispatchMessageW(ctypes.byref(m))
        except Exception as e:      # noqa: BLE001
            print("native_pane phím:", e, flush=True)
    u.UnhookWinEvent(hook)


def focus_host() -> None:
    """Con trỏ phím về giao diện dytool (gõ địa chỉ)."""
    _api()[0].SetForegroundWindow(_host["form"])
    if _host.get("focus"):
        _host["focus"]()


def keep_focus_host(sec: float = 0.8) -> None:
    """Tab mới bằng Ctrl+T: nhân vừa được đưa trang lên thì tự giành con trỏ, trễ vài chục ms -> giữ con trỏ ở dytool một lúc."""
    u, _ = _api()
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if any(p.hwnd and p.hwnd == u.GetForegroundWindow() for p in tuple(_panes)):
            focus_host()
        time.sleep(0.04)


# ---------- cửa sổ trình duyệt ----------
def hide_side() -> None:
    """Cửa sổ làm việc của việc tự động (browsers._side_page): giấu bằng cách làm trong suốt + không có vùng nào để bấm, rồi đưa về chỗ
    bình thường, nằm dưới cùng (để ở -7000 thì trang web đọc được screenX = -7000). Bỏ khỏi thanh tác vụ và Alt+Tab."""
    u, g = _api()
    for h, r in chrome_windows().items():
        if OFFSCREEN // 2 < r[0] < SIDE // 2 and OFFSCREEN // 2 < r[1] < SIDE // 2:
            ex = u.GetWindowLongPtrW(h, GWL_EXSTYLE)
            u.ShowWindow(h, SW_HIDE)
            u.SetWindowLongPtrW(h, GWL_EXSTYLE, (ex | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW)
            u.SetLayeredWindowAttributes(h, 0, 0, 2)
            u.SetWindowRgn(h, g.CreateRectRgn(0, 0, 0, 0), False)
            u.SetWindowPos(h, HWND_BOTTOM, 60, 40, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE)
            u.ShowWindow(h, SW_SHOWNOACTIVATE)


def chrome_windows() -> dict[int, tuple[int, int, int, int]]:
    """Mọi cửa sổ Chromium đang có -> vị trí (để nhận ra cửa sổ nào vừa dời theo lệnh CDP)."""
    u, _ = _api()
    out: dict = {}

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def each(h, _lp):
        b = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, b, 64)
        if b.value == "Chrome_WidgetWin_1":
            out[int(h)] = _rect(h)
        return True
    u.EnumWindows(each, 0)
    return out


class Pane:
    """1 cửa sổ trình duyệt đang ghim, dùng chung cho mọi tab của khung nằm trong cửa sổ đó (tab nào đang xem thì báo show).
    Mọi lệnh Win32 tới cửa sổ chạy ở luồng của Pane."""

    def __init__(self):
        self.hwnd = 0
        self.owned = False
        self.wants: dict = {}               # tab -> {x, y, w, h: điểm ảnh thật trong trang; show; holes: [(l, t, r, b)]}
        self.keys: dict = {}                # tab -> hàm nhận phím tắt (gọi từ luồng phím)
        self.masks: set = set()              # tab đang có hộp nhắc -> giấu ngay chỗ nhân vẽ hộp, trước khi khung báo lỗ
        self.nofind: set = set()            # tab mà trang tự lo Ctrl+F
        self.says: dict = {}                # tab -> hàm gửi tin về khung (native_ui.py: hộp xin quyền, thanh tìm)
        self.gone = False                   # cửa sổ đã bị đóng
        self.wake = threading.Event()
        self.stop = False
        self._next: tuple | None = None     # (hwnd mới,) chờ luồng nhận
        self._focus = False
        self._inset = (8, 88, 8, 8)         # trang cách mép cửa sổ: trái, trên, phải, dưới (đo lại từ cửa sổ thật)
        self._key = None
        self._shown = False
        with _lock:
            _panes.add(self)
        _start_keys()
        threading.Thread(target=self._run, daemon=True, name="native-pane").start()

    # --- gọi từ nơi khác (không chờ) ---
    def bind(self, hwnd: int) -> None:
        self._next = (hwnd,)
        self.wake.set()

    def place(self, tab, want: dict | None) -> None:
        self.wants.pop(tab, None)           # đưa xuống cuối: 2 tab cùng báo đang xem thì tab báo sau thắng
        if want is not None:
            self.wants[tab] = want
        self.wake.set()

    @property
    def want(self) -> dict | None:
        return next((w for w in reversed(list(self.wants.values())) if w["show"]), None)

    def top(self):
        """Tab đang xem."""
        return next((t for t, w in reversed(list(self.wants.items())) if w["show"]), None)

    def key(self, name: str) -> None:
        """Phím tắt bấm lúc đang ở trong trang -> tab đang xem xử lý."""
        for tab, w in reversed(list(self.wants.items())):
            if w["show"] and tab in self.keys:
                self.keys[tab](name)
                return

    def tell(self, m: dict, every: bool = False) -> bool:
        """Tin cho tab đang xem (every: mọi tab chung cửa sổ, vd. hộp đã đóng). False = không có tab nào nhận."""
        sent = False
        for tab, w in reversed(list(self.wants.items())):
            if (every or w["show"]) and tab in self.says:
                self.says[tab](m)
                sent = True
                if not every:
                    break
        return sent

    def focus(self) -> None:
        self._focus = True
        self.wake.set()

    def close(self) -> None:
        self.stop = True
        self.wake.set()

    def alive(self, ms: int = 200) -> bool:
        return bool(_api()[0].SendMessageTimeoutW(self.hwnd, 0, 0, 0, SMTO_ABORTIFHUNG, ms, ctypes.byref(ctypes.c_size_t())))

    # --- luồng riêng ---
    def _run(self) -> None:
        _per_monitor()
        while not self.stop:
            self.wake.wait(TICK)
            self.wake.clear()
            try:
                if self._next:
                    (h,), self._next = self._next, None
                    if h != self.hwnd:
                        self._drop()
                        self._take(h)
                if self.hwnd:
                    self._apply()
            except Exception as e:      # noqa: BLE001 — cửa sổ vừa đóng giữa chừng: vòng sau soi lại
                print("native_pane:", e, flush=True)
        with _lock:
            _panes.discard(self)
        self._drop()

    def _take(self, h: int) -> None:
        u, _ = _api()
        u.ShowWindow(h, SW_HIDE)
        self._old_style = u.GetWindowLongPtrW(h, GWL_STYLE)
        u.SetWindowLongPtrW(h, GWL_STYLE, self._old_style & ~(WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX))
        u.SetWindowLongPtrW(h, GWL_EXSTYLE, u.GetWindowLongPtrW(h, GWL_EXSTYLE) & ~WS_EX_TOOLWINDOW)    # native_ui đặt lúc vừa tạo
        u.SetWindowLongPtrW(h, GWLP_OWNER, _host["form"])
        # bóng đổ + viền của Windows vẽ quanh CẢ cửa sổ (không theo vùng hiện) -> tắt, không thì lộ quanh khung
        ctypes.windll.dwmapi.DwmSetWindowAttribute(W.HWND(h), 2, ctypes.byref(ctypes.c_int(1)), 4)    # NCRENDERING_POLICY = DISABLED
        u.SetWindowPos(h, None, 0, 0, 0, 0, SWP_BASE | SWP_NOSIZE | SWP_NOMOVE | SWP_FRAMECHANGED)
        self.hwnd = h
        self._above()
        self.hwnd, self.owned, self._key, self._shown = h, True, None, False
        _poke_keys()
        from . import native_ui
        native_ui.watch(h)

    def _above(self) -> None:
        """Nhận chủ không tự đổi thứ tự trước sau -> đặt ngay trên cửa sổ dytool (không vọt lên trước app khác)."""
        u, _ = _api()
        u.SetWindowPos(self.hwnd, u.GetWindow(_host["form"], GW_HWNDPREV) or 0, 0, 0, 0, 0,
                       SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)

    def _drop(self) -> None:
        """Thôi ghim (đóng tab, sang cửa sổ popup): ẩn đi, trả về cửa sổ thường ngoài màn hình."""
        u, _ = _api()
        h, self.hwnd = self.hwnd, 0
        if h and u.IsWindow(h):
            u.ShowWindow(h, SW_HIDE)
            u.SetWindowLongPtrW(h, GWLP_OWNER, 0)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(W.HWND(h), 2, ctypes.byref(ctypes.c_int(0)), 4)

    def _measure(self) -> None:
        """Trang nằm đâu trong cửa sổ: ô vẽ trang của Chromium là 1 cửa sổ con -> đo thẳng, không đoán chiều cao thanh."""
        u, _ = _api()
        wl, wt, wr, wb = _rect(self.hwnd)
        c = None
        while True:
            c = u.FindWindowExW(self.hwnd, c, "Chrome_RenderWidgetHostHWND", None)
            if not c:
                return
            if u.IsWindowVisible(c) or not self._shown:
                cl, ct, cr, cb = _rect(c)
                if cr - cl > 50 and cb - ct > 50:
                    break
        L, T = cl - wl, ct - wt
        if 0 <= L < 60 and 0 <= T < 500:
            self._inset = (L, T, L, L)          # phải / dưới = viền vô hình như bên trái (trang đổi cỡ trễ hơn cửa sổ)

    def _apply(self) -> None:
        u, _ = _api()
        h, w = self.hwnd, self.want
        if not u.IsWindow(h):
            self.hwnd, self.gone = 0, True
            return
        if not w and self._shown and len(self.wants) > 1:
            time.sleep(0.08)                    # đang đổi qua lại 2 tab cùng cửa sổ: chờ tab kia báo, khỏi chớp tắt
            w = self.want
        if not self.owned:                      # đã thôi sở hữu vì treo (before_minimize): chỉ nhận lại khi nó trả lời được
            if not self.alive():
                return
            u.SetWindowLongPtrW(h, GWLP_OWNER, _host["form"])
            self._above()
            self.owned = True
            self._key = None
        full = not (u.GetWindowLongPtrW(h, GWL_STYLE) & WS_CAPTION == WS_CAPTION)      # video / F11 toàn màn hình
        show = bool(w and w["w"] > 40 and w["h"] > 40 and u.IsWindowVisible(_host["form"])
                    and not u.IsIconic(_host["form"]))
        if not show:
            if u.IsWindowVisible(h):
                u.ShowWindow(h, SW_HIDE)
            self._shown = False
            return
        if full:
            if self._key != "full":
                u.SetWindowRgn(h, None, True)
                self._key = "full"
            return
        self._measure()
        for _i in range(2):
            o = W.POINT(0, 0)
            u.ClientToScreen(_host["web"], ctypes.byref(o))
            L, T, R, B = ins = self._inset
            x, y, cw, ch = o.x + w["x"] - L, o.y + w["y"] - T, w["w"] + L + R, w["h"] + T + B
            cur = _rect(h)
            if cur != (x, y, x + cw, y + ch):
                same = (cur[2] - cur[0], cur[3] - cur[1]) == (cw, ch)
                u.SetWindowPos(h, None, x, y, cw, ch, SWP_BASE | (SWP_NOSIZE if same else 0))
            self._region(w, ins)
            self._measure()
            if self._inset == ins:
                break
        if not self._shown or not u.IsWindowVisible(h):
            u.ShowWindow(h, SW_SHOWNOACTIVATE)
            self._shown = True
        if self._focus:
            self._focus = False
            # chỉ khi người dùng đang ở dytool: không giật cửa sổ lên trước app khác
            if u.GetForegroundWindow() in (_host["form"], h):
                u.SetForegroundWindow(h)

    def _mask(self, w: dict) -> tuple | None:
        if self.top() not in self.masks:
            return None
        u, _ = _api()
        k = u.GetDpiForWindow(self.hwnd) / 96
        half, mid = round(min(482 * k, w["w"]) / 2), w["w"] // 2        # hộp nhắc của nhân: rộng 450 + bóng, giữa đỉnh trang
        return (mid - half, 0, mid + half, round(140 * k))

    def _region(self, w: dict, ins: tuple) -> None:
        u, g = _api()
        L, T, _r, _b = ins
        m = self._mask(w)
        holes = [*w["holes"], *([m] if m and not w["holes"] else [])]      # khung đã báo lỗ thật thì thôi che cả dải
        key = (w["w"], w["h"], ins, tuple(holes))
        box = W.RECT()
        kind = u.GetWindowRgnBox(self.hwnd, ctypes.byref(box))      # nhân có lúc tự bỏ vùng hiện (đổi giao diện Windows…)
        if key == self._key and kind > 1:
            return
        rgn = g.CreateRectRgn(L, T, L + w["w"], T + w["h"])
        for a, b, c, d in holes:
            hole = g.CreateRectRgn(L + a, T + b, L + c, T + d)
            g.CombineRgn(rgn, rgn, hole, RGN_DIFF)
            g.DeleteObject(hole)
        if u.SetWindowRgn(self.hwnd, rgn, True):        # được nhận thì Windows giữ rgn
            self._key = key
        else:
            g.DeleteObject(rgn)


def find_moved(before: dict, tries: int = 20) -> int:
    """Cửa sổ vừa đổi vị trí so với `before` (sau Browser.setWindowBounds). Không chắc đúng 1 cái -> 0."""
    for _i in range(tries):
        time.sleep(0.05)
        now = chrome_windows()
        # cửa sổ vừa bật có thể chưa kịp có trong `before`; cửa sổ Chrome khác của người dùng đang kéo thì không ở ngoài màn hình
        moved = [h for h, r in now.items() if r[1] < OFFSCREEN // 2 and r[:2] != before.get(h, (0, 0))[:2] and r[2] - r[0] > 200]
        if len(moved) == 1:
            return moved[0]
    return 0
