"""Tự dò vị trí phụ đề tiếng Trung in cứng bằng RapidOCR trên vài khung hình mẫu."""

import logging
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

CJK = re.compile(r"[一-鿿]")


@lru_cache(maxsize=1)
def _ocr():
    from rapidocr import RapidOCR
    logging.getLogger("RapidOCR").setLevel(logging.WARNING)
    return RapidOCR()


def _frame(video: Path, t: float, w: int, h: int) -> np.ndarray | None:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video),
                          "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3) if len(raw) == w * h * 3 else None


def detect_band(video: Path, duration: float, w: int, h: int, samples: int = 10,
                min_frames: int = 2, region_from: float = 0.5) -> tuple[float, float] | None:
    """Trả về (y_from, y_to) theo tỉ lệ chiều cao, hoặc None nếu không thấy sub.
    Chỉ xét chữ Hán ở nửa dưới khung hình (bỏ qua UI game/logo ở phía trên),
    và chỉ tính là sub khi xuất hiện ở >= min_frames khung."""
    # OCR trên ảnh thu nhỏ (cạnh ngắn ~720) cho nhanh
    k = min(1.0, 720 / min(w, h))
    sw, sh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    boxes = []   # (frame, top, bottom)
    for i in range(samples):
        img = _frame(video, duration * (i + 0.5) / samples, sw, sh)
        if img is None:
            continue
        res = _ocr()(img)
        if res.boxes is None:
            continue
        for box, txt, score in zip(res.boxes, res.txts, res.scores):
            ys = box[:, 1] / sh
            if score < 0.6 or not CJK.search(txt) or ys.mean() < region_from:
                continue
            boxes.append((i, float(ys.min()), float(ys.max())))
    if not boxes:
        return None
    # Phụ đề luôn nằm cùng 1 hàng ở mọi khung: gom các box có tâm gần nhau,
    # chọn hàng xuất hiện ở nhiều khung nhất (loại chữ UI game, sticker... chỉ thỉnh thoảng hiện)
    best: list = []
    for _, t0, b0 in boxes:
        c0 = (t0 + b0) / 2
        row = [bx for bx in boxes if abs((bx[1] + bx[2]) / 2 - c0) < 0.035]
        if len({f for f, *_ in row}) > len({f for f, *_ in best}):
            best = row
    if len({f for f, *_ in best}) < min_frames:
        return None
    pad = 0.004
    return max(0.0, min(t for _, t, _ in best) - pad), min(1.0, max(b for *_, b in best) + pad)


def extract_cues(video: Path, band: tuple[float, float], w: int, h: int, duration: float,
                 fps: float = 3.0) -> list[dict]:
    """Đọc NỘI DUNG phụ đề in cứng theo thời gian: OCR dải sub ở `fps` khung/giây,
    gộp các khung liên tiếp cùng nội dung thành 1 câu {start, end, text}.
    Bỏ chữ đứng yên suốt video (logo, ID kênh...)."""
    from difflib import SequenceMatcher
    y1, y2 = int(h * band[0]) // 2 * 2, int(h * band[1]) // 2 * 2
    cw = min(w, 1080)                     # độ phân giải gốc (tối đa 1080) để OCR chính xác
    ch = max(16, int((y2 - y1) * cw / w)) // 2 * 2
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf",
                          f"fps={fps},crop={w}:{y2 - y1}:0:{y1},scale={cw}:{ch}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    n = len(raw) // (cw * ch * 3)
    frames = np.frombuffer(raw[: n * cw * ch * 3], np.uint8).reshape(n, ch, cw, 3)
    from . import progress
    texts, rects = [], []
    last_mask, last_text, last_rect = None, "", None
    bh = band[1] - band[0]
    for fi, f in enumerate(frames):
        if fi % 5 == 0:
            progress.detail(f"khung {fi + 1}/{n}")
        # chỉ OCR khi chữ trên dải sub thay đổi (so mặt nạ điểm ảnh sáng = chữ trắng)
        mask = f.max(axis=2) > 200
        if last_mask is not None and np.mean(mask != last_mask) < 0.015:
            texts.append(last_text)
            rects.append(last_rect)
            continue
        res = _ocr()(f)
        rect = None
        if res.boxes is None:
            t = ""
        else:
            # các dòng sub theo thứ tự trên -> dưới
            keep = [(b, t) for b, t, s in zip(res.boxes, res.txts, res.scores) if s >= 0.6 and CJK.search(t)]
            items = sorted(((float(b[:, 1].mean()), t) for b, t in keep), key=lambda x: x[0])
            t = "".join(t for _, t in items).strip()
            # chỉ giữ chữ Hán, số, chữ Latin và dấu câu tiếng Trung (bỏ ký tự rác OCR như の, ・)
            t = re.sub(r"[^一-鿿0-9A-Za-z，。！？、：；“”…—]", "", t)
            if keep:
                # chỗ chữ nằm (tỉ lệ cả khung) — xoá đúng ô chữ thay vì làm mờ cả dải (editor.text_regions)
                xs = np.concatenate([b[:, 0] for b, _ in keep]) / cw
                ys = band[0] + np.concatenate([b[:, 1] for b, _ in keep]) / ch * bh
                rect = [float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())]
        texts.append(t)
        rects.append(rect)
        last_mask, last_text, last_rect = mask, t, rect
    # chữ xuất hiện ở > 60% số khung = logo/ID kênh, không phải lời thoại
    from collections import Counter
    common = {t for t, c in Counter(texts).items() if t and c > 0.6 * max(1, n)}
    cues: list[dict] = []
    for i, t in enumerate(texts):
        t = "" if t in common else t
        start = i / fps
        prev = cues[-1]["text"] if cues else ""
        same = t and prev and (SequenceMatcher(None, prev, t).ratio() >= 0.6 or prev in t or t in prev)
        r = rects[i] if t else None
        if cues and same and start - cues[-1]["end"] <= 1.0 / fps + 1e-6:
            cues[-1]["end"] = start + 1 / fps
            if len(t) > len(cues[-1]["text"]):      # giữ bản đọc dài/đủ nhất
                cues[-1]["text"] = t
            if r:
                b = cues[-1].get("box")
                cues[-1]["box"] = r if not b else [min(b[0], r[0]), min(b[1], r[1]), max(b[2], r[2]), max(b[3], r[3])]
        elif t:
            cues.append({"start": start, "end": start + 1 / fps, "text": t, **({"box": r} if r else {})})
    return [c for c in cues if c["end"] - c["start"] >= 0.3 and len(CJK.findall(c["text"])) >= 2]


def edge_flashes(video: Path, band: tuple[float, float], w: int, h: int, duration: float,
                 cues: list[dict]) -> list[dict]:
    """Phụ đề chớp 1–2 khung ở ĐẦU / CUỐI video (sót từ đoạn cắt trước / sau — đã gặp 2026-12-04: "属实也是有些疲惫了"
    2 khung đầu, nhấp nháy ngay khi hết intro). OCR 3 khung / s không thấy (khung mẫu đầu tiên rơi vào khung thứ 3) ->
    OCR đúng khung đầu + khung cuối. Chỉ để XOÁ (không đưa vào bản dịch): trả câu dạng extract_cues có "box"."""
    y1, y2 = int(h * band[0]) // 2 * 2, int(h * band[1]) // 2 * 2
    cw = min(w, 1080)
    ch = max(16, int((y2 - y1) * cw / w)) // 2 * 2
    vf = f"crop={w}:{y2 - y1}:0:{y1},scale={cw}:{ch}"
    out = []
    for at_end in (False, True):
        pre = ["-sseof", "-0.25"] if at_end else []
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", *pre, "-i", str(video), "-vf", vf,
                              *([] if at_end else ["-frames:v", "1"]),
                              "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
        n = len(raw) // (cw * ch * 3)
        if not n:
            continue
        k = n - 1 if at_end else 0
        f = np.frombuffer(raw[k * cw * ch * 3:(k + 1) * cw * ch * 3], np.uint8).reshape(ch, cw, 3)
        res = _ocr()(f)
        if res.boxes is None:
            continue
        keep = [(b, t) for b, t, s in zip(res.boxes, res.txts, res.scores) if s >= 0.6 and len(CJK.findall(t)) >= 2]
        if not keep:
            continue
        t0, t1 = (max(0.0, duration - 0.1), duration) if at_end else (0.0, 0.1)
        # câu OCR thường đã có ở đúng lúc đó (cùng chữ) -> không cần thêm
        txt = "".join(t for _, t in keep)
        if any(c["start"] <= (t0 + t1) / 2 + 0.35 and c["end"] >= (t0 + t1) / 2 - 0.35 and
               (txt in c["text"] or c["text"] in txt) for c in cues):
            continue
        xs = np.concatenate([b[:, 0] for b, _ in keep]) / cw
        ys = band[0] + np.concatenate([b[:, 1] for b, _ in keep]) / ch * (band[1] - band[0])
        out.append({"start": t0, "end": t1, "text": txt,
                    "box": [float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())]})
    return out


def detect_text_boxes(video: Path, duration: float, w: int, h: int, band=None, step: float = 1.5,
                      max_samples: int = 24) -> list[dict]:
    """Chữ Trung in trên video NGOÀI dải phụ đề (tiêu đề, chú thích, sticker chữ) — người dùng 2026-12-02: "xoá chữ
    Trung ngoài dải phụ đề". OCR khung hình mỗi `step` giây, gom hộp chữ cùng chỗ qua các khung (IoU), mỗi cụm = 1 vùng
    làm mờ {x, y, w, h (tỉ lệ khung), t0, t1 (giây)}. Bỏ: chữ nằm trong dải phụ đề (đã làm mờ riêng), hộp quá to (biển
    hiệu / cảnh thật — làm mờ cả mảng hình xấu hơn để chữ), chữ chỉ thoáng qua 1 khung ở video dài."""
    from . import progress
    # 1 lần FFmpeg lấy mọi khung mẫu (mỗi khung 1 lần -ss ~0,4 s), ảnh nhỏ (cạnh ngắn 540: chữ tiêu đề vẫn đọc được),
    # khung gần giống khung trước thì dùng lại kết quả OCR — video 51 s: 67 s -> ~10 s
    k = min(1.0, 540 / min(w, h))
    sw, sh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    n = max(1, min(max_samples, int(duration / step)))
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf",
                          f"fps={n / max(duration, 0.1):.5f},scale={sw}:{sh}", "-frames:v", str(n),
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    m = len(raw) // (sw * sh * 3)
    frames = np.frombuffer(raw[: m * sw * sh * 3], np.uint8).reshape(m, sh, sw, 3)
    times = [(i + 0.5) * duration / max(n, 1) for i in range(m)]
    found = []      # (t, x0, y0, x1, y1) tỉ lệ
    last, last_res = None, []
    for i, (t, img) in enumerate(zip(times, frames)):
        if i % 5 == 0:
            progress.detail(f"tìm chữ Trung trên hình: khung {i + 1}/{m}")
        small = img[::8, ::8].astype(np.int16)
        if last is not None and np.abs(small - last).mean() < 4:
            found += [(t, *bx) for bx in last_res]          # cảnh đứng yên: chữ vẫn ở đó
            continue
        last, last_res = small, []
        res = _ocr()(img)
        if res.boxes is None:
            continue
        for box, txt, score in zip(res.boxes, res.txts, res.scores):
            if score < 0.6 or len(CJK.findall(txt)) < 2:
                continue
            xs, ys = box[:, 0] / sw, box[:, 1] / sh
            x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
            cy = (y0 + y1) / 2
            if band and band[0] - 0.02 <= cy <= band[1] + 0.02:
                continue                     # phụ đề — dải mờ riêng đã che
            if (x1 - x0) * (y1 - y0) > 0.18:
                continue
            found.append((t, x0, y0, x1, y1))
            last_res.append((x0, y0, x1, y1))

    def iou(a, b):
        ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
        iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
        inter = ix * iy
        u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
        return inter / u if u > 0 else 0.0
    clusters: list[dict] = []
    for t, *bx in found:
        for c in clusters:
            if iou(c["box"], bx) > 0.3 or (abs((c["box"][1] + c["box"][3]) / 2 - (bx[1] + bx[3]) / 2) < 0.02
                                           and min(c["box"][2], bx[2]) > max(c["box"][0], bx[0])):
                c["box"] = [min(c["box"][0], bx[0]), min(c["box"][1], bx[1]), max(c["box"][2], bx[2]),
                            max(c["box"][3], bx[3])]
                c["ts"].append(t)
                break
        else:
            clusters.append({"box": list(bx), "ts": [t]})
    out = []
    for c in clusters:
        if len(c["ts"]) < 2 and duration > 6:
            continue
        x0, y0, x1, y1 = c["box"]
        px, py = 0.012, 0.008
        x0, y0, x1, y1 = max(0.0, x0 - px), max(0.0, y0 - py), min(1.0, x1 + px), min(1.0, y1 + py)
        # chữ hiện từng lúc (vd. chú thích ở vài đoạn) -> mỗi lúc 1 vùng, không che suốt từ lần đầu tới lần cuối
        dt = duration / max(m, 1)
        ts = sorted(set(c["ts"]))
        runs, cur = [], [ts[0]]
        for t in ts[1:]:
            if t - cur[-1] > dt * 1.6:
                runs.append(cur)
                cur = [t]
            else:
                cur.append(t)
        runs.append(cur)
        for r in runs:
            t0, t1 = max(0.0, r[0] - dt * 0.75), min(duration, r[-1] + dt * 0.75)
            if t0 <= dt:
                t0 = 0.0
            if t1 >= duration - dt:
                t1 = duration
            out.append({"x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4),
                        "t0": round(t0, 2), "t1": round(t1, 2)})
    return out[:16]
