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

from .cover import FONT, clean_title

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
            title = "" if st.get("style") == "plain" else clean_title(st.get("title") or "")
            out["intro"] = {"t": max(0.0, float(st["cands"][k]["t"]) - 0.4),
                            "dur": max(1.0, min(3.0, float(s.get("auto_intro_dur") or 1.6))), "title": title}
        else:
            log("chưa có khung cover để làm intro")
    if s.get("auto_outro"):
        name = str(page["name"] or "").strip()
        cta = _cta(s, name)
        av = data / "avatars" / f"p{int(page['id'])}.png"
        o = {"name": name, "cta": cta, "avatar": str(av) if av.is_file() else "",
             "dur": max(1.5, min(6.0, float(s.get("auto_outro_dur") or 3.0))), "voice": ""}
        if s.get("outro_voice", True) and dub_cfg and dub_cfg.get("enabled"):
            try:
                w = _voice(data, page, s, cta, dub_cfg)
                if w:
                    o["voice"] = str(w)
                    o["dur"] = max(o["dur"], _len(w) + 0.7)
            except Exception as e:      # noqa: BLE001 — outro không giọng vẫn dùng được
                from . import progress
                if isinstance(e, progress.Cancelled):
                    raise
                log(f"outro chưa đọc được giọng: {e}")
        out["outro"] = o
    return out


def _len(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip() or 0)
    except ValueError:
        return 0.0


def _voice(data: Path, page, s: dict, text: str, dub_cfg: dict) -> Path | None:
    """Giọng kênh đọc câu outro — nhớ file theo (câu, giọng), mỗi kênh đọc 1 lần. Máy chủ giọng nói chưa chạy -> None."""
    from . import services
    from .dub import VoiceStudio
    if services.vs_state({"edit": {"dub": dub_cfg}}) != "ok":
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
import threading
import time

_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()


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
    """Gọi sau khi edit xong (worker) — chữ người dùng sửa ở lần trước bị bỏ (Edit lại = làm mới)."""
    _save(data, pid, vid, {"auto": auto, "tpl": tpl, "crf": int(crf), "preset": str(preset), "texts": {},
                           "made": int(time.time())})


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
    cover_title = "" if cst.get("style") == "plain" else clean_title(cst.get("title") or "")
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
        t["intro_title"] = clean_title(intro_title)[:60]
    if outro_name is not None:
        t["outro_name"] = " ".join(outro_name.split())[:60]
    if outro_cta is not None:
        t["outro_cta"] = " ".join(outro_cta.split())[:120]
    _save(data, pid, vid, st)


def job(pid: int, vid: str) -> dict | None:
    return _jobs.get(f"{pid}_{vid}")


def start_rerender(data: Path, page, vid: str, s: dict, dub_cfg: dict | None, still_ok, on_done=None,
                   replan: bool = False) -> None:
    """Dựng lại intro / outro ở luồng nền (không giữ khoá việc nặng của worker — như Render thử). `still_ok()` = video
    vẫn được sửa (chưa đăng / đang đăng) — xét trước khi thay file."""
    key = f"{int(page['id'])}_{vid}"
    with _jobs_lock:
        if (_jobs.get(key) or {}).get("state") == "running":
            return
        _jobs[key] = {"state": "running", "msg": "Đang dựng lại…", "at": time.time()}

    def run():
        try:
            note = rerender(data, page, vid, s, dub_cfg, still_ok, replan)
            _jobs[key] = {"state": "done", "msg": note or "Đã dựng lại", "at": time.time()}
            if on_done:
                on_done()
        except Exception as e:      # noqa: BLE001
            _jobs[key] = {"state": "error", "msg": str(e)[:300], "at": time.time()}
    threading.Thread(target=run, daemon=True, name=f"autoio-{key}").start()


def rerender(data: Path, page, vid: str, s: dict, dub_cfg: dict | None, still_ok=None, replan: bool = False) -> str:
    """Dựng lại bước mẫu edit từ base.mp4. replan = lập lại intro / outro theo cài đặt `s` (bật / tắt, độ dài, lời
    mời… đổi ở Cài đặt riêng của video); không thì giữ cách dựng lần trước, chỉ thay chữ."""
    from . import vtemplate
    pid = int(page["id"])
    st = io_state(data, pid, vid)
    base = base_path(data, pid, vid)
    if not st or not base.is_file():
        raise RuntimeError("Không còn bản edit gốc của video này — bấm Edit lại")
    if replan:
        st["auto"] = plan(data, page, s, vid, dub_cfg) or {"intro": None, "outro": None}
        _save(data, pid, vid, st)
    cur = texts(data, pid, vid)
    auto = json.loads(json.dumps(st["auto"]))
    note = ""
    if auto.get("intro"):
        auto["intro"]["title"] = cur["intro_title"]
    o = auto.get("outro")
    if o:
        cta_changed = cur["outro_cta"] != o.get("cta")
        o["name"], o["cta"] = cur["outro_name"], cur["outro_cta"]
        if cta_changed and o.get("voice"):
            o["voice"] = ""
            try:
                w = _voice(data, page, s, o["cta"], dub_cfg or {}) if dub_cfg and dub_cfg.get("enabled") else None
            except Exception as e:      # noqa: BLE001
                w, note = None, f"lời mời chưa đọc được giọng: {e}"
            if w:
                o["voice"] = str(w)
                o["dur"] = max(float(o["dur"]), _len(w) + 0.7)
            elif not note:
                note = "máy chủ giọng nói đang tắt — outro không có giọng đọc"
    dst = data / "edited" / f"p{pid}_{vid}.mp4"
    tmp = dst.with_name(dst.stem + ".io.mp4")
    work = data / "work" / f"autoio_{pid}_{vid}"
    try:
        vtemplate.apply(base, tmp, work, st.get("tpl") or vtemplate.default_template(), data, crf=st.get("crf", 20),
                        preset=st.get("preset") or "medium", auto=auto)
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
        if size <= min_size or (len(lines) <= max_lines and all(draw.textlength(l, font=font) <= maxw for l in lines)):
            return font, lines[:max_lines], size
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
