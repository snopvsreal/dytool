# Kế hoạch UI/UX — sắp xếp lại chức năng dytool

Ngày 12/12. Phạm vi: **cấu trúc điều hướng và nơi đặt từng chức năng** (kiến trúc thông tin). Màu, font, góc vuông,
"không chú thích dưới mục" giữ nguyên ngôn ngữ thiết kế "Bàn làm việc yên tĩnh" đã duyệt.

Căn cứ: soát code + app mẫu (1440 × 860) và bộ luật điều hướng của skill ui-ux-pro-max:

| Mã luật | Nội dung |
|---|---|
| `nav-hierarchy` | Tách bạch điều hướng chính và phụ |
| `avoid-mixed-patterns` | Không trộn tab + menu bên + hộp nổi ở cùng một cấp |
| `modal-vs-navigation` | Không dùng hộp nổi cho luồng chính |
| `navigation-consistency` | Điều hướng nằm cùng chỗ ở mọi trang |
| `deep-linking` | Màn hình nào cũng có địa chỉ riêng |
| `state-preservation` | Quay lại thì giữ nguyên lọc, chỗ cuộn |
| `progressive-disclosure` | Mở dần tuỳ chọn khó |
| `overflow-menu` | Thừa thao tác thì cho vào menu ⋯ |
| `multi-step-progress` | Luồng nhiều bước có chỉ báo bước |

---

## 1. Chuyện gì đang "loạn"

Kiểm kê hiện trạng: menu trái có 2 khu và 15 mục, cộng thêm 7 lối tắt trong "Việc mới".

| # | Triệu chứng | Ở đâu | Luật bị vi phạm |
|---|---|---|---|
| 1 | **Một việc có 3–4 cửa vào khác nhau.** Ví dụ lồng tiếng 1 video có ở: Việc mới; Giọng nói › Lồng tiếng video; nút Edit ngay; Trình edit. | toàn app | `navigation-consistency` |
| 2 | **Giọng nói là cả 1 studio nhưng nằm dưới "Hệ thống".** Trang có 16 tab trộn 3 loại việc: trạng thái máy chủ (Trạng thái, Nhật ký), công cụ sản xuất (Đọc văn bản, Theo mô tả, Hàng loạt, Sách nói, Truyện nhiều giọng, Đổi giọng, Lồng tiếng video, Giọng → chữ) và kho (Thư viện giọng, Giọng đã lưu, Phát âm, ElevenLabs, Lịch sử). | `/voicestudio` | `nav-hierarchy` |
| 3 | **Cài đặt rải 6 nơi.** Cài đặt chung (AI, ElevenLabs, Telegram); Tài khoản (Douyin, proxy Douyin); Trình duyệt (proxy, hồ sơ); Cài đặt kênh (hộp nổi 6 tab); Cài đặt riêng từng video (tab trong hộp xem); Create › Cài đặt video. Không có quy tắc "cái gì ở đâu". | — | `navigation-consistency` |
| 4 | **3 trình sửa video khác tên, khác cửa sổ:** Mẫu edit (cửa sổ riêng, theo kênh), Trình edit (cửa sổ riêng, theo video), tab Intro · outro / Cover / Cài đặt riêng trong hộp xem. | kênh, hộp xem | `avoid-mixed-patterns` |
| 5 | **Hộp nổi gánh luồng chính.** Cài đặt kênh, Chạy tự động, Nhật ký, Cập nhật, trình duyệt, xem video — tất cả là "tab khung phải", lẫn với trang. Người dùng không phân biệt được đâu là trang, đâu là khung. | khung phải | `modal-vs-navigation` |
| 6 | **Khu Reup / Create đổi bằng menu ẩn** dưới biểu tượng app. Mục dùng chung (Tài khoản, Trình duyệt, Giọng nói, Cài đặt, Hướng dẫn) lặp lại ở cả 2 khu, nên không biết mình đang ở khu nào. | góc trên trái | `nav-state-active` |
| 7 | **Trạng thái / tiến trình có 5 nơi:** icon Chạy tự động, ô nổi `#nr-pop`, hộp `#runpop`, Nhật ký (kênh / toàn app / máy chủ giọng nói), hộp Cập nhật. | — | `navigation-consistency` |
| 8 | **Danh sách kênh xuất hiện 3 lần:** menu trái (4 kênh + "N kênh khác"), trang Tất cả kênh, trang Tài khoản. Mỗi chỗ có nút bật / tắt hoặc cài đặt riêng. | — | `navigation-consistency` |
| 9 | **Create lẫn đồ của nhà phát triển.** "Thử biến hình" (phòng thử KaTeX) nằm ngang hàng "Tạo video". "Dạng bài" và "Tạo video" đều là nơi chọn dạng. Giải toán hoạt họa có màn duyệt riêng, không theo đường của Tạo video. | Create | `nav-hierarchy` |
| 10 | **Màn Giải toán hoạt họa dồn hết lên 1 màn:** 2 chế độ, ô Dạng bài 7 nhóm × ~37 kiểu, 2 ô Bẫy, ô Mã đề, 2 ô tick, Sinh hàng loạt. | `/made/algebra` | `progressive-disclosure`, `multi-step-progress` |

**Gốc của vấn đề.** Tính năng được thêm theo từng yêu cầu, vào chỗ "đang mở" lúc đó, mà không có bản đồ chung. Ở mỗi
cấp lại có 1 kiểu điều hướng khác nhau: menu, tab ngang, tab dọc, hộp nổi, khung phải, cửa sổ riêng.

---

## 2. Nguyên tắc sắp xếp mới

1. **Theo đường đi của video, không theo kỹ thuật.** Menu chính trả lời câu "tôi đang làm bước nào": Tìm → Edit →
   Duyệt → Đăng. Máy chủ giọng nói, backend tải, nhân trình duyệt là "máy móc" → vào **Hệ thống**, không chen vào
   luồng làm việc.
2. **Mỗi chức năng có đúng 1 nhà.** Những chỗ khác chỉ được có **lối tắt dẫn về nhà đó**, mở đúng nhà với đầy đủ thanh
   địa chỉ, không làm bản sao rút gọn.
3. **Ba cấp cài đặt, mỗi khoá chỉ ở 1 cấp:**

   | Cấp | Áp dụng cho | Nhà |
   |---|---|---|
   | Ứng dụng | mọi thứ | Cài đặt |
   | Kênh | mọi video của kênh | Kênh › tab Cài đặt |
   | Video | 1 video, chỉ để **ghi đè** cấp kênh | hộp xem video › Tuỳ chỉnh |

   Khoá ở cấp Video luôn hiện "Theo kênh: …" và nút ↺, như hiện nay.
4. **Bốn kiểu bề mặt, mỗi kiểu 1 việc:**

   | Bề mặt | Dùng cho | Ví dụ |
   |---|---|---|
   | Trang | nơi chốn, có địa chỉ | Video, Kênh, Studio giọng |
   | Khung phải | chi tiết 1 đối tượng, xem cạnh danh sách | 1 video, 1 hồ sơ trình duyệt |
   | Hộp nổi giữa | quyết định ngắn chặn việc | xác nhận xoá, Tìm |
   | Cửa sổ riêng | công cụ toàn màn hình | Trình edit |

   Cài đặt kênh, Nhật ký, Cập nhật **không** còn là hộp nổi.
5. **Menu chính ≤ 7 mục mỗi khu**, có icon + chữ, mục đang mở luôn được tô (`nav-label-icon`, `nav-state-active`).
6. **Trạng thái máy chạy nằm ở 1 chỗ: "Hoạt động".** Gồm việc đang làm, hàng chờ, việc nền, nhật ký, cập nhật. Icon cố
   định ngay trên Cài đặt (như bây giờ), bấm vào thì mở khung phải "Hoạt động" có 3 tab: Đang chạy · Nhật ký · Cập nhật.
7. **Luồng nhiều bước có chỉ báo bước** (Tạo video Create, Thêm kênh). Tuỳ chọn khó để trong "Nâng cao" thu gọn.

---

## 3. Bản đồ mới

```
┌ [Reup | Create] ← công tắc 2 nút luôn hiện ở đầu menu (thay menu ẩn dưới logo)
│
│  REUP                                 CREATE
│  ● Hôm nay      (hộp việc)            ● Tổng quan
│  ● Video        (mọi video, lọc bước) ● Video        (thư viện video tự tạo)
│  ● Lịch đăng                          ● Tạo mới      (luồng 3 bước, gồm Giải toán hoạt họa)
│  ● Kênh         (danh sách → trang    ● Ý tưởng      (khung chat AI + ý tưởng đã lưu)
│                  kênh có tab Cài đặt)  ● Dạng bài     (mẫu + Cài đặt video Create)
│
│  CÔNG CỤ (dùng chung, cùng chỗ ở cả 2 khu)
│  ● Studio giọng (đọc, lồng tiếng file, đổi giọng, giọng → chữ, kho giọng)
│
│  ─────────────
│  ● Hoạt động   (icon + vòng tiến độ; mở khung phải)
│  ● Kết nối     (tài khoản FB / TikTok / Douyin, trình duyệt & proxy, AI, ElevenLabs, Telegram)
│  ● Cài đặt     (ứng dụng: giao diện, dữ liệu, cập nhật, máy chủ & dịch vụ, gỡ lỗi)
│  ● Hướng dẫn
└
```

Menu có 4–5 mục cho mỗi khu, 1 mục công cụ và 4 mục hệ thống. Bỏ hẳn danh sách kênh trong menu: kênh vào qua mục Kênh,
còn kênh đang mở được tô ở trang Kênh. Lý do: kênh là **dữ liệu**, không phải **nơi chốn**, và danh sách dài dần sẽ đẩy
Cài đặt ra khỏi màn 1280 × 720.

> Nếu bạn muốn giữ lối tắt kênh trên menu: cho phép **ghim ≤ 3 kênh** (ghim ở trang Kênh), không tự liệt kê.

### 3.1 Bảng "nhà" của từng chức năng (cũ → mới)

| Chức năng | Nhà cũ | Nhà mới | Lối tắt giữ lại |
|---|---|---|---|
| Duyệt video | Hôm nay, trang kênh, Video, Lịch | **Hôm nay** (hàng chờ duyệt) → khung phải video | nút "Duyệt N" ở trang kênh |
| Video chờ edit / Edit ngay | Hôm nay "Chờ edit", trang kênh, Video | **Video** lọc "Chờ edit" | Hôm nay chỉ hiện số + "Xem" |
| Cài đặt kênh (6 tab) | hộp nổi `#chset` | **Kênh › [kênh] › tab Cài đặt** (trang, có địa chỉ `/pages/5/settings/edit`) | bánh răng = link tới đó |
| Bật / tắt kênh | ảnh kênh ở menu, nhãn trạng thái, trang Tất cả kênh | công tắc ở **dòng kênh** trong trang Kênh + đầu trang kênh | — |
| Mẫu edit kênh | cửa sổ riêng từ Cài đặt kênh › Edit | giữ cửa sổ riêng, đổi tên **"Mẫu edit của kênh"** | — |
| Trình edit 1 video | cửa sổ riêng từ hộp xem | giữ, tên **"Trình edit"** | — |
| Cover / Intro · outro / Cài đặt riêng (hộp xem) | 3 tab rời | gộp thành tab **"Tuỳ chỉnh"** có 3 mục thu gọn: Cover · Intro & outro · Ghi đè cài đặt kênh | — |
| Lồng tiếng 1 file ngoài | Việc mới, Giọng nói › Lồng tiếng video | **Studio giọng › Lồng tiếng file** | Việc mới (khu Reup) |
| Đọc văn bản / hàng loạt / sách nói / truyện / theo mô tả | 5 tab Giọng nói | **Studio giọng › Đọc** (1 trang, chọn kiểu: 1 đoạn · Nhiều dòng · Sách · Truyện nhiều giọng) | Việc mới |
| Giọng đã lưu / Thư viện / Phát âm / ElevenLabs / Lịch sử | 5 tab Giọng nói | **Studio giọng › Kho giọng** (tab: Giọng của tôi · Giọng có sẵn · ElevenLabs · Phát âm) + **Lịch sử** | — |
| Máy chủ giọng nói (bật / tắt, model, thiết bị GPU / CPU, nhật ký) | Giọng nói › Trạng thái + Cài đặt › AI & giọng nói | **Cài đặt › Máy & dịch vụ** (cùng backend tải Douyin, nhân no1tdBrowser, FFmpeg) | chấm trạng thái trong Hoạt động |
| Tài khoản FB / TikTok, đăng nhập Douyin, proxy Douyin | Tài khoản | **Kết nối › Tài khoản** | — |
| Hồ sơ trình duyệt, proxy, tiện ích, thùng rác | Trình duyệt (mục menu riêng) | **Kết nối › Trình duyệt** | khung phải trình duyệt vẫn mở từ link |
| AI CLI, ElevenLabs key, Telegram, Điện thoại | Cài đặt › Chung / AI | **Kết nối › Dịch vụ ngoài** | — |
| Chạy tự động, việc đang làm, hàng chờ | icon + ô nổi + hộp runpop | **Hoạt động › Đang chạy** (công tắc Tự động ở đầu khung) | vòng tiến độ trên icon |
| Nhật ký (toàn app / kênh / máy chủ giọng) | 3 hộp khác nhau | **Hoạt động › Nhật ký**, lọc theo nguồn (kênh, giọng nói…) | nút Nhật ký ở trang kênh = mở sẵn lọc kênh đó |
| Cập nhật | hộp `#updpop` từ Cài đặt | **Hoạt động › Cập nhật** (+ Cài đặt › Phiên bản dẫn tới) | chip "N bản cập nhật" |
| Create: Tạo video + Giải toán hoạt họa + Dạng bài chọn dạng | 3 trang | **Tạo mới** (luồng 3 bước, mục 4.2) | "Tạo 1 video" ở Dạng bài |
| Create: Cài đặt video | mục menu riêng | **Dạng bài › Cài đặt chung** (nút đầu trang) | — |
| Thử biến hình (phòng thử MathFX) | menu Create | **Cài đặt › Gỡ lỗi › Phòng thử MathFX** (chỉ hiện khi bật Gỡ lỗi) | — |
| Tìm | menu | giữ ở menu, **thêm phím Ctrl+K** (cân nhắc lại — bạn từng bỏ phím tắt, xem mục 6) | — |

### 3.2 "Việc mới" (+) gọn lại

Chỉ chứa việc **tạo đối tượng mới**, lọc theo khu:

| Khu | Mục trong "Việc mới" |
|---|---|
| Reup | Thêm kênh · Thêm nguồn cho kênh… · Lồng tiếng 1 file |
| Create | Tạo video · Hỏi AI ý tưởng |
| Cả hai | Đọc văn bản thành giọng |

Bỏ "Giọng → chữ" và "Tạo giọng mới" khỏi menu này: đó là công cụ, đã có nhà ở Studio giọng.

---

## 4. Chi tiết từng vùng

### 4.1 Reup

- **Hôm nay = hộp việc, không phải bảng tổng hợp.** Thứ tự cố định:
  1. Cần bạn xử lý (lỗi, captcha, đăng nhập) — chỉ hiện khi có.
  2. Chờ duyệt (dải video).
  3. Lịch hôm nay.

  Khối "Chờ edit" và "Kênh đang bật" chuyển thành **1 dòng số liệu** dẫn sang Video / Kênh.
- **Video**: thêm hàng chip theo bước, đúng thứ tự đường đi: `Tìm thấy → Chờ edit → Đang edit → Chờ duyệt → Đã lên
  lịch → Đã đăng`, cộng Lỗi / Đã bỏ / Video AI ở cuối. Lọc kênh = ô chọn. Địa chỉ giữ `?status=&ch=` (`deep-linking`).
- **Kênh**: trang danh sách = mỗi kênh 1 dòng (ảnh, nền tảng, công tắc bật, số chờ duyệt, lịch tới). Trang 1 kênh có
  **tab ngang**: `Video · Nguồn · Cài đặt · Nhật ký`. Tab Cài đặt có **menu dọc** bên trái gồm 6 mục cũ, tự lưu như
  hiện nay. Đây là trang thật, nên có địa chỉ và nút Quay lại hoạt động bình thường.
- **Lịch đăng**: giữ nguyên.

### 4.2 Create — "Tạo mới" thành luồng 3 bước

```
① Chọn dạng                 ② Đề bài                         ③ Duyệt & dựng
[lưới thẻ dạng, có ảnh mẫu] [Sinh ngẫu nhiên | Nhập đề | Mã đề] [xem trước + sửa bước + Dựng / Hàng loạt]
 Dãy số · Tính nhẩm ·        mức độ, bẫy (thu gọn "Nâng cao")   "Kiểu Tìm chỗ sai" là 1 lựa chọn ở bước ③
 Hình khối · Toán đố ·
 Giải toán hoạt họa ▸ chọn chuyên đề (7 thẻ: Phương trình,
 Bất PT, HĐT, Phân thức, Min/max, Ẩn ở mẫu, Bậc hai)
```

- Thanh bước ở đầu trang, mỗi bước 1 địa chỉ: `/made/new?f=algebra&k=qd` → `…&step=2`. Quay lại không mất lựa chọn
  (`multi-step-progress`, `state-preservation`).
- Dạng không cần duyệt (dãy số, tính nhẩm…) có thể bấm **Tạo ngay** từ bước ①. Dạng Giải toán hoạt họa bắt buộc qua ③.
- Ô "Dạng bài" 37 kiểu bỏ đi, thay bằng **thẻ chuyên đề** rồi đến **chip kiểu** trong chuyên đề đó (≤ 5 chip).
- **Dạng bài** (trang): danh mục + số video + Cài đặt chung của Create. Không còn là nơi bắt đầu tạo thứ 2. Nút "Tạo 1
  video" ở đó dẫn vào bước ② của Tạo mới.

### 4.3 Studio giọng (thay "Giọng nói")

Menu dọc 3 nhóm, tối đa 8 mục:

| Nhóm | Mục |
|---|---|
| Tạo | Đọc văn bản *(kiểu: 1 đoạn / Nhiều dòng / Sách / Truyện nhiều giọng / Theo mô tả)* · Đổi giọng · Lồng tiếng file |
| Chuyển | Giọng → chữ |
| Kho | Giọng · Phát âm · ElevenLabs · Lịch sử |

Trạng thái máy chủ **không có tab riêng**: dải mỏng đầu trang "Máy chủ giọng nói đang tắt · Bật" chỉ hiện khi tắt hoặc
lỗi. Mọi cấu hình máy chủ nằm ở Cài đặt › Máy & dịch vụ.

### 4.4 Khung phải — chỉ còn chi tiết đối tượng

Được mở trong khung phải:

| Mở được | Ghi chú |
|---|---|
| Video | hộp xem |
| Hồ sơ trình duyệt | — |
| Trình duyệt nhúng | — |
| Hoạt động | công cụ theo dõi, được ghim |

Không còn mở trong khung phải: Cài đặt kênh (đã thành trang), Cập nhật và Nhật ký (đã vào Hoạt động). Hàng tab khung
phải vì thế bớt các loại lẫn lộn: mỗi tab là 1 video / 1 trang web, đúng nghĩa "tab".

### 4.5 Hộp xem video — 4 tab cố định

`Duyệt (hoặc Caption / Bài đăng tuỳ trạng thái) · Tuỳ chỉnh · Thông tin nguồn · Kiểm tra`

- **Tuỳ chỉnh** = Cover, Intro & outro, Ghi đè cài đặt kênh (3 mục thu gọn, mục có thay đổi tự mở).
- **Kiểm tra** = kết quả Tự kiểm tra (QC) + lịch sử thao tác.
- Hàng nút dưới video giữ nguyên.

---

## 5. Lộ trình làm (mỗi đợt chạy được riêng, có app mẫu cho xem trước)

| Đợt | Việc | Ảnh hưởng | Ước lượng |
|---|---|---|---|
| **A** | Công tắc Reup / Create luôn hiện. Bỏ danh sách kênh khỏi menu (thêm ghim ≤ 3). Gọn "Việc mới". Chuyển Thử biến hình vào Gỡ lỗi. | chỉ base.html + CSS | nhỏ |
| **B** | **Hoạt động**: gộp ô nổi Chạy tự động, hộp runpop, các Nhật ký, Cập nhật thành 1 khung 3 tab. | base.html, `_progress`, `_log`, `_updates` | vừa |
| ~~C~~ | ~~**Kết nối**: gộp Tài khoản + Trình duyệt + phần dịch vụ ngoài của Cài đặt.~~ **BỎ** (người dùng 2026-12-12: Tài khoản, Trình duyệt, Giọng nói phải là mục riêng trên menu; không gộp, không đưa vào Cài đặt). | — | — |
| **D** | **Cài đặt kênh thành trang** (tab ngang trang kênh + menu dọc). Bỏ `#chset`. Chuyển link cũ (`?tab=`, `data-ch-set`). | ch_settings, trang kênh, route | vừa |
| **E** | **Studio giọng**: 16 tab → 8 mục. Gộp 5 kiểu đọc vào 1 trang Đọc. Trạng thái máy chủ chuyển sang Cài đặt. | voicestudio + routes | lớn |
| **F** | **Create Tạo mới 3 bước**. Bỏ ô 37 kiểu. Dạng bài + Cài đặt video gộp. | made_new, made_algebra, made_formats | lớn |
| **G** | Hộp xem video 4 tab (gộp Cover / Intro / Cài đặt riêng thành Tuỳ chỉnh). | `_video_view` | vừa |
| **H** | Hôm nay = hộp việc. Video có chip theo bước. Trang Hướng dẫn viết lại theo bản đồ mới. | today, queue, guide | vừa |

Mọi đợt đều phải đạt:

- Link cũ (`/voicestudio?tab=…`, `/settings#…`, `?tab=` của kênh) **chuyển hướng đúng** sang nhà mới.
- Đo ở 1280 × 720 / 1440 × 860 / 1804 × 950: không trang nào bị cuộn trang ngoài ý muốn.
- Cập nhật trang Hướng dẫn và CLAUDE.md.

**Trạng thái 12/12:** đã làm A, B, D (người dùng chọn). Câu hỏi 1–4 mục 6 chưa trả lời — đã làm theo mặc định của kế
hoạch: ghim ≤ 3 kênh, giữ 2 khu + công tắc luôn hiện, chưa thêm Ctrl+K, Kết nối để đợt C.

### Tiêu chí "đã hết loạn" (đo được)

| Tiêu chí | Trước | Sau |
|---|---|---|
| Mục menu chính mỗi khu (không tính hệ thống) | 7–8 + danh sách kênh | ≤ 5 |
| Số tab trang lớn nhất | 16 (Giọng nói) | ≤ 8 |
| Số nơi có cài đặt | 6 | 3 cấp (Ứng dụng, Kênh, Video) + Kết nối |
| Số nơi xem trạng thái / nhật ký | 5 | 1 (Hoạt động) |
| Số cửa vào cho 1 việc (vd lồng tiếng 1 file) | 4 | 1 nhà + ≤ 1 lối tắt |
| Màn hình không có địa chỉ riêng (chỉ là hộp nổi) | Cài đặt kênh, Cập nhật, Nhật ký, Chạy tự động | 0 |

---

## 6. Cần bạn quyết

1. **Danh sách kênh trên menu trái**: bỏ hẳn (vào qua mục Kênh) hay **ghim ≤ 3 kênh**?
2. **Reup / Create**: giữ 2 khu tách hẳn (như quyết định 10/12) nhưng đổi bằng **công tắc luôn hiện**? Hay gộp thành 1
   menu có 2 nhóm? Kế hoạch này giả định giữ tách 2 khu.
3. **Kết nối** tách khỏi Cài đặt (đề xuất), hay để chung trong Cài đặt dưới 1 tab?
4. **Phím tắt Ctrl+K** cho Tìm: bạn đã bỏ phím tắt ngày 26/11. Giữ bỏ, hay chỉ thêm riêng Ctrl+K?
5. Làm theo thứ tự đợt **A → H**, hay ưu tiên đợt nào trước (gợi ý: A, B, D — thấy gọn ngay mà ít rủi ro)?
