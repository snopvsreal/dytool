# Nghiên cứu: mẫu video quảng cáo quần áo / thời trang cho dytool Create

Ngày 2026-12-15. Bản nháp, CHƯA làm gì trong code — chờ người dùng chọn.

## 1. Kiểu video thời trang đang chạy tốt (TikTok / Reels)

Nguồn chủ yếu là blog agency / công cụ (số liệu chưa kiểm chứng) + 2 trang chính thức của TikTok. Điểm các nguồn đều đồng ý:

| Kiểu | Là gì | Ghi chú |
|---|---|---|
| Thử đồ (try-on haul) | Người thật mặc nhiều món liên tiếp | Nhiều nguồn xếp hiệu quả nhất; CẦN quay người mặc |
| Phối đồ trong ngày (OOTD) / "1 món 3 cách phối" | Cùng 1 món phối 3 kiểu | Làm nhanh, đều tay |
| Chuyển cảnh đổi đồ | Mỗi bộ đổi đúng nhịp nhạc (búng tay, xoay, vụt máy) | Cần quay; dựng được từ ảnh nếu cắt theo nhịp |
| Lookbook / bộ sưu tập mới | Trình diễn thiết kế chủ đạo | TikTok gợi ý cho mục tiêu Tiếp cận |
| Vấn đề → giải pháp, mẹo, demo sản phẩm, đập hộp | Cấu trúc chung TikTok khuyên: mở bằng hình sản phẩm / câu hỏi → lợi ích / biến thể → kêu gọi rõ (ưu đãi có hạn, freeship, link mua) | Trang TikTok VN |
| Trông "không giống quảng cáo" | Video thô, tự nhiên thắng video studio | Ý chung của mọi nguồn |

Không nguồn nào cho số giây mở đầu / độ dài chuẩn (trang Creative Center lỗi 500).

## 2. Thứ có sẵn — và thứ KHÔNG dùng được

- **Thử đồ bằng AI (virtual try-on)**: IDM-VTON, OOTDiffusion, CatVTON, StableVITON, VITON-HD… đều CC BY-NC-SA (cấm thương mại) →
  loại. DCI-VTON (MIT), ViViD (Apache) có giấy phép mở nhưng chất lượng / máy cần chưa xét — GTX 1050 Ti 4 GB gần như chắc
  không chạy nổi. Đề xuất: KHÔNG làm thử đồ AI.
- Mẫu video sản phẩm trên GitHub đều là Remotion (React, giấy phép riêng) — không có mẫu lookbook thời trang đáng dùng. Create
  đã có HyperFrames (dựng HTML + GSAP) → tự làm mẫu trên đó.
- Tách nền ảnh sản phẩm: rembg (MIT) — cần kiểm giấy phép từng model trước khi dùng.

## 3. Create làm được gì (đối chiếu)

Create hiện có: dựng cảnh HTML (HyperFrames) theo kịch bản, giọng đọc OmniVoice, bộ nhận diện (màu nhấn, watermark, câu kết),
mẫu nhập liệu có kiểm tra (Biểu đồ / Xếp hạng), lô nhiều bài, Gửi vào Chờ duyệt kênh. KHÔNG quay được người thật.
⇒ Mẫu thời trang = **dựng từ ẢNH SẢN PHẨM của shop** (+ clip người dùng tự quay nếu có), chữ động, giọng đọc, nhạc.

## 4. Mẫu đề xuất (người dùng chọn)

Mọi mẫu: người dùng tải ảnh (hoặc clip ngắn) của CHÍNH shop + điền ô (tên món, giá, màu, size, ưu đãi). Không tự bịa số liệu
bán hàng / đánh giá.

1. **1 món – 3 cách phối**: ảnh món chính → 3 ảnh phối, mỗi ảnh 1 cảnh cắt theo nhịp, nhãn "Đi làm / Đi chơi / Hẹn hò",
   câu chốt "Bạn chọn cách nào?". Gần với OOTD.
2. **Lookbook / bộ sưu tập mới**: 4–8 ảnh, chuyển cảnh theo nhịp, tên bộ sưu tập, ngày mở bán.
3. **Chi tiết đáng tiền**: ảnh cận (vải, đường may, khoá) phóng chậm + nhãn chỉ vào chỗ, giọng đọc lợi ích. "Vấn đề → giải pháp".
4. **Một món nhiều màu**: cùng dáng đổi màu liên tục, hàng ô màu, còn màu nào.
5. **Chọn size đúng**: bảng chiều cao / cân nặng → size (nhập như Biểu đồ, có kiểm tra), giảm đổi trả.
6. **Ưu đãi có hạn**: giá cũ gạch → giá mới, % giảm tự tính, hạn ưu đãi, kêu gọi mua. Chỉ hiện đúng số người dùng nhập.
7. **A hay B?**: 2 bộ cạnh nhau, hỏi người xem chọn (bình luận) — Create đã có kiểu "A hay B".

Đề xuất làm trước: 1, 3, 6 (đúng cấu trúc TikTok khuyên: mở bằng sản phẩm → lợi ích → kêu gọi), dùng chung 1 bộ "ảnh
sản phẩm" cho cả 3.

## 5. Codex phản biện (2026-12-15) — đã sửa đề xuất theo

- **Rủi ro lớn nhất**: TikTok Shop có thể hạn chế video thiên về TRÌNH CHIẾU ẢNH / lặp lại; Shopee Video gắn sản phẩm cũng
  tránh trình chiếu + watermark. ⇒ Mẫu phải ưu tiên **clip thật của shop** (quay sản phẩm, không cần người), ảnh chỉ là phương
  án phụ; tắt watermark được với kênh bán hàng.
- Mẫu nên thêm: **Mở gói / hàng nhận được** và **Đo áo thật** (clip quay từ trên xuống: mở gói, trải vải, đặt thước + số đo
  thành phẩm từng size).
- Làm trước #3 Chi tiết đáng tiền (1 mã hàng, cảnh toàn + cận, đặc điểm kiểm chứng được); gộp #4 màu + #6 ưu đãi thành tuỳ chọn
  của mẫu; hoãn #1 (cần đủ ảnh phối thật), #2, #5; bỏ #7 (đã có A hay B).
- Tuân thủ: nhạc phải có quyền dùng thương mại; ảnh / người xuất hiện phải có quyền; giá, chất liệu, ưu đãi khớp trang bán, không
  "giá gốc" ảo / khan hiếm giả / đánh giá giả; bật khai báo quảng bá; giọng AI giống người thật → gắn nhãn AI.
- Đầu vào tối thiểu: kênh, tên + mã / link sản phẩm, ảnh hoặc clip đúng mã kèm tick "tôi có quyền dùng", ≥ 1 đặc điểm thật; các
  ô khác (màu, size, giá, ưu đãi + hạn) chỉ khi mẫu hiện chúng.

Nguồn Codex dẫn (chưa tự đọc lại): seller-vn.tiktok.com (knowledge 5393782430680848, 6837778147084033, 10009139),
support.tiktok.com (khai báo quảng bá, nhạc thương mại, nội dung AI), help.shopee.vn (article 177021, 138173).

## 6. Đề xuất cuối

1. **Chi tiết đáng tiền** (làm trước): clip / ảnh toàn + cận, nhãn chỉ chỗ, giọng đọc đặc điểm; tuỳ chọn hàng màu + khối ưu đãi.
2. **Đo áo thật**: clip đặt thước + bảng số đo từng size (nhập + kiểm tra như Biểu đồ).
3. **Mở gói**: clip mở hàng, chữ động theo từng bước, câu chốt.
Sau đó mới tới 1 món 3 cách phối / Lookbook. Không làm thử đồ AI.

## 7. Kết quả (2026-12-15)

Người dùng chọn hướng khác đề xuất ở mục 6: dựng từ ẢNH sản phẩm gốc, AI tự đọc ảnh, có mẫu riêng dùng lại → đã làm mẫu
**Quần áo** (`dytool/made/product.py`). Cảnh: mở đầu, chi tiết (phóng vào điểm), gợi ý phối, các màu, size, giá & ưu đãi, kêu gọi.
Rủi ro trình chiếu ảnh của TikTok Shop vẫn còn — ghi ở trang Hướng dẫn; clip thật (Đo áo, Mở gói) để làm sau.

## Nguồn

- TikTok — https://ads.tiktok.com/business/vi/blog/tiktok-short-video-best-practice
- TikTok — https://ads.tiktok.com/business/en/blog/fashion-advertising-tiktok-guide
- https://megadigital.ai/en/blog/tiktok-clothing-ads/ · https://ecomdymedia.com/blog/5-high-converting-tiktok-creative-ideas-for-fashion-brands-in-2026
- https://magichour.ai/templates/details/clvquee37000bwpi7paf5vst3-fashion-transition · https://www.pippit.ai/resource/try-on-videos
- https://www.misaeshop.vn/?p=27059 · https://github.com/yisol/IDM-VTON · https://fashn.ai/blog/so-you-want-to-build-a-virtual-try-on-app-a-developers-guide-to-not-getting
