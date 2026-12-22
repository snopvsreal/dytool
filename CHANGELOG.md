# Có gì mới

Mọi thay đổi đáng chú ý của dytool. Tải bản cài ở trang
[Releases](https://github.com/snopvsreal/dytool/releases) — từ 0.3.2 trở đi app tự báo và tự cài bản mới
(Cài đặt › Cập nhật).

Ký hiệu: ✨ mới · 🎨 giao diện · 🛠️ sửa lỗi · ⚡ nhanh hơn

---

## [0.15.0] — 2026-12-23

**API giọng nói làm được nhiều việc hơn: bài dài, nhiều giọng, lồng tiếng video, nối với AI**

- ✨ Giọng nói › **API** có ô đọc thử, bảng Hoạt động (nghe, tải, làm lại, huỷ) và ví dụ chép là chạy.
- ✨ API: **việc nền** cho bài dài tới 100.000 ký tự, tắt app mở lại vẫn làm tiếp; kèm mốc từng từ và phụ đề SRT.
- ✨ API: đọc **hàng loạt nhiều giọng** (ghép được thành hội thoại), đổi giọng 1 file, tách giọng khỏi nhạc.
- ✨ API: **lồng tiếng video** tiếng Trung sang tiếng Việt, kèm phụ đề. Việc này chạy lâu, nhất là trên card yếu.
- ✨ **Claude Code, Codex và AI khác** dùng được giọng của dytool qua MCP: chép lệnh ở Giọng nói › API › Kết nối.
- ✨ App chỉ hỗ trợ **ElevenLabs** mà cho đổi địa chỉ máy chủ thì trỏ được về dytool, đọc bằng giọng đã lưu trên máy bạn.
- ✨ **Webhook** có chữ ký: việc xong, lỗi hay bị huỷ thì dytool tự báo cho app của bạn.
- ✨ Mỗi khoá API bật / tắt riêng từng quyền. Khoá đang dùng vẫn đủ quyền như cũ.

## [0.14.0] — 2026-12-23

**Khung thông báo, Antigravity thay Gemini, giọng đọc không còn nuốt câu**

- ✨ **Khung thông báo** ở góc dưới bên phải: đăng nhập xong hay chưa được, video edit / đăng / tạo xong hoặc lỗi, Douyin đòi xác
  minh… đều hiện thành thẻ, bấm **Mở** để tới đúng chỗ. Đổi trang thẻ vẫn còn, tin trùng gộp lại.
- ✨ **Antigravity CLI thay Gemini CLI** — Google đã khoá Gemini CLI với tài khoản cá nhân. Ai đang dùng Gemini: vào
  **Tài khoản › AI**, bấm **Cài** rồi **Đăng nhập** ở dòng Antigravity.
- ✨ Đăng nhập Antigravity ngay trong khung bên phải, như ElevenLabs và Hugging Face.
- ✨ Giọng nói › **API**: app khác trên máy (hoặc trong mạng nhà) gọi được giọng của dytool, theo kiểu API của OpenAI.
- ✨ Giọng nói: chọn **kiểu đọc** Thong thả hoặc Liền mạch, nhớ riêng cho từng giọng.
- 🛠️ Giọng nói: đoạn tiếng Việt dài không còn bị **nuốt câu**, ngắt nghỉ đúng ở dấu câu.
- 🛠️ Giọng nói: số 24, 34, 24h đọc là "mươi bốn" thay vì "mươi tứ"; đọc đúng các chữ BTC, ETH, ETF, RSI, EMA, USDT.
- 🎨 Trang Tài khoản có logo của từng AI, ElevenLabs và Hugging Face.

## [0.13.2] — 2026-12-22

**Sửa lỗi đăng nhập Hugging Face**

- 🛠️ Đăng nhập Hugging Face: hết kẹt ở bước **"Cấp quyền cho dytool"**. Hugging Face đổi ô nhập mã thành 8 ô rời nên tool
  không điền được; giờ tool tự điền mã rồi bấm Continue và Authorize.
- 🛠️ Tài khoản Hugging Face có tham gia tổ chức: tool tự chọn không cấp quyền vào tổ chức nào.
- 🎨 Quá 30 giây tool chưa tự bấm được thì thanh tiến trình hiện mã để bạn tự nhập.

## [0.13.1] — 2026-12-22

**Sửa lỗi trình cài**

- 🛠️ Trình cài: hết lỗi **"Cài thư viện lỗi (mã -196608)"** khi bấm Đổi… rồi chọn thẳng gốc ổ đĩa (ví dụ `D:\`) — đường dẫn
  bị ghi thiếu dấu gạch chéo nên tệp chép một nơi, bước cài thư viện tìm một nơi khác.
- 🛠️ Trình cài: bước cài thư viện hỏng ngay từ đầu thì hiện luôn lý do, không chỉ mã số.
- 🎨 Trình cài: dòng giới thiệu ở màn đầu không còn bị ô thư mục che mất chữ.

## [0.13.0] — 2026-12-16

**dytool thành một app multimedia liền mạch**

- ✨ Create: tạo nhiều bài toán một lúc thành 1 **lô** — bảng đề / đáp án / trạng thái, xem từng video, đổi đề (giữ đề cũ),
  dựng lại, thêm bài, lưu mọi video đã xong vào 1 thư mục.
- ✨ Create: **Bộ nhận diện** — mỗi bộ có giọng, tên kênh in mờ, câu kết, hashtag, màu nhấn; video nhớ bộ lúc tạo.
- ✨ Create: **Gửi vào kênh…** — đưa video tự tạo (hoặc cả lô) vào Chờ duyệt của một kênh, kèm caption và cover của Create;
  bạn vẫn duyệt trước khi đăng. Mỗi bản chỉ vào 1 kênh 1 lần, có danh sách đã gửi kèm trạng thái.
- ✨ Create: mẫu **Quần áo · giày dép** — thả ảnh sản phẩm, AI nhận ra loại (áo, quần, váy, áo khoác, giày, dép, túi,
  phụ kiện), soi đúng chỗ của loại đó (giày: mũi, thân, cổ, dây, đế, gót…), đặt điểm chi tiết và **gợi ý mẫu hợp nhất**; bạn
  điền giá / size / ưu đãi. 6 mẫu dùng cho mọi sản phẩm, mỗi mẫu 1 kiểu riêng: **Tối giản, Sale sôi động, Sang trọng, Đường
  phố, Tạp chí, Soi kỹ thuật** — lời đọc viết theo giọng của mẫu, đổi mẫu thì bấm **AI viết lại lời**. Chuyển động mượt: phóng
  vào chi tiết rồi đẩy máy chậm, sóng lan quanh điểm, nhãn lộ dần, giá đếm số chạy lên, nút mua có vệt sáng. **Lưu mẫu riêng**
  để dùng lại.
- ✨ Create: mẫu **Biểu đồ** và **Xếp hạng** — dán bảng số liệu từ Excel / Sheets, app tự viết lời đọc và vẽ biểu đồ
  chuyển động (không cần AI), xem bảng đã đọc trước khi dựng.
- 🎨 Create: dán đề toán vào ô bắt đầu thì app nhận ra ngay ("Bài toán · Giải phương trình"), bấm Theo mô tả nếu hiểu sai.

- ✨ Create › Theo mô tả: AI dùng **bộ 23 khối dựng sẵn** (tiêu đề đập, chữ hiện từng từ, số đếm chạy, vòng phần trăm,
  biểu đồ, khoanh / tô chữ, màn kết có nút theo dõi, tin nhắn, thông báo điện thoại…) theo phông và màu của kênh — video đẹp,
  đều tay hơn tự vẽ.
- ⚡ Create: dựng xong là xem và tua ngay trong app, không chờ xuất MP4 — đổi lời 1 cảnh còn khoảng 1 phút (trước hơn 6 phút).
  MP4 chỉ xuất khi bấm Lưu video / Mở trong Edit, đúng bản đang xem; bản đã xuất thì làm ngay.

- ⚡ Trình duyệt trong khung bên phải chạy trực tiếp, không chiếu ảnh (muốn về cách cũ: Cài đặt › Gỡ lỗi);
  link mở tab mới thành tab của khung, phím tắt Ctrl+T / W / L / Tab / 1–9 dùng được trong trang;
  đăng nhập, hộp xin quyền, toàn màn hình chạy ngay trong khung; đăng bài tự động không chen vào trang đang xem.
- 🎨 Hộp xin quyền, hộp nhắc, tìm trong trang và danh sách tải xuống của trình duyệt vẽ theo dytool, bằng tiếng Việt; gõ không dấu vẫn tìm ra chữ có dấu.
- 🎨 Menu chuột phải trong trang web theo kiểu dytool: mở liên kết ở tab mới, lưu / chép ảnh, chép, dán, tìm trên Google; mục "Menu đầy đủ" mở menu gốc.
- 🐛 Mở trình duyệt không còn nháy biểu tượng no1tdBrowser dưới thanh tác vụ.
- ✨ **Trang chủ mới**: mở app là vào đây, một màn riêng với 3 chức năng chính Reup, Create, Edit.
- ✨ **Edit nằm ngay trong dytool**: không còn mở cửa sổ riêng. Sang trang khác thì dự án và video đang xuất vẫn chạy tiếp. Dự án cũ tự chuyển vào lần đầu mở Edit.
- 🎨 **Mỗi chức năng một menu riêng**: Reup và Create chỉ hiện mục của mình, cùng nhóm Dùng chung (Giọng nói, Tài khoản, Trình duyệt). Edit chỉ còn biểu tượng dytool ở góc và thanh menu riêng trên cùng. Bấm biểu tượng để về Trang chủ.
- 🎨 Mục Hôm nay của Reup đổi tên thành **Tổng quan**, hình ngôi nhà, giống mục Tổng quan của Create.
- ✨ **Thanh trạng thái dưới đáy, chung cho cả app**: không có gì thì ghi "Đang rảnh", chức năng nào có việc thì hiện việc đó, tới đâu, mất bao lâu. Bấm vào thì hiện hết việc của Reup, Create, Edit, Giọng nói, xem từng bước hoặc dừng được. Công tắc Chạy tự động cũng nằm ở đây, kèm số video chờ tải, chờ edit, chờ duyệt.
- 🐛 **Cửa sổ không còn tự phóng to / thu lại** khi bấm nhanh nút Quay lại, Tới. Giữ chuột ở thanh dưới không còn kéo cả app. Nút Quay lại của trình duyệt đổi sang mũi tên ← → để khỏi lẫn với ‹ › của dytool.
- 🎨 **Khung Hoạt động vẽ lại**: app nào có việc hiện đủ từng bước, app rảnh gom gọn một chỗ. Nhật ký gom theo ngày, lọc riêng lỗi và cảnh báo, giữ 150 dòng. Cập nhật ghi rõ từ bản nào lên bản nào.
- 🎨 **Create thiết kế lại**: chỉ còn hai mục Tạo video và Thư viện. Trang đầu là một ô để gõ chủ đề, kèm các mẫu bấm là dùng. Mỗi video có một màn riêng: trò chuyện với AI, kịch bản từng cảnh và video nằm cạnh nhau.
- ✨ **Sửa video bằng cách nhắn**: chọn một cảnh rồi nhắn thì chỉ cảnh đó đổi. Hỏi thì AI trả lời, không tự sửa. Mỗi lần dựng là một bản, về lại bản nào cũng được.
- ✨ **Create làm video về mọi chủ đề, không chỉ toán**: gõ một câu hỏi hay mô tả, AI soạn kịch bản từng cảnh kèm nguồn của từng dữ kiện, bạn sửa rồi bấm Dựng video. Chọn được cách kể (đoán qua manh mối, tìm lỗi sai, chọn A hay B, kể chuyện…), phong cách hình, độ dài. Các dạng toán cũ giữ nguyên, nằm trong hàng mẫu.
- ✨ Ý tưởng AI ngoài các dạng toán giờ bấm Tạo video được luôn.
- ✨ Mở tab bên phải ngay trong Edit: trình duyệt, nhật ký, cài đặt kênh nằm cạnh dự án đang dựng.
- 🎨 Edit cùng kiểu với phần còn lại: cột công cụ, màn bắt đầu, thanh trạng thái.
- 🛠️ Phần trăm lúc xuất video trong Edit luôn hiện 100% ở danh sách việc nền.
- ✨ **Ẩn mục không dùng** ở Cài đặt › Chung › Chức năng. Ẩn Reup thì lời nhắc Douyin, Chạy tự động cũng ẩn theo; kênh và video vẫn giữ nguyên.
- ✨ **Lồng tiếng video không cần kênh**: chọn *Không theo kênh* là dịch, lồng tiếng và làm phụ đề ngay.
- ⚡ **Mở app là dùng ngay**: bỏ màn hình khởi động, không nạp sẵn giọng nói. Giọng nói chỉ bật ở lần đọc / lồng tiếng đầu tiên và tự tắt khi rảnh.
- 🎨 Hướng dẫn › Bắt đầu chia phần dùng chung và phần của Reup.

---

## [0.12.0] — 2026-12-14

**dytool Edit — trình edit video đầy đủ, nối thẳng với dytool**

- ✨ **dytool Edit**: trình edit nhiều lớp trong cửa sổ riêng, chạy được cả khi dytool đang tắt. Bấm chữ **dytool** ở góc trên trái › **dytool Edit**, hoặc bấm **Mở trong Edit** ở một video. Hình, tiếng nền, từng câu lồng tiếng và phụ đề nằm sẵn trên dòng thời gian.
- ✨ **Sửa từng câu lồng tiếng**, đọc văn bản, phụ đề, dịch phụ đề và lồng tiếng cho video bất kỳ bằng giọng đã lưu ở dytool. Trợ lý AI dùng tài khoản AI đã đăng nhập ở dytool.
- ✨ **Gửi về dytool / Gửi vào kênh**: dựng xong bấm một nút, video vào Chờ duyệt.
- ✨ **Mẫu của kênh**: lưu một dự án thành mẫu rồi gán cho kênh — video nào của kênh edit xong cũng tự có logo, chữ, nhạc, đoạn mở và kết trong mẫu.
- ✨ **Sao lưu gồm cả dự án và mẫu của dytool Edit** (kèm video, ảnh, tiếng của dự án; file trên 200 MB thì không kèm và được báo tên).
- 🛠️ Nút Nhật ký ở trang Cài đặt kênh không còn bị cắt chữ khi cửa sổ hẹp.

dytool Edit dựa trên [OpenReel Video](https://github.com/Augani/openreel-video) (giấy phép MIT).

---

## [0.11.2] — 2026-12-13

**Trình duyệt mang tên no1tdBrowser, có trang chủ riêng**

- ✨ **Trang chủ mới `chrome://no1td`**: ô tìm Google và lối tắt tới Facebook, Business Suite, TikTok Studio, YouTube Studio, Douyin, Gmail, Google Dịch, trang kiểm tra IP và dấu vân tay… Tự theo chế độ sáng / tối. Mở hồ sơ (cửa sổ riêng hay trong app) hoặc bấm **+** › **Trang mới** là vào trang này.
- 🎨 **Trình duyệt đổi tên thành no1tdBrowser** trong app, trên tiêu đề cửa sổ và trong Task Manager. Tiêu đề cửa sổ không còn kèm tên mẫu máy của hồ sơ.
- 🛠️ Hồ sơ trình duyệt, proxy và tiện ích đang có tự chuyển sang thư mục mới khi mở app, không cần tạo lại.

Nhân trình duyệt dựa trên [ShardBrowser](https://github.com/ProxyShard/ShardBrowser) (giấy phép MIT).

---

## [0.11.1] — 2026-12-12

**Nhân bản giọng từ video quay bất kỳ, kể cả video lớn**

- ✨ **Nhân bản giọng nhận thẳng video tới 4 GB** (trước: tối đa 25 MB). dytool chỉ lấy phần tiếng; file dài hơn 30 giây thì tự chọn một đoạn có tiếng nói (tối đa 15 giây, trong 10 phút đầu) và tự nghe ra lời. "Thay đoạn mẫu" của giọng đã lưu cũng vậy.
- 🛠️ Nhân bản giọng lỗi thì lý do hiện ngay trong hộp Giọng mới, giữ lại ở đó và có trong Nhật ký — trước đây thông báo bị hộp che mất nên trông như không có gì xảy ra.
- 🛠️ Tên giọng bị trùng được báo trước khi xử lý file.

---

## [0.11.0] — 2026-12-12

**dytool Create — tự dựng video toán · giao diện kiểu Claude, trình duyệt ngay trong app · trang Giọng nói làm lại · G-OmniVoice**

- ✨ **dytool Create** — khu riêng để tự dựng video, tách hẳn khỏi Reup (chỉ dùng chung tài khoản). Bấm chữ **dytool** ở góc trên trái để chuyển khu. Có Tổng quan, Ý tưởng (trò chuyện với AI để nghĩ ý tưởng video), Tạo video, Thư viện, Dạng bài, Cài đặt video.
- ✨ **Video toán tư duy**: tìm quy luật dãy số, tính nhẩm, hình khối, bài toán đố — đề và đáp án do máy tính, kiểm tra lại bằng cách khác; giọng đọc, đếm ngược "Hết giờ!", lời giải hiện theo giọng.
- ✨ **Giải toán hoạt họa**: phương trình, bất phương trình (có trục số), hằng đẳng thức, rút gọn phân thức, tìm giá trị nhỏ nhất / lớn nhất, phương trình chứa ẩn ở mẫu, kiểu "Tìm chỗ sai" — công thức biến hình từng bước. Gõ hoặc dán ảnh đề có sẵn, sửa từng bước trước khi dựng; mã đề để tạo lại đúng đề đó.
- ✨ **Bảng bên phải kiểu Claude**: video, Cài đặt kênh, Chạy tự động, nhật ký, cập nhật mở thành tab cạnh trang, không che trang. Kéo để đổi rộng, mở rộng / ẩn, nút **+** mở tab mới.
- ✨ **Trình duyệt ngay trong app**: link Douyin / Facebook / TikTok mở trong tab bên phải bằng đúng hồ sơ trình duyệt của tài khoản; đăng nhập Facebook / TikTok / Douyin / ElevenLabs cũng diễn ra ở đây. Captcha Douyin hiện thanh dịch câu hỏi ngay trên tab. Đăng nhập Google bằng passkey dùng hộp Windows Hello.
- ✨ **Trang Giọng nói làm lại**: Trang chủ, Đọc (khung soạn + thanh phát có sóng âm thật), đọc nhiều dòng, sách, truyện, đổi giọng, lồng tiếng video, giọng → chữ; Kho giọng / phát âm / lịch sử dạng danh sách + chi tiết; máy chủ tắt vẫn xem được kho và tự bật khi cần đọc.
- ✨ **ElevenLabs kiểu Voice Library**: tìm, lọc, sắp xếp, giọng thịnh hành, cuộn tải thêm; xem giọng mặc định không cần đăng nhập.
- ✨ **Model giọng đọc G-OmniVoice** (tinh chỉnh tiếng Việt, tuỳ chọn) ở Giọng nói › Máy chủ — mặc định vẫn OmniVoice. Nút **Đăng nhập Hugging Face** tự lấy quyền tải và đồng ý điều khoản model.
- 🎨 **Mọi tài khoản ở trang Tài khoản**: Douyin, Facebook, TikTok, AI (Claude / Codex / Gemini CLI), ElevenLabs, Hugging Face. Cài đặt gọn còn Chung · Dữ liệu · Ứng dụng; cài đặt giọng nói nằm ở Giọng nói › Máy chủ.
- 🎨 Cài đặt kênh thành trang riêng (Video · Cài đặt); ghim kênh lên menu trái; khung Hoạt động gộp Đang chạy · Nhật ký · Cập nhật; menu trái và thanh trên làm lại, icon app mới.
- 🛠️ Nghe mẫu giọng dài hơn 4 giây không còn bị cắt giữa chừng; câu rất ngắn ("Chào mừng") không còn bị đọc thêm tiếng lạ.
- 🛠️ Tự lưu tab Edit & lồng tiếng của Cài đặt kênh không còn báo lỗi; mới mở app bấm trang không còn chậm; menu chọn khu bấm nhiều lần vẫn mở.
- ⚡ Bỏ hiệu ứng vạch chạy làm WebView tốn CPU lúc đứng yên — bấm đâu cũng phản hồi nhanh hơn.

---

## [0.10.0] — 2026-12-05

**Giọng nói làm được hết việc của VoiceStudio · ElevenLabs: đăng nhập lấy key, nghe & lưu preview · soát toàn app**

- ✨ **Nhập giọng từ link video** (Giọng nói › Giọng đã lưu): dán 1 link, chọn đoạn 5–15 giây, bỏ nhạc nền nếu cần, nghe lại rồi lưu thành giọng — chỉ dùng cho video của bạn hoặc giọng đã được cho phép (có ô xác nhận).
- ✨ **Sách nói & truyện** (Giọng nói): đọc văn bản dài (TXT, EPUB, SRT) theo từng chương, dừng / đọc tiếp được; truyện nhiều giọng dạng "Nhân vật: lời", mỗi nhân vật 1 giọng.
- ✨ **ElevenLabs** (Giọng nói › Giọng đã lưu › ElevenLabs): nghe thử giọng trong tài khoản và thư viện cộng đồng. Ở Thư viện cộng đồng, nút **Lưu preview** cạnh ▶ lưu đoạn nghe thử thành MP3 (giữ nguyên file gốc) hoặc WAV. Giọng do chính tài khoản bạn tạo tải được bản nghe thử và bản ghi mẫu.
- ✨ **Đăng nhập ElevenLabs** ở Cài đặt › AI & giọng nói: bạn tự đăng nhập trong cửa sổ mở ra, dytool tự tạo và lưu API key (chỉ quyền đọc giọng); vẫn dán key tay được.
- ✨ Tìm kiếm không cần gõ dấu: "meo" ra "mèo" (trang Video, trang kênh, hộp Tìm).
- 🛠️ Trình edit: chữ bị lật không còn biến mất khi Dựng thử / Xuất; đoạn có mặt nạ giữ độ mờ và hiện / ẩn dần; cắt rồi thêm chuyển cảnh không còn lỗi; ẩn track chính không mất tiếng; không xuất 2 lần cùng lúc.
- 🛠️ Trang Video: tìm khi đang chọn "Mọi kênh" không còn lỗi; khung giờ đăng sai (25:00…) báo lỗi thay vì lưu rồi làm hỏng trang kênh.
- 🛠️ Edit: video không có tiếng / file không phải video báo lỗi rõ ràng; Whisper lặp chữ không còn làm phụ đề lặp; lồng tiếng khi máy chủ giọng nói đang tắt thì tự bật và chờ.
- 🛠️ Trình duyệt mở chậm lần đầu (hồ sơ mới) không còn làm hỏng việc đăng nhập.
- 🛠️ Nguồn kiểu Kênh kiểm tra link ngay lúc thêm; proxy kiểm tra song song (nhanh hơn ~4 lần), lỗi báo tiếng Việt; Điện thoại báo đúng khi cổng bị chiếm; sao lưu / khôi phục, dung lượng, cập nhật sửa nhiều lỗi nhỏ.
- 🎨 Khổ điện thoại: bảng video cuộn ngang, không còn ép mất cột; trang Hôm nay vừa khung 1280×720; trang Giọng nói không còn ghi "Đang tắt" khi máy chủ đang bận.

---

## [0.9.5] — 2026-12-04

**Dọn dung lượng**

- ✨ **Cài đặt › Dung lượng**: xem dytool đang chiếm bao nhiêu ổ đĩa và dọn những thứ xoá được — model Whisper medium không dùng khi lồng tiếng (~1,5 GB), bộ nhớ đệm của hồ sơ trình duyệt (vẫn giữ đăng nhập), thùng rác hồ sơ trình duyệt, file FFmpeg thừa, bộ nhớ tạm npm, bản sao dữ liệu cũ. Chọn mục rồi bấm Dọn — thường lấy lại được 3–4 GB.

---

## [0.9.4] — 2026-12-04

**Soát giao diện: không còn chỗ bị cắt, chữ thống nhất**

- 🎨 **Hộp xem video**: khung video tự co theo hộp — hàng nút Chặn tác giả / Xoá luôn thấy đủ, cả ở cửa sổ nhỏ; video căn giữa.
- 🎨 **Trang Video / trang kênh ở cửa sổ nhỏ**: thấy được nhiều video hơn (dòng gọn hơn, tiêu đề cột Like 2 dòng), tên video còn nhiều chỗ hơn, giờ lịch hiện đủ ngày, dải tab mờ dần ở mép = còn tab phía sau.
- 🎨 **Lịch đăng**: tên video 2 dòng, khung "Chưa xếp lịch" thu gọn khi trống, bỏ chữ in hoa nhỏ.
- 🎨 Cài đặt kênh: ô của intro / outro / tô vàng từng từ mờ đi khi phần đó đang tắt; ô chọn đoạn mở đầu không còn bị cắt chữ.
- 🎨 Cài đặt › AI: 3 thẻ Claude / Codex / Gemini thẳng hàng. Cài đặt › Giọng nói hiện "Đang chạy" khi máy chủ đang chạy (trước luôn "Bật ngay").
- 🎨 Chữ thống nhất: "Đã hẹn giờ" → "Đã lên lịch" ở mọi chỗ; nút "Làm" (Trình duyệt) → "Áp dụng"; "Business Suite" → "Mở Meta Business Suite".
- 🎨 Trình edit: chữ phụ sáng hơn, dễ đọc trên nền tối.

---

## [0.9.3] — 2026-12-04

**Sửa lỗi đăng Facebook**

- 🛠️ **Đăng Facebook không còn kẹt sau bước điền mô tả** ("Locator.click: Timeout 120000ms exceeded" ở "Chi tiết về thước phim"): bước bấm ra ngoài để đóng gợi ý #hashtag giờ chỉ chờ vài giây, bị che thì bấm cách khác, vẫn không được thì đăng tiếp.

---

## [0.9.2] — 2026-12-04

**Bấm đâu cũng thấy đã bấm**

- 🎨 **Mọi nút có hiệu ứng khi nhấn** (lún xuống), mục menu / chip lọc / tab / ô video cũng vậy.
- 🎨 **Đang chờ app trả lời**: nút vừa bấm hiện vòng quay và không bấm lặp được; chờ lâu thì có vạch chạy trên đầu cửa sổ.
- ✨ **Quét nguồn báo ngay** "Đang quét nguồn …" (hoặc "Đã xếp hàng…" khi app đang bận việc khác), không tải lại trang kênh.

---

## [0.9.1] — 2026-12-04

**Chuyển chỗ cài · gói gọn mọi thứ trong 1 thư mục · cập nhật hỏi GitHub trước**

- ✨ **Chuyển chỗ cài**: máy đã cài dytool, mở trình cài, bấm Đổi… chọn thư mục khác (ổ khác cũng được) → trình cài tắt app, chuyển cả app lẫn dữ liệu, kênh, tài khoản, model sang chỗ mới, sửa lối tắt + mục gỡ cài. Khác ổ thì chép xong hết mới xoá bản cũ.
- ✨ **Mọi thứ nằm trong 1 thư mục cài**: Python, uv, bộ nhớ tạm, model Whisper / Demucs / nhận giọng giờ ở trong thư mục dytool, không rải ra AppData / thư mục người dùng. Bản cài cũ tự chép những thứ đó vào lúc mở app (bản ngoài không bị xoá).
- ⚡ **Kiểm tra cập nhật hỏi thẳng GitHub trước**, chỉ khi GitHub giới hạn lượt / lỗi mới hỏi máy chủ dự phòng.
- 🛠️ Trình cài: mục "Model AI nghe và đọc chữ" không còn báo cần tải khi máy đã có; máy đủ mọi thứ thì ghi "Không cần tải thêm".

---

## [0.9.0] — 2026-12-04

**Trình edit kiểu CapCut · lồng tiếng đè giữ giọng gốc · phụ đề ngắt chuẩn hơn · cover Facebook**

- ✨ **Trình edit kiểu CapCut** (nút Trình edit trong hộp xem video, mọi video đã edit): cắt / tách / ghép đoạn, tốc độ, đảo ngược, khung hình chính, hiệu ứng vào / ra, chỉnh màu, chữ (8 phông), sticker, chuyển cảnh, nhạc, dừng hình, tách tiếng, đọc chữ thành giọng; hoàn tác / làm lại, phím tắt như CapCut. Câu lồng tiếng, phụ đề, intro / outro của bản tự động vẫn sửa được ngay trên dòng thời gian. Dựng thử nhanh rồi Xuất.
- ✨ **Lồng tiếng đè (mặc định)**: giọng gốc nhân vật vẫn nghe nhỏ phía sau giọng Việt (−16 dB, chỉnh được), ngoài lúc giọng Việt đọc thì to như gốc — giữ tiếng cười, khóc, cảm xúc. Chọn "Bỏ hẳn" ở Cài đặt kênh › Edit & lồng tiếng nếu muốn như cũ.
- ✨ **Phụ đề ngắt câu chuẩn hơn**: chia theo cả câu — không cắt đôi từ ghép ("bố / mẹ"), không tách giữa số ("sáu trăm / tám mươi"), không để cụm quá ngắn chớp qua.
- ✨ **Phụ đề tránh đè mặt người**: câu nào đè lên mặt thì tự dời lên / xuống (tắt ở Cài đặt kênh).
- ✨ Lồng tiếng: tiếng cười / khóc ("hu hu", "ha ha") không bị đọc thành chữ; xưng hô theo giới tính người nói; số viết bằng chữ số trên phụ đề; từ nước ngoài / viết tắt (TikTok, KPI…) đọc kiểu Việt; câu máy nghe lại chưa khớp được đọc lại tới 3 lần.
- ✨ **Cover Facebook chạy được trên Facebook thật**: đặt ảnh cover vào mục Hình thu nhỏ của thước phim (bật ở Cài đặt kênh › Cover).
- 🛠️ Chấm "máy nghe lại" không còn chấm oan câu có số (chữ số vs chữ viết).

---

## [0.8.2] — 2026-12-04

**Mỗi nhân vật 1 giọng riêng · thêm 14 giọng tiếng Việt (6 giọng nữ)**

- ✨ **Mỗi nhân vật 1 giọng lồng tiếng riêng**: dytool nhận ra ai đang nói theo giọng gốc (model CAM++ 28 MB, tự tải lần đầu) — video nhiều người cùng giới không còn chung 1 giọng. Mỗi giới tối đa 3 giọng (Nam, Nam 2, Nam 3, Nữ, Nữ 2, Nữ 3); giọng phụ tự thiết kế khác giọng chính, hoặc chọn giọng đã lưu ở Cài đặt kênh › Edit & lồng tiếng. Người nói ít (< 3 giây) dùng giọng chính. Tắt ở Cài đặt kênh hoặc Cài đặt riêng của video.
- ✨ Xem lại bản edit: đổi giọng từng câu giữa Nam / Nam 2 / Nam 3 / Nữ / Nữ 2 / Nữ 3; khối trên dòng thời gian tô màu theo nhân vật.
- ✨ **Thư viện giọng có sẵn 25 → 39 giọng (17 giọng nữ)**: thêm 3 giọng VieNeu-TTS (Anh Khôi, Minh Quân Pro, Mạnh Dũng), 10 giọng mẫu Supertonic 3 (5 nữ, 5 nam) và 1 giọng nữ VAIS-1000. Lọc theo nguồn ở Giọng nói › Giọng đã lưu. Video dùng giọng Supertonic nên bật nhãn "nội dung AI" khi đăng (điều kiện giấy phép).

---

## [0.8.1] — 2026-12-04

**Video nét hơn, tự kiểm tra trước khi duyệt, mở đầu bằng cao trào**

- ✨ **Phóng to bằng AI (Real-ESRGAN)**: video gốc 576p / 720p được vẽ lại chi tiết rồi xuất 1080×1920 — nét thật chứ không chỉ làm nét giả. Ảnh cover cũng được phóng to. Cần card NVIDIA (GTX 1050 Ti: khoảng 0,7 giây / khung); không có GPU thì làm nét như cũ. Tắt ở Cài đặt kênh › Edit & lồng tiếng. Model 10 MB tự tải lần đầu.
- ✨ **Tự kiểm tra bản cuối** trước khi vào Chờ duyệt: video không tiếng / hình tiếng lệch, đoạn đen, hình đứng yên, tiếng quá nhỏ / quá to / vỡ tiếng, chữ Trung còn sót, câu lồng tiếng máy nghe lại không khớp. Hộp xem video hiện "ổn" hoặc "N chỗ nên xem" kèm mốc giờ — bấm là tua tới đúng chỗ.
- ✨ **Chất lượng xuất cao hơn**: luôn xuất 1080×1920, nén ít mất chi tiết hơn (crf 18, slow), tiếng AAC 192 kbps. Xuất lâu hơn và file nặng hơn (~3–4 lần).
- ✨ **Phụ đề tô vàng từng từ theo giọng đọc** (kiểu karaoke, video lồng tiếng): bật ở Cài đặt kênh › Edit & lồng tiếng.
- ✨ **Intro mở đầu bằng cao trào**: AI đọc phụ đề chọn 1–3 câu hấp dẫn nhất làm đoạn mở đầu (≤ 5 giây); tiêu đề tránh mặt người và chữ trên hình. Cài đặt kênh › Cover · intro · outro (chọn lại kiểu cũ được).
- ✨ Intro xoá / làm mờ hết chữ Trung (cả băng rôn, biển hiệu).
- ✨ Tab Cover: **Tải cover** và **Ảnh bìa Douyin** về máy; hộp xem có link kênh Douyin gốc của video.
- 🛠️ Chữ Trung không còn nhấp nháy vài khung ở đầu / cuối câu khi xoá bằng AI.
- 🛠️ Video có mô tả chỉ toàn hashtag giờ vẫn dịch được caption.
- 🛠️ Douyin chặn ngầm (tìm kiếm trả rỗng mà không đòi captcha): dytool mở trang tìm kiếm Douyin để gỡ chặn rồi tìm lại, không còn báo nhầm "không có video".

---

## [0.8.0] — 2026-12-03

**Xoá sạch chữ Trung bằng AI · xem lại và sửa từng câu của bản edit · intro làm lại**

- ✨ **Xoá chữ Trung bằng AI** (mặc định mới): model STTN vẽ lại phần hình phía sau từng nét chữ dựa trên các khung liền trước / sau — chữ biến mất sạch, không vệt mờ, tờ giấy / bàn tay phía sau giữ nguyên. Xoá cả phụ đề lẫn mọi chữ Trung khác (nhãn tên nhân vật, tiêu đề, tin nhắn, băng rôn); xoá xong mới chèn phụ đề và chữ Việt. Cần card NVIDIA (GTX 1050 Ti: thêm khoảng 5–20 phút / video tuỳ lượng chữ); máy không có GPU thì tự dùng cách xoá thường. Model 66 MB tự tải lần đầu.
- ✨ **Chữ trên hình có ý nghĩa được thay bằng tiếng Việt** đúng chỗ cũ (女主 → Nữ chính, 三姨夫 → Dượng Ba, tiêu đề, tin nhắn báo điểm…); quảng cáo, tên kênh, tài khoản, ghi công (文案, 剪辑…) bị bỏ hẳn. Chữ trôi theo cảnh lúc lia máy được làm mờ. Cài đặt kênh › Edit & lồng tiếng › **Che chữ Trung**.
- ✨ **Xem lại bản edit** (nút trong hộp xem video): dòng thời gian kiểu CapCut chạy theo video — thấy từng câu lồng tiếng, phụ đề, vùng che chữ, intro / outro. Câu nào không hay: dịch lại (tự nhiên hơn / ngắn hơn / sát nghĩa hơn / hài hơn), tự gõ câu khác, đổi giọng nam / nữ, đọc lại — nghe thử ngay, rồi **Xuất lại** chỉ phần cần thiết. Sửa chữ intro / outro ngay trong cửa sổ này.
- ✨ **Intro làm lại**: có tiếng nền (không còn câm), đoạn nằm gọn trong 1 cảnh, xoá / làm mờ hết chữ Trung, tiêu đề đặt chỗ ít chi tiết (không đè mặt người), kết thúc bằng loé trắng + tiếng "vút" thay vì tối đen.
- ✨ Che phụ đề Trung kiểu mới: xoá đúng ô chữ lúc câu hiện thay cho dải mờ cả bề ngang.
- ✨ Dịch sát nghĩa hơn: AI đọc cả video trước (nhân vật, xưng hô, tên riêng) rồi dịch, sau đó soát lại từng câu. Cài đặt kênh có **Giọng văn** (tự nhiên / hài hước / kể chuyện / trang trọng) và **Bảng thuật ngữ** (`中文 = tiếng Việt`) để tên nhân vật dịch giống nhau ở mọi video.
- ✨ Lồng tiếng tốt hơn: máy nghe lại từng câu, đọc sai thì đọc lại; giọng đều độ to, rõ hơn; đọc số kiểu Việt (687 → sáu trăm tám mươi bảy, 7:30, 3-5 kg…); giọng lưu mới được lọc ồn.
- ✨ Phụ đề tô vàng 1 từ khoá đáng nhấn mỗi câu; làm nét video gốc độ phân giải thấp; cân âm lượng mọi video về cùng mức (-14 LUFS như Reels / TikTok).
- ✨ **Điểm video 0–100** lúc quét (like, like / ngày, chia sẻ, lưu, bình luận) — dytool edit video điểm cao trước; sắp xếp theo điểm ở bảng video.
- ✨ **Gợi ý nguồn** cuối tab Nguồn & lọc: AI gợi ý 15 từ khoá Douyin, gợi ý theo dõi tác giả có nhiều video được duyệt, gợi ý chặn tác giả / hashtag hay bị bỏ.
- Video đã edit trước bản này: mở video › **Edit lại** để có các thứ trên.

## [0.7.1] — 2026-12-02

**Sắp xếp lại menu: mỗi thứ chỉ ở 1 chỗ**

- 🎨 Douyin về trang **Tài khoản** (thẻ "Douyin · nguồn video" trên cùng): đăng nhập, số ngày còn lại, proxy tìm / tải, hướng dẫn captcha, hồ sơ trình duyệt — trước nằm rải ở Cài đặt, Trình duyệt › Proxy và Hôm nay.
- 🎨 Hộp xem video: dùng / không dùng cover = công tắc **Dùng khi đăng** ở tab Cover; bật / tắt intro · outro, độ dài, lời mời = tab **Intro · outro**; tab **Cài đặt riêng** chỉ còn phụ đề, lồng tiếng, giọng, caption. Tab Cover và Intro · outro không còn bị khoá khi kênh tắt cover / intro.
- 🎨 Cài đặt kênh xếp theo đường đi của video: Nguồn & lọc → Edit & lồng tiếng → Caption → Cover · intro · outro → Đăng & lịch → Đăng kèm · nhóm. Lọc video (và ô "Quét mỗi … phút") nằm ngay dưới danh sách nguồn.
- 🎨 Trang Video và trang kênh dùng chung bộ tab: Tất cả · Đang xử lý · Chờ duyệt · Chờ đăng · Đã hẹn giờ · Đã đăng · Video AI (Lỗi chỉ hiện khi có).
- 🎨 Giọng nói còn 7 tab: Nhật ký vào Tổng quan, "Theo mô tả" thành 1 chế độ của Tạo giọng nói, Phát âm vào Giọng đã lưu.
- 🎨 Cài đặt chung: "Dịch & lồng tiếng" đổi thành **AI & giọng nói**, Điện thoại thành mục riêng, bỏ mục Trình duyệt / Douyin.
- 🎨 Tài khoản: nút **Cài đặt kênh** mở thẳng hộp cài đặt, tên kênh không bị bẻ nhiều dòng. Hôm nay: "Lịch tuần" đổi thành "Mở lịch".
- Link cũ (Cài đặt › Douyin, tab Lọc, tab Giọng nói cũ) vẫn mở đúng chỗ mới.

## [0.7.0] — 2026-12-02

**Soát toàn app 3 vòng: đăng bài an toàn hơn, nhanh hơn khi nhiều video, sửa lỗi vặt**

- 🛠️ TikTok: đang hẹn giờ mà TikTok hỏi "Post now" thì dytool không bấm nữa (trước có thể thành đăng ngay thay vì đúng giờ hẹn) — dừng và nhắc kiểm tra trong TikTok Studio.
- 🛠️ Bài đã lên Facebook / TikTok mà bước ghi trạng thái sau đó lỗi: vẫn ghi Đã đăng / Đã lên lịch kèm lời nhắc, không quay về Chờ duyệt (tránh duyệt lại thành đăng trùng). Áp dụng cả lượt đăng kèm.
- 🛠️ Facebook: đọc thêm múi giờ dạng "GMT+07:00", Page dùng múi giờ khác giờ Việt Nam thì dừng, không hẹn sai giờ.
- 🛠️ Chặn các việc chạy chồng nhau: 2 lượt đăng TikTok, mở cùng 1 hồ sơ trình duyệt 2 lần, bật máy chủ giọng nói 2 lần, khôi phục sao lưu đúng lúc dytool bắt đầu việc, bấm "Cập nhật tất cả" 2 lần.
- ⚡ Nhanh hơn rõ khi có nhiều video (đo với 22.000 video): hộp Chạy tự động 141 → 21 ms, trang Video 140 → 35 ms, trang kênh 368 → 157 ms. Lần đầu mở bản này dytool sắp xếp lại dữ liệu vài giây.
- ⚡ Trang Video 50 dòng mỗi trang (nhẹ hơn ~40%).
- 🛠️ Mở Cài đặt kênh A rồi bấm sang kênh B ngay: hiện đúng kênh B (trước có thể hiện nhầm kênh A).
- 🛠️ Lỗi vặt: ô mật khẩu Điện thoại ghi đúng "8 ký tự"; xoá mục từ điển phát âm hỏi lại; form proxy xoay hiện đúng ô ngay khi mở; link "mở Page" / Business Suite không còn hỏng khi thiếu mã Page; tiêu đề Cài đặt kênh không lặp chữ "tài khoản"; tab Intro · outro hiện lỗi đầy đủ; trình Mẫu edit giữ thư viện file khi mạng lỗi và báo lỗi render dễ hiểu.
- 🛠️ Dọn rò tài nguyên: thư mục tạm của máy chủ giọng nói, file tải lên dở dang, tải file mẫu edit không còn đọc cả file vào RAM; bản sao lưu .zip quá lớn bị từ chối.

## [0.6.21] — 2026-12-02

**Dịch captcha Douyin cả khi Chạy tự động tắt**

- 🛠️ Cửa sổ Douyin đang mở mà hiện captcha là dytool tự dịch câu hỏi sang tiếng Việt và mở hướng dẫn — không cần bật Chạy tự động (trước chỉ dịch khi dytool tự phát hiện captcha lúc quét nguồn).
- ✨ Giải captcha xong (khung captcha biến mất) dytool tự kiểm tra lại và quét tiếp kênh vừa bị dừng — không cần bấm "Đã giải xong".
- 🛠️ Bấm Quét nguồn khi đang bị captcha: kiểm tra ngay (trước có lúc lượt quét im lặng không làm gì); vẫn bị chặn thì báo rõ và mở cửa sổ Douyin.

## [0.6.20] — 2026-12-02

**Đăng video lớn · soát an toàn đăng bài · giao diện đồng đều**

- 🛠️ Video trên 50 MB đăng được lên Facebook và TikTok (trước báo lỗi "Cannot transfer files larger than 50Mb", chưa đăng gì). Video đang ở Chờ duyệt vì lỗi này: bấm Duyệt lại.
- 🛠️ Khôi phục bản sao lưu không tự đăng lại bài: video đang chờ đăng trong bản sao lưu về Chờ duyệt kèm lời nhắc kiểm tra trên Facebook / TikTok.
- 🛠️ Bật Chạy tự động đúng lúc đang "Đăng ngay" không còn đánh dấu nhầm video đang đăng. Nút Hoàn tác kịp cả khi Chạy tự động đang bật.
- 🛠️ An toàn hơn khi đăng: TikTok không đọc được tên kênh thì dừng; Facebook kiểm tra bản quyền không báo "an toàn" thì dừng (chưa đăng gì); kiểm tra đúng Page chặt hơn.
- ✨ Cover Facebook thành **thử nghiệm, mặc định tắt** — bật ở Cài đặt kênh › Cover › "Đặt cover cả khi đăng Facebook". TikTok vẫn đặt cover như cũ.
- 🛠️ Nút Thử lại đăng kèm TikTok hỏi lại trước khi đăng. Đổi Cài đặt riêng của video đã duyệt thì video về Chờ duyệt. Chép cài đặt kênh không chép Tự đăng / Tự lên lịch.
- 🛠️ Chữ cover / intro nhiều dòng không còn bị cắt dòng cuối. Tab Cover khoá khi video đã gửi lên nền tảng.
- 🛠️ Bảo mật: bỏ lệnh `dytool ui --lan` (mở toàn quyền không mật khẩu); máy chủ cho điện thoại chỉ nhận địa chỉ IP mạng nhà, mật khẩu tối thiểu 8 ký tự; cập nhật chỉ tải file từ đúng kho GitHub.
- 🎨 Mọi hộp nổi (Nhật ký, Chạy tự động, Tìm) nằm giữa vùng trang. Tiêu đề trang cùng một vị trí ở mọi trang, nút cùng cỡ. Trang kênh: nút Nhật ký dạng hộp nổi, đầu trang gọn hơn ở cửa sổ nhỏ.
- 🎨 Giọng nói: máy chủ tắt thì các mục vẫn hiện (mờ đi) thay vì biến mất. Lịch đăng thấy đủ 7 ngày ở màn 1280px. Trang Proxy gọn hơn. Bớt chú thích thừa.

## [0.6.19] — 2026-12-02

**Sửa lỗi xem bản gốc video**

- 🛠️ Hộp xem video: bấm **Bản gốc** lại xem được video gốc (lỗi từ 0.6.18 — nút chuyển ra dưới khung video nên bấm không có tác dụng).
- ✨ Video đã dọn file gốc trên máy (thường là video đã đăng) vẫn xem được bản gốc: phát thẳng từ Douyin thay vì nút bị mờ.

## [0.6.18] — 2026-12-02

**Cover cho cả Facebook · xem trước cover · hộp xem video kiểu app · giao diện gọn mắt**

- ✨ Cover tự động dùng cho cả Page Facebook (trước chỉ TikTok): lúc đăng, dytool đặt ảnh cover làm ảnh thu nhỏ của thước phim. Đây là lần đầu tính năng này chạy trên Facebook thật — sau lần đăng đầu nên kiểm tra bài đã có cover chưa.
- ✨ Cài đặt kênh › Cover có lựa chọn "Không đặt được cover lúc đăng": **Vẫn đăng, báo lại** (mặc định) hoặc **Dừng, chờ tôi xem**. TikTok thử đặt cover 2 lần trước khi coi là lỗi.
- ✨ Xem trước cover trên nền tảng: lưới trang kênh TikTok (khung 3:4), kết quả tìm kiếm TikTok, tab Thước phim của Page — đặt cạnh cover các video khác của kênh.
- 🎨 Hộp xem video làm lại kiểu app: kích thước cố định, 5 tab luôn có (Duyệt · Cover · Intro · outro · Cài đặt riêng · Thông tin) và 4 nút luôn có dưới video (Edit · Lưu về máy · Chặn tác giả · Xoá). Thứ chưa dùng được thì mờ đi, rê chuột để xem lý do. Chuyển video vẫn giữ tab đang mở.
- ✨ Chữ cover, chữ intro, tên kênh và lời mời outro xuống dòng được (Enter), tối đa 3 dòng. Tab Intro · outro có khung xem trước 9:16 — gõ đến đâu thấy đến đó.
- 🎨 Cài đặt riêng từng video dạng danh sách: mỗi dòng ghi "Theo kênh" hoặc "Riêng", công tắc bật / tắt, nút ↺ về theo kênh.
- 🎨 Trang kênh: cột Hôm nay · Nhịp đăng · Nguồn video đứng yên khi cuộn bảng video, luôn thấy đủ cả 3 phần (nguồn nhiều thì tự cuộn bên trong).
- 🎨 Giao diện gọn mắt toàn app: viền nhạt hơn, nhãn trạng thái chỉ còn chấm + chữ, số đếm trung tính, chip lọc không viền, ô lịch trống không ghi "Trống", "Đăng lúc" trong hộp duyệt thành danh sách gọn. Bảng video: cột Xoá luôn có nút (mờ khi không xoá được), dòng không có việc thì có nút Mở.

## [0.6.17] — 2026-12-01

**Intro / outro nhanh và mượt hơn · chỉnh sửa hiện ở bảng tiến trình**

- ⚡ Video chính chỉ xuất 1 lần; intro / outro là đoạn riêng nối vào không mã hoá lại. Sửa chữ intro / outro chỉ dựng lại đúng đoạn đó (vài giây thay vì 1–2 phút).
- 🛠️ Intro lấy từ video gốc (không dính phụ đề Việt, chữ Trung được làm mờ) và không còn tiếng — hết bị nghe 2 lớp lồng tiếng.
- 🛠️ Intro chuyển sang video chính êm hơn, không còn giật hình.
- 🛠️ Outro có lại giọng đọc lời mời: đọc sau bước lồng tiếng, tự bật máy chủ giọng nói khi dựng lại.
- ✨ Mọi chỉnh sửa trong hộp xem video (dựng lại intro / outro, Áp dụng cài đặt riêng, Tạo lại cover, AI chọn lại cover) hiện ở bảng tiến trình, bấm Dừng được; hộp xem có dòng trạng thái tự cập nhật.
- 🎨 Hộp Cài đặt kênh, Cập nhật và hộp xem video nằm giữa vùng trang — menu trái và thanh trạng thái không bị làm mờ.
- 🎨 Mở app ở chế độ toàn màn hình.

## [0.6.16] — 2026-12-01

**Intro / outro tự động · Cài đặt riêng từng video**

- ✨ Intro tự động: video mở đầu bằng 1–3 giây khoảnh khắc hay nhất (khung cover) kèm tiêu đề cover chữ to, rồi mới vào video.
- ✨ Outro tự động: ảnh kênh, tên kênh và lời mời theo dõi trên nền khung cuối làm mờ; giọng lồng tiếng của kênh đọc lời mời.
- ✨ Hộp duyệt video có mục Chữ intro · outro: sửa chữ intro, tên kênh, lời mời rồi dựng lại video trong khoảng nửa phút, không edit / lồng tiếng lại.
- ✨ Nút Cài đặt riêng trong hộp xem video: đổi cover, intro / outro, phụ đề, lồng tiếng, giọng, tốc độ đọc, lật hình, mẫu caption chỉ cho video đó; ô chưa đổi vẫn theo kênh. Video đã edit thì áp dụng ngay bằng cách nhanh nhất (làm lại cover / caption / intro · outro, hoặc edit lại khi cần). Danh sách video có nhãn Riêng.
- 🎨 Cài đặt kênh có tab riêng Cover · intro · outro (cài đặt cover trước nằm cuối tab Caption).

## [0.6.15] — 2026-12-01

**Sửa lỗi AI Codex**

- 🛠️ AI Codex hết báo lỗi 400 "model not supported": app Codex desktop ghi model riêng (`gpt-6.2-astra`) vào cấu hình chung `~/.codex/config.toml`, tài khoản ChatGPT không gọi được model đó qua Codex CLI. dytool giờ gọi Codex bỏ qua file cấu hình này (vẫn dùng đăng nhập ChatGPT) — dịch, lồng tiếng, viết caption, chọn khung cover bằng AI chạy lại bình thường. Cấu hình của app Codex desktop không bị sửa.
- ⚡ Codex trả lời nhanh hơn: không còn nạp plugin / MCP của app Codex desktop mỗi lần gọi.

## [0.6.14] — 2026-12-01

**Cover TikTok tự động**

- ✨ Edit xong, dytool tự làm ảnh cover cho video đăng TikTok (kênh TikTok và Page có đăng kèm TikTok): chọn khung hình đẹp trong video, AI chọn khung hợp nội dung nhất và viết chữ ngắn lên ảnh, chữ Trung in sẵn trong khung được xoá.
- ✨ Hộp duyệt video có mục Cover TikTok: chọn khung khác, sửa chữ, đổi kiểu (Chữ viền / Dải màu / Không chữ), AI chọn lại, Tạo lại, Không dùng cover.
- ✨ Lúc đăng TikTok, cover được đặt lên và kiểm tra lại; không đặt được thì không đăng, video về Chờ duyệt kèm lý do.
- 🎨 Cài đặt kênh › Caption: bật / tắt cover và kiểu cover mặc định.
- 🛠️ Gỡ ElevenLabs: xoá thêm file nhật ký đăng nhập còn sót.

## [0.6.13] — 2026-12-01

**Gỡ ElevenLabs, trang Giọng nói gọn hơn**

- 🎨 Bỏ hẳn ElevenLabs: đăng nhập / API key ở Cài đặt, tìm giọng Voice Library, tra Voice ID. Giọng nói chỉ chạy bằng OmniVoice trên máy.
- 🎨 Bỏ tab Theo Voice ID ở trang Giọng nói — giọng đã gắn trước đây vẫn còn trong Giọng đã lưu; nhân bản giọng mới ở Giọng đã lưu.
- ✨ Mở app tự xoá API key ElevenLabs còn lưu trên máy; hồ sơ trình duyệt đã đăng nhập ElevenLabs chuyển vào Thùng rác (trang Trình duyệt, giữ 30 ngày).
- 🛠️ Gửi file mẫu giọng trống thì báo lỗi rõ ràng thay vì đọc bằng giọng ngẫu nhiên.

## [0.6.12] — 2026-11-30

**Đăng nhập ElevenLabs chạy trọn vẹn**

- 🛠️ Bấm Đăng nhập ElevenLabs lần đầu không còn báo lỗi máy chủ (500).
- 🛠️ Đăng nhập bằng Google (cửa sổ phụ mở / đóng) không còn làm dừng cả lần đăng nhập.
- 🛠️ Nhận ra đã đăng nhập theo cách ElevenLabs lưu phiên hiện nay — hết cảnh đăng nhập rồi vẫn "chờ đăng nhập".
- 🛠️ Tự chọn quyền Voices: Read trong hộp Create API Key mới của ElevenLabs (trước đây dừng ở bước tạo key).
- 🛠️ Key đã hiện trên ElevenLabs thì dytool đọc và lưu ngay, kể cả khi bấm Đăng nhập lại lúc hộp key đang mở.

## [0.6.11] — 2026-11-30

**Tự dọn file cập nhật cũ**

- ✨ Mỗi lần mở, dytool tự xoá trình cài và gói cập nhật đã dùng xong trong `data\updates` (trước đây nằm lại, có máy tới gần 100 MB). Vẫn giữ bản sao lưu để quay về bản trước và nhật ký cập nhật.

## [0.6.10] — 2026-11-30

**Cập nhật nhanh chạy chắc hơn, không còn bị GitHub giới hạn**

- 🛠️ **Cập nhật nhanh dừng giữa chừng, app không tự mở lại** (lần 0.6.8 → 0.6.9): đã sửa. Lỗi bất kỳ lúc áp bản mới giờ đều trả lại bản cũ và mở lại dytool.
- 🛠️ **Mới mở app bấm menu (vd. Cài đặt) không ăn, phải bấm nhiều lần**: trang tự cập nhật vẽ lại menu đúng lúc bấm làm mất cú bấm — đã sửa.
- ⚡ **Không còn "rate limit exceeded"**: dytool hỏi bản mới qua máy chủ riêng của dytool (1 lần gọi cho mọi thành phần, dùng chung kết quả). Máy chủ không trả lời thì hỏi thẳng GitHub như cũ; GitHub giới hạn thì báo giờ thử lại và tự hỏi lại.

## [0.6.9] — 2026-11-30

**Sửa lỗi 0.6.8 không mở được app, Cập nhật thành hộp nổi**

- 🛠️ **0.6.8 không mở được app** (tắt ngay khi mở): đã sửa. Máy đang ở 0.6.8 cần tải trình cài 0.6.9 ở trang Releases để cài đè (dữ liệu giữ nguyên).
- 🎨 **Cập nhật nằm trong Cài đặt**: bấm thẻ Cập nhật ở Cài đặt hoặc chip "N bản cập nhật" trên thanh trên cùng — mở hộp nổi ngay trên trang đang xem, không còn mục menu riêng.
- ⚡ Từ 0.6.9, bản sau cập nhật nhanh ngay trong app (gói nhỏ, tự mở lại).

## [0.6.8] — 2026-11-30

**Cập nhật ngay trong app, không cần trình cài**

- ✨ **Trang Cập nhật riêng** (Hệ thống › Cập nhật): xem và cập nhật từng thành phần — dytool, backend tải Douyin, nhân trình duyệt, FFmpeg, Claude / Codex / Gemini CLI; nút **Cập nhật tất cả**. Có tiến độ tải (MB, tốc độ) và ghi chú "Có gì mới".
- ⚡ **Cập nhật dytool nhanh**: từ bản sau 0.6.8, dytool chỉ tải gói nhỏ (~6 MB thay vì cả trình cài), tự đóng, áp bản mới rồi tự mở lại trong khoảng 1 phút. Lỗi giữa chừng thì tự quay về bản cũ. Mọi file vẫn phải khớp mã SHA256 GitHub công bố.
- 🛠️ Backend tải Douyin / FFmpeg / nhân trình duyệt cập nhật lúc không có việc tải, edit, đăng; lỗi thì giữ bản đang dùng.
- 🎨 Giao diện gọn hơn: bỏ các dòng chú thích dưới tiêu đề / ô nhập ở mọi trang; màn hình khởi động mới (thanh tiến độ chạy đều, "còn khoảng N giây").

## [0.6.7] — 2026-11-30

**Sửa lỗi hẹn giờ Facebook, chế độ gỡ lỗi**

- 🛠️ **"Không điền được giờ lên lịch"**: dytool kiểm tra ngày giờ đã điền theo mọi kiểu Facebook hiện (30 thg 11, 2026 / 30/11/2026 / 12 giờ SA-CH…) thay vì đòi đúng 1 kiểu chữ; điền theo đúng thứ tự ô ngày và ô buổi.
- ✨ **Cài đặt › Gỡ lỗi › Xem trình duyệt khi đăng bài**: bình thường mọi việc trên Facebook / TikTok chạy ẩn; đăng bị lỗi thì bật mục này để thấy cửa sổ trình duyệt và biết kẹt ở bước nào.

## [0.6.6] — 2026-11-30

**Sửa kẹt khi điền mô tả, trình duyệt không mở lại tab cũ**

- 🛠️ **Đăng Facebook kẹt ở bước điền mô tả**: dytool tìm đúng ô mô tả (trước: ô soạn thảo đầu tiên trên trang), vẫn điền được khi ô bị gợi ý / thông báo che, kiểm tra nới lỏng hơn (Facebook tự đổi hashtag, emoji), thử lại 2 lần trước khi báo lỗi kèm ảnh chụp.
- 🛠️ **Trình duyệt mở lại tab cũ**: mỗi lần dytool mở trình duyệt của tài khoản giờ là phiên mới, không khôi phục tab của lần trước — đăng nhập vẫn giữ nguyên.

## [0.6.5] — 2026-11-30

**Sửa lỗi đăng Facebook, thấy được trình duyệt khi đăng**

- 🛠️ **Đăng Facebook bị "Timeout"**: hồ sơ trình duyệt của tài khoản Facebook có thể báo ngôn ngữ khác tiếng Việt (lấy từ mẫu dấu vân tay ngẫu nhiên), làm Business Suite không hiện đúng nút dytool tìm. Giờ hồ sơ Facebook tự đặt tiếng Việt; dytool tìm nút theo cả tiếng Việt lẫn tiếng Anh và đi qua các bước linh hoạt hơn khi Facebook đổi giao diện.
- 🛠️ **Lỗi dễ hiểu hơn**: nếu vẫn kẹt, lỗi ghi rõ kẹt ở bước nào kèm ảnh chụp màn hình lúc kẹt.
- ✨ **Hiện cửa sổ trình duyệt khi đăng** Facebook / TikTok để bạn thấy từng thao tác — đừng đóng cửa sổ đó cho tới khi đăng xong.

## [0.6.4] — 2026-11-30

**Sửa lỗi đăng Facebook**

- 🛠️ **Bấm Đăng ngay / đặt giờ mà Chạy tự động đang tắt thì không đăng**: giờ khoảng 8 giây sau khi duyệt, dytool tự đăng / gửi lịch lên Facebook / TikTok dù công tắc Chạy tự động tắt (kịp bấm Hoàn tác thì không đăng). Bài đăng kèm TikTok cũng tự đăng khi tới giờ.
- 🛠️ **Đăng Facebook lỗi "Timeout 60000ms"**: dytool chờ Business Suite lâu hơn ở mọi bước (chờ nút 1 → 3 phút, mở trang / thao tác 30 giây → 2–3 phút, upload 10 → 20 phút, kiểm tra bản quyền 2 → 4 phút).

## [0.6.3] — 2026-11-30

**Cài đặt kênh hiện ngay trên trang**

- 🎨 Bấm nút **bánh răng** ở trang kênh: app phía sau làm mờ, **Cài đặt kênh hiện thành hộp ở giữa** — không mở cửa sổ mới nữa. Sửa vẫn tự lưu; thêm / sửa nguồn làm ngay trong hộp. Đóng bằng ✕, phím Esc hoặc bấm ra ngoài — trang kênh tự cập nhật theo cài đặt mới.

## [0.6.2] — 2026-11-30

**Bảng video thoáng hơn**

- 🎨 **Cột Thao tác và cột Xoá riêng**: nút Duyệt / Edit / Thử lại ở 1 cột, nút xoá ở 1 cột cuối — không còn dính sát cột thời gian. Trang Video cũng có nút Duyệt.
- 🎨 **Thanh chọn video ở dưới bảng, luôn hiện**: dính ở đáy màn hình khi cuộn, có **Chọn cả trang**, **Bỏ chọn** và **Xoá N video** (mờ khi chưa chọn).

## [0.6.1] — 2026-11-30

**Giao diện video dễ xem hơn**

- 🎨 **Tiêu đề video 2 dòng** trong bảng video: tiếng Việt (đậm) ở trên, mô tả gốc tiếng Trung ở dưới.
- 🎨 **Nút ngay dưới khung video** trong hộp xem: Edit ngay / Edit lại / Lưu video về máy… nằm ngay dưới video.
- 🎨 **Bảng video gọn hơn**: nút Edit chuyển sang cột thao tác cuối dòng, cột Video rộng hơn.
- 🎨 **Cửa sổ app mặc định to hơn** (gần đầy màn hình, vẫn chừa thanh taskbar).

## [0.6.0] — 2026-11-30

**Lọc video thông minh hơn, AI viết caption, báo qua Telegram, duyệt trên điện thoại, sao lưu**

- ✨ **Video đang lên**: cột Like thêm dòng "/ngày" (like mỗi ngày kể từ lúc đăng trên Douyin) — bấm "/ngày" ở tiêu đề cột để xếp video mới mà hot lên trước. Cài đặt kênh › Lọc video có ô **Chỉ lấy video đăng trong (ngày)**.
- ✨ **Bỏ video reup**: cùng 1 clip do tài khoản khác đăng lại (ảnh bìa gần giống, cùng độ dài) với video kênh đã có thì bỏ qua (mặc định bật).
- ✨ **Danh sách chặn**: chặn tác giả Douyin hoặc từ trong mô tả; nút **Chặn tác giả** trong hộp xem video.
- ✨ **AI viết caption**: nút **AI viết lại** cạnh ô Caption khi duyệt; bật ở Cài đặt kênh › Caption để mọi video tự có caption AI + hashtag.
- ✨ **Số liệu bài đã đăng**: dytool tự đọc lượt xem / like bài đã đăng (6 giờ / lần) — hiện ở trang kênh, kèm tổng lượt xem theo từng nguồn để biết từ khoá nào hiệu quả.
- ✨ **Báo qua Telegram** (Cài đặt › Thông báo): video mới chờ duyệt, Douyin đòi xác minh, đăng lỗi.
- ✨ **Duyệt trên điện thoại** (Cài đặt › Thông báo › Mở trên điện thoại): đặt mật khẩu, mở link trên điện thoại cùng wifi. Chỉ máy trong mạng nhà mở được.
- ✨ **Sao lưu / khôi phục** (Cài đặt › Sao lưu): 1 file .zip gồm kênh, nguồn, video, lịch, giọng đã lưu, mẫu edit.
- ✨ **Lưu video về máy…**: trong hộp xem video đã edit, chọn thư mục / tên file để lưu bản .mp4.

## [0.5.16] — 2026-11-30

**Bỏ qua video làm bằng AI**

- ✨ **Nhận ra video AI**: video Douyin gắn nhãn "nội dung do AI tạo", hoặc mô tả / hashtag ghi AI (#AI, 即梦, 可灵, AI生成…) được bỏ qua ngay khi quét — không tải, không edit. Bật / tắt ở Cài đặt kênh › Lọc video › **Bỏ qua video làm bằng AI** (mặc định bật).
- 🎨 **Tab "Video AI" riêng** ở trang kênh và trang Video, mỗi video có **nhãn AI** màu tím — rê chuột lên nhãn để xem vì sao bị nhận là AI. Tab "Đã bỏ / lọc" không còn lẫn video AI.
- Video đã quét từ trước cũng được xét lại theo mô tả: video AI chưa tải / chưa edit tự chuyển sang tab Video AI.
- Video AI mà người đăng không ghi gì và Douyin không gắn nhãn thì dytool chưa nhận ra được.

## [0.5.15] — 2026-11-30

**Bảng video gọn hơn, thêm tài khoản không cần đặt tên**

- 🎨 **Cột ♥ Like riêng** ở trang kênh và trang Video. **Bấm tiêu đề cột** để xếp: "♥ Like" = nhiều like trước, "Thời điểm" / "Cập nhật" = mới nhất trước — bấm lần nữa để đảo chiều. Bỏ ô Sắp xếp, chỉ còn nút **Bỏ lọc**.
- 🎨 **Từ khoá 2 dòng**: chữ Trung ở trên, tiếng Việt ở dưới — ở danh sách nguồn, cột Nguồn video và hộp xem trước lúc gõ.
- ✨ **Thêm tài khoản không cần tên gợi nhớ**: bấm Thêm tài khoản Facebook / TikTok rồi Đăng nhập — tài khoản tự lấy tên tài khoản Facebook (hoặc tên kênh TikTok). Tài khoản Facebook đã đăng nhập: bấm Quét lại Page để lấy tên.

## [0.5.14] — 2026-11-30

**Từ khoá tối ưu ra nhiều video hot, ít bị Douyin đòi xác minh hơn**

- ✨ **Từ khoá được AI tối ưu**: gõ tiếng Việt hay tiếng Trung, AI viết lại thành cụm ngắn 2–4 từ dùng từ phổ biến trên Douyin — ra nhiều video hot hơn mà vẫn đúng ý. Kèm 2 cụm khác (1 cụm rộng hơn, 1 cụm sát ý hơn), bấm để đổi. Gõ tiếng Trung thì chữ bạn gõ vẫn nằm trong "Cụm khác" để dùng nguyên văn, kèm nghĩa tiếng Việt. Nguồn đã có không đổi — bấm Sửa rồi lưu để tối ưu lại.
- ⚡ **Ít bị Douyin đòi xác minh (captcha) hơn**: từ khoá không có video không còn tìm thêm lần 2; bộ tải Douyin không tự thử lại 5 lần mỗi lần gọi nữa; nguồn kênh Douyin chỉ lấy hết video ở lần quét đầu, các lần sau chỉ xem 54 video mới nhất.
- 🛠️ **Nguồn tạo ở bản cũ chỉ lấy 5 video mỗi lần** → tự nâng lên 50.
- 🛠️ **Lấy thêm trang sau**: nếu Douyin không trả trang sau cho 1 từ khoá, dytool tự thôi thử (đỡ tốn lượt tìm) và ghi vào nhật ký kênh.

## [0.5.13] — 2026-11-30

**Mô tả video dịch sẵn sang tiếng Việt trước khi tải / edit**

- ✨ **Dịch mô tả ngay sau khi quét**: video Douyin vừa tìm thấy được dịch mô tả sang tiếng Việt ở nền — danh sách video (trang kênh, trang Video, Hôm nay, hộp Tìm) hiện tiếng Việt để biết video nói gì trước khi tải / edit. Tìm video bằng tiếng Việt cũng được.
- ✨ **Sửa bản dịch trước khi edit**: mở 1 video chưa edit → ô **Mô tả dịch sang tiếng Việt**, sửa rồi **Lưu bản dịch**, hoặc **Dịch lại**. Khi edit, caption đăng dùng đúng bản này (chỗ `{desc_vi}` trong mẫu caption) — không phải dịch lại.
- Video đã quét từ trước mà chưa edit cũng được dịch dần ở nền sau khi cập nhật.

## [0.5.12] — 2026-11-30

**Từ khoá tiếng Trung có nghĩa tiếng Việt**

- ✨ **Gõ từ khoá tiếng Trung → dytool dịch ngược sang tiếng Việt** (giống chiều Việt → Trung): lúc gõ hiện hộp "Nghĩa tiếng Việt", thêm xong nghĩa hiện cạnh nguồn — vd. "萌宠 日常 · thú cưng dễ thương hằng ngày". Douyin vẫn được tìm bằng đúng chữ Trung bạn gõ.
- Nguồn tiếng Trung đã thêm từ trước: mở Cài đặt kênh là dytool tự dịch nghĩa. Có AI (Cài đặt › AI) thì AI dịch theo ý, hiểu cả từ lóng mạng Trung; chưa có thì dùng dịch máy.

## [0.5.11] — 2026-11-30

**Cài đặt kênh mở cửa sổ riêng, bật / tắt kênh 1 chạm, quét từ khoá ra video mới**

- 🎨 **Cài đặt kênh mở trong cửa sổ riêng**: ở trang kênh bấm nút **bánh răng** (thay cho nút "Cài đặt kênh"). Mở lại thì cửa sổ cũ được đưa lên; sửa gì vẫn tự lưu. Bấm tên kênh ở menu trái giờ mở trang video của kênh.
- 🎨 **Bật / tắt kênh bằng nhãn trạng thái**: bấm **Đang tắt** cạnh tên kênh là bật, bấm **Đang chạy** là tắt — bỏ công tắc "Bật kênh" riêng.
- 🎨 **Xoá video gọn hơn**: mỗi dòng video có nút thùng rác; chọn nhiều video thì hiện thanh **Xoá N video**.
- 🛠️ **Xoá video rồi quét lại không thấy video mới**: Douyin luôn trả cùng ~50 video hot nhất của 1 từ khoá. Giờ khi các video đó đã có hết, mỗi lần quét dytool lấy thêm trang sau (video thứ 51–100, 101–150…).
- 🛠️ **Chống trùng theo id video Douyin**: id đã có trong danh sách của kênh thì bỏ qua, chưa có thì lấy. Video đã **xoá** có thể được lấy lại ở lần quét sau — muốn không bao giờ lấy lại thì bấm **Bỏ** thay vì Xoá.

## [0.5.10] — 2026-11-30

**Xoá video quét được, xoá hàng loạt, sắp xếp video**

- ✨ **Xoá video**: ở trang Video và trang kênh, tick ô đầu dòng (ô ở tiêu đề bảng = chọn cả trang, giữ Shift để chọn cả đoạn) rồi bấm **Xoá video đã chọn**; hộp xem 1 video cũng có nút **Xoá**. Xoá được video chưa duyệt (Tìm thấy, Đã tải, Chờ duyệt, Lỗi, Đã bỏ / lọc) — video đã duyệt, đã hẹn giờ, đã đăng thì không. Video đã xoá **không bị thêm lại** khi quét nguồn lần sau, file trên máy cũng được dọn.
- ✨ **Sắp xếp video**: ô **Sắp xếp** ở trang Video và trang kênh — mới tìm thấy, nhiều / ít like, mới đăng trên Douyin, ngắn / dài nhất…
- ✨ **API key ElevenLabs nhập ngay trong app** (Cài đặt › Dịch & lồng tiếng) cho tab Theo Voice ID — không phải sửa config.yaml nữa; có nút Thử key.

## [0.5.9] — 2026-11-29

**Sửa lỗi cài trên máy Windows mới + tạo giọng theo mô tả**

- 🛠️ **Máy mới edit video báo "DLL load failed while importing _pyclipper"** và máy chủ giọng nói không bật: máy thiếu Microsoft Visual C++ Runtime. Bản cài giờ có sẵn bộ này (Visual C++ Redistributable AIO của abbodi1406/vcredist) — máy chưa có thì trình cài tự cài, Windows hỏi quyền quản trị thì bấm **Có**. Máy đã cài dytool rồi: chạy Start Menu › dytool › **Cài đặt lại thư viện** là xong.
- 🛠️ **WebView2 cài không được**: trình cài thử lại với quyền quản trị, nhật ký ghi rõ mã lỗi của Microsoft.
- ✨ **Tạo theo mô tả** (trang Giọng nói): mô tả giọng muốn có (ngôn ngữ / vùng, âm sắc, cách đọc, cần tránh) → dytool cho biết ý nào làm được, tạo 3 bản nghe thử (đúng mô tả / chậm hơn / nhấn ý) cùng 1 giọng; lưu lại để dùng ở Tạo giọng nói và khi lồng tiếng.
- ✨ **Theo Voice ID**: dán Voice ID ElevenLabs thì dytool tra tên giọng (cần API key ElevenLabs). Chỉ nhân bản được giọng do chính tài khoản của bạn tạo từ bản thu bạn tải lên; giọng có sẵn / thư viện của ElevenLabs thì không lấy.

## [0.5.8] — 2026-11-29

**25 giọng tiếng Việt có sẵn để lồng tiếng**

- ✨ **Giọng tiếng Việt có sẵn** (trang Giọng nói › Giọng đã lưu): 25 giọng của VieNeu-TTS — nam / nữ, giọng Bắc / Trung / Nam, phong cách tự nhiên, kể chuyện, tin tức, đọc truyện. Người đọc các giọng này đã đồng ý cho dùng làm giọng AI, dùng được cho video kiếm tiền.
- Lọc Nam / Nữ / Gợi ý, bấm nghe thử từng giọng. Bấm **Thêm** (hoặc **Thêm 10 giọng gợi ý** / **Thêm tất cả**) → giọng vào Giọng đã lưu với tên kiểu "Hải Đăng (VieNeu)", rồi chọn ở Cài đặt kênh › Edit & lồng tiếng như mọi giọng khác.
- Không cần mạng hay cài thêm gì: đoạn giọng mẫu có sẵn trong bản cài, dytool nhân bản bằng model giọng nói trên máy (nghe gần giống, không giống hệt bản gốc của VieNeu).

## [0.5.7] — 2026-11-29

**Dùng lại giọng theo Voice ID**

- ✨ **Theo Voice ID** (trang Giọng nói › Theo Voice ID): dán 1 Voice ID và văn bản, bấm **Tạo âm thanh**. ID đã có trong kho giọng thì đọc ngay bằng giọng đã lưu. ID mới thì tải lên 1 lần audio mẫu (5–30 giây, 1 người nói, giọng bạn có quyền dùng) kèm lời thoại trong audio đó (để trống thì dytool tự nghe) — dytool nhân bản giọng và lưu theo ID, lần sau mở app chỉ cần ID + văn bản.
- Có thể dán chuỗi Voice ID của ElevenLabs làm mã cho dễ nhớ — dytool **không gọi ElevenLabs**, âm thanh do model OmniVoice trên máy tạo. Danh sách ID đã lưu ở cột bên phải: bấm để dùng lại, ✕ để bỏ ID (giọng vẫn còn trong Giọng đã lưu).

## [0.5.6] — 2026-11-27

**Giọng lồng tiếng đọc thong thả, nghỉ rõ giữa câu + giữ tiếng mèo cả lúc đang đọc + tự giảm nhạc nền**

- 🛠️ **Giọng đọc không còn dồn**: trước đây dytool tính theo tốc độ người đọc TikTok nhanh và ép đọc nhanh thêm cho vừa khung, nên chỗ nghỉ bị nén mất. Giờ có **Tốc độ đọc** ở Cài đặt kênh › Edit & lồng tiếng: Chậm rãi / **Vừa** (mặc định) / Nhanh (như cũ). Bản dịch được viết gọn cho vừa tốc độ đó thay vì đọc ép, và giữa các câu có chỗ nghỉ thật (~0,6 giây).
- 🛠️ **Tiếng mèo còn cả lúc đang lồng tiếng**: dytool dò từng khúc có tiếng người và chỉ tắt đúng khúc đó — tiếng mèo xen giữa các câu nói, hay lúc giọng Việt đang đọc, vẫn nghe được.
- ✨ **Tự giảm nhạc nền** (bật sẵn, tắt ở Cài đặt kênh): nhạc nền to hơn giọng đọc thì hạ xuống, và nhỏ đi lúc giọng Việt đang đọc, hết câu thì lên lại.
- Video đã edit trước đây: mở video › **Edit lại** để có cách đọc / trộn âm mới.

## [0.5.5] — 2026-11-27

**Nút "Edit lại" cho video đã edit nhưng chưa đăng**

- ✨ **Edit lại**: mở 1 video Chờ duyệt / Đã duyệt / chờ gửi lịch (bấm video ở trang Hôm nay, trang kênh hoặc trang Video) → bấm **Edit lại** → video được edit lại theo cài đặt kênh hiện tại (vd. để có lại tiếng mèo sau bản 0.5.4, hoặc sau khi đổi giọng), bản edit cũ được thay, xong thì về Chờ duyệt để duyệt lại. Video đang đăng / đã đăng / đã hẹn giờ trên nền tảng không có nút này (tránh đăng trùng); video đã bị dọn file gốc cũng không edit lại được.

## [0.5.4] — 2026-11-27

**Lồng tiếng giữ lại tiếng mèo kêu, tiếng động gốc + hết lỗi "máy chủ giọng nói không trả lời" khi đọc bằng CPU**

- 🛠️ **Không còn mất tiếng mèo**: bước tách giọng xếp tiếng mèo kêu, tiếng cười, tiếng hát vào phần "giọng" nên trước đây bị bỏ cùng giọng Trung. Giờ dytool giữ lại tiếng gốc, chỉ tắt đúng những đoạn có người nói (mép mờ dần, không nghe "bụp"). Bật sẵn cho mọi kênh; tắt ở Cài đặt kênh › Edit & lồng tiếng nếu muốn bỏ hẳn. Video đã edit trước đây: bấm Edit lại để có tiếng.
- 🛠️ **Sửa lỗi "Máy chủ giọng nói không trả lời: timed out"** khi đọc bằng CPU: dytool chờ mỗi câu tới 30 phút (trước 5 phút) và không gửi lại câu khi máy chủ còn đang đọc. Bấm Dừng có tác dụng ngay cả lúc đang chờ; bảng tiến trình hiện "đang đọc N s".
- ✨ Nhật ký trang Giọng nói ghi thời gian đọc từng câu (đọc bao nhiêu giây giọng mất bao lâu, trên card hay CPU).

## [0.5.3] — 2026-11-27

**Edit lỗi bấm Thử lại thì chạy tiếp từ chỗ lỗi, không làm lại từ đầu**

- ⚡ **Lưu kết quả từng bước edit**: dò vị trí phụ đề Trung, nghe giọng (Whisper), đọc phụ đề trên video (OCR), tách giọng, nhận giọng nam / nữ, dịch, và từng câu lồng tiếng. Edit lỗi (hoặc bấm Dừng) rồi Thử lại → bước nào xong rồi thì dùng lại, chỉ làm tiếp phần còn thiếu — ví dụ lỗi ở câu lồng tiếng thứ 6 thì lần sau đọc tiếp từ câu 6. Bảng tiến trình ghi "dùng lại kết quả lần trước".
- Đổi cài đặt ảnh hưởng tới kết quả (giọng, cách dịch…) hoặc tải lại video thì bước đó tự làm lại; đổi kiểu chữ phụ đề (font, cỡ, vị trí) không mất bản dịch. Edit xong thì xoá kết quả đã lưu — bấm Edit lại vẫn dịch / đọc mới.

## [0.5.2] — 2026-11-27

**Lồng tiếng chạy được trên máy có card đồ hoạ hay lỗi + chọn chạy bằng CPU hoặc card đồ hoạ**

- 🛠️ **Sửa lỗi 500 "illegal memory access"** (gặp trên RTX 3050 Ti): lỗi này làm hỏng card cho cả máy chủ giọng nói nên bản 0.5.1 chuyển CPU vẫn lỗi. Giờ máy chủ giọng nói tự khởi động lại chạy bằng CPU, dytool chờ nạp xong (khoảng 1 phút) rồi đọc lại đúng câu đó — video không bị lỗi. Máy nhớ chạy CPU trong 24 giờ.
- ✨ **Chọn chạy lồng tiếng bằng gì** ở Cài đặt › Dịch & lồng tiếng: **Tự động** (card đồ hoạ, lỗi thì tự chuyển CPU), **Card đồ hoạ (GPU)** (luôn dùng card), **CPU** (không dùng card — cả tách giọng; chậm hơn, hợp máy có card hay lỗi). Đổi lúc giọng nói đang bật thì tự khởi động lại.
- 🛠️ Nút **Thử lại card đồ hoạ** ở trang Giọng nói giờ khởi động lại máy chủ giọng nói để dùng lại card thật sự.

## [0.5.1] — 2026-11-27

**Lồng tiếng không còn lỗi 500 khi card đồ hoạ trục trặc**

- 🛠️ **Card đồ hoạ lỗi thì tự đọc bằng CPU**: driver NVIDIA cũ, card không hợp thư viện hay hết bộ nhớ card trước đây làm lồng tiếng báo "500 Internal Server Error". Giờ máy chủ giọng nói tự chuyển sang CPU và đọc lại đúng câu đó — video vẫn được lồng tiếng (chậm hơn). Hết bộ nhớ card thì dọn bộ nhớ, thử lại card 1 lần trước.
- ✨ Trang **Giọng nói** báo khi đang chạy CPU vì card lỗi (kèm chi tiết kỹ thuật) và có nút **Thử lại card đồ hoạ** — bấm sau khi cập nhật driver.
- 🛠️ Lỗi lồng tiếng chưa lường trước giờ hiện đúng tên lỗi thay cho chữ "Internal Server Error" chung chung.

## [0.5.0] — 2026-11-26

**Mẫu edit kiểu CapCut cho từng kênh: intro / outro, chữ, logo, bộ lọc, nhạc — kéo thả**

- ✨ **Mẫu edit của kênh** (Cài đặt kênh › Edit & lồng tiếng › **Mở trình Mẫu edit**): cửa sổ riêng bố cục kiểu CapCut — thư viện, trình phát, thuộc tính, dòng thời gian. Làm 1 lần, tự lưu vào kênh; mọi video kênh edit sau đó theo mẫu (áp sau bước che sub / phụ đề / lồng tiếng).
- ✨ **Intro / outro bằng video bạn làm sẵn**: kéo video vào ô Intro / Outro (độ dài tự khớp, tối đa 30 s), giữ / tắt tiếng, vừa khung (cắt cho đầy, nền mờ, nền màu), 16 kiểu chuyển cảnh.
- ✨ **Chữ & logo** kéo thả lên khung xem (8 kiểu chữ có sẵn, viền, hộp nền, hoạt ảnh, thời gian hiện), **bộ lọc** (9 kiểu) và **chỉnh màu** (sáng, tương phản, bão hoà, nhiệt độ màu, làm nét, hạt phim, tối 4 góc, phóng to chậm dần), **nhạc nền**, **thanh tiến độ**, **khung hình** 9:16 / 1:1 / 4:5 / 16:9, cắt đầu / cuối video bằng cách kéo mép trên dòng thời gian, tốc độ.
- ✨ **Thả file từ máy** vào cửa sổ để thêm vào thư viện (video, ảnh, nhạc — dùng chung mọi kênh). Ctrl+Z / Ctrl+Y hoàn tác, Delete xoá, Ctrl+D nhân đôi lớp.
- ✨ **Render thử** xuất bản thật bằng FFmpeg trên video xem thử: video đã edit / đã tải của kênh, video tải lên, hoặc **video mẫu dựng sẵn 9:16** (luôn có, kể cả khi app vừa cài). **Chép mẫu** sang kênh khác.
- 🎨 Lật ngang / nghiêng / màu phủ của kênh chuyển vào trình Mẫu edit; trang Cài đặt kênh chỉ còn thẻ tóm tắt mẫu.

## [0.4.2] — 2026-11-26

**App nhẹ hơn khi đang chạy tự động**

- ⚡ **App nhẹ hơn khi đang chạy tự động**: trang không còn vẽ lại mỗi 3 giây chỉ vì có dòng nhật ký mới — đo trên trang Hôm nay với 40 video chờ duyệt: CPU của cửa sổ giảm từ ~16% xuống ~1% một nhân, số lần vẽ lại trang 13 → 4 lần / 40 giây.
- ⚡ Video chờ duyệt hiện bằng **ảnh thu nhỏ** thay cho trình phát video: cửa sổ không phải mở lại và giải mã từng file video mỗi lần cập nhật (số phần tử trang giảm ~10 lần).

## [0.4.1] — 2026-11-26

**Trang Hướng dẫn trong app**

- ✨ **Trang Hướng dẫn** (menu Hệ thống): mục **Bắt đầu** liệt kê các bước thiết lập lần đầu — AI, Douyin, tài khoản, nguồn, bật kênh, model giọng nói, Chạy tự động, duyệt video đầu tiên — tự đánh dấu bước đã xong, nút đi thẳng tới chỗ cần làm. Bên dưới là hướng dẫn theo chủ đề (quy trình 1 video, nguồn & lọc, duyệt + phím tắt, lịch đăng, lồng tiếng, TikTok, captcha, proxy, chạy tự động, cập nhật & sao lưu) kèm mục lục.
- 🛠️ Trang kênh: nhãn trạng thái dài ("Đã lên lịch trên Facebook") không còn đè lên cột Thời điểm.

## [0.4.0] — 2026-11-26

**Thanh trạng thái dưới đáy, menu kênh bật / tắt nhanh, trang Hôm nay gọn hơn**

- 🎨 **Thanh trạng thái dưới đáy cửa sổ**: Hệ thống (ổn định / N việc cần xử lý) · Douyin · Tải Douyin · Giọng nói.
  Số phiên bản nằm cạnh tên app ở đầu menu.
- ✨ **Menu kênh**: bấm ảnh đại diện để bật / tắt kênh (ảnh xám = đang tắt), bấm tên để mở Cài đặt kênh. Bấm chữ
  "Kênh" mở trang **Tất cả kênh** (tìm, bật / tắt nhanh). Nhiều kênh thì menu chỉ hiện 4 kênh đầu + "N kênh khác".
- 🎨 **Trang Hôm nay**: bỏ ô tổng quan và dây chuyền video, dải video chờ duyệt to hơn; Lịch hôm nay và Kênh chia đôi
  cột phải.
- ✨ Danh sách **Chờ edit**: ảnh + tên kênh, lọc theo kênh, nút *Edit ngay*.
- 🛠️ Video đã tải chỉ có tiếng, hình đen (file gốc H.265) → phát bản H.264 từ Douyin.
- 🛠️ Xem video gốc Douyin: hiện "Đang lấy video…" khi chờ và lý do cụ thể khi lỗi.
- Bỏ phím tắt Ctrl+1–6 / Ctrl+K.

## [0.3.13] — 2026-11-26

- 🎨 **Trang Hôm nay vừa 1 màn hình**, không phải cuộn (cửa sổ từ 1181 × 700).
- Video chờ duyệt thành 1 dải ngang tự co theo chiều cao cửa sổ, lăn chuột để lướt; video tự duyệt có nhãn *Tự duyệt*.
- Lịch hôm nay / Kênh tự cuộn bên trong; **Nhật ký** thành nút mở cửa sổ nhỏ.

## [0.3.12] — 2026-11-26

- 🎨 Bỏ khối *Đang làm / Tiếp theo* khỏi trang Hôm nay — bấm thẻ **Chạy tự động** để mở hộp: trạng thái, việc đang làm
  (từng bước, nút **Dừng**), danh sách việc tiếp theo đúng thứ tự. Hộp tự cập nhật 2 giây / lần.

## [0.3.11] — 2026-11-26

- 🛠️ Nút thu nhỏ / phóng to / đóng sát đúng mép phải cửa sổ.

## [0.3.10] — 2026-11-26

- 🎨 Nút cửa sổ nằm sát góc trên phải như app Windows; vẫn kéo 4 mép để đổi kích thước, phóng to rồi thu về giữ đúng
  kích thước cũ.

## [0.3.9] — 2026-11-26

- ✨ **Cửa sổ nổi hướng dẫn captcha Douyin** luôn nổi ở mép phải màn hình: tự nhận ra dạng captcha (kéo ảnh, xoay ảnh,
  mảnh ghép, bấm chữ theo thứ tự, bấm vào ảnh, mã tin nhắn), chỉ hiện 2–3 bước cho đúng dạng đó kèm câu hỏi đã dịch.
- Nút **Mở cửa sổ Douyin** / **Đã giải xong**, giải xong tự đóng. Xem thử: Cài đặt › Douyin › *Xem thử cửa sổ hướng
  dẫn*. dytool không tự giải captcha.

## [0.3.8] — 2026-11-26

- ✨ **Tự gắn proxy tĩnh** cho tài khoản Facebook / TikTok mới lần đầu Đăng nhập — mỗi hồ sơ 1 proxy khác nhau, kiểm
  tra trước, proxy chết thì thử cái kế. Không đụng hồ sơ đã có proxy / đã đăng nhập.
- ✨ **Proxy xoay**: mẫu sẵn Proxy.vn, TMProxy, KiotProxy hoặc link API bất kỳ; cổng cố định + link đổi IP; cổng tự
  xoay. Nút **Đổi IP** (kiểm tra luôn, hiện IP mới). Proxy riêng cho tìm / tải Douyin, tuỳ chọn tự đổi IP khi gặp
  captcha. Key chỉ lưu trên máy.

## [0.3.7] — 2026-11-25

- ✨ **Thêm nhiều nguồn 1 lần** — mỗi dòng 1 từ khoá / 1 link kênh, xem trước bản dịch tiếng Trung từng dòng.
- ✨ **Quét mọi thời gian**, mặc định xếp theo nhiều like, 50 video / lần; nguồn Kênh lấy mọi video của kênh.
- ✨ Video bị lọc ghi rõ lý do ("ít like (101 < 1.000)", "quá dài (186 s > 180 s)").
- ✨ **Xem video gốc trước khi tải** (không lưu file, tua được).
- ✨ Tự nhận ra captcha Douyin, mở douyin.com để giải, tạm ngừng tìm (tải / edit vẫn chạy); câu hỏi captcha dịch sang
  tiếng Việt.
- *Quét nguồn ngay* chạy cả khi tắt Chạy tự động; *Edit ngay* dùng được cho video "Tìm thấy".
- 🎨 Bỏ bo góc toàn app, chế độ Sáng có menu trái sáng; Sáng / Tối / Tự động chuyển vào Cài đặt › Giao diện, không
  còn nháy khi đổi.

## [0.3.6] — 2026-11-25

- ✨ **Giọng nói — 3 tab mới**: *Đọc hàng loạt* (mỗi dòng 1 file + file ghép + .zip), *Lồng tiếng video* (video tiếng
  Trung bất kỳ trên máy, theo Cài đặt kênh), *Giọng → chữ* (.txt + .srt). Thêm ~600 ngôn ngữ OmniVoice.
- ✨ **Trình duyệt no1tdBrowser**: dấu vân tay Windows, macOS, Linux và Android; mục **Khởi động** mới (tần số quét, QUIC,
  ẩn tên hồ sơ, WebRTC…).

## [0.3.5] — 2026-11-25

- ✨ **Lồng tiếng không cần cài VoiceStudio** — model OmniVoice chạy ngầm ngay trong dytool, tốc độ bằng VoiceStudio.
  Model 3,3 GB tải 1 lần, kiểm tra mã băm; giọng đã lưu và từ điển phát âm được chép sang, giữ nguyên tên.
- ✨ **Trình cài mới** cùng kiểu với app: liệt kê từng thứ sẽ tải (dung lượng, nguồn, thứ đã có), tiến độ từng file,
  tốc độ, nút Thử lại.
- ✨ Màn hình khởi động bật sẵn bộ tải Douyin và máy chủ giọng nói; máy chủ giọng nói tự tắt khi rảnh để trả VRAM.
- ⚡ Khởi động nhanh, nhẹ máy hơn; ảnh đại diện kênh; tự lấy link bài đã đăng; sửa đăng TikTok Studio giao diện mới.

## [0.3.4] — 2026-11-21

- 🛠️ Bấm Cập nhật trong app mà dytool biến mất, không cập nhật — đã sửa ở cả trình cài lẫn app.
- 🛠️ Cài lại thư viện không còn đổi bản GPU về CPU trên máy có card NVIDIA.

## [0.3.3] — 2026-11-21

- ✨ Tự xử lý máy chặn chạy chương trình trong AppData (lỗi "side-by-side") — chép nhân trình duyệt ra `C:\ShardX`.
- ⚡ Trang Cài đặt mở trong ~0,2 giây (trước ~1,3 giây); thanh trạng thái làm mới ~0,03 giây (trước ~4 giây).

## [0.3.2] — 2026-11-21

- ✨ **Tự cập nhật trong app** (kiểm tra SHA256, cài và mở lại).
- ✨ Trang **Cài đặt** chung; **tăng tốc bằng card NVIDIA** (tách giọng nhanh ~3×); tự cài WebView2 nếu thiếu.
- 🛠️ Soát toàn bộ app: không đăng trùng / đăng nhầm, chặn trang web lạ điều khiển dytool, lịch đăng luôn theo giờ
  Việt Nam, video không còn kẹt, tự dọn file cũ, không chặn Windows tắt máy.

## [0.3.1] — 2026-11-21

- Trình cài: trang Hoàn tất có ô mở ShardBrowser / VoiceStudio lần đầu.

## [0.3.0] — 2026-11-21

- ✨ **Bản app Windows đầu tiên**: trình cài kiểu Windows 11, cửa sổ riêng, thu xuống khay.
- ✨ **TikTok**: kênh riêng hoặc đăng kèm cùng giờ với Page Facebook.
- ✨ Mỗi tài khoản 1 hồ sơ trình duyệt chống phát hiện riêng, tự tạo khi Đăng nhập.

[0.4.2]: https://github.com/snopvsreal/dytool/releases/tag/v0.4.2
[0.4.1]: https://github.com/snopvsreal/dytool/releases/tag/v0.4.1
[0.4.0]: https://github.com/snopvsreal/dytool/releases/tag/v0.4.0
[0.3.13]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.13
[0.3.12]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.12
[0.3.11]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.11
[0.3.10]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.10
[0.3.9]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.9
[0.3.8]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.8
[0.3.7]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.7
[0.3.6]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.6
[0.3.5]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.5
[0.3.4]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.4
[0.3.3]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.3
[0.3.2]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.2
[0.3.1]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.1
[0.3.0]: https://github.com/snopvsreal/dytool/releases/tag/v0.3.0
