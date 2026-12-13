"""Mở khung xem trong Edge (cùng nhân Chromium với WebView2), so từng khung với 2 bản xuất.   python check_preview.py <thư mục>"""
import base64
import functools
import http.server
import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

W, HERE = Path(sys.argv[1]).resolve(), Path(__file__).parent


class H(http.server.SimpleHTTPRequestHandler):
    """Có Range: video cần để tua."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        p = (W / self.path[3:]).resolve() if self.path.startswith("/w/") else HERE / "preview.html"
        if not p.is_file() or (self.path.startswith("/w/") and W not in p.parents):
            return self.send_error(404)
        d, rng = p.read_bytes(), self.headers.get("Range")
        a, b = 0, len(d) - 1
        if rng:
            x, _, y = rng.removeprefix("bytes=").partition("-")
            a, b = int(x or 0), int(y) if y else b
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", {".html": "text/html; charset=utf-8", ".mp4": "video/mp4", ".json": "application/json"}.get(p.suffix, "text/plain"))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(d)}")
        self.end_headers()
        try:
            self.wfile.write(d[a:b + 1])
        except OSError:
            pass


def frame(f, n):
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(f), "-vf", f"select=eq(n\\,{n}),scale=in_color_matrix=bt709:in_range=tv,format=rgb24",
                        "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(1920, 1080, 3)


def ssim(a, b):
    import cv2
    a, b = (cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype("f4") for x in (a, b))
    g = functools.partial(cv2.GaussianBlur, ksize=(11, 11), sigmaX=1.5)
    ma, mb = g(a), g(b)
    va, vb, c = g(a * a) - ma * ma, g(b * b) - mb * mb, g(a * b) - ma * mb
    return float((((2 * ma * mb + 6.5) * (2 * c + 58.5)) / ((ma * ma + mb * mb + 6.5) * (va + vb + 58.5))).mean())


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PTS = [("thường", 0.5), ("gương", 2.0), ("mờ dần", 172 / 30), ("rung", 6.5), ("LUT", 8.5), ("tách màu", 10.0), ("vòng tròn", 337 / 30), ("vỡ ảnh", 14.5), ("gạt", 502 / 30), ("mắt cá", 19.0)]
rows, cells = [], []
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", headless=True, args=["--use-angle=d3d11", "--enable-gpu", "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"])
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(f"http://127.0.0.1:{srv.server_port}/")
    print("tổng", pg.evaluate("window.ready"), "| GPU:", pg.evaluate("gpu()"))
    for name, t in PTS:
        pg.evaluate("(t) => seek(t)", t)
        im = np.array(Image.open(io.BytesIO(base64.b64decode(pg.evaluate("document.getElementById('c').toDataURL('image/png').split(',')[1]")))).convert("RGB"))
        A, B = frame(W / "A_slow.mp4", round(t * 30)), frame(W / "B_slow.mp4", round(t * 30))
        d = [round(float(np.abs(im.astype("i2") - x).mean()), 2) for x in (A, B)]
        rows.append((name, t, *d, round(ssim(im, A), 4), round(ssim(im, B), 4)))
        print(f"{name:10} {t:6.2f}s  lệch màu A {d[0]:6} B {d[1]:6}   SSIM A {rows[-1][4]} B {rows[-1][5]}", flush=True)
        cells.append((name, im, A, B))
    for start in (0, 11):
        print("phát thử từ", start, pg.evaluate("(s) => play(9, s)", start))
    print("lỗi JS:", errs)
    b.close()
w, h = 216, 384
sheet = Image.new("RGB", (len(cells) * (w + 8) + 8, 3 * (h + 26) + 8), "#101012")
dr = ImageDraw.Draw(sheet)
from PIL import ImageFont  # noqa: E402
ft = ImageFont.truetype(os.path.join(os.environ["WINDIR"], "Fonts", "segoeui.ttf"), 15)
for i, (name, *ims) in enumerate(cells):
    for j, (im, lab) in enumerate(zip(ims, ("khung xem", "xuất A", "xuất B"))):
        x, y = 8 + i * (w + 8), j * (h + 26)
        dr.text((x, y + 3), f"{name} · {lab}", "#ececf0", font=ft)
        sheet.paste(Image.fromarray(im).resize((w, h)), (x, y + 26))
sheet.save(W / "compare.png")
(W / "result.json").write_text(json.dumps(rows, ensure_ascii=False), "utf-8")
