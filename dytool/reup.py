"""Chặn video reup (người dùng 2026-11-30): cùng 1 clip hay bị nhiều tài khoản Douyin đăng lại với mã video khác nhau ->
chống trùng theo mã không bắt được. So "dấu vân tay ảnh" (dHash 64 bit) của ảnh bìa + độ dài video: ảnh bìa gần giống
(khác ≤ MAX_DIST bit) và độ dài lệch ≤ MAX_DUR_DIFF giây = cùng nội dung.

Ảnh bìa tải thẳng từ CDN Douyin (không qua API tìm kiếm -> không làm tăng captcha), ~20–60 KB / ảnh, không lưu ra đĩa.
Giới hạn: người reup chọn ảnh bìa khác / cắt ghép / lật hình thì không nhận ra."""
from __future__ import annotations

import io

MAX_DIST = 6
MAX_DUR_DIFF = 1.0
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/146.0.0.0 Safari/537.36")


def dhash(img_bytes: bytes) -> str:
    """dHash 8×8 (so độ sáng 2 điểm ảnh kề nhau trên ảnh thu 9×8, ảnh xám) -> 16 ký tự hex. Lỗi ảnh -> ''."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(img_bytes)).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    except Exception:       # noqa: BLE001 — không phải ảnh / ảnh hỏng
        return ""
    px = list(im.getdata())
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (px[row * 9 + col] > px[row * 9 + col + 1])
    return f"{bits:016x}"


def distance(a: str, b: str) -> int:
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return 64


def cover_hash(url: str, http=None) -> str:
    """Tải ảnh bìa (≤ 2 MB) rồi băm. Lỗi mạng / link hết hạn -> '' (video đó không được kiểm tra reup)."""
    if not url:
        return ""
    import httpx
    try:
        client = http or httpx
        r = client.get(url, headers={"User-Agent": UA, "Referer": "https://www.douyin.com/"}, timeout=10,
                       follow_redirects=True)
        if r.status_code != 200 or len(r.content) > 2_000_000:
            return ""
        return dhash(r.content)
    except Exception:       # noqa: BLE001
        return ""


def find_dup(phash: str, duration: float, candidates) -> dict | None:
    """candidates: các dòng videos của kênh có phash. Trả dòng trùng nội dung đầu tiên (gần nhất) hoặc None."""
    if not phash:
        return None
    best, best_d = None, MAX_DIST + 1
    for c in candidates:
        if not c["phash"] or abs(float(c["duration"] or 0) - float(duration or 0)) > MAX_DUR_DIFF:
            continue
        d = distance(phash, c["phash"])
        if d < best_d:
            best, best_d = c, d
    return best
