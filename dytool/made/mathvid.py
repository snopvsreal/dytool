"""Xuất video từ bộ biến hình công thức (web/static/mathfx) — P1.2 của docs/math-video-plan.md.

Engine là JS (KaTeX + FLIP) nên khung hình do Chromium vẽ: mở trang sân khấu tối giản (chỉ engine + scene, không
giao diện app) ở Chromium ẨN của Playwright, đúng 1080×1920, rồi với từng khung `seek(i / fps)` -> chụp (CDP
Page.captureScreenshot) -> đẩy ảnh vào FFmpeg qua ống. `seek` tất định (đã thử 240 lần tua ngẫu nhiên, chụp lại giống
từng byte) nên chụp lần lượt = đúng video. Khung đứng yên (`moving(t)` false) không chụp lại: gửi lại ảnh trước.

Trình duyệt: Chromium của Playwright (máy phát triển) -> Edge (Windows có sẵn) -> nhân no1tdBrowser của dytool. Không
`connect_over_cdp`: tiến trình riêng, đóng khi xong.
"""
from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import time
from pathlib import Path

W, H = 1080, 1920
STATIC = Path(__file__).resolve().parent.parent / "web" / "static" / "mathfx"
CRF, PRESET = 16, "medium"     # chữ mảnh trên nền tối: crf thấp để không vỡ nét
JPEG_Q = 95


class MathVidError(RuntimeError):
    pass


def _page_html() -> str:
    u = lambda p: (STATIC / p).as_uri()     # noqa: E731
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="{u('katex/katex.min.css')}">
<link rel="stylesheet" href="{u('mathfx.css')}">
<script src="{u('katex/katex.min.js')}"></script>
<script src="{u('mathfx.js')}"></script>
<style>html,body{{margin:0;background:#000;overflow:hidden}}</style></head>
<body><div id="host"></div></body></html>"""


def _launch(pw, log=None):
    """Chromium ẩn: bản của Playwright, không có thì Edge, rồi nhân no1tdBrowser (bản cài cho người dùng không tải
    Chromium của Playwright)."""
    errs = []
    tries = [("Chromium", {})]
    tries.append(("Edge", {"channel": "msedge"}))
    try:
        from .. import browsers
        exe = next(iter(sorted(browsers.SDK_DIR.glob("ShardX-*/chrome.exe"))), None)
        if exe:
            tries.append((browsers.ENGINE_NAME, {"executable_path": str(exe)}))
    except Exception:       # noqa: BLE001
        pass
    for name, kw in tries:
        try:
            b = pw.chromium.launch(headless=True, args=["--force-color-profile=srgb", "--hide-scrollbars",
                                                        "--disable-lcd-text", "--font-render-hinting=none"], **kw)
            if log:
                log(f"trình duyệt dựng hình: {name}")
            return b
        except Exception as e:      # noqa: BLE001
            errs.append(f"{name}: {str(e).splitlines()[0][:160]}")
    raise MathVidError("Không mở được trình duyệt để dựng hình — " + " | ".join(errs))


def render(scene: dict, out: Path, fps: int = 30, audio: Path | None = None, on_progress=None, log=None) -> dict:
    """Dựng scene (định dạng mathfx đã biên dịch) thành MP4 H.264 1080×1920. on_progress(phần trăm) — có thể ném
    lỗi để dừng (progress.check). Trả {duration, frames, shot, fps, secs}."""
    from playwright.sync_api import sync_playwright

    if fps not in (24, 25, 30, 50, 60):
        fps = 30
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_suffix(".part.mp4")
    t_start = time.time()
    with tempfile.TemporaryDirectory(prefix="mathvid_") as td, sync_playwright() as pw:
        page_f = Path(td) / "stage.html"
        page_f.write_text(_page_html(), encoding="utf-8")
        browser = _launch(pw, log)
        proc = None
        try:
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            errs: list[str] = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(page_f.as_uri())
            info = page.evaluate("""async sc => {
                window.st = await MathFX.create(document.getElementById('host'), sc);
                return {d: st.duration, bad: document.querySelectorAll('.katex-error').length}; }""",
                                 json.loads(json.dumps(scene)))
            if errs:
                raise MathVidError("Lỗi khi dựng cảnh: " + errs[0][:300])
            if info["bad"]:
                raise MathVidError(f"Có {info['bad']} công thức KaTeX không đọc được")
            dur = float(info["d"])
            n = max(1, int(round(dur * fps)))
            cdp = page.context.new_cdp_session(page)
            cmd = ["ffmpeg", "-y", "-v", "error", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(fps),
                   "-i", "-"]
            if audio:
                cmd += ["-i", str(audio)]
            # ảnh JPEG là dải màu đầy đủ (yuvj) -> đổi về dải TV bt709 như video thường (để nguyên thì điện thoại /
            # TikTok hiểu sai dải màu, nền tối bị bạc)
            cmd += ["-vf", "scale=out_range=tv:out_color_matrix=bt709,format=yuv420p",
                    "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:v", "libx264", "-preset", PRESET, "-crf", str(CRF), "-x264-params", "aq-mode=3",
                    "-r", str(fps)]
            if audio:
                cmd += ["-c:a", "aac", "-b:a", "192k", "-af", "apad", "-t", f"{n / fps:.3f}"]
            cmd += ["-movflags", "+faststart", str(tmp_out)]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            last, still, shot = None, False, 0
            for i in range(n):
                t = i / fps
                moving = page.evaluate("t => { const m = st.moving(t); st.seek(t); return m; }", t)
                if last is None or moving or not still:
                    r = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": JPEG_Q,
                                                            "optimizeForSpeed": True})
                    last = base64.b64decode(r["data"])
                    shot += 1
                still = not moving      # khung đứng yên đầu tiên vẫn chụp (trạng thái vừa dừng), các khung sau dùng lại
                try:
                    proc.stdin.write(last)
                except BrokenPipeError:
                    break
                if on_progress and i % 10 == 0:
                    on_progress(i * 100 // n)
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", "replace")
            if proc.wait() != 0:
                raise MathVidError(f"FFmpeg lỗi khi ghép video: {err[-400:]}")
            proc = None
        finally:
            if proc:                 # lỗi / Dừng giữa chừng: tắt FFmpeg, bỏ file dở
                proc.kill()
                proc.wait()
                tmp_out.unlink(missing_ok=True)
            browser.close()
    for k in range(20):            # Windows: file cũ đang được phát / đọc thì chưa thay được -> thử lại
        try:
            tmp_out.replace(out)
            break
        except PermissionError:
            if k == 19:
                raise MathVidError("Không thay được video cũ (đang mở ở đâu đó?) — bản mới: " + tmp_out.name)
            time.sleep(0.5)
    if on_progress:
        on_progress(100)
    return {"duration": dur, "frames": n, "shot": shot, "fps": fps, "secs": round(time.time() - t_start, 1)}


def still(scene: dict, t: float, out: Path, quality: int = 92) -> None:
    """1 khung ở giây t -> JPEG 1080×1920 (cover / ảnh mẫu dạng bài). t < 0 = tự chọn: giữa đếm ngược nếu có (vòng
    "Dừng lại đoán thử!" — gây tò mò, chưa lộ lời giải), không thì lúc đề đã hiện đủ."""
    from playwright.sync_api import sync_playwright
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mathvid_") as td, sync_playwright() as pw:
        page_f = Path(td) / "stage.html"
        page_f.write_text(_page_html(), encoding="utf-8")
        browser = _launch(pw)
        try:
            page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            page.goto(page_f.as_uri())
            page.evaluate("""async ([sc, t]) => {
                window.st = await MathFX.create(document.getElementById('host'), sc);
                const cd = sc.countdown;
                if (t < 0) t = cd ? cd.at + Math.min(1.2, cd.sec / 2) : st.timing[0].at + st.timing[0].dur + 0.6;
                st.seek(t); }""", [json.loads(json.dumps(scene)), float(t)])
            out.write_bytes(page.screenshot(type="jpeg", quality=quality))
        finally:
            browser.close()
