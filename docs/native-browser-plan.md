# Trình duyệt native trong khung bên phải — kế hoạch

Người dùng 2026-12-14: "sao trình duyệt bỗng dưng lag", "tôi cần làm native", "chạy trực tiếp chứ chụp ảnh gì cho chậm",
"làm native giống kiểu Claude này". Trạng thái: **đợt 1 xong 2026-12-15** (bật ở Cài đặt › Gỡ lỗi), **đợt 2, 3, 4, 5 xong 2026-12-15** — mặc định bật.

## Hiện tại chậm vì sao

Trình duyệt chạy ẩn, dytool chụp ảnh trang liên tục rồi vẽ lại trong khung. Đo: máy rảnh trễ 0,07 giây, máy bận trễ hơn
1 giây. Đã vá tạm (không để ảnh cũ xếp hàng): còn 0,03 giây và 0,1 giây. Vẫn là ảnh chụp: tốn CPU, không có tiếng
chuẩn, chữ hơi mờ.

## Claude làm thế nào

App Claude chạy trên Electron: khung trình duyệt là 1 **lớp trang web thật** đặt trong cửa sổ, Windows vẽ thẳng. dytool
có 2 cách để được như vậy:

| | A. WebView2 thứ hai trong cửa sổ | B. Ghim trình duyệt no1tdBrowser thật vào khung |
|---|---|---|
| Giống Claude | Gần nhất về kỹ thuật (Claude dùng Electron) | Nhìn và dùng giống hệt, kỹ thuật khác |
| Độ mượt | Native | Native |
| Dấu vân tay, proxy theo hồ sơ | **Không có** dấu vân tay (nhân Edge) | Giữ nguyên |
| Đăng nhập Facebook, TikTok, Douyin của hồ sơ | **Không dùng chung**, phải đăng nhập lại ở nhân khác | Dùng chung |
| Nền tảng thấy gì | 1 tài khoản, 2 máy khác nhau (dễ bị nghi) | Vẫn hồ sơ và nhân đang dùng |

Không ép WebView2 chạy bằng nhân no1tdBrowser được: nó chỉ nhận bộ WebView2 của Microsoft.

**Đề xuất: B**, và giấu hết viền, tab, thanh địa chỉ của trình duyệt để chỉ còn nội dung trang. Tab và thanh địa chỉ là của
dytool, như Claude.

## Đã thử được (2026-12-14, nhân no1tdBrowser, Windows 10)

- Cửa sổ trình duyệt thật nằm trên 1 cửa sổ khác, đúng vị trí và cỡ đặt trước.
- Khoét được 1 vùng bất kỳ trong cửa sổ đó, phần bên dưới hiện ra. Dùng cho 2 việc: giấu thanh tab / địa chỉ của nhân, và
  chừa chỗ cho menu, hộp thoại của dytool đè lên trang.

## Codex (gpt-6.3-astra) góp ý và kết quả kiểm lại

Nguyên văn: `docs/native-browser-codex.md`. Codex tự chấm 12 hướng và cũng chọn B. Các điểm nó nêu, đã thử trên máy này
(hồ sơ tạm, nhân no1tdBrowser, cửa sổ chủ là cửa sổ thử chứ chưa phải dytool thật):

| Codex nói | Thử ra |
|---|---|
| Trình duyệt treo có thể kéo dytool treo theo | **Đúng.** Lệnh dời cửa sổ đứng 4 giây dù gọi kiểu bất đồng bộ. Dời bằng luồng riêng: kéo dytool vẫn dưới 1 ms. **Còn lại:** thu nhỏ dytool lúc trình duyệt treo vẫn chờ 5 giây |
| Mở kiểu `--app` giảm phần phải giấu | **Không đáng kể**: vẫn còn 87 px phía trên |
| Trang ẩn có thể bị chạy chậm | **Không**: ẩn hẳn vẫn 60 khung / giây, hẹn giờ đều |
| Tab thứ hai cùng hồ sơ = cửa sổ riêng | **Được**: mở thêm ra đúng 1 cửa sổ mới |
| Dời theo khi kéo phải dưới 1 khung hình | Lệnh mất 1 ms, sai lệch cuối 0 px. Chưa đo bằng mắt trên dytool thật |

Đổi so với bản đầu:

- Gõ tiếng Việt, màn hình phóng 125 %, menu đè, trình duyệt treo: **đưa lên đợt 1**.
- Hồ sơ đang chạy ẩn để đăng bài **không chuyển thành cửa sổ thật giữa chừng được**: chờ đăng xong hoặc tạm xem bằng cách cũ.
- Hộp thoại có nền mờ cả trang: tạm ẩn trình duyệt, không khoét lỗ.
- Hộp xin quyền có thể bị cắt cùng thanh của nhân: phải thử, lúc đó hiện đủ khung.
- Cách chụp ảnh cũ giữ làm dự phòng, chưa xoá ở đợt 5.
- Headed có thể làm vài số đo màn hình của dấu vân tay khác lúc chạy ẩn: so 2 chế độ trước khi bật mặc định.

Chưa thử: gõ tiếng Việt, phóng 125 %, menu HTML thật của dytool, thu nhỏ khi trình duyệt treo mà không chờ.

## Cách chạy

1. Mở tab trình duyệt: hồ sơ mở bằng cửa sổ thật ở ngoài màn hình, gắn cửa sổ dytool làm chủ, rồi đưa vào đúng khung.
2. Trang báo vị trí khung mỗi khi đổi (kéo vạch, mở rộng, đổi tab, cuộn); dytool dời cửa sổ theo. Thu nhỏ, chuyển trang, đổi
   tab, ẩn khung thì ẩn cửa sổ, trang vẫn chạy.
3. Thanh địa chỉ, ← → ↻, tên tab: vẫn của dytool, điều khiển qua cổng CDP sẵn có. Link mở tab mới thành tab mới của dytool.
4. Menu, ô chi tiết, hộp thoại của dytool đè lên khung: khoét đúng chỗ đó.
5. Đăng nhập, captcha Douyin, đăng bài: dùng chung hồ sơ như đang có. Đăng bài tự động vẫn chạy ẩn.

## Các đợt

| Đợt | Nội dung | Xong khi |
|---|---|---|
| 1 | Ghim cửa sổ bằng luồng riêng: bám vị trí, cỡ, ẩn / hiện, giấu thanh của nhân, gõ tiếng Việt, phóng 125 %, 1 menu đè, trình duyệt treo. Sau 1 công tắc ở Gỡ lỗi | Lướt 1 trang, xem video, kéo và phóng to cửa sổ dytool trong app thật không lệch, không nháy; gõ Unikey không mất dấu; trình duyệt treo mà dytool vẫn dùng được |
| 2 | Tab, thanh địa chỉ, lùi / tới, link mở tab mới, nhiều hồ sơ cùng lúc | Mọi thao tác của khung hiện nay làm được |
| 3 | Mọi menu và hộp thoại đè lên trang; phím tắt; nằm cạnh trình edit | Không menu nào bị trang che |
| 4 | Đăng nhập, captcha, popup, hộp xin quyền, video toàn màn hình, dùng chung hồ sơ với việc tự động | Đăng nhập thử do người dùng tự làm |
| 5 | So dấu vân tay 2 chế độ, bật mặc định, giữ cách cũ làm dự phòng | Dùng ổn 1–2 tuần rồi mới bàn chuyện xoá cách cũ |

Hỏng ở đợt 1 (bám không sát, nháy) thì dừng lại báo, không làm tiếp.

## Kết quả đợt 1 (2026-12-15, app desktop thật, hồ sơ thử, Windows 10, 1920×1080)

Mã: `dytool/native_pane.py` (Win32, mỗi cửa sổ 1 luồng), `browser_view.pin`, base.html `natSync` / `holesOf`.

| Phép thử | Kết quả |
|---|---|
| Kéo cửa sổ 200 bước | trễ giữa 0,2 ms, p95 0,3 ms, sai lệch cuối 0 px |
| Phóng to, thu về, đổi cỡ, mở rộng khung, kéo vạch | 4 góc trang khớp ô khung từng điểm ảnh |
| Phóng giao diện 125 % (cờ của WebView2, không đổi cài đặt Windows) | khớp từng điểm ảnh |
| Gõ Telex bằng bộ gõ đang chạy trên máy | `tieengs vieetj ddax guwir` -> "tiếng việt đã gửi" |
| Trình duyệt treo | dytool thu nhỏ 0,14 s, mở lại 0,14 s (trước 5 s), hết treo tự ghim lại |
| Menu ⋯, hộp Tìm đè lên trang | thấy đủ; bấm vào trang thì menu đóng |
| Tab mới, cửa sổ phụ, 2 tab cùng hồ sơ, cạnh trình edit, xuống khay rồi mở lại | đúng |
| CPU khi trang chuyển động liên tục (% của 1 nhân) | cách cũ 98 + 80 + 30, trực tiếp ~0–15 + 11 + 2 |

Đo lag còn lộ ra 1 lỗi riêng của nhánh này: `place()` (dytool Edit trong dytool) tự gọi lại ~1.400 lần / giây khi khung mở, ngốn
~90 % 1 nhân -> đã sửa (xem chú thích trong base.html).

Chưa thử: màn hình Windows phóng 125 % thật, 2 màn hình, trang Facebook / TikTok / Douyin thật, video toàn màn hình (nút toàn màn
hình của trang hiện chỉ đầy khung, không đầy màn hình).

## Đợt 2 (2026-12-15): tab và phím tắt

- Các tab cùng hồ sơ nằm chung 1 cửa sổ của nhân (`browser_view._wins`, `Pane.wants`), như trình duyệt thường. Tab của khung = 1 trang
  CDP (`_taken`); được xem thì `Target.activateTarget` rồi mới hiện cửa sổ.
- Nhân tự mở trang mới (`on_new`): cùng cửa sổ -> tab mới của khung (`?target=`), mở nền nếu trang cũ vẫn đang hiện; cửa sổ phụ (đăng
  nhập Google…) -> xem trong tab đó, đóng thì về trang cũ. Trang không rõ ai mở mà hồ sơ đang có việc tự động / đăng nhập -> bỏ qua.
- Trang tự đóng -> tab của khung đóng; đóng tab của khung -> trang đóng hẳn.
- Phím khi con trỏ ở trong trang: `RegisterHotKey` chỉ trong lúc cửa sổ ghim ở trước (không dùng hook bàn phím). Ctrl+T / N, Ctrl+W / F4,
  Ctrl+L / Alt+D / F6, Ctrl+Tab, Ctrl+Shift+Tab, Ctrl+1…9, F11 = mở rộng khung, Alt+F4 = của dytool. Con trỏ ở thanh địa chỉ: cùng bộ phím,
  Esc = về trang. Ctrl+K / Ctrl+E để cho trang (Google Docs dùng).
- Ctrl+T: nhân giành lại con trỏ sau vài chục ms -> `keep_focus_host` giữ con trỏ ở dytool 0,8 s.
- Nhân mở kèm `--disable-backgrounding-occluded-windows`: ghim không được mà chiếu ảnh từ cửa sổ ngoài màn hình thì trước đây trắng.
- Đã thử bằng chuột / phím thật trên trang thử + Wikipedia, YouTube, Google (không đăng nhập). CHƯA thử Facebook / TikTok / Douyin.
- Giữ tối đa 24 tab trình duyệt (tab video / cài đặt vẫn 8).

## Đợt 3 (2026-12-15): mọi thứ đè lên trang

- `holesOf` lấy khối nổi ngoài cùng CHỨA điểm đang soi (trước: lấy khối cha, ô chi tiết trong thanh trạng thái làm khoét sai chỗ), cộng
  thêm thông báo nổi và nhãn menu (không nhận chuột nên `elementFromPoint` không thấy). Nền mờ phủ cả trang -> ẩn trang.
- Đo bằng vùng cửa sổ thật (`GetWindowRgn`) từng điểm: thông báo, menu ⋯, menu +, Việc mới, 4 ô chi tiết, hộp Tìm, hộp hỏi lại, hộp
  trang Giọng nói; khung thường và mở rộng: không chỗ nào bị che, không khoét thừa.
- Vạch kéo đổi độ rộng nằm hẳn bên trái mép khung (trước bị trang che nửa phải). Thêm Ctrl+Shift+N = tab mới; ở thanh địa chỉ: F5 /
  Ctrl+R, Alt+← / →. Ctrl+F: thanh tìm của nhân hiện đủ trong khung.

## Đợt 4 (2026-12-15): tài khoản, hộp của nhân, việc tự động

- **Việc tự động cùng hồ sơ đang xem** (`browsers._side_page`): trang mở ở cửa sổ riêng trong suốt, không vùng bấm, nằm dưới cùng, không ở thanh tác
  vụ (`native_pane.hide_side`). Đo: 0,7 giây, con trỏ không bị giành, chữ người dùng đang gõ không lọt sang, trang vẫn chạy 60 khung / giây, đưa file được.
  Tiến trình con (Cập nhật tên & ảnh) biết qua biến môi trường `DYTOOL_SIDE`.
- Playwright chỉ tắt tiếng và tự bấm Huỷ hộp của trang dytool mở, không đụng trang người dùng.
- Đăng nhập: `browsers.login_page` lấy đúng tab người dùng đang thấy. Thử với trang đăng nhập Facebook thật bằng tài khoản tạm (không
  đăng nhập): hiện trong khung, đóng khung thì phiên vẫn chờ, mở lại được.
- Captcha Douyin: app đang ở khay mà tab Douyin ghim trong đó -> đưa app lên; tab dò tìm ở cửa sổ ngoài màn hình thì đóng, khung tự mở tab
  Douyin cho người dùng.
- Hộp xin quyền, alert / confirm, tải file: hiện đủ trên khung. Toàn màn hình: đầy 1920×1080, Esc về đúng khung.

Chưa thử: đăng nhập xong thật, captcha Douyin thật, đăng bài thật lúc đang xem cùng hồ sơ, micro (máy này không có).

## Đợt 5 (2026-12-15): trang web thấy gì, bật mặc định

Cùng 1 hồ sơ, đọc 71 mục (máy giả lập, card đồ hoạ, canvas, âm thanh, phông chữ, quyền, màn hình, codec, tên biến trong trang…) ở 5 cách
chạy: khung cũ chiếu ảnh, việc tự động ẩn, khung mới, việc tự động ở cửa sổ riêng, cửa sổ riêng bình thường. 69 mục giống hệt nhau, 2 mục
còn lại là vị trí và cỡ cửa sổ. Trước khi sửa lệch thêm:

- Trang tải lúc cửa sổ chưa hiện đọc được cỡ cửa sổ 0×0 -> `serve.start` / `login_page` chờ cửa sổ vào khung rồi mới tải.
- Cửa sổ việc tự động ở -7000 -> đưa về (60, 40), trong suốt.
- Tên biến của phần passkey lộ trong trang (cách cũ cũng có) -> cửa sổ thật dùng hộp passkey sẵn có của nhân, không chèn gì, không
  `Runtime.enable`.

Mặc định bật (`debugmode.native_browser`), tắt ở Cài đặt › Gỡ lỗi = cách chiếu ảnh cũ. Cách cũ giữ ít nhất 1–2 tuần dùng ổn.

## Sau đợt 5 (2026-12-15): hộp của nhân vẽ theo dytool

Xin quyền, alert / confirm / prompt / rời trang, tìm trong trang, tải xuống: hộp của dytool, hộp gốc không hiện ra khung hình nào (chụp liên
tục ~26 hình / 0,9 s). Cách làm ở đầu `native_ui.py` và `page_find.py`. Bản đầu đè hộp dytool lên thanh tìm gốc đang mở -> người dùng không
chịu -> dytool tự tìm. Khi tìm đang mở, trang web đọc được `CSS.highlights` có 2 mục; đóng tìm là hết.

## Điều sẽ khác

- Chỉ có trong app dytool trên Windows. Mở dytool bằng trình duyệt thường thì hồ sơ mở ra cửa sổ riêng.
- Lúc kéo cửa sổ dytool thật nhanh, trang có thể đuổi theo chậm vài phần trăm giây.
- Hộp xin quyền, tải file của nhân hiện ngay trên khung như trình duyệt thường.

## Cần quyết

1. Làm theo cách B (giữ hồ sơ, dấu vân tay, đăng nhập)? Đề xuất: có.
2. Giữ cách chụp ảnh làm dự phòng? Đề xuất: có (đổi theo góp ý của Codex).
