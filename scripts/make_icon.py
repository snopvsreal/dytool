"""Vẽ icon dytool -> installer/dytool.ico + web/static/icon.png + favicon.png.
Phương án B (người dùng chọn 2026-12-07): ô vuông màu mực, chữ "d" hình học màu kem (thân đứng + bụng vuông), lòng chữ
là tam giác Play xanh mòng két = video. Vuông, không bo góc (như cả app).
Chạy lại khi đổi màu: uv run --no-sync python scripts/make_icon.py (rồi make_wizard_images.py, make_readme_images.py)"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
INK, CREAM, TEAL_L = (18, 32, 30, 255), (242, 243, 241, 255), (63, 184, 168, 255)


def draw(size: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, size - 1, size - 1], fill=INK)
    u = size / 16
    x0, x1 = 4 * u, 12 * u                        # bụng chữ d
    y0, y1 = 6.5 * u, 13 * u
    d.rectangle([x0, y0, x1, y1], fill=CREAM)
    d.rectangle([x1 - 2.2 * u, 3 * u, x1, y1], fill=CREAM)    # thân đứng bên phải
    d.rectangle([x0 + 2.2 * u, y0 + 2.0 * u, x1 - 2.2 * u, y1 - 2.0 * u], fill=INK)   # lòng chữ
    px, py, ph = x0 + 3.0 * u, (y0 + y1) / 2, 1.25 * u
    d.polygon([(px, py - ph), (px, py + ph), (px + ph * 1.55, py)], fill=TEAL_L)     # Play
    return img


if __name__ == "__main__":
    big = draw()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    (ROOT / "installer").mkdir(exist_ok=True)
    big.save(ROOT / "installer" / "dytool.ico", sizes=[(s, s) for s in sizes])
    big.resize((256, 256), Image.LANCZOS).save(ROOT / "dytool" / "web" / "static" / "icon.png")
    big.resize((64, 64), Image.LANCZOS).save(ROOT / "dytool" / "web" / "static" / "favicon.png")
    print("Đã ghi installer/dytool.ico, dytool/web/static/icon.png, favicon.png")
