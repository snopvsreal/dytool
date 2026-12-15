# Khu Create mới — phương án (Claude + Codex, 2026-12-15, CHỜ NGƯỜI DÙNG DUYỆT)

Hình phác: `docs/mockups/create-v2.html` (3 màn: trang đầu, dự án theo mô tả, lô bài toán).

## Ý chính
- Menu Create còn **Tạo video · Thư viện**. Bỏ Tổng quan, Ý tưởng, Dạng bài, Cài đặt video thành trang riêng.
- **1 ô bắt đầu** nhận chủ đề / đề toán / file HTML; hiện loại đã nhận để sửa trước khi chạy; nút chính đổi chữ theo loại; mẫu có ảnh thật; dự án gần đây.
- **1 dự án = 1 cuộc trò chuyện**: chat | kịch bản (toán: bảng bài / bước giải) | video luôn ở cạnh. Gộp 4 chỗ gọi AI. Chọn cảnh -> ô gõ gắn nhãn cảnh, video nhảy tới cảnh, và ngược lại. Vẫn sửa tay được, không bắt buộc chat.
- **Xem ngay bản HTML có giọng**, chỉ xuất MP4 khi Lưu / Edit / gửi kênh. MP4 phải đúng phiên bản đã xem (chốt HTML + tiếng + mốc giờ).
- **Bộ nhận diện** (màu, giọng, tên in mờ, câu kết) thay Cài đặt video chung; dự án lưu bản cấu hình đã dùng.
- Cột: 1440 = 64 | 360 | 656 | 360; 1280 = 64 | 304 | 592 | 320, chat thu được.

## Bàn với Codex
- Codex muốn chat là ngăn kéo -> đổi ý, đồng ý cột chính nếu có nút và ô sửa tay.
- Claude muốn Video / Kịch bản / Dữ kiện là tab -> Codex bác: sửa cảnh phải thấy hình -> video có cột riêng.
- Codex: chỉ ghi dấu đã kiểm ở chỗ Python thật sự kiểm (giải toán hoạt họa: từng bước; dạng khác: đáp án).

## Thứ tự
1. Gộp duyệt + sửa + xem vào màn dự án, trang đầu, menu 2 mục.
2. Phát HTML có giọng, tua theo cảnh, xuất MP4 khi cần.
3. Toán đơn / lô, file HTML, mẫu số liệu, bộ nhận diện.
4. Gửi vào Chờ duyệt của kênh — CẦN người dùng đồng ý (trước đây muốn video tự tạo tách khỏi reup).

## Kết quả đợt 1 (2026-12-15)

Xong trên nhánh `hub-shell`: trang đầu, menu 2 mục, Thư viện dạng lưới, màn dự án 3 cột, các bản video. Thử thật bằng Codex CLI
trên GTX 1050 Ti: nghĩ 3 ý tưởng 20 giây, soạn kịch bản 42 giây, dựng lần đầu 14,5 phút (27 giây video; Codex soát mã chạy song
song lúc đầu), nhắn sửa hình 1 cảnh 6 phút và chỉ phần vẽ của cảnh đó đổi. Dựng lại khi không đổi gì vẫn mất 6 phút 20 giây:
đợt 2 (xem HTML ngay, xuất MP4 khi cần) là chỗ để bớt chờ.

## Kết quả đợt 2 (2026-12-15)

Dựng = bản xem HTML có giọng (`<hyperframes-player>` của HyperFrames, chạy cách ly), MP4 chỉ xuất khi bấm Lưu video / Mở trong
Edit, từ đúng bộ file của bản đang xem (so khung MP4 với bản xem ở 1 s, 6 s, 14 s: khớp). Bàn với Codex: xuất xong chỉ báo + nút sáng
lên (không tự bật hộp thoại), không xuất ngầm, AI xem lại khung hình chỉ ở lần dựng đầu. Codex soát mã 1 lượt, 8 chỗ đã sửa.
Đo trên GTX 1050 Ti: đổi lời 1 cảnh -> xem được sau 56 giây (đợt 1: 6 phút 20); xuất MP4 video 27 s ~6 phút, phần lớn là bước
"Checking effects" của HyperFrames.

## Kết quả đợt 3 (2026-12-15)

Bàn với Codex: làm A → B → C, để **mẫu số liệu** (Python dựng hẳn, không AI viết số; dán 2 cột Tên | Giá trị) và **file HTML** (chỉ
nhận composition HyperFrames tự chứa, cách ly cả lúc xuất) sang đợt sau.
- A. Lô bài toán: 1 dự án cha, bảng các bài, bấm dòng xem video; Đổi đề giữ đề cũ (dùng lại được), Dựng lại cùng đề, Bỏ bài, Thêm bài,
  Lưu N video đã xong vào 1 thư mục. Thư viện chỉ hiện lô.
- B. Ô bắt đầu nhận ra đề toán bằng bộ giải Python -> chip "Bài toán · …", nút Dựng lời giải; bấm Theo mô tả để đổi lại.
- C. Bộ nhận diện thay Cài đặt video chung; dự án giữ bản sao bộ lúc tạo; đổi bộ = áp + dựng lại; màu nhấn cho cả 3 kiểu dựng.
Codex soát mã 1 lượt, 9 chỗ đã sửa (thao tác lô từ 2 cửa sổ, đua luồng khi đổi bộ, app tắt giữa lúc thêm bài, lưu đè file…).

## Kết quả đợt 3 D — mẫu số liệu (2026-12-15)

Codex phản biện thiết kế (8 ý) rồi soát mã (10 lỗi, đã sửa hết). Biểu đồ cột ngang và Xếp hạng: dán bảng -> xem bảng đã đọc -> Dựng
video; Python viết lời và vẽ hình, không AI. Sửa số ở tab Số liệu của màn dự án rồi Dựng bản mới. Còn hoãn: file HTML (E).

## Kết quả đợt 4 — gửi vào Chờ duyệt của kênh (2026-12-15)

Người dùng bảo "Làm đợt 4" (= đồng ý đưa video Create sang kênh reup). Codex góp 8 ý cho phương án và soát mã (7 ý, sửa 6 — ý lật
cover không xảy ra vì hộp sửa cover không có nút lật). Nút "Gửi vào kênh…" ở màn video / màn lô -> chỉ vào Chờ duyệt, người dùng
vẫn duyệt trước khi đăng. Chống trùng theo nội dung file, dòng chỉ xuất hiện khi đủ file + cover, xuất MP4 rồi tự gửi đúng bản.
