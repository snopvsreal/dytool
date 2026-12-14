"""Dự án edit — xem lại và sửa từng phần bản edit tự động (người dùng 2026-12-02: "edit tự động nhưng có tính năng xem
tool đã edit những gì giống CapCut, chỗ nào không hay thì bấm vào rồi gen lại đúng phần đó").

Edit xong (editor.edit, cfg["keep_project"]) giữ lại ở data/editproj/p<page>_<video>/:
- project.json: từng câu lồng tiếng (mốc, câu gốc, bản dịch, giọng, kết quả máy nghe lại), phụ đề, vùng che chữ, cài
  đặt xuất (lật, màu phủ, phụ đề…) — đủ để xuất lại video chính mà KHÔNG chạy lại Demucs / Whisper / OCR / dịch cả bài;
- bg.flac (nhạc nền đã tách), vocals.flac (giọng gốc: tiếng mèo, câu bỏ lồng tiếng, nghe so sánh), clips/NNN.wav.

Cửa sổ Xem lại bản edit (web/studio_routes.py, studio.html) sửa 1 câu = dịch lại / sửa chữ / đọc lại đúng câu đó (giữ
nguyên mốc bắt đầu và khoảng trống tới câu sau -> không xô lệch câu khác), trộn bản nháp (draft.m4a, vài giây) để nghe
ngay; "Xuất lại" = xuất video chính 1 lần rồi nối intro / outro như lúc edit (autoio) hoặc áp mẫu edit.
Video edit trước bản này không có dự án -> bấm Edit lại."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

VERSION = 1
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(pid: int, vid: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(f"{pid}_{vid}", threading.Lock())


def pdir(data: Path, pid: int, vid: str) -> Path:
    if not re.fullmatch(r"\d{1,30}", str(vid)):
        raise ValueError("Mã video không hợp lệ")
    return Path(data) / "editproj" / f"p{int(pid)}_{vid}"


def load(data: Path, pid: int, vid: str) -> dict | None:
    try:
        p = json.loads((pdir(data, pid, vid) / "project.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return p if isinstance(p, dict) and p.get("v") == VERSION else None


def exists(data: Path, pid: int, vid: str) -> bool:
    try:
        return (pdir(data, pid, vid) / "project.json").is_file()
    except ValueError:
        return False


def _save(d: Path, proj: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(proj, ensure_ascii=False), "utf-8")
    tmp.replace(d / "project.json")


def remove(data: Path, pid: int, vid: str) -> None:
    try:
        shutil.rmtree(pdir(data, pid, vid), ignore_errors=True)
    except ValueError:
        pass


def _plain(obj):
    """Bỏ phần không ghi JSON được (hàm gọi lại…) khỏi cấu hình."""
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items() if not callable(v)}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    if hasattr(obj, "item"):
        return obj.item()
    return str(obj)


def _flac(src: Path, dst: Path) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-c:a", "flac", str(dst)], check=True)


def capture(d: Path, src: Path, info: dict, cfg: dict, sub_cfg: dict, w: int, h: int, src_size, band, feather: int,
            boxes, enhance: bool, main_kind: str, tpl, sub_lines=None, blur_band: bool = True, clean=None,
            overlay=None) -> None:
    """Gọi cuối editor.edit: chép nhạc nền / giọng gốc / clip từng câu vào thư mục dự án + ghi project.json.
    Edit lại = dự án mới (xoá cái cũ)."""
    shutil.rmtree(d, ignore_errors=True)
    (d / "clips").mkdir(parents=True, exist_ok=True)
    lines = []
    if info.get("lines"):
        _flac(Path(info["background"]), d / "bg.flac")
        _flac(Path(info["vocals"]), d / "vocals.flac")
        for ln in info["lines"]:
            c = Path(ln["clip"])
            name = f"{int(ln['i']):03d}.wav"
            if c.is_file():
                shutil.copy2(c, d / "clips" / name)
            lines.append({**ln, "clip": f"clips/{name}", "clip0": f"clips/{name}", "vi_edit": ln["vi"],
                          "edited": False, "muted": False})
    if clean and Path(clean).is_file():
        # video đã xoá chữ bằng AI (inpaint.py): xuất lại từ bản này (không xoá chữ lại 5–10 phút)
        shutil.move(str(clean), str(d / "clean.mp4"))
        src = d / "clean.mp4"
    keep = ("hflip", "rotate_deg", "tint", "hide_hardsub", "output", "audio_norm", "text_source")
    proj = {
        "v": VERSION, "src": str(Path(src).resolve()), "made": int(time.time()), "exported_at": int(time.time()),
        "total": float(info.get("total") or _probe_dur(src)), "w": w, "h": h, "src_size": list(src_size),
        "band": list(band) if band else None, "band0": list(band) if band else None, "feather": feather,
        "blur_band": bool(blur_band and band),
        "boxes": _plain(boxes or []), "enhance": bool(enhance), "main_kind": main_kind, "tpl": _plain(tpl),
        "cfg": _plain({k: cfg[k] for k in keep if k in cfg}), "dub_cfg": _plain(cfg.get("dub") or {}),
        "sub_cfg": _plain(sub_cfg), "subs_on": bool(sub_cfg.get("enabled")),
        "mode": "dub" if lines else ("sub" if info.get("sub_only") else "none"),
        "lines": lines, "fine": _plain(info.get("fine")), "dropped": _plain(info.get("dropped") or []),
        "rate": info.get("rate"), "sub_only": [{**c, "vi_edit": c["vi"], "edited": False} for c in info.get("sub_only") or []],
        "overlay": _plain(overlay or []), "ai_clean": Path(src).name == "clean.mp4",
    }
    _save(d, proj)


def _probe_dur(p) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip() or 0)
    except ValueError:
        return 0.0


def main_video(data: Path, pid: int, vid: str, proj: dict | None = None) -> Path | None:
    """Video chính (đã edit, CHƯA intro / outro, chưa áp mẫu) — timeline phát bản này để mốc thời gian khớp câu."""
    proj = proj or load(data, pid, vid)
    if not proj:
        return None
    kind = proj.get("main_kind")
    if kind == "autoio":
        from . import autoio
        p = autoio.base_path(data, pid, vid)
    elif kind == "proj":
        p = pdir(data, pid, vid) / "main.mp4"
    else:
        p = Path(data) / "edited" / f"p{int(pid)}_{vid}.mp4"
    return p if p.is_file() else None


# ---------------- trạng thái cho giao diện ----------------

def flags(ln: dict, rate: float | None) -> list[dict]:
    """Chỗ nên xem lại của 1 câu: {"k": mã, "warn": bool, "text": lời nhắn}."""
    from .dub import RECHECK_BELOW
    out = []
    if ln.get("muted"):
        out.append({"k": "muted", "warn": False, "text": "Đã bỏ lồng tiếng câu này — giữ giọng gốc"})
        return out
    sc = ln.get("score")
    if sc is not None and sc < RECHECK_BELOW:
        out.append({"k": "heard", "warn": True,
                    "text": f"Máy nghe lại không khớp chữ ({sc:.0%}) — có thể đọc sai, nuốt hoặc cụt chữ"})
    if rate and ln.get("rate") and float(ln["rate"]) > float(rate) * 1.18:
        out.append({"k": "fast", "warn": True, "text": f"Đọc nhanh ({float(ln['rate']):.1f} âm tiết / giây)"})
    if not ln.get("edited") and ln.get("vi0") and ln.get("vi") and ln["vi0"].strip() != ln["vi"].strip():
        out.append({"k": "short", "warn": False, "text": "AI đã rút gọn câu cho vừa thời gian"})
    if ln.get("rereads"):
        out.append({"k": "reread", "warn": False, "text": "Đã tự đọc lại 1 lần vì lần đầu đọc chưa khớp"})
    return out


def state(data: Path, pid: int, vid: str, proj: dict | None = None) -> dict | None:
    """Dữ liệu cho cửa sổ Xem lại bản edit (JSON)."""
    proj = proj or load(data, pid, vid)
    if not proj:
        return None
    d = pdir(data, pid, vid)
    base = f"/videos/{pid}/{vid}/studio/f/"
    main = main_video(data, pid, vid, proj)
    mv = int(main.stat().st_mtime) if main else 0
    lines = []
    for ln in proj.get("lines", []):
        fl = flags(ln, proj.get("rate"))
        clip = d / ln["clip"]
        lines.append({"i": ln["i"], "start": ln["start"], "d": ln["d"], "end": round(ln["start"] + ln["d"], 3),
                      "window": ln.get("window"), "src": ln.get("src"), "zh": ln.get("zh", ""), "asr": ln.get("asr", ""),
                      "vi": ln.get("vi", ""), "gender": ln.get("gender"), "vkey": ln.get("vkey") or ln.get("gender"),
                      "heard": ln.get("heard", ""),
                      "score": ln.get("score"), "rate": ln.get("rate"), "muted": bool(ln.get("muted")),
                      "edited": bool(ln.get("edited")), "flags": fl, "warn": any(f["warn"] for f in fl),
                      "clip": base + ln["clip"] + (f"?v={int(clip.stat().st_mtime)}" if clip.is_file() else "")})
    if proj.get("mode") == "dub":
        subs = [{"start": c["start"], "end": c["end"], "text": c["text"], "line": ln["i"]}
                for ln in proj["lines"] for c in ln.get("subs", [])]
    else:
        subs = [{"start": c["start"], "end": c["end"], "text": c.get("vi", ""), "line": k, "zh": c.get("zh", ""),
                 "edited": bool(c.get("edited"))} for k, c in enumerate(proj.get("sub_only", []))]
    draft = d / "draft.m4a"
    dirty = sum(1 for ln in proj.get("lines", []) if ln.get("edited") or ln.get("muted_changed")) + \
        sum(1 for c in proj.get("sub_only", []) if c.get("edited")) + (1 if proj.get("look_dirty") else 0)
    return {"mode": proj.get("mode"), "total": proj.get("total"), "w": proj["w"], "h": proj["h"],
            "band": proj.get("band"), "band0": proj.get("band0"), "boxes": proj.get("boxes", []),
            "blur_band": proj.get("blur_band", True),
            "enhance": proj.get("enhance"), "lines": lines, "subs": subs, "dropped": proj.get("dropped", []),
            "main": (base + f"main.mp4?v={mv}") if main else "", "has_vocals": (d / "vocals.flac").is_file(),
            "vocals": base + "vocals.flac" if (d / "vocals.flac").is_file() else "",
            "draft": (base + f"draft.m4a?v={int(draft.stat().st_mtime)}") if draft.is_file() and dirty else "",
            "strip": base + f"strip.jpg?v={mv}", "wave": base + f"wave.png?v={mv}",
            "dirty": dirty, "exported_at": proj.get("exported_at"), "subs_on": proj.get("subs_on", True),
            "warn_n": sum(1 for x in lines if x["warn"])}


def media(data: Path, pid: int, vid: str, name: str) -> Path | None:
    """File được phép phục vụ cho cửa sổ (không phục vụ tuỳ ý trong data/)."""
    d = pdir(data, pid, vid)
    if name == "main.mp4":
        return main_video(data, pid, vid)
    if name in ("draft.m4a", "bg.flac", "vocals.flac"):
        p = d / name
        return p if p.is_file() else None
    if name in ("strip.jpg", "wave.png"):
        return _preview_image(data, pid, vid, name)
    if name in ("intro.mp4", "outro.mp4"):          # đoạn intro / outro tự động (autoio, kiểu nối đoạn)
        from . import autoio
        p = autoio.io_dir(data, pid, vid) / name
        return p if p.is_file() else None
    if re.fullmatch(r"clips/\d{3}(?:_v\d{1,4})?\.wav", name):
        p = d / name
        return p if p.is_file() else None
    return None


def _preview_image(data: Path, pid: int, vid: str, name: str) -> Path | None:
    """Dải ảnh khung hình (strip.jpg) / dạng sóng tiếng (wave.png) của video chính cho dòng thời gian — tạo lần đầu cần,
    tạo lại khi video chính mới hơn."""
    main = main_video(data, pid, vid)
    if not main:
        return None
    d = pdir(data, pid, vid)
    out = d / name
    if out.is_file() and out.stat().st_mtime >= main.stat().st_mtime:
        return out
    with _lock(pid, vid):
        tmp = d / ("tmp_" + name)
        dur = max(1.0, _probe_dur(main))
        if name == "strip.jpg":
            n = int(min(40, max(8, dur / 1.2)))
            vf = f"fps={n / dur:.5f},scale=-2:72,tile={n}x1"
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(main), "-vf", vf, "-frames:v", "1", "-q:v", "5",
                   str(tmp)]
        else:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(main), "-filter_complex",
                   "aformat=channel_layouts=mono,showwavespic=s=2000x64:colors=#3fb8a8", "-frames:v", "1", str(tmp)]
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0 or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(out)
    return out


# ---------------- sửa ----------------

def _find(proj: dict, i: int) -> dict:
    for ln in proj.get("lines", []):
        if int(ln["i"]) == int(i):
            return ln
    raise ValueError("Không thấy câu này trong bản edit")


def _abs_lines(d: Path, proj: dict) -> list[dict]:
    return [{**ln, "clip": str(d / ln["clip"])} for ln in proj.get("lines", [])]


def build_draft(data: Path, pid: int, vid: str, proj: dict | None = None) -> Path | None:
    """Trộn lại tiếng (nhạc nền + giọng Việt đã sửa) thành draft.m4a để nghe ngay trong timeline, chưa xuất video."""
    from .dub import mix_dub
    d = pdir(data, pid, vid)
    proj = proj or load(data, pid, vid)
    if not proj or proj.get("mode") != "dub":
        return None
    tmp = d / "draft.tmp.m4a"
    mix_dub(_abs_lines(d, proj), d / "bg.flac", d / "vocals.flac", proj.get("fine"), float(proj["total"]),
            proj.get("dub_cfg") or {}, tmp)
    tmp.replace(d / "draft.m4a")
    return d / "draft.m4a"


def set_muted(data: Path, pid: int, vid: str, i: int, on: bool) -> None:
    with _lock(pid, vid):
        proj = load(data, pid, vid)
        if not proj:
            raise ValueError("Video này chưa có dự án edit")
        ln = _find(proj, i)
        ln["muted"] = bool(on)
        ln["muted_changed"] = bool(on) != bool(ln.get("muted0", False))
        _save(pdir(data, pid, vid), proj)
        build_draft(data, pid, vid, proj)


def set_sub_text(data: Path, pid: int, vid: str, k: int, text: str) -> None:
    """Video chỉ có phụ đề (không lồng tiếng): sửa chữ 1 câu phụ đề."""
    with _lock(pid, vid):
        proj = load(data, pid, vid)
        if not proj or not (0 <= k < len(proj.get("sub_only", []))):
            raise ValueError("Không thấy câu phụ đề này")
        c = proj["sub_only"][k]
        text = " ".join(str(text or "").split())[:300]
        c["vi"] = text
        c["edited"] = text != c.get("vi_edit")
        _save(pdir(data, pid, vid), proj)


def set_look(data: Path, pid: int, vid: str, band=None, box: int | None = None, box_off: bool | None = None) -> None:
    """Dải che phụ đề Trung (kéo trên / dưới) và bật / tắt từng vùng che chữ khác."""
    with _lock(pid, vid):
        proj = load(data, pid, vid)
        if not proj:
            raise ValueError("Video này chưa có dự án edit")
        if band is not None:
            a, b = float(band[0]), float(band[1])
            if not (0 <= a < b <= 1 and b - a >= 0.02):
                raise ValueError("Dải che không hợp lệ")
            proj["band"] = [round(a, 4), round(b, 4)]
        if box is not None and 0 <= box < len(proj.get("boxes", [])):
            proj["boxes"][box]["off"] = bool(box_off)
        proj["look_dirty"] = True
        _save(pdir(data, pid, vid), proj)


def redo_line(data: Path, pid: int, vid: str, i: int, ecfg: dict, text: str | None = None, hint: str | None = None,
              gender: str | None = None, new_seed: bool = False) -> str:
    """Làm lại 1 câu lồng tiếng (chạy trong worker.side_job — giữ khoá GPU): dịch lại theo gợi ý (`hint`) hoặc dùng
    chữ người dùng sửa (`text`), đổi giọng nam / nữ, đọc bằng giọng khác (`new_seed`) -> đọc lại, máy nghe lại chấm
    câu, trộn bản nháp. Trả lời nhắn ngắn."""
    import random
    from . import autoio, phrasing, progress
    from .dub import VOICE_LABELS, VoiceStudio, key_gender, pace, read_checked
    from .subtitles import retranslate_line
    d = pdir(data, pid, vid)
    with _lock(pid, vid):
        proj = load(data, pid, vid)
    if not proj or proj.get("mode") != "dub":
        raise ValueError("Video này chưa có dự án lồng tiếng")
    ln = _find(proj, i)
    dub_cfg = {**(proj.get("dub_cfg") or {}), **{k: v for k, v in (ecfg.get("dub") or {}).items()
                                                  if k in ("voices", "pace", "voice_seed", "model", "language")}}
    sub_cfg = {**(proj.get("sub_cfg") or {}), **{k: v for k, v in (ecfg.get("subtitles") or {}).items()
                                                  if k in ("tone", "glossary", "translator")}}
    window = float(ln.get("window") or ln["d"])
    new_text = (text or "").strip() or ln["vi"]
    note = []
    if hint:
        progress.step("Dịch lại câu (AI)")
        p = pace(dub_cfg)
        k = [x for x in proj["lines"]]
        pos = next(n for n, x in enumerate(k) if x is ln)
        new_text = retranslate_line(ln.get("zh", ""), ln.get("asr", ""), ln["vi"],
                                    phrasing.max_syllables(window * p["boost"], p["rate"]), sub_cfg, hint,
                                    before=[(x.get("zh", ""), x["vi"]) for x in k[max(0, pos - 2):pos]],
                                    after=[(x.get("zh", ""), x["vi"]) for x in k[pos + 1:pos + 3]])
        note.append("đã dịch lại")
    progress.check()
    progress.step("Bật máy chủ giọng nói")
    if not autoio._ensure_server(dub_cfg):
        raise RuntimeError("Máy chủ giọng nói chưa bật được — xem trang Giọng nói")
    vs = VoiceStudio(dub_cfg)
    voice = ln.get("voice")
    # gender = khoá giọng (dub.VOICE_LABELS): male / male2 / male3 / female… — mỗi nhân vật 1 giọng
    cur = ln.get("vkey") or ln.get("gender") or "male"
    key = gender if gender in VOICE_LABELS else cur
    g = key_gender(key)
    if key != cur or not voice:
        voice = vs.ensure_voice(d, vs.voice_spec(key))
        note.append("đổi giọng " + VOICE_LABELS[key].lower())
    seed = random.randint(1, 99999) if new_seed else ln.get("seed")
    ver = int(ln.get("ver") or 0) + 1
    clip = d / "clips" / f"{int(i):03d}_v{ver}.wav"
    progress.step(f"Đọc lại câu: {new_text[:50]}")
    r = read_checked(vs, new_text, window, clip, dub_cfg, sub_cfg, voice, float(ln["start"]), seed=seed)
    progress.check()
    total = float(proj["total"])
    with _lock(pid, vid):
        proj = load(data, pid, vid)
        ln = _find(proj, i)
        old = ln.get("clip")
        ln.update(vi=r["text"], d=round(min(r["d"], total - float(ln["start"])), 3), clip=f"clips/{clip.name}",
                  subs=r["subs"], heard=r.get("heard", ""), score=r.get("score"), seed=r.get("seed"),
                  rereads=r.get("rereads", 0), gender=g, vkey=key, voice=voice, edited=True, ver=ver,
                  rate=round(phrasing.syl(r["text"]) / max(r["d"], 0.1), 2))
        if old and old != ln.get("clip0") and old != ln["clip"]:
            (d / old).unlink(missing_ok=True)
        _save(d, proj)
        progress.step("Trộn bản nghe thử")
        build_draft(data, pid, vid, proj)
    sc = r.get("score")
    note.append("đã đọc lại" + (f" · máy nghe khớp {sc:.0%}" if sc is not None else ""))
    return ", ".join(note)


def rerender(data: Path, page, vid: str, s: dict, ecfg: dict, still_ok=None) -> str:
    """Xuất lại video sau khi sửa (chạy trong worker.side_job): trộn tiếng, ghi phụ đề, xuất video chính 1 lần, rồi nối
    intro / outro (autoio) hoặc áp mẫu edit như lúc edit. Thay file chỉ khi video vẫn chưa gửi lên nền tảng."""
    from . import autoio, editor, progress, subtitles
    from .dub import mix_dub
    from . import edit_link
    pid = int(page["id"])
    edit_link.guard(data, pid, vid)
    d = pdir(data, pid, vid)
    with _lock(pid, vid):
        proj = load(data, pid, vid)
    if not proj:
        raise RuntimeError("Video này chưa có dự án edit — bấm Edit lại")
    import copy
    snap = copy.deepcopy(proj)      # bản dùng để dựng: chỉ xoá cờ "đã sửa" của những gì còn đúng như bản này
    src = Path(proj["src"])
    if not src.is_file():
        raise RuntimeError("Không còn video gốc trên máy (đã dọn sau khi đăng) — không xuất lại được")
    work = Path(data) / "work" / f"studio_{pid}_{vid}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        cfg = dict(proj.get("cfg") or {})
        st = autoio.io_state(data, pid, vid) if proj.get("main_kind") == "autoio" else None
        if st:
            # đoạn intro / outro nối không mã hoá lại: video chính phải cùng thông số mã hoá lúc edit (io.json) — video
            # edit trước khi đổi mặc định (editor.CRF / PRESET) vẫn xuất lại bằng thông số cũ
            cfg["output"] = {**(cfg.get("output") or {}), "crf": int(st.get("crf", 20)),
                             "preset": st.get("preset") or "medium"}
        sub_cfg = dict(proj.get("sub_cfg") or {})
        w, h = int(proj["w"]), int(proj["h"])
        band = tuple(proj["band"]) if proj.get("band") else None
        if band:
            sub_cfg["band"] = list(band)
            sub_cfg["margin_v_pct"] = max(0.02, 1 - band[1] + 0.005)
        # kiểu "xoá chữ" (editor.text_regions): band chỉ để đặt phụ đề Việt, không làm mờ cả dải
        blur = band if proj.get("blur_band", True) else None
        feather = round(subtitles.feather_px(band, w, h, sub_cfg)) if blur else 0
        track = None
        if proj.get("mode") == "dub":
            progress.step("Trộn giọng Việt với nhạc nền")
            track = work / "dub.m4a"
            mix_dub(_abs_lines(d, proj), d / "bg.flac", d / "vocals.flac", proj.get("fine"), float(proj["total"]),
                    proj.get("dub_cfg") or {}, track)
            segs = [c for ln in proj["lines"] for c in ln.get("subs", [])]
            texts = [c["text"] for c in segs]
        else:
            segs = proj.get("sub_only", [])
            texts = [c.get("vi", "") for c in segs]
        ass = None
        if proj.get("subs_on", True) and segs:
            ass = subtitles.write_ass(segs, texts, work / "studio.ass", w, h, sub_cfg).name
            subtitles.ensure_fonts(work)
        over = None
        if proj.get("overlay"):
            from . import screentext
            p = screentext.write_ass(proj["overlay"], work / "studio_text.ass", w, h, bool(cfg.get("hflip")))
            over = p.name if p else None
            subtitles.ensure_fonts(work)
        progress.check()
        main_tmp = work / "main.mp4"
        editor.export(src, main_tmp, work, cfg, w, h, tuple(proj["src_size"]), blur, feather, ass, track,
                      boxes=proj.get("boxes"), enhance=bool(proj.get("enhance")), overlay_ass=over)
        progress.check()
        if still_ok and not still_ok():
            raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
        kind = proj.get("main_kind")
        edited = Path(data) / "edited" / f"p{pid}_{vid}.mp4"
        if kind == "autoio":
            base = autoio.base_path(data, pid, vid)
            base.parent.mkdir(parents=True, exist_ok=True)
            main_tmp.replace(base)
            msg = autoio.rerender(data, page, vid, s, ecfg.get("dub"), still_ok=still_ok)
        elif kind == "proj":
            from . import vtemplate
            progress.step("Áp mẫu edit (FFmpeg)")
            tmp = edited.with_name(edited.stem + ".studio.mp4")
            try:
                vtemplate.apply(main_tmp, tmp, work, proj.get("tpl") or vtemplate.default_template(), data,
                                crf=editor.enc(cfg)[0], preset=editor.enc(cfg)[1])
                if still_ok and not still_ok():
                    raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
                tmp.replace(edited)
            finally:
                tmp.unlink(missing_ok=True)
            main_tmp.replace(d / "main.mp4")
            msg = "Đã xuất lại"
        else:
            main_tmp.replace(edited)
            msg = "Đã xuất lại"
        if kind != "autoio":        # autoio.rerender tự áp lại timeline
            from . import nle
            extra = nle.after_pipeline(data, pid, vid, still_ok)
            msg += f" — {extra}" if extra else ""
        with _lock(pid, vid):
            proj = load(data, pid, vid) or proj
            # sửa thêm TRONG LÚC đang xuất (không có trong video vừa dựng) -> giữ cờ để còn báo "chưa xuất"
            same = lambda a, b: json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
            old_lines, old_subs = snap.get("lines", []), snap.get("sub_only", [])
            for i, ln in enumerate(proj.get("lines", [])):
                if i < len(old_lines) and same(ln, old_lines[i]):
                    ln["edited"] = False
                    ln["muted0"] = bool(ln.get("muted"))
                    ln["muted_changed"] = False
            for i, c in enumerate(proj.get("sub_only", [])):
                if i < len(old_subs) and same(c, old_subs[i]):
                    c["edited"] = False
                    c["vi_edit"] = c.get("vi", "")
            rest = lambda p: {k: v for k, v in p.items()
                              if k not in ("lines", "sub_only", "look_dirty", "exported_at")}
            if same(rest(proj), rest(snap)):
                proj["look_dirty"] = False
            proj["exported_at"] = int(time.time())
            _save(d, proj)
            (d / "draft.m4a").unlink(missing_ok=True)
        return msg
    except subprocess.CalledProcessError as e:
        # lời FFmpeg đầy đủ đã in ra nhật ký app (data/app.log); hộp thông báo chỉ cần câu ngắn
        raise RuntimeError(f"FFmpeg lỗi khi xuất lại video (mã {e.returncode}) — chi tiết ở data/app.log") from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
