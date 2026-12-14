# Trình duyệt native trong khung bên phải — kế hoạch

Người dùng 2026-12-14: "sao trình duyệt bỗng dưng lag", "tôi cần làm native", "chạy trực tiếp chứ chụp ảnh gì cho chậm",
"làm native giống kiểu Claude này". Trạng thái: **chờ duyệt**, chưa viết mã.

## Hiện tại chậm vì sao

Trình duyệt chạy ẩn, dytool chụp ảnh trang liên tục rồi vẽ lại trong khung. Đo: máy rảnh trễ 0,07 giây, máy bận trễ hơn
1 giây. Đã vá tạm (không để ảnh cũ xếp hàng): còn 0,03 giây và 0,1 giây. Vẫn là ảnh chụp: tốn CPU, không có tiếng
chuẩn, chữ hơi mờ.

## Claude làm thế nào

App Claude chạy trên Electron: khung trình duyệt là 1 **lớp trang web thật** đặt trong cửa sổ, Windows vẽ thẳng. dytool
có 2 cách để được như vậy:

| | A. WebView2 thứ hai trong cửa sổ | B. Ghim trình duyệt no1tdBrowser thật vào khung |
|---|---|---|
| Giống Claude | Đúng y kỹ thuật | Nhìn và dùng giống hệt, kỹ thuật khác |
| Độ mượt | Native | Native |
| Dấu vân tay, proxy theo hồ sơ | **Không có** dấu vân tay (nhân Edge) | Giữ nguyên |
| Đăng nhập Facebook, TikTok, Douyin của hồ sơ | **Không dùng chung**, phải đăng nhập lại ở nhân khác | Dùng chung |
| Nền tảng thấy gì | 1 tài khoản, 2 máy khác nhau (dễ bị nghi) | 1 tài khoản, 1 máy |

Không ép WebView2 chạy bằng nhân no1tdBrowser được: nó chỉ nhận bộ WebView2 của Microsoft.

**Đề xuất: B**, và giấu hết viền, tab, thanh địa chỉ của trình duyệt để chỉ còn nội dung trang. Tab và thanh địa chỉ là của
dytool, như Claude.

## Đã thử được (2026-12-14, nhân no1tdBrowser, Windows 10)

- Cửa sổ trình duyệt thật nằm trên 1 cửa sổ khác, đúng vị trí và cỡ đặt trước.
- Khoét được 1 vùng bất kỳ trong cửa sổ đó, phần bên dưới hiện ra. Dùng cho 2 việc: giấu thanh tab / địa chỉ của nhân, và
  chừa chỗ cho menu, hộp thoại của dytool đè lên trang.

Chưa thử: kéo / phóng to cửa sổ dytool xem có bám sát không, gõ tiếng Việt, màn hình phóng 125 %.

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
| 1 | Ghim cửa sổ: bám vị trí, cỡ, ẩn / hiện, giấu thanh của nhân. Sau 1 công tắc ở Gỡ lỗi | Lướt 1 trang, xem video, kéo và phóng to cửa sổ dytool trong app thật không lệch, không nháy |
| 2 | Tab, thanh địa chỉ, lùi / tới, link mở tab mới, nhiều hồ sơ cùng lúc | Mọi thao tác của khung hiện nay làm được |
| 3 | Menu và hộp thoại đè lên trang; gõ tiếng Việt; phím tắt; màn hình phóng to; nằm cạnh trình edit | Không menu nào bị trang che |
| 4 | Đăng nhập, captcha, dùng chung hồ sơ với việc tự động | Đăng nhập thử do người dùng tự làm |
| 5 | Bật mặc định, **xoá cách chụp ảnh cũ** | Không còn mã cũ |

Hỏng ở đợt 1 (bám không sát, nháy) thì dừng lại báo, không làm tiếp.

## Điều sẽ khác

- Chỉ có trong app dytool trên Windows. Mở dytool bằng trình duyệt thường thì hồ sơ mở ra cửa sổ riêng.
- Lúc kéo cửa sổ dytool thật nhanh, trang có thể đuổi theo chậm vài phần trăm giây.
- Hộp xin quyền, tải file của nhân hiện ngay trên khung như trình duyệt thường.

## Cần quyết

1. Làm theo cách B (giữ hồ sơ, dấu vân tay, đăng nhập)? Đề xuất: có.
2. Xoá hẳn cách chụp ảnh ở đợt 5? Đề xuất: có.
