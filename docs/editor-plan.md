# Kế hoạch Trình edit dytool

> **2026-12-14:** Edit giờ nằm trong dytool (trang /edit), không còn cửa sổ / cổng 8020 / tiến trình riêng. Cách làm: CLAUDE.md › Trang chủ + 1 menu cố định.

Bản 3, **người dùng chốt 2026-12-14**. Chưa viết code. Thay bản 2 (trình edit chỉ để sửa video máy đã edit).

## Đích đến (theo lời người dùng)

1. Một trình edit video **thực thụ**, dựng được từ video thô; dytool Reup / Create là nơi dùng nó.
2. Video chủ yếu **quay từ điện thoại**. Không cần lo 4K nặng, RAW, HDR chuyên nghiệp, nhiều máy quay.
3. Trước hết phải **ngang các trình edit khác**.
4. Sau đó, **chất riêng = tạo mẫu edit**.

## Độc lập (bắt buộc, người dùng 2026-12-14)

Trình edit là một sản phẩm **tự đứng được**, không phải phần phụ của Reup / Create:

- Dùng trọn vẹn khi không có kênh, không đăng nhập tài khoản nào, không AI, không mạng, máy chủ giọng nói tắt.
- Code ở gói riêng, **không import** từ worker, store (pages / videos), dub, autoio… Reup / Create gọi sang trình edit, không có
  chiều ngược lại. Có bài kiểm tra tự động chặn import sai chiều.
- Dữ liệu riêng `data/projects/`, không nằm trong bảng videos. Xoá video ở Reup không làm hỏng dự án.
- Mở được thẳng vào trình edit bằng lối tắt riêng, cửa sổ riêng, không phải đi qua Reup. Giữ khả năng tách thành app riêng sau này.
- Bộ dựng hình, hiệu ứng, chuyển cảnh là của dytool. FFmpeg chỉ đọc / ghi file và đi kèm sẵn trong app.

## Nguyên tắc

- 1 bố cục cố định cho mọi video: thư viện trái, khung xem giữa, thuộc tính phải, dòng thời gian dưới.
- Hình là chính. Tắt hết AI vẫn dùng được trọn vẹn.
- Xem sao xuất vậy. Nền tối, góc vuông, gọn, không chú thích dài.
- Mỗi chặng tự dùng được; người dùng thử và duyệt rồi mới sang chặng sau.

## Chặng 1: Ngang các trình edit khác

"Ngang" = làm được các việc hằng ngày dưới đây, không phải ngang số lượng hiệu ứng hay kho nhạc bản quyền.

| Việc | Hiện tại | Cần thêm |
|---|---|---|
| **Dự án** | Gắn chặt với 1 video của kênh | Dự án riêng: tạo mới, mở lại, nhân bản, tìm lại file đã chuyển chỗ |
| **Nhập video điện thoại** | H.265 không có hình trong khung xem; code chưa đọc hướng xoay | Thả cả thư mục; bản xem nhẹ tạo nền; đúng hướng xoay; tiếng khớp hình khi tốc độ khung không đều |
| **Chọn đoạn hay** | Không có | Xem file nguồn, đánh dấu đầu / cuối rồi mới đưa vào dòng thời gian |
| **Cắt ghép** | Tách, kéo mép, đổi thứ tự, hút, dừng hình, đảo ngược | Quét chọn, nhóm, thay nguồn giữ nguyên chỉnh sửa, kéo điểm nối, đổi thứ tự track |
| **Khung xem** | 10 / 24 hiệu ứng, LUT, tách nền màu không hiện | Hiện đúng mọi thứ như bản xuất |
| **Chuyển động** | Keyframe chạy đều | Nhanh dần, chậm dần, nảy; kéo keyframe trên dòng thời gian |
| **Chữ** | 16 mẫu, 13 phông, hoạt ảnh | Gõ ngay trên hình; chép kiểu; nhập .srt; tự tạo phụ đề (model trên máy, tuỳ chọn) |
| **Tiếng** | Âm lượng theo keyframe, khử ồn, đổi giọng, dò nhịp | Thu giọng từ micro; kéo âm lượng và mờ tiếng ngay trên đoạn |
| **Hình** | Màu, HSL, LUT, mặt nạ, chống rung, tốc độ cong | Làm mờ / che một vùng, chữ hoặc sticker bám theo vật |
| **Xuất** | Tới 4K; 20 đoạn 10 giây, 80 đoạn 142 giây, 1,9 GB RAM | Xuất ra file tuỳ chọn chỗ lưu; chia khúc để timeline dài không chậm |
| **Dễ dùng** | Bấm mẫu không phản hồi, 15 nút chỉ có icon, video dọc nhỏ | Bấm 1 lần là dùng; khung xem to hơn; tab 1 hàng; kéo được mép khung |

**Thứ tự làm**

| Bước | Làm gì | Xong khi |
|---|---|---|
| **1. Bản thử dựng hình** | Bản tách riêng: 5 hiệu ứng, 3 chuyển cảnh, 1 LUT. So 1 bộ dựng chung cho xem + xuất với cách 2 bộ như hiện nay | Có số đo tốc độ + độ giống, người dùng xem video mẫu rồi chọn |
| **2. Dự án riêng** | Trang danh sách dự án; tạo, mở lại, nhân bản, xoá; tự lưu. Dữ liệu ở `data/projects/<id>/`, tách nguyên liệu khỏi cách dựng | Tạo dự án trống, đóng app, mở lại còn nguyên. Chạy được với dữ liệu trắng: không kênh, không tài khoản, tắt mạng. Video kênh cũ vẫn mở được |
| **3. Nhập video điện thoại** | Thả file / cả thư mục; dùng file gốc tại chỗ, không chép; bản xem nhẹ tạo nền; hướng xoay; tốc độ khung không đều; tìm lại file bị chuyển chỗ | File quay thật H.264 / H.265, dọc / ngang đều có hình, đúng chiều, tiếng khớp hình |
| **4. Xuất ra file** | Chọn chỗ lưu, lấy từ file gốc, chia khúc khi nhiều đoạn | 80 đoạn không chậm quá tỉ lệ với 20 đoạn; từ đây đã dựng được 1 video trọn vòng |
| **5. Dựng từ cảnh thô** | Xem nguồn, đánh dấu đầu / cuối, đưa vào dòng thời gian; quét chọn, nhóm, thay nguồn, kéo điểm nối, đổi thứ tự track | Dựng nháp 60 giây từ 10–20 cảnh chỉ bằng dytool; thao tác nào cũng hoàn tác được |
| **6. Giao diện dễ dùng** | Bấm 1 lần là dùng, khung xem to hơn, kéo mép khung, tab 1 hàng, nút có tên, hộp Xuất rõ ràng | Vẽ bản mẫu cho duyệt trước; chạy lại bài kiểm tra giao diện, hết lỗi nặng |
| **7. Khung xem đúng** | Chuyển mọi hiệu ứng, bộ lọc, LUT, tách nền màu, chuyển cảnh sang cách chọn ở bước 1 | So tự động khung xem với bản xuất, lệch dưới ngưỡng |
| **8. Chữ** | Gõ trên hình, chép kiểu, nhập .srt, tự tạo phụ đề (tuỳ chọn) | Làm phụ đề cho video 60 giây không rời trình edit |
| **9. Tiếng và chuyển động** | Thu giọng, kéo âm lượng / mờ tiếng trên đoạn, keyframe mượt | – |
| **10. Che và bám** | Làm mờ 1 vùng, chữ / sticker bám theo vật | – |
| **11. So với CapCut** | Phép thử bên dưới | Đạt thì sang chặng 2 |

Bước 1–4 là nền, 5–7 là dựng, 8–10 là làm đẹp. Mỗi bước 1 lần duyệt, 1 commit riêng.

**Chỗ đặt trong app (đề xuất):** khu thứ 3 **dytool Edit** cạnh Reup và Create ở menu chọn khu; mở video của 2 khu kia vào
đây bằng nút Trình edit như hiện nay.

**Phép thử "đã ngang chưa":** cùng 1 bộ 10–20 file quay thật, dựng cùng 1 video 60 giây bằng CapCut và dytool. Ngang khi làm
được đủ các bước, không phải mở CapCut, và thời gian không lâu hơn quá 20 %.

## Chặng 2: Chất riêng — tạo mẫu edit

> Dựng đẹp một lần, thành mẫu của mình, dùng cho mọi video sau.

Kiểu mẫu của CapCut điện thoại (người dùng 2026-12-14), nhưng mẫu do chính mình làm ra. Cách dùng:
**chọn mẫu → thấy các ô trống kèm số giây → chọn video / ảnh từ máy để lấp vào → xem ngay bản hoàn chỉnh → đổi thứ tự, chọn
lại khúc trong từng ô, sửa chữ → xuất.** Không phải đụng tới dòng thời gian; muốn chỉnh sâu thì mở ra như dự án thường.

1. **Tạo từ video vừa dựng.** Bấm Tạo mẫu; đoạn video thành ô thay được, chữ thành ô gõ; nhạc, hiệu ứng, chuyển cảnh, nhịp
   cắt giữ nguyên. Bấm vào từng thứ trên hình để đổi giữa "giữ nguyên" và "thay được".
2. **Mẫu co giãn được.** Mỗi ô có luật khi video mới dài / ngắn hơn: cắt, đổi tốc độ, hoặc kéo dài theo video.
3. **Dùng mẫu.** Thả video mới vào là có bản dựng đầy đủ, sửa tiếp được như dự án thường.
4. **Mẫu nhỏ.** Không chỉ cả video: lưu riêng 1 tiêu đề, 1 đoạn mở, 1 kiểu chuyển cảnh, 1 bộ màu.
5. **Nối dytool.** Gán mẫu cho kênh thì video Reup / Create tự áp. Cửa sổ Mẫu edit hiện có nhập chung vào đây: chỉ còn 1 khái
   niệm mẫu trong cả app.
6. **Để bàn sau:** gửi mẫu cho người khác bằng 1 file; sửa mẫu thì video chưa đăng đổi theo.

**Chỗ khó:** video mới khác độ dài, khác tỉ lệ, chữ dài hơn mẫu. Cần thử với 5 video thật trước khi làm đủ.

**Chuẩn bị từ chặng 1:** dữ liệu dự án tách "nguyên liệu" khỏi "cách dựng" ngay từ đầu, để chặng 2 không phải viết lại.

## Kết quả bước 1 (2026-12-14, chưa chọn)

Mã thử: `research/editor_render/` (không thuộc app). Timeline 22,5 s 1080×1920, 4 đoạn, 5 hiệu ứng, 3 chuyển cảnh, 1 LUT; GTX 1050 Ti.
A = xem và xuất dùng chung shader; B = xuất bằng công thức FFmpeg hiện tại.

| | A | B |
|---|---|---|
| Giống khung xem (SSIM, 10 mốc) | 0,982–0,999 | 0,734–0,998 |
| Xuất 22,5 s, preset slow / veryfast | 30,6 / 10,5 s | 43,4 / 16,2 s |
| 20 đoạn (55 s) veryfast: giờ, RAM đỉnh | 24,6 s, 0,8 GB | 25,2 s, 5,4 GB |
| 80 đoạn (220 s) veryfast: giờ, RAM đỉnh | 103 s, 0,9 GB | 102 s, 7,0 GB |

Khung xem phát 60 khung / giây. B so với khung xem của A nên điểm thấp gồm cả chỗ 2 bên dùng công thức khác nhau (mắt cá, gạt) —
đó chính là loại lệch gặp phải khi giữ 2 bộ. RAM = cộng các tiến trình, B viết lại rút gọn chứ không chạy nguyên `nle.build`.
Video mẫu là hình tạo bằng máy, chưa phải cảnh quay thật.

**Dự án có sẵn trên GitHub:** ghi chú cũ "không có trình dựng web đáng dùng" không còn đúng. OpenReel (Augani/openreel-video, MIT, 6,8k sao,
v2.0.1 ngày 2026-12-12, có tiếng Việt, có mẫu edit, bản Windows) là ứng viên thật. Trở ngại: React + WebGPU, ~4.000 file TS, gần như 1 người viết, tự ghi
là Beta và chỉ kiểm hiệu năng trên macOS; mở trong trình duyệt của app Claude thì không có WebGPU, không giải mã H.265 (chưa thử trong
WebView2). Loại vì giấy phép / tình trạng: Concat (AGPL), Kdenlive, Shotcut, Olive (GPL), OpenCut (đang viết lại), opencut-classic (ngừng).

## Quyết định 2026-12-14: lấy OpenReel làm nền, tên **dytool Edit**

Người dùng: "Dùng openreel nhưng thiết kế lại sao cho giống phong cách của dytool, sửa lại tên app thành của mình". Mã ở **`D:\dytool-edit`**,
nhánh `dytool`, remote `upstream` = bản gốc v2.0.1 (chưa đẩy lên GitHub). Bản thử `research/editor_render` không dùng nữa, giữ làm số đo.

- **Lớp riêng của dytool** để còn gộp bản mới từ upstream: `apps/web/src/dytool/` (màu, phông, tiếng Việt, mặc định lần đầu) +
  `apps/web/vite-plugins/dytool-brand.ts` (đổi tên lúc dựng, gộp lời dịch, đóng gói FFmpeg wasm thay vì tải từ unpkg). Giữ `LICENSE` + `NOTICE.md`
  + dòng bản quyền ở hộp Giới thiệu (MIT bắt buộc).
- **Dựng:** `npx --no-install vite build` trong `apps/web` (Node ở `D:\dytool\tools\node`), ~70 s, ra `dist/`.
- **Đã thử trong WebView2 trên GTX 1050 Ti:** WebGPU có, mã hoá H.264 + AAC có; nhập 2 file, chèn từ khung xem nguồn, phát, xuất 16 s Full HD
  (cắt thẳng, không hiệu ứng) hết 3,7 s, giải mã sạch, không gọi ra ngoài mạng trong lúc thử.
- **Cửa sổ riêng (`dytool/edit_app.py`, 2026-12-14):** `python -m dytool.edit_app` = tiến trình riêng + máy chủ nhỏ cổng cố định 8020 (dự án nằm ở
  IndexedDB theo địa chỉ: đổi cổng là mất dự án; dữ liệu cửa sổ ở `data/edit/webview`), không import worker / store / dub. dytool chỉ bấm mở (menu chọn khu ›
  Edit, `/edit/open`); Thoát dytool thì trình edit vẫn chạy. Giao diện lấy từ `DYTOOL_EDIT_DIST` > `tools/edit` > `..\dytool-edit\apps\web\dist`.
- **Nhập video máy không giải mã được** (`apps/web/src/dytool/host.ts`, gọi trong `importMedia`): gửi sang `/host/convert/<id>` -> FFmpeg đổi H.264 crf 16, xoay đúng
  chiều, khung đều, HDR về SDR; có %, huỷ được. Video 1080p 6 giây mất 3–6 giây. Bản gốc không đụng tới.
- **Xuất:** hộp Lưu thành của Windows (`ALLOW_DOWNLOADS`). Đã thử: 4 đoạn H.265 / xoay / HDR / H.264 xoay -> 24 s Full HD, giải mã sạch. Windows đang ẩn
  đuôi file thì hộp Lưu cũng không hiện `.mp4`. Playwright nối CDP chặn mất hộp Lưu: phải ngắt trước khi bấm Xuất.
- **Lời tiếng Việt (2026-12-14, dịch lại hết):** `apps/web/src/dytool/i18n/`: `GLOSSARY.md` = bảng từ + giọng viết (thêm câu mới phải theo);
  `vi.json` = toàn bộ ~9.200 câu; `vi-manual.json` = câu chọn tay, **thắng vi.json — sửa lời thì sửa ở đây**; `patterns.json` = câu ghép `{0}`.
  Chữ upstream viết thẳng trong mã, không qua bộ dịch: `vite-plugins/dytool-i18n.ts` tự bọc lúc dựng bằng `show()` (chữ giữa thẻ, title / aria-label…,
  biến truyền vào `t()`), không sửa file gốc; chữ người dùng gõ (phụ đề, bình luận…) không bị đụng. Phím kiểu Mac ⇧⌘Z hiện thành Ctrl+Shift+Z.
  Tên file xuất giữ chữ cái khi bỏ dấu ("Video dọc mới" -> Video_doc_moi). 1 từ tiếng Anh 2 nghĩa ("Light" = Nhẹ / Sáng) thì đổi câu gốc ở 1 chỗ
  ("Light theme"). Gộp bản upstream mới: chạy `node apps/web/src/dytool/i18n/missing.mjs` để xem câu chưa có lời dịch.
  Bài học: dịch theo lô bằng AI có lúc **lệch dòng** (câu này mang lời câu khác) — dịch xong phải cho soát lại từng cặp Anh - Việt.
- **Nghe, dịch, đọc, lồng tiếng bằng dytool (2026-12-14):** Âm thanh › **Lồng tiếng** (nghe và dịch -> sửa từng câu -> chọn giọng -> đặt lời đọc, tiếng nền và phụ đề
  vào dòng thời gian, 1 lần hoàn tác; làm lại thì thay bản cũ, câu không sửa dùng lại), Âm thanh › Đọc chữ thành tiếng, Chữ & phụ đề › Phụ đề (nghe bằng card), dịch phụ đề.
  - Máy chủ: `dytool/edit_app.py` (`/host/audio`, `/host/ai/<việc>`, `/host/voices`) chạy mỗi việc nặng = 1 tiến trình `python -m dytool.edit_ai`, 1 việc / lần, Huỷ = tắt cả cây
    tiến trình; tiến trình `keep` giữ máy chủ giọng nói (3910) sống giữa các việc, đóng trình edit thì tắt theo. Không có `edit_ai.py` -> `/host/info.ai` = false, trình edit
    tự dùng cách gốc (Whisper trong cửa sổ, ElevenLabs).
  - Trình edit: `apps/web/src/dytool/dub/` (`client` gọi việc, `clip-audio` lấy tiếng đoạn, `dub-store` các bước, `timeline` đặt vào dòng thời gian, `DubPanel`, `SpeechPanel`,
    `listen`). Câu lưu theo giây của FILE GỐC nên cắt / dời đoạn sau đó vẫn đúng chỗ; danh sách câu nhớ theo dự án (localStorage).
  - Mất mạng lúc dịch: câu đã nghe vẫn giữ, có nút Dịch N câu còn trống. Đoạn đảo ngược / dừng hình / tốc độ cong: báo chưa lồng tiếng được. Giọng có sẵn dùng lần đầu thì tự thêm vào Giọng đã lưu của dytool.
  - Đo trên GTX 1050 Ti, video 12 s, 2 câu: nghe + dịch ~24 s, lồng tiếng ~85 s (tách giọng, mở giọng ~18 s, 15–26 s / câu), sửa 1 câu làm lại ~50 s. Lần dùng đầu tiên cũng vậy (~95 s). Phụ đề 13 s tiếng: 11 s.
  - Lỗi đã gặp: giọng dùng lần đầu làm đầy card 4 GB, 1 câu > 4 phút -> `voice_server.clone_prompt` tính mã giọng bằng CPU (4 s; trên card bước đó cần ~3,9 GB).
- **Trợ lý AI dùng AI của dytool, không cần API key (người dùng 2026-12-14):** Claude / Codex / Gemini CLI đã đăng nhập ở dytool; Cài, Đăng nhập, Dùng ngay trong trình edit.
  - Máy chủ: `/host/llm/chat/completions` (kiểu OpenAI) -> `dytool/edit_chat.py` gói hội thoại + danh sách lệnh + khung hình thành đề bài cho CLI, kiểm lệnh theo JSON schema, sai thì bắt AI sửa
    (≤ 3 lần) vì 1 lệnh chỉnh sửa hỏng là bỏ cả lượt. `/host/llm` = CLI nào dùng được, `/host/llm/cli/<tên>/<install|login|use>`. Bấm Dừng: trang gọi `/host/llm/stop/<X-Ask>` để tắt CLI
    (dò `is_disconnected()` sau middleware không thấy trang ngắt — CLI chạy tiếp, đã đo).
  - Trình edit: `apps/web/src/dytool/ai/` (`connection` coi máy chủ là 1 nhà cung cấp "compatible", `AiPanel`, `tools` = tên việc tiếng Việt: thêm lệnh mới cho trợ lý thì thêm tên ở đây, có bài thử).
    Có dytool: ẩn mọi ô API key và phần tạo ảnh / video bằng KieAI (dịch vụ trả phí). Không có dytool: giao diện key gốc còn nguyên.
  - `packages/agent/src/loop.ts`: lệnh chỉ ĐỌC bị từ chối thì AI đọc lỗi rồi làm tiếp (trước: bỏ cả lượt — vd nhìn khung hình lúc dòng thời gian trống).
  - Đã thử với Codex: đưa video vào + cắt + thêm chữ 26 s, tả khung hình 15 s, tách + chuyển cảnh 24 s, chậm + sáng + nhỏ dần 25 s; Dừng thì Codex tắt ngay. Chưa thử Claude / Gemini CLI, video dài.
- **Video của dytool mở thẳng trong dytool Edit, sửa xong gửi về (người dùng 2026-12-14: "Sửa lồng tiếng cũng cho vào dytool edit đi"):** hộp video / Tự kiểm tra / Thư viện Create có nút
  **Mở trong Edit**; máy không có dytool Edit thì vẫn là trình edit cũ (nle / studio).
  - `dytool/edit_link.py` = chỗ duy nhất hai bên gặp nhau: thư mục `data/edit/link/<mã>/<bản>/` (ask.json, pack/, out.mp4). Đầu file chỉ thư viện chuẩn vì `edit_app` cũng nạp.
    `<bản>` đổi khi dytool edit lại; bản do Edit gửi về giữ nguyên `<bản>` nên mở lại đúng dự án cũ. Gói quá 45 ngày tự dọn (dự án vẫn mở được, lồng tiếng lại thì tách giọng từ đầu).
  - Gói (`edit_ai open` -> `edit_link.build`): hình xuất lại KHÔNG phụ đề (chữ Trung đã che, chữ màn hình đã dịch giữ nguyên), nhạc nền / giọng gốc Demucs, từng câu đã đọc, intro / outro là đoạn riêng.
    Mở nguyên video thành phẩm khi: không có dự án edit, có mẫu edit, có timeline nle cũ, mất video gốc, video Create.
  - Trình edit: `src/dytool/link/` (`link-store` hỏi `/host/link/next` 1,5 giây / lần, dựng dự án, nhớ gói theo dự án ở localStorage; `LinkWatch` hộp tiến độ; `SendBack` nút Gửi về dytool, thay chỗ nút Sao lưu).
    Từng câu: nghe, Dịch lại (5 kiểu, kèm cách xưng hô của video), Giọng câu này, Đọc kiểu khác, Giữ tiếng gốc — dùng được cả cho video lồng tiếng ngay trong Edit. Câu chưa sửa dùng lại file đã đọc.
  - Gửi về: `/edit/return` (dytool) thay `data/edited/…`, cân -14 LUFS nếu kênh bật, chạy Tự kiểm tra, video đã duyệt về Chờ duyệt, video đã đăng / hẹn giờ thì từ chối. dytool tắt: nhận lúc mở lại.
    Dấu `edit_app.json` -> `edit_link.guard` chặn dựng lại intro / outro, xuất lại câu ở dytool ghi đè lên bản đã sửa (Edit lại thì hết chặn).
  - Đo (video 12 s, 2 câu, GTX 1050 Ti): mở 7 giây, dịch lại 1 câu 12 giây, đọc lại 1 câu 20–48 giây, gửi về 5 giây.
  - Mất so với bản tự động: phụ đề không còn tô vàng từ khoá / karaoke. Chưa thử video thật dài, nhiều nhân vật, video có chữ màn hình đã dịch.
- **Hai app gắn chặt hơn (người dùng 2026-12-14: "Làm hết cả 3 nhóm"):**
  - *Vòng sửa:* gửi về xong nút thành **Duyệt trong dytool** (mở đúng video); danh sách video có nhãn Đang sửa / Đã sửa tay; dytool đã edit lại sau khi mở thì hỏi trước khi đè.
  - *Video vừa tải* mở được trong Edit để tự dựng (cột `videos.hand`, luồng tự edit bỏ qua). Dự án tạo từ đầu có nút **Gửi vào kênh** (`link/ChannelMenu`, `/host/link/new`):
    thành video mới `source='edit'`, mã 13 số, gửi lần sau thay chính nó. `data/edit/link/channels.json` = kênh + đồ của kênh, dytool ghi lại sau mỗi POST.
  - *Card đồ hoạ:* `dytool/gpu.py` `hold(việc)` khoá `data/edit/gpu.lock` theo TỪNG BƯỚC (tách giọng, 1 câu đọc, xoá chữ, phóng to), trình edit được chen trước. Bước nặng mới dùng card thì bọc `gpu.hold`.
  - *Đồ của kênh:* mở video của kênh thì logo nằm trong Tư liệu; chưa có câu lồng tiếng thì lấy giọng, nhịp đọc, tiếng gốc, phụ đề của kênh; dịch theo bảng tên riêng + giọng văn của kênh (`edit_link.wording`).
- **Mẫu của kênh (2026-12-14):** 1 loại mẫu, dựng bằng chính dytool Edit. Lưu ở `data/edit/templates/<mã>/` (`dytool/edit_tpl.py`), giao diện ở khu Mẫu dự án (`src/dytool/template/`).
  - `template.ts` (hàm thuần, có bài thử): `capture` lấy mọi thứ QUANH video chính (không lấy video, câu lồng tiếng, phụ đề, intro / outro dytool tự làm), neo theo đầu / cuối / cả video; `apply` đặt quanh
    video khác, dài ngắn gì cũng được (nhạc lặp, chữ cuối bám cuối); kiểu phụ đề + màu / hiệu ứng của video chính đi theo mẫu. Mọi thứ mẫu đặt vào có id `tpl-…` -> áp mẫu khác thì thay, không chồng. 1 lần hoàn tác.
  - Kênh: cài đặt `edit_tpl` (thắng `tpl` cũ; mẫu có đoạn mở / kết thì bỏ intro / outro tự động). `worker._put_template` sau edit, trước Tự kiểm tra -> `edit_render.put_on`: Edge ẩn mở `/?auto=<mã>/<bản>`,
    trang tự mở video, áp mẫu, xuất, gửi về (dấu có `auto` = mã mẫu nên không hiện Đã sửa tay). Lỗi -> giữ bản không mẫu + cảnh báo nhật ký. dytool dựng lại bản edit (đổi chữ intro…) thì `nle.after_pipeline` áp lại mẫu.
  - Đo: video 12–17 s mất ~13 s. Chưa thử: video dài, mẫu nhiều hiệu ứng, máy không có Edge lẫn Chrome (báo lỗi, video vẫn dùng được).
  - Mẫu chưa mang theo: mặt nạ, khung hình chính sau 5 giây đầu của video chính, đoạn B-roll lấy từ chính video đó.
- **Phông:** Be Vietnam Pro có trong danh sách phông chữ, không cần mạng (`dytool/fonts.css`). Phông khác trong danh sách vẫn tải từ Google lần đầu dùng.
- **Chưa được:** mặt nạ người. Kéo thả từ kho vào dòng thời gian chưa kiểm được bằng máy. Chữ mẫu trong
  mẫu tiêu đề ("Your Title") còn tiếng Anh.

**Nối với dytool:** app có cổng `window.openreel` (`apps/web/src/types/global.d.ts`): nhận file theo đường dẫn, giải mã / tạo bản nhẹ / xuất bằng FFmpeg ngoài.
dytool đóng vai máy chủ phía sau: (1) H.265 + hộp Lưu (xong); (2) mở video Reup / Create thành dự án (xong); (3) lồng tiếng, phụ đề (xong), xoá chữ là nút trong trình edit; (4) gửi về kênh, Chờ duyệt (xong). Trình edit vẫn chạy được khi không có dytool đứng sau.

## Chưa làm
Nhiều máy quay, HDR, kho nhạc / mẫu trực tuyến, cộng tác, đồng bộ đám mây, ra lệnh bằng lời. Ý "giữ phím khi thấy đoạn hay"
để thử trong 1B; hợp thì giữ.

## Chưa kiểm tra
File quay thật từ điện thoại (mới thử bằng video giả lập 1080p: H.265, HLG, xoay 90°, khung không đều; trên trình edit cũ bản xem nhẹ tạo ~1 giây
cho mỗi 10 giây video, tua 3–16 ms). Lồng tiếng mới thử với video 12–13 giây, 1 đoạn; chưa thử video dài, nhiều đoạn, đổi tốc độ. Nút dịch phụ đề chưa bấm thử trong cửa sổ.
