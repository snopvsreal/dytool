"""Nhận diện khuôn mặt (YuNet — github.com/opencv/opencv_zoo, Apache-2.0; chạy bằng cv2.FaceDetectorYN có sẵn trong
OpenCV, không thêm thư viện). Dùng để đặt tiêu đề intro / đoạn mở đầu KHÔNG đè mặt người (người dùng 2026-12-03: chấm
"chỗ ít đường nét" thì mặt người — da mịn — bị coi là chỗ trống, tiêu đề đè lên mặt).
Model 227 KB tải 1 lần về data/models/yunet, ghim commit + khớp SHA256."""
from __future__ import annotations

import hashlib
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "data" / "models" / "yunet" / "face_detection_yunet_2023mar.onnx"
URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/f12e12798e8314f7c074a6656816c048dcc95b7a/"
       "models/face_detection_yunet/face_detection_yunet_2023mar.onnx")
SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
_lock = threading.Lock()


def _ensure() -> Path:
    with _lock:
        if MODEL.is_file() and MODEL.stat().st_size == 232589:
            return MODEL
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "dytool"})
        with urllib.request.urlopen(req, timeout=60) as r:
            blob = r.read()
        if hashlib.sha256(blob).hexdigest() != SHA256:
            raise RuntimeError("model nhận diện khuôn mặt tải về không khớp SHA256")
        tmp = MODEL.with_suffix(".part")
        tmp.write_bytes(blob)
        tmp.replace(MODEL)
        return MODEL


@lru_cache(maxsize=4)
def _detector(w: int, h: int):
    import cv2
    return cv2.FaceDetectorYN.create(str(_ensure()), "", (w, h), 0.7, 0.3, 50)


def detect(img: np.ndarray, min_score: float = 0.0) -> list[tuple[float, float, float, float]]:
    """Khuôn mặt trong ảnh BGR -> [(x, y, w, h)] theo tỉ lệ ảnh. Lỗi (không tải được model…) -> [].
    min_score: chỉ lấy mặt có độ tin cậy ≥ mức này (YuNet nhận nhầm bàn tay ~0,7–0,8)."""
    try:
        h, w = img.shape[:2]
        _, faces = _detector(w, h).detect(img)
    except Exception as e:      # noqa: BLE001 — chỉ là phần thêm
        print(f"Nhận diện khuôn mặt lỗi: {e}", flush=True)
        return []
    if faces is None:
        return []
    return [(float(f[0]) / w, float(f[1]) / h, float(f[2]) / w, float(f[3]) / h) for f in faces
            if float(f[14]) >= min_score]
