"""Chuyển video qua lại giữa dytool và dytool Edit (docs/editor-plan.md › Nối với dytool; người dùng 2026-12-14: "Sửa lồng tiếng
cũng cho vào dytool edit đi").

Hai bên là 2 tiến trình riêng, chỉ nói với nhau qua thư mục data/edit/link/<mã video>/<bản>/:
- ask.json  dytool ghi khi người dùng bấm mở (pending.json = lời mời mới nhất, trình edit lấy đi là xoá);
- pack/     trình edit nhờ `edit_ai open` dựng: hình chưa in phụ đề, tiếng nền / giọng gốc đã tách, từng câu đã đọc;
- touched   người dùng đã sửa gì đó từ lần gửi về gần nhất (nhãn "Đang sửa" ở dytool);
- said.json dytool trả lời: đã nhận / không nhận được, vì sao;
- channels.json (ở data/edit/link) kênh đang có + đồ của kênh: dytool ghi, trình edit đọc được cả khi dytool tắt;
- out.mp4 + out.json  video trình edit gửi về. dytool đang mở thì nhận ngay (POST /edit/return), đang tắt thì nhận lúc mở lại.
<bản> đổi khi dytool edit lại video -> dự án cũ trong trình edit vẫn dùng đúng gói của nó.

Đầu file chỉ dùng thư viện chuẩn: edit_app.py (không được kéo theo worker / store / dub) cũng nạp file này."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOX = Path(os.environ.get("DYTOOL_EDIT_LINK") or ROOT / "data" / "edit" / "link")        # biến môi trường: chỉ cho app thử
KEY_RE = re.compile(r"(?:r(\d{1,9})_(\d{1,30})|m-([A-Za-z0-9-]{1,40}))")
SIG_RE = re.compile(r"[0-9a-f]{10}")
FILE_RE = re.compile(r"(?:pic|intro|outro)\.mp4|speech\.wav|bed_0\.wav|bg\.flac")
MARK = "edit_app.json"          # trong data/editproj/p<kênh>_<video>: bản edit hiện tại là bản dytool Edit gửi về
EDITED_MSG = "Video này đã sửa trong dytool Edit — sửa tiếp ở đó, hoặc bấm Edit lại để làm lại từ đầu"


def _read(p: Path) -> dict | None:
    try:
        d = json.loads(p.read_text("utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _write(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    tmp.replace(p)


def folder(key: str, sig: str) -> Path:
    if not KEY_RE.fullmatch(key or "") or not SIG_RE.fullmatch(sig or ""):
        raise ValueError("Mã video không hợp lệ")
    return BOX / key / sig


def read_ask(key: str, sig: str) -> dict | None:
    return _read(folder(key, sig) / "ask.json")


def pack_dir(key: str, sig: str) -> Path:
    return folder(key, sig) / "pack"


def take_pending() -> dict | None:
    """Lời mời mở video mới nhất — lấy 1 lần."""
    f = BOX / "pending.json"
    d = _read(f)
    f.unlink(missing_ok=True)
    return d if d and time.time() - float(d.get("at") or 0) < 600 else None


# ---- phía dytool ---------------------------------------------------------------------------------------------------------

def _stat(p: Path) -> list[int] | None:
    try:
        s = p.stat()
        return [s.st_size, int(s.st_mtime)]
    except OSError:
        return None


def edited_path(data: Path, pid: int, vid: str) -> Path:
    return Path(data) / "edited" / f"p{int(pid)}_{vid}.mp4"


def _proj(data: Path, pid: int, vid: str) -> Path:
    if not re.fullmatch(r"\d{1,30}", str(vid)):
        raise ValueError("Mã video không hợp lệ")
    return Path(data) / "editproj" / f"p{int(pid)}_{vid}"


def came_back(data: Path, pid: int, vid: str) -> dict | None:
    """Bản edit đang có là bản dytool Edit gửi về? Luồng tự động dựng lại (intro / outro, câu lồng tiếng…) sẽ làm mất phần người
    dùng đã sửa -> chỗ nào định ghi đè thì hỏi hàm này trước. Edit lại = file đổi -> dấu tự hết tác dụng."""
    m = _read(_proj(data, pid, vid) / MARK)
    return m if m and m.get("file") == _stat(edited_path(data, pid, vid)) else None


def guard(data: Path, pid: int, vid: str) -> None:
    m = came_back(data, pid, vid)
    if m and not m.get("auto"):                 # mẫu dytool tự áp thì cứ dựng lại: nle.after_pipeline áp lại mẫu lên trên
        raise RuntimeError(EDITED_MSG)


def raw_path(data: Path, vid: str) -> Path:
    return Path(data) / "raw" / f"{vid}.mp4"


def _hash(*x) -> str:
    return hashlib.md5(json.dumps(x).encode()).hexdigest()[:10]


def now_sig(ask: dict) -> str | None:
    """<bản> của video đang có ở dytool. Khác <bản> trình edit đang sửa = dytool đã edit lại sau khi mở -> gửi về là đè mất bản mới."""
    data, vid = Path(ask["data"]), str(ask["vid"])
    if ask["kind"] == "made":
        f = data / "made" / vid / "video.mp4"
        m = _read(f.with_name(MARK))
        if m and m.get("file") == _stat(f):
            return m["sig"]
        return hashlib.md5(json.dumps([vid, _stat(f)]).encode()).hexdigest()[:10] if f.is_file() else None
    pid = int(ask["pid"])
    f = edited_path(data, pid, vid)
    mark = came_back(data, pid, vid)
    if mark and SIG_RE.fullmatch(str(mark.get("sig"))):
        return mark["sig"]                      # bản này từ trình edit về: mở lại đúng dự án đó
    if f.is_file():
        return _hash(str(_proj(data, pid, vid)), _stat(_proj(data, pid, vid) / "project.json"), _stat(f))
    r = raw_path(data, vid)
    return _hash("raw", vid, _stat(r)) if r.is_file() else None


def newer(ask: dict, sig: str) -> bool:
    """dytool đã làm lại bản edit sau khi người dùng mở video trong trình edit?"""
    f = Path(ask["data"]) / "made" / str(ask["vid"]) / "video.mp4" if ask["kind"] == "made" else edited_path(ask["data"], ask["pid"], ask["vid"])
    return f.is_file() and now_sig(ask) != sig


def label(data: Path, pid: int, vid: str) -> str:
    """Nhãn ở danh sách video: "editing" (đã sửa trong trình edit, chưa gửi về) / "edited" (bản đang có là bản gửi về) / ""."""
    try:
        mark = came_back(data, pid, vid)
        box = BOX / f"r{int(pid)}_{vid}"
        if box.is_dir():
            t = box / str(now_sig({"kind": "reup", "data": data, "pid": pid, "vid": vid})) / "touched"
            ask = _read(t.with_name("ask.json")) if t.is_file() else None
            if ask and Path(ask["data"]) == Path(data):
                return "editing"
        return "edited" if mark and not mark.get("auto") else ""
    except (OSError, ValueError, KeyError):
        return ""


def touch(key: str, sig: str) -> None:
    f = folder(key, sig) / "touched"
    if not f.exists():
        f.write_text("", "utf-8")
        bump()


def bump() -> None:
    (BOX / "changed").write_text(str(time.time()), "utf-8")


def stamp() -> int:
    """Đổi khi nhãn đổi -> dytool vẽ lại trang đang mở."""
    s = _stat(BOX / "changed")
    return s[1] if s else 0


def say(key: str, sig: str, ok: bool, msg: str) -> None:
    _write(folder(key, sig) / "said.json", {"ok": ok, "msg": msg, "at": time.time()})


def said(key: str, sig: str) -> dict | None:
    return _read(folder(key, sig) / "said.json")


def invite(key: str, sig: str, **info) -> dict:
    """Mời trình edit mở video này (edit_app.launch() / show_running() do nơi gọi làm)."""
    ask = {"key": key, "sig": sig, "at": time.time(), **info}
    _write(folder(key, sig) / "ask.json", ask)
    _write(BOX / "pending.json", ask)
    return ask


def new_video(pid: int, title: str) -> dict:
    """Dự án tự dựng từ đầu trong trình edit, gửi vào kênh `pid`: video mới của dytool. Mã 13 số (giờ, mili giây) — mã Douyin 19 số."""
    c = channels()
    if not c or int(pid) not in [x["id"] for x in c["channels"]]:
        raise ValueError("Không còn kênh này ở dytool.")
    vid = str(int(time.time() * 1000))
    key, sig = f"r{int(pid)}_{vid}", os.urandom(5).hex()
    ask = {"key": key, "sig": sig, "at": time.time(), "kind": "own", "data": c["data"], "pid": int(pid), "vid": vid, "title": title, "back": c["back"], "locked": ""}
    _write(folder(key, sig) / "ask.json", ask)
    return ask


def channels() -> dict | None:
    """{data, back, channels: [{id, name, platform, logo, …}]}."""
    c = _read(BOX / "channels.json")
    return c if c and isinstance(c.get("channels"), list) else None


def wording(pid: int) -> dict:
    """Giọng văn + bảng tên riêng của kênh (subtitles.style_rules): lời dịch trong trình edit theo đúng cách dịch của kênh."""
    c = next((x for x in (channels() or {"channels": []})["channels"] if x["id"] == int(pid)), {})
    return {"tone": c.get("dub_tone") or "natural", "glossary": c.get("glossary") or ""}


def save_channels(data: Path, back: str, rows: list[dict]) -> None:
    new = {"data": str(data), "back": back, "channels": rows}
    if channels() != new:
        _write(BOX / "channels.json", new)


def invite_video(data: Path, pid: int, vid: str, title: str, back: str, locked: str = "") -> dict:
    """Đã edit -> bản edit; chưa edit -> video gốc vừa tải, người dùng tự dựng."""
    has = edited_path(data, pid, vid).is_file()
    sig = now_sig({"kind": "reup", "data": data, "pid": pid, "vid": vid})
    if not sig:
        raise ValueError("Không có video này trên máy")
    tpl = (came_back(data, pid, vid) or {}).get("auto") or ""          # bản tự edit đã áp mẫu của kênh: mở ra cũng có mẫu đó
    return invite(f"r{int(pid)}_{vid}", sig, tpl=tpl, kind="reup" if has else "raw", data=str(data), pid=int(pid), vid=str(vid), title=title, back=back, locked=locked)


def for_template(data: Path, pid: int, vid: str, title: str, tid: str, loud: bool = True) -> dict:
    """Bản tự edit vừa xong + mẫu của kênh, cho edit_render (không mời trình edit người dùng đang mở)."""
    sig = now_sig({"kind": "reup", "data": data, "pid": pid, "vid": vid})
    if not sig:
        raise ValueError("Không có bản edit")
    ask = {"key": f"r{int(pid)}_{vid}", "sig": sig, "at": time.time(), "kind": "reup", "data": str(data), "pid": int(pid), "vid": str(vid), "title": title, "back": "", "locked": "", "tpl": tid, "loud": loud}
    _write(folder(ask["key"], sig) / "ask.json", ask)
    return ask


def invite_made(data: Path, vid: str, title: str, back: str) -> dict:
    sig = now_sig({"kind": "made", "data": data, "vid": vid})
    if not sig:
        raise ValueError("Không thấy file video này trên máy")
    return invite(f"m-{vid}", sig, kind="made", data=str(data), vid=vid, title=title, back=back, locked="")


def returned() -> list[tuple[str, str]]:
    """Video đã gửi về mà dytool chưa nhận (lúc đó dytool đang tắt)."""
    return [(p.parent.parent.name, p.parent.name) for p in BOX.glob("*/*/out.json") if KEY_RE.fullmatch(p.parent.parent.name) and SIG_RE.fullmatch(p.parent.name)]


def drop(key: str, sig: str) -> None:
    """dytool không nhận (video đã đăng, đã xoá…): bỏ đi để lần mở sau không hỏi lại. Dự án trong trình edit vẫn còn."""
    for n in ("out.json", "out.mp4"):
        (folder(key, sig) / n).unlink(missing_ok=True)


def put_back(key: str, sig: str, dst: Path, mark: Path, loud: bool, still_ok=None, raw: bool = False, auto: str = "") -> None:
    """Thay bản edit bằng video trình edit gửi về (auto = mã mẫu: dytool tự áp, không phải người dùng sửa). loud: cân độ to như luồng tự động (~ -14 LUFS), hình giữ nguyên."""
    from . import progress
    d = folder(key, sig)
    src, tmp = d / "out.mp4", dst.with_name(dst.stem + ".link.mp4")
    if not src.is_file():
        raise RuntimeError("Không thấy video dytool Edit gửi về — bấm Gửi về dytool lại")
    try:
        if not auto:
            progress.step("Nhận video từ dytool Edit")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "copy"]
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000", "-c:a", "aac", "-b:a", "192k"] if loud else ["-c:a", "copy"]
        if subprocess.run([*cmd, "-map_metadata", "-1", "-movflags", "+faststart", str(tmp)]).returncode:
            raise RuntimeError("Video gửi về bị lỗi, không đọc được — bấm Gửi về dytool lại")
        progress.check()
        if still_ok and not still_ok():
            raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.replace(tmp, dst)
        _write(mark, {"sig": sig, "at": time.time(), "file": _stat(dst), "raw": raw, "auto": auto})
        (d / "touched").unlink(missing_ok=True)
        bump()
        (d / "out.json").unlink(missing_ok=True)
        src.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)


def clean(days: float = 45) -> None:
    """Gói lâu không mở (mỗi gói có hình + tiếng đã tách, vài chục MB). Dự án trong trình edit vẫn mở được: file đã chép vào dự án,
    chỉ là lồng tiếng lại thì phải tách giọng và đọc lại từ đầu."""
    old = time.time() - days * 86400
    for d in BOX.glob("*/*"):
        try:
            if d.is_dir() and not (d / "out.json").is_file() and max(d.stat().st_mtime, (d / "ask.json").stat().st_mtime) < old:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


# ---- dựng gói (chạy trong tiến trình edit_ai) ---------------------------------------------------------------------------------

def _probe(p: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate:format=duration", "-of", "json", str(p)],
                       capture_output=True, text=True, encoding="utf-8")
    j = json.loads(r.stdout or "{}")
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a, _, b = str(v.get("avg_frame_rate") or "30/1").partition("/")
    return {"w": int(v["width"]), "h": int(v["height"]), "fps": float(a) / float(b or 1) if float(b or 1) else 30.0,
            "dur": float(j["format"]["duration"]), "sound": any(s["codec_type"] == "audio" for s in j["streams"])}


def _fps(x: float) -> float:
    return min((24, 25, 30, 50, 60), key=lambda r: abs(r - x))


def _link(src: Path, dst: Path) -> None:
    """Tiếng đã tách / câu đã đọc: luồng tự động không bao giờ ghi đè vào file cũ nên dùng chung được."""
    dst.unlink(missing_ok=True)
    try:
        os.link(src, dst)               # cùng ổ: không tốn chỗ
    except OSError:
        shutil.copy2(src, dst)


def build(key: str, sig: str, voices: dict[str, str], compose, say) -> dict:
    """-> pack.json. voices: tên giọng đã lưu -> mã giọng của trình edit; compose(thư mục, yêu cầu) = edit_ai.op_dub."""
    ask = read_ask(key, sig)
    if not ask:
        raise ValueError("Không còn video này. Mở lại từ dytool.")
    d = pack_dir(key, sig)
    done = _read(d / "pack.json")
    if done:
        return done
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    pack = (_layers(ask, d, voices, compose, say) if ask["kind"] == "reup" else None) or _flat(ask, d)
    _write(d / "pack.json", pack)
    return pack


def _flat(ask: dict, d: Path) -> dict:
    """Không có / không dùng được dự án edit: mở nguyên video thành phẩm. Video chưa edit: mở video gốc, khung cỡ xuất của dytool."""
    raw = ask["kind"] == "raw"
    src = raw_path(ask["data"], ask["vid"]) if raw else edited_path(ask["data"], ask["pid"], ask["vid"]) if ask["kind"] == "reup" else Path(ask["data"]) / "made" / ask["vid"] / "video.mp4"
    if not src.is_file():
        raise ValueError("Không còn file video này trên máy.")
    shutil.copy2(src, d / "pic.mp4")
    m = _probe(src)
    if raw:
        from .editor import target_size
        m["w"], m["h"] = target_size(m["w"], m["h"], {})
    return {"w": m["w"], "h": m["h"], "fps": _fps(m["fps"]), "pic": m["dur"], "intro": 0, "outro": 0, "lines": [], "dub": None, "cues": [],
            "note": ask.get("note") or ""}


def _layers(ask: dict, d: Path, voices: dict[str, str], compose, say) -> dict | None:
    """Video lồng tiếng / phụ đề tự động -> hình sạch + từng câu. None = mở nguyên video (ghi lý do vào ask["note"])."""
    from . import autoio, editor, editproj, nle, screentext, subtitles
    data, pid, vid = Path(ask["data"]), ask["pid"], ask["vid"]
    proj = editproj.load(data, pid, vid)
    if not proj or proj.get("mode") not in ("dub", "sub"):
        return None
    if (came_back(data, pid, vid) or {"auto": 1}).get("auto", "") == "":
        ask["note"] = "Dự án cũ trong dytool Edit không còn nên mở bản đã xuất. Muốn sửa từng câu lồng tiếng thì bấm Edit lại ở dytool."
        return None
    if proj.get("main_kind") == "proj" or nle.has_timeline(data, pid, vid):
        ask["note"] = "Video này đã có mẫu edit hoặc phần cắt ghép cũ nên mở nguyên bản đã xuất, không sửa được từng câu lồng tiếng."
        return None
    src = Path(proj["src"])
    if not src.is_file():
        ask["note"] = "Không còn video gốc trên máy nên mở bản đã xuất, không sửa được từng câu lồng tiếng."
        return None
    here = editproj.pdir(data, pid, vid)
    w, h, band = int(proj["w"]), int(proj["h"]), tuple(proj["band"]) if proj.get("band") else None
    cfg = {**(proj.get("cfg") or {}), "audio_norm": False, "gop": 30}
    sub_cfg = dict(proj.get("sub_cfg") or {})
    work = d / "work"
    work.mkdir()
    dub = proj["mode"] == "dub"
    if dub:
        for f in ("bg.flac", "vocals.flac"):
            _link(here / f, d / f)
    say(pct=5, msg="Đang chuẩn bị hình…")
    sound = None
    if dub and not _probe(src)["sound"]:
        sound = work / "orig.wav"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(d / "bg.flac"), "-i", str(d / "vocals.flac"), "-filter_complex",
                        "amix=inputs=2:normalize=0", str(sound)], check=True)
    over = None
    if proj.get("overlay"):
        p = screentext.write_ass(proj["overlay"], work / "text.ass", w, h, bool(cfg.get("hflip")))
        over = p.name if p else None
        subtitles.ensure_fonts(work)
    blur = band if proj.get("blur_band", True) else None
    editor.export(src, d / "pic.mp4", work, cfg, w, h, tuple(proj["src_size"]), blur, round(subtitles.feather_px(band, w, h, sub_cfg)) if blur else 0,
                  None, sound, boxes=proj.get("boxes"), enhance=bool(proj.get("enhance")), overlay_ass=over)
    shutil.rmtree(work, ignore_errors=True)
    m = _probe(d / "pic.mp4")
    lens = {"intro": 0.0, "outro": 0.0}
    if proj.get("main_kind") == "autoio":
        for k in lens:
            f = autoio.io_dir(data, pid, vid) / f"{k}.mp4"
            if ((autoio.io_state(data, pid, vid) or {}).get("auto") or {}).get(k) and f.is_file():
                shutil.copy2(f, d / f"{k}.mp4")
                lens[k] = _probe(f)["dur"]
    pack = {"w": w, "h": h, "fps": _fps(m["fps"]), "pic": m["dur"], **lens, "note": "", "subs": bool(proj.get("subs_on", True)),
            "y": round(sum(band) / 2, 4) if band else None, "lines": [], "dub": None, "cues": []}
    _write(d / "sub.json", {k: sub_cfg[k] for k in ("tone", "glossary", "brief", "context") if sub_cfg.get(k)})
    if not dub:
        pack["cues"] = [{"start": c["start"], "end": c["end"], "text": c.get("vi", ""), "y": c.get("y")} for c in proj.get("sub_only", []) if c.get("vi")]
        return pack
    takes, req = [], []
    dcfg = proj.get("dub_cfg") or {}
    pack.update(pace=dcfg.get("pace") or "normal", orig="under" if dcfg.get("orig_mode") == "under" else "replace")
    for ln in proj["lines"]:
        clip, i = here / ln["clip"], len(takes)
        if not clip.is_file():
            continue
        _link(clip, d / f"take_{i:03d}.wav")
        a = float(ln["start"])
        takes.append({"text": ln["vi"], "d": ln["d"], "score": ln.get("score") if ln.get("score") is not None else 1.0,
                      "subs": [{**c, "start": round(c["start"] - a, 3), "end": round(c["end"] - a, 3)} for c in ln.get("subs", [])]})
        end = max(a + 0.2, float((ln.get("src") or [0, a + ln["d"]])[1]))
        pack["lines"].append({"start": a, "end": end, "original": ln.get("zh") or ln.get("asr") or "", "text": ln["vi"], "take": i,
                              "voice": voices.get(str(ln.get("voice")).lower(), ""), "off": bool(ln.get("muted")), "score": takes[-1]["score"]})
        if not ln.get("muted"):
            req.append({"clip": "pic", "start": a + lens["intro"], "end": end + lens["intro"], "text": ln["vi"], "take": {"dir": str(d), "i": i}})
    _write(d / "takes.json", {"takes": takes})
    if req:
        pack["dub"] = compose(d, {"voice": "", "pace": pack["pace"], "orig": pack["orig"], "lines": req,
                                  "clips": [{"id": "pic", "start": lens["intro"], "duration": m["dur"], "speed": 1, "stems": {"dir": str(d), "a": 0, "b": m["dur"]}}]})
    return pack
