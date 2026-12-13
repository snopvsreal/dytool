# Giải toán hoạt họa — đề xuất kỹ thuật

Phạm vi: Đại số (biến đổi biểu thức, hằng đẳng thức, rút gọn phân thức, phương trình / bất phương trình).
Nằm trong khu **dytool Create**, cạnh "Toán tư duy" — không đụng gì tới Reup.

## 0. Đã chốt (người dùng duyệt 2026-12-11)

| # | Câu hỏi | Quyết định |
|---|---|---|
| 1 | Ai sinh đề Mode B | **Python sinh đề theo mẫu**, chốt nghiệm / kết quả đẹp trước (nhanh, "Đổi số" / hàng loạt dễ). AI chọn dạng, chọn bẫy sai trọng tâm, viết lời thoại. Schema giữ chỗ cho chế độ AI tự nghĩ đề có lời văn sau này (`source_meta.generator`: `template` \| `ai`). |
| 2 | Dựng hình / xuất | JS dựng hình trong trang HTML + Playwright `seek(t)` chụp khung + FFmpeg ghép tiếng. **Engine JS tách thành module độc lập** (không phụ thuộc htmx / app.css / API dytool — chỉ nhận scene JSON) để sau dùng lại trên web. |
| 3 | FPS | Mặc định **30**, cấu hình nâng **60** (`canvas.fps`). |
| 4 | Mode A bằng ảnh | AI CLI đọc ảnh ra biểu thức / LaTeX, sửa ở màn duyệt. **Có bước cắt vùng ảnh** trước khi gửi AI (tránh đọc nhầm bài bên cạnh khi chụp cả trang). |
| 5 | Giao diện / nhịp | Nền tối + 1 màu nhấn như Toán tư duy (`render.INK / MUTED / ACCENT`). **Watermark góc: có, bật / tắt** trong cấu hình. **Đếm ngược "Dừng lại đoán thử": tuỳ chọn, mặc định bật, 2–3 s**, đặt ngay trước bước có bẫy sai hoặc trước kết quả cuối. |
| 6 | Bước sai cố ý | Tuỳ chọn. **Mặc định BẬT** với chuyên đề có bẫy kinh điển (chuyển vế đổi dấu, nhân / chia số âm, điều kiện xác định); tắt được để giải thẳng ngắn gọn. |
| 7 | Thứ tự dạng | **Phương trình bậc nhất → Bất phương trình → Hằng đẳng thức → Rút gọn phân thức.** Làm mượt hẳn phương trình bậc nhất (Phase 1) rồi mới mở rộng. |
| 8 | Lưu trữ | Chỉ **Thư viện khu Create** như Toán tư duy — không vào Chờ duyệt, không tự đăng. |

### Lưu ý kỹ thuật (người dùng bổ sung)

1. **SymPy `evaluate=False` khi tách mảnh.** Bước ghép token parse biểu thức giữ nguyên cấu trúc chưa rút gọn
   (`parse_expr(..., evaluate=False)`, vế trái / phải parse riêng, không dựng `Eq` có đánh giá) — nếu không
   `5*x - 2*x` tự thành `3*x` và mất mảnh. Chỉ đánh giá đầy đủ khi so tập nghiệm / điều kiện xác định.
   Lưu ý thêm: `evaluate=False` vẫn có thể đổi thứ tự số hạng trong `Add` (sắp xếp nội bộ) → thứ tự hiển thị lấy
   theo **thứ tự xuất hiện trong chuỗi gốc** (bộ tách tự đọc chuỗi thành số hạng có dấu, sympy chỉ dùng để nhận
   dạng từng số hạng), không theo `expr.args`.
2. **Tách / nhân bản mảnh (`split` / `clone`) có sẵn trong engine từ Phase 1.** Ví dụ `2(x − 3)` → `2x − 6`: mảnh
   `2` của bước trước là **nguồn** của 2 mảnh đích (`2` trong `2x` và `6`). Quy ước: mỗi mảnh đích có thể có
   `from: [id nguồn]`; một nguồn sinh nhiều đích = `clone` (bản sao bay từ vị trí nguồn tới từng đích, nguồn mờ
   dần); nhiều nguồn vào 1 đích = `merge`; nguồn biến vào trong ngoặc / tử số = `absorb` (thu nhỏ + mờ về đúng chỗ
   đích). Thuật toán FLIP vì vậy làm việc trên **cặp (nguồn → đích)** chứ không trên "cùng id": cùng id chỉ là
   trường hợp riêng 1 → 1. Phase 1 (phương trình bậc nhất) đã cần `merge` (5x, −2x → 3x) và `clone` (chia 2 vế
   cho 3: số 3 xuất hiện ở cả 2 mẫu).
3. **Kiểm tra số trong lời thoại có danh sách loại trừ.** Bỏ qua số đứng trong cụm ngữ cảnh: "hai vế", "cả hai
   vế", "bước một / hai…", "thứ nhất / thứ hai", "hai hạng tử", "một ẩn", "bậc nhất / bậc hai", "bình phương", "lập
   phương", "căn bậc hai", "một nửa", "lớp 8"… (danh sách ở 1 chỗ, mở rộng được). Chỉ kiểm tra số còn lại; lỗi kiểu
   này là **cảnh báo** trên màn duyệt, không tự bắt AI sinh lại. Bắt sinh lại chỉ khi sai toán (tập nghiệm, bước
   không tương đương).

---

## 1. Dùng lại được gì trong dytool

| Cần | Đã có | Ghi chú |
|---|---|---|
| Hàng chờ tạo video, Dừng, thanh tiến trình | `made/studio.py` (`Studio._loop`, khoá `worker._busy`, `progress.begin("made")` + `progress.plan`) | Thêm 1 `format` mới, không viết hàng chờ mới |
| Thư mục / trạng thái từng video | `data/made/<id>/meta.json`, Thư viện `/made/library` | Thêm `scene.json` (kịch bản đã duyệt) cạnh `puzzle.json` |
| Gọi AI | `ai.ask(prompt, images=)` — Claude / Codex / Gemini CLI, có gửi kèm ảnh | Mode A nhập đề bằng ảnh dùng luôn `images=` |
| Khung chat ý tưởng | `made/chat.py` + trang Ý tưởng | Mode B có thể bắt đầu từ 1 thẻ ý tưởng |
| Giọng đọc | `dub.VoiceStudio.speak` (OmniVoice), `studio._trim` cắt lặng, `dub._duration`, `vi_numbers.spoken` (đọc số kiểu Việt) | Mỗi bước 1 file wav như hiện nay |
| Mốc từng chữ trong câu đọc | `subtitles.word_timestamps` (faster-whisper, đang dùng cho phụ đề karaoke) | Để hình đổi đúng lúc giọng nói tới chữ "đổi dấu" |
| Trộn tiếng + tiếng hiệu ứng | `render.build_audio` (pop, ding, chuông tự tổng hợp) | Dùng nguyên |
| Ghép hình + tiếng ra MP4 | `render.encode`: khung RGB qua ống -> FFmpeg crf 18 + loudnorm | Chỉ đổi nguồn khung hình |
| Chromium điều khiển được | Playwright đã là thư viện của dytool, Chromium đã cài (`playwright install chromium`) | Dùng để chụp từng khung của trang hoạt họa |
| Hệ màu / font | `render.INK / MUTED / ACCENT`, Be Vietnam Pro | Giữ đúng 1 màu nhấn như Toán tư duy |
| Kiểm chứng toán | **sympy 1.14 đã có trong .venv** (torch kéo theo) | Không cần thêm thư viện |

Không dùng lại được: bộ vẽ numpy / Pillow của `render.py` / `board.py` cho phần công thức — vẽ công thức đẹp (phân
số, mũ, căn) bằng Pillow là tự viết lại TeX. Phần này chuyển sang trang HTML + KaTeX như bạn yêu cầu.

---

## 2. Phương án cho 3 điểm khó

### 2.1 Formula Morphing

Thư viện đã xem: KaTeX (MIT, 20,6k sao, cập nhật hôm qua) — vẽ công thức. Không có thư viện "morph công thức" cho
web đáng dùng: Manim (MIT) là Python + Cairo/OpenGL; Motion Canvas (MIT) có morph LaTeX nhưng là cả một khung dựng
riêng (TypeScript + Vite build), Remotion giấy phép riêng. → **Tự viết bộ morph nhỏ (~400–600 dòng JS) trên KaTeX.**

Cách làm:

1. **Công thức là danh sách token có id, không phải 1 chuỗi LaTeX.** Mỗi bước = `[{id, tex}]`. Dấu là token riêng
   (`+`, `−` tách khỏi số hạng) — "chuyển vế đổi dấu" = số hạng giữ id và trượt sang vế kia, token dấu đổi `+` → `−`.
2. Mỗi token vẽ bằng KaTeX bọc `\htmlId{id}{…}` (bật `trust` chỉ cho `\htmlId`) → đo được hộp của từng token sau khi
   KaTeX dàn trang xong (KaTeX tự lo phân số, mũ, ngoặc co giãn).
3. Chuyển bước N → N+1 kiểu **FLIP**: dựng sẵn bước N+1 (ẩn), đo vị trí từng id ở cả 2 bước, rồi:
   - id có ở cả hai → trượt + đổi cỡ (đường cong, không thẳng tắp như PowerPoint);
   - id chỉ có ở N → `cancel` (gạch chéo rồi mờ), `fade_out`, hoặc `merge` vào 1 id của N+1 (2 token bay vào nhau);
   - id chỉ có ở N+1 → `fade_in`, hoặc `split` mọc ra từ 1 id của N;
   - `flip_sign`: token dấu lật dọc + loé màu nhấn; `emphasize`: đổi màu / gạch chân; `wrap`: ngoặc mọc quanh nhóm
     (đặt nhân tử chung).
4. Chạy hiệu ứng bằng **Web Animations API ở chế độ tạm dừng**: trang có `window.seek(t)` đặt `currentTime` cho mọi
   animation → khung hình ở giây t luôn giống hệt nhau (xem trước trong app và xuất video ra cùng 1 kết quả).

**Ai gán id cho token?** Không để AI tự gán (AI sẽ gán lệch). AI / bộ sinh đề chỉ viết mỗi bước bằng biểu thức máy
đọc được (`"5*x - 2*x = 9 + 3"`) + gợi ý thao tác (`move 2*x R->L`). Một bước Python **"ghép token"** (sympy dựng
cây biểu thức → tách số hạng → so 2 bước liên tiếp: số hạng giống nhau giữ id, đổi vế kèm đổi dấu nhận ra
`flip_sign`, nhiều số hạng gộp thành 1 nhận ra `merge`) rồi mới xuất LaTeX từng token. Gợi ý của AI chỉ dùng khi có 2
cách ghép ngang nhau. Người dùng sửa ở màn duyệt cũng chỉ sửa biểu thức, id tự ghép lại.

### 2.2 Math Verification Layer

Đề xuất **sympy (Python)** thay vì mathjs / nerdamer:

- đã có sẵn, không thêm gì; mạnh hơn hẳn ở đúng phần cần (giải phương trình / bất phương trình, tập nghiệm, rút gọn
  phân thức, điều kiện xác định). mathjs (Apache-2.0, 15k sao) không giải phương trình; nerdamer (567 sao) yếu và ít
  người dùng; Compute Engine (MIT, 493 sao) còn non.
- kiểm chứng chạy ở máy chủ dytool, trước khi lưu `scene.json` — đúng chỗ chặn được video sai.

Kiểm tra cho từng video:

| Kiểm tra | Cách |
|---|---|
| Đáp án đúng | Thay nghiệm vào 2 vế đề gốc (sympy, số hữu tỉ chính xác, không số thực) |
| Mỗi bước tương đương bước trước | Phương trình / bất phương trình: so **tập nghiệm** (có tính điều kiện xác định); biểu thức: `simplify(a − b) == 0` và thử 20 bộ số ngẫu nhiên (bắt lỗi simplify) |
| Bước "sai cố ý" (mục lỗi sai kinh điển) | Phải KHÔNG tương đương — nếu lỡ đúng thì không phải lỗi sai, báo lại |
| Lời thoại khớp hình | Mọi con số trong lời thoại (sau `spoken`, trừ cụm ngữ cảnh ở mục 0 lưu ý 3) phải xuất hiện trong biểu thức của bước đó / bước trước — chỉ cảnh báo |
| Số "đẹp" (Mode B) | Nghiệm nguyên |≤ 20| hoặc phân số mẫu ≤ 10, hệ số ≤ 30, không có số âm ở chỗ học sinh mất gốc chưa học |
| Token khớp biểu thức | Ghép lại các token của bước → đọc lại bằng sympy → phải bằng biểu thức của bước |

Sai → lần 1 tự gửi AI kèm lỗi cụ thể ("bước 3 không tương đương bước 2: tập nghiệm {6/7} ≠ {4}") để sửa; lần 2 vẫn
sai → báo lỗi trên màn duyệt, không dựng video.

### 2.3 Xuất video

Đề xuất: **cùng 1 trang HTML vừa để xem trước vừa để xuất.**

- Xem trước: trang `/made/math/<id>/stage` trong app (WebView2) phát thật với `<audio>` — thấy đúng thứ sẽ ra video.
- Xuất: Python mở trang đó trong Chromium ẩn (Playwright), cỡ 1080×1920, gọi `seek(i/fps)` rồi chụp khung (CDP
  `Page.captureScreenshot`), đẩy vào FFmpeg như `render.encode` hiện nay; tiếng = `build_audio`. Khung không đổi
  (đang đứng yên chờ giọng) thì dùng lại khung cũ như Toán tư duy đang làm.
- Ước lượng: ~40–70 ms / khung → video 60 s ở 30 khung/s ≈ 1,5–2 phút, 60 khung/s ≈ gấp đôi. Chậm hơn bộ vẽ numpy
  nhưng vẫn ngắn hơn phần đọc giọng (~30 s / câu trên GTX 1050 Ti).
- Đã cân nhắc và không chọn: (a) WebCodecs + mediabunny mã hoá ngay trong trình duyệt — KaTeX là HTML, không vẽ
  thẳng lên canvas được; muốn vậy phải đổi sang MathJax SVG + tự vẽ canvas, tốn công gấp mấy lần; (b) quay màn hình
  (`startScreencast`) — không khớp khung, giật; (c) Manim — bạn đã loại.
- "Không phụ thuộc Python phía server": phần **dựng hình** hoàn toàn là JS trong trang; Python chỉ đóng vai người
  bấm chụp + FFmpeg (dytool vốn là app Python, không có server nào khác). Nếu bạn muốn xuất cả trong trình duyệt
  thường (không qua dytool) thì đó là phương án (a) — xem câu hỏi 4.

Khung hình theo tỉ lệ: sân khấu dàn bằng CSS theo biến `--W / --H` (đơn vị tương đối), 9:16 và 16:9 chỉ khác bảng bố
cục (vùng ghim đề 20 % trên / cột trái), không viết lại engine.

### 2.4 Audio-driven timing

1. Mỗi bước đọc 1 file wav (`speak` → `_trim` → đo độ dài thật, vd 4,2 s).
2. Whisper nghe lại file đó lấy mốc từng chữ (`word_timestamps`, như phụ đề karaoke) — ~1 s / bước.
3. Mỗi thao tác hình trong bước có **mốc neo** thay vì số giây: `{"word": "đổi dấu"}` (đúng lúc nói chữ đó),
   `{"frac": 0.3}` (30 % câu), `{"after": "say"}` (đọc xong). Thời lượng hiệu ứng co theo khoảng tới mốc kế tiếp
   (tối thiểu 0,35 s, tối đa 1,2 s). Không tìm thấy chữ neo → lùi về ước lượng theo âm tiết (`render.pre_time`).
4. Bước sau bắt đầu khi giọng bước trước xong + `GAP` 0,3 s. Tổng thời lượng video = tổng giọng đọc + nghỉ.

---

## 3. Hai lớp: kịch bản (AI viết) → cảnh đã biên dịch (engine đọc)

```
Mode A (đề có sẵn)  ─┐                    ┌─ sympy kiểm chứng ─┐
                     ├─> Kịch bản JSON ───┤                    ├─> Màn DUYỆT ─> đọc giọng ─> mốc thời gian ─> scene.json ─> trang hoạt họa ─> MP4
Mode B (chủ đề)     ─┘   (AI Director)    └─ ghép token / id ──┘     (sửa)                    (Whisper)        (đã biên dịch)
```

- **Kịch bản** (`script`): thứ AI được phép viết. Chỉ có biểu thức dạng máy đọc + chữ + tên thao tác. Không có toạ
  độ, không id token, không thời gian.
- **Scene đã biên dịch** (`scene`): dytool tự sinh từ kịch bản: token + id + LaTeX, thao tác morph, mốc thời gian
  tính từ giọng đọc. Renderer chỉ đọc file này.

### 3.1 Schema kịch bản (bản nháp)

```jsonc
{
  "schema": "dytool.mathscript/1",
  "mode": "topic",                       // "problem" (Mode A) | "topic" (Mode B)
  "source_meta": {                       // lưu kho đề sau này
    "domain": "algebra",                 // Phase 2: "geometry" | "graph"
    "topic": "linear_equation",          // linear_equation | linear_inequality | identity | rational_simplify | expand_factor | quadratic …
    "grade": 8,
    "level": "mat_goc",                  // mat_goc | co_ban | kha | gioi
    "focus_mistake": "chuyen_ve_quen_doi_dau",
    "tags": ["chuyển vế", "đổi dấu"],
    "input": {"kind": "topic", "text": "Phương trình bậc nhất hay sai dấu cho học sinh mất gốc"},
    "generator": "template",             // template (Python sinh theo mẫu) | ai (sau này: AI nghĩ đề lời văn)
    "seed": 81327,                       // "Đổi đề khác cùng dạng" = cùng dạng, seed khác
    "variant_of": null                   // id video gốc khi sinh hàng loạt
  },
  "answer_first": {                      // Mode B: chốt đáp án TRƯỚC, đề dựng ngược từ đây
    "answer": "x = 4",
    "why_nice": "nghiệm nguyên dương nhỏ"
  },
  "problem": {
    "prompt": "Giải phương trình",
    "math": "5*x - 3 = 2*x + 9",         // cú pháp sympy — nguồn sự thật để kiểm chứng
    "unknowns": ["x"],
    "domain_note": null                  // vd "x ≠ 2" cho phân thức — dytool tự tính lại, không tin AI
  },
  "answer": {"kind": "solution_set", "math": "{4}"},
  "options": {                         // mặc định theo chuyên đề, sửa được ở màn duyệt
    "mistake": true,                     // bước sai cố ý (mặc định bật khi có bẫy kinh điển)
    "countdown": {"on": true, "sec": 3, "before": "mistake"},   // "mistake" | "final"
    "watermark": true
  },
  "hook": "Bài này 10 bạn thì 7 bạn sai đúng một dấu. Bạn có nằm trong số đó không?",
  "scenes": [
    {
      "type": "algebra",                 // Phase 2 thêm "geometry" | "graph" cùng khung (steps + cues)
      "id": "solve",
      "steps": [
        {
          "id": "s0",
          "math": "5*x - 3 = 2*x + 9",
          "label": "Đề bài",
          "say": "Ta có năm x trừ ba bằng hai x cộng chín."
        },
        {
          "id": "s1",
          "math": "5*x - 2*x = 9 + 3",
          "op": {"kind": "move_terms", "terms": ["2*x", "-3"]},       // gợi ý cho bước ghép token
          "label": "Chuyển vế đổi dấu",
          "say": "Chuyển hai x sang trái, nó thành trừ hai x. Chuyển trừ ba sang phải, nó ĐỔI DẤU thành cộng ba.",
          "cues": [
            {"at": {"word": "sang trái"}, "do": "move", "terms": ["2*x"]},
            {"at": {"word": "đổi dấu"},   "do": "move", "terms": ["-3"], "stress": true}
          ]
        },
        {
          "id": "m1",
          "kind": "mistake",              // bước sai cố ý — kiểm chứng phải thấy KHÔNG tương đương
          "from": "s0",
          "math": "5*x + 2*x = 9 - 3",
          "label": "Sai ở đây!",
          "say": "Nhiều bạn chuyển vế mà quên đổi dấu, viết năm x cộng hai x bằng chín trừ ba. Ra x bằng sáu phần bảy — sai bét.",
          "result": "x = 6/7",
          "stamp": "SAI"
        },
        {
          "id": "s2",
          "math": "3*x = 12",
          "op": {"kind": "combine"},
          "label": "Thu gọn hai vế",
          "say": "Thu gọn: ba x bằng mười hai."
        },
        {
          "id": "s3",
          "math": "x = 4",
          "op": {"kind": "divide_both", "by": "3"},
          "label": "Chia hai vế cho 3",
          "say": "Chia hai vế cho ba, x bằng bốn."
        }
      ],
      "check": {                         // thử lại nghiệm — cũng là 1 cảnh có hình
        "substitute": {"x": "4"},
        "say": "Thử lại: vế trái mười bảy, vế phải cũng mười bảy. Chuẩn!"
      }
    }
  ],
  "outro": {"say": "Nhớ nhé: qua dấu bằng là phải đổi dấu. Lưu lại để khỏi quên!"},
  "caption": "Chuyển vế quên đổi dấu — lỗi mất điểm phổ biến nhất #toan8 #phuongtrinh"
}
```

### 3.2 Scene đã biên dịch (đoạn bước s0 → s1, renderer đọc)

```jsonc
{
  "schema": "dytool.mathscene/1",
  "canvas": {"aspect": "9:16", "w": 1080, "h": 1920, "fps": 30, "theme": "dark", "watermark": "@kenh"},
  "layout": {"pin": {"y": 0, "h": 0.2}, "stage": {"y": 0.2, "h": 0.65}, "label": {"y": 0.86}},
  "pin": {"tex": "5x-3=2x+9", "prompt": "Giải phương trình"},
  "audio": [{"step": "s1", "file": "clips/02.wav", "start": 6.8, "dur": 5.42,
             "words": [{"w": "chuyển", "t": 0.02}, {"w": "đổi dấu", "t": 3.91}]}],
  "steps": [
    {"id": "s0", "tokens": [
      {"id": "a", "tex": "5x"}, {"id": "sb", "tex": "-"}, {"id": "b", "tex": "3"},
      {"id": "eq", "tex": "="},
      {"id": "c", "tex": "2x"}, {"id": "sd", "tex": "+"}, {"id": "d", "tex": "9"}]},
    {"id": "s1", "tokens": [
      {"id": "a", "tex": "5x"}, {"id": "sc", "tex": "-"}, {"id": "c", "tex": "2x"},
      {"id": "eq", "tex": "="},
      {"id": "d", "tex": "9"}, {"id": "sb", "tex": "+"}, {"id": "b", "tex": "3"}],
     "transition": [
      {"op": "move",      "ids": ["c"],       "t": 7.10, "dur": 0.8, "path": "arc_over"},
      {"op": "morph",     "from": ["sd"], "to": ["sc"], "t": 7.10, "dur": 0.4},   // dấu + của 2x thành − (cặp nguồn -> đích)
      {"op": "move",      "ids": ["b", "sb"], "t": 10.71, "dur": 0.8, "path": "arc_under"},
      {"op": "flip_sign", "ids": ["sb"],      "t": 11.10, "dur": 0.5, "to": "+", "flash": "accent"}
     ],
     "label": {"text": "Chuyển vế đổi dấu", "t": 6.8}}
  ],
  "total": 31.6
}
```

Phase 2 (hình học / đồ thị): `scenes[].type = "geometry"` có `objects` (điểm, đoạn, góc, đường tròn — mỗi cái 1 id)
và `cues` cùng kiểu `{"at": {"word": "góc A"}, "do": "glow", "ids": ["angA"]}` — engine thời gian / giọng / xuất
video giữ nguyên, chỉ thêm bộ vẽ cảnh.

---

## 4. Màn duyệt (human-in-the-loop)

Trang Create › Tạo video, thẻ dạng mới "Giải toán hoạt họa": tab Có đề (Mode A: ô chữ / LaTeX / ảnh) | Theo chủ đề
(Mode B: chủ đề, lớp, mức, lỗi sai cần nhấn). Bấm Tạo dàn ý → (vài giây, chưa đọc giọng) → màn duyệt:

- trên: đề bài vẽ bằng KaTeX + đáp án + nhãn kiểm chứng (đúng / lỗi ở bước nào);
- giữa: danh sách bước — công thức (sửa được, kiểm chứng lại ngay khi sửa), nhãn, lời thoại (sửa được);
- dưới: **Đổi đề khác cùng dạng** · **Sinh hàng loạt 3 / 5** · Xem trước nhanh (phát hoạt họa không giọng, thời
  lượng ước lượng) · **Dựng video** (vào hàng chờ như Toán tư duy).

---

## 5. Lộ trình Phase 1 — Phương trình bậc nhất

Nguyên tắc: **dựng và chạy thử riêng bộ biến hình KaTeX trước** (scene viết tay, chưa AI / giọng / sympy), chỉ đi
tiếp khi bạn xem và thấy mượt. Mỗi bước có cách thử riêng, xong bước nào xem được bước đó.

### P1.1 — Engine biến hình KaTeX (chạy riêng, không dính dytool)
- Thư mục `dytool/web/static/mathfx/`: `katex/` (bản phát hành chính thức, ghim phiên bản + SHA256, MIT, kèm font
  KaTeX), `mathfx.js` (ES module, không phụ thuộc htmx / app.css / API dytool — chỉ nhận scene JSON), `mathfx.css`.
- API của module: `const stage = MathFX.mount(el, scene)`, `stage.seek(t)`, `stage.play()` / `pause()`,
  `stage.duration`, `stage.ready` (Promise: font + KaTeX dàn trang xong).
- Lõi: vẽ từng bước bằng KaTeX (`\htmlId`), đo hộp từng mảnh, dựng **danh sách cặp nguồn → đích** cho mỗi chuyển
  bước rồi tạo animation Web Animations API ở chế độ tạm dừng; `seek(t)` đặt `currentTime` cho tất cả.
- Thao tác: `move` (đường cong vòng trên / dưới), `morph` (dấu đổi, số đổi), `merge`, `clone`, `absorb`,
  `cancel` (gạch chéo), `fade_in` / `fade_out`, `emphasize`, `flip_sign` (loé màu nhấn).
- Sân khấu: vùng ghim đề 20 % trên, công thức cỡ lớn giữa (tự thu nhỏ khi dài), nhãn chú thích dưới; 9:16 trước,
  bố cục qua biến CSS để 16:9 sau.
- **Trang thử** `/made/math/lab` (khu Create, chỉ khi bật Gỡ lỗi hoặc đường dẫn thẳng): 4 scene viết tay — (a)
  `5x − 3 = 2x + 9` → `x = 4` đủ các bước, (b) chia 2 vế cho 3 (`clone`), (c) `2(x − 3)` → `2x − 6` (`clone` +
  `absorb`, chuẩn bị cho hằng đẳng thức), (d) bước sai cố ý bị gạch + dấu "SAI". Thanh tua, nút chậm 0,25×, nút
  từng khung (←/→) để soi độ mượt.
- Thử: Playwright chụp 30 khung liên tiếp quanh mỗi chuyển bước, so `seek(t)` 2 lần ra ảnh giống từng điểm ảnh
  (xác định), đo thời gian 1 khung `seek` + chụp ở 1080×1920.
- **Điểm dừng 1: bạn xem trang thử, duyệt độ mượt / kiểu chuyển động** trước khi làm tiếp.

**Trạng thái P1.1 (2026-12-11): đã làm, chờ người dùng duyệt độ mượt.** `dytool/web/static/mathfx/` — `katex/`
(v0.19.1, khớp SHA256 bản phát hành, NOTICE.txt), `mathfx.js` (classic script, `MathFX.create(host, scene)` ->
`seek / duration / moving / timing`), `mathfx.css`, `samples.js` (6 cảnh viết tay). Trang `/made/math/lab` (menu Create
› Thử biến hình). Đã đo bằng Playwright:
- khoảng cách KaTeX: dòng bọc `\htmlId` + `role` (bin / rel / open / close) rộng ĐÚNG bằng dòng KaTeX thường, kể cả dấu
  âm 1 ngôi (`5x-3=-3`, `-3x+5=-(x-7)`); bỏ `role` thì mất khoảng cách (533 so với 654 px) -> P1.3 phải gán role;
- tất định: 240 lần tua ngẫu nhiên rồi chụp lại, 0 khung khác. Hai thứ từng làm khác khung: font tiếng Việt tách theo
  unicode-range tải muộn (giờ nạp đúng ký tự của cảnh trước khi dựng) và Chromium đưa phần tử lên / xuống lớp tuỳ lịch
  sử (đề ghim, nhãn có `will-change` cố định; mảnh công thức KHÔNG `will-change` — có thì nét chữ rasterize theo cỡ lúc
  đầu, phóng to bị mờ và khác khung);
- hộp mảnh = hợp hộp mọi con (span bọc phân số chỉ cao bằng dòng chữ); dòng quá dài tự xuống dòng ở dấu quan hệ rồi
  mới thu nhỏ; cỡ chữ chung cả cảnh (dòng dài nhất phóng gần kín 90 % bề ngang, tối đa 1,9 lần);
- seek + chụp 1080×1920 ~67 ms / khung (Playwright, PNG) -> 60 s video 30 khung/s ≈ 2 phút.

### P1.2 — Xuất video từ engine
- `made/mathvid.py`: mở trang sân khấu (chỉ engine + scene, không giao diện app) trong Chromium ẩn của Playwright,
  1080×1920, `await stage.ready`, vòng `seek(i/fps)` → `Page.captureScreenshot` (JPEG chất lượng cao hoặc PNG) →
  FFmpeg (như `render.encode`); khung không có animation thì gửi lại khung cũ. 30 / 60 fps theo `canvas.fps`.
- Thử: xuất 4 scene của P1.1 chưa tiếng, xem MP4 trên máy, đo thời gian.

**Trạng thái P1.2 (2026-12-11): đã làm.** `dytool/made/mathvid.py` `render(scene, out, fps, audio=None,
on_progress)`: trang sân khấu tạm (file://, chỉ katex + mathfx) trong Chromium ẩn 1080×1920 (Chromium của Playwright ->
Edge -> nhân no1tdBrowser: bản cài cho người dùng không có Chromium của Playwright), mỗi khung `moving(t)` + `seek(t)` -> CDP
`Page.captureScreenshot` JPEG q95 -> FFmpeg image2pipe -> H.264 crf 16 `aq-mode=3`, đổi dải màu JPEG (đầy đủ) về TV
bt709 (để nguyên thì yuvj420p — điện thoại hiểu sai dải màu). Khung đứng yên dùng lại ảnh trước (~1/3 số khung).
Đo 6 cảnh mẫu: 55–67 ms / khung, 1,7–2× thời gian thực (60 khung/s ~3,3×); so khung video với PNG chụp thẳng: PSNR
36–38 dB, nhìn không khác. Trang thử có nút Xuất video (30 / 60 khung/s) -> `POST /made/math/lab/export` (khoá
`worker._busy`, thanh tiến trình chung "Dựng hình · Thử biến hình", Dừng được, bỏ file dở) -> xem ngay trong khung,
Lưu về máy (`data/made/lab/<cảnh>.mp4`). Chưa có tiếng (P1.5).

### P1.3 — Kiểm chứng + bộ tách mảnh (Python, chưa UI)
- `made/mathcheck.py`: tập nghiệm từng bước (đánh giá đầy đủ), bước sai cố ý phải KHÔNG tương đương, thay nghiệm,
  số "đẹp", kiểm tra số trong lời thoại có danh sách loại trừ (chỉ cảnh báo).
- `made/mathtok.py`: đọc chuỗi bước thành số hạng có dấu theo thứ tự gốc, nhận dạng bằng sympy `evaluate=False`,
  ghép 2 bước liền nhau ra cặp nguồn → đích + thao tác (move / flip_sign / merge / clone / cancel), xuất LaTeX từng
  mảnh = scene đã biên dịch (chưa thời gian).
- Thử: 200+ đề phương trình bậc nhất tự sinh (và vài bước viết tay sai) — kiểm chứng bắt đúng, mọi cặp nguồn → đích
  hợp lệ, LaTeX ghép lại đọc ra đúng biểu thức. Scene sinh ra chạy được trong trang thử P1.1.

**Trạng thái P1.3 (2026-12-11): đã làm.** `made/mathcheck.py` `check_script(script)` -> [{level, where, msg}]: đề /
đáp án / mọi bước giải bằng `sympy.solveset` trên R (cả bất phương trình), bước đúng phải cùng tập nghiệm với đề, bước
sai cố ý phải KHÁC (và `result` đúng là nghiệm của bước sai), thử lại hai vế bằng nhau, số "đẹp", số đọc bằng chữ trong
lời (`spoken_numbers`: dùng `vi_numbers.read_int` đọc ngược 0–1000; bỏ cụm ngữ cảnh "hai vế"… và số đếm trước "bạn",
"giây"…; bỏ chữ "không") phải có trong toán — chỉ cảnh báo. `made/mathtok.py` `compile_script(script)` -> scene MathFX:
TỰ VIẾT bộ tách số hạng (theo đúng thứ tự viết, ngoặc cấp ngoài cùng) thay vì `parse_expr(evaluate=False)` — sympy vẫn
xếp lại thứ tự khi in ("−5·1 + 3" thành "3 − 5·1"); sympy chỉ để tính GIÁ TRỊ từng số hạng và in LaTeX thân số hạng.
"5x" tách 2 mảnh "5" "x" (KaTeX không chèn khoảng giữa 2 ký hiệu thường -> nhìn y hệt). Ghép 2 bước theo giá trị: giữ
id / chuyển vế đổi dấu (lật dấu) / phá ngoặc (x trượt nguyên, hệ số mọc từ số trước ngoặc) / chia hai vế (hệ số bay
sang làm mẫu; "−x = 8" -> dấu − bay sang) / gộp nhóm số hạng (cả 2 vế) / còn lại mọc từ vế cũ. Bước sai: thêm "sang
vế mà không đổi dấu" và "quên nhân 1 số hạng". Nhãn bước tự đặt theo thao tác nhận ra (`auto_label`) khi kịch bản
không có. `verify_scene`: mỗi dòng ghép `py` của mảnh lại phải đúng biểu thức của bước, `from` chỉ trỏ id có ở trạng
thái trước. Thử (scratchpad t10 / t11): 250 đề tự sinh 5 dạng (ax+b=c, ax+b=cx+d, a(x+b)=c, −(x−b)+c=d, bất phương
trình chia số âm) — 250 / 250 kiểm chứng + biên dịch không lỗi, 60 / 60 bước viết sai bị bắt; 52 cảnh dựng trong trình
duyệt: 0 lỗi KaTeX, 0 mảnh tràn khung. Trang thử có ô **Tự gõ lời giải** (mỗi dòng 1 bước, "!" = bước sai, "| nhãn")
-> `POST /made/math/lab/compile` -> báo lỗi / cảnh báo + chạy cảnh ngay, xuất video được như cảnh mẫu.

### P1.4 — Sinh đề phương trình bậc nhất (Mode B, Python)
- `made/algebra/linear.py`: chọn nghiệm đẹp trước (nguyên |≤ 12|, đôi khi phân số mẫu ≤ 5 nếu mức "khá"), dựng ngược
  vài kiểu: `ax + b = c`, `ax + b = cx + d`, có ngoặc `a(x + b) = c`, có số âm; mỗi kiểu có lời giải chuẩn từng bước
  + bẫy sai tương ứng (quên đổi dấu, nhân phá ngoặc quên số hạng 2, chia số âm…). Seed → "Đổi đề khác cùng dạng",
  hàng loạt 3 / 5 = nhiều seed.
- AI (`ai.ask`, 1 lượt): nhận đề + các bước đã giải + bẫy, chỉ viết `say` từng bước + câu mở + câu kết + caption;
  câu trả lời qua `mathcheck` (số trong lời, không lộ đáp án ở câu mở). AI lỗi → lời thoại mẫu theo dạng (như
  `script.engage`).

**Trạng thái P1.4 (2026-12-11): đã làm.** `made/algebra/linear.py` `make(kind, level, seed, trap, mistake)`: 7 dạng
(`KINDS`: ax+b=c, ax+b=cx+d, a(x+b)=c, a(x+b)=cx+d, −(x−b)+c=d, x/a+b=c, a(x+b)=c(x+d)), 3 mức (`LEVELS` Mất gốc / Cơ
bản / Khá — mức quyết định dạng được chọn, khoảng số, có số âm, nghiệm phân số mẫu ≤ 5 ở mức Khá), 5 bẫy (`TRAPS`: quên
đổi dấu, nhân thiếu số hạng, bỏ ngoặc chỉ đổi dấu số đầu, chia mà đem trừ, nhân mà đem chia; `KIND_TRAPS` = bẫy hợp
với dạng). Chốt nghiệm trước rồi tính ngược hệ số; mỗi seed thử tối đa 200 seed con `"{seed}:{k}"` tới khi qua
`mathcheck.check_script` không lỗi + mọi số ≤ 200. Cùng seed = cùng đề (dựng lại / "Đổi đề khác cùng dạng" = seed
khác, giữ dạng). Lời đọc MẪU có sẵn mọi bước (số viết bằng chữ qua `made/algebra/speak.py`: "trừ mở ngoặc x trừ sáu
đóng ngoặc", "âm năm", "sáu phần bảy") + câu mở theo bẫy + câu kết nhắc mẹo + caption. `made/algebra/narrate.py`: 1
lượt `ai.ask` chỉ viết lời (hook / say từng bước / thử lại / outro / caption, JSON), câu nào có số không có trong bài
hoặc câu mở có số -> giữ lời mẫu; AI lỗi -> lời mẫu (thử Codex: 13 s). Trang thử: khối **Sinh đề** (mức / dạng / bẫy /
"AI viết lời đọc") -> `POST /made/math/lab/gen` -> cảnh chạy ngay + danh sách lời đọc; nút **Đổi đề khác cùng dạng**.
**Mã đề** (người dùng 2026-12-11: "như seed map Minecraft — nhập seed là ra đúng đề, để làm lại với giọng / mẫu khác"):
`linear.code` = mức + dạng + bẫy + seed, vd `B4N-494096` (M/B/K; dạng 1–7 theo thứ tự `KINDS`; bẫy D/N/G/T/C, 0 = không
bước sai), `parse_code` / `from_code`; chỉ số = seed với mức / dạng / bẫy đang chọn. Mã cố định đề + bước + lời MẪU;
lời do AI viết thì không cố định (lưu kịch bản nếu cần giữ). Giọng / mẫu hình (P1.5+) là lựa chọn riêng, không nằm
trong mã. ĐỪNG đổi thứ tự rút số ngẫu nhiên trong `_build` / `make` (mã cũ ra đề khác) — đổi thật thì tăng
`GEN_VERSION`. Thử: 180 / 180 mã nhập lại ra đúng kịch bản.

### P1.5 — Giọng đọc + khớp nhịp
- Đọc từng bước bằng `dub.VoiceStudio` (giọng như Toán tư duy, `spoken` cho số), `_trim`, đo độ dài, Whisper lấy mốc
  chữ; giải mốc neo `{"word"}` / `{"frac"}` / `{"after"}` → thời gian tuyệt đối cho từng thao tác; chèn đếm ngược
  (dùng lại `render.countdown` vẽ lại bằng JS, hoặc khung tĩnh) + "Hết giờ!" + tiếng ding / pop (`build_audio`).
- Ghép P1.2 + tiếng → MP4 hoàn chỉnh, cover JPG (khung đề + dấu "?").

**Trạng thái P1.5 (2026-12-11): đã làm phần giọng + nhịp + tiếng, chưa làm mốc từng chữ (Whisper) và cover.**
`made/mathaudio.py`: `lines` = lời theo từng trạng thái (câu mở + đề 1 lượt liền; câu thử thách `script.TEASE` cuối
lượt đề; câu dẫn `script.AFTER` đầu bước sau "Hết giờ!" — chọn tất định theo seed của mã đề; bước không có lời (lời
giải tự gõ) = nhãn + biểu thức đọc bằng `speak.expr`). `read` = OmniVoice như Toán tư duy (`dub.VoiceStudio`,
`ensure_voice`, `natural_duration` RATE 4,7, `studio._trim`), file nhớ theo md5(giọng, câu) ở `data/made/lab/clips`
-> xuất lại / đổi nhịp không đọc lại, đổi giọng thì đọc lại. `timed` đặt `at` / `hold` từng trạng thái theo độ dài
giọng: NHÃN bước hiện khi giọng bắt đầu giải thích (sau câu dẫn "Bạn ra bao nhiêu?…"), HÌNH chỉ chuyển khi giọng đọc
xong lời giải thích và bắt đầu đọc biểu thức mới (người dùng 2026-12-11: "chưa lồng tiếng giải mà đã có hiệu ứng
chuyển vế") — `_pre` tìm biểu thức đọc thành lời (`speak.expr`) trong câu, không có thì sau ":" / dấu phẩy; giây ước
bằng `render.pre_time` − 0,15 s (đo Whisper trên giọng thật: hình bắt đầu ≈ lúc đọc biểu thức, lệch ≤ 0,25 s);
mathfx.js nhận `label_at`. Giữ tới khi nói xong + 0,3 s (bước SAI giữ ≥ 1 s cho kịp nhìn dấu gạch); sau lượt đề là `countdown` 3 s + màn "Hết giờ!" 0,9 s, giọng vào khi màn
đó tắt hẳn; câu kết đọc trên khung cuối, giữ thêm 1,2 s. `mix` = giọng + pop mỗi bước + tích tắc + chuông hết giờ + 2
nốt trầm lúc dấu SAI + ding lúc ra đáp án (tiếng tổng hợp của `render`). mathfx.js vẽ đếm ngược (`scene.countdown =
{at, sec, title}`: vòng cạn liền, số nảy, giây cuối màu nhấn, "Hết giờ!" nảy + vòng loé) — tất định theo `seek`.
Trang thử: ô **Giọng đọc** cạnh Xuất video (Không giọng / Giọng mặc định / Giọng đã lưu; cảnh mẫu viết tay không có
lời -> tắt), xuất có giọng = 3 giai đoạn Giọng đọc / Dựng hình / Ghép video trên thanh Chạy tự động; xong thì khung thử
chạy đúng nhịp video. Cùng mã đề + giọng khác = cùng đề, nhịp theo giọng mới.

### P1.6 — Giao diện khu Create
- Thẻ dạng "Giải toán hoạt họa" ở Tạo video: tab Theo chủ đề (chuyên đề, mức, bẫy, bật / tắt bước sai, đếm ngược,
  watermark) | Có đề (chữ / LaTeX; ảnh để sau Phase 1 — xem P1.7).
- **Màn duyệt**: đề KaTeX + nhãn kiểm chứng; danh sách bước (sửa biểu thức → kiểm chứng lại ngay, sửa lời thoại);
  xem trước nhanh bằng chính engine (không giọng, thời lượng ước lượng); Đổi đề khác cùng dạng; Sinh hàng loạt 3 / 5;
  Dựng video → hàng chờ `Studio` (format `algebra`), Thư viện như Toán tư duy.
- Cài đặt video: fps 30 / 60, watermark, đếm ngược mặc định.

**Trạng thái P1.6 (2026-12-11): đã làm.** Dạng `algebra` "Giải toán hoạt họa" trong `formats.FORMATS` (kiểu =
`linear.KINDS`; KHÔNG đi qua `formats.make` / `verify`) -> hiện ở Tạo video, Dạng bài, lọc Thư viện, ý tưởng AI. Độ khó
chung Dễ / Vừa / Khó -> Mất gốc / Cơ bản / Khá (`linear.LEVEL_MAP`). Tạo video chọn dạng này, 1 video -> **màn duyệt**
`/made/algebra` (`made_algebra.html`): mức / dạng / bẫy / mã đề / AI viết lời -> Sinh đề (`POST /made/algebra/script`)
-> đề KaTeX + nhãn "Đã kiểm chứng" / "N lỗi" + đáp án + mã đề; mỗi bước sửa được biểu thức + lời đọc (đề bài chỉ đổi
bằng sinh đề / mã), câu mở, thử lại, câu kết, caption; sửa = gửi lại kịch bản (0,5 s sau lần gõ cuối) -> kiểm chứng
sympy + cảnh xem trước nhịp ƯỚC LƯỢNG (độ dài lời, chưa đọc giọng; có đếm ngược theo cài đặt); còn lỗi thì nút Dựng
video tắt. Dựng video (`/made/algebra/build`) = kiểm lại ở máy chủ -> `studio.enqueue(fmt="algebra", script_=…)`
(kịch bản lưu `data/made/<id>/script.json`, Tạo lại giữ đúng kịch bản đã duyệt) -> Thư viện. Sinh hàng loạt 3 / 5
(`/made/algebra/batch`) = vào hàng chờ không qua duyệt. Nhiều video từ Tạo video / Dạng bài cũng vào thẳng hàng chờ.
`Studio._make_algebra`: kịch bản -> kiểm chứng -> biên dịch -> watermark -> `mathaudio.build` (giọng ở Cài đặt video) ->
`mathvid.render` (fps cài đặt) -> cover = `mathvid.still` khung giữa đếm ngược (vòng "Dừng lại đoán thử!"); meta có
`code`, `rule` = tên bẫy, `key` = "algebra:<đề>" (không sinh trùng đề đã có). Thư viện › chi tiết: Bẫy, Mã đề + Mở đề
này. Cài đặt video thêm mục Giải toán hoạt họa: Khung / giây 30 / 60, Bước sai cố ý; watermark / đếm ngược / giọng /
tiếng hiệu ứng dùng chung với Toán tư duy. Ảnh mẫu dạng (`/made/sample/algebra/<kiểu>.jpg`) = `still` của đề seed 11.

### P1.7 — Mode A
- Chữ / LaTeX: chuẩn hoá về biểu thức sympy, AI giải từng bước (hoặc bộ giải Python cho phương trình bậc nhất),
  qua cùng `mathcheck` + màn duyệt.
- Ảnh: ô cắt vùng ảnh (kéo khung trên ảnh, chỉ gửi vùng đã chọn) → `ai.ask(images=)` đọc ra biểu thức → màn duyệt.

**Trạng thái P1.7 (2026-12-12): đã làm.** `made/algebra/solve.py`: `normalize` (chữ gõ / LaTeX / chữ AI chép -> chuỗi
sympy: nhân ngầm 2x / 2( / )(, \frac lồng nhau / \dfrac, − × · ÷, chia ":" kiểu Việt, 2,5 -> 2.5, bỏ "Giải phương
trình:" / "Tìm x, biết:" đầu đề, (3) -> 3) -> `solve` = bộ giải Python cho phương trình bậc nhất MỘT ẩn (chữ cái bất kỳ),
không dùng AI: tách số hạng giữ thứ tự viết (atom, k(…), (…)/d, k(…)/d) -> khử mẫu (nhân 2 vế với BCNN, ≤ 60) -> phá
ngoặc -> chuyển vế (ẩn chỉ ở vế phải thì giữ ẩn bên phải: 7 = 2x − 5 -> 7 + 5 = 2x, không ra −2x) -> thu gọn -> chia /
đổi dấu; bước nào không cần thì bỏ. Bẫy hợp với đề (`traps_ok`): quên đổi dấu, nhân thiếu, bỏ ngoặc sai, chia thành
trừ, + `quen_nhan_mau` (khử mẫu quên nhân số không có mẫu); chọn bẫy không hợp -> tự chọn. Kịch bản `mode: "problem"`,
`generator: "solver"`, chốt chặn: in lại đề phải cùng nghiệm với chữ gốc + qua check_script. Báo lỗi rõ: bất phương
trình, bậc ≥ 2, nhiều ẩn, ẩn ở mẫu, ngoặc lồng nhau, vô nghiệm / vô số nghiệm, đề đã là x = số. Đã chạy 420 đề (in lại
đề của bộ sinh Mode B, mọi bẫy) + 29 cách gõ: 0 lỗi, mọi cảnh qua verify_scene. **Ảnh**: `read_image` — AI CLI chỉ
CHÉP đề (JSON {math, note}), không giải; thử thật Codex đọc vùng đã cắt 9 s, đúng. Màn duyệt `/made/algebra` có 2 tab
**Theo chủ đề | Có đề**: ô Phương trình (Enter = Giải), chọn bẫy (bẫy không hợp bị mờ sau khi giải), Ảnh đề… / dán ảnh
(Ctrl+V) -> kéo khung chọn vùng trên ảnh (không kéo = cả ảnh) -> Đọc vùng đã chọn (cắt trên trình duyệt, cạnh dài ≤
1600 px, `POST /made/algebra/read-image`, ảnh giữ 20 bản ở `data/made/lab/ocr/`) -> chữ vào ô, tự Giải. Sinh hàng loạt
ẩn ở tab Có đề. `?q=<đề>` mở sẵn tab Có đề; Thư viện › video đề có sẵn: "Mở đề này" -> `?q=`. Tên dạng ở Thư viện:
"Đề có sẵn".

### Bất phương trình (2026-12-12: đã làm)

- **Bộ giải** `solve.solve` nhận `<`, `>`, `<=`, `>=` (≤ ≥ / `\le` `\ge` gõ được): cùng các bước khử mẫu → phá ngoặc →
  chuyển vế → thu gọn → chia; với bất phương trình KHÔNG đảo 2 vế cho ẩn sang trái (để bước chia số âm hiện ra). Bước
  cuối: chia / nhân số âm -> đổi chiều (`FLIP`), nhãn "Chia hai vế cho −2 — đổi chiều" / "Đổi dấu hai vế — đổi chiều",
  lời đọc nói rõ; số dương -> "giữ nguyên chiều". Bẫy mới **`quen_doi_chieu`** "Chia số âm quên đổi chiều" (ưu tiên
  khi có hệ số âm). Thử lại: lấy 1 số nguyên trong tập nghiệm, so 2 vế (`7 < 9 = 2·7 − 5`). Đề không còn ẩn sau rút gọn
  (vô nghiệm / mọi x) -> báo chưa làm được.
- **Trục số tập nghiệm** (`scene.numberline` do `mathtok._numberline` đặt sau bước ra đáp án; mathfx.js `nlPlan /
  nlNodes / nlDraw`): trục → ngoặc `(` / `[` nảy → tia vàng → gạch phần bị loại → `S = {x | …}`; `mathaudio.timed`
  giữ thêm `NUMBERLINE` 2,2 s trước bước sau. Trục ở lại tới hết video.
- **Sinh đề** `made/algebra/ineq.py`: 4 dạng (`bpt_ax_b`, `bpt_ax_cx`, `bpt_paren`, `bpt_frac`) mượn bộ dựng đề của
  linear.py (nghiệm chốt trước), đổi dấu ngẫu nhiên, có khi đảo 2 vế cho hệ số ra âm. Mã đề "I" + mức + dạng + bẫy
  (R = quên đổi chiều) + seed, vd `IB2R-551203`. `algebra/topics.py` = cửa chung (phương trình | bất phương trình;
  mã "I…" -> ineq). Thử 162 đề (mọi mức × dạng × bẫy): 0 lỗi, mã nhập lại ra đúng đề.
- Giao diện: ô Dạng có nhóm Phương trình / Bất phương trình (+ "Bất phương trình: tự chọn" = `bpt`), Tạo video có 4
  kiểu mới kèm ảnh mẫu; AI viết lời được dặn đọc "lớn hơn / nhỏ hơn…" và nói "đổi chiều".

### Nền cho biểu thức + Hằng đẳng thức + Rút gọn phân thức (2026-12-12 đêm: đã làm)

- **Nền**: bài không có dấu quan hệ -> `mathcheck._check_expr` (mỗi bước bằng bước trước: `same_expr` = simplify + thay
  20 bộ số hữu tỉ, bỏ điểm làm mẫu bằng 0); `mathtok` tách tích / luỹ thừa thành mảnh (`Term.factors`, `·` tự chèn
  trước nhân tử là số), dòng phân thức (`Line.frac`: mảnh vạch phân số role `lap` + mảnh khung `raw` `\frac{`, tử / mẫu
  giữ id); luật ghép riêng cho biểu thức E1 giữ nhân tử (cùng phía tử / mẫu), E2 nhân bản mảnh, E3 gộp ngược; trường
  bước `hint` (dòng công thức gợi ý, chỉ ở trạng thái đó), `note` (ĐKXĐ, đứng yên tới hết), `cancel` (nhân tử bị gạch
  chéo). Thử lại = thay số vào đề và đáp án (`side_toks` vẽ phân thức thay số là 1 mảnh `\frac`). Đọc số lớn
  ("một triệu không trăm linh sáu nghìn…") trong `spoken_numbers`.
- **Hằng đẳng thức** `algebra/identity.py`: 4 dạng `hdt_expand` (bình phương tổng / hiệu, hiệu hai bình phương, lập
  phương), `hdt_fast` (101², 98·102…), `hdt_factor` (x² − 9, 4x² + 12x + 9, có đặt nhân tử chung trước ở mức Khó),
  `hdt_simplify` (5 mẫu, bỏ ngoặc có dấu trừ); bẫy `quen_2ab`, `he_so_binh_phuong`, `hieu_binh_phuong`, `quen_giua`,
  `nham_hdt`, `quen_doi_dau_ngoac`; mã "H" (vd HB1N-12). Đề có sẵn: `identity.solve_text` nhận (ax ± b)²/³,
  (ax + b)(ax − b), số² / tích tính nhanh, đa thức bậc 2 phân tích được, tổng / hiệu các phần.
- **Rút gọn phân thức** `algebra/fraction.py`: 4 dạng `pt_diff`, `pt_square`, `pt_common`, `pt_opposite` (a − x);
  bước: đề → phân tích tử và mẫu (+ ĐKXĐ, + công thức gợi ý) → chia cho nhân tử chung (gạch); bẫy `gach_so_hang`
  (gạch x² ở tử và mẫu), `gach_x` (rút gọn tiếp sai), `doi_dau`; mã "R" (vd RB1G-11). Đề có sẵn: tử / mẫu đa thức bất
  kỳ (sympy factor_list / cancel), đã tối giản thì báo.
- `topics.py` = cửa chung 4 chuyên đề (`GROUPS`, `TRAP_GROUPS`, `solve_text` tự nhận: có dấu = / < -> giải, có "/" ->
  phân thức, còn lại -> hằng đẳng thức). Thử hàng loạt 1.056 đề (mọi dạng × mức × bẫy × 8 seed): 0 lỗi, mã nhập lại
  ra đúng đề; phương trình / bất phương trình chạy lại không đổi.

### Kế hoạch đêm 12/12 (01:05 → 07:00, người dùng: "làm cho xong hết mọi thứ trong kế hoạch, sáng mai xem app mẫu đủ tính năng")

| Giờ | Việc | Xong khi |
|---|---|---|
| 01:05–01:45 | **Nền cho biểu thức**: kiểm chứng bước là biểu thức (không dấu =) — mỗi bước bằng bước trước (`simplify` + thử 20 bộ số); tách mảnh tích / luỹ thừa (`(2x)^2`, `2·2x·3`); dòng công thức gợi ý (A + B)² = A² + 2AB + B² dưới dòng chính; thử lại bằng thay số | đề viết tay qua check + compile + verify_scene |
| 01:45–03:15 | **Hằng đẳng thức** `algebra/identity.py`: 4 dạng — khai triển (7 hằng đẳng thức), tính nhanh (101², 99·101…), phân tích thành nhân tử, rút gọn biểu thức; bẫy: quên 2AB, (A − B)² = A² − B², quên bình phương hệ số, sai dấu; mã đề "H…"; Có đề gõ tay cho biểu thức | 4 dạng × 3 mức × bẫy, hàng loạt 0 lỗi, khung hình đẹp |
| 03:15–05:00 | **Rút gọn phân thức** `algebra/fraction.py`: mảnh phân số trong MathFX (tử / mẫu giữ id), ĐKXĐ, phân tích tử / mẫu, gạch nhân tử chung (cancel); bẫy: gạch số hạng thay vì nhân tử, quên ĐKXĐ; mã "R…" | hàng loạt 0 lỗi, khung hình đẹp |
| 05:00–05:45 | Giao diện + Studio: ô Dạng có nhóm mới, Tạo video có kiểu + ảnh mẫu, Có đề nhận biểu thức / phân thức, AI viết lời biết chuyên đề | thử 1440 / 1280 trong app mẫu |
| 05:45–06:30 | Dựng thật mỗi chuyên đề 1 video, xem khung, sửa | video đọc đúng, hình khớp lời |
| 06:30–07:00 | Tài liệu, app mẫu chạy sẵn có video mẫu trong Thư viện, hướng dẫn thử | sẵn sàng cho người dùng |

### Làm tiếp tới 08:00 (người dùng 02:33: "kêu làm tới 8h sáng mà giờ đã nghỉ thế?")

| Giờ | Việc | Xong khi |
|---|---|---|
| 02:35–03:10 | Thử AI viết lời (Codex CLI) cho Hằng đẳng thức / Phân thức, sửa câu lệnh nếu câu bị bỏ nhiều | ≥ 2/3 câu AI qua kiểm chứng |
| 03:10–04:50 | **Phương trình chứa ẩn ở mẫu** `algebra/rational_eq.py`: ĐKXĐ → quy đồng khử mẫu → giải bậc nhất → đối chiếu điều kiện (loại nghiệm); bẫy quên ĐKXĐ (nhận nghiệm làm mẫu = 0), quy đồng sai; mã "Q…"; Có đề nhận phương trình có ẩn ở mẫu | hàng loạt 0 lỗi, khung đẹp |
| 04:50–06:20 | **Phương trình bậc hai đưa về tích** `algebra/quadratic.py`: x² − 9 = 0, x² − 5x = 0, x² − 6x + 9 = 0, x² − 5x + 6 = 0 → phân tích → A·B = 0 → 2 nghiệm; bẫy chia cả 2 vế cho x (mất nghiệm 0), x² = 9 chỉ lấy 3; mã "D…" | hàng loạt 0 lỗi |
| 06:20–07:10 | Nối giao diện / Studio / ảnh mẫu, dựng thật 2 video | video đúng |
| 07:10–08:00 | Soát giao diện 1280 × 720 / 1440 × 860, tài liệu, app mẫu có video mẫu | sẵn sàng |

#### Ý tưởng mới (người dùng 02:40: "nghĩ ra thêm ý tưởng mới nữa nhé")

Chuyên đề (dùng lại máy móc đã có):
1. **Tìm giá trị nhỏ nhất / lớn nhất bằng hằng đẳng thức** — x² − 6x + 10 = (x − 3)² + 1 ≥ 1, dấu = khi x = 3. Rất hợp
   video ngắn ("biểu thức này nhỏ nhất bằng mấy?"), bẫy: kết luận GTNN = 10 khi x = 0, quên chỉ ra dấu bằng. → làm đêm nay.
2. **Phương trình chứa dấu giá trị tuyệt đối** |2x − 3| = 5 → 2 trường hợp tách 2 cột, bẫy chỉ lấy 1 trường hợp /
   |…| = số âm vẫn giải. → làm đêm nay nếu kịp.
3. Hệ 2 phương trình bậc nhất 2 ẩn (thế / cộng đại số) — cần 2 dòng chính cùng lúc, để sau.
4. So sánh số mũ lớn: 2³⁰⁰ và 3²⁰⁰ → (2³)¹⁰⁰ và (3²)¹⁰⁰ — bài "mẹo" lan truyền tốt.

Kiểu video (không cần chuyên đề mới):
5. **"Tìm chỗ sai"**: hiện cả lời giải có 1 bước sai, đếm ngược "bước nào sai?", rồi khoanh bước sai — dùng lại bẫy có sẵn
   của mọi chuyên đề, chỉ đổi thứ tự (bước sai hiện như đúng, tới cuối mới đóng dấu SAI).
6. **3 câu tăng dần trong 1 video** (Dễ → Vừa → Khó, ~60 s, "bạn qua được câu mấy?") — nối 3 cảnh, mã đề 3 đề.
7. **Hai cách giải**: cách dài (khai triển) và cách mẹo (hằng đẳng thức) cạnh nhau, đếm giây.
8. **Chuỗi "30 ngày lấy lại gốc đại số"**: Studio sinh lô theo lộ trình (ngày 1 phương trình dễ … ngày 30 phân thức),
   caption "Ngày 7/30", tự đánh số.

Đã làm hết 4 chuyên đề. Còn có thể làm: hệ phương trình, phương trình bậc hai, phương trình chứa ẩn ở mẫu (ĐKXĐ đã có).

#### Kết quả đêm 12/12 (02:35–08:00)

| Việc | File | Mã đề | Kiểm |
|---|---|---|---|
| Tìm GTNN / GTLN bằng hằng đẳng thức (ý tưởng 1) | `algebra/minmax.py` | G… (vd GB1C-120533) | 288 đề, 0 lỗi; Có đề nhận "min x^2-4x+7" |
| Phương trình chứa ẩn ở mẫu: ĐKXĐ → khử mẫu → giải → đối chiếu, loại nghiệm | `algebra/rational_eq.py` | Q… (vd QM4K-100 = vô nghiệm) | 480 đề, 0 lỗi; Có đề nhận "2/(x-1) = 3/(x+2)" |
| Phương trình bậc hai đưa về tích (hiệu 2 bình phương, đặt x, bình phương, tách hạng tử) | `algebra/quadratic.py` | D… (vd DB2X-101) | 480 đề, 0 lỗi; Có đề nhận "x^2 = 5x" |
| Kiểu video **"Tìm chỗ sai"** (ý tưởng 5) cho MỌI chuyên đề có bẫy | `algebra/spot.py` | "S" + mã thường (vd SDB2X-101) | 372 đề, 0 lỗi |

"Tìm chỗ sai": các bước đúng → bước sai chiếu như thật (`kind: "wrong"`, nhãn trung tính "Biến đổi") → giải tiếp
theo cái sai tới đáp án sai (`solve.solve` trên dòng sai) → đếm ngược "Lời giải này sai ở bước nào?" (`options.countdown.after`
= bước sai cuối, `mathaudio.lines` đọc `after` / `tease` / `lead`) → "Quay lại bước này" → dòng sai gạch + SAI → giải đúng
→ thử lại. mathcheck: bước `wrong` phải KHÁC đề. Màn duyệt: ô "Kiểu “Tìm chỗ sai”" (sinh đề, có đề, sinh hàng loạt);
Studio meta `style` spot / mix.
mathcheck: so tập nghiệm trên miền xác định (bỏ cực của mẫu chứa x); 2 nghiệm thì bước cuối được là phương trình tích +
ghi chú S. Chưa làm: ý tưởng 2 (giá trị tuyệt đối), 3, 4, 6, 7, 8.
