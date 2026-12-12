"""Giọng đọc + khớp nhịp cho video giải toán hoạt họa (P1.5 của docs/math-video-plan.md).

kịch bản (mathscript) + cảnh MathFX đã biên dịch (mathtok.compile_script)
  -> lines(): lời đọc theo từng trạng thái (đề + câu mở 1 lượt liền, câu thử thách trước đếm ngược, câu dẫn sau "Hết
     giờ!", từng bước, thử lại, câu kết)
  -> read(): đọc bằng OmniVoice (dub.VoiceStudio, như Toán tư duy), cắt lặng đầu / cuối, nhớ file theo (giọng, câu)
  -> timed(): đặt `at` / `hold` từng trạng thái THEO độ dài giọng (hình chuyển lúc bắt đầu nói câu của bước đó, giữ
     tới khi nói xong) + `countdown` (đếm ngược + "Hết giờ!" do mathfx.js vẽ)
  -> mix(): ghép giọng + tiếng pop / tích tắc / chuông / ding thành 1 file wav cho mathvid.render(audio=).

Đổi giọng = đọc lại, cảnh dựng lại theo độ dài mới; đề không đổi (mã đề, linear.code).
"""
from __future__ import annotations

import re

import copy
import hashlib
import random
import wave
from pathlib import Path

import numpy as np

from . import render, script

RATE = 4.7                # âm tiết / giây (như studio.RATE)
GAP = 0.3                 # lặng giữa 2 lượt đọc
FIRST = 0.4               # trạng thái đầu hiện lúc
VOICE0 = 0.5              # giọng vào lúc
TIMEUP = 0.9              # màn "Hết giờ!" (mathfx.js TIMEUP) — giọng vào khi đã tắt hẳn
TAIL = 1.2                # giữ khung cuối sau câu kết
NUMBERLINE = 2.2        # giây cho trục số tập nghiệm (mathfx.js NL.set[1] 1,5 s + nhìn)
LEAD_IN = 0.15            # hình bắt đầu chuyển trước khi giọng đọc tới biểu thức mới chút ít
DEFAULT_VOICE = {"name": "dy-made-nu", "instruct": "female, young adult, moderate pitch", "seed": 21}


class AudioError(RuntimeError):
    pass


def lines(sc: dict, scene: dict, seed: int = 0) -> dict:
    """{"by": {state_id: lời}, "outro": lời, "countdown": giây | 0, "after": state_id đếm ngược ngay sau}.
    Câu mở + đề đọc 1 lượt (giọng liền mạch). Câu dẫn chọn tất định theo seed (cùng mã đề = cùng lời)."""
    rng = random.Random(seed)
    steps = {s["id"]: s for s in (sc.get("scenes") or [{}])[0].get("steps") or []}
    chk = (sc.get("scenes") or [{}])[0].get("check") or {}
    cd = (sc.get("options") or {}).get("countdown") or {}
    sec = int(cd.get("sec") or 3) if cd.get("on", True) else 0
    by = {}
    ids = [s["id"] for s in scene["states"]]
    for k, sid in enumerate(ids):
        if sid == "check":
            by[sid] = chk.get("say", "") or "Thử lại: thay vào đề, hai vế bằng nhau. Chuẩn!"
        else:
            by[sid] = (steps.get(sid) or {}).get("say", "") or _fallback(
                dict(steps.get(sid) or {}, label=scene["states"][k].get("label") or ""), k)
    first = ids[0]
    hook = (sc.get("hook") or "").strip()
    if hook:
        by[first] = f"{hook} {by[first]}".strip()
    lead = {}
    after = cd.get("after") if cd.get("after") in ids[:-1] else first     # "Tìm chỗ sai": đếm ngược sau lời giải sai
    if sec and len(ids) > 1:
        tease = cd.get("tease") or rng.choice(script.TEASE[3 if sec == 3 else 0])
        by[after] = f"{by[after]} {tease}".strip()
        nxt = ids[ids.index(after) + 1]
        lead[nxt] = cd.get("lead") or rng.choice(script.AFTER)
        by[nxt] = f"{lead[nxt]} {by[nxt]}".strip()
    maths = {sid: (steps.get(sid) or {}).get("math", "") for sid in ids}
    if "check" in ids:
        maths["check"] = ""
    pre = {sid: _pre(by[sid], maths.get(sid, "")) for sid in ids[1:]}
    return {"by": by, "outro": ((sc.get("outro") or {}).get("say") or "").strip(), "countdown": sec,
            "after": after if sec else None, "lead": lead, "pre": pre}


def _pre(say: str, math: str) -> str:
    """Phần đầu câu TRƯỚC khi giọng đọc biểu thức mới của bước (câu dẫn + lời giải thích) — hình chuyển sau phần này
    (người dùng 2026-12-11: "chưa lồng tiếng giải mà đã có hiệu ứng chuyển vế"). Tìm: biểu thức đọc thành lời
    (speak.expr), không có thì sau dấu ":" cuối, không có thì sau dấu phẩy cuối của nửa đầu câu."""
    from .algebra import speak
    low = say.lower()
    if math:
        try:
            e = speak.expr(math).lower()
        except Exception:          # noqa: BLE001
            e = ""
        if e:
            i = low.rfind(e)
            if i > 0:
                return say[:i]
            rw = next((w for w in (" lớn hơn hoặc bằng ", " nhỏ hơn hoặc bằng ", " lớn hơn ", " nhỏ hơn ", " bằng ")
                       if w in e), " bằng ")
            l, _, r = e.partition(rw)
            i = low.rfind(l + rw.rstrip()) if r else -1     # AI đọc rút gọn vế phải: vẫn nhận vế trái + "bằng"
            if i > 0:
                return say[:i]
    i = say.rfind(":")
    if i > 0:
        return say[:i + 1]
    i = say.rfind(",", 0, max(1, len(say) * 2 // 3))
    return say[:i + 1] if i > 0 else ""


def _fallback(st: dict, k: int) -> str:
    """Bước không có lời (lời giải tự gõ ở trang thử): đọc nhãn + biểu thức."""
    from .algebra import speak
    math = st.get("math") or ""
    if not math:
        return ""
    try:
        m = speak.expr(math)
    except Exception:          # noqa: BLE001 — biểu thức lạ: chỉ đọc nhãn
        m = ""
    if k == 0:
        verb = "Giải" if re.search(r"<|>|=", math) else "Rút gọn"
        return f"{verb}: {m}." if m else ""
    if st.get("kind") == "mistake":
        return f"Khoan! Nhiều bạn làm thế này: {m}. Sai rồi!" if m else "Khoan! Nhiều bạn làm thế này. Sai rồi!"
    lab = (st.get("label") or "").strip()
    return f"{lab}: {m}." if lab and m else (f"{m}." if m else lab)


def _key(text: str, voice: str) -> str:
    return hashlib.md5(f"{voice}|{RATE}|{text}".encode("utf-8")).hexdigest()[:16]


def read(texts: list[str], cache: Path, cfg: dict, voice: str = "", on_line=None) -> list[Path | None]:
    """Đọc từng câu (rỗng -> None). Câu đã đọc cùng giọng thì dùng lại file. voice = tên giọng đã lưu, "" = mặc định."""
    from .. import dub, phrasing, progress
    from ..autoio import _ensure_server
    from ..vi_numbers import spoken
    from .studio import _trim
    cache.mkdir(parents=True, exist_ok=True)
    vname = voice or DEFAULT_VOICE["name"]
    files = [cache / f"{_key(t, vname)}.wav" if t else None for t in texts]
    todo = [i for i, f in enumerate(files) if f and not (f.exists() and f.stat().st_size > 2000)]
    if todo:
        dcfg = dict(cfg.get("edit", {}).get("dub", {}) or {})
        if not _ensure_server(dcfg):
            raise AudioError("Máy chủ giọng nói không bật được — xem trang Giọng nói")
        vs = dub.VoiceStudio(dcfg)
        spec = {"name": voice, "fixed": True} if voice else dict(DEFAULT_VOICE)
        vid = vs.ensure_voice(cache, spec)
        for n, i in enumerate(todo):
            progress.check()
            if on_line:
                on_line(n, len(todo), texts[i])
            tmp = files[i].with_suffix(".part.wav")
            vs.speak(texts[i], tmp, phrasing.natural_duration(spoken(texts[i]), RATE), vid, seed=7)
            _trim(tmp)
            tmp.replace(files[i])
    return files


def timed(scene: dict, ln: dict, durs: dict) -> tuple[dict, dict]:
    """Cảnh có `at` / `hold` theo giọng + `countdown`; trả (cảnh, mốc) — mốc: {"say": [(state|outro, giây bắt đầu,
    độ dài)], "states": [(id, at, dur)], "count": giây | None, "sec", "answer": giây | None, "stamps": [giây]}."""
    sc = copy.deepcopy(scene)
    states = sc["states"]
    say, stamps = [], []
    count = None
    t_voice = VOICE0
    for k, s in enumerate(states):
        sid = s["id"]
        d = durs.get(sid, 0.0)
        dur = s.get("dur") if s.get("dur") is not None else 0.9
        if k == 0:
            at = FIRST
            v0 = VOICE0
        else:
            v0 = t_voice
            say_k = ln["by"].get(sid, "")
            pre = (ln.get("pre") or {}).get(sid, "")
            lead = (ln.get("lead") or {}).get(sid, "")
            if d and pre:                                       # hình chuyển khi giọng ĐỌC XONG lời giải thích
                at = v0 + render.pre_time(pre, say_k, d) - LEAD_IN
            else:
                at = v0 + 0.15 * d if d else v0
            at = min(max(at, v0), v0 + max(0.0, d - dur * 0.5))
            la = v0 + (render.pre_time(lead, say_k, d) if d and lead else 0.0)
            s["label_at"] = round(min(max(v0, la - 0.2), at), 3)    # nhãn hiện khi bắt đầu giải thích
        s["at"] = round(at, 3)
        s["dur"] = dur
        if d:
            say.append((sid, v0, d))
        end_voice = v0 + d
        min_hold = 1.0 if s.get("stamp") else 0.25            # bước SAI: đủ thời gian nhìn dấu gạch + SAI
        nxt = max(end_voice + GAP, at + dur + min_hold)
        if s.get("stamp"):
            stamps.append(at + dur * 0.55)
        if (sc.get("numberline") or {}).get("state") == sid:   # trục số tập nghiệm: vẽ xong (~1,5 s) mới sang bước sau
            nxt = max(nxt, at + dur + 0.15 + NUMBERLINE)
        if ln.get("after") == sid and ln.get("countdown"):
            count = max(end_voice + 0.25, at + dur + 0.2)
            nxt = count + ln["countdown"] + TIMEUP + 0.05
        t_voice = nxt
    for k in range(len(states) - 1):                           # hold = khoảng tới trạng thái sau
        s = states[k]
        s["hold"] = round(max(0.0, states[k + 1]["at"] - s["at"] - s["dur"]), 3)
    last = states[-1]
    end = t_voice - GAP
    od = durs.get("_outro", 0.0)
    if od:
        o0 = max(t_voice, last["at"] + last["dur"] + 0.4)
        say.append(("_outro", o0, od))
        end = o0 + od
    last["hold"] = round(max(TAIL, end + TAIL - last["at"] - last["dur"]), 3)
    if count is not None:
        sc["countdown"] = {"at": round(count, 3), "sec": ln["countdown"]}
    ans = None
    ids = [s["id"] for s in states]
    solve = [s for s in states if s["id"] != "check" and not s["id"].startswith("m")]
    if solve:
        a = solve[-1]
        ans = a["at"] + a["dur"]
    total = last["at"] + last["dur"] + last["hold"]
    return sc, {"say": say, "states": [(s["id"], s["at"], s["dur"]) for s in states], "count": count,
                "sec": ln.get("countdown") or 0, "answer": ans, "stamps": stamps, "total": total, "ids": ids}


def mix(tm: dict, files: dict, out: Path, sfx: bool = True) -> None:
    """Ghép giọng (files: state_id / "_outro" -> wav) + tiếng hiệu ứng thành wav mono 44,1 kHz."""
    SR = render.SR
    buf = np.zeros(int(SR * (tm["total"] + 0.6)), np.float32)

    def put(sig, at):
        i = int(at * SR)
        j = min(len(buf), i + len(sig))
        if j > i:
            buf[i:j] += sig[:j - i]
    for sid, at, _d in tm["say"]:
        f = files.get(sid)
        if f:
            put(render.read_audio(f) * 0.95, at)
    if sfx:
        pop = render._pop()
        for sid, at, _d in tm["states"][1:]:
            put(pop, at)
        if tm["count"] is not None:
            tick = render._tone([1500], 0.07, 45, 0.10)
            for k in range(int(tm["sec"])):
                put(tick, tm["count"] + k)
            end = tm["count"] + tm["sec"]
            put(render._tone([1046.5, 1568], 0.45, 7, 0.22), end)
            put(render._tone([784, 1174.7], 0.8, 4.5, 0.22), end + 0.17)
        for at in tm["stamps"]:
            put(render._tone([196, 207.7], 0.35, 9, 0.16), at)          # bước SAI: 2 nốt trầm lệch nhau
        if tm["answer"] is not None:
            put(render._tone([1318.5, 1760, 2637], 1.2, 3.5, 0.22), tm["answer"])
    peak = float(np.abs(buf).max() or 1)
    if peak > 0.98:
        buf *= 0.98 / peak
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((buf * 32767).astype(np.int16).tobytes())


def build(sc: dict, scene: dict, cfg: dict, cache: Path, wav: Path, voice: str = "", sfx: bool = True,
          on_line=None) -> tuple[dict, dict]:
    """Cả bước P1.5: đọc -> canh nhịp -> ghép tiếng. Trả (cảnh đã canh nhịp, mốc)."""
    from .. import dub
    seed = int(((sc.get("source_meta") or {}).get("seed")) or 0)
    ln = lines(sc, scene, seed)
    ids = [s["id"] for s in scene["states"]]
    texts = [ln["by"].get(i, "") for i in ids] + [ln["outro"]]
    files = read(texts, cache, cfg, voice, on_line)
    durs, fmap = {}, {}
    for sid, f in zip(ids + ["_outro"], files):
        if f:
            durs[sid] = dub._duration(f)
            fmap[sid] = f
    out, tm = timed(scene, ln, durs)
    mix(tm, fmap, wav, sfx)
    tm["lines"] = {sid: ln["by"].get(sid, "") for sid in ids} | {"_outro": ln["outro"]}
    return out, tm
