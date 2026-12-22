"""Tạo phụ đề tiếng Việt: nhận dạng giọng nói (faster-whisper) -> dịch -> file .ass."""

import json
import re
import subprocess
from functools import lru_cache
from pathlib import Path

HASHTAG = re.compile(r"#\S+")


def load_pcm(path: Path, sr: int = 16000, max_s: float = 0):
    """Giải mã audio bằng ffmpeg -> numpy float32 mono (tránh lỗi PyAV của faster-whisper). max_s: chỉ lấy chừng đó giây đầu."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
                        *(["-t", str(max_s)] if max_s else []), "-f", "f32le", "-"], capture_output=True)
    if r.returncode:        # lỗi giữa chừng cũng báo lỗi (không nhận âm thanh cụt — Codex soát 2026-12-05)
        if not r.stdout and Path(path).is_file() and not has_audio(path):   # video không có luồng tiếng: im lặng
            return np.zeros(0, dtype=np.float32)
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return np.frombuffer(r.stdout, dtype=np.float32)


def has_audio(path: Path) -> bool:
    """File có luồng âm thanh không (ffprobe)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return bool(out.strip())


@lru_cache(maxsize=2)
def _whisper(model: str):
    from faster_whisper import WhisperModel
    return WhisperModel(model, device="cpu", compute_type="int8")


def transcribe(video: Path, work: Path, model: str = "small", lang: str = "zh", split: bool = True) -> list[dict]:
    """split=True: cắt câu ngắn để làm phụ đề. split=False: giữ nguyên câu Whisper (dùng cho lồng tiếng)."""
    # Giải mã audio bằng ffmpeg (tránh phụ thuộc phiên bản PyAV của faster-whisper)
    audio = load_pcm(video)
    if audio.size < 16000:
        return []
    # condition_on_previous_text=False: câu trước không dẫn câu sau -> Whisper không rơi vào vòng lặp "不要不要…" (450 chữ
    # trên 1 video thử 2026-12-05, ra phụ đề lặp + lệch giờ)
    segments, _ = _whisper(model).transcribe(audio, language=lang, vad_filter=True, word_timestamps=True,
                                             initial_prompt="以下是普通话的句子。", condition_on_previous_text=False)
    segments = list(segments)
    if split:
        return _split(segments)
    return [{"start": sg.start, "end": sg.end, "text": t} for sg in segments if (t := collapse_repeats(sg.text))]


_REPEAT = re.compile(r"(.{2,8}?)(?:[,，、。 ]*\1){3,}")      # cụm ≥ 2 chữ lặp ≥ 4 lần


def collapse_repeats(text: str) -> str:
    """Whisper đôi khi lặp 1 cụm nhiều lần ("不要,不要,不要,不要…"): còn 2 lần. "哈哈哈" / "好吃好吃" giữ nguyên."""
    return _REPEAT.sub(lambda m: m.group(1) + "，" + m.group(1), text.strip())


def listen(clip: Path) -> tuple[list[tuple[float, float, str]], str, float]:
    """Whisper nghe lại 1 clip giọng đọc tiếng Việt: ([(bắt đầu, kết thúc, từ)], câu nghe được, độ dài clip)."""
    audio = load_pcm(clip)
    segs, _ = _whisper("small").transcribe(audio, language="vi", word_timestamps=True)
    segs = list(segs)
    ws = [(w.start, w.end, w.word.strip()) for sg in segs for w in (sg.words or [])]
    return ws, " ".join(sg.text.strip() for sg in segs).strip(), len(audio) / 16000


def word_timestamps(clip: Path, n_words: int, heard=None) -> list[tuple[float, float]]:
    """Mốc (bắt đầu, kết thúc) của từng từ trong clip giọng đọc tiếng Việt, đúng n_words phần tử.
    Whisper nghe lại clip; số từ không khớp thì nội suy theo vị trí âm tiết trên đoạn có tiếng.
    heard = kết quả listen() đã có (khỏi nghe lại)."""
    import numpy as np
    words, _, total = heard or listen(clip)
    ws = [(a, b) for a, b, _ in words]
    if len(ws) == n_words:
        return ws
    t0, t1 = (ws[0][0], ws[-1][1]) if ws else (0.0, total)
    edges = np.linspace(t0, t1, n_words + 1)
    return [(float(edges[i]), float(edges[i + 1])) for i in range(n_words)]


def _norm_words(text: str) -> list[str]:
    import unicodedata
    t = unicodedata.normalize("NFC", (text or "").lower())
    return re.findall(r"[^\W_]+", t)


def match_score(said: str, heard: str) -> float:
    """Máy nghe lại câu đọc khớp chữ cần đọc bao nhiêu (0..1) — so theo từng âm tiết. Thiếu chữ cuối (cụt chữ) bị
    phạt thêm: câu bị cụt nghe vẫn "gần đúng" nhưng người xem thấy ngay."""
    from difflib import SequenceMatcher
    a, b = _norm_words(said), _norm_words(heard)
    if not a:
        return 1.0
    if not b:
        return 0.0
    r = SequenceMatcher(None, a, b, autojunk=False).ratio()
    tail = a[-2:]
    if tail and not any(w in b[-4:] for w in tail):
        r -= 0.15
    return max(0.0, min(1.0, r))


PUNCT = set("，。！？；、,.!?;")


def _split(segments, max_chars: int = 14) -> list[dict]:
    """Tách câu dài thành các dòng ngắn (≤ max_chars chữ Hán) theo dấu câu, dựa trên mốc thời gian từng từ."""
    out = []
    for seg in segments:
        words = seg.words or []
        if not words:
            if seg.text.strip():
                out.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
            continue
        cur, start = "", words[0].start
        for i, w in enumerate(words):
            cur += w.word
            last = i == len(words) - 1
            if last or w.word.strip()[-1:] in PUNCT or len(cur.strip()) >= max_chars:
                text = cur.strip().strip("".join(PUNCT))
                if text:
                    out.append({"start": start, "end": w.end, "text": text})
                cur = ""
                if not last:
                    start = words[i + 1].start
    return out


def syllables(text: str) -> int:
    """Số âm tiết tiếng Việt ~ số từ cách nhau bởi dấu cách."""
    return len(re.findall(r"[\w']+", text))


def budgets(durations: list[float], rate: float = 4.5) -> list[int]:
    """Số âm tiết tối đa cho mỗi câu = thời lượng (giây) x tốc độ nói tự nhiên (âm tiết/giây)."""
    return [max(2, int(d * rate)) for d in durations]


def translate(lines: list[str], cfg: dict, durations: list[float] | None = None) -> list[str]:
    """Dịch sang tiếng Việt. Nếu có durations (giây), Claude sẽ dịch gọn cho vừa thời lượng để lồng tiếng."""
    if not lines:
        return []
    if cfg.get("translator", "google") == "claude":
        limits = budgets(durations, cfg.get("syllables_per_sec", 4.5)) if durations else None
        return _translate_claude(lines, cfg, limits)
    from deep_translator import GoogleTranslator
    tr = GoogleTranslator(source="zh-CN", target="vi")
    return [t or "" for t in tr.translate_batch(lines)]


def _claude(cfg: dict, prompt: str) -> str:
    """Hỏi AI. Không dùng API key nữa (người dùng yêu cầu): đi qua CLI đăng nhập bằng tài khoản — Claude / Codex /
    Antigravity CLI, chọn ở Tài khoản › AI (ai.py). Tên hàm giữ nguyên cho các chỗ gọi cũ."""
    from . import ai
    return ai.ask(prompt)


TONES = {
    "natural": ("Tự nhiên, gần gũi",
                "Văn nói tự nhiên của người Việt trẻ, gần gũi; được dùng từ đệm (nha, nè, luôn, đó, á…) vừa phải, "
                "tránh văn dịch cứng kiểu “tôi / bạn / của / được” thừa."),
    "funny": ("Hài hước, bắt trend",
              "Giọng hài hước, dí dỏm, có thể dùng cách nói mạng xã hội Việt đang phổ biến, nhưng không tục và không "
              "đổi ý gốc."),
    "story": ("Kể chuyện, thuyết minh", "Giọng người kể chuyện / thuyết minh phim: mạch lạc, cuốn hút, câu liền ý."),
    "formal": ("Rõ ràng, trang trọng", "Câu rõ ràng, chuẩn mực, lịch sự, không dùng tiếng lóng."),
    "review": ("Review TikTok (như cũ)", "Giọng review / thuyết minh TikTok."),
}


def glossary_pairs(text: str) -> list[tuple[str, str]]:
    """Bảng thuật ngữ của kênh: mỗi dòng "中文 = tiếng Việt" (hoặc dấu → / :)."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"\s*(.+?)\s*(?:=|→|->|:)\s*(.+?)\s*$", line)
        if m and m.group(1) and m.group(2):
            out.append((m.group(1)[:40], m.group(2)[:60]))
    return out[:80]


def style_rules(cfg: dict) -> str:
    """Phần thêm vào câu lệnh dịch theo cài đặt kênh: giọng văn (`tone`) + bảng thuật ngữ (`glossary`)."""
    out = []
    tone = TONES.get(str(cfg.get("tone") or "natural"))
    if tone:
        out.append("Giọng văn: " + tone[1])
    pairs = glossary_pairs(cfg.get("glossary", ""))
    if pairs:
        out.append("BẮT BUỘC dịch thống nhất theo bảng thuật ngữ (tên riêng, nhân vật, từ chuyên môn) — gặp từ bên trái "
                   "thì dùng đúng từ bên phải:\n" + "\n".join(f"- {a} = {b}" for a, b in pairs))
    if cfg.get("context"):
        out.append("Mô tả video trên Douyin (để hiểu nội dung): " + " ".join(str(cfg["context"]).split())[:300])
    if cfg.get("brief"):
        out.append("Ghi chú ngữ cảnh của cả video (nhân vật, xưng hô, tên riêng — làm theo):\n" + str(cfg["brief"])[:900])
    return ("\n" + "\n".join(out) + "\n") if out else ""


def make_brief(lines: list[str], asr: list[str] | None, cfg: dict) -> str:
    """Bước 1 của dịch (người dùng 2026-12-02 "dịch sát nghĩa hơn"): AI đọc CẢ video trước — ai nói với ai, xưng hô
    tiếng Việt nên dùng (con vật tự xưng tên "咪" -> "Mi", mẹ / chủ…), tên riêng, giọng điệu, chữ OCR có thể đọc sai.
    Ghi chú này đi kèm mọi câu lệnh dịch / soát / dịch lại 1 câu -> xưng hô thống nhất, hiểu đúng câu ngắn cụt ngữ cảnh.
    Không có AI / lỗi -> ""."""
    if not lines or cfg.get("translator", "claude") != "claude":
        return ""
    rows = [{"zh": l, **({"zh_nghe": a} if a and a != l else {})} for l, a in zip(lines, asr or [""] * len(lines))]
    prompt = (
        "Đây là toàn bộ lời thoại / phụ đề (tiếng Trung, theo thứ tự) của 1 video ngắn Douyin sắp được dịch lồng tiếng "
        "sang tiếng Việt. `zh` là chữ trên video (OCR, có thể sai vài chữ), `zh_nghe` là lời nhận dạng từ giọng nói.\n"
        + (f"Mô tả video: {' '.join(str(cfg['context']).split())[:300]}\n" if cfg.get("context") else "")
        + "Viết GHI CHÚ NGẮN (tối đa 8 gạch đầu dòng, tiếng Việt) cho người dịch:\n"
        "- nội dung video 1 câu;\n- các nhân vật, ai đang nói với ai (vd. con mèo tự nói, người chủ, mẹ…);\n"
        "- xưng hô tiếng Việt nên dùng cho từng nhân vật và giữ nguyên cả video (vd. mèo tự xưng tên “咪” -> “Mi”, "
        "gọi “麻麻” -> “mẹ”);\n- tên riêng / biệt danh và cách dịch;\n"
        "- chữ OCR có vẻ đọc sai và chữ đúng (đối chiếu zh_nghe, ngữ cảnh);\n- giọng điệu (hài, cảm động, kể chuyện…).\n"
        "Chỉ trả về các gạch đầu dòng.\n\n" + json.dumps(rows, ensure_ascii=False))
    try:
        out = _claude(cfg, prompt).strip()
    except Exception as e:      # noqa: BLE001 — ghi chú chỉ để dịch tốt hơn
        print(f"Tóm ngữ cảnh để dịch lỗi: {e}", flush=True)
        return ""
    return "\n".join(l.rstrip() for l in out.splitlines() if l.strip())[:900]


def review_translation(lines: list[str], asr: list[str] | None, texts: list[str], limits: list[int] | None,
                       cfg: dict, speakers: list | None = None) -> list[str]:
    """Bước 3 của dịch: AI soát lại cả bản dịch so với câu gốc — sai nghĩa, lẫn ý câu khác, thiếu ý chính, xưng hô
    không thống nhất, câu cứng kiểu dịch máy, vượt số âm tiết -> sửa. Kết quả lỗi / lệch số câu -> giữ bản dịch cũ."""
    if not lines or cfg.get("translator", "claude") != "claude":
        return texts
    from . import phrasing
    items = []
    for i, (l, t) in enumerate(zip(lines, texts)):
        it = {"id": i, "zh": l, "vi": t}
        if asr and i < len(asr) and asr[i] and asr[i] != l:
            it["zh_nghe"] = asr[i]
        if limits:
            it["max_am_tiet"] = limits[i]
        if speakers and i < len(speakers) and _speaker_tag(speakers[i]):
            it["nguoi_noi"] = _speaker_tag(speakers[i])
        items.append(it)
    prompt = (
        "Bạn là biên tập viên soát bản dịch lồng tiếng video ngắn Douyin (tiếng Trung -> tiếng Việt). Soát TỪNG câu `vi` "
        "so với câu gốc `zh` (và `zh_nghe` nếu có), sửa khi:\n"
        "1. Sai nghĩa, thiếu ý chính, thêm ý không có, hoặc lấy lẫn ý của câu khác — mỗi câu chỉ dịch đúng câu gốc của nó;\n"
        "2. Chữ OCR đọc sai làm hiểu sai — đoán chữ đúng theo ngữ cảnh / lời nghe được;\n"
        "3. Xưng hô, tên riêng không thống nhất cả video (theo ghi chú ngữ cảnh)"
        + ("; xưng hô / tự xưng không hợp giới tính người nói `nguoi_noi`" if speakers else "") + ";\n"
        "3b. Số viết bằng chữ -> đổi sang chữ số; câu có số đọc lên dễ nghe nhầm -> viết lại;\n"
        "4. Câu cứng, kiểu dịch máy — viết lại như người Việt nói;\n"
        + ("5. Vượt `max_am_tiet` âm tiết — rút gọn bằng cách bỏ từ đệm, KHÔNG bỏ ý chính.\n" if limits else "")
        + "Câu đã ổn thì giữ nguyên. " + phrasing.PROMPT_RULES + style_rules(cfg) +
        "\nTrả về mảng JSON các chuỗi `vi` sau khi soát, đúng số câu và thứ tự, không giải thích.\n\n"
        + json.dumps(items, ensure_ascii=False))
    try:
        text = _claude(cfg, prompt)
        res = json.loads(text[text.find("["): text.rfind("]") + 1])
    except Exception as e:      # noqa: BLE001
        print(f"Soát bản dịch lỗi: {e}", flush=True)
        return texts
    if not isinstance(res, list) or len(res) != len(texts):
        return texts
    out = []
    for i, (old, new) in enumerate(zip(texts, res)):
        new = phrasing.fix_commas(" ".join(str(new or "").split())) if str(new or "").strip() else old
        # bản soát dài hơn mà vượt số âm tiết cho phép -> sẽ phải đọc ép / rút gọn lại: giữ bản cũ
        if limits and phrasing.syl(new) > limits[i] and phrasing.syl(new) > phrasing.syl(old):
            new = old
        out.append(new)
    return out


def _translate_claude(lines: list[str], cfg: dict, limits: list[int] | None = None) -> list[str]:
    if limits:
        items = [{"id": i, "zh": l, "max_am_tiet": n} for i, (l, n) in enumerate(zip(lines, limits))]
        prompt = (
            "Bạn dịch thoại video ngắn Douyin sang tiếng Việt để LỒNG TIẾNG. Mỗi câu có giới hạn "
            "`max_am_tiet` (số âm tiết/từ tiếng Việt tối đa) để đọc vừa khít thời lượng câu gốc.\n"
            "- Đúng nghĩa câu gốc trước, rồi mới tự nhiên như người Việt nói, giọng mạng xã hội.\n"
            "- BẮT BUỘC không vượt max_am_tiet; được lược từ đệm, chủ ngữ thừa để vừa — không bỏ ý chính.\n"
            "- Giữ nguyên số lượng và thứ tự câu; hiểu ngữ cảnh cả đoạn.\n" + style_rules(cfg) +
            "Chỉ trả về mảng JSON các chuỗi, không giải thích.\n\n" + json.dumps(items, ensure_ascii=False)
        )
    else:
        prompt = (
            "Dịch các câu thoại tiếng Trung sau sang tiếng Việt tự nhiên, ngắn gọn, hợp làm phụ đề video "
            "mạng xã hội. Giữ nguyên số lượng và thứ tự. Chỉ trả về một mảng JSON các chuỗi.\n" + style_rules(cfg)
            + "\n" + json.dumps(lines, ensure_ascii=False)
        )
    text = _claude(cfg, prompt)
    result = json.loads(text[text.find("["): text.rfind("]") + 1])
    if len(result) != len(lines):
        raise ValueError("Số câu dịch không khớp")
    return [str(x) for x in result]


SPEAKER_RULE = ("`nguoi_noi` = người đang nói câu đó (giới tính + nhân vật thứ mấy, máy nhận theo giọng gốc; câu sẽ "
                "được ĐỌC bằng giọng đúng giới tính này): xưng hô, tự xưng phải hợp giới tính người nói — giọng nữ không "
                "tự xưng \"anh\", giọng nam không tự xưng \"em\" với người nhỏ tuổi hơn… Cùng nhân vật thì xưng hô "
                "thống nhất cả video.\n")


def _speaker_tag(sp) -> str:
    """("female", 1) -> "nữ 2" (nhân vật nữ thứ 2); rank 0 -> "nữ"."""
    g, k = (sp[0], int(sp[1] or 0)) if isinstance(sp, (list, tuple)) else (sp, 0)
    name = "nam" if g == "male" else "nữ" if g == "female" else ""
    return f"{name} {k + 1}" if name and k else name


def translate_utterances(lines: list[str], windows: list[float], cfg: dict,
                         asr: list[str] | None = None, rate: float | None = None,
                         speakers: list | None = None) -> list[str]:
    """Dịch để LỒNG TIẾNG: mỗi lượt nói 1 câu tiếng Việt vừa thời lượng, dấu câu đặt đúng chỗ người Việt nghỉ."""
    from . import phrasing
    if not lines:
        return []
    if cfg.get("translator", "claude") != "claude":
        return translate(lines, cfg, windows)
    items = [{"id": i, "zh": l, "giay": round(w, 2), "max_am_tiet": phrasing.max_syllables(w, rate or phrasing.ARTIC_RATE)}
             for i, (l, w) in enumerate(zip(lines, windows))]
    if asr and any(asr):
        for it, a in zip(items, asr):
            if a:
                it["zh_nghe"] = a
    if speakers:
        for it, sp in zip(items, speakers):
            if _speaker_tag(sp):
                it["nguoi_noi"] = _speaker_tag(sp)
    prompt = (
        "Bạn là biên dịch lồng tiếng video ngắn Douyin sang tiếng Việt (giọng review/thuyết minh TikTok). "
        "Mỗi phần tử là MỘT LƯỢT NÓI liền mạch của nhân vật; dịch ĐÚNG NGHĨA lượt đó (không lấy ý lượt khác, không "
        "thêm ý), thành câu tiếng Việt tự nhiên như người Việt nói, hiểu ngữ cảnh cả đoạn. Lượt gồm nhiều câu ngắn thì "
        "giữ đủ các câu, nối bằng dấu câu. Không vượt `max_am_tiet` âm tiết (để đọc vừa `giay` giây); thiếu chỗ thì "
        "bỏ từ đệm, câu lặp (vd. 好吃好吃好吃 -> “ngon quá”), không bỏ ý chính.\n"
        "`zh` là phụ đề chữ trên video (OCR — thường đúng nhưng có thể sai/thiếu vài chữ); nếu có `zh_nghe` là "
        "lời nói nhận dạng từ giọng (có thể nghe nhầm từ đồng âm). Đối chiếu cả hai để hiểu đúng câu gốc rồi dịch.\n"
        + (SPEAKER_RULE if speakers else "") + "\n"
        + phrasing.PROMPT_RULES + style_rules(cfg) +
        "\n\nGiữ nguyên số lượng và thứ tự. Chỉ trả về mảng JSON các chuỗi.\n\n" + json.dumps(items, ensure_ascii=False)
    )
    text = _claude(cfg, prompt)
    result = json.loads(text[text.find("["): text.rfind("]") + 1])
    if len(result) != len(lines):
        raise ValueError("Số câu dịch không khớp")
    return [phrasing.fix_commas(str(x)) for x in result]


def shorten(text: str, max_syllables: int, cfg: dict) -> str:
    """Rút gọn 1 câu tiếng Việt cho <= max_syllables âm tiết, giữ ý chính."""
    prompt = (
        f"Viết lại câu thoại tiếng Việt sau ngắn hơn, tối đa {max_syllables} âm tiết, giữ ý chính, "
        f"văn nói tự nhiên. Chỉ trả về câu mới, không ngoặc kép, không giải thích.\n{style_rules(cfg)}\n{text}"
    )
    out = _claude(cfg, prompt).strip().strip('"').strip()
    return out or text


# gợi ý khi dịch lại 1 câu trong cửa sổ Xem lại bản edit (editproj.py)
RETRANSLATE_HINTS = {
    "natural": "tự nhiên hơn, đúng kiểu người Việt nói",
    "short": "ngắn gọn hơn hẳn (bớt ít nhất 1/3 số âm tiết)",
    "close": "sát nghĩa câu gốc hơn",
    "funny": "hài hước, dí dỏm hơn",
    "other": "theo cách diễn đạt khác",
}


# âm tiết tiếng Việt không dấu hợp lệ (phụ âm đầu + vần + âm cuối) — chữ Latin KHÔNG khớp là từ nước ngoài / viết tắt
_VI_SYL = re.compile(r"^(b|c|ch|d|g|gh|gi|h|k|kh|l|m|n|ng|ngh|nh|p|ph|qu|r|s|t|th|tr|v|x)?"
                     r"(a|ai|ao|au|ay|e|eo|i|ia|iu|o|oa|oai|oay|oe|oi|u|ua|uay|ue|ui|uo|uoi|uou|uy|uya|uyu|y|ye|yeu|ieu|"
                     r"ie|uye|ua|ue)(c|ch|m|n|ng|nh|p|t)?$")


def foreign_words(texts: list[str]) -> list[str]:
    """Chữ trong câu lồng tiếng mà giọng đọc tiếng Việt dễ đọc sai: từ Latin không phải âm tiết tiếng Việt (Olympic,
    TikTok, game) và chữ viết tắt in hoa (KPI, CEO, AI)."""
    out = []
    for t in texts:
        for w in re.findall(r"[\w'&-]+", t or ""):
            w = w.strip("'&-")
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9'&-]*", w or "") or w.isdigit():
                continue                    # có chữ tiếng Việt có dấu / chỉ là số -> không phải từ nước ngoài
            low = w.lower()
            acr = len(w) >= 2 and w.isupper()
            if (acr or not _VI_SYL.match(low)) and w not in out:
                out.append(w)
    return out[:40]


def pronounce_map(texts: list[str], cfg: dict) -> dict:
    """Cách đọc kiểu người Việt cho từ nước ngoài / viết tắt trong câu lồng tiếng (người dùng 2026-12-04 "lồng tiếng
    thật hay"): {"Olympic": "Ô-lim-pích", "KPI": "ca pê i"}. Chỉ thay chữ GỬI CHO GIỌNG ĐỌC (VoiceStudio.speak), phụ
    đề giữ nguyên. Không có từ nào / không có AI / lỗi -> {}."""
    words = foreign_words(texts)
    if not words or cfg.get("translator", "claude") != "claude":
        return {}
    prompt = (
        "Đây là các từ nước ngoài / viết tắt xuất hiện trong lời lồng tiếng tiếng Việt của 1 video. Giọng đọc máy "
        "(text-to-speech tiếng Việt) sẽ đọc chúng. Với từ nào người Việt hay đọc theo cách riêng (phiên âm kiểu Việt, "
        "đánh vần chữ viết tắt), viết cách đọc bằng chữ tiếng Việt có dấu, các âm tiết cách nhau bằng dấu cách "
        "(vd. Olympic -> \"Ô lim pích\", KPI -> \"ca pê i\", TikTok -> \"tích tóc\", OK -> \"ô kê\"). Từ là tiếng Việt "
        "không dấu hoặc đọc nguyên kiểu tiếng Anh vẫn tự nhiên thì BỎ QUA. Trả về đúng 1 đối tượng JSON "
        "{\"từ\": \"cách đọc\"}, không giải thích.\n"
        + "Câu chứa các từ: " + " / ".join(t for t in texts if any(w in t for w in words))[:1500] + "\n"
        + "Các từ: " + json.dumps(words, ensure_ascii=False))
    try:
        text = _claude(cfg, prompt)
        res = json.loads(text[text.find("{"): text.rfind("}") + 1])
    except Exception as e:      # noqa: BLE001
        print(f"Cách đọc từ nước ngoài lỗi: {e}", flush=True)
        return {}
    out = {}
    for k, v in (res.items() if isinstance(res, dict) else []):
        v = " ".join(str(v or "").replace("-", " ").split())
        # chỉ nhận từ có trong danh sách, cách đọc là chữ (không số / ký hiệu), không dài quá
        if k in words and v and len(v) <= 4 * len(k) + 12 and re.fullmatch(r"[^\W\d_]+( [^\W\d_]+)*", v):
            out[k] = v
    return out


def apply_pronounce(text: str, pron: dict | None) -> str:
    """Thay từ nước ngoài bằng cách đọc (chỉ chữ gửi cho giọng đọc)."""
    if not pron:
        return text
    for k in sorted(pron, key=len, reverse=True):
        text = re.sub(r"(?<![\w])" + re.escape(k) + r"(?![\w])", pron[k], text)
    return text


def retranslate_line(zh: str, asr: str, current: str, max_syl: int, cfg: dict, hint: str = "natural",
                     before: list[tuple[str, str]] | None = None, after: list[tuple[str, str]] | None = None) -> str:
    """Dịch lại ĐÚNG 1 câu lồng tiếng (người dùng bấm Dịch lại ở timeline). Có câu trước / sau làm ngữ cảnh."""
    from . import phrasing
    ctx = []
    for zh0, vi0 in before or []:
        ctx.append(f"(trước) {zh0} -> {vi0}")
    for zh0, vi0 in after or []:
        ctx.append(f"(sau) {zh0} -> {vi0}")
    prompt = (
        "Bạn là biên dịch lồng tiếng video ngắn Douyin sang tiếng Việt. Dịch lại MỘT câu dưới đây "
        f"{RETRANSLATE_HINTS.get(hint, RETRANSLATE_HINTS['natural'])}. Tối đa {max_syl} âm tiết (để đọc vừa thời lượng).\n"
        + phrasing.PROMPT_RULES + style_rules(cfg) +
        ("\nNgữ cảnh:\n" + "\n".join(ctx) + "\n" if ctx else "\n") +
        f"Câu gốc (chữ trên video / phụ đề): {zh}\n" + (f"Lời nghe được: {asr}\n" if asr else "") +
        f"Bản dịch hiện tại (người dùng chưa hài lòng): {current}\n"
        "Chỉ trả về câu tiếng Việt mới, không ngoặc kép, không giải thích."
    )
    out = _claude(cfg, prompt).strip().strip('"').strip()
    out = out.splitlines()[0].strip() if out else ""
    return phrasing.fix_commas(out) if out else current


def pick_highlights(texts: list[str], cfg: dict) -> list[str]:
    """Phụ đề tô màu từ khoá (người dùng 2026-12-02): AI chọn ở mỗi câu 1 cụm 1–3 từ đáng nhấn nhất (cảm xúc, con số,
    điều bất ngờ). Trả danh sách cụm (đã kiểm có thật trong câu). Không có AI / lỗi -> []."""
    lines = [t for t in texts if t and t.strip()]
    if not lines or cfg.get("translator", "claude") != "claude":
        return []
    prompt = (
        "Dưới đây là các câu phụ đề tiếng Việt của 1 video ngắn. Với MỖI câu, chọn 1 cụm 1–3 từ đáng nhấn mạnh nhất "
        "(cảm xúc mạnh, con số, điều bất ngờ, tên con vật / nhân vật chính) để tô màu vàng. Câu bình thường không có gì "
        "đáng nhấn thì để chuỗi rỗng — chỉ khoảng 1/2 số câu có cụm. Cụm phải xuất hiện NGUYÊN VĂN trong câu.\n"
        "Chỉ trả về mảng JSON các chuỗi, đúng số câu, đúng thứ tự.\n\n" + json.dumps(lines, ensure_ascii=False))
    try:
        text = _claude(cfg, prompt)
        res = json.loads(text[text.find("["): text.rfind("]") + 1])
    except Exception as e:      # noqa: BLE001 — tô màu chỉ là phần thêm
        print(f"Chọn từ khoá phụ đề lỗi: {e}", flush=True)
        return []
    out = []
    for line, ph in zip(lines, res if isinstance(res, list) else []):
        ph = _clean(str(ph or "")).strip(_PUNCT + " ")
        if ph and len(ph.split()) <= 4 and ph.lower() in line.lower() and ph.lower() not in (x.lower() for x in out):
            out.append(ph)
    return out[:40]


HIGHLIGHT = "&H28DEFF&"        # vàng (255, 222, 40) — ASS ghi màu theo thứ tự BGR


def _paint(line: str, phrases: list[str]) -> str:
    """Tô vàng các cụm từ khoá trong 1 dòng phụ đề (đã ngắt dòng xong — đo chữ không tính thẻ màu)."""
    if not phrases:
        return line
    spans = []
    low = line.lower()
    for ph in sorted(phrases, key=len, reverse=True):
        for m in re.finditer(r"(?<![^\W_])" + re.escape(ph.lower()) + r"(?![^\W_])", low):
            a, b = m.span()
            if not any(a < y and b > x for x, y in spans):
                spans.append((a, b))
    out, pos = [], 0
    for a, b in sorted(spans):
        out += [line[pos:a], "{\\c" + HIGHLIGHT + "}", line[a:b], "{\\c&HFFFFFF&}"]
        pos = b
    out.append(line[pos:])
    return "".join(out)


# hashtag "kéo lượt xem" không nói gì về video — không dùng làm tiêu đề
GENERIC_TAG = re.compile(r"抖音|上热门|热门|热搜|dou\+?|创作者|创作灵感|伙伴计划|出道计划|计划|流量|推荐|涨粉|小助手|"
                         r"每日一笑|记录生活|日常分享|vlog|fyp|foryou", re.I)


def desc_text(desc: str) -> str:
    """Phần mô tả Douyin cần dịch làm caption: mô tả đã bỏ hashtag. Nhiều video chỉ có hashtag, tiêu đề thật nằm
    trong hashtag (vd. "#橘猫干饭能力有多强 #上桌吃饭的猫 #萌宠出道计划") — trước đây bỏ hết -> caption trống
    (người dùng 2026-12-04: "vài video không dịch được caption"). Khi đó lấy hashtag dài nhất không phải hashtag
    kéo lượt xem."""
    clean = " ".join(HASHTAG.sub("", desc or "").split())
    if clean and re.search(r"\w", clean):
        return clean
    tags = [t.strip(" \t\r\n,，。.!！~") for t in re.split(r"[#\s]+", desc or "")]
    tags = [t for t in tags if len(t) >= 3 and re.search(r"\w", t) and not GENERIC_TAG.search(t)]
    return max(tags, key=len) if tags else ""


def translate_desc(desc: str, cfg: dict) -> str:
    clean = desc_text(desc)
    return translate([clean], cfg)[0] if clean else ""


def _ts(sec: float) -> str:
    cs = int(round(sec * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


FONTS_DIR = Path(__file__).parent / "assets" / "fonts"
DEFAULT_FONT = "Be Vietnam Pro ExtraBold"   # assets/fonts (OFL), FFmpeg nạp qua fontsdir
_FONT_FILES = {"Be Vietnam Pro ExtraBold": "BeVietnamPro-ExtraBold.ttf", "Be Vietnam Pro Bold": "BeVietnamPro-Bold.ttf"}
# chữ nối thường mở đầu vế sau -> ngắt dòng trước chúng đọc tự nhiên hơn
_LEAD = {"thì", "mà", "là", "và", "nhưng", "của", "để", "cho", "với", "khi", "nếu", "vì", "nên", "còn", "hay",
         "hoặc", "rồi", "lại", "cũng", "đã", "đang", "sẽ", "không", "chứ", "như", "ở", "trong", "từ", "bởi"}


_PUNCT = ",;:.!?…\"'()“”"


@lru_cache(maxsize=1)
def _compounds() -> frozenset:
    """Từ nhiều âm tiết (assets/vi_words.txt, từ điển vntk MIT) — để không ngắt dòng giữa 1 từ ghép."""
    f = Path(__file__).parent / "assets" / "vi_words.txt"
    try:
        return frozenset(f.read_text(encoding="utf-8").split("\n"))
    except OSError:
        return frozenset()


def splits_word(words: list[str], j: int) -> bool:
    """Ngắt giữa words[j-1] và words[j] có cắt đôi 1 từ ghép không (vd "bưu | kiện")."""
    import unicodedata
    if j <= 0 or j >= len(words) or words[j - 1][-1] in _PUNCT:
        return False
    comp = _compounds()
    lo = [unicodedata.normalize("NFC", w.strip(_PUNCT).lower()) for w in words[max(0, j - 3): j + 3]]
    k = min(j, 3)                                   # vị trí chỗ ngắt trong lo
    for a in range(max(0, k - 3), k):
        for b in range(k + 1, min(len(lo), a + 4) + 1):
            if " ".join(lo[a:b]) in comp:
                return True
    return False


def _measure(font: str, size: int):
    """Hàm đo độ rộng chữ (px) theo đúng font; không có Pillow / file font thì ước lượng."""
    f = _FONT_FILES.get(font)
    if f and (FONTS_DIR / f).exists():
        try:
            from PIL import ImageFont
            return ImageFont.truetype(str(FONTS_DIR / f), size).getlength
        except Exception:
            pass
    return lambda t: len(t) * size * 0.56


def wrap_line(text: str, max_w: float, measure, max_lines: int = 3, hard_w: float | None = None) -> list[str]:
    """Chia câu thành ít dòng nhất vừa max_w, các dòng dài gần bằng nhau; ưu tiên ngắt sau dấu câu /
    trước chữ nối, tránh dòng chỉ 1 chữ."""
    words = text.split()
    if len(words) < 2 or measure(text) <= max_w:
        return [text]
    space = measure(" ")
    wl = [measure(w) for w in words]
    n = len(words)

    def width(i, j):
        return sum(wl[i:j]) + space * (j - i - 1)

    best = [text]
    for lines in range(2, min(max_lines, n) + 1):
        # quy hoạch động: chia thành `lines` dòng, phạt lệch so với độ dài trung bình + chỗ ngắt xấu
        target = width(0, n) / lines
        inf = float("inf")
        cost = [[inf] * (n + 1) for _ in range(lines + 1)]
        back = [[0] * (n + 1) for _ in range(lines + 1)]
        cost[0][0] = 0.0
        for k in range(1, lines + 1):
            for j in range(k, n + 1):
                for i in range(k - 1, j):
                    if cost[k - 1][i] == inf:
                        continue
                    w = width(i, j)
                    c = ((w - target) / max_w) ** 2 + max(0.0, w - max_w) / max_w * 50
                    if j - i == 1:
                        c += 0.6                       # dòng chỉ 1 chữ
                    if j < n:
                        if words[j - 1][-1] in ",;:.!?…":
                            c -= 0.25                  # ngắt sau dấu câu
                        elif splits_word(words, j):
                            c += 0.8                   # cắt đôi từ ghép
                        elif words[j].lower() in _LEAD:
                            c -= 0.12                  # ngắt trước chữ nối
                    if cost[k - 1][i] + c < cost[k][j]:
                        cost[k][j], back[k][j] = cost[k - 1][i] + c, i
        out, j = [], n
        for k in range(lines, 0, -1):
            i = back[k][j]
            out.append(" ".join(words[i:j]))
            j = i
        best = out[::-1]
        # 2 dòng được lấn vào lề tới hard_w: dễ đọc hơn 3 dòng
        if all(measure(x) <= (hard_w or max_w if lines == 2 else max_w) for x in best):
            break
    return best


def _word_times(seg: dict, text: str) -> list[tuple[float, float]] | None:
    """Mốc từng từ của 1 câu phụ đề (dub.align_subtitles ghi `words`), chỉ khi khớp đúng số từ của chữ hiện ra
    (người dùng sửa chữ ở Xem lại bản edit -> số từ khác -> phụ đề thường)."""
    w = seg.get("words") if isinstance(seg, dict) else None
    if not w or len(w) != len(text.split()):
        return None
    try:
        return [(float(x[0]), float(x[1])) for x in w]
    except (TypeError, ValueError, IndexError):
        return None


def _karaoke_events(lines: list[str], wt: list[tuple[float, float]], t: float, e: float, pos: str) -> list[str]:
    """Phụ đề nhấn từng từ (người dùng 2026-12-04 "video chất lượng cao hơn về mọi mặt"; kiểu phụ đề video ngắn
    hay dùng): cả khối chữ hiện suốt [t, e], từ đang được đọc tô vàng. Mỗi lúc 1 dòng Dialogue — chữ giữ nguyên chỗ
    (chỉ đổi màu, không phóng to: đổi cỡ 1 từ làm cả dòng xô lệch)."""
    toks = [ln.split(" ") for ln in lines]
    n = sum(len(x) for x in toks)

    def text(cur: int) -> str:
        out, k = [], 0
        for ln in toks:
            ws = []
            for w in ln:
                ws.append("{\\c" + HIGHLIGHT + "}" + w + "{\\c&HFFFFFF&}" if k == cur else w)
                k += 1
            out.append(" ".join(ws))
        return "\\N".join(out)

    ev, last = [], t
    marks = [(max(t, min(e, s)), j) for j, (s, _) in enumerate(wt[:n])]
    if marks and marks[0][0] - t >= 0.05:
        ev.append((t, marks[0][0], -1))         # trước từ đầu tiên: chưa tô
        last = marks[0][0]
    for i, (s, j) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else e
        s = max(s, last)
        if end - s >= 0.02:
            ev.append((s, end, j))
            last = end
    if not ev:
        ev = [(t, e, -1)]
    return [f"Dialogue: 0,{_ts(a)},{_ts(b)},Default,,0,0,0,," + pos + text(j) for a, b, j in ev if b > a]


def _clean(text: str) -> str:
    text = text.replace("\n", " ").replace("\\", "/").replace("{", "(").replace("}", ")")
    text = re.sub(r"\s+", " ", text).strip()
    # phụ đề video ngắn không để dấu chấm / phẩy cuối dòng (giữ ? ! …)
    return re.sub(r"(?<![.…])[.,;:]+$", "", text).strip()


def sub_size(width: int, height: int, cfg: dict) -> int:
    pct = float(cfg.get("font_size_pct") or 0.046)
    if pct == 0.040:                        # mặc định cũ (cho Arial) -> cỡ hợp với font đậm
        pct = 0.046
    return round(min(height, width * 16 / 9) * pct)   # video ngang: tính theo khung dọc để chữ không quá to


def feather_px(band: tuple[float, float], width: int, height: int, cfg: dict) -> float:
    """Độ rộng (px) phần mờ dần ở mép trên / dưới dải che sub Trung. Lõi mờ đặc chỉ bằng đúng dải sub Trung;
    chữ Việt 2 dòng căn giữa dải tràn sang phần mờ dần nên không thấy cạnh khung."""
    core = (band[1] - band[0]) * height
    two_lines = 2 * sub_size(width, height, cfg) * 1.25
    return max(core * 0.35, (two_lines - core) / 2 + height * 0.012)


def face_safe_y(video: Path, segments: list[dict], texts: list[str], width: int, height: int,
                cfg: dict) -> list[float | None]:
    """Phụ đề tránh đè mặt người (người dùng 2026-12-04 "phụ đề thật chuẩn"): mỗi câu lấy 2 khung trong lúc câu hiện,
    nhận khuôn mặt (faces.py, YuNet); khối chữ ở chỗ mặc định đè lên mặt (> 20 % diện tích mặt) thì chọn chỗ gần chỗ
    mặc định nhất không đè mặt nào. Trả tâm khối chữ theo tỉ lệ chiều cao (None = giữ chỗ mặc định). Video khác tỉ
    lệ khung xuất (có đệm / cắt) hoặc lỗi -> toàn None."""
    n = len(segments)
    try:
        import cv2
        from . import faces
        cap = cv2.VideoCapture(str(video))
        vw, vh = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if not vw or not vh or abs(vw / vh - width / height) > 0.02:
            cap.release()
            return [None] * n
    except Exception as e:      # noqa: BLE001 — chỉ là phần thêm
        print(f"Phụ đề tránh mặt: không mở được video ({e})", flush=True)
        return [None] * n
    font = cfg.get("font") or DEFAULT_FONT
    if font == "Arial":
        font = DEFAULT_FONT
    size = sub_size(width, height, cfg)
    measure = _measure(font, size)
    max_w = width - 2 * round(width * 0.07)
    margin_v = round(height * cfg.get("margin_v_pct", 0.18))
    band = cfg.get("band")
    out = []
    try:
        for seg, text in zip(segments, texts):
            text = _clean(text)
            a, b = float(seg["start"]), float(seg["end"])
            if not text or b <= a:
                out.append(None)
                continue
            lines = wrap_line(text, max_w, measure, hard_w=width * 0.92)[:2]
            bw = max(measure(x) for x in lines) + size * 0.4
            bh = len(lines) * size * 1.25
            base = (band[0] + band[1]) / 2 * height if band else height - margin_v - bh / 2
            boxes = []
            for t in (a + (b - a) * 0.3, a + (b - a) * 0.75):
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                ok, img = cap.read()
                if not ok:
                    continue
                k = 360 / img.shape[1]
                small = cv2.resize(img, (360, max(1, round(img.shape[0] * k))))
                boxes += [(x * width, y * height, w * width, h * height) for x, y, w, h in faces.detect(small, 0.9)
                          if w * h > 0.004 and 0.8 <= (h * height) / max(1e-6, w * width) <= 2.0]           # mặt quá nhỏ (người ở xa) thì đè cũng không sao
            if not boxes:
                out.append(None)
                continue

            def hits(cy):
                x0, x1, y0, y1 = (width - bw) / 2, (width + bw) / 2, cy - bh / 2, cy + bh / 2
                for fx, fy, fw, fh in boxes:
                    ov = max(0.0, min(x1, fx + fw) - max(x0, fx)) * max(0.0, min(y1, fy + fh) - max(y0, fy))
                    if ov > 0.2 * fw * fh:
                        return True
                return False

            if not hits(base):
                out.append(None)
                continue
            # chỗ thay thế: giữ trong vùng an toàn của Reels / TikTok (không sát nút, chữ mô tả ở đáy, không sát đỉnh)
            cands = sorted((height * f for f in (0.74, 0.66, 0.58, 0.42, 0.32, 0.22)), key=lambda c: abs(c - base))
            pick = next((c for c in cands if not hits(c)), None)
            out.append(round(pick / height, 4) if pick is not None else None)
    finally:
        cap.release()
    return out


def write_ass(segments: list[dict], texts: list[str], path: Path, width: int, height: int, cfg: dict) -> Path:
    """Phụ đề kiểu video ngắn: chữ đậm trắng viền đen + bóng mềm (`style: outline`, mặc định) hoặc hộp nền
    mờ (`style: box`). Tự ngắt dòng cân đối theo độ rộng thật của font; dòng ngắn được giữ đủ lâu để đọc,
    khe hở nhỏ giữa 2 câu được lấp để chữ không nhấp nháy. cfg["band"] = (y1, y2) dải đã làm mờ -> khối
    chữ (1 hay 2 dòng) căn giữa dải."""
    font = cfg.get("font") or DEFAULT_FONT
    if font == "Arial":                     # giá trị mặc định cũ trong config.yaml
        font = DEFAULT_FONT
    size = sub_size(width, height, cfg)
    margin_v = round(height * cfg.get("margin_v_pct", 0.18))
    band = cfg.get("band")
    pos = f"{{\\an5\\pos({width // 2},{round((band[0] + band[1]) / 2 * height)})}}" if band else ""
    margin_h = round(width * 0.07)
    if cfg.get("style", "outline") == "box":
        # BorderStyle=3: hộp nền mờ phía sau chữ, che phần sub cũ còn sót
        look = f"&H00FFFFFF,&H00FFFFFF,&H50000000,&H50000000,0,0,0,0,100,100,0,0,3,{max(3, size // 4)},0"
    else:
        outline, shadow = max(2, round(size * 0.11)), max(1, round(size * 0.06))
        look = f"&H00FFFFFF,&H00FFFFFF,&H00101010,&H8C000000,0,0,0,0,100,100,0.5,0,1,{outline},{shadow}"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{look},2,{margin_h},{margin_h},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    measure = _measure(font, size)
    max_w = width - 2 * margin_h
    karaoke = bool(cfg.get("karaoke"))
    cues = sorted(((float(s["start"]), float(s["end"]), _clean(t), _word_times(s, _clean(t)) if karaoke else None,
                    s.get("y") if isinstance(s, dict) else None)
                   for s, t in zip(segments, texts)), key=lambda c: c[0])
    cues = [c for c in cues if c[2]]
    min_dur = float(cfg.get("min_duration", 0.9))
    phrases = [p for p in (cfg.get("highlights") or []) if isinstance(p, str) and p.strip()]
    events = []
    for i, (a, b, text, wt, y) in enumerate(cues):
        # câu đã dời khỏi khuôn mặt (face_safe_y) -> tâm khối chữ ở y
        p = f"{{\\an5\\pos({width // 2},{round(float(y) * height)})}}" if y is not None else pos
        nxt = cues[i + 1][0] if i + 1 < len(cues) else None
        b = max(b, a + min_dur)                 # dòng ngắn: giữ đủ lâu để kịp đọc
        if nxt is not None:
            if nxt - b < 0.35:                  # khe hở nhỏ: nối liền cho đỡ nháy
                b = nxt
            b = min(b, nxt)                     # không đè câu sau
        if b - a < 0.05:
            continue
        hard_w = width * 0.92
        chunks = [text]
        if len(wrap_line(text, max_w, measure, hard_w=hard_w)) > 2:
            # cần 3 dòng trở lên -> hiện thành nhiều lần, mỗi lần ≤ 2 dòng, chia giờ theo độ dài chữ
            chunks = [_clean(c) for c in wrap_line(text, max_w * 1.8, measure, max_lines=6)]
        total = sum(len(c) for c in chunks)
        t = a
        if wt and sum(len(c.split()) for c in chunks) != len(wt):
            wt = None                           # _clean / ngắt dòng làm lệch số từ -> phụ đề thường
        k0 = 0
        for c in chunks:
            n = len(c.split())
            lines = wrap_line(c, max_w, measure, hard_w=hard_w)
            if wt:
                # chia lần hiện theo mốc từ thật: lần hiện này kết thúc khi từ đầu của lần sau bắt đầu
                e = b if c is chunks[-1] else max(t + 0.05, min(b, wt[k0 + n][0]))
                events += _karaoke_events(lines, wt[k0:k0 + n], t, e, p)
            else:
                e = b if c is chunks[-1] else t + (b - a) * len(c) / total
                events.append(f"Dialogue: 0,{_ts(t)},{_ts(e)},Default,,0,0,0,," + p
                              + "\\N".join(_paint(x, phrases) for x in lines))
            t = e
            k0 += n
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return path


def ensure_fonts(work: Path) -> str:
    """Chép font phụ đề vào work/fonts (FFmpeg chạy trong work -> fontsdir=fonts, khỏi escape đường dẫn)."""
    dst = work / "fonts"
    dst.mkdir(exist_ok=True)
    for f in _FONT_FILES.values():
        src, out = FONTS_DIR / f, dst / f
        if src.exists() and (not out.exists() or out.stat().st_size != src.stat().st_size):
            out.write_bytes(src.read_bytes())
    return "fonts"
