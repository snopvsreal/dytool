"""Phần nghe / dịch / đọc giọng cho dytool Edit — cầu nối TUỲ CHỌN sang dytool (docs/editor-plan.md › Nối với dytool).

edit_app.py KHÔNG import file này: mỗi việc là 1 tiến trình `python -m dytool.edit_ai <việc> <thư mục>` (xong là trả hết RAM /
VRAM, Huỷ = tắt tiến trình; thiếu file này thì trình edit vẫn chạy, chỉ không có các nút đó). Trong thư mục: req.json (vào),
result.json (ra) + file tiếng. Tiến độ in ra stdout, mỗi dòng `@@{"pct": 40, "msg": "…"}`; `@@{"voice": "on" | "off"}` = nhờ
edit_app bật / tắt máy chủ giọng nói (tiến trình `keep` giữ nó sống giữa các việc)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path

from . import portable  # noqa: F401 — nạp gói dytool đặt HF_HOME trước khi nạp model

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "edit" / "ai"
SR = 48000
UNDER = 10 ** (-16 / 20)        # giọng gốc còn nghe nhỏ phía sau lúc đang đọc
BG_DIP = 10 ** (-5 / 20)        # nhạc nền nhỏ xuống lúc đang đọc
NO_SPACE = ("zh", "ja", "th", "yue")


class Fail(RuntimeError):
    """Lỗi hiện thẳng cho người dùng."""


def say(**kw) -> None:
    print("@@" + json.dumps(kw, ensure_ascii=False), flush=True)


def config() -> dict:
    """config.yaml là tuỳ chọn: trình edit chạy được trên máy chưa có cấu hình kênh nào."""
    import yaml
    try:
        return yaml.safe_load((ROOT / "config.yaml").read_text("utf-8-sig")) or {}
    except (OSError, yaml.YAMLError):
        return {}


# ---- nghe --------------------------------------------------------------------------------------------------------------

def _cuda() -> bool:
    """Whisper (CTranslate2) dùng chung thư viện CUDA đi kèm torch. Người dùng chọn chạy CPU ở dytool thì theo."""
    from .services import voice_device
    if voice_device() == "cpu":
        return False
    try:
        import torch
        if not torch.cuda.is_available():
            return False
        lib = str(Path(torch.__file__).parent / "lib")
        os.environ["PATH"] = lib + os.pathsep + os.environ.get("PATH", "")
        if sys.platform == "win32":
            os.add_dll_directory(lib)
        return True
    except Exception:       # noqa: BLE001 — không có card thì nghe bằng CPU
        return False


def _listen(path: Path, lang: str | None, lo: float = 0, hi: float = 100, label: str = "Đang nghe") -> tuple[str, list[dict]]:
    """(ngôn ngữ, [{start, end, text, words: [[a, b, chữ]]}]) — giây tính theo file."""
    import contextlib

    from faster_whisper import WhisperModel

    from . import gpu
    from .subtitles import collapse_repeats, load_pcm
    audio = load_pcm(path)
    if audio.size < 8000:
        return lang or "", []
    total = audio.size / 16000
    last: Exception | None = None
    for dev, ct in ((("cuda", "int8_float32"),) if _cuda() else ()) + (("cpu", "int8"),):
        try:
            with gpu.hold("nghe lời nói") if dev == "cuda" else contextlib.nullcontext():
                say(pct=int(lo), msg="Đang mở model nghe…")
                model = WhisperModel("small", device=dev, compute_type=ct)
                it, info = model.transcribe(audio, language=lang or None, vad_filter=True, word_timestamps=True, condition_on_previous_text=False)
                out = []
                for s in it:
                    say(pct=int(lo + (hi - lo) * min(1, s.end / total)), msg=f"{label} {min(99, int(100 * s.end / total))}%")
                    text = collapse_repeats(s.text)
                    words = [[float(w.start), float(w.end), w.word] for w in (s.words or [])]
                    if text:
                        out.append({"start": words[0][0] if words else s.start, "end": words[-1][1] if words else s.end, "text": text, "words": words})
                del model
                return info.language, out
        except Exception as e:      # noqa: BLE001 — card hết bộ nhớ / lỗi CUDA -> nghe lại bằng CPU
            last = e
            print("nghe bằng", dev, "lỗi:", e, flush=True)
    raise Fail(f"Không nghe được tiếng trong đoạn này: {last}")


def cues(segs: list[dict], lang: str, max_words: int) -> list[dict]:
    """Cụm phụ đề ngắn theo mốc từng từ. Tiếng Việt: không cắt đôi từ ghép / con số (dub.split_cues)."""
    from .dub import _break_cost, split_cues
    from .subtitles import PUNCT
    out: list[dict] = []
    for s in segs:
        words = [(a, b, w.strip()) for a, b, w in s["words"] if w.strip()]
        if not words:
            out.append({"start": s["start"], "end": s["end"], "text": s["text"]})
            continue
        if lang in NO_SPACE:
            cur: list = []
            for w in words:
                cur.append(w)
                if w[2][-1] in PUNCT or len("".join(x[2] for x in cur)) >= max_words * 2:
                    out.append({"start": cur[0][0], "end": cur[-1][1], "text": "".join(x[2] for x in cur).strip("，。、,. ")})
                    cur = []
            if cur:
                out.append({"start": cur[0][0], "end": cur[-1][1], "text": "".join(x[2] for x in cur).strip("，。、,. ")})
            continue
        # dấu câu Whisper tách rời thì dính vào từ trước
        ws: list = []
        for a, b, w in words:
            if ws and not any(c.isalnum() for c in w):
                ws[-1] = (ws[-1][0], b, ws[-1][2] + w)
            else:
                ws.append((a, b, w))
        groups = split_cues([w for _, _, w in ws], [(a, b) for a, b, _ in ws], max_chars=max(12, max_words * 6), target=max(8, int(max_words * 4.4)))
        for g in groups:
            while g:
                # từ ngắn thì cụm vẫn dài hơn số từ người dùng chọn: cắt tiếp ở chỗ đẹp nhất (sau dấu phẩy…), không để lẻ 1 từ
                k = len(g)
                if k > max_words:
                    k = min(range(1, max_words + 1), key=lambda j: (_break_cost([ws[i][2] for i in g], j) + abs(j - min(max_words, len(g) / 2)) * 0.5
                                                                    + (4 if j < 2 or len(g) - j < 2 else 0)))
                part, g = g[:k], g[k:]
                out.append({"start": ws[part[0]][0], "end": ws[part[-1]][1], "text": " ".join(ws[i][2] for i in part)})
    return [c for c in out if c["text"].strip()]


def turns(segs: list[dict], lang: str, max_gap: float = 0.35, max_len: float = 10.0) -> list[dict]:
    """Gom câu liền nhau thành 1 lượt đọc (1 hơi), như dub.group_utterances nhưng giữ dấu cách."""
    sep = "" if lang in NO_SPACE else " "
    out: list[dict] = []
    for s in segs:
        if out and s["start"] - out[-1]["end"] < max_gap and s["end"] - out[-1]["start"] <= max_len:
            out[-1]["end"] = s["end"]
            out[-1]["text"] += sep + s["text"]
        else:
            out.append({"start": s["start"], "end": s["end"], "text": s["text"]})
    return out


def op_listen(work: Path, req: dict) -> dict:
    """req: clips [{id, file}], lang, mode "cues" | "turns", words."""
    lang, out = str(req.get("lang") or ""), []
    n = len(req["clips"])
    for i, c in enumerate(req["clips"]):
        found, segs = _listen(Path(c["file"]), lang, 100 * i / n, 100 * (i + 1) / n, "Đang nghe" if n == 1 else f"Đang nghe đoạn {i + 1}/{n}:")
        lang = lang or found                    # các đoạn cùng 1 video: theo ngôn ngữ đoạn đầu
        rows = cues(segs, lang, int(req.get("words") or 5)) if req.get("mode") == "cues" else turns(segs, lang)
        out += [{"clip": c["id"], "start": round(r["start"], 3), "end": round(r["end"], 3), "text": r["text"].strip()} for r in rows]
    return {"lang": lang, "lines": out}


# ---- dịch --------------------------------------------------------------------------------------------------------------

LANG_NAMES = {"vi": "tiếng Việt", "en": "tiếng Anh", "zh": "tiếng Trung", "zh-Hant": "tiếng Trung phồn thể", "ja": "tiếng Nhật", "ko": "tiếng Hàn",
              "fr": "tiếng Pháp", "de": "tiếng Đức", "es": "tiếng Tây Ban Nha", "ru": "tiếng Nga", "th": "tiếng Thái", "id": "tiếng Indonesia"}


def _wording(req: dict) -> dict:
    """Cách dịch của video (gói dytool gửi sang: xưng hô, tên riêng) hoặc của kênh."""
    from . import edit_link
    sub = Path(req["pack"]) / "sub.json" if req.get("pack") else None
    if sub and sub.is_file():
        return json.loads(sub.read_text("utf-8"))
    return edit_link.wording(req["channel"]) if req.get("channel") else {"tone": "natural"}


def _ask_ai(texts: list[str], windows: list[float] | None, target: str, pace: str, rules: str = "") -> list[str]:
    from . import ai, phrasing
    from .dub import PACES
    rate = PACES.get(pace, PACES["normal"])["rate"]
    items = [{"id": i, "goc": t, **({"max_am_tiet": phrasing.max_syllables(windows[i], rate)} if windows else {})} for i, t in enumerate(texts)]
    name = LANG_NAMES.get(target, target)
    head = (f"Bạn dịch lời nói trong video sang {name} để " + ("ĐỌC LỒNG TIẾNG" if windows else "làm PHỤ ĐỀ") + ". `goc` do máy nghe nên có thể sai vài chữ: "
            "hiểu theo ngữ cảnh cả đoạn rồi dịch đúng nghĩa từng phần tử, văn nói tự nhiên, không thêm ý, không lấy ý phần tử khác.\n")
    if windows:
        head += "Không vượt `max_am_tiet` âm tiết để đọc vừa thời lượng; thiếu chỗ thì bỏ từ đệm, không bỏ ý chính.\n" + (phrasing.PROMPT_RULES if target == "vi" else "")
    prompt = head + rules + "\nGiữ nguyên số lượng và thứ tự. Chỉ trả về mảng JSON các chuỗi.\n\n" + json.dumps(items, ensure_ascii=False)
    text = ai.ask(prompt)
    got = json.loads(text[text.find("["): text.rfind("]") + 1])
    if len(got) != len(texts):
        raise ValueError("số câu không khớp")
    out = [str(x.get("text") or x.get("dich") or "") if isinstance(x, dict) else str(x) for x in got]
    return [phrasing.fix_commas(x) for x in out] if windows and target == "vi" else out


def translate(texts: list[str], windows: list[float] | None, target: str = "vi", source: str = "", pace: str = "normal", wording: dict | None = None) -> tuple[list[str], str]:
    """-> (bản dịch, "ai" | "google"). AI = CLI người dùng đã đăng nhập ở dytool; chưa có / lỗi thì Google Dịch."""
    from . import ai
    from .subtitles import style_rules
    if not texts:
        return [], "ai"
    rules = style_rules(wording) if wording and target == "vi" else ""
    if ai.ready():
        try:
            out: list[str] = []
            for i in range(0, len(texts), 60):
                say(pct=int(10 + 85 * i / len(texts)), msg=f"AI đang dịch {len(texts)} câu…")
                out += _ask_ai(texts[i:i + 60], windows[i:i + 60] if windows else None, target, pace, rules)
            return out, "ai"
        except Exception as e:      # noqa: BLE001 — AI hết lượt / trả sai dạng: vẫn phải có bản dịch để sửa tay
            print("AI dịch lỗi, chuyển Google:", e, flush=True)
    from .keywords import _google
    out = []
    for i, t in enumerate(texts):
        say(pct=int(10 + 85 * i / len(texts)), msg=f"Đang dịch câu {i + 1}/{len(texts)}")
        for lan in (1, 2, 3):
            try:
                out.append(_google(t, sl=(source or "auto").replace("zh-Hant", "zh-TW"), tl={"zh": "zh-CN", "zh-Hant": "zh-TW"}.get(target, target)))
                break
            except Exception as e:      # noqa: BLE001 — mạng chập chờn
                if lan == 3:
                    raise Fail(("AI và Google Dịch đều" if ai.ready() else "Google Dịch") + " không trả lời. Kiểm tra mạng rồi thử lại, hoặc tự gõ lời.") from e
                time.sleep(2 * lan)
    return out, "google"


def op_translate(work: Path, req: dict) -> dict:
    say(pct=5, msg="Đang dịch…")
    texts, by = translate([str(t) for t in req["texts"]], req.get("windows"), req.get("target") or "vi", req.get("source") or "", req.get("pace") or "normal", _wording(req))
    return {"texts": texts, "by": by}


# ---- giọng -------------------------------------------------------------------------------------------------------------

def voices() -> list[dict]:
    """Giọng đã lưu của người dùng, rồi các giọng tiếng Việt có sẵn (dùng lần đầu thì thêm vào Giọng đã lưu)."""
    from . import voice_presets, vs_api
    from .voice_server import DATA as VDATA
    try:
        saved = vs_api.profiles(config())
    except vs_api.VSError:
        saved = []
    out, have = [], set()
    for p in saved:
        pid = str(p.get("id") or "")
        wav = VDATA / "profiles" / f"{pid}.wav"
        raw = p.get("name") or pid
        auto = re.match(r"dy-(nam|nu)(\d?)-[0-9a-f]{6}$", raw)         # giọng dytool tự thiết kế cho kênh chưa chọn giọng
        out.append({"key": "p:" + pid, "raw": raw, "name": f"{'Nam' if auto[1] == 'nam' else 'Nữ'} tự động {auto[2]}".strip() if auto else raw,
                    "note": " · ".join((p.get("instruct") or "").split(" · ")[1:]) or "Giọng của bạn", "sample": str(wav) if wav.is_file() else ""})
        have.add((p.get("name") or "").lower())
    for v in voice_presets.catalog():
        if v["name"].lower() not in have:
            out.append({"key": "s:" + v["key"], "name": v["name"].split(" (")[0],
                        "note": " · ".join(x for x in ("Nữ" if v["gender"] == "female" else "Nam", v["region"], v["style"]) if x), "sample": str(v["file"])})
    return out


def op_voices(work: Path, req: dict) -> dict:
    return {"voices": voices()}


def _voice_ready(cfg: dict, pct: float) -> None:
    """Nhờ edit_app bật máy chủ giọng nói rồi chờ model nạp xong."""
    import httpx

    from . import services
    if services.vs_state(cfg) == "off" and not services.vs_model_ready():
        raise Fail("Máy chưa có model giọng nói. Mở dytool › Giọng nói để tải (3,3 GB, 1 lần).")
    say(voice="on")
    t0, seen = time.time(), time.time()
    while True:
        try:
            m = httpx.get(services.vs_api(cfg) + "/model/status", timeout=5).json()
            seen = time.time()
            if m.get("loaded"):
                return
            if m.get("state") == "error":
                raise Fail(f"Máy chủ giọng nói không nạp được model: {m.get('error')}")
        except (httpx.HTTPError, ValueError):
            if time.time() - seen > 120:
                raise Fail("Máy chủ giọng nói không bật lên được (xem dytool › Giọng nói › Máy chủ).") from None
        if time.time() - t0 > 420:
            raise Fail("Máy chủ giọng nói nạp model quá lâu.")
        say(pct=int(pct), msg=f"Đang mở giọng đọc… {int(time.time() - t0)} giây")
        time.sleep(1)


def _pick_voice(vs, cfg: dict, key: str) -> str:
    from . import voice_presets, vs_api
    kind, _, val = key.partition(":")
    if kind == "s":
        v = voice_presets.get(val)
        if not v:
            raise Fail("Không có giọng này.")
        voice_presets.import_voices(cfg, [val])
        return v["name"]
    for p in vs_api.profiles(cfg):
        if str(p.get("id")) == val:
            return p.get("name") or val
    raise Fail("Giọng này không còn trong Giọng đã lưu. Chọn giọng khác.")


def _voice_name(cfg: dict, key: str, seen: dict) -> str:
    """Tên giọng theo mã, không cần bật máy chủ giọng nói."""
    from . import voice_presets, vs_api
    if key not in seen:
        kind, _, val = key.partition(":")
        if kind == "s":
            seen[key] = (voice_presets.get(val) or {}).get("name") or key
        else:
            seen[key] = next((p.get("name") or val for p in vs_api.profiles(cfg) if str(p.get("id")) == val), key)
    return seen[key]


def _dub_cfg(cfg: dict, pace: str) -> dict:
    from . import ai
    d = dict((cfg.get("edit") or {}).get("dub") or {})
    return {"api": d.get("api") or "", "model": d.get("model") or "omnivoice", "language": "vi", "voice_seed": 42, "num_step": d.get("num_step") or 32,
            "pace": pace, "max_shorten": 2 if ai.ready() else 0}


def _pcm(path: Path, ch: int = 1, a: float = 0, b: float = 0):
    """a, b: chỉ lấy khúc này (giây); b = 0 là tới hết file."""
    import subprocess

    import numpy as np
    r = subprocess.run(["ffmpeg", "-loglevel", "error", *(["-ss", f"{a:.4f}", "-t", f"{b - a:.4f}"] if b else []), "-i", str(path), "-vn", "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise Fail("Không đọc được file tiếng.")
    return np.frombuffer(r.stdout, dtype=np.float32).reshape(-1, ch).copy()


def _wav(path: Path, a) -> None:
    import wave

    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(a.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


def _level(parts: list, target_db: float = -18.0) -> list:
    """Câu to nhỏ khác nhau -> về cùng mức (±8 dB), đỉnh không quá -1 dB."""
    import numpy as np
    out = []
    for a in parts:
        loud = a[np.abs(a) > 0.01]
        rms = float(np.sqrt((loud ** 2).mean())) if loud.size else 0.0
        g = min(2.5, max(0.4, 10 ** (target_db / 20) / rms)) if rms else 1.0
        peak = float(np.abs(a).max()) * g if a.size else 0.0
        out.append(a * (g if peak < 0.89 else g * 0.89 / peak))
    return out


def op_speak(work: Path, req: dict) -> dict:
    """Đọc 1 đoạn văn bản. req: voice, text, pace."""
    import numpy as np

    from . import phrasing
    from .dub import PACES, VoiceStudio
    from .vi_numbers import spoken
    from .voicelab import chunks
    cfg = config()
    _voice_ready(cfg, 5)
    d = _dub_cfg(cfg, req.get("pace") or "normal")
    vs = VoiceStudio(d)
    name = _pick_voice(vs, cfg, req["voice"])
    parts = [c for c in chunks(str(req["text"]).strip(), 240) if any(x.isalnum() for x in c)]
    if not parts:
        raise Fail("Chưa có chữ để đọc.")
    rate, out = PACES.get(d["pace"], PACES["normal"])["rate"], []
    for i, t in enumerate(parts):
        say(pct=int(10 + 88 * i / len(parts)), msg="Đang đọc…" if len(parts) == 1 else f"Đang đọc phần {i + 1}/{len(parts)}")
        f = vs.speak(t, work / f"p{i:03d}.wav", phrasing.natural_duration(spoken(t), rate), name)
        out.append(_pcm(f))
        f.unlink(missing_ok=True)
    gap = np.zeros((int(SR * 0.3), 1), np.float32)
    joined = [x for a in _level(out) for x in (a, gap)][:-1]
    _wav(work / "speech.wav", np.concatenate(joined))
    return {"files": ["speech.wav"], "voice": name}


# ---- lồng tiếng --------------------------------------------------------------------------------------------------------

def _stems(clip: Path) -> tuple[Path, Path]:
    """Tách giọng khỏi nhạc nền, nhớ cạnh file đã gửi lên -> lồng tiếng lại không phải tách nữa."""
    from .dub import separate
    v, b = clip.with_name("vocals.wav"), clip.with_name("background.wav")
    if not (v.is_file() and b.is_file()):
        tmp = clip.parent / "sep_tmp"
        try:
            from . import gpu, services
            with gpu.hold("tách giọng"):
                services.free_voice(config())           # máy chủ giọng nói do dytool bật cũng nhường card
                a, c = separate(clip, tmp_dir(tmp))
            shutil.move(a, v)
            shutil.move(c, b)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return v, b


def tmp_dir(p: Path) -> Path:
    shutil.rmtree(p, ignore_errors=True)
    p.mkdir(parents=True)
    return p


def gain_curve(n: int, spans: list[tuple[float, float]], floor: float, fade: float = 0.15):
    """1 ngoài các khoảng, `floor` trong khoảng, mép chuyển dần trong `fade` giây (nằm ngoài khoảng)."""
    import numpy as np
    g = np.ones(n, np.float32)
    f = int(fade * SR)
    for a, b in spans:
        i, j = max(0, int(a * SR)), min(n, int(b * SR))
        if j <= i:
            continue
        g[i:j] = floor
        k = max(0, i - f)
        if i > k:
            g[k:i] = np.minimum(g[k:i], np.linspace(1, floor, f, dtype=np.float32)[f - (i - k):])
        k = min(n, j + f)
        if k > j:
            g[j:k] = np.minimum(g[j:k], np.linspace(floor, 1, f, dtype=np.float32)[:k - j])
    return g


def op_dub(work: Path, req: dict) -> dict:
    """req: clips [{id, file, start, duration, speed}] (start / duration = giây trên dòng thời gian),
    lines [{clip, start, end, text}] (giây trên dòng thời gian), voice, pace, orig "under" | "replace" | "keep".
    Câu có `take` {dir, i} = câu dytool đã đọc sẵn, chưa sửa (edit_link) -> dùng lại; `voice` / `seed` riêng từng câu thì thay giọng chung.
    Đoạn có `stems` {dir, a, b} = tiếng nền / giọng gốc dytool đã tách -> không tách lại. Không câu nào phải đọc thì không bật giọng.
    Trả speech.wav (mọi câu nối nhau) + lines [{i, start, in, out, text, score, subs}] + bed_<k>.wav (tiếng gốc đã nhỏ / bỏ giọng)."""
    import numpy as np

    from . import phrasing
    from .dub import VoiceStudio, pace, read_checked
    cfg = config()
    clips = {c["id"]: c for c in req["clips"]}
    lines = sorted(({**ln, "i": i} for i, ln in enumerate(req["lines"]) if str(ln.get("text") or "").strip()), key=lambda x: x["start"])
    if not lines:
        raise Fail("Chưa có câu nào để đọc.")
    orig = req.get("orig") or "under"
    stems = {}
    if orig != "keep":
        need = [c for c in req["clips"] if not c.get("stems") and not Path(c["file"]).with_name("vocals.wav").is_file()]
        if need:
            say(voice="off")                # card 4 GB: model giọng đọc + Demucs cùng lúc thì hết bộ nhớ
        for k, c in enumerate(req["clips"]):
            if s := c.get("stems"):
                stems[c["id"]] = [(Path(s["dir"]) / f, 2, s["a"], s["b"]) for f in ("vocals.flac", "bg.flac")]
                continue
            say(pct=int(2 + 18 * k / len(req["clips"])), msg="Đang tách giọng khỏi nhạc nền…")
            stems[c["id"]] = [(x, 2) for x in _stems(Path(c["file"]))]
    d = _dub_cfg(cfg, req.get("pace") or "normal")
    p, vs, names, packs = pace(d), None, {}, {}
    total = max(c["start"] + c["duration"] for c in req["clips"])
    cache = DATA / "lines"
    cache.mkdir(parents=True, exist_ok=True)
    done, parts, cursor = [], [], 0.0
    for k, ln in enumerate(lines):
        say(pct=int(25 + 68 * k / len(lines)), msg=f"Đang đọc câu {k + 1}/{len(lines)}")
        start = max(float(ln["start"]), cursor)
        nxt = float(lines[k + 1]["start"]) if k + 1 < len(lines) else total
        window = max(0.6, min(total, nxt + p["drift"]) - start - phrasing.COMMA_PAUSE * 0.5)
        voice, t = ln.get("voice") or req["voice"], ln.get("take")
        seed = [ln["seed"]] if ln.get("seed") else []
        key = "" if t else hashlib.md5(json.dumps([ln["text"], _voice_name(cfg, voice, names), round(window, 2), d, 1, *seed], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        wav, meta = cache / f"{key}.wav", cache / f"{key}.json"
        if t:
            packs.setdefault(t["dir"], json.loads((Path(t["dir"]) / "takes.json").read_text("utf-8"))["takes"])
            r, wav = packs[t["dir"]][t["i"]], Path(t["dir"]) / f"take_{t['i']:03d}.wav"
        elif wav.is_file() and meta.is_file():
            r = json.loads(meta.read_text("utf-8"))
        else:
            if vs is None:
                _voice_ready(cfg, 20)
                vs = VoiceStudio(d)
            r = read_checked(vs, str(ln["text"]).strip(), window, wav, d, {"tone": "natural"}, _pick_voice(vs, cfg, voice), 0.0, seed=ln.get("seed"))
            r = {x: r[x] for x in ("text", "d", "score", "subs")}
            meta.write_text(json.dumps(r, ensure_ascii=False), "utf-8")
        a = _pcm(wav)
        dur = a.shape[0] / SR
        done.append({"i": ln["i"], "clip": ln["clip"], "start": round(start, 3), "dur": dur, "text": r["text"], "score": r["score"],
                     "src": [float(ln["start"]), float(ln["end"])],
                     "subs": [{**s, "start": round(start + s["start"], 3), "end": round(start + s["end"], 3)} for s in r["subs"]]})
        parts.append(a)
        cursor = start + dur + phrasing.COMMA_PAUSE * 0.5
    say(pct=94, msg="Đang ghép tiếng…")
    gap = np.zeros((int(SR * 0.25), 1), np.float32)
    joined, at = [], 0
    for x, a in zip(done, _level(parts)):
        x["in"], x["out"] = round(at / SR, 4), round((at + a.shape[0]) / SR, 4)
        joined += [a, gap]
        at += a.shape[0] + gap.shape[0]
    _wav(work / "speech.wav", np.concatenate(joined))
    files, beds = ["speech.wav"], []
    for k, c in enumerate(req["clips"]):
        if c["id"] not in stems:
            continue
        v, b = (_pcm(*x) for x in stems[c["id"]])
        n = min(len(v), len(b))
        # giây trên dòng thời gian -> giây trong file tiếng của đoạn (đoạn có thể đang đổi tốc độ)
        to = lambda t, c=c: (t - clips[c["id"]]["start"]) * float(c.get("speed") or 1)     # noqa: E731
        said = [(to(x["start"]), to(x["start"] + x["dur"])) for x in done]
        spoke = [(to(x["src"][0]) - 0.1, to(x["src"][1]) + 0.15) for x in done if x["clip"] == c["id"]]
        voice = gain_curve(n, said + spoke, UNDER if orig == "under" else 0.0)
        mix = b[:n] * gain_curve(n, said, BG_DIP, 0.3)[:, None] + v[:n] * voice[:, None]
        _wav(work / f"bed_{k}.wav", mix)
        files.append(f"bed_{k}.wav")
        beds.append({"clip": c["id"], "file": f"bed_{k}.wav"})
    return {"files": files, "lines": done, "beds": beds, "late": round(max(0.0, cursor - total), 2)}


# ---- sửa từng câu / mở video của dytool ------------------------------------------------------------------------------------

def op_again(work: Path, req: dict) -> dict:
    """Dịch lại đúng 1 câu theo gợi ý. req: hint, original, text, window, pace, before / after [[gốc, bản dịch]], pack (cách xưng hô, bảng từ của video)."""
    from . import ai, phrasing
    from .dub import PACES
    from .subtitles import retranslate_line
    if not ai.ready():
        raise Fail("Dịch lại cần AI. Đăng nhập Claude, Codex hoặc Antigravity ở hộp Trợ lý AI, hoặc tự sửa chữ.")
    say(pct=20, msg="AI đang dịch lại câu…")
    cfg = _wording(req)
    rate = PACES.get(req.get("pace") or "normal", PACES["normal"])["rate"]
    text = retranslate_line(req["original"], "", req["text"], phrasing.max_syllables(req["window"], rate), cfg, req["hint"],
                            before=[tuple(x) for x in req["before"]], after=[tuple(x) for x in req["after"]])
    return {"text": text}


def op_open(work: Path, req: dict) -> dict:
    """Mở video của dytool: dựng gói hình + câu lồng tiếng (edit_link.build)."""
    from . import edit_link
    names = {v["raw"].lower(): v["key"] for v in voices() if v.get("raw")}
    try:
        return edit_link.build(req["key"], req["sig"], names, op_dub, say)
    except ValueError as e:
        raise Fail(str(e)) from e


# ---- giữ máy chủ giọng nói ----------------------------------------------------------------------------------------------

def keep() -> None:
    """Đọc lệnh từ stdin ("on" / "off"), in trạng thái. stdin đóng (trình edit thoát) -> thoát -> máy chủ giọng nói mà nó bật tự tắt theo.
    dytool đang mở và đã bật máy chủ thì dùng chung, không bật thêm."""
    from . import services
    cfg = config()

    def idle():
        while True:
            time.sleep(60)
            services.vs_idle_stop(cfg)
    threading.Thread(target=idle, daemon=True).start()
    for ln in sys.stdin:
        cmd = ln.strip()
        if cmd == "on":
            services.vs_touch()
            print(services.start_voicestudio(cfg) if services.vs_state(cfg) != "off" or services.vs_model_ready() else "missing", flush=True)
        elif cmd == "off":
            print("stopped" if services.stop_voicestudio() else "other", flush=True)
    services.stop_voicestudio()


OPS = {"listen": op_listen, "translate": op_translate, "speak": op_speak, "dub": op_dub, "voices": op_voices, "again": op_again, "open": op_open}


def main() -> int:
    for s in (sys.stdout, sys.stderr, sys.stdin):
        s.reconfigure(encoding="utf-8", errors="replace")
    os.chdir(ROOT)
    if sys.argv[1] == "keep":
        keep()
        return 0
    work = Path(sys.argv[2])
    from . import gpu, services
    services.vs_starter = lambda: say(voice="on")
    gpu.me("dytool Edit", True, lambda msg: say(msg=msg))          # người dùng đang ngồi chờ: chen trước bước kế của dytool
    try:
        res = OPS[sys.argv[1]](work, json.loads((work / "req.json").read_text("utf-8")))
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        from .dub import DubError
        (work / "result.json").write_text(json.dumps({"error": str(e) if isinstance(e, (Fail, DubError)) else f"Lỗi khi xử lý: {e}"}, ensure_ascii=False), "utf-8")
        return 1
    (work / "result.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)          # CTranslate2 + torch cùng nạp CUDA: dọn lúc thoát có thể treo
