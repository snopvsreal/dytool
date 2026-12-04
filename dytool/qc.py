"""Tự kiểm tra bản edit cuối trước khi vào Chờ duyệt (người dùng 2026-12-04: "video chất lượng cao hơn về mọi mặt" —
duyệt nhanh video ổn, chỉ xem kỹ video bị gắn cờ).

`check` đọc FILE CUỐI (đã có intro / outro) và trả {"mtime", "size", "at", "items": [{k, level, text, t?}]}:
- hình / tiếng: không có tiếng, độ dài luồng hình và tiếng lệch nhau (lệch tiếng);
- 1 lượt FFmpeg (thu nhỏ hình cho nhanh): khung đen, hình đứng yên lâu (ngoài intro / outro), đoạn câm, độ to
  (EBU R128: tích hợp + đỉnh thật — quá nhỏ / quá to / sát 0 dBFS dễ rè sau khi nền tảng nén lại);
- chữ Trung còn sót (OCR ~1 khung / giây; kênh lật hình thì lật lại trước khi đọc — OCR không đọc chữ ngược);
- câu lồng tiếng máy nghe lại không khớp / đọc quá nhanh (editproj.flags — cùng cờ cửa sổ Xem lại bản edit).
Kết quả lưu cột videos.qc (JSON). Bản edit đổi sau đó (xuất lại, dựng lại intro / outro) -> mtime khác = cũ, hộp xem
hiện nút Kiểm tra lại. Không chặn gì: chỉ là cờ cho người duyệt."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

import numpy as np

from . import progress

LOUD_LOW, LOUD_HIGH, PEAK_MAX = -19.0, -10.0, -0.3      # LUFS / dBTP — Reels / TikTok nhắm ~ -14 LUFS
SILENCE_DB, SILENCE_MIN = -45, 2.5                     # câm hẳn (không cả nhạc nền) ≥ 2,5 s
FREEZE_MIN = 3.0                                       # hình đứng yên ≥ 3 s ngoài intro / outro
BLACK_MIN = 0.4
OCR_STEP, OCR_MAX = 1.0, 90                            # 1 khung / giây, tối đa 90 khung


def _probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height:"
                        "format=duration", "-of", "json", str(path)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    try:
        j = json.loads(r.stdout or "{}")
    except ValueError:
        j = {}
    out = {"dur": float((j.get("format") or {}).get("duration") or 0), "v": None, "a": None, "w": 0, "h": 0}
    for st in j.get("streams") or []:
        kind = st.get("codec_type")
        if kind in ("video", "audio") and out[kind[0]] is None:
            try:
                out[kind[0]] = float(st.get("duration") or out["dur"])
            except ValueError:
                out[kind[0]] = out["dur"]
            if kind == "video":
                out["w"], out["h"] = int(st.get("width") or 0), int(st.get("height") or 0)
    return out


def _fmt(t: float) -> str:
    t = max(0, int(round(t)))
    return f"{t // 60}:{t % 60:02d}"


def _scan(path: Path, has_audio: bool) -> dict:
    """1 lượt FFmpeg: blackdetect + freezedetect trên hình thu nhỏ, ebur128 + silencedetect trên tiếng."""
    vf = f"scale=240:-2,blackdetect=d={BLACK_MIN}:pix_th=0.10,freezedetect=n=0.003:d={FREEZE_MIN}"
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf", vf]
    if has_audio:
        cmd += ["-af", f"ebur128=peak=true,silencedetect=n={SILENCE_DB}dB:d={SILENCE_MIN}"]
    cmd += ["-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = r.stderr or ""
    num = r"(-?[\d.]+)"
    res = {"black": [(float(a), float(b)) for a, b in re.findall(rf"black_start:{num} black_end:{num}", log)],
           "freeze": [], "silence": [], "I": None, "peak": None}
    starts = [float(x) for x in re.findall(rf"freeze_start: {num}", log)]
    ends = [float(x) for x in re.findall(rf"freeze_end: {num}", log)]
    res["freeze"] = [(s, ends[i] if i < len(ends) else None) for i, s in enumerate(starts)]
    starts = [float(x) for x in re.findall(rf"silence_start: {num}", log)]
    ends = [float(x) for x in re.findall(rf"silence_end: {num}", log)]
    res["silence"] = [(s, ends[i] if i < len(ends) else None) for i, s in enumerate(starts)]
    summary = log[log.rfind("Summary:"):] if "Summary:" in log else ""
    m = re.search(rf"I:\s+{num} LUFS", summary)
    res["I"] = float(m.group(1)) if m else None
    m = re.search(rf"Peak:\s+{num} dBFS", summary)
    res["peak"] = float(m.group(1)) if m else None
    return res


def _chinese_left(path: Path, dur: float, w: int, h: int, hflip: bool, band, only_band: bool,
                  skip_end: float) -> list[tuple[float, str]]:
    """Khung (giây, chữ) còn chữ Trung đọc được. only_band: kênh không bật xoá chữ ngoài phụ đề -> chỉ tính chữ trong
    dải phụ đề cũ."""
    from .hardsub import CJK, _ocr
    end = max(0.0, dur - skip_end)
    if end < 0.5 or not w or not h:
        return []
    n = max(1, min(OCR_MAX, int(end / OCR_STEP)))
    rate = n / end
    k = min(1.0, 540 / min(w, h))
    sw, sh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    vf = f"fps={rate:.5f},scale={sw}:{sh}" + (",hflip" if hflip else "")
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-t", f"{end:.2f}", "-vf", vf,
                          "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    m = len(raw) // (sw * sh * 3)
    frames = np.frombuffer(raw[: m * sw * sh * 3], np.uint8).reshape(m, sh, sw, 3)
    hits: list[tuple[float, str]] = []
    last, last_hit = None, None
    for i, img in enumerate(frames):
        if i % 10 == 0:
            progress.detail(f"tìm chữ Trung còn sót: khung {i + 1}/{m}")
            progress.check()
        t = (i + 0.5) / rate
        small = img[::8, ::8].astype(np.int16)
        if last is not None and np.abs(small - last).mean() < 3:
            hit = last_hit                         # cảnh đứng yên: kết quả như khung trước
        else:
            last, hit = small, None
            r = _ocr()(img)
            if r.boxes is not None:
                for box, txt, score in zip(r.boxes, r.txts, r.scores):
                    nz = len(CJK.findall(txt))
                    if nz < 2 or score < 0.75:
                        continue
                    cy = float(box[:, 1].mean()) / sh
                    if only_band and not (band and band[0] - 0.06 <= cy <= band[1] + 0.06):
                        continue
                    hit = "".join(CJK.findall(txt))[:12]
                    break
            last_hit = hit
        if hit:
            hits.append((t, hit))
    return hits


def _spans(points: list[float], gap: float = 1.6) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for t in sorted(points):
        if out and t - out[-1][1] <= gap:
            out[-1][1] = t
        else:
            out.append([t, t])
    return [(a, b) for a, b in out]


def check(final: Path, *, hflip: bool = False, band=None, hide_hardsub: bool = True, hide_text: bool = True,
          intro: float = 0.0, outro: float = 0.0, proj: dict | None = None) -> dict:
    """intro / outro: độ dài đoạn intro / outro tự động trong file (giây) — không xét hình đứng yên ở đó (outro là ảnh
    tĩnh). proj: dự án edit (editproj.load) để lấy cờ từng câu lồng tiếng."""
    final = Path(final)
    st = final.stat()
    items: list[dict] = []

    def add(k, level, text, t=None):
        items.append({"k": k, "level": level, "text": text, **({"t": round(float(t), 2)} if t is not None else {})})

    progress.step("Tự kiểm tra bản cuối: hình, tiếng, độ to")
    info = _probe(final)
    dur = info["dur"]
    if info["a"] is None:
        add("noaudio", "warn", "Video không có tiếng")
    elif info["v"] is not None and abs(info["v"] - info["a"]) > 0.35:
        add("sync", "warn", f"Hình và tiếng dài lệch nhau {abs(info['v'] - info['a']):.1f} s — có thể lệch tiếng ở cuối")
    progress.check()
    sc = _scan(final, info["a"] is not None)
    main0, main1 = intro, max(intro, dur - outro)
    for a, b in sc["black"]:
        if b - a >= BLACK_MIN and not (a >= main1 - 0.1 and outro):        # outro hiện dần từ đen
            add("black", "warn", f"Khung đen {b - a:.1f} s", a)
    for a, b in sc["freeze"]:
        b = dur if b is None else b
        lo, hi = max(a, main0), min(b, main1)
        if hi - lo >= FREEZE_MIN:
            add("freeze", "info", f"Hình đứng yên {hi - lo:.0f} s", lo)
    silent = [(a, dur if b is None else b) for a, b in sc["silence"]]
    mute_all = dur > 0 and sum(b - a for a, b in silent) >= 0.9 * dur
    if mute_all:
        add("silence", "warn", "Video gần như không có tiếng")
    for a, b in ([] if mute_all else silent):
        if b - a >= SILENCE_MIN:
            add("silence", "warn", f"Câm hẳn {b - a:.1f} s (không cả nhạc nền)", a)
    if sc["I"] is not None and not mute_all:
        if sc["I"] < LOUD_LOW:
            add("quiet", "warn", f"Tiếng nhỏ ({sc['I']:.0f} LUFS, nên khoảng -14)")
        elif sc["I"] > LOUD_HIGH:
            add("loud", "warn", f"Tiếng to quá ({sc['I']:.0f} LUFS, nên khoảng -14)")
    if sc["peak"] is not None and sc["peak"] > PEAK_MAX:
        add("peak", "warn", f"Âm thanh chạm đỉnh ({sc['peak']:+.1f} dBFS) — dễ rè sau khi nền tảng nén lại")
    if hide_hardsub:
        progress.step("Tự kiểm tra bản cuối: chữ Trung còn sót")
        hits = _chinese_left(final, dur, info["w"], info["h"], hflip, band, not hide_text, outro)
        spans = _spans([t for t, _ in hits])
        for a, b in spans[:4]:
            txt = next(x for t, x in hits if a <= t <= b)
            add("zh", "warn", f"Còn chữ Trung «{txt}»" + (f" ({b - a + 1:.0f} s)" if b > a else ""), a)
        if len(spans) > 4:
            add("zh", "warn", f"… và {len(spans) - 4} chỗ khác còn chữ Trung")
    if proj and proj.get("lines"):
        from .editproj import flags
        bad = [ln for ln in proj["lines"] if any(f["warn"] for f in flags(ln, proj.get("rate")))]
        if bad:
            first = min(float(ln["start"]) for ln in bad) + intro
            add("dub", "warn", f"{len(bad)} câu lồng tiếng nên nghe lại (máy nghe lại không khớp chữ / đọc nhanh)",
                first)
    return {"mtime": int(st.st_mtime), "size": st.st_size, "at": int(time.time()), "items": items}


def summary(qc: dict | None) -> dict:
    """{"warn": số cờ cần xem, "info": số ghi chú} cho nhãn ở danh sách / hộp xem."""
    items = (qc or {}).get("items") or []
    return {"warn": sum(1 for x in items if x.get("level") == "warn"),
            "info": sum(1 for x in items if x.get("level") != "warn")}


def parse(raw) -> dict | None:
    if not raw:
        return None
    try:
        q = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return q if isinstance(q, dict) else None


def fresh(qc: dict | None, final: Path) -> bool:
    """Kết quả còn đúng với file hiện tại (chưa xuất lại / dựng lại intro / outro)."""
    try:
        st = Path(final).stat()
    except OSError:
        return False
    return bool(qc) and qc.get("mtime") == int(st.st_mtime) and qc.get("size") == st.st_size
