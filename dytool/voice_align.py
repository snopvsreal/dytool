"""Mốc từng từ của 1 đoạn giọng đọc: Whisper nghe lại rồi khớp với CHỮ GỐC (voice_api: "timestamps": true).

Khác subtitles.word_timestamps (chỉ dùng mốc nghe được khi số từ bằng đúng, lệch 1 từ là chia đều cả câu): ở đây so từng âm tiết, từ
nào nghe khớp thì lấy mốc thật, chỗ nghe khác chữ thì chia trong đúng khoảng đó. Trả kèm tỉ lệ khớp để app gọi biết tin được bao nhiêu."""
from __future__ import annotations

import re
import subprocess
from difflib import SequenceMatcher

CJK = ("zh", "yue", "ja")           # viết liền không dấu cách: mỗi chữ là 1 "từ"
_SUB = re.compile(r"\[\[([^\]|\n]{1,120})(?:\|([^\]\n]{1,120}))?\]\]")
_TAG = re.compile(r"\[[^\]\n]{1,40}\]")


def tokens(text: str, lang: str) -> list[str]:
    from .subtitles import _norm_words
    if lang == "vi":
        from .vi_numbers import spoken
        text = spoken(text)
    out = _norm_words(text)
    return [c for w in out for c in w] if lang in CJK else out


def split_words(text: str, lang: str) -> list[tuple[str, list[str]]]:
    """-> [(từ hiện ra, âm tiết sẽ nghe thấy)]. Bỏ [pause 500ms]; [[ETH|i ti hát]] hiện "ETH", nghe "i ti hát"."""
    subs: list[tuple[str, str]] = []

    def keep(m):
        subs.append((m.group(1).strip(), (m.group(2) or m.group(1)).strip()))
        return chr(0xF0000 + len(subs) - 1)
    text = _TAG.sub(" ", _SUB.sub(keep, re.sub("[\U000f0000-\U000fffff]", "", text)))
    back = lambda s, i: re.sub("[\U000f0000-\U000fffff]", lambda m: subs[ord(m.group(0)) - 0xF0000][i], s)
    if lang in CJK:
        # dấu câu dính vào chữ đứng trước; chữ Latin / số viết liền giữ nguyên cụm
        raw = re.findall(r"(?:[A-Za-z0-9]+|[^\s])[^\w\s\U000f0000-\U000fffff]*", text)
    else:
        raw = text.split()
    from .voice_server import _TERM_RE, TERMS         # BTC -> "bi ti xi"
    say = (lambda t: _TERM_RE.sub(lambda m: TERMS[m.group(1)], t)) if lang == "vi" else str
    return [(back(w, 0), tokens(say(back(w, 1)), lang)) for w in raw]


def match(want: list[str], heard: list[tuple[float, float, str]], total: float) -> tuple[list[tuple[float, float]], int]:
    """Mốc cho từng âm tiết cần đọc + số âm tiết khớp. heard = [(bắt đầu, kết thúc, âm tiết nghe được)]."""
    n = len(want)
    if not n:
        return [], 0
    t0, t1 = (heard[0][0], heard[-1][1]) if heard else (0.0, total)
    at: list[tuple[float, float] | None] = [None] * n
    good = 0
    for op, i1, i2, j1, j2 in SequenceMatcher(None, want, [h[2] for h in heard], autojunk=False).get_opcodes():
        if op == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                at[i] = heard[j][:2]
            good += i2 - i1
        elif op == "replace":           # nghe khác chữ (tên riêng, tiếng nước ngoài): đúng khoảng thời gian đó, chia đều
            a, b = heard[j1][0], heard[j2 - 1][1]
            for k, i in enumerate(range(i1, i2)):
                at[i] = (a + (b - a) * k / (i2 - i1), a + (b - a) * (k + 1) / (i2 - i1))
    i = 0
    while i < n:                        # Whisper không nghe ra chữ nào ở đây: chia khoảng trống giữa 2 bên
        if at[i] is not None:
            i += 1
            continue
        k = i
        while k < n and at[k] is None:
            k += 1
        a, b = at[i - 1][1] if i else min(t0, 0.0), at[k][0] if k < n else max(t1, total)
        lo = i
        if b - a < 0.06 * (k - i) and i:        # không có chỗ trống: san sẻ với âm tiết đứng trước
            lo, a = i - 1, at[i - 1][0]
            b = max(b, at[i - 1][1])
        for x in range(lo, k):
            at[x] = (a + (b - a) * (x - lo) / (k - lo), a + (b - a) * (x - lo + 1) / (k - lo))
        i = k
    out, last = [], 0.0
    for a, b in at:                     # luôn đi tới, không ra ngoài đoạn
        a = min(max(a, last), total)
        b = min(max(b, a), total)
        out.append((a, b))
        last = b
    return out, good


def hear(pcm: bytes, rate: int, lang: str) -> list[tuple[float, float, str]]:
    import numpy as np
    from . import subtitles
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0", "-ar", "16000", "-f", "f32le",
                        "pipe:1"], input=pcm, capture_output=True, timeout=120, check=True)
    audio = np.frombuffer(r.stdout, np.float32)
    kw = {"word_timestamps": True, "condition_on_previous_text": False}
    try:
        segs, _ = subtitles._whisper("small").transcribe(audio, language=lang, **kw)
    except ValueError:                  # ngôn ngữ giọng đọc nói được mà Whisper không có mã
        segs, _ = subtitles._whisper("small").transcribe(audio, **kw)
    out = []
    for s in segs:
        for w in s.words or []:
            tk = tokens(w.word, lang)
            for k, t in enumerate(tk):
                out.append((w.start + (w.end - w.start) * k / len(tk), w.start + (w.end - w.start) * (k + 1) / len(tk), t))
    return out


def align(pcm: bytes, rate: int, text: str, lang: str) -> dict:
    """-> {"words": [[từ, bắt đầu, kết thúc]], "segs": [[bắt đầu, kết thúc, dòng phụ đề]], "good", "total"} (giây trong đoạn này)."""
    from .dub import split_cues
    total = len(pcm) / 2 / rate
    ws = split_words(text, lang)
    want = [t for _, tk in ws for t in tk]
    times, good = match(want, hear(pcm, rate, lang), total)
    words, k, last = [], 0, 0.0
    for w, tk in ws:
        a, b = (times[k][0], times[k + len(tk) - 1][1]) if tk else (last, last)     # dấu "–" đứng riêng: không có tiếng
        k, last = k + len(tk), b
        words.append([w, round(a, 3), round(b, 3)])
    segs = []
    for idx in split_cues([w[0] for w in words], [(w[1], w[2]) for w in words]):
        segs.append([words[idx[0]][1], words[idx[-1]][2], ("" if lang in CJK else " ").join(words[i][0] for i in idx).rstrip(",;:，；：")])
    return {"words": words, "segs": segs, "good": good, "total": len(want)}


def join(parts: list[dict], starts: list[float], tempo: float = 1.0) -> dict:
    """Ghép kết quả align() của từng đoạn, dời theo chỗ đoạn đó nằm trong bản ghép. tempo = tốc độ FFmpeg áp sau khi ghép."""
    f = lambda t, s: round((t + s) / tempo, 3)
    total = sum(p["total"] for p in parts)
    return {"words": [[w, f(a, s), f(b, s)] for p, s in zip(parts, starts) for w, a, b in p["words"]],
            "segs": [[f(a, s), f(b, s), x] for p, s in zip(parts, starts) for a, b, x in p["segs"]],
            "matched": round(sum(p["good"] for p in parts) / total, 3) if total else 0.0}
