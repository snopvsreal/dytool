"""Video tự tạo — chức năng RIÊNG, không dính luồng reup Douyin (người dùng 2026-12-09: "cái cũ để là reup video, cái
này là video tự tạo, đừng làm lẫn lộn").

Dữ liệu riêng ở data/made/<id>/ (không ghi vào bảng videos / pages của app.db), trang riêng /made, mục menu riêng.
Chỉ DÙNG LẠI hạ tầng chung: máy chủ giọng nói (OmniVoice), AI CLI, FFmpeg, khoá việc nặng của worker (1 GPU) và
thanh tiến trình.

Dạng đầu tiên: "Tìm quy luật dãy số" (toán tư duy, kiểu kênh video giáo dục ngắn): đề + lời giải do Python sinh và
tự kiểm tra (AI KHÔNG tự nghĩ đáp án), hình động vẽ từng bước khớp lời đọc.
"""
