<div align="center">

<img src="docs/images/banner.png" alt="dytool — dựng video, giọng nói AI, tự tạo video, reup Douyin" width="100%">

<br>

**Một app Windows cho mọi việc làm video: dựng video, lồng tiếng và giọng đọc AI, tự tạo video, reup Douyin. AI chạy ngay trên máy.**

[![Phiên bản](https://img.shields.io/github/v/release/snopvsreal/dytool?label=phi%C3%AAn%20b%E1%BA%A3n&color=0f766e&style=flat-square)](https://github.com/snopvsreal/dytool/releases/latest) [![Lượt tải](https://img.shields.io/github/downloads/snopvsreal/dytool/total?label=l%C6%B0%E1%BB%A3t%20t%E1%BA%A3i&color=0f766e&style=flat-square)](https://github.com/snopvsreal/dytool/releases) [![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows&logoColor=white)](#-cài-đặt) [![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](pyproject.toml) [![Cập nhật](https://img.shields.io/github/last-commit/snopvsreal/dytool?label=c%E1%BA%ADp%20nh%E1%BA%ADt&color=555&style=flat-square)](https://github.com/snopvsreal/dytool/commits/main)

[**Tải bản mới nhất**](https://github.com/snopvsreal/dytool/releases/latest) · [Giao diện](#-giao-diện) · [Tính năng](#-tính-năng) · [Cài đặt](#-cài-đặt) · [Bắt đầu](#-bắt-đầu-trong-5-phút) · [Có gì mới](CHANGELOG.md) · [Lập trình viên](docs/DEVELOPMENT.md)

</div>

---

## ✨ dytool là gì?

**dytool** là app desktop cho Windows. Mở app là vào **Trang chủ**: ba chức năng chính Reup, Create, Edit. Mỗi
chức năng có menu riêng; cái nào không dùng thì ẩn ở Cài đặt.

| | Làm gì |
|---|---|
| **Giọng nói** | Lồng tiếng video, đọc văn bản, giọng → chữ và phụ đề, đổi giọng, nhân bản giọng, sách nói |
| **Edit** | Dựng video nhiều lớp ngay trong app: cắt ghép, chữ, hiệu ứng, sửa từng câu lồng tiếng |
| **Create** | Tự tạo video từ đầu: gõ chủ đề bất kỳ là có video đồ hoạ động kèm giọng đọc; bài toán tự sinh đề, kiểm tra lại đáp án |
| **Reup** | Tìm video Douyin đang hot, xoá chữ Trung, dịch, lồng tiếng Việt, duyệt rồi đăng theo lịch lên Facebook / TikTok |

**Tài khoản** và **Trình duyệt** nhiều hồ sơ dùng chung cho cả app. Dây chuyền của Reup:

<p align="center">
  <img src="docs/images/pipeline.png" alt="Quét › Tải › Edit › Lồng tiếng › Duyệt › Đăng" width="100%">
</p>

- 🖥️ **App thật, không phải web** — cửa sổ riêng kiểu app hiện đại, bảng bên phải có tab, thu xuống khay, chạy nền cả ngày.
- 🔒 **AI chạy trên máy bạn** — giọng nói, nhận dạng lời, đọc chữ trên video, tách giọng, xoá chữ đều chạy cục bộ; không cần API key.
- 🇻🇳 **Làm cho người Việt** — giao diện, phụ đề, giọng đọc, đọc số kiểu Việt, giờ đăng theo giờ Việt Nam.

## 📸 Giao diện

<p align="center">
  <img src="docs/images/app-home.png" alt="Trang chủ dytool" width="100%">
  <br><sub><b>Trang chủ</b> — ba chức năng chính</sub>
</p>

<p align="center">
  <img src="docs/images/app-today.png" alt="Trang Hôm nay" width="100%">
  <br><sub><b>Hôm nay</b> — video chờ duyệt, chờ edit, lịch đăng hôm nay và các kênh, gọn trong 1 màn hình</sub>
</p>

<table>
<tr>
<td width="50%"><img src="docs/images/app-review.png" alt="Duyệt video ở bảng bên phải"></td>
<td width="50%"><img src="docs/images/app-create.png" alt="Video toán tự dựng"></td>
</tr>
<tr>
<td align="center"><sub><b>Duyệt</b> — video mở ở bảng bên phải: xem, sửa caption, cover, intro / outro, chọn giờ đăng</sub></td>
<td align="center"><sub><b>Create</b> — video toán hoạt họa tự dựng, ý tưởng, dạng bài</sub></td>
</tr>
<tr>
<td><img src="docs/images/app-calendar.png" alt="Lịch đăng 7 ngày"></td>
<td><img src="docs/images/app-channel.png" alt="Trang kênh"></td>
</tr>
<tr>
<td align="center"><sub><b>Lịch đăng</b> — 7 ngày × khung giờ mọi kênh, kéo thả để đổi giờ</sub></td>
<td align="center"><sub><b>Trang kênh</b> — video theo trạng thái, nhịp đăng, nguồn video</sub></td>
</tr>
</table>

<p align="center"><img src="docs/images/app-today-dark.png" alt="Chế độ tối" width="70%"><br><sub><b>Chế độ tối</b> — Sáng / Tối / Tự động theo Windows</sub></p>

<p align="center"><sub>Ảnh chụp với dữ liệu mẫu.</sub></p>

## 🚀 Tính năng

<table>
<tr>
<td width="50%" valign="top">

### 🔎 Reup — tìm video hot trên Douyin
- Gõ **từ khoá tiếng Việt**, AI viết cụm tìm kiếm người Trung hay gõ (xem nghĩa, đổi cụm khác)
- Theo dõi **kênh Douyin**, thêm hàng loạt nguồn, gợi ý từ khoá / kênh từ video bạn đã duyệt
- Lọc like, độ dài, **bỏ qua video AI**, video reup trùng, tác giả / từ bị chặn
- Chấm **điểm video** theo like, chia sẻ, lưu — làm video đáng làm trước
- **Xem video gốc trước khi tải**; Douyin đòi captcha → dịch câu hỏi sang tiếng Việt ngay trên tab trình duyệt

</td>
<td width="50%" valign="top">

### 🎬 Reup — edit tự động
- **Xoá sạch chữ Trung bằng AI** (STTN), chữ có nghĩa dịch và in lại tiếng Việt đúng chỗ
- **Phóng to bằng AI** (Real-ESRGAN) video mờ lên 1080p; lật, nghiêng, phủ màu
- Phụ đề Việt kiểu video ngắn, né mặt người, karaoke tô từng từ
- **Cover tự động**: AI chọn khung đẹp + tiêu đề; **intro mở bằng cao trào**, outro mời theo dõi
- **Trình edit kiểu CapCut** để sửa tay khi cần; tự kiểm tra bản cuối trước khi duyệt

</td>
</tr>
<tr>
<td valign="top">

### 🎙️ Lồng tiếng & Giọng nói
- Demucs tách giọng, Whisper nghe lời, AI dịch **vừa khít thời lượng**, soát lại cả bài
- **Mỗi nhân vật 1 giọng**, nhận nam / nữ, giữ tiếng cười / tiếng mèo của bản gốc
- Model **OmniVoice** chạy trên máy; tuỳ chọn **G-OmniVoice** tinh chỉnh tiếng Việt
- Trang **Giọng nói**: đọc văn bản, nhiều dòng, sách nói, truyện nhiều giọng, đổi giọng, giọng → chữ
- Kho giọng: nhân bản từ file của bạn, thiết kế bằng mô tả, 39 giọng tiếng Việt có giấy phép

</td>
<td valign="top">

### 🧮 Create — video tự dựng
- **Theo mô tả**: gõ câu hỏi hoặc ý tưởng về chủ đề bất kỳ → AI soạn kịch bản kèm nguồn → bạn duyệt → video đồ hoạ động có giọng đọc, phụ đề; sửa tiếp bằng lời
- **Toán tư duy**: quy luật dãy số, mẹo tính nhẩm, phương trình hình khối, toán đố có lời
- **Giải toán hoạt họa**: phương trình, bất phương trình (trục số), hằng đẳng thức, phân thức, GTNN / GTLN, "Tìm chỗ sai"
- Công thức **biến hình từng bước** (KaTeX); dán ảnh đề có sẵn, sửa từng bước trước khi dựng
- Đề và đáp án do máy tính, **kiểm tra lại bằng cách khác**; mã đề để tạo lại đúng đề
- **Trò chuyện với AI** để nghĩ ý tưởng video, lưu lại, bấm Tạo video

</td>
</tr>
<tr>
<td valign="top">

### 📅 Duyệt & đăng theo lịch
- Duyệt ở **bảng bên phải** — sửa caption (AI viết lại), cover, giờ đăng; có **Hoàn tác**
- **Lịch đăng 7 ngày** kéo thả, *Tự xếp* theo khung giờ từng kênh
- Đăng **Reels Facebook** (Business Suite) và **TikTok** (TikTok Studio), hẹn giờ, **đăng kèm** FB → TikTok
- Tự lấy **link bài**, số liệu bài đã đăng, báo lý do nếu bài không lên
- Không bao giờ đăng trùng 1 video; thông báo qua **Telegram**

</td>
<td valign="top">

### 👥 Tài khoản & trình duyệt
- Mọi tài khoản ở 1 trang: Douyin, Facebook, TikTok, AI (Claude / Codex / Antigravity CLI), ElevenLabs, Hugging Face
- Mỗi tài khoản 1 **hồ sơ trình duyệt** riêng (no1tdBrowser, dấu vân tay, proxy tĩnh / xoay)
- **Trình duyệt ngay trong app**: link mở ở tab bên phải bằng đúng hồ sơ của tài khoản
- Đăng nhập do bạn tự làm — dytool không đọc mật khẩu; passkey qua Windows Hello
- **Tự cập nhật trong app**, sao lưu / khôi phục, dọn dung lượng, điều khiển từ điện thoại trong mạng nhà

</td>
</tr>
</table>

## 📦 Cài đặt

<table>
<tr>
<td width="50%"><img src="docs/images/installer-welcome.png" alt="Trình cài: liệt kê từng thứ sẽ tải"></td>
<td width="50%"><img src="docs/images/installer-progress.png" alt="Trình cài: tiến độ từng bước"></td>
</tr>
<tr>
<td align="center"><sub>Biết trước sẽ tải gì, bao nhiêu, từ đâu</sub></td>
<td align="center"><sub>Thấy rõ từng bước, file, tốc độ tải</sub></td>
</tr>
</table>

1. Tải **[`dytool-Setup-<phiên bản>.exe`](https://github.com/snopvsreal/dytool/releases/latest)** và chạy —
   không cần quyền admin, cài vào `C:\dytool`.
   > Windows SmartScreen có thể cảnh báo vì file chưa ký số: bấm **More info → Run anyway**.
2. Trình cài tự tải Python, thư viện AI, FFmpeg, trình duyệt no1tdBrowser, bộ tải Douyin và model giọng nói.
   Lần đầu mất **15–30 phút** (cần mạng ổn định); thứ máy đã có thì bỏ qua.
3. Mở **dytool** từ Desktop / Start Menu. App vào thẳng Trang chủ; giọng nói chỉ nạp khi bạn dùng tới (lần đầu chờ khoảng 1 phút).

**Cấu hình gợi ý**

| | Tối thiểu | Khuyên dùng |
|---|---|---|
| Hệ điều hành | Windows 10 64-bit (cả bản LTSC) | Windows 11 |
| RAM | 8 GB | 16 GB |
| Card đồ hoạ | Không bắt buộc (chạy CPU) | NVIDIA GTX 10xx trở lên, 4 GB VRAM — tách giọng nhanh ~3× |
| Ổ đĩa trống | ~12 GB | SSD |

**Cập nhật:** app tự báo khi có bản mới — bấm **Cập nhật** (Cài đặt › Ứng dụng). Cài đè hay gỡ cài đều **giữ nguyên**
dữ liệu (`data\`, `config.yaml`). Lỗi thư viện: Start Menu › **dytool - Cài đặt lại thư viện**.

## ⚡ Bắt đầu trong 5 phút

Chỉ cần đọc văn bản, giọng → chữ hay dựng video thì chọn công cụ ở Trang chủ là dùng được. Các bước dưới đây dành cho việc **reup và đăng kênh**:

1. **Tài khoản › AI** — bấm *Cài* rồi *Đăng nhập* 1 trong Claude / Codex / Antigravity CLI (đăng nhập bằng tài khoản, không
   cần API key). AI dùng để dịch, viết caption, chọn cover và nghĩ ý tưởng.
2. **Tài khoản › Douyin** — *Đăng nhập* trong tab trình duyệt mở ra bên phải.
3. **Tài khoản** — *Thêm tài khoản* Facebook hoặc TikTok → *Đăng nhập*. dytool tự tạo hồ sơ trình duyệt riêng và tự tìm
   các Page của bạn.
4. Mở **kênh** ở menu trái → tab **Cài đặt**: thêm nguồn (từ khoá tiếng Việt hoặc link kênh Douyin), chọn kiểu edit,
   giọng đọc, khung giờ đăng, rồi bật kênh.
5. Bật **Chạy tự động** ở menu Reup. Video edit xong hiện ở trang **Hôm nay** — duyệt là xong.

Muốn dựng video toán: **Create** ở Trang chủ → **Tạo video**.

Trong app có trang **Hướng dẫn**: các bước trên tự đánh dấu khi bạn làm xong, kèm hướng dẫn chi tiết từng tính năng.

> [!TIP]
> Đóng cửa sổ = thu xuống khay (cạnh đồng hồ), dytool vẫn edit và đăng theo lịch. Thoát hẳn: chuột phải icon ở khay →
> **Thoát dytool**.

## ❓ Câu hỏi thường gặp

<details>
<summary><b>Có cần API key hay trả phí dịch vụ nào không?</b></summary>

Không. AI dịch dùng CLI của Claude / Codex / Antigravity đăng nhập bằng tài khoản của bạn. Giọng nói (OmniVoice), nhận
dạng giọng (Whisper), đọc chữ trên video (RapidOCR) và tách giọng (Demucs) đều chạy ngay trên máy.
</details>

<details>
<summary><b>Douyin báo captcha thì làm sao?</b></summary>

dytool tự nhận ra, tạm ngừng tìm kiếm (tải / edit vẫn chạy) và mở douyin.com ở tab trình duyệt bên phải, kèm thanh dịch câu hỏi
captcha sang tiếng Việt và cách làm. Bạn tự giải rồi bấm **Đã giải xong**. dytool không tự giải captcha.
</details>

<details>
<summary><b>dytool có tự đăng bài khi tôi chưa duyệt không?</b></summary>

Mặc định mọi video phải qua hộp duyệt. Bạn có thể bật *Tự đăng, không duyệt* cho từng kênh — video đó vẫn hiện nhãn
**Tự duyệt** để bạn đổi giờ / giữ lại trước khi gửi lên nền tảng. Bài đăng lỗi giữa chừng **không bao giờ tự đăng
lại**, tránh trùng bài.
</details>

<details>
<summary><b>Máy không có card NVIDIA có chạy được không?</b></summary>

Được. Trình cài tự chọn bản CPU; chỉ chậm hơn ở bước tách giọng và đọc lồng tiếng. Máy có card NVIDIA (GTX 10xx trở
lên) được cài bản GPU tự động.
</details>

<details>
<summary><b>Có chạy trên macOS không?</b></summary>

App desktop và trình cài chỉ dành cho Windows. Trên macOS (Apple Silicon) có thể chạy từ mã nguồn với giao diện web —
xem [hướng dẫn cho lập trình viên](docs/DEVELOPMENT.md).
</details>

## 🧩 Dựng trên các dự án mã nguồn mở

| Thành phần | Dự án |
|---|---|
| Tải Douyin | [JoeanAmier/TikTokDownloader](https://github.com/JoeanAmier/TikTokDownloader) (GPL-3.0) |
| Giọng nói | [k2-fsa/OmniVoice](https://github.com/k2-fsa/OmniVoice), [G-OmniVoice](https://huggingface.co/g-group-ai-lab/g-omnivoice) (Apache-2.0) |
| Nghe lời | [SYSTRAN/faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT) |
| Tách giọng | [facebookresearch/demucs](https://github.com/facebookresearch/demucs) (MIT) |
| Đọc phụ đề trên video | [RapidAI/RapidOCR](https://github.com/RapidAI/RapidOCR) (Apache-2.0) |
| Nhận giọng nam / nữ | [JaesungHuh/voice-gender-classifier](https://github.com/JaesungHuh/voice-gender-classifier) (MIT) |
| Trình duyệt no1tdBrowser | Dựa trên [ProxyShard/ShardBrowser](https://github.com/ProxyShard/ShardBrowser) — SDK ShardX (MIT) |
| Đăng TikTok | [wkaisertexas/tiktok-uploader](https://github.com/wkaisertexas/tiktok-uploader) (MIT) |
| Xoá chữ trên video | [researchmm/STTN](https://github.com/researchmm/STTN) (MIT) |
| Phóng to video | [xinntao/Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) (BSD-3) |
| Video theo mô tả | [HyperFrames](https://github.com/heygen-com/hyperframes) (Apache-2.0) |
| Công thức toán | [KaTeX](https://github.com/KaTeX/KaTeX) (MIT), [SymPy](https://github.com/sympy/sympy) (BSD) |
| Edit video | [FFmpeg](https://ffmpeg.org) |
| Giao diện | [FastAPI](https://github.com/fastapi/fastapi), [htmx](https://github.com/bigskysoftware/htmx), [pywebview](https://github.com/r0x0r/pywebview) |
| Font chữ | [Be Vietnam Pro](https://github.com/bettergui/BeVietnamPro) (OFL) |
| Từ điển từ ghép | [vntk/dictionary](https://github.com/vntk/dictionary) (MIT) |

## ⚠️ Lưu ý sử dụng

dytool là công cụ hỗ trợ. Bạn tự chịu trách nhiệm về bản quyền nội dung đăng lại và việc tuân thủ điều khoản của
Douyin, Facebook, TikTok. Hãy ghi nguồn, biên tập nội dung có giá trị riêng và đăng ở nhịp vừa phải.

<div align="center">
<br>
<sub>Làm tại Việt Nam 🇻🇳 · <a href="CHANGELOG.md">Có gì mới</a> · <a href="https://github.com/snopvsreal/dytool/issues">Báo lỗi / góp ý</a></sub>
</div>
