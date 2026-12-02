"""Intro / outro tự động cho mẫu edit (người dùng 2026-12-01: "có cách nào để tự làm outro với intro không").

- **Intro "hook"** (cài đặt kênh `auto_intro`): 1–3 s đầu = chính khoảnh khắc đáng xem nhất của video (khung cover đã
  chọn — cover.py, AI chọn khung hợp caption) + tiêu đề cover chữ to, rồi mới vào video từ đầu. Không làm intro kiểu
  logo: video ngắn mở đầu bằng logo thì người xem lướt qua.
- **Outro** (`auto_outro`): khung cuối của video làm mờ + ảnh kênh tròn + tên kênh + câu kêu gọi theo dõi
  (`outro_cta`, `{kenh}` = tên kênh), giọng kênh đọc câu đó (`outro_voice`, chỉ khi máy chủ giọng nói đang chạy —
  không bật máy chủ chỉ vì outro).
- Mẫu edit của kênh đã có intro / outro (video người dùng làm sẵn) thì dùng cái đó, bỏ cái tự động.

`plan()` (worker, trước khi edit) -> dict `auto_io` trong cấu hình edit -> `vtemplate.build(auto=…)` dựng trong cùng
1 lần render với mẫu edit. Lớp chữ / ảnh kênh vẽ bằng Pillow thành PNG trong suốt đúng cỡ khung (`title_layer`,
`outro_layer`) — cùng font, kiểu chữ với cover."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

from .cover import FONT, clean_lines, plain_lines

FONT_BOLD = FONT.with_name("BeVietnamPro-Bold.ttf")
CTA_DEFAULT = "Theo dõi {kenh} để xem thêm nhé"
ACCENT = (254, 44, 85)


def _cta(s: dict, name: str) -> str:
    return (str(s.get("outro_cta") or CTA_DEFAULT).replace("{kenh}", name).strip())[:120]


def plan(data: Path, page, s: dict, vid: str, dub_cfg: dict | None = None, log=None) -> dict:
    """Cấu hình intro / outro tự động cho 1 video (rỗng = không có). Lỗi phần nào thì bỏ phần đó, ghi `log`."""
    from . import cover
    log = log or (lambda msg: None)
    out: dict = {}
    if s.get("auto_intro"):
        st = cover.state(data, page["id"], vid)
        if st and st.get("cands"):
            k = min(int(st.get("pick") or 0), len(st["cands"]) - 1)
            title = "" if st.get("style") == "plain" else clean_lines(st.get("title") or "")
            out["intro"] = {"t": max(0.0, float(st["cands"][k]["t"]) - 0.4),
                            "dur": max(1.0, min(3.0, float(s.get("auto_intro_dur") or 1.6))), "title": title}
        else:
            log("chưa có khung cover để làm intro")
    if s.get("auto_outro"):
        name = str(page["name"] or "").strip()
        cta = _cta(s, name)
        av = data / "avatars" / f"p{int(page['id'])}.png"
        # giọng đọc lời mời KHÔNG đọc ở đây (trước khi edit máy chủ giọng nói thường còn tắt -> outro câm, 2026-12-01):
        # add_voice() gọi sau bước lồng tiếng (editor.edit -> cfg["auto_io_finish"]) / lúc dựng lại
        out["outro"] = {"name": name, "cta": cta, "avatar": str(av) if av.is_file() else "",
                        "dur": max(1.5, min(6.0, float(s.get("auto_outro_dur") or 3.0))), "voice": "",
                        "want_voice": bool(s.get("outro_voice", True)), "base_dur": 0}
    return out


def add_voice(data: Path, page, s: dict, auto: dict, dub_cfg: dict | None, log=None) -> str:
    """Giọng kênh đọc lời mời outro (sửa `auto` tại chỗ). Máy chủ giọng nói tắt thì tự bật + chờ nạp model.
    Trả lời nhắn khi không đọc được ("" = được / không cần)."""
    from . import progress
    o = (auto or {}).get("outro")
    if not o or not o.get("want_voice", True) or not dub_cfg:
        return ""
    if o.get("voice") and Path(o["voice"]).is_file():
        o["dur"] = max(float(o.get("dur") or 3.0), _len(Path(o["voice"])) + 0.7)
        return ""
    try:
        progress.step("Đọc lời mời outro")
        w = _voice(data, page, s, ", ".join(o["cta"].split("\n")), dub_cfg, start=True)
    except progress.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001 — outro không giọng vẫn dùng được
        msg = f"outro chưa đọc được giọng: {e}"
        (log or (lambda m: None))(msg)
        return msg
    if not w:
        return "máy chủ giọng nói không bật được — outro không có giọng đọc"
    o["voice"] = str(w)
    o["dur"] = max(float(o.get("dur") or 3.0), _len(w) + 0.7)
    return ""


def _len(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip() or 0)
    except ValueError:
        return 0.0


def _ensure_server(dub_cfg: dict, timeout: float = 300) -> bool:
    """Bật máy chủ giọng nói (nếu tắt) và chờ model nạp xong. Dừng được (progress.check)."""
    import httpx
    from . import progress, services
    cfg = {"edit": {"dub": dub_cfg}}
    end = time.time() + timeout
    said = False
    while time.time() < end:
        progress.check()
        r = services.start_voicestudio(cfg)
        if r == "remote":
            r = services.vs_state(cfg)
        if r in ("missing", "crashed"):
            return False
        if r == "ok":
            try:
                if httpx.get(services.vs_api(cfg) + "/model/status", timeout=5).json().get("loaded"):
                    return True
            except (httpx.HTTPError, ValueError):
                pass
        if not said:
            progress.step("Bật máy chủ giọng nói (nạp model ~40 s)")
            said = True
        time.sleep(1)
    return False


def _voice(data: Path, page, s: dict, text: str, dub_cfg: dict, start: bool = False) -> Path | None:
    """Giọng kênh đọc câu outro — nhớ file theo (câu, giọng), mỗi kênh đọc 1 lần. Máy chủ giọng nói chưa chạy: start
    = bật lên và chờ, không thì None."""
    from . import services
    from .dub import VoiceStudio
    if services.vs_state({"edit": {"dub": dub_cfg}}) != "ok" or start:
        if not start or not _ensure_server(dub_cfg):
            return None
    vs = VoiceStudio(dub_cfg)
    spec = vs.voice_spec("female" if s.get("gender") == "female" else "male")
    key = hashlib.md5(f"{text}|{spec.get('name')}|{spec.get('instruct', '')}".encode()).hexdigest()[:12]
    d = data / "outro"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"p{int(page['id'])}_{key}.wav"
    if out.is_file() and out.stat().st_size > 1000:
        return out
    for old in d.glob(f"p{int(page['id'])}_*.wav"):
        old.unlink(missing_ok=True)
    name = vs.ensure_voice(d, spec)
    tmp = d / f"p{int(page['id'])}_{key}.tmp.wav"
    vs.speak(text, tmp, voice=name)
    tmp.replace(out)
    return out


# ---------------- sửa chữ intro / outro từng video (hộp duyệt) ----------------
# Edit có intro / outro tự động -> giữ bản edit CHƯA intro / outro (`base.mp4`) + cách dựng (`io.json`: auto, tpl, crf,
# preset, chữ người dùng sửa) ở data/autoio/p<page>_<video>/. Sửa chữ = dựng lại đúng bước mẫu edit từ base.mp4 (vài
# chục giây), không edit / lồng tiếng lại. Chữ intro chưa sửa riêng thì đi theo tiêu đề cover hiện tại.

import json
import re
import time

# trạng thái việc chỉnh sửa từng video cho giao diện (web/app.py _video_job ghi; chạy qua worker.side_job)
_jobs: dict[str, dict] = {}


def io_dir(data: Path, pid: int, vid: str) -> Path:
    if not re.fullmatch(r"\d{1,30}", str(vid)):
        raise ValueError("Mã video không hợp lệ")
    return Path(data) / "autoio" / f"p{int(pid)}_{vid}"


def base_path(data: Path, pid: int, vid: str) -> Path:
    return io_dir(data, pid, vid) / "base.mp4"


def io_state(data: Path, pid: int, vid: str) -> dict | None:
    try:
        st = json.loads((io_dir(data, pid, vid) / "io.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) and st.get("auto") else None


def _save(data: Path, pid: int, vid: str, st: dict) -> None:
    d = io_dir(data, pid, vid)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "io.json.tmp"
    tmp.write_text(json.dumps(st, ensure_ascii=False), "utf-8")
    tmp.replace(d / "io.json")


def save_io(data: Path, pid: int, vid: str, auto: dict, tpl: dict | None, crf: int, preset: str) -> None:
    """Gọi sau khi edit xong (worker) — chữ người dùng sửa ở lần trước bị bỏ (Edit lại = làm mới). Không có mẫu edit
    (tpl None) = kiểu nối đoạn (editor.edit -> assemble): base.mp4 là video chính đã xuất, intro.mp4 / outro.mp4 riêng."""
    _save(data, pid, vid, {"auto": auto, "tpl": tpl, "crf": int(crf), "preset": str(preset), "texts": {},
                           "mode": "seg" if not tpl else "full", "made": int(time.time())})


def remove(data: Path, pid: int, vid: str) -> None:
    import shutil
    try:
        shutil.rmtree(io_dir(data, pid, vid), ignore_errors=True)
    except ValueError:
        pass


def texts(data: Path, pid: int, vid: str) -> dict | None:
    """Chữ đang dùng của video: {has_intro, has_outro, intro_title, outro_name, outro_cta, can_render, dirty}."""
    from . import cover
    st = io_state(data, pid, vid)
    if not st:
        return None
    a, t = st["auto"], st.get("texts") or {}
    cst = cover.state(data, pid, vid) or {}
    cover_title = "" if cst.get("style") == "plain" else clean_lines(cst.get("title") or "")
    out = {"has_intro": bool(a.get("intro")), "has_outro": bool(a.get("outro")),
           "intro_title": t.get("intro_title") if t.get("intro_title") is not None else cover_title,
           "intro_own": t.get("intro_title") is not None,
           "outro_name": t.get("outro_name") if t.get("outro_name") is not None else (a.get("outro") or {}).get("name", ""),
           "outro_cta": t.get("outro_cta") if t.get("outro_cta") is not None else (a.get("outro") or {}).get("cta", ""),
           "can_render": base_path(data, pid, vid).is_file()}
    used_title = (a.get("intro") or {}).get("title", "")
    out["dirty"] = ((out["has_intro"] and out["intro_title"] != used_title)
                    or (out["has_outro"] and (out["outro_name"] != a["outro"].get("name")
                                              or out["outro_cta"] != a["outro"].get("cta"))))
    return out


def set_texts(data: Path, pid: int, vid: str, intro_title: str | None = None, outro_name: str | None = None,
              outro_cta: str | None = None) -> None:
    st = io_state(data, pid, vid)
    if not st:
        raise ValueError("Video này không có intro / outro tự động")
    t = st.setdefault("texts", {})
    if intro_title is not None:
        from . import cover
        cst = cover.state(data, pid, vid) or {}
        cover_title = "" if cst.get("style") == "plain" else clean_lines(cst.get("title") or "")
        new = clean_lines(intro_title)          # cùng giới hạn với tiêu đề cover (48 ký tự / dòng, 3 dòng)
        if new == cover_title:
            t.pop("intro_title", None)          # chữ y như cover -> vẫn THEO cover (sửa cover thì intro đổi theo)
        else:
            t["intro_title"] = new
    if outro_name is not None:
        t["outro_name"] = plain_lines(outro_name, 60, 2)
    if outro_cta is not None:
        t["outro_cta"] = plain_lines(outro_cta, 120, 3)
    _save(data, pid, vid, st)


def job(pid: int, vid: str) -> dict | None:
    return _jobs.get(f"{pid}_{vid}")


def _piece_key(spec: dict, crf: int, preset: str) -> str:
    keep = {k: v for k, v in spec.items() if not k.startswith("_")}
    return hashlib.md5(json.dumps([keep, crf, preset], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def assemble(d: Path, main: Path, final: Path, auto: dict, crf: int, preset: str, work: Path,
             still_ok=None) -> list[str]:
    """Kiểu "nối đoạn": video chính (`main`, đã xuất 1 lần) + đoạn intro / outro dựng riêng ở thư mục `d`
    (intro.mp4 / outro.mp4) -> `final` bằng concat KHÔNG mã hoá lại. Đoạn nào thông số không đổi (khoá `_k` trong
    spec) thì dùng lại file cũ — sửa chữ intro chỉ dựng lại 2–3 s intro. Trả tên đoạn đã dựng lại."""
    from . import progress, vtemplate
    d.mkdir(parents=True, exist_ok=True)
    parts, made = [], []
    for kind in ("intro", "outro"):
        spec = (auto or {}).get(kind)
        seg = d / f"{kind}.mp4"
        if not spec:
            seg.unlink(missing_ok=True)
            continue
        key = _piece_key(spec, crf, preset)
        if spec.get("_k") != key or not seg.is_file():
            progress.step(f"Dựng đoạn {kind}")
            tmp = d / f"{kind}.new.mp4"
            vtemplate.render_piece(kind, spec, main, tmp, work, crf, preset)
            tmp.replace(seg)
            spec["_k"] = key
            made.append(kind)
    if auto.get("intro"):
        parts.append(d / "intro.mp4")
    parts.append(main)
    if auto.get("outro"):
        parts.append(d / "outro.mp4")
    progress.step("Nối intro / outro vào video (không mã hoá lại)")
    tmp = Path(final).with_name(Path(final).stem + ".io.mp4")
    try:
        vtemplate.concat(parts, tmp, work)
        if still_ok and not still_ok():     # kiểm lại NGAY trước khi thay file (dựng mất vài giây – vài chục giây)
            raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
        tmp.replace(final)
    finally:
        tmp.unlink(missing_ok=True)
    return made


def rerender(data: Path, page, vid: str, s: dict, dub_cfg: dict | None, still_ok=None, replan: bool = False) -> str:
    """Dựng lại bước mẫu edit từ base.mp4. replan = lập lại intro / outro theo cài đặt `s` (bật / tắt, độ dài, lời
    mời… đổi ở Cài đặt riêng của video); không thì giữ cách dựng lần trước, chỉ thay chữ."""
    from . import vtemplate
    pid = int(page["id"])
    st = io_state(data, pid, vid)
    base = base_path(data, pid, vid)
    if not st or not base.is_file():
        raise RuntimeError("Không còn bản edit gốc của video này — bấm Edit lại")
    from . import progress
    if replan:
        progress.step("Lập lại intro / outro theo cài đặt")
        old = st.get("auto") or {}
        old_in = old.get("intro") or {}
        st["auto"] = plan(data, page, s, vid, dub_cfg) or {"intro": None, "outro": None}
        if st["auto"].get("intro"):
            st["auto"]["intro"].update({k: old_in[k] for k in ("src", "band", "hflip", "tint") if k in old_in})
        for kind in ("intro", "outro"):      # khoá đoạn đã dựng: thông số giống hệt thì không dựng lại
            if st["auto"].get(kind) and (old.get(kind) or {}).get("_k"):
                st["auto"][kind]["_k"] = old[kind]["_k"]
                if kind == "outro" and old[kind].get("voice") and old[kind].get("cta") == st["auto"][kind]["cta"]:
                    st["auto"][kind]["voice"] = old[kind]["voice"]
        _save(data, pid, vid, st)
    it = (st.get("auto") or {}).get("intro")
    if it and "src" not in it:
        # edit trước bản lấy intro từ video gốc: lấy file gốc + dò dải chữ Trung để làm mờ, lật / màu theo cài đặt
        raw = Path(data) / "raw" / f"{vid}.mp4"
        if raw.is_file():
            progress.step("Dò vị trí phụ đề Trung cho intro")
            from .editor import duration, probe
            from .hardsub import detect_band
            band = detect_band(raw, duration(raw), *probe(raw))
            from .worker import _hex_to_ffmpeg
            it.update(src=str(raw.resolve()), band=list(band) if band else None, hflip=bool(s.get("hflip")),
                      tint={"color": _hex_to_ffmpeg(s.get("tint_color") or ""),
                            "opacity": float(s.get("tint_opacity") or 0)})
            _save(data, pid, vid, st)
    cur = texts(data, pid, vid)
    auto = json.loads(json.dumps(st["auto"]))
    note = ""
    if auto.get("intro"):
        auto["intro"]["title"] = cur["intro_title"]
    o = auto.get("outro")
    if o:
        if cur["outro_cta"] != o.get("cta"):
            o["voice"] = ""                     # lời mời đổi -> đọc lại
        o["name"], o["cta"] = cur["outro_name"], cur["outro_cta"]
        o.setdefault("want_voice", bool(s.get("outro_voice", True)))
        note = add_voice(data, page, s, auto, dub_cfg)
    progress.check()
    dst = data / "edited" / f"p{pid}_{vid}.mp4"
    if st.get("mode") == "seg":
        # kiểu nối đoạn: chỉ dựng lại đoạn intro / outro có thay đổi, nối lại không mã hoá video chính
        work = data / "work" / f"autoio_{pid}_{vid}"
        try:
            if still_ok and not still_ok():
                raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
            made = assemble(io_dir(data, pid, vid), base, dst, auto, int(st.get("crf", 20)),
                            st.get("preset") or "medium", work, still_ok)
        finally:
            import shutil
            shutil.rmtree(work, ignore_errors=True)
        st["auto"] = auto
        _save(data, pid, vid, st)
        what = " + ".join(made) if made else "không đoạn nào đổi"
        return f"Đã dựng lại ({what})" + (f" — {note}" if note else "")
    progress.step("Dựng lại intro / outro (FFmpeg)")
    tmp = dst.with_name(dst.stem + ".io.mp4")
    work = data / "work" / f"autoio_{pid}_{vid}"
    try:
        # dựng lại = người dùng đang chờ trong hộp duyệt: veryfast (~3 lần nhanh hơn medium), crf thấp hơn 1 bù chất lượng
        vtemplate.apply(base, tmp, work, st.get("tpl") or vtemplate.default_template(), data,
                        crf=max(14, int(st.get("crf", 20)) - 1), preset="veryfast", auto=auto)
        if still_ok and not still_ok():
            raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
        tmp.replace(dst)
    finally:
        tmp.unlink(missing_ok=True)
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    st["auto"] = auto
    _save(data, pid, vid, st)
    return "Đã dựng lại" + (f" — {note}" if note else "")


# ---------------- lớp vẽ bằng Pillow ----------------

def _wrap(draw, text: str, font, maxw: float) -> list[str]:
    if "\n" in text:                     # xuống dòng người dùng gõ (hộp Chữ intro · outro) = bắt buộc
        return [l for part in text.split("\n") for l in _wrap(draw, part, font, maxw)]
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if not cur or draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit_font(draw, text: str, path: Path, size: int, min_size: int, maxw: float, max_lines: int):
    from PIL import ImageFont
    while True:
        font = ImageFont.truetype(str(path), size)
        lines = _wrap(draw, text, font, maxw)
        fits = all(draw.textlength(l, font=font) <= maxw for l in lines)
        if len(lines) <= max_lines and fits:
            return font, lines, size
        # nhỏ hết mức mà vẫn nhiều dòng: nhỏ thêm (tới 60 %) và cho thêm dòng — KHÔNG cắt mất dòng người dùng gõ
        if size <= min_size and (size <= min_size * 0.6 or (len(lines) <= max_lines * 2 and fits)):
            return font, lines[:max_lines * 2], size
        size -= max(2, size // 14)


def title_layer(title: str, W: int, H: int, out: Path) -> Path:
    """Tiêu đề intro: chữ hoa trắng viền đen + bóng, dòng cuối vàng — như cover, đặt ở ~22 % chiều cao."""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = W / 1080
    font, lines, size = _fit_font(d, title.upper(), FONT, int(116 * k), int(64 * k), W * 0.86, 3)
    lh, top = int(size * 1.16), int(H * 0.22)
    sh = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(sh)
    for i, l in enumerate(lines):
        sd.text((W / 2, top + i * lh), l, font=font, fill=200, anchor="ma", stroke_width=int(12 * k), stroke_fill=200)
    im.paste((0, 0, 0, 170), mask=sh.filter(ImageFilter.GaussianBlur(20 * k)))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        col = (255, 222, 40, 255) if len(lines) > 1 and i == len(lines) - 1 else (255, 255, 255, 255)
        d.text((W / 2, top + i * lh), l, font=font, fill=col, anchor="ma", stroke_width=max(4, size // 13),
               stroke_fill=(0, 0, 0, 255))
    im.save(out)
    return out


def outro_layer(spec: dict, W: int, H: int, out: Path) -> Path:
    """Ảnh kênh tròn viền trắng + tên kênh + câu kêu gọi trên nền đỏ (giữa khung)."""
    from PIL import Image, ImageDraw, ImageOps
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = W / 1080
    D = int(W * 0.34)
    cx, cy = W // 2, int(H * 0.38)
    ring = max(4, int(10 * k))
    d.ellipse((cx - D // 2 - ring, cy - D // 2 - ring, cx + D // 2 + ring, cy + D // 2 + ring), fill=(255, 255, 255, 255))
    av = None
    if spec.get("avatar"):
        try:
            av = ImageOps.fit(Image.open(spec["avatar"]).convert("RGB"), (D, D), Image.LANCZOS)
        except OSError:
            av = None
    mask = Image.new("L", (D, D), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, D - 1, D - 1), fill=255)
    if av is None:
        av = Image.new("RGB", (D, D), (15, 118, 110))
        ad = ImageDraw.Draw(av)
        letter = (spec.get("name") or "?").strip()[:1].upper() or "?"
        f0, _, _ = _fit_font(ad, letter, FONT, int(D * 0.5), int(D * 0.3), D, 1)
        ad.text((D / 2, D / 2), letter, font=f0, fill=(255, 255, 255), anchor="mm")
    im.paste(av, (cx - D // 2, cy - D // 2), mask)
    y = cy + D // 2 + ring + int(H * 0.035)
    name = (spec.get("name") or "").strip()
    if name:
        f1, lines, s1 = _fit_font(d, name, FONT, int(76 * k), int(44 * k), W * 0.86, 2)
        for l in lines:
            d.text((W / 2, y), l, font=f1, fill=(255, 255, 255, 255), anchor="ma", stroke_width=max(3, s1 // 16),
                   stroke_fill=(0, 0, 0, 255))
            y += int(s1 * 1.18)
    cta = (spec.get("cta") or "").strip()
    if cta:
        y += int(H * 0.02)
        f2, lines, s2 = _fit_font(d, cta, FONT_BOLD, int(46 * k), int(30 * k), W * 0.74, 3)
        lh = int(s2 * 1.25)
        bw = max(d.textlength(l, font=f2) for l in lines)
        px, py = int(34 * k), int(20 * k)
        d.rectangle((W / 2 - bw / 2 - px, y - py, W / 2 + bw / 2 + px, y + lh * len(lines) - int(s2 * 0.25) + py),
                    fill=ACCENT + (255,))
        for l in lines:
            d.text((W / 2, y), l, font=f2, fill=(255, 255, 255, 255), anchor="ma")
            y += lh
    im.save(out)
    return out
