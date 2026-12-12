# Thiết kế lại trang Giọng nói — kế hoạch (2026-12-12)

Bản mẫu xem được: `docs/mockups/giong-noi.html` (mở trong trình duyệt; `#doc`, `#giong`, `#dub`, `#lichsu`, `#phatam`,
`#maychu`). Bản mẫu chỉ để xem bố cục, không phải mã app.

## 1. Hiện trạng — vì sao trông lộn xộn

Chụp 14 tab ở 1440×860 trên app mẫu. Vấn đề theo mức nặng:

| # | Vấn đề | Thấy ở |
|---|---|---|
| 1 | **Máy chủ tắt = cả trang mờ xám.** Mọi ô bị khoá (`fieldset.vs-lock disabled`), trang nào cũng có khung "Đang tắt · Bật" cao 70px. Trông như app hỏng. | 10/14 tab |
| 2 | **Khung "Đang tắt" ở vị trí lung tung**: khi trên tiêu đề tab, khi dưới; trang Giọng đã lưu / Phát âm thì đứng trước tiêu đề. | mọi tab |
| 3 | **2 tầng tiêu đề tốn chỗ**: chữ to "Giọng nói" + menu dọc + tiêu đề tab "Đọc văn bản" — mất ~130px chiều cao, nội dung chỉ còn ~880px rộng. | mọi tab |
| 4 | **4 kiểu bố cục khác nhau** cho cùng loại việc: hàng nhãn trái / ô phải (Sách, Đổi giọng, Lồng tiếng, Giọng → chữ), 2 cột soạn + bảng giọng (Đọc, Hàng loạt), 2 cột mô tả + giải thích (Theo mô tả), lưới thẻ (Giọng đã lưu). | |
| 5 | **Trang Giọng đã lưu lộn ngược**: trên cùng là form tạo giọng, giữa là 39 thẻ giọng có sẵn (cao ~1.700px), giọng CỦA BẠN nằm tận đáy (cuộn 2.600px mới thấy). | Giọng đã lưu |
| 6 | **Bảng chọn giọng ở Đọc quá dài**: 3 nút Đã lưu / File ghi âm / Thiết kế + ô mô tả + 9 nút mẫu + 6 ô chọn (giới tính, tuổi, cao độ, kiểu nói, giọng Anh, vùng Trung) — tràn khỏi màn hình. | Đọc, Hàng loạt |
| 7 | **Không thấy kết quả**: đọc xong ra file ở đâu, đang đọc tới đâu — không có chỗ cố định. | các tab tạo |
| 8 | **Trang Theo mô tả giải thích dài** (cột "dytool sẽ đọc thế nào" ~1.900px) — trái quy tắc "không chú thích". | Theo mô tả |
| 9 | **Phát âm** chia 3 khối Thêm từ / Thử / Từ điển — từ điển (thứ chính) nằm dưới cùng. | Phát âm |
| 10 | **Trạng thái** mở đầu trang bằng thông tin máy (tên mã giọng "dy-nam-36a856 · male, young adult…"), không phải việc cần làm. | Trạng thái |
| 11 | Trang trống xấu: ElevenLabs chưa key = 1 ô nhỏ trơ trọi; Lịch sử trống = khung nét đứt. | |

## 2. Nguyên tắc

1. **Mở trang là làm việc ngay**: mục đầu = Đọc; máy chủ tắt KHÔNG khoá ô nào — bấm Đọc thì tự bật máy chủ rồi đọc
   (đã có `_ensure_server`), việc hiện ở thanh Chạy tự động như mọi việc nền.
2. **1 chỗ cố định cho trạng thái máy chủ**: ô nhỏ đầu menu dọc (chấm màu + chữ), giống nhau ở mọi tab.
3. **1 tầng tiêu đề**: bỏ chữ to "Giọng nói" (đường dẫn trên thanh trên đã ghi), mỗi tab 1 hàng đầu trang 64px:
   tên tab + điều khiển chính của tab (hàng chọn kiểu, nút "+ Giọng mới"…).
4. **3 khuôn trang, không hơn** (mục 4): Soạn · Việc từ file · Kho.
5. **Kết quả luôn ở chỗ cố định** của khuôn: dải "Vừa đọc" đáy trang Soạn, danh sách "Gần đây" dưới trang Việc từ file.
6. Quy tắc app giữ nguyên: góc vuông, không chú thích dưới ô (ý cần → placeholder), 1 màu nhấn mòng két, vừa 1 màn
   hình (vùng nội dung tự cuộn), thử ở 1280×720 và 1804×950.

## 3. Menu dọc mới (14 → 9 mục)

```
┌──────────────────────────┐
│ ● Sẵn sàng · GPU         │  ô trạng thái máy chủ (bấm = trang Máy chủ)
│                          │  tắt: nền cam nhạt "● Đang tắt  [Bật]"
│ Tạo                      │  lỗi: nền đỏ nhạt "● Lỗi GPU  [Xem]"
│   Đọc                    │  ← 5 mục cũ: Đọc văn bản, Theo mô tả, Hàng loạt, Sách nói, Truyện nhiều giọng
│   Đổi giọng              │
│   Lồng tiếng video       │
│ Chuyển                   │
│   Giọng → chữ            │
│ Kho                      │
│   Giọng              4   │  ← "Giọng đã lưu" (+ giọng có sẵn + tạo giọng mới)
│   Phát âm           12   │
│   ElevenLabs             │
│   Lịch sử                │
│ ──────────────────────── │
│   Máy chủ                │  ← "Trạng thái" + "Nhật ký" (đứng đáy, ít dùng)
└──────────────────────────┘
```

Link cũ `?tab=` chuyển đúng chỗ: `speak` → Đọc · 1 đoạn; `batch` → Đọc · Nhiều dòng; `book` → Đọc · Sách; `story` →
Đọc · Truyện; `brief` → Đọc + mở hộp "Tạo kiểu đọc theo mô tả"; `voices` → Giọng; `''` / `log` → Máy chủ (`''` từ nay
mở Đọc).

## 4. Ba khuôn trang

### 4.1 Soạn — Đọc, Đổi giọng

```
┌ Đọc   [1 đoạn][Nhiều dòng][Sách][Truyện nhiều giọng] ───────────────────────────┐
│ thanh công cụ soạn (Ngắt nghỉ, Biểu cảm, Sửa cách đọc, Mở file…)   186/20.000  │ Giọng           │
│ ┌──────────────────────────────────────────────────────────┐              │ [T Thuyết minh ▶]│
│ │ vùng soạn (đổi theo kiểu)                                │              │ Đổi giọng…      │
│ └──────────────────────────────────────────────────────────┘              │ Kiểu đọc  [▾]   │
│ [Đọc] Ctrl+Enter                                                           │ Tốc độ ──●── 1× │
│                                                                            │ Ngôn ngữ  [▾]   │
│                                                                            │ › Nâng cao      │
├─ Vừa đọc ─────────────────────────────────────────────────── Lịch sử ─────┴─────────────────┤
│ ▶ câu…   ▬▬▬▬ đang đọc 12 s                                                                   │
│ ▶ câu…   ||||||  0:07   Tải ▾  ☆                                                              │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Cột phải 300px "Giọng"** (thay bảng 9 nút + 6 ô chọn): 1 thẻ giọng đang dùng (chữ cái đầu, tên, "Nam · Bắc · của
  tôi", ▶ nghe mẫu) + "Đổi giọng…" mở **hộp chọn giọng** (khung phải: tìm, Của tôi / Có sẵn, ▶ nghe từng giọng, bấm =
  chọn). Thiết kế giọng bằng giới tính / tuổi / cao độ chuyển vào **Nâng cao** (giữ đủ 6 ô, mặc định đóng).
- **Kiểu đọc** (tên mới của "phong cách theo mô tả"): ô chọn chỉ liệt kê kiểu đọc của giọng đang chọn + "Mặc định" +
  "+ Tạo theo mô tả…" → hộp 4 ô mô tả (ngôn ngữ / vùng, âm sắc, cách đọc, cần tránh) + câu thử → 3 bản nghe → Lưu.
  Bảng giải thích "dytool sẽ đọc thế nào" thu vào `<details>` "Xem cách hiểu mô tả" trong hộp đó.
- **Vùng soạn theo kiểu**, phần trên / phải / dưới giữ nguyên:

  | Kiểu | Vùng soạn | Nút chính | Kết quả ở dải dưới |
  |---|---|---|---|
  | 1 đoạn | ô văn bản lớn + thanh công cụ | Đọc | 1 dòng / lần đọc |
  | Nhiều dòng | ô văn bản, đếm "N dòng (tối đa 300)", Mở file… | Đọc tất cả | 1 dòng tiến độ "12 / 40 câu" → xong: Tải zip / file ghép |
  | Sách | ô chọn file (PDF / txt) hoặc dán, tên sách → bước 2 danh sách chương (tick, nghe thử chương, giọng, độ to, kbps) | Chia chương → Đọc sách | tiến độ theo chương → Tải m4b |
  | Truyện nhiều giọng | ô kịch bản → bước 2 bảng nhân vật (mỗi người 1 giọng, ▶) | Chọn giọng nhân vật → Đọc truyện | 1 file + từng lượt thoại |

- Đổi kiểu **không tải lại trang**, chữ đã gõ của từng kiểu được giữ (sessionStorage); file đã chọn thì phải chọn lại.
- **Đổi giọng** dùng cùng khuôn: vùng trái = ô thả file / dán link + Ngôn ngữ trong file + Xử lý âm thanh + 2 tick; cột
  phải = Giọng đọc lại (cùng thẻ giọng); dải dưới = kết quả.

### 4.2 Việc từ file — Lồng tiếng video, Giọng → chữ

```
┌ Lồng tiếng video ──────────────────────────────────────────────┐
│        ┌ - - - - - - - - - - - - - - - - - - - - - ┐            │
│        │  ↑  Kéo video vào đây hoặc [Chọn file…]   │            │
│        │  ──────────── hoặc ────────────           │            │  khối giữa trang, rộng ≤ 760px
│        │  [ Dán link video                     ]   │            │
│        └ - - - - - - - - - - - - - - - - - - - - - ┘            │
│  Theo cài đặt của kênh [▾]   Xuất ra [▾]        [Lồng tiếng]     │
│  Gần đây                                                         │
│  ▢ meo-cao-sofa.mp4   Đang đọc câu 7 / 18 · xem ở Hoạt động [Dừng]│
│  ▢ bep-nha-may.mp4    Xong · 0:42              [Xem][Lưu video…]⋯│
└──────────────────────────────────────────────────────────────────┘
```

- Kéo thả file cả vào trang (không chỉ nút Chọn file).
- **Giọng → chữ**: cùng khối thả file; tuỳ chọn Ngôn ngữ trong file, Độ chính xác (Nhanh / Chính xác); kết quả từng dòng
  có Xem chữ, Tải .txt / .srt / .vtt.
- "Gần đây" = 10 việc mới nhất của tab đó (đang có ở `_vs_tasks`), xong rồi vẫn còn sau khi tải lại trang.

### 4.3 Kho — Giọng, Phát âm, ElevenLabs, Lịch sử

```
┌ Giọng   [Của tôi 4][Có sẵn 39]                       [Nhập file…] [+ Giọng mới] ┐
│ [Tìm giọng      ]  Tất cả  Nam  Nữ  Kênh đang dùng                              │
│ ──────────────────────────────────────────────────────────────────────────────  │
│ ▶  Thuyết minh nam            Mèo Lười Vui Vẻ · Bếp Nhà Mây     02/12/2026   ⋯  │
│    Nam · Bắc · nhân bản từ file                                                │
└────────────────────────────────────────────────────────────────────────────────┘
```

- **Bảng dòng** thay lưới thẻ: mỗi dòng 56px — ▶ | tên + mô tả nhỏ | cột riêng của trang | ⋯ (menu: Đổi tên, Sửa lời
  mẫu, Thay mẫu, Xuất .dyvoice, Xoá — chặn khi kênh đang dùng như bây giờ). Dòng tiêu đề bảng dính trên.
- **Giọng**: tab **Của tôi** mặc định (giọng của bạn lên đầu); tab **Có sẵn** = 39 giọng VieNeu / Supertonic / VAIS
  (chip Nam / Nữ / Gợi ý / nguồn, nút Thêm trên từng dòng, "Thêm 10 giọng gợi ý"). **+ Giọng mới** mở hộp bên phải 3
  cách: Từ file ghi âm · Từ link video · Thiết kế theo mô tả (form hiện tại, giữ tick quyền dùng giọng). Cột "Kênh đang
  dùng" giúp biết giọng nào không xoá được.
- **Phát âm**: bảng từ điển là chính; **dòng thêm từ nằm đầu bảng** (Từ mới | Đọc thành | Áp dụng cho | Thêm); ô
  "Gõ câu để nghe thử" trên thanh công cụ; ▶ từng từ; Nhập / Xuất .json ở hàng đầu trang.
- **Lịch sử**: [Tất cả N][Đã gắn sao N] + tìm theo nội dung + lọc giọng; dòng ▶ | nội dung | giọng | độ dài | lúc |
  Tải ▾ (MP3 / WAV / FLAC / M4A) ☆.
- **ElevenLabs**: giữ chức năng như cũ (chỉ nghe + lưu preview, Dùng làm mẫu cho giọng của chính tài khoản), đổi sang
  khuôn bảng dòng; [Trong tài khoản][Thư viện cộng đồng] + tìm; chưa có key → trang trống đúng kiểu app: biểu tượng +
  "Chưa kết nối ElevenLabs" + nút "Đăng nhập ElevenLabs" (mở Cài đặt › AI & giọng nói).

### 4.4 Máy chủ (mục đáy menu)

- Hàng đầu: Giải phóng VRAM · Khởi động lại · Tắt (Bật khi đang tắt).
- Bảng thông tin: Trạng thái (model, card), VRAM (thanh đo), Thiết bị (Tự động / GPU / CPU — chuyển từ Cài đặt sang
  đây, Cài đặt giữ 1 dòng dẫn sang), Tự tắt khi rảnh.
- **Giọng của các kênh**: mỗi kênh 1 dòng — tên kênh | ▶ giọng nam | ▶ giọng nữ (tên giọng thật, không mã
  "dy-nam-36a856").
- Nhật ký: 200 dòng cuối, tự cuộn xuống, "Mở file log".
- Chưa có model: khối đầu trang "Chưa tải model giọng nói (3,3 GB)" + nút Tải + tiến độ (tiến độ cũng hiện ở thanh Chạy
  tự động).

## 5. Trạng thái máy chủ — hành vi

| Trạng thái | Ô đầu menu | Trang |
|---|---|---|
| Sẵn sàng | ● xanh "Sẵn sàng · GPU" | bình thường |
| Đang tắt | nền cam nhạt "● Đang tắt [Bật]" | ô vẫn dùng được; bấm Đọc → tự bật, việc hiện "Đang bật máy chủ…" ở thanh Chạy tự động rồi đọc |
| Đang bật / nạp model | "● Đang nạp model…" có vòng quay | như trên |
| Chạy CPU vì lỗi GPU | nền cam "● CPU (GPU lỗi) [Thử lại GPU]" | bình thường, chậm hơn |
| Chưa có model | nền cam "● Chưa có model [Tải]" | nút chính mờ + title "Cần tải model" |
| Lỗi | nền đỏ nhạt "● Lỗi [Xem]" → trang Máy chủ | nút chính mờ |

## 6. Lộ trình (mỗi bước chạy được riêng, có app mẫu cho xem trước)

| Bước | Việc | File chính | Cỡ |
|---|---|---|---|
| **V1** | Khung trang: bỏ chữ to "Giọng nói", ô trạng thái đầu menu (`_vs_status.html` gọn lại), menu 9 mục, hàng đầu trang 64px chung, bỏ khoá `vs-lock` + tự bật máy chủ khi bấm nút chính, chuyển link `?tab=` cũ | voicestudio.html, voicelab_routes, app.css | vừa |
| **V2** | Khuôn Kho: Giọng (Của tôi / Có sẵn, + Giọng mới thành hộp), Phát âm, Lịch sử, ElevenLabs thành bảng dòng | voicestudio.html, `_vs_import`, `_el_list`, `_vs_hist_row` | vừa |
| **V3** | Khuôn Soạn: trang Đọc 4 kiểu (gộp speak / batch / book / story), thẻ giọng + hộp chọn giọng, Kiểu đọc + hộp tạo theo mô tả, dải Vừa đọc; Đổi giọng theo cùng khuôn | voicestudio.html, `_vs_brief*`, `_vl_book_*`, `_vl_story_cast`, `_vs_job` | lớn |
| **V4** | Khuôn Việc từ file: Lồng tiếng video, Giọng → chữ (kéo thả cả trang, danh sách Gần đây) | voicestudio.html, `_vs_task` | nhỏ |
| **V5** | Trang Máy chủ (Trạng thái + Nhật ký + thiết bị + giọng các kênh); sửa trang Hướng dẫn, CLAUDE.md | voicestudio.html, `_voice_device`, guide.html | nhỏ |

Không đổi máy chủ giọng nói, API, dữ liệu (`data/voice/`), chỉ đổi giao diện + route trang.

## 7. Tiêu chí xong

- Mọi tab vừa 1 màn hình ở 1280×720 (cuộn trong vùng nội dung, trang không cuộn), không chữ / nút bị cắt ở 1804×950.
- Máy chủ tắt: không ô nào bị khoá; bấm Đọc ra tiếng (tự bật).
- Giọng của bạn thấy ngay khi mở tab Giọng (không cuộn).
- Mọi chức năng cũ còn đủ (đối chiếu danh sách 14 tab cũ), mọi link `?tab=` cũ mở đúng chỗ.
- Không dòng chú thích nào dưới tiêu đề / ô nhập.

## 8. Cần bạn chọn

1. **Máy chủ tắt**: bấm Đọc tự bật máy chủ (đề xuất) hay vẫn bắt bấm Bật trước?
2. **Thứ tự nhóm**: Tạo · Chuyển · Kho (đề xuất), hay đưa Kho lên đầu (chọn giọng trước rồi mới đọc)?
3. **Làm bước nào trước**: V1 + V2 (khung + Kho, thấy gọn ngay, ít rủi ro) đề xuất; V3 là bước lớn nhất.
