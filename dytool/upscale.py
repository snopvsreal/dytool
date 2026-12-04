"""Phóng to video gốc độ phân giải thấp bằng AI — Real-ESRGAN (người dùng 2026-12-04: "video chất lượng cao hơn về mọi
mặt"; trước chỉ có hqdn3d + unsharp = làm nét giả).

Đã tìm GitHub: xinntao/Real-ESRGAN (37,9k sao, BSD-3-Clause) — gói Python kéo basicsr (lỗi với torchvision mới);
Real-ESRGAN-ncnn-vulkan = exe riêng, ghi từng khung ra ảnh; video2x AGPL; spandrel MIT nhưng là thêm 1 thư viện. -> chép
mạng SRVGGNetCompact (~40 dòng, BSD-3, như sttn_net.py) + trọng số chính thức `realesr-general-x4v3` (video / ảnh thật)
và bản khử nhiễu nhẹ `realesr-general-wdn-x4v3` (bản phát hành v0.2.5.0, mỗi file kiểm SHA256), trộn 2 bản theo
`DENOISE` đúng như tuỳ chọn -dn của inference_realesrgan.py (mặc định 0,5).

Chạy torch GPU sẵn có của dytool: giải mã khung cỡ gốc -> x4 -> thu về cỡ xuất (antialias) trên GPU -> mã hoá crf 12
(bản trung gian; bước xuất bình thường mã hoá lại 1 lần). CPU quá chậm -> chỉ GPU; lỗi thì edit dùng cách cũ.

Real-ESRGAN: Copyright (c) 2021, Xintao Wang. BSD 3-Clause License (github.com/xinntao/Real-ESRGAN/blob/master/LICENSE).
"""
from __future__ import annotations

import hashlib
import queue
import subprocess
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import progress

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "data" / "models" / "realesrgan"
_REL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/"
MODELS = {   # tên file -> (SHA256, kích thước)
    "realesr-general-x4v3.pth": ("8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292", 4885111),
    "realesr-general-wdn-x4v3.pth": ("1641f8c4464b9f097c9fdda5589273713f67cf59f3d909e0bd688f0cee269dca", 4885111),
}
DENOISE = 0.5          # 0 = giữ nhiễu / chi tiết gốc, 1 = khử nhiễu mạnh (inference_realesrgan.py -dn)
VERSION = "x4v3-dn05"   # đổi model / cách trộn -> đổi để kết quả cũ trong stepcache không dùng lại

_dl_lock = threading.Lock()


class UpscaleError(Exception):
    pass


def _srvgg(num_conv: int = 32):
    """SRVGGNetCompact (Real-ESRGAN, BSD-3): 34 lớp chập 3×3, 64 kênh, PReLU, PixelShuffle x4 + cộng ảnh phóng
    nearest (mạng chỉ học phần chênh)."""
    from torch import nn
    from torch.nn import functional as F

    class SRVGGNetCompact(nn.Module):
        def __init__(self):
            super().__init__()
            self.upscale = 4
            self.body = nn.ModuleList([nn.Conv2d(3, 64, 3, 1, 1), nn.PReLU(num_parameters=64)])
            for _ in range(num_conv):
                self.body.append(nn.Conv2d(64, 64, 3, 1, 1))
                self.body.append(nn.PReLU(num_parameters=64))
            self.body.append(nn.Conv2d(64, 3 * 16, 3, 1, 1))
            self.upsampler = nn.PixelShuffle(4)

        def forward(self, x):
            out = x
            for layer in self.body:
                out = layer(out)
            return self.upsampler(out) + F.interpolate(x, scale_factor=4, mode="nearest")

    return SRVGGNetCompact()


def model_ready() -> bool:
    return all((MODEL_DIR / n).is_file() and (MODEL_DIR / n).stat().st_size == s for n, (_, s) in MODELS.items())


def ensure_model() -> None:
    """Tải 2 file trọng số (~4,9 MB mỗi file) nếu chưa có, kiểm SHA256."""
    with _dl_lock:
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        for name, (sha, size) in MODELS.items():
            dst = MODEL_DIR / name
            if dst.is_file() and dst.stat().st_size == size:
                continue
            progress.detail(f"tải model phóng to video ({name})")
            req = urllib.request.Request(_REL + name, headers={"User-Agent": "dytool"})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            if hashlib.sha256(b).hexdigest() != sha:
                raise UpscaleError(f"model phóng to tải về không khớp SHA256 ({name})")
            part = dst.with_suffix(".part")
            part.write_bytes(b)
            part.replace(dst)


@lru_cache(maxsize=1)
def _model(device: str):
    import torch
    ensure_model()
    a = torch.load(MODEL_DIR / "realesr-general-x4v3.pth", map_location="cpu", weights_only=True)["params"]
    b = torch.load(MODEL_DIR / "realesr-general-wdn-x4v3.pth", map_location="cpu", weights_only=True)["params"]
    # trộn trọng số (DNI) đúng như inference_realesrgan.py: dni_weight = [dn, 1 - dn] cho [x4v3 (khử nhiễu mạnh),
    # wdn-x4v3 (khử nhiễu nhẹ, giữ chi tiết)]
    mix = {k: DENOISE * a[k] + (1 - DENOISE) * b[k] for k in a}
    m = _srvgg()
    m.load_state_dict(mix, strict=True)
    return m.to(device).eval()


def _decode(src: Path, w: int, h: int):
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(src), "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{w}x{h}", "-"], stdout=subprocess.PIPE)
    n = w * h * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(bytearray(b), np.uint8).reshape(h, w, 3)     # bytearray: mảng ghi được cho torch
    finally:
        p.stdout.close()
        p.wait()


def count_frames(src: Path, fps: str, dur: float) -> int:
    try:
        a, b = (float(x) for x in str(fps).split("/")) if "/" in str(fps) else (float(fps), 1.0)
        return max(1, int(dur * a / b))
    except (ValueError, ZeroDivisionError):
        return max(1, int(dur * 30))


def upscale(src: Path, out: Path, src_size: tuple[int, int], size: tuple[int, int], fps: str, dur: float,
            device: str = "cuda") -> None:
    """Phóng video `src` (cỡ src_size) lên `size` bằng Real-ESRGAN -> `out` (H.264 crf 12, giữ tiếng gốc)."""
    import torch
    import torch.nn.functional as F
    if device != "cuda":
        raise UpscaleError("máy không có GPU NVIDIA (CPU quá chậm, vài giây / khung)")
    sw, sh = src_size
    W, H = size
    total = count_frames(src, fps, dur)
    model = _model(device)
    out = Path(out)
    tmp = out.with_suffix(".part.mp4")
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-framerate", str(fps), "-i", "-", "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:a", "copy",
         "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-shortest", str(tmp)],
        stdin=subprocess.PIPE)
    # đọc khung ở luồng riêng: giải mã FFmpeg chạy song song với GPU
    q: queue.Queue = queue.Queue(maxsize=8)

    def reader():
        try:
            for img in _decode(src, sw, sh):
                q.put(img)
        finally:
            q.put(None)
    th = threading.Thread(target=reader, daemon=True, name="upscale-read")
    th.start()
    done = 0
    ok = False
    try:
        with torch.inference_mode():
            while True:
                img = q.get()
                if img is None:
                    break
                x = torch.from_numpy(img).to(device).permute(2, 0, 1).unsqueeze(0).float() / 255
                y = model(x)
                y = F.interpolate(y, size=(H, W), mode="bicubic", antialias=True, align_corners=False)
                y = (y.clamp(0, 1) * 255).round().byte().squeeze(0).permute(1, 2, 0).contiguous().cpu().numpy()
                enc.stdin.write(y.tobytes())
                done += 1
                if done % 30 == 0:
                    progress.detail(f"phóng to bằng AI (Real-ESRGAN): khung {done} / {total}")
                    progress.check()
        ok = True
    finally:
        try:
            enc.stdin.close()
        except OSError:
            pass
        if not ok:
            enc.kill()
            # bỏ phần còn lại để luồng đọc thoát
            while th.is_alive():
                try:
                    q.get(timeout=0.5)
                except queue.Empty:
                    pass
        enc.wait()
        torch.cuda.empty_cache()
    if enc.returncode or not tmp.is_file() or done == 0:
        tmp.unlink(missing_ok=True)
        raise UpscaleError("FFmpeg không ghi được video đã phóng to")
    tmp.replace(out)


def image(img, short: int = 1080):
    """Ảnh PIL độ phân giải thấp (khung cover lấy từ video gốc 576p / 720p) -> phóng bằng Real-ESRGAN tới cạnh ngắn
    `short` (giữ tỉ lệ). Không GPU / lỗi / ảnh đã đủ lớn -> trả nguyên ảnh. ~1 s / ảnh trên GTX 1050 Ti."""
    from PIL import Image
    w, h = img.size
    if min(w, h) >= short:
        return img
    try:
        import torch
        import torch.nn.functional as F
        from .inpaint import _device
        if _device() != "cuda":
            return img
        k = short / min(w, h)
        W, H = int(round(w * k / 2)) * 2, int(round(h * k / 2)) * 2
        with torch.inference_mode():
            x = torch.from_numpy(np.asarray(img.convert("RGB"), np.uint8).copy()).to("cuda")
            x = x.permute(2, 0, 1).unsqueeze(0).float() / 255
            y = F.interpolate(_model("cuda")(x), size=(H, W), mode="bicubic", antialias=True, align_corners=False)
            y = (y.clamp(0, 1) * 255).round().byte().squeeze(0).permute(1, 2, 0).cpu().numpy()
        torch.cuda.empty_cache()
        return Image.fromarray(y)
    except Exception as e:      # noqa: BLE001 — chỉ là phần thêm
        print(f"Phóng to ảnh bằng AI lỗi: {e}", flush=True)
        return img
