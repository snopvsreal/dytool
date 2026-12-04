"""Nhận ra từng nhân vật trong video theo giọng nói → mỗi nhân vật 1 giọng lồng tiếng riêng (người dùng 2026-12-04:
"mỗi nhân vật 1 giọng riêng"; trước: mọi người nói cùng giới tính chung 1 giọng).

Đã tìm GitHub: pyannote-audio (MIT, model trên Hugging Face phải đăng nhập + đồng ý điều khoản, kéo nhiều thư viện),
whisper-diarization (BSD-2, kéo NeMo), FunASR / 3D-Speaker (Apache-2.0, cần modelscope), sherpa-onnx (k2-fsa,
Apache-2.0) — sherpa-onnx đóng gói sẵn model nhận dạng người nói của 3D-Speaker dạng ONNX trên GitHub Releases. Dùng:
CAM++ `3dspeaker_speech_campplus_sv_zh-cn_16k-common` (Apache-2.0, huấn luyện trên tiếng Trung — đúng video Douyin,
28 MB, kiểm SHA256 theo `asset.digest`), chạy bằng onnxruntime sẵn có (RapidOCR) + fbank Kaldi của torchaudio — không
thêm thư viện.

Cách làm: mỗi lượt nói ≥ MIN_EMBED giây trên giọng đã tách (Demucs) -> vector 192 chiều -> gom cụm (liên kết trung bình
theo cosin, ngưỡng SAME) -> 1 cụm = 1 nhân vật. Giới tính của nhân vật = đa số (theo thời lượng) các lượt của cụm —
1 nhân vật không còn đổi nam / nữ giữa chừng vì 1 câu bị nhận nhầm. Lượt quá ngắn: gán cụm gần nhất nếu đủ giống, không
thì nhân vật nói nhiều nhất cùng giới. Mỗi giới tối đa MAX_PER_GENDER nhân vật (thừa -> gộp vào nhân vật giống nhất).
Nhân vật nói nhiều nhất mỗi giới = giọng chính của kênh (như trước), các nhân vật sau = giọng phụ (`dub.page_voices`).
"""
from __future__ import annotations

import hashlib
import threading
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / "data" / "models" / "speaker"
MODEL = "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/" + MODEL
SHA256 = "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25"
SIZE = 28281139
SR = 16000
MIN_EMBED = 0.6          # lượt ngắn hơn: vector không đáng tin
MIN_CLUSTER = 1.0        # chỉ lượt ≥ chừng này giây mới dùng để gom cụm (ngắn hơn chỉ gán vào cụm có sẵn)
SAME = 0.40              # cosin trung bình 2 cụm ≥ ngưỡng -> cùng 1 người (đo trên video Douyin: cùng người 0,5–0,9,
                         # khác người 0,1–0,35; thấp hơn = thiên về ít nhân vật — tách nhầm 1 người thành 2 giọng khó
                         # nghe hơn gộp 2 người)
GENDER_GAP = 0.15       # trừ vào độ giống khi 2 lượt bị nhận khác giới tính
ATTACH = 0.35            # lượt ngắn giống cụm ≥ ngưỡng này thì gán vào cụm đó
MIN_SPEAKER = 3.0        # nhân vật tổng < chừng này giây nói -> gộp vào nhân vật giống nhất (thường là nhiễu / tiếng
                         # cười lọt qua Demucs)
MAX_PER_GENDER = 3
VERSION = 2              # đổi cách gom -> đổi số để stepcache không dùng kết quả cũ

_dl_lock = threading.Lock()


def ensure_model() -> Path:
    dst = MODEL_DIR / MODEL
    with _dl_lock:
        if dst.is_file() and dst.stat().st_size == SIZE:
            return dst
        from . import progress
        progress.detail("tải model nhận ra nhân vật (28 MB)")
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "dytool"})
        with urllib.request.urlopen(req, timeout=120) as r:
            b = r.read()
        if hashlib.sha256(b).hexdigest() != SHA256:
            raise RuntimeError("model nhận ra nhân vật tải về không khớp SHA256")
        part = dst.with_suffix(".part")
        part.write_bytes(b)
        part.replace(dst)
    return dst


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    return ort.InferenceSession(str(ensure_model()), providers=["CPUExecutionProvider"])


def embed(x: np.ndarray) -> np.ndarray:
    """Âm thanh 16 kHz (float -1..1) -> vector 192 chiều đã chuẩn hoá độ dài 1. Đặc trưng = fbank Kaldi 80 dải, trừ
    trung bình theo thời gian (metadata model: feature_normalize_type global-mean) — đúng như 3D-Speaker."""
    import torch
    from torchaudio.compliance import kaldi
    f = kaldi.fbank(torch.from_numpy(np.array(x, np.float32)).unsqueeze(0), num_mel_bins=80,
                    sample_frequency=SR, dither=0.0)
    f = (f - f.mean(0, keepdim=True)).numpy()[None].astype(np.float32)
    v = _session().run(None, {"x": f})[0][0]
    return v / (np.linalg.norm(v) + 1e-9)


def _cluster(vecs: list[np.ndarray], gs: list[str]) -> list[int]:
    """Gom cụm liên kết trung bình (average linkage) theo cosin, dừng khi 2 cụm gần nhất < SAME. 2 lượt bị nhận khác
    giới tính: trừ GENDER_GAP (phải giống giọng hơn hẳn mới gộp — "老婆你冷不冷" của người chồng từng bị gộp vào vợ).
    n nhỏ (≤ vài chục lượt / video) -> làm tay, không cần scipy."""
    n = len(vecs)
    if n == 0:
        return []
    sim = np.clip(np.stack(vecs) @ np.stack(vecs).T, -1, 1)
    gv = np.array([g == "female" for g in gs])
    sim = sim - GENDER_GAP * (gv[:, None] != gv[None, :])
    groups = [[i] for i in range(n)]
    while len(groups) > 1:
        best, bi, bj = -2.0, -1, -1
        for a in range(len(groups)):
            for b in range(a + 1, len(groups)):
                s = float(sim[np.ix_(groups[a], groups[b])].mean())
                if s > best:
                    best, bi, bj = s, a, b
        if best < SAME:
            break
        groups[bi] += groups.pop(bj)
    lab = [0] * n
    for k, g in enumerate(groups):
        for i in g:
            lab[i] = k
    return lab


def _load(path: Path) -> np.ndarray:
    from .gender import _load as load
    return load(path)


def assign(vocals: Path, utts: list[dict], genders: list[str], fixed_gender: bool = False) -> dict:
    """Trả {"genders": [...], "speakers": [rank, ...], "sims": ...}: rank = thứ tự nhân vật trong cùng giới (0 = nói
    nhiều nhất = giọng chính). fixed_gender: kênh chọn "Luôn giọng nam / nữ" -> không đổi giới tính."""
    x = _load(vocals)
    dur = [max(0.0, float(u["end"]) - float(u["start"])) for u in utts]
    vecs: list[np.ndarray | None] = []
    for u, d in zip(utts, dur):
        if d < MIN_EMBED:
            vecs.append(None)
            continue
        seg = x[int(float(u["start"]) * SR):int(float(u["end"]) * SR)]
        vecs.append(embed(seg) if len(seg) >= int(MIN_EMBED * SR) else None)
    core = [i for i, v in enumerate(vecs) if v is not None and dur[i] >= MIN_CLUSTER]
    if not core:
        return {"genders": list(genders), "speakers": [0] * len(utts), "n": 1}
    lab_core = _cluster([vecs[i] for i in core], [genders[i] for i in core])
    lab: list[int | None] = [None] * len(utts)
    for i, k in zip(core, lab_core):
        lab[i] = k

    def centroids():
        cs = {}
        for i, k in enumerate(lab):
            if k is not None and vecs[i] is not None:
                cs.setdefault(k, []).append(vecs[i] * dur[i])
        out = {}
        for k, vs in cs.items():
            c = np.sum(vs, axis=0)
            out[k] = c / (np.linalg.norm(c) + 1e-9)
        return out

    # giới tính từng nhân vật = đa số theo thời lượng
    def cluster_gender(k):
        f = sum(dur[i] for i in range(len(utts)) if lab[i] == k and genders[i] == "female")
        m = sum(dur[i] for i in range(len(utts)) if lab[i] == k and genders[i] != "female")
        return "female" if f > m else "male"
    # lượt ngắn có vector: gán cụm giống nhất nếu đủ giống (khác giới thì trừ GENDER_GAP)
    cen = centroids()
    g = {k: cluster_gender(k) for k in cen}
    for i, v in enumerate(vecs):
        if lab[i] is None and v is not None:
            k, s = max(((k, float(c @ v) - (GENDER_GAP if g[k] != genders[i] else 0)) for k, c in cen.items()),
                       key=lambda t: t[1])
            if s >= ATTACH:
                lab[i] = k
    talk = lambda k: sum(dur[i] for i in range(len(utts)) if lab[i] == k)   # noqa: E731
    # nhân vật quá ít lời / thừa so với MAX_PER_GENDER -> gộp vào nhân vật CÙNG GIỚI giống nhất (không có nhân vật
    # cùng giới thì giữ: khác giới là dấu hiệu chắc chắn của 1 người khác)
    while True:
        cen = centroids()
        ks = sorted(cen, key=talk, reverse=True)
        g = {k: cluster_gender(k) for k in ks}
        small, extra = [], []
        for gg in ("male", "female"):
            same = [k for k in ks if g[k] == gg]
            if len(same) > 1:
                small += [k for k in same[1:] if talk(k) < MIN_SPEAKER]
                extra += [k for k in same[MAX_PER_GENDER:] if k not in small]
        if not small and not extra:
            break
        if small:
            # ít lời: không chắc là 1 nhân vật (câu chen, tiếng ồn — video người kể chuyện từng bị tách 2 câu ngắn
            # không giống ai thành "Nam 2") -> giọng chính cùng giới
            k = min(small, key=talk)
            tgt = next(j for j in ks if g[j] == g[k])
        else:
            k = min(extra, key=talk)
            tgt = max((j for j in ks if j != k and g[j] == g[k]), key=lambda j: float(cen[j] @ cen[k]))
        lab = [tgt if v == k else v for v in lab]
    cen = centroids()
    g = {k: cluster_gender(k) for k in cen}
    out_g = []
    for i in range(len(utts)):
        k = lab[i]
        out_g.append(genders[i] if fixed_gender or k is None else g[k])
    rank = {}
    for gg in ("male", "female"):
        for r, k in enumerate(sorted([k for k in cen if g[k] == gg], key=talk, reverse=True)):
            rank[k] = r
    # lượt không gán được: nhân vật chính cùng giới (rank 0)
    spk = [rank.get(lab[i], 0) if lab[i] is not None and (fixed_gender or g.get(lab[i]) == out_g[i]) else 0
           for i in range(len(utts))]
    if fixed_gender:
        # kênh 1 giới tính: xếp hạng lại mọi nhân vật chung 1 hàng
        order = sorted(cen, key=talk, reverse=True)[:MAX_PER_GENDER]
        rk = {k: r for r, k in enumerate(order)}
        spk = [rk.get(lab[i], 0) if lab[i] is not None else 0 for i in range(len(utts))]
    return {"genders": out_g, "speakers": spk, "n": len(cen)}


def release() -> None:
    _session.cache_clear()
