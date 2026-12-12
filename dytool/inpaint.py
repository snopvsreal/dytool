"""Xoá chữ Trung bằng AI (người dùng 2026-12-03: "đưa AI vào để xoá chữ Trung trong video, xoá sạch sẽ rồi mới chèn phụ
đề và caption"). Model STTN (sttn_net.py, MIT) lấp vùng chữ bằng điểm ảnh của NHIỀU khung liền nhau — sạch hơn delogo
(lấp từ viền 1 khung) và không nhấp nháy như xoá từng ảnh (LaMa). Cách làm giống video-subtitle-remover (YaoFANGUK,
Apache-2.0, chế độ sttn-det) nhưng chỉ ở ĐÚNG ô chữ OCR tìm được, đúng lúc chữ hiện:

1. mỗi vùng (ô chữ + giây) -> khung cắt quanh ô chữ (có cảnh xung quanh làm ngữ cảnh, tỉ lệ 432:240 = đầu vào model);
2. giải mã video 1 lần, cắt + thu các khung trong lúc vùng hiện vào file tạm (memmap — video dài không tràn RAM);
3. STTN từng đoạn 80 khung (gối 12 khung, trộn dần chỗ nối) — GPU nếu có, hết VRAM / lỗi CUDA thì CPU;
4. giải mã lần 2, dán phần đã lấp (mép mờ dần) vào đúng ô chữ, mã hoá ra video sạch (crf 12) — bước xuất bình thường
   (editor.export) đọc video này thay video gốc rồi mới chèn phụ đề / chữ Việt.

Trọng số sttn.pth (66 MB) tải 1 lần về data/models/sttn, bắt buộc khớp SHA256."""
from __future__ import annotations

import subprocess
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import progress

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "data" / "models" / "sttn"
MODEL_FILE = MODEL_DIR / "sttn.pth"
# bản sao trọng số STTN gốc trong video-subtitle-remover (ghim commit; blob git 4b9c2458…)
MODEL_URL = ("https://raw.githubusercontent.com/YaoFANGUK/video-subtitle-remover/"
             "f78e985e1ce75c0739bee13ab12226d5e71a958a/backend/models/sttn-det/sttn.pth")
MODEL_SHA256 = "25b0c2c30042d82efd1893bd42ec726764262d94115393a1718f8d65d2a7817b"
MODEL_SIZE = 66252587

MW, MH = 432, 240          # đầu vào STTN (patchsize trong mạng cố định theo cỡ này)
# STTN gốc: cửa sổ 21 khung bước 10 (mỗi khung tính ~3 lần) — GTX 1050 Ti 0,37 s / khung (phép chập 256 kênh trong 8
# khối transformer chiếm gần hết). Cửa sổ 20 khung bước 16 + 3 khung tham chiếu: mỗi khung ~1,4 lần
WIN, STRIDE, NREF = 12, 10, 2
CHUNK, OVERLAP = 48, 8     # số khung đọc vào 1 lần, số khung gối giữa 2 lần (trộn dần chỗ nối)
EDGE_EXT = 0.8            # giây: OCR phụ đề lấy mẫu 3 khung / s, lần đọc hụt thì câu kết thúc sớm (đã gặp: chữ còn
                          # 0,15 s sau cue -> lọt chữ, STTN còn mượn chữ đó vẽ bóng vào khung trước) -> xét thêm
                          # (0,8: hụt liền 2 khung mẫu = 0,67 s)

_dl_lock = threading.Lock()


class InpaintError(Exception):
    pass


def model_ready() -> bool:
    return MODEL_FILE.is_file() and MODEL_FILE.stat().st_size == MODEL_SIZE


def ensure_model() -> Path:
    """Tải trọng số STTN nếu chưa có (66 MB, kiểm SHA256)."""
    import hashlib
    with _dl_lock:
        if model_ready():
            return MODEL_FILE
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        part = MODEL_FILE.with_suffix(".part")
        h, got = hashlib.sha256(), 0
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "dytool"})
        with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                h.update(b)
                got += len(b)
                progress.detail(f"tải model xoá chữ: {got / 1e6:.0f} / {MODEL_SIZE / 1e6:.0f} MB")
        if h.hexdigest() != MODEL_SHA256:
            part.unlink(missing_ok=True)
            raise InpaintError("model xoá chữ tải về không khớp SHA256")
        part.replace(MODEL_FILE)
        return MODEL_FILE


@lru_cache(maxsize=2)
def _model(device: str):
    import torch
    from .sttn_net import InpaintGenerator
    m = InpaintGenerator(init_weights=False)
    m.load_state_dict(torch.load(ensure_model(), map_location="cpu")["netG"])
    return m.to(device).eval()


def _device() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            from . import services
            # người dùng chọn "chỉ CPU" cho máy chủ giọng nói (card lỗi) -> xoá chữ cũng không dùng GPU
            if services.voice_device() == "cpu":
                return "cpu"
            return "cuda"
    except Exception:          # noqa: BLE001
        pass
    return "cpu"


def _run_sttn(frames: np.ndarray, masks: np.ndarray, device: str) -> np.ndarray:
    """frames (T, MH, MW, 3) RGB uint8, masks (T, MH, MW) 0/1 -> khung đã lấp (T, MH, MW, 3) uint8 (cả khung —
    chỉ phần trong mặt nạ được dùng)."""
    import torch
    model = _model(device)
    T = len(frames)
    with torch.no_grad():
        x = torch.from_numpy(frames).to(device).permute(0, 3, 1, 2).float() / 127.5 - 1
        m = torch.from_numpy(masks).to(device).float().unsqueeze(1)
        feats = torch.cat([model.encoder(x[i:i + 8] * (1 - m[i:i + 8])) for i in range(0, T, 8)])
        out = np.zeros((T, MH, MW, 3), np.float32)
        cnt = np.zeros(T, np.float32)
        for f in range(0, T, STRIDE):
            nb = list(range(f, min(T, f + WIN)))
            if len(nb) < WIN and T > WIN:               # cửa sổ cuối đủ khung (lùi lại)
                nb = list(range(T - WIN, T))
            ref = [int(i) for i in np.linspace(0, T - 1, NREF + 2)[1:-1] if int(i) not in nb]
            if not masks[nb].any():
                continue                                # cửa sổ không có chữ: khỏi chạy model
            ids = nb + ref
            pred = model.infer(feats[ids], m[ids])
            img = torch.tanh(model.decoder(pred[:len(nb)]))
            img = ((img + 1) * 127.5).clamp(0, 255).permute(0, 2, 3, 1).float().cpu().numpy()
            for i, idx in enumerate(nb):
                out[idx] += img[i]
                cnt[idx] += 1
            if nb[-1] >= T - 1:
                break
        del feats, x, m
    res = (out / np.maximum(cnt, 1)[:, None, None, None]).astype(np.uint8)
    res[cnt == 0] = frames[cnt == 0]                   # khung không tính (không có chữ) = giữ nguyên
    return res


def _sttn_safe(frames, masks, state: dict) -> np.ndarray:
    """GPU; hết VRAM (máy chủ giọng nói đang giữ ~2 GB) -> dọn bộ đệm thử lại 1 lần; vẫn lỗi -> InpaintError (edit
    dùng cách xoá thường — chạy CPU vài giây / khung, video 1 phút mất cả giờ)."""
    import torch
    while True:
        try:
            return _run_sttn(frames, masks, state["device"])
        except progress.Cancelled:
            raise
        except Exception as e:          # noqa: BLE001
            if state["device"] == "cpu":
                raise
            msg = str(e).lower()
            if "out of memory" in msg and not state.get("retried"):
                state["retried"] = True
                torch.cuda.empty_cache()
                continue
            try:
                _model.cache_clear()
                torch.cuda.empty_cache()
            except Exception:           # noqa: BLE001
                pass
            raise InpaintError(f"GPU lỗi khi xoá chữ: {e}") from e


def text_mask(piece: np.ndarray, mbox) -> np.ndarray:
    """Mặt nạ NÉT CHỮ trong ô chữ (ảnh khung cắt cỡ model, BGR): cạnh Canny đóng kín + nới ~5 px — chỉ lấp chỗ có
    chữ, không lấp cả ô (lấp cả ô làm nhoè tờ giấy / bàn tay nằm sau chữ). Ô gần như không có cạnh = khung này không có
    chữ -> rỗng; cạnh dày đặc khắp ô (nền nhiều chi tiết) -> cả ô."""
    import cv2
    x0, y0, x1, y1 = mbox
    out = np.zeros(piece.shape[:2], np.uint8)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return out
    g = cv2.cvtColor(piece[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    e = cv2.Canny(g, 60, 160)
    if np.count_nonzero(e) < 0.01 * e.size:
        return out
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m = cv2.dilate(cv2.morphologyEx(e, cv2.MORPH_CLOSE, k), k, iterations=2) > 0
    out[y0:y1, x0:x1] = m
    if out.mean() > 0.5:
        # nửa khung cắt thành mặt nạ = cảnh nhiều chi tiết, không phải chữ (vẽ lại cả mảng hình -> nhoè hết): bỏ khung này
        out[:] = 0
    return out


def _edges(piece: np.ndarray, mbox) -> np.ndarray:
    import cv2
    x0, y0, x1, y1 = mbox
    if x1 - x0 < 3 or y1 - y0 < 3:
        return np.zeros((max(0, y1 - y0), max(0, x1 - x0)), bool)
    return cv2.Canny(cv2.cvtColor(piece[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), 60, 160) > 0


def _extend_masks(j: dict, rate: float) -> None:
    """Khung sát trước / sau lúc chữ hiện (theo OCR) mà nét chữ vẫn còn đúng chỗ -> thêm vào mặt nạ. So NÉT cạnh của
    khung biên (trong lúc hiện) với khung đang xét: chữ đứng yên thì nét trùng gần hết, nền đổi / chữ đã tắt thì không."""
    import cv2
    n, f0 = j["n"], j["f0"]
    k3 = np.ones((3, 3), np.uint8)
    lim = int(round(EDGE_EXT * rate))
    for mbox, spans in j["parts"]:
        inside = np.array([any(a <= (f0 + k) / rate <= b for a, b in spans) for k in range(n)], bool)
        if not inside.any():
            continue
        for k in range(n):
            if not inside[k]:
                continue
            for step in (1, -1):
                nb = k + step
                if not (0 <= nb < n) or inside[nb]:
                    continue                     # không phải biên theo hướng này
                piece = np.ascontiguousarray(j["mm"][k][:, :, ::-1])
                ref = _edges(piece, mbox)
                if ref.sum() < 0.01 * max(1, ref.size):
                    continue
                ref_mask = text_mask(piece, mbox)
                if not ref_mask.any():
                    continue
                # nét chữ sáng (phụ đề chữ trắng / vàng): cùng chỗ phải còn sáng — chỉ so cạnh thì nền nhiều chi tiết
                # (tay, giấy bóng) cũng "trùng" (thử thật: thêm nhầm 6 khung đã hết chữ)
                x0, y0, x1, y1 = mbox
                lum = piece[y0:y1, x0:x1].max(axis=2)
                stroke = (lum > 200) & (ref_mask[y0:y1, x0:x1] > 0)
                use_lum = np.count_nonzero(stroke) >= 0.01 * stroke.size
                # chỉ so cạnh SÁT nét chữ sáng: cạnh của nền (người, bàn ghế đang lay) trong ô đổi theo từng khung, tính
                # cả vào thì chữ vẫn còn nguyên mà tỉ lệ trùng < 50 % -> dừng sớm, sót 3–8 khung (đo 2026-12-04: trùng
                # cả ô 0,47–0,56 lúc chữ đang hiện, sát nét 0,62–0,74; khung đã hết chữ 0,29–0,39)
                cmp = ref & (cv2.dilate(stroke.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) if use_lum else ref
                if np.count_nonzero(cmp) < 0.3 * np.count_nonzero(ref):
                    cmp = ref
                need = np.count_nonzero(cmp)
                kk = nb
                while 0 <= kk < n and not inside[kk] and abs(kk - k) <= lim:
                    img = np.ascontiguousarray(j["mm"][kk][:, :, ::-1])
                    cand = cv2.dilate(_edges(img, mbox).astype(np.uint8), k3) > 0
                    if np.count_nonzero(cmp & cand) < 0.5 * need:
                        break                    # chữ đã tắt / đổi
                    # nét sáng còn sáng: chữ hiện dần / phóng to lúc mới hiện thì mới ~60 % (đo), hết chữ ~35–40 %
                    if use_lum and np.mean(img[y0:y1, x0:x1].max(axis=2)[stroke] > 170) < 0.5:
                        break
                    j["mk"][kk] |= ref_mask
                    kk += step


def _parts(r: dict) -> list[dict]:
    return r.get("parts") or [{"x": r["x"], "y": r["y"], "w": r["w"], "h": r["h"],
                               "spans": [list(x) for x in (r.get("spans") or [(r["t0"], r["t1"])])]}]


def merge_regions(regions: list[dict], gap: float = -0.05) -> list[dict]:
    """Gộp vùng có ô chữ CHẠM NHAU và hiện cùng lúc (2 lần lấp cùng 1 điểm ảnh thì lần sau đọc phải chữ chưa xoá)
    thành 1 khung cắt; mỗi ô chữ giữ mặt nạ + lúc hiện riêng (`parts`) — gộp cả ô bao rồi tìm nét chữ trong đó thì
    nét khuôn mặt cạnh nhãn tên cũng bị xoá (đã gặp). Các mảnh nối đuôi của chữ chạy theo cảnh (gap âm) giữ riêng."""
    rs = [{**r, "parts": _parts(r)} for r in regions
          if not r.get("off") and r.get("w", 0) > 0 and r.get("h", 0) > 0]

    def touch(a, b):
        sx = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
        sy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
        st = max(min(q, y) - max(p, x) for p, q in a["spans"] for x, y in b["spans"])
        return sx > -0.003 and sy > -0.003 and st > -gap

    changed = True
    while changed:
        changed = False
        out: list[dict] = []
        for r in rs:
            for o in out:
                if any(touch(a, b) for a in o["parts"] for b in r["parts"]):
                    x0, y0 = min(o["x"], r["x"]), min(o["y"], r["y"])
                    x1, y1 = max(o["x"] + o["w"], r["x"] + r["w"]), max(o["y"] + o["h"], r["y"] + r["h"])
                    o.update(x=x0, y=y0, w=x1 - x0, h=y1 - y0, t0=min(o["t0"], r["t0"]), t1=max(o["t1"], r["t1"]),
                             parts=o["parts"] + r["parts"])
                    changed = True
                    break
            else:
                out.append(r)
        rs = out
    return rs


def _crop_rect(r: dict, W: int, H: int) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    """Khung cắt quanh ô chữ (px): đủ cảnh xung quanh cho model, tỉ lệ gần 432:240, nằm trong khung hình.
    Trả về (khung cắt x, y, w, h) và (ô chữ trong khung cắt x0, y0, x1, y1)."""
    bx0, by0 = int(r["x"] * W), int(r["y"] * H)
    bx1, by1 = int(np.ceil((r["x"] + r["w"]) * W)), int(np.ceil((r["y"] + r["h"]) * H))
    bw, bh = max(2, bx1 - bx0), max(2, by1 - by0)
    ar = MW / MH
    cw = max(bw * 1.5, bh * 4 * ar, 160)
    ch = max(cw / ar, bh * 3)
    cw, ch = min(W, int(cw)), min(H, int(ch))
    cx = min(max(0, (bx0 + bx1) // 2 - cw // 2), W - cw)
    cy = min(max(0, (by0 + by1) // 2 - ch // 2), H - ch)
    return (cx, cy, cw, ch), (bx0 - cx, by0 - cy, min(cw, bx1 - cx), min(ch, by1 - cy))


def _decode(src: Path, W: int, H: int, fps: str):
    """Mọi khung của video gốc (BGR, đúng cỡ gốc) theo nhịp cố định `fps` — 2 lượt đọc ra cùng số khung."""
    cmd = ["ffmpeg", "-loglevel", "error", "-i", str(src), "-an", "-vf", f"fps={fps}",
           "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    n = W * H * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                break
            yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()


def _blur_box(frame: np.ndarray, r: dict, W: int, H: int) -> None:
    """Làm mờ mạnh 1 vùng (chữ chạy theo cảnh), mép mờ dần — ngay trong lượt ghi video sạch (trước: mỗi vùng 1 nhánh
    lọc FFmpeg crop + boxblur + overlay chạy trên MỌI khung — 200 vùng thì xuất 1 video mất hàng giờ, đã gặp)."""
    import cv2
    x0, y0 = max(0, int(r["x"] * W)), max(0, int(r["y"] * H))
    x1, y1 = min(W, int(np.ceil((r["x"] + r["w"]) * W))), min(H, int(np.ceil((r["y"] + r["h"]) * H)))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return
    f = max(4, min(x1 - x0, y1 - y0) // 6)
    ax0, ay0, ax1, ay1 = max(0, x0 - f), max(0, y0 - f), min(W, x1 + f), min(H, y1 + f)
    part = frame[ay0:ay1, ax0:ax1]
    k = max(3, (min(y1 - y0, x1 - x0) // 3) | 1)
    bl = cv2.GaussianBlur(cv2.resize(part, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), (0, 0), k / 8)
    bl = cv2.resize(bl, (ax1 - ax0, ay1 - ay0), interpolation=cv2.INTER_LINEAR)
    a = np.zeros(part.shape[:2], np.float32)
    a[y0 - ay0:y1 - ay0, x0 - ax0:x1 - ax0] = 1
    a = np.clip(cv2.GaussianBlur(a, (0, 0), f / 2) * 1.3, 0, 1)[:, :, None]
    frame[ay0:ay1, ax0:ax1] = (bl * a + part * (1 - a)).astype(np.uint8)


def clean(src: Path, regions: list[dict], out: Path, work: Path, fps: str, total: float,
          blur: list[dict] | None = None) -> int:
    """Video `src` -> `out` đã xoá chữ ở các vùng (tỉ lệ khung + giây). Trả về số vùng đã xoá (0 = không ghi `out`)."""
    import cv2
    from .editor import probe
    regs = merge_regions(regions)
    blur = [b for b in (blur or []) if b.get("w", 0) > 0 and b.get("h", 0) > 0]
    if not regs and not blur:
        return 0
    if regs:
        ensure_model()
    W, H = probe(src)
    num, _, den = str(fps).partition("/")
    rate = float(num) / float(den or 1)
    nframes = int(round(total * rate)) + 2
    tmp = work / "inpaint_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    jobs = []
    try:
        for i, r in enumerate(regs):
            f0 = max(0, int(np.floor((r["t0"] - EDGE_EXT) * rate)))
            f1 = min(nframes - 1, int(np.ceil((r["t1"] + EDGE_EXT) * rate)))
            if f1 < f0:
                continue
            crop, _ = _crop_rect(r, W, H)
            cx, cy, cw, ch = crop
            sx, sy = MW / cw, MH / ch
            parts = []
            for p in r["parts"]:
                x0, y0 = p["x"] * W - cx, p["y"] * H - cy
                x1, y1 = (p["x"] + p["w"]) * W - cx, (p["y"] + p["h"]) * H - cy
                mbox = (max(0, int(x0 * sx) - 2), max(0, int(y0 * sy) - 2),
                        min(MW, int(np.ceil(x1 * sx)) + 2), min(MH, int(np.ceil(y1 * sy)) + 2))
                parts.append((mbox, [(float(a), float(b)) for a, b in p["spans"]]))
            mm = np.lib.format.open_memmap(tmp / f"r{i}.npy", mode="w+", dtype=np.uint8, shape=(f1 - f0 + 1, MH, MW, 3))
            mk = np.lib.format.open_memmap(tmp / f"m{i}.npy", mode="w+", dtype=np.uint8, shape=(f1 - f0 + 1, MH, MW))
            jobs.append({"f0": f0, "f1": f1, "crop": crop, "parts": parts, "mm": mm, "mk": mk, "n": 0})
        if not jobs and not blur:
            return 0

        # lượt 1: cắt các khung cần lấp + mặt nạ nét chữ từng khung
        progress.detail("xoá chữ bằng AI: đọc khung hình")
        for fi, img in enumerate(_decode(src, W, H, fps)):
            if fi % 150 == 0:
                progress.check()
            t = fi / rate
            for j in jobs:
                if j["f0"] <= fi <= j["f1"]:
                    cx, cy, cw, ch = j["crop"]
                    piece = cv2.resize(img[cy:cy + ch, cx:cx + cw], (MW, MH), interpolation=cv2.INTER_AREA)
                    k = fi - j["f0"]
                    j["mm"][k] = piece[:, :, ::-1]          # RGB như lúc train
                    mk = None
                    for mbox, spans in j["parts"]:
                        if any(a <= t <= b for a, b in spans):
                            m = text_mask(piece, mbox)
                            mk = m if mk is None else (mk | m)
                    if mk is not None:
                        j["mk"][k] = mk
                    j["n"] = k + 1

        for j in jobs:
            if j["n"]:
                _extend_masks(j, rate)

        # lượt 2: lấp bằng STTN (khung không có chữ chỉ làm ngữ cảnh, không dán)
        state = {"device": _device()}
        all_frames = sum(int(np.count_nonzero(j["mk"][:j["n"]].reshape(j["n"], -1).max(1))) for j in jobs if j["n"])
        done = 0
        for j in jobs:
            n = j["n"]
            if not n:
                continue
            res = np.lib.format.open_memmap(tmp / f"o{id(j)}.npy", mode="w+", dtype=np.uint8, shape=(n, MH, MW, 3))
            start = counted = 0
            prev_tail = None
            while start < n:
                end = min(n, start + CHUNK)
                progress.check()
                masks = np.ascontiguousarray(j["mk"][start:end])
                frames = np.ascontiguousarray(j["mm"][start:end])
                if masks.any():
                    progress.detail(f"xoá chữ bằng AI ({state['device'].upper()}): khung {done} / {all_frames}")
                    got = _sttn_safe(frames, masks, state)
                    new = masks[max(0, counted - start):]       # khung gối với đoạn trước đã đếm rồi
                    done += int(np.count_nonzero(new.reshape(len(new), -1).max(1))) if len(new) else 0
                else:
                    got = frames.copy()
                if prev_tail is not None:
                    k = min(OVERLAP, len(prev_tail), end - start)
                    a = np.linspace(0, 1, k + 2)[1:-1][:, None, None, None]
                    got[:k] = (prev_tail[:k] * (1 - a) + got[:k] * a).astype(np.uint8)
                res[start:end] = got
                counted = end
                if end >= n:
                    break
                prev_tail = got[-OVERLAP:].copy()
                start = end - OVERLAP
            j["res"] = res

        # lượt 3: dán phần đã lấp vào đúng ô chữ, mã hoá video sạch
        progress.detail("xoá chữ bằng AI: ghi video đã xoá chữ")
        enc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
             "-framerate", str(fps), "-i", "-", "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:a", "copy",
             "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-shortest", str(out)],
            stdin=subprocess.PIPE)
        try:
            for fi, img in enumerate(_decode(src, W, H, fps)):
                if fi % 150 == 0:
                    progress.check()
                frame = None
                t = fi / rate
                for b in blur:
                    if b["t0"] <= t <= b["t1"]:
                        if frame is None:
                            frame = img.copy()
                        _blur_box(frame, b, W, H)
                for j in jobs:
                    k = fi - j["f0"]
                    if "res" not in j or not (0 <= k < j["n"]):
                        continue
                    m = j["mk"][k]
                    if not m.any():
                        continue
                    cx, cy, cw, ch = j["crop"]
                    # mặt nạ mép mềm ở cỡ khung cắt (chỉ nét chữ đã nới — phần hình còn lại giữ nguyên)
                    a = cv2.resize(m.astype(np.float32), (cw, ch), interpolation=cv2.INTER_LINEAR)
                    a = np.clip(cv2.GaussianBlur(a, (0, 0), 2) * 1.5, 0, 1)[:, :, None]
                    if frame is None:
                        frame = img.copy()
                    patch = cv2.resize(np.ascontiguousarray(j["res"][k][:, :, ::-1]), (cw, ch),
                                       interpolation=cv2.INTER_CUBIC).astype(np.float32)
                    part = frame[cy:cy + ch, cx:cx + cw].astype(np.float32)
                    frame[cy:cy + ch, cx:cx + cw] = (patch * a + part * (1 - a)).astype(np.uint8)
                enc.stdin.write((frame if frame is not None else img).tobytes())
            enc.stdin.close()
            if enc.wait() != 0:
                raise InpaintError("FFmpeg không ghi được video đã xoá chữ")
        except BaseException:
            enc.kill()
            enc.wait()              # chờ FFmpeg thoát hẳn rồi mới xoá file (Windows: file đang mở không xoá được)
            out.unlink(missing_ok=True)
            raise
        return len(jobs) + len(blur)
    finally:
        # dọn cả khi Dừng / lỗi ở lượt 1–2 (trước chỉ dọn ở lượt ghi video): memmap, model STTN, VRAM, file tạm
        for j in jobs:
            j.pop("res", None)
            j.pop("mm", None)
            j.pop("mk", None)
        import gc
        import shutil
        _model.cache_clear()    # trả VRAM cho máy chủ giọng nói / Demucs (model STTN nạp lại ~1 s)
        gc.collect()            # memmap còn mở thì Windows không xoá được file
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:       # noqa: BLE001
            pass
        shutil.rmtree(tmp, ignore_errors=True)
