# Kết luận

**Tôi chọn B — cửa sổ no1tdBrowser thật, dùng quan hệ owner, định vị và cắt vùng hiển thị bằng Win32.** Giữ pywebview, FastAPI, HTMX và CDP hiện tại. Thay riêng lớp hiển thị và nhập liệu.

Tuy nhiên, tôi **chưa duyệt việc xoá screencast ở đợt 5**. Có ba rủi ro kỹ thuật cần chứng minh trước khi quyết định.

Tôi không chạy lệnh nào. Những nhận định dưới đây dựa trên mã bạn cung cấp, kết quả bạn đã đo và tài liệu API.

# 1. Đánh giá độc lập các phương án

Thang điểm 1–5, càng cao càng tốt. Cột công làm thì 5 là dễ nhất. Đây là đánh giá kỹ thuật, chưa phải benchmark.

| Phương án | Nhân + hồ sơ | Mượt | IME | Menu HTML | Bền | Dễ làm |
|---|---:|---:|---:|---:|---:|---:|
| **Owned window + SetWindowRgn** | 5 | 5 | 5 | 3 | 3 | 4 |
| SetParent + WS_CHILD | 5 | 5 | 3 | 2 | 2 | 3 |
| WebView2 thứ hai | 1 | 5 | 5 | 3 | 5 | 4 |
| CEF | 1 | 5 | 5 | 3 | 4 | 2 |
| Electron WebContentsView | 1 | 5 | 5 | 3 | 5 | 1 |
| DirectComposition trực tiếp | 5 | 5 | 2 | 4 | 1 | 1 |
| DWM thumbnail | 5 | 4 | 2 | 2 | 4 | 3 |
| Windows Graphics Capture + D3D11 | 5 | 4 | 2 | 4 | 4 | 2 |
| Screencast JPEG hiện tại | 5 | 2 | 3 | 5 | 4 | 5 |
| H.264 + WebCodecs | 5 | 3 | 3 | 5 | 3 | 2 |
| Cửa sổ riêng `--app` | 5 | 5 | 5 | 1 | 4 | 5 |
| `--kiosk` | 5 | 5 | 5 | 1 | 3 | 4 |

Những điểm loại quan trọng:

- **SetParent** có lợi thế tự di chuyển theo cha, nhưng Chromium được thiết kế chạy top-level. Reparent xuyên process có rủi ro DPI awareness, activation và popup. [Microsoft SetParent](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setparent).
- **WebView2, CEF, Electron** đều cần nhân tương thích của chính chúng. Chuyển sang Electron vẫn phải giải bài toán ghim `chrome.exe` bên ngoài.
- **DComp** không có API công khai ổn định để lấy trực tiếp cây visual nội bộ của Chromium bất kỳ.
- **DWM thumbnail, WGC** truyền hình ảnh, vẫn phải giải quyết nhập liệu. WGC có thể giữ ảnh trên GPU, đáng cân nhắc làm phương án dự phòng. [DWM](https://learn.microsoft.com/en-us/windows/win32/dwm/thumbnail-ovw) · [WGC](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture).
- **H.264** không có sẵn trong `Page.startScreencast`. Chuyển JPEG sang H.264 tại Python còn thêm một vòng xử lý. [CDP Page](https://raw.githubusercontent.com/ChromeDevTools/devtools-protocol/master/pdl/domains/Page.pdl).
- `--app` là tùy chọn bổ trợ cho B. `--kiosk` chiếm màn hình, không phù hợp.

# 2. Thiết kế tôi sẽ triển khai

## 2.1. Kiến trúc

```text
WinForms dytool HWND
 ├── WebView2
 │    ├── HTMX, tab, thanh địa chỉ
 │    └── .bv-scr (div trống)
 │
 └── Owned no1tdBrowser HWND
      └── Trang thật, GPU, chuột, bàn phím, âm thanh

Python
 ├── ProfileManager      vòng đời hồ sơ
 ├── BrowserController   CDP, target, navigation
 └── NativePane          HWND, vị trí, region, focus
```

Giữ WebSocket hiện tại cho `state`, `loading`, `go`, `back`, `reload`, `passkey`...

Bỏ khỏi đường hiển thị native toàn bộ `sender`, JPEG, canvas, textarea, `Input.dispatch*`, `FLY`, `drawn`.

## 2.2. Mở và nhận diện đúng cửa sổ

Tôi chọn **mỗi tab dytool một cửa sổ Chromium riêng, mỗi hồ sơ một browser process chính**.

1. Khởi động headed bằng SDK hiện tại, giữ nguyên cấu hình hồ sơ. Thử `--app=about:blank` và vị trí ngoài màn hình.
2. Với phiên có sẵn, tạo target bằng `Target.createTarget(url="about:blank", newWindow=True)`.
3. Lấy `targetId`, gọi `Browser.getWindowForTarget`.
4. `EnumWindows` → lọc `GetWindowThreadProcessId`, `GetClassNameW == Chrome_WidgetWin_1`, đối chiếu danh sách trước/sau khi tạo.
5. Nếu còn nhiều ứng viên, đặt tiêu đề trang trắng thành UUID bằng CDP, kiểm tra `GetWindowTextW`. Có thể xác minh thêm bằng hai lần thay đổi kích thước đặc trưng qua CDP.
6. Không nhận diện duy nhất được thì huỷ ghim.

**CHẮC:** `windowId` CDP không phải HWND. Chromium dùng mã phiên cửa sổ riêng. [Mã Chromium](https://chromium.googlesource.com/experimental/chromium/src/%2B/lkgr/chrome/browser/devtools/protocol/browser_handler.cc) · [CDP Target](https://raw.githubusercontent.com/ChromeDevTools/devtools-protocol/master/pdl/domains/Target.pdl).

Không lấy HWND đầu tiên theo PID. Không dùng `pages[0]` cho cửa sổ đang được worker sử dụng.

## 2.3. Ghim và giấu khung

Thực hiện tuần tự:

1. Lưu owner, style, exstyle, placement ban đầu.
2. `ShowWindowAsync(SW_HIDE)`.
3. `SetWindowLongPtrW(GWLP_HWNDPARENT, dytool_hwnd)`.
4. Bỏ `WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX`. Giữ top-level.
5. Thử bỏ `WS_EX_APPWINDOW`, thêm `WS_EX_TOOLWINDOW` nếu còn biểu tượng taskbar riêng.
6. `SetWindowPos` với `SWP_FRAMECHANGED | SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER`.
7. Đo viewport, đặt kích thước, áp region rồi `SW_SHOWNOACTIVATE`.

Không dùng `HWND_TOPMOST`.

**Viền 8 px:** So sánh `GetWindowRect` với `DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS)`. Windows có thể tính cả viền resize vô hình vào window rect. [Microsoft GetWindowRect](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getwindowrect).

Để giấu thanh Chrome, đo vùng document bằng UI Automation `BoundingRectangle`, kiểm tra thêm bằng trang thử có bốn góc màu. DWM bounds không cho biết chiều cao toolbar.

Giả sử viewport cách mép ngoài `L,T,R,B`, khung đích là `x,y,w,h`:

```text
WindowPos = (x-L, y-T, w+L+R, h+T+B)
Region    = (L, T, L+w, T+h)
```

**ĐOÁN:** `--app` giảm đáng kể phần phải cắt. Cần thử riêng cửa sổ thứ hai vì `newWindow=True` có thể tạo cửa sổ Chrome bình thường.

## 2.4. Bám khi kéo, snap, DPI

Đây là phần quyết định trải nghiệm.

**Không đi vòng qua FastAPI khi kéo cửa sổ.**

- JS dùng `ResizeObserver`, scroll capture, sự kiện đổi tab và `requestAnimationFrame` gửi rect `.bv-scr` qua WebView2 `postMessage`.
- Python lưu rect tương đối với WebView2.
- Trong `winchrome.py`, sau `DefSubclassProc(WM_WINDOWPOSCHANGED)`, lấy tọa độ bằng `ClientToScreen` của chính WebView2 rồi cập nhật cửa sổ Chrome.
- Khi chỉ di chuyển, dùng `SWP_NOSIZE`, không tạo lại region.
- Khi resize, tính nhanh từ hình học đã lưu, hiệu chỉnh khi JS gửi layout mới.
- Xử lý thêm `WM_SIZE`, `WM_DPICHANGED`, `WM_EXITSIZEMOVE`, `WM_SHOWWINDOW` và sau `WM_FIXSIZE`.

Bỏ debounce 150 ms hiện tại cho native.

Thiết lập Per-Monitor V2 trước khi tạo bất kỳ HWND nào. Quy đổi CSS px sang physical px theo tỷ lệ kích thước client WebView2 và viewport CSS thực tế, tính cả zoom. Không dùng DPR giả lập của hồ sơ Chromium.

WinForms UI thread quản lý Form và nhận thông báo layout. CDP chạy asyncio riêng. UIA chạy luồng phụ. Không chờ CDP hay UIA trong WndProc.

**Rủi ro lớn:** Quan hệ owner xuyên luồng tự liên kết input queue. Chrome treo có thể ảnh hưởng dytool. `SWP_ASYNCWINDOWPOS` cũng không bảo đảm bất đồng bộ khi đã chung queue. [Raymond Chen](https://devblogs.microsoft.com/oldnewthing/20130412-00/?p=4683) · [SetWindowPos](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowpos).

## 2.5. Focus, IME và phím tắt

- Click trang → Chrome tự nhận focus, EVKey/UniKey xử lý trực tiếp.
- Click ô URL → đưa dytool lên foreground theo thao tác người dùng, `WebView2.Focus()`, JS focus ô URL.
- Không gọi `SetFocus` liên tục, không `AttachThreadInput` thủ công.
- Không ẩn Chrome khi Form mất activation vì click Chrome cũng gây mất activation.
- `Ctrl+L/T/W/Tab`, `F11` cần xử lý riêng. JS dytool không nhận phím khi Chrome đang focus. Nếu bắt buộc đồng bộ, thử `WH_KEYBOARD_LL` trên luồng có message pump riêng, chỉ xử lý tổ hợp cần thiết khi đúng HWND foreground, chuyển việc bằng `PostMessage`.

## 2.6. Menu HTML

`z-index` không vượt qua HWND khác.

Menu hình chữ nhật dùng `CombineRgn(RGN_DIFF)`. Tọa độ phải tính từ góc **window**, không phải client.

Modal có backdrop mờ toàn trang thì tạm ẩn Chrome hoặc dùng cửa sổ overlay riêng. Khoét lỗ không tạo được hiệu ứng hòa trộn alpha với nội dung Chromium.

Menu Chrome, tooltip và popup có HWND riêng cũng không chịu region của cửa sổ chính.

## 2.7. Worker, popup và vòng đời

**Đây là thay đổi kiến trúc quan trọng nhất trong `ensure()`.**

Phiên đã chạy `headless=new` không có API CDP chuẩn chuyển thành headed tại chỗ. [Chrome Headless](https://developer.chrome.com/docs/automation-and-testing/headless).

Đề xuất:

- Hồ sơ cần mở native khởi động headed ngay từ đầu.
- Worker dùng target và cửa sổ riêng được ẩn, cùng browser context mặc định. Không gọi `bring_to_front()` trên trang worker.
- Phiên headless cũ đang đăng bài giữ nguyên đến khi xong, tạm dùng screencast.
- Quản lý tham chiếu theo `pid → session → tk → targetId/windowId/HWND`, giữ `_dy_hold`, `_release`, khóa hồ sơ.

Ẩn cửa sổ có thể gây background throttling. Phải đo worker thực tế.

| Tình huống | Xử lý |
|---|---|
| OAuth / popup | Theo dõi `targetCreated`, `openerId`, giữ popup native nếu cần |
| Xin quyền, download | Cho phép tạm hiện khung Chrome đầy đủ |
| Chọn file | Giữ dialog native và quan hệ owner của nó |
| Video fullscreen | Tạm bỏ region, ngừng bám, khôi phục khi thoát |
| Đổi tab | `SW_HIDE` cửa sổ cũ, hiện cửa sổ mới |
| Thu nhỏ | Owner tự ẩn owned window, kiểm tra lại khi restore |
| App chết | Watchdog độc lập theo dõi process dytool, dọn các cửa sổ do app tạo còn tồn tại |

Windows có quy tắc hủy owned window khi owner bị hủy. Vì vậy không gắn owner dytool cho cửa sổ worker, không dùng Job Object kill cả browser đang chia sẻ. [Window Features](https://learn.microsoft.com/en-us/windows/win32/winmsg/window-features#owned-windows).

# 3. Mã mẫu phần định vị và khoét menu

Python 3.12 x64. Đầu vào đều là pixel vật lý. Hàm giả định HWND đã được xác minh và gắn owner.

```python
import ctypes as c
from ctypes import wintypes as w

u = c.WinDLL("user32", use_last_error=True)
g = c.WinDLL("gdi32", use_last_error=True)

I, H = c.c_int, w.HANDLE

u.SetWindowPos.argtypes = [
    w.HWND, w.HWND, I, I, I, I, w.UINT
]
u.SetWindowPos.restype = w.BOOL

u.SetWindowRgn.argtypes = [w.HWND, H, w.BOOL]
u.SetWindowRgn.restype = I

g.CreateRectRgn.argtypes = [I, I, I, I]
g.CreateRectRgn.restype = H

g.CombineRgn.argtypes = [H, H, H, I]
g.CombineRgn.restype = I

g.DeleteObject.argtypes = [H]
g.DeleteObject.restype = w.BOOL

SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200
RGN_DIFF = 4

FLAGS = SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER


def rect_rgn(*rect):
    r = g.CreateRectRgn(*rect)
    if not r:
        raise RuntimeError("CreateRectRgn failed")
    return r


class NativePane:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.last = None

    def place(self, box, insets, holes=()):
        # box = x, y, width, height trên màn hình
        # holes = các rect left, top, right, bottom
        # tương đối với góc viewport đích
        x, y, width, height = box
        L, T, R, B = insets
        holes = tuple(map(tuple, holes))

        if width <= 0 or height <= 0:
            raise ValueError("Ẩn HWND khi khung rỗng")

        key = (width, height, tuple(insets), holes)
        move_only = key == self.last

        if not u.SetWindowPos(
            self.hwnd, None, x - L, y - T,
            width + L + R, height + T + B,
            FLAGS | (SWP_NOSIZE if move_only else 0)
        ):
            raise c.WinError(c.get_last_error())

        if move_only:
            return

        region = rect_rgn(L, T, L + width, T + height)
        try:
            for a, b, d, e in holes:
                hole = rect_rgn(L + a, T + b, L + d, T + e)
                try:
                    if not g.CombineRgn(
                        region, region, hole, RGN_DIFF
                    ):
                        raise RuntimeError("CombineRgn failed")
                finally:
                    g.DeleteObject(hole)

            if not u.SetWindowRgn(self.hwnd, region, True):
                raise RuntimeError("SetWindowRgn failed")

            region = None  # Windows đã nhận quyền sở hữu
            self.last = key
        finally:
            if region:
                g.DeleteObject(region)
```

Chú ý không `DeleteObject` region sau khi `SetWindowRgn` thành công. Khi Chrome tự thay đổi frame, DPI hoặc fullscreen, đặt lại `self.last = None`. [Microsoft SetWindowRgn](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowrgn).

# 4. Thứ tự làm và tiêu chí dừng

Tôi sẽ chuyển những thử nghiệm rủi ro nhất lên đợt đầu.

| Đợt | Công việc |
|---|---|
| 0 | Nhận diện HWND, đo viewport, thử headed worker ẩn |
| **1** | Ghim thật, kéo, resize, DPI, IME, menu, Chrome treo |
| 2 | Nhiều tab, CDP navigation, popup, chuyển focus |
| 3 | Worker dùng chung, passkey, đăng nhập, fullscreen |
| 4 | Đo tài nguyên, phục hồi crash, thử nhiều phiên bản nhân |
| 5 | Native mặc định, giữ fallback có điều kiện |

### Tiêu chí nghiệm thu đợt 1

Trên chính máy i3-10100F của bạn, giả sử màn 60 Hz:

| Phép thử | Ngưỡng đề xuất |
|---|---|
| Kéo cửa sổ liên tục 30 giây | Độ trễ bám P95 ≤ 1 frame, P99 ≤ 2 frame |
| Dừng kéo, snap, maximize | Sai lệch cuối ≤ 1 px |
| 100 lần minimize/restore | Không lộ cửa sổ, không tích lũy sai kích thước |
| DPI 100% và 125% | Không hở viền, không cắt nội dung |
| EVKey và UniKey, mỗi bộ 200 từ | Không mất dấu, không nhân đôi chữ |
| Mở đóng menu 100 lần | Không che menu, không click xuyên |
| Trang dytool bận | Độ trễ nhập liệu tăng ≤ 1 frame so với Chrome độc lập |
| Chrome UI treo 5 giây | Dytool vẫn điều khiển được hoặc phục hồi an toàn |

Dùng quay màn hình tốc độ cao để đo lệch hình thực tế. `QueryPerformanceCounter` đo thời gian gọi API chỉ phản ánh một phần.

**Dừng triển khai B nếu lỗi input queue gây treo dây chuyền hoặc không đạt độ bám sau tối ưu.** Khi đó ưu tiên thử WGC/D3D11 hoặc cửa sổ `--app` độc lập.

# 5. Phản biện trực tiếp kế hoạch của bạn

| Nhận định trong kế hoạch | Đánh giá |
|---|---|
| B giữ được nhân và hồ sơ | **CHẮC**, nếu SDK mở đúng cấu hình và user-data-dir |
| B giữ nguyên tuyệt đối dấu vân tay | **Chưa chắc**. Headed, viewport, screen metrics có thể thay đổi. So sánh hai chế độ trên trang kiểm thử nội bộ |
| A đúng y kỹ thuật Claude | **Sai**. WebView2 và Electron WebContentsView là hai cơ chế khác nhau |
| Nền tảng thấy một tài khoản, một máy | **Không thể bảo đảm** từ kiến trúc này |
| Khoét được mọi menu | **Đúng một phần**. Backdrop, blur, animation và popup HWND riêng còn hạn chế |
| Ẩn cửa sổ thì trang vẫn chạy bình thường | **Cần đo** throttling và tác vụ Playwright |
| Hộp xin quyền hiện ngay trên khung | **Chưa chứng minh**. Có thể bị cắt cùng toolbar |
| Để IME và DPI đến đợt 3 | **Nên đổi**, đưa lên đợt 1 |
| Xóa screencast ở đợt 5 | **Chưa nên**. Giữ fallback cho phiên headless đang hoạt động và lỗi tương thích nhân |

**Quyết định cuối cùng của tôi:** duyệt B sau feature flag. Không đổi framework, không viết lại giao diện, không đầu tư H.264 lúc này. Với phần cứng của bạn, ưu tiên loại bỏ hoàn toàn đường truyền hình ảnh và nhập liệu trung gian. Hai vấn đề quyết định thành công sẽ là đồng bộ cửa sổ Win32 và vòng đời hồ sơ dùng chung với worker.