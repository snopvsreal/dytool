# dytool = app tổng hợp về multimedia

Duyệt 2026-12-14 ("Rồi làm thôi"). **Đợt 1 đã viết xong**; đợt 2–5 chưa làm.

Khác bản đề xuất: mở app không chờ và không nạp giọng nói (người dùng yêu cầu lúc duyệt); lồng tiếng không cần kênh làm sớm ở đợt 1;
**bỏ khu làm việc; mở app vào màn trang chủ riêng, mỗi app 1 menu riêng** (bản 1 menu cố định đã thử rồi bỏ) (người dùng xem bản có khu rồi chê phân mảnh — phần 2 dưới đây là đề xuất cũ);
máy mới không hỏi "bạn dùng để làm gì" — Reup bật sẵn nhưng chưa có kênh thì không nhắc gì về Douyin.

Lời người dùng: "Tôi muốn dytool thành 1 app tổng hợp tất cả về multimedia chứ không còn chỉ là app reup. reup chỉ là 1 tính năng thôi."

Một câu: **mở dytool ra là nơi làm được mọi việc với video, âm thanh, ảnh. Reup là một trong các khu, ai không dùng thì không thấy nó.**

## 1. Đang vướng gì

Bộ máy xử lý video, tiếng đã có gần đủ. Phần còn "là app reup" nằm ở vỏ ngoài:

| Chỗ | Hiện nay |
|---|---|
| Mở app | Vào thẳng Hôm nay của Reup (`/`); khu mặc định là `reup` |
| Khởi động | Lần nào cũng bật máy tải Douyin và kiểm tra đăng nhập Douyin |
| Hướng dẫn › Bắt đầu | 7 bước bắt buộc, gồm đăng nhập Douyin, thêm Facebook / TikTok, thêm nguồn, bật kênh |
| Cần bạn xử lý | Chưa đăng nhập Douyin thì bị tính là việc phải làm, kể cả người không reup |
| Lồng tiếng 1 file | Bắt chọn một kênh để lấy cài đặt; chưa có kênh thì không dùng được |
| Công cụ bị khoá trong luồng reup | Phóng to bằng AI, xoá chữ, tách giọng và nhạc, dịch chữ trên màn hình: không chạy riêng cho 1 file được |
| Kết quả | Nằm 5 nơi: video kênh, video Create, lịch sử giọng, việc của Giọng nói, dự án Edit. Riêng việc của Giọng nói (video lồng tiếng, phụ đề, file ghép) **bị dọn sau 1 ngày** |
| Giới thiệu | README, trình cài, thông tin file .exe, GitHub đều ghi "Douyin → edit → lồng tiếng → Facebook" |

## 2. Cấu trúc mới

Giữ cách đổi khu bằng biểu tượng dytool. Thêm khu gốc **dytool** (Trang chủ), là nơi app mở ra.

```
DYTOOL (khu gốc)              REUP             CREATE           EDIT
  Trang chủ                     Hôm nay          Tổng quan        cửa sổ riêng
  Thư viện                      Lịch đăng        Ý tưởng          như hiện nay
  ── Công cụ                    Video            Tạo video
  Video                         ── Kênh          Thư viện
  Âm thanh                                       Dạng bài…
  Ảnh
  Giọng nói
  ── Khu làm việc
  Edit ↗ · Create · Reup

Chung mọi khu: Tài khoản · Trình duyệt · Chạy tự động · Cài đặt · Hướng dẫn
```

- **Reup, Create, Edit giữ nguyên bên trong.** Chỉ chuyển Hôm nay từ `/` sang `/reup`; link cũ `/?v=…` tự chuyển sang đúng chỗ.
- Nhóm Kênh trên menu chỉ hiện ở Reup và Create.
- Giọng nói chuyển từ nhóm Hệ thống lên Công cụ, vẫn là 1 mục riêng.
- Cài đặt có mục **Khu đang dùng**: tắt Reup thì không bật máy tải Douyin, không nhắc đăng nhập Douyin, Hướng dẫn bỏ các bước của nó.

### Trang chủ

Trả lời một câu: "bạn có gì trong tay?"

1. Ô lớn: **thả file hoặc dán link**. dytool nhận ra loại file rồi đưa ra đúng những việc làm được với nó:
   - video: làm phụ đề, lồng tiếng, xoá chữ, phóng to, cắt / nén, tách tiếng, mở trong Edit
   - âm thanh: tách giọng và nhạc, giọng → chữ, đổi giọng, giảm ồn, chuẩn độ to
   - ảnh: tách nền, phóng to, xoá vật thể, đổi cỡ
   - link: tải video hoặc tải riêng tiếng
2. Đang làm (chỉ hiện khi có việc).
3. Gần đây: kết quả mới nhất của mọi khu.
4. Một dòng cho mỗi khu đang có việc chờ, vd "Reup: 5 video chờ duyệt".

### Thư viện

Mọi kết quả của mọi công cụ ở 1 chỗ, lọc Video / Âm thanh / Ảnh / Văn bản. Mỗi mục: xem, lưu về máy, mở trong Edit, **làm tiếp** (đưa kết quả sang
công cụ khác), **gửi vào kênh** (cơ chế gửi của dytool Edit đã có). Không tự xoá sau 1 ngày; dung lượng xem và dọn ở Cài đặt › Dung lượng.

## 3. Công cụ

| Công cụ | Nền | Phải làm |
|---|---|---|
| Tải từ link | yt-dlp đã có (đang dùng để lấy giọng mẫu, lồng tiếng link) | giao diện, chọn độ nét |
| Làm phụ đề + dịch | Whisper, AI dịch, vẽ phụ đề đã có | chạy riêng; xuất .srt hoặc in vào video |
| Lồng tiếng | đã có | bỏ bắt buộc chọn kênh, cho chọn giọng trực tiếp |
| Xoá chữ / logo | STTN đã có, hiện chỉ tự nhận **chữ Trung** | chữ mọi ngôn ngữ, tự khoanh vùng |
| Phóng to, làm nét | Real-ESRGAN đã có | chạy riêng cho video và ảnh |
| Tách giọng / nhạc | Demucs đã có | chạy riêng, xuất 2 file |
| Giảm ồn, chuẩn độ to, đổi định dạng âm thanh | FFmpeg đã có | giao diện |
| Cắt, nén, đổi khung 9:16 ↔ 16:9, đổi định dạng video | FFmpeg đã có | viết mới, nhỏ |
| Giọng → chữ, đổi giọng, đọc văn bản, sách nói | đã có ở Giọng nói | chỉ thêm lối vào |
| Tách nền ảnh | chưa có. Ứng viên: `danielgatis/rembg` (26 nghìn sao, MIT, còn cập nhật) | thêm mới; xét giấy phép từng model |
| Xoá vật thể trong ảnh | chưa có, STTN làm cho video | tìm trên GitHub trước khi làm |

**Không làm trên máy lúc này:** tạo ảnh / video bằng AI. Card GTX 1050 Ti 4 GB quá yếu cho việc này. Muốn có thì phải dùng dịch vụ trả phí bên ngoài, trái với hướng "chạy trên máy, không cần API key".

## 4. Nền chung phải có trước

Không có lớp này thì mỗi công cụ lại tự chế một kiểu lưu, một kiểu tiến độ.

- `toolbox/`: mỗi công cụ khai báo 1 lần (tên, nhận loại file nào, tuỳ chọn, hàm chạy, ra file gì). Trang chủ, trang công cụ, hộp Tìm, nút Làm tiếp đều đọc từ đó.
- `data/library/` + bảng `assets`: riêng, **không** dùng bảng `videos` vì bảng đó bắt buộc có kênh.
- Chạy qua hàng việc và bảng tiến trình hiện có (1 việc nặng / lần, Dừng được), khoá card bằng `gpu.hold`.
- Không import từ worker, kênh, Douyin. Reup gọi công cụ, không có chiều ngược lại.

## 5. Thứ tự làm

| Đợt | Việc | Xong thì thấy gì |
|---|---|---|
| **1. Đổi vỏ** | Khu gốc + Trang chủ (bản đầu: lối vào, gần đây, việc chờ từng khu), Hôm nay sang `/reup`, bật / tắt khu, khởi động và Hướng dẫn theo khu đang dùng, đổi lời giới thiệu | Mở app không còn là app reup |
| **2. Nền + 4 công cụ sẵn máy** | `toolbox`, Thư viện, ô thả file. Tải từ link · Phụ đề · Tách giọng / nhạc · Phóng to. Lồng tiếng không cần kênh | Thả 1 file, ra kết quả, làm tiếp được |
| **3. Đủ bộ video + âm thanh** | Xoá chữ / logo tự khoanh vùng, cắt / nén / đổi khung, giảm ồn, chuẩn độ to, đổi định dạng | Thay được các trang web làm lẻ từng việc |
| **4. Ảnh** | Tách nền, phóng to ảnh, xoá vật thể, đổi cỡ | Đủ video, âm thanh, ảnh |
| **5. Nối lại** | Gom kết quả Create, Giọng nói, Edit vào Thư viện; gửi vào kênh; chuỗi nhiều bước lưu lại dùng sau | Các khu dùng chung một kho |

Mỗi đợt dùng được ngay, có app mẫu để xem trước khi sang đợt sau.

Không đụng tới ở cả 5 đợt: cách đăng bài, chống đăng trùng, dữ liệu kênh và video hiện có.

## 6. Mặc định đang chọn (đổi được)

- Reup và Create bật sẵn trên mọi máy, ẩn ở Cài đặt › Chung › Chức năng.
- App luôn mở ở Trang chủ, không nhớ khu lần trước.
- Giữ tên dytool.
