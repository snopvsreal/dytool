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
                            "dur": max(1.0, min(3.0, float(s.get("auto_intro_dur") or 1.6))), "title": title,
                            # hook = mở đầu bằng đoạn cao trào của bản edit (pick_hook); cover = khung cover phóng to
                            "style": "cover" if s.get("auto_intro_style") == "cover" else "hook",
                            "tc": float(st["cands"][k]["t"])}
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
    if (a.get("intro") or {}).get("no_room"):
        cover_title = ""        # đoạn mở đầu không có chỗ trống cho tiêu đề (apply_hook) -> mặc định không tiêu đề
    out = {"has_intro": bool(a.get("intro")), "has_outro": bool(a.get("outro")),
           "intro_title": t.get("intro_title") if t.get("intro_title") is not None else cover_title,
           "intro_own": t.get("intro_title") is not None,
           "outro_name": t.get("outro_name") if t.get("outro_name") is not None else (a.get("outro") or {}).get("name", ""),
           "outro_cta": t.get("outro_cta") if t.get("outro_cta") is not None else (a.get("outro") or {}).get("cta", ""),
           "can_render": base_path(data, pid, vid).is_file(),
           "ty": (a.get("intro") or {}).get("ty")}       # tâm khối tiêu đề intro (prepare_intro) — khung xem trước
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
        if ((st.get("auto") or {}).get("intro") or {}).get("no_room"):
            cover_title = ""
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


# ---------------- chuẩn bị intro (người dùng 2026-12-03: "intro trông cứ sao sao") ----------------
# Bản cũ: intro im lặng, mờ sang đen rồi video chạy lại từ đầu, chữ Trung (lật ngược) còn nguyên ngoài dải phụ đề,
# tiêu đề cố định ở 22 % chiều cao (đè mặt người), đoạn 1,6 s lọt qua chỗ chuyển cảnh (loé cảnh khác). prepare_intro
# tính 1 lần, ghi vào spec (nằm trong khoá _k -> intro cũ được dựng lại khi dựng lại / edit lại):
#   fit   đoạn intro nằm gọn trong 1 cảnh chứa khung cover (dò chuyển cảnh bằng FFmpeg scene)
#   erase ô chữ trên hình trong đoạn intro (OCR, tỉ lệ khung) -> delogo, thay cho làm mờ cả dải
#   ty    tâm khối tiêu đề (tỉ lệ chiều cao): ưu tiên chỗ phụ đề cũ, tránh chỗ nhiều chi tiết (mặt, người)
#   bg    tiếng nền của đoạn đó (Demucs đã bỏ giọng) khi video lồng tiếng; không lồng tiếng thì tiếng gốc

def _cuts(raw: Path, a: float, b: float) -> list[float]:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", f"{a:.2f}", "-t", f"{b - a:.2f}", "-i", str(raw), "-an",
                        "-vf", "scale=320:-2,select='gt(scene,0.3)',showinfo", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return [a + float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr or "")]


def _fit_shot(spec: dict, raw: Path, total: float) -> None:
    tc = float(spec.get("tc") or (float(spec["t"]) + 0.4))       # khung cover (plan: t = khung cover − 0,4 s)
    dur = float(spec["dur"])
    lo, hi = max(0.0, tc - 4), min(total, tc + 4)
    cuts = _cuts(raw, lo, hi)
    a = max([c for c in cuts if c <= tc] or [0.0 if lo <= 0.05 else lo])
    b = min([c for c in cuts if c > tc] or [hi])
    room = b - a - 0.12
    if room >= 0.8:
        dur = min(dur, room)
        t = min(max(tc - 0.4, a + 0.05), b - 0.07 - dur)
        spec.update(t=round(max(0.0, t), 3), dur=round(dur, 3))
    spec.update(tc=round(tc, 3), fit=1)


def _intro_text(raw: Path, t: float, dur: float, w: int, h: int) -> list[list[float]]:
    """Ô chữ in trên hình trong đoạn intro (mọi chữ có ký tự Trung, không chỉ dải phụ đề) -> [[x, y, w, h]]."""
    import numpy as np
    from .hardsub import CJK, _ocr
    k = min(1.0, 540 / min(w, h))
    sw, sh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    buf = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.2f}", "-t", f"{dur:.2f}", "-i", str(raw),
                          "-vf", f"fps=4,scale={sw}:{sh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                         capture_output=True).stdout
    m = len(buf) // (sw * sh * 3)
    frames = np.frombuffer(buf[: m * sw * sh * 3], np.uint8).reshape(m, sh, sw, 3)
    boxes, last = [], None
    for img in frames:
        small = img[::8, ::8].astype(np.int16)
        if last is not None and np.abs(small - last).mean() < 3:
            continue
        last = small
        res = _ocr()(img)
        if res.boxes is None:
            continue
        for box, txt, score in zip(res.boxes, res.txts, res.scores):
            if score < 0.4 or not CJK.search(txt or ""):
                continue
            x0, x1 = float(box[:, 0].min()) / sw, float(box[:, 0].max()) / sw
            y0, y1 = float(box[:, 1].min()) / sh, float(box[:, 1].max()) / sh
            if (x1 - x0) * (y1 - y0) > 0.3:
                # OCR nhận nhầm cả khung là 1 chữ (đã gặp 2026-12-03: '全' 0,83 ô 100 % khung -> làm mờ CẢ intro),
                # cùng ngưỡng với screentext.detect_items
                continue
            th = max(0.012, y1 - y0)         # nới như editor.text_regions (mép chữ dính lại thành vệt)
            boxes.append([max(0.0, x0 - th * 0.6), max(0.0, y0 - th * 0.45),
                          min(1.0, x1 + th * 0.6), min(1.0, y1 + th * 0.45)])
    merged: list[list[float]] = []
    for b in boxes:                          # gộp ô chồng nhau (cùng dòng chữ qua nhiều khung)
        for m_ in merged:
            if b[0] < m_[2] and m_[0] < b[2] and b[1] < m_[3] and m_[1] < b[3]:
                m_[:] = [min(b[0], m_[0]), min(b[1], m_[1]), max(b[2], m_[2]), max(b[3], m_[3])]
                break
        else:
            merged.append(list(b))
    # người dùng 2026-12-03: "intro che HẾT chữ Trung". Chữ chèn (tiêu đề, phụ đề: căn giữa, có lề) -> xoá (delogo).
    # Chữ là một phần của cảnh (băng rôn, biển hiệu kéo hết bề ngang / cao nhiều dòng) -> xoá thành 1 mảng nhoè to xấu
    # -> làm mờ đúng vùng đó (phần tử thứ 5 = 1).
    out = []
    for x0, y0, x1, y1 in merged:
        if (x1 - x0) * (y1 - y0) > 0.4:
            continue                         # ô gộp lại quá to (chữ chạy theo cảnh): mờ gần hết intro còn xấu hơn để chữ
        big =(x0 < 0.03 and x1 > 0.97) or y1 - y0 > 0.12 or (x1 - x0) * (y1 - y0) > 0.08
        out.append([round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)] + ([1] if big else []))
    return out


def _title_center(raw: Path, spec: dict, w: int, h: int, cands=(0.2, 0.3, 0.6, 0.68), avoid=(),
                  with_cost: bool = False):
    """Tâm khối tiêu đề: chỗ ít chi tiết nhất (tường, áo… chứ không phải mặt người) trong vài vị trí; chỗ phụ đề
    Trung cũ được ưu tiên (người xem quen đọc chữ ở đó, lại che luôn vết xoá chữ). Khối nằm trong 6–80 % chiều cao
    (dưới 80 % bị chữ / nút của TikTok, Reels đè)."""
    import cv2
    from .hardsub import _frame
    tc = float(spec.get("tc") or spec["t"])
    sw = 270
    sh = int(h * sw / w) // 2 * 2
    img = _frame(raw, tc, sw, sh)
    lo, hi = 0.16, 0.68
    band = spec.get("band")
    bc = min(hi, max(lo, (float(band[0]) + float(band[1])) / 2)) if band and len(band) == 2 else None
    if img is None:
        c = bc if bc is not None else 0.62
        return (c, 0.0) if with_cost else c
    edges = cv2.Canny(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 60, 160)
    x0, x1 = int(sw * 0.1), int(sw * 0.9)
    best, best_c = None, 0.62
    from .faces import detect
    big = cv2.resize(img, (sw * 2, sh * 2))           # YuNet cần mặt ≥ ~20 px: ảnh 270 px hơi nhỏ
    faces = [f for f in detect(big) if f[2] > 0.04]
    for c in ([bc] if bc is not None else []) + list(cands):
        y0, y1 = int(sh * (c - 0.1)), int(sh * (c + 0.1))
        cost = float(edges[y0:y1, x0:x1].mean()) * (0.6 if c == bc else 1.0)
        # khối tiêu đề (±10 % chiều cao) đè khuôn mặt -> phạt nặng (mặt da mịn ít đường nét, trước bị chọn)
        for fx, fy, fw, fh in faces:
            ov = min(c + 0.1, fy + fh) - max(c - 0.1, fy)
            if ov > 0.015 and fx < 0.9 and fx + fw > 0.1:
                cost += 1000.0 + 1000.0 * ov / max(fh, 0.01)     # đè mặt dù chỉ trán / cằm = không dùng được
        for ay0, ay1 in avoid:          # chữ Việt in lại có sẵn trong video (screentext) đúng lúc đó
            if min(c + 0.1, ay1) - max(c - 0.1, ay0) > 0:
                cost += 1000.0
        if best is None or cost < best:
            best, best_c = cost, c
    return (round(best_c, 3), best) if with_cost else round(best_c, 3)


def _cut_audio(src: Path, t: float, dur: float, out: Path) -> bool:
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-t", f"{dur + 0.5:.3f}", "-i",
                        str(src), "-vn", "-ac", "2", "-ar", "44100", str(out)], capture_output=True)
    return r.returncode == 0 and out.is_file() and out.stat().st_size > 1000


def prepare_intro(spec: dict, d: Path) -> None:
    """Tính các phần trên 1 lần (sửa `spec` tại chỗ). Lỗi phần nào thì phần đó như cách cũ, không chặn edit."""
    from . import progress
    raw = Path(spec.get("src") or "")
    if not spec.get("src") or not raw.is_file():
        return
    from .editor import duration, probe
    try:
        w, h = probe(raw)
        if not spec.get("fit"):
            progress.detail("intro: chọn đoạn nằm trong 1 cảnh")
            _fit_shot(spec, raw, duration(raw))
        if "erase" not in spec:
            progress.detail("intro: tìm chữ Trung trên hình")
            spec["erase"] = _intro_text(raw, float(spec["t"]), float(spec["dur"]), w, h)
        elif spec["erase"]:
            # io.json lưu trước bản sửa có thể còn ô phủ gần cả khung (OCR nhận nhầm) -> bỏ, khoá đoạn đổi -> dựng lại
            spec["erase"] = [e for e in spec["erase"] if float(e[2]) * float(e[3]) <= 0.4]
        if "ty" not in spec:
            spec["ty"] = _title_center(raw, spec, w, h)
    except progress.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        print(f"Chuẩn bị intro lỗi: {e}", flush=True)
    if spec.get("audio") == "bg":
        out = Path(d) / f"intro_bg_{float(spec['t']):.2f}.wav"
        src = Path(spec.get("bg_src") or "")
        if spec.get("bg") != str(out) or not out.is_file():
            ok = bool(spec.get("bg_src")) and src.is_file() and _cut_audio(src, float(spec["t"]), float(spec["dur"]), out)
            if not ok:
                ok = _separate_piece(raw, float(spec["t"]), float(spec["dur"]), out)
            spec["bg"] = str(out) if ok else ""


def _separate_piece(raw: Path, t: float, dur: float, out: Path) -> bool:
    """Không còn nhạc nền đã tách của cả video (video edit trước bản này, dự án edit đã dọn): tách giọng riêng đoạn
    intro (~2 s, Demucs vài giây) — không thì intro chỉ còn tiếng "vút" (thử 2026-12-03: −59 dB)."""
    import shutil
    from . import progress
    from .dub import separate
    work = out.parent / "intro_sep"
    try:
        work.mkdir(parents=True, exist_ok=True)
        piece = work / "piece.wav"
        if not _cut_audio(raw, t, dur, piece):
            return False
        progress.detail("intro: tách giọng khỏi tiếng nền")
        _, bg = separate(piece, work)
        shutil.copyfile(bg, out)
        return out.is_file() and out.stat().st_size > 1000
    except progress.Cancelled:
        raise
    except Exception as e:      # noqa: BLE001
        print(f"Tách tiếng nền intro lỗi: {e}", flush=True)
        return False
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------- mở đầu bằng cao trào (hook) ----------------
# người dùng 2026-12-03 ("mở đầu bằng cao trào" — gợi ý tăng lượt xem): video Douyin hay để cao trào ở giữa; đưa 2–4 s
# hấp dẫn nhất lên đầu rồi mới vào chuyện -> người xem ở lại. Đoạn lấy từ BẢN EDIT (có lồng tiếng + phụ đề Việt, đã xoá
# chữ Trung, lật / màu như kênh) — khác intro kiểu cover (video gốc, tiếng nền, không lời).
HOOK_MIN, HOOK_MAX = 2.0, 4.5


def pick_hook(cues: list, total: float, context: str = "", cover_t: float | None = None) -> dict:
    """cues = [(start, end, câu tiếng Việt)] theo bản edit. Trả {"t", "dur", "why"}: AI chọn 1–2 câu liền nhau hấp dẫn
    nhất (cao trào, bất ngờ, câu chốt, cảm xúc mạnh), không ở 3 s đầu / 1,5 s cuối. Không có lời / không có AI / lỗi ->
    quanh khung cover (AI đã chọn là khoảnh khắc quan trọng nhất)."""
    from . import ai
    cues = [(float(a), float(b), " ".join(str(t).split())) for a, b, t in cues if str(t).strip() and b > a]
    cand = [(i, a, b, t) for i, (a, b, t) in enumerate(cues) if a >= 3.0 and b <= total - 1.5]
    if len(cand) >= 2 and ai.ready():
        rows = [{"i": i, "lúc": f"{a:.1f}–{b:.1f}s", "câu": t} for i, a, b, t in cand]
        prompt = (
            "Đây là lời thoại (phụ đề tiếng Việt, kèm thời điểm) của 1 video ngắn"
            + (f" — nội dung: {context[:300]}" if context else "") + ".\n"
            "Video sẽ MỞ ĐẦU bằng 1 đoạn 2–4 giây cắt từ giữa video (\"hook\") rồi mới chiếu từ đầu. Chọn đoạn khiến "
            "người đang lướt phải dừng lại xem: cao trào, câu chốt gây bất ngờ / tò mò, cảm xúc mạnh, câu hài nhất. "
            "Tránh câu dẫn dắt, câu cần ngữ cảnh mới hiểu, câu tiết lộ hết kết thúc.\n"
            "Video chủ đề nhạy cảm (bạo lực học đường, bắt nạt, tự làm hại bản thân…): chọn câu nói gây đồng cảm / "
            "khiến người xem suy nghĩ, KHÔNG chọn câu tả cảnh đánh đập, thương tích.\n"
            "Chọn 1–3 câu LIỀN NHAU, tổng 2–4,5 giây, câu chốt ở cuối. Chỉ trả JSON {\"from\": i, \"to\": i, "
            "\"why\": \"lý do ngắn\"}.\n\n" + json.dumps(rows, ensure_ascii=False))
        for attempt in range(2):            # AI đôi khi trả sai dạng / ngoài khoảng -> hỏi lại 1 lần
            try:
                text = ai.ask(prompt)
                r = json.loads(text[text.find("{"): text.rfind("}") + 1])
                i, j = int(r.get("from")), int(r.get("to", r.get("from")))
                if 0 <= i <= j < len(cues) and j - i <= 6:
                    # AI hay chọn vài câu dồn tới câu chốt -> giữ câu chốt (cuối), bỏ bớt câu đầu cho vừa ~4,5 s
                    while i < j and cues[j][1] - cues[i][0] > HOOK_MAX + 0.3:
                        i += 1
                    a, b = cues[i][0] - 0.12, cues[j][1] + 0.25
                    b = min(b, a + HOOK_MAX + 0.5, total - 0.2)
                    if b - a < HOOK_MIN:
                        b = min(total - 0.2, a + HOOK_MIN)
                    return {"t": round(max(0.0, a), 2), "dur": round(b - max(0.0, a), 2),
                            "why": str(r.get("why") or "")[:200]}
            except Exception as e:      # noqa: BLE001 — chọn lỗi thì lấy quanh khung cover
                print(f"AI chọn đoạn mở đầu lỗi (lần {attempt + 1}): {e}", flush=True)
    tc = float(cover_t if cover_t is not None else total / 2)
    a = max(0.0, min(tc - 1.2, total - 3.2))
    return {"t": round(a, 2), "dur": round(min(3.0, max(1.0, total - a - 0.2)), 2), "why": "quanh khung cover"}


def _proj_cues(data: Path, pid: int, vid: str) -> list:
    """Câu phụ đề Việt (start, end, chữ) của bản edit, lấy từ dự án edit (Xem lại bản edit) — dùng khi chọn lại hook."""
    try:
        from . import editproj
        proj = editproj.load(data, pid, vid) or {}
    except Exception:       # noqa: BLE001
        return []
    if proj.get("lines"):
        return [(c["start"], c["end"], c.get("text", "")) for ln in proj["lines"] for c in ln.get("subs", [])]
    return [(c["start"], c["end"], c.get("vi_edit") or c.get("vi", "")) for c in proj.get("sub_only", [])]


def apply_hook(spec: dict, base: Path, pick: dict, overlay=None) -> None:
    """Biến spec intro thành đoạn hook cắt từ bản edit `base` (sửa tại chỗ). Các khoá prepare_intro coi như đã làm:
    bản edit đã xoá chữ / lật / phủ màu, tiếng = tiếng của chính bản edit (lồng tiếng + nền)."""
    spec.update(src=str(Path(base).resolve()), hook=True, t=float(pick["t"]), dur=float(pick["dur"]),
                why=pick.get("why", ""), audio="orig", fit=1, erase=[], band=None, hflip=False, tint={})
    spec.pop("bg", None)
    spec.pop("bg_src", None)
    if not spec.get("ty_pos"):
        # tiêu đề ở nửa trên (phụ đề Việt của bản edit nằm dưới), chỗ ít chi tiết nhất giữa đoạn — không đè thanh tiêu
        # đề / chữ Việt in lại có sẵn trong video (thử 2026-12-03: cố định 20 % thì đè thanh đỏ "Thái độ của tui…")
        # né cả chữ Việt in lại trong video (thanh tiêu đề, nhãn tên — screentext overlay) đang hiện lúc đó. Không còn
        # chỗ nào trống (vd. thanh tiêu đề ngay trên, mặt ngay dưới) -> đoạn mở đầu KHÔNG tiêu đề: câu thoại + phụ đề
        # đã là điểm hút, tiêu đề đè lên chữ / mặt thì rối (thử 2026-12-03)
        a, b = spec["t"], spec["t"] + spec["dur"]
        avoid = [(o["box"][1] - 0.01, o["box"][3] + 0.01) for o in (overlay or [])
                 if any(x < b and y > a for x, y in (o.get("spans") or [[o["t0"], o["t1"]]]))]
        try:
            from .editor import probe
            w, h = probe(Path(base))
            ty, cost = _title_center(Path(base), {"tc": (a + b) / 2, "t": a}, w, h,
                                     cands=(0.16, 0.2, 0.26, 0.32, 0.38, 0.44), avoid=avoid, with_cost=True)
            spec["ty"] = ty
            if cost >= 1000:
                spec["title"] = ""
                spec["no_room"] = True
        except Exception:       # noqa: BLE001
            spec["ty"] = 0.3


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
        if kind == "intro":
            if spec.get("hook"):
                # hook cắt từ bản edit: bản edit xuất lại (sửa câu ở Xem lại bản edit…) -> dựng lại hook
                try:
                    spec["src_sig"] = Path(spec["src"]).stat().st_mtime_ns
                except OSError:
                    pass
            else:
                prepare_intro(spec, d)
        else:
            # outro lấy khung CUỐI của video chính: video chính xuất lại (sửa câu, đổi cài đặt…) -> dựng lại outro,
            # không thì outro giữ khung cuối của bản cũ
            try:
                spec["main_sig"] = Path(main).stat().st_mtime_ns
            except OSError:
                pass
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
    """Dựng lại bước mẫu edit / intro / outro (_rerender) rồi áp lại dòng thời gian của trình dựng phim (nle.py) nếu
    video có — bản edit mới làm nguồn, chỉnh sửa trên timeline không mất."""
    from . import edit_link
    edit_link.guard(data, int(page["id"]), vid)
    msg = _rerender(data, page, vid, s, dub_cfg, still_ok, replan)
    from . import nle
    extra = nle.after_pipeline(data, int(page["id"]), vid, still_ok)
    return msg + (f" — {extra}" if extra else "")


def _rerender(data: Path, page, vid: str, s: dict, dub_cfg: dict | None, still_ok=None, replan: bool = False) -> str:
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
        new_in = st["auto"].get("intro")
        if new_in and new_in.get("style") == "hook":
            if old_in.get("hook"):
                new_in.update({k: old_in[k] for k in ("src", "hook", "t", "dur", "why", "audio", "fit", "erase", "band",
                                                      "hflip", "tint", "ty", "ty_pos") if k in old_in})
            else:
                progress.step("Chọn đoạn cao trào để mở đầu video")
                proj = {}
                try:
                    from . import editproj
                    proj = editproj.load(data, pid, vid) or {}
                except Exception:       # noqa: BLE001
                    pass
                apply_hook(new_in, base, pick_hook(_proj_cues(data, pid, vid), _len(base), "", new_in.get("tc")),
                           proj.get("overlay"))
        elif new_in and not old_in.get("hook"):
            new_in.update({k: old_in[k] for k in ("src", "band", "hflip", "tint", "audio", "bg_src")
                           + (("ty", "ty_pos") if old_in.get("ty_pos") else ()) if k in old_in})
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
    if it and "audio" not in it:
        # edit trước bản intro có tiếng: lồng tiếng -> tiếng nền đã tách trong dự án edit (nếu còn), không -> tiếng gốc
        it["audio"] = "bg" if s.get("dub_enabled") else "orig"
        pbg = Path(data) / "editproj" / f"p{pid}_{vid}" / "bg.flac"
        if pbg.is_file():
            it["bg_src"] = str(pbg)
    if it and it.get("audio") == "bg" and not Path(it.get("bg_src") or "").is_file():
        pbg = Path(data) / "editproj" / f"p{pid}_{vid}" / "bg.flac"
        if pbg.is_file():
            it["bg_src"] = str(pbg)
    if it and st.get("mode") != "seg":
        prepare_intro(it, io_dir(data, pid, vid))      # kiểu mẫu edit: vtemplate dựng intro, chuẩn bị ở đây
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


def title_layer(title: str, W: int, H: int, out: Path, cy: float | None = None) -> Path:
    """Tiêu đề intro: chữ hoa trắng viền đen + bóng, dòng cuối vàng — như cover. `cy` = tâm khối chữ (tỉ lệ chiều
    cao, prepare_intro chọn chỗ không đè mặt người); không có = đỉnh ở 22 % như bản cũ."""
    from PIL import Image, ImageDraw, ImageFilter
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = W / 1080
    font, lines, size = _fit_font(d, title.upper(), FONT, int(116 * k), int(64 * k), W * 0.86, 3)
    lh, top = int(size * 1.16), int(H * 0.22)
    if cy is not None:
        block = lh * (len(lines) - 1) + size
        top = int(min(max(cy * H - block / 2, H * 0.06), H * 0.80 - block))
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
