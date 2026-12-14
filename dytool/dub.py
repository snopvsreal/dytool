"""Lồng tiếng Việt: tách giọng gốc khỏi nhạc nền (Demucs) -> đọc từng câu tiếng Việt bằng VoiceStudio
(API /v1/audio/speech chạy cục bộ) -> co giãn cho khớp thời lượng câu gốc -> trộn với nhạc nền."""

import json
import subprocess
import sys
from pathlib import Path

import httpx


class DubError(RuntimeError):
    pass


# Tốc độ đọc (Cài đặt kênh › Tốc độ đọc). rate = âm tiết / giây dùng để tính bản dịch dài bao nhiêu và đọc bao lâu;
# boost = được đọc nhanh hơn rate tối đa bao nhiêu để vừa khung (ép thời lượng -> model nén cả chỗ nghỉ, nghe dồn);
# drift = giọng được trễ sau hình tối đa bao nhiêu giây. "fast" = cách cũ (tốc độ người đọc TikTok nhanh, 5,3 âm tiết / s
# + ép 1,2 lần) — người dùng 2026-11-27 chê "đọc quá nhanh, dồn, ngắt nghỉ sai chỗ" -> mặc định "normal".
PACES = {"slow": {"rate": 4.4, "boost": 1.0, "drift": 1.0, "label": "Chậm rãi"},
         "normal": {"rate": 4.8, "boost": 1.08, "drift": 0.9, "label": "Vừa"},
         "fast": {"rate": 5.29, "boost": 1.2, "drift": 0.6, "label": "Nhanh (như cũ)"}}


def pace(cfg: dict) -> dict:
    return PACES.get(str(cfg.get("pace") or "normal"), PACES["normal"])


SPEAK_TIMEOUT = 1800       # giây chờ máy chủ đọc 1 lượt nói (CPU laptop có thể vài phút / câu)


def separate(video: Path, work: Path) -> tuple[Path, Path]:
    """Tách thành (giọng nói, nhạc nền) bằng Demucs htdemucs — cùng model VoiceStudio dùng nội bộ."""
    out_dir = work / "sep"
    wav = work / f"{video.stem}_src.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100",
                    str(wav)], check=True)
    base = [sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(out_dir)]
    from .services import voice_device
    if voice_device() == "cpu":            # người dùng chọn chạy lồng tiếng bằng CPU (Cài đặt) -> không đụng card
        base += ["-d", "cpu"]
    # Demucs tự dùng GPU nếu torch có CUDA (bản cài "gpu", máy có card NVIDIA). Lỗi phía GPU (hết VRAM — card 4 GB
    # dùng chung với VoiceStudio, driver…) -> chạy lại bằng CPU thay vì làm hỏng cả video
    from . import gpu
    with gpu.hold("tách giọng"):
        r = subprocess.run(base + [str(wav)], capture_output=True)
    if r.returncode != 0:
        from . import progress
        progress.check()               # bị nút Dừng tắt -> không chạy lại bằng CPU
        err = r.stderr.decode("utf-8", "replace")
        if any(w in err for w in ("CUDA", "cuda", "cuDNN", "out of memory")):
            print("Demucs lỗi trên GPU -> chạy lại bằng CPU", flush=True)
            r = subprocess.run(base + ["-d", "cpu", str(wav)], capture_output=True)
        if r.returncode != 0:
            raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    stem_dir = out_dir / "htdemucs" / wav.stem
    wav.unlink(missing_ok=True)
    return stem_dir / "vocals.wav", stem_dir / "no_vocals.wav"


def _duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return float(out.strip() or 0)


def page_voices(s: dict) -> dict:
    """Giọng nam / nữ của 1 kênh (cài đặt kênh): chọn sẵn trong thư viện VoiceStudio -> dùng đúng giọng đó; không
    thì giọng thiết kế theo mô tả + seed — tên gắn với nội dung mô tả nên đổi mô tả / seed là tự tạo giọng mới."""
    import hashlib
    seed = int(s.get("voice_seed") or 7)
    tag = hashlib.md5(f"{s.get('voice_male', '')}|{s.get('voice_female', '')}|{seed}".encode()).hexdigest()[:6]
    out = {"male": {"name": f"dy-nam-{tag}", "instruct": s.get("voice_male", ""), "seed": seed},
           "female": {"name": f"dy-nu-{tag}", "instruct": s.get("voice_female", ""), "seed": seed + 4}}
    for g in ("male", "female"):
        picked = (s.get(f"voice_{g}_profile") or "").strip()
        if picked:
            out[g] = {"name": picked, "fixed": True}
    # giọng nhân vật thứ 2, 3 mỗi giới (speakers.py): chọn sẵn trong Giọng đã lưu, không thì thiết kế theo mô tả cố định
    # khác giọng chính (OmniVoice instruct chỉ điều khiển giới tính / tuổi / cao độ) + seed riêng
    for key, (instruct, add) in VOICE_VARIANTS.items():
        picked = (s.get(f"voice_{key}_profile") or "").strip()
        if picked:
            out[key] = {"name": picked, "fixed": True}
        else:
            tag2 = hashlib.md5(f"{instruct}|{seed + add}".encode()).hexdigest()[:6]
            out[key] = {"name": f"dy-{'nu' if key.startswith('female') else 'nam'}{key[-1]}-{tag2}",
                        "instruct": instruct, "seed": seed + add}
    return out


# giọng tự thiết kế cho nhân vật phụ (khoá = giới + thứ tự nhân vật; chính = "male" / "female")
VOICE_VARIANTS = {
    "male2": ("male, middle-aged, low pitch", 11),
    "male3": ("male, young adult, high pitch", 23),
    "female2": ("female, middle-aged, moderate pitch", 15),
    "female3": ("female, teenager, high pitch", 27),
}
VOICE_LABELS = {"male": "Nam", "male2": "Nam 2", "male3": "Nam 3",
                "female": "Nữ", "female2": "Nữ 2", "female3": "Nữ 3"}


def voice_key(gender: str, rank: int = 0) -> str:
    """Giới tính + thứ tự nhân vật trong giới đó (0 = nói nhiều nhất) -> khoá giọng trong cfg["voices"]."""
    g = "female" if gender == "female" else "male"
    return g if not rank else f"{g}{min(int(rank), 2) + 1}"


def key_gender(key: str | None) -> str:
    return "female" if str(key or "").startswith("female") else "male"


class VoiceStudio:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        from .services import vs_api
        self.api = vs_api(cfg)
        # máy chủ ở ngay máy này: chết thật thì kết nối đứt ngay (ReadError), không đứng chờ -> chờ đọc rất lâu được.
        # Đọc bằng CPU trên laptop 1 câu có thể quá 5 phút (người dùng 2026-11-27: "không trả lời: timed out")
        self.http = httpx.Client(timeout=httpx.Timeout(SPEAK_TIMEOUT, connect=10.0, write=60.0, pool=60.0))
        self.voice = cfg.get("voice", "dytool-vi")

    def check(self) -> None:
        try:
            self.http.get(self.api + "/health", timeout=5).raise_for_status()
        except httpx.HTTPError as e:
            raise DubError(f"Không kết nối được máy chủ giọng nói tại {self.api}. Bật ở chip Giọng nói trên cùng rồi thử lại.") from e

    def _post_waiting(self, body: dict) -> httpx.Response:
        """Gửi yêu cầu đọc ở luồng phụ, luồng này chờ từng giây: bấm Dừng có tác dụng ngay (không phải đợi máy chủ
        đọc xong), bảng tiến trình hiện đã chờ bao lâu. Bị Dừng thì bỏ mặc yêu cầu — máy chủ đọc nốt rồi thôi."""
        import threading
        import time
        from . import progress
        box: dict = {}

        def go():
            try:
                box["r"] = self.http.post(self.api + "/v1/audio/speech", json=body)
            except BaseException as e:       # noqa: BLE001 — chuyển sang luồng chính
                box["e"] = e
        th = threading.Thread(target=go, daemon=True, name="vs-speak")
        t0 = time.time()
        th.start()
        base = progress.STATE.get("task", {}) or {}
        base = base.get("detail", "") if isinstance(base, dict) else ""
        while th.is_alive():
            th.join(1.0)
            progress.check()
            waited = time.time() - t0
            if waited >= 20 and int(waited) % 5 == 0:
                progress.detail(f"{base} · đang đọc {int(waited)} s" if base else f"đang đọc {int(waited)} s")
        if "e" in box:
            raise box["e"]
        return box["r"]

    def _speech(self, body: dict) -> httpx.Response:
        """POST /v1/audio/speech. Card đồ hoạ lỗi -> máy chủ trả 503 + x-restart rồi tự thoát để chạy lại bằng CPU
        (hoặc chết ngang lúc đọc — kết nối đứt): bật lại máy chủ, chờ nạp model, gửi lại 1 lần.
        Hết giờ chờ (SPEAK_TIMEOUT) KHÔNG phải máy chủ chết mà là đang bận đọc: không gửi lại — câu gửi lại phải xếp
        hàng sau câu cũ vẫn đang đọc (bản 0.5.2 làm vậy -> lỗi "không trả lời: timed out" lần 2)."""
        from . import gpu, services
        for attempt in (0, 1):
            try:
                with gpu.hold("đọc giọng"):
                    # máy chủ bị bước nặng của app kia tắt đi giữa 2 câu -> bật lại, chờ nạp model
                    if attempt or services.vs_state(self.cfg) == "ok":
                        pass
                    else:
                        self._wait_restart(note="Đang bật lại giọng nói…", crashed=False)
                    services.vs_touch()
                    r = self._post_waiting(body)
            except httpx.TimeoutException as e:
                raise DubError(f"Máy chủ giọng nói đọc 1 câu quá {SPEAK_TIMEOUT // 60:.0f} phút — máy đọc bằng CPU "
                               "quá chậm. Xem thời gian đọc từng câu ở Nhật ký trang Giọng nói") from e
            except httpx.TransportError as e:
                if attempt:
                    raise DubError(f"Máy chủ giọng nói không trả lời: {e}") from e
                self._wait_restart()
                continue
            if r.status_code == 503 and r.headers.get("x-restart") and not attempt:
                self._wait_restart()
                continue
            return r
        return r

    def _wait_restart(self, timeout: float = 420, note: str = "Card đồ hoạ lỗi — đang khởi động lại giọng nói bằng CPU…",
                      crashed: bool = True) -> None:
        """Chờ máy chủ cũ thoát, bật lại (services), chờ model nạp xong. Không do dytool bật -> chỉ chờ nó lên lại."""
        import time
        from . import progress, services
        progress.detail(note)
        end = time.time() + 20                      # máy chủ tự thoát ~1 s sau khi trả lời
        while crashed and services.vs_ours_running() and time.time() < end:
            progress.check()
            time.sleep(0.5)
        end = time.time() + timeout
        while time.time() < end:
            progress.check()
            r = services.start_voicestudio(self.cfg)
            if r == "remote":
                r = services.vs_state(self.cfg)
            if r == "ok":
                try:
                    m = self.http.get(self.api + "/model/status", timeout=5).json()
                    if m.get("loaded"):
                        return
                    if m.get("state") == "error" and m.get("error"):
                        raise DubError(f"Máy chủ giọng nói không nạp được model: {m['error']}")
                except (httpx.HTTPError, ValueError):
                    pass
            elif r in ("crashed", "missing"):
                raise DubError("Máy chủ giọng nói bật lại không được (xem Nhật ký ở trang Giọng nói)")
            time.sleep(2)
        raise DubError("Máy chủ giọng nói khởi động lại quá lâu")

    REF_TEXT = ("Xin chào các bạn, hôm nay mình sẽ kể cho các bạn nghe một câu chuyện rất thú vị. "
                "Nhớ theo dõi đến cuối video nhé.")

    def voice_spec(self, gender: str | None) -> dict:
        """Chọn cấu hình giọng theo giới tính (voices.male / voices.female), không có thì dùng giọng chung."""
        voices = self.cfg.get("voices") or {}
        if gender in voices:
            return voices[gender]
        if gender and gender not in ("male", "female"):
            # khoá nhân vật phụ ("male2"…) nhưng cấu hình cũ chưa có -> giọng thiết kế sẵn, không có nữa thì giọng chính
            base = key_gender(gender)
            if gender in VOICE_VARIANTS:
                instruct, add = VOICE_VARIANTS[gender]
                import hashlib
                seed = int(self.cfg.get("voice_seed") or 7) + add
                tag = hashlib.md5(f"{instruct}|{seed}".encode()).hexdigest()[:6]
                return {"name": f"dy-{'nu' if base == 'female' else 'nam'}{gender[-1]}-{tag}", "instruct": instruct,
                        "seed": seed}
            if base in voices:
                return voices[base]
        return {"name": self.cfg.get("voice", "dytool-vi"), "instruct": self.cfg.get("voice_instruct", ""),
                "seed": self.cfg.get("voice_seed", 42), "ref_audio": self.cfg.get("voice_ref_audio", ""),
                "ref_text": self.cfg.get("voice_ref_text", "")}

    def ensure_voice(self, work: Path, spec: dict) -> str:
        """Đảm bảo có voice profile cố định. Không có giọng mẫu thì OmniVoice sinh giọng NGẪU NHIÊN mỗi lần gọi
        -> mỗi câu một giọng. Nên: tạo 1 câu mẫu (thiết kế theo instruct + seed cố định, hoặc file giọng của bạn)
        rồi clone giọng đó cho mọi câu."""
        name = spec["name"]
        profiles = self.http.get(self.api + "/profiles").json()
        profiles = profiles.get("profiles", profiles) if isinstance(profiles, dict) else profiles
        if any(p.get("name", "").lower() == name.lower() or p.get("id") == name for p in profiles):
            return name
        if spec.get("fixed"):        # giọng chọn sẵn trong thư viện (Cài đặt kênh) đã bị xoá -> không tự sinh giọng khác
            raise DubError(f"Giọng '{name}' không còn trong Giọng đã lưu: chọn giọng khác ở Cài đặt kênh › Edit & lồng tiếng")
        ref_path = spec.get("ref_audio")          # file giọng mẫu của bạn (tuỳ chọn, cần có quyền dùng giọng)
        ref_text = spec.get("ref_text", "")
        if not ref_path:
            ref_text = self.REF_TEXT
            body = {"model": self.cfg.get("model", "omnivoice"), "voice": "default", "input": ref_text,
                    "language": "vi", "seed": int(spec.get("seed", 42)), "response_format": "wav"}
            if spec.get("instruct"):
                body["instructions"] = spec["instruct"]
            r = self._speech(body)
            if r.status_code != 200:
                raise DubError(f"Không tạo được giọng mẫu: {r.text[:300]}")
            ref_path = work / f"{name}_ref.wav"
            Path(ref_path).write_bytes(r.content)
        with open(ref_path, "rb") as f:
            r = self.http.post(self.api + "/profiles", data={"name": name, "ref_text": ref_text, "language": "vi",
                                                              "kind": "clone", "instruct": spec.get("instruct", "")},
                               files={"ref_audio": (Path(ref_path).name, f, "audio/wav")})
        if r.status_code >= 300:
            raise DubError(f"Không tạo được voice profile: {r.text[:300]}")
        return name

    def speak(self, text: str, dest: Path, duration: float | None = None, voice: str | None = None,
              seed: int | None = None) -> Path:
        from . import voice_brief
        from .phrasing import with_pauses
        from .vi_numbers import spoken
        # từ nước ngoài / viết tắt -> cách đọc kiểu Việt (subtitles.pronounce_map); số đọc kiểu Việt ("3,5kg" ->
        # "ba phẩy năm ki lô gam"); phụ đề vẫn giữ chữ gốc
        from .subtitles import apply_pronounce
        text = spoken(apply_pronounce(text, self.cfg.get("pron")))
        # giọng có cấu hình "Tạo giọng theo mô tả" đã lưu -> cách ngắt nghỉ / xử lý chữ / tham số đọc đó (bản rút gọn
        # cho lồng tiếng: thời lượng câu bị ép theo video)
        style = voice_brief.style_for(voice or self.voice)
        body = {
            "model": self.cfg.get("model", "omnivoice"),
            "voice": voice or self.voice,
            # nghỉ thật giữa các câu trong lượt nói
            "input": voice_brief.prepare(text, voice_brief.for_dub(style)) if style else with_pauses(text),
            "language": self.cfg.get("language", "vi"),
            "seed": int(seed if seed is not None else self.cfg.get("voice_seed", 42)),
            "response_format": "wav",
        }
        # Truyền thời lượng mong muốn: không có thì OmniVoice ước lượng thiếu cho tiếng Việt -> CỤT CHỮ CUỐI.
        if duration:
            body["duration"] = round(duration, 2)
        if style:
            body.update(voice_brief.gen_params(style))
        if self.cfg.get("num_step"):
            body["num_step"] = int(self.cfg["num_step"])
        r = self._speech(body)
        if r.status_code != 200:
            raise DubError(f"Máy chủ giọng nói lỗi {r.status_code}: {r.text[:300]}")
        raw = dest.with_suffix(".raw.wav")
        raw.write_bytes(r.content)
        # chỉ cắt lặng ĐẦU; đuôi chỉ bỏ phần im lặng hẳn (-60dB) dài hơn 0.15s để giữ âm cuối tắt dần
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af",
                        "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.02,"
                        "areverse,silenceremove=start_periods=1:start_threshold=-60dB:start_silence=0.15,areverse",
                        str(dest)], check=True)
        raw.unlink(missing_ok=True)
        return dest


def group_utterances(segments: list[dict], max_gap: float = 0.35, max_len: float = 10.0) -> list[dict]:
    """Gom các đoạn Whisper liên tiếp thành 1 LƯỢT NÓI để đọc liền một hơi:
    khoảng lặng giữa 2 đoạn < max_gap (người nói chưa dừng) và tổng độ dài <= max_len."""
    utts: list[dict] = []
    for s in segments:
        if utts and s["start"] - utts[-1]["end"] < max_gap and s["end"] - utts[-1]["start"] <= max_len:
            u = utts[-1]
            u["end"] = s["end"]
            u["text"] += s["text"]
            u["asr"] += s.get("asr", "")
            u["parts"].append(s)
        else:
            utts.append({"start": s["start"], "end": s["end"], "text": s["text"], "asr": s.get("asr", ""),
                         "parts": [s]})
    return utts


def make_line(vs: VoiceStudio, text: str, window: float, clip: Path, cfg: dict, sub_cfg: dict,
              voice: str, seed: int | None = None) -> tuple[str, float]:
    """Đọc 1 lượt nói vừa `window` giây mà KHÔNG tua/cắt audio:
    thời lượng tự nhiên (theo số liệu giọng thật) -> cho phép đọc nhanh hơn tối đa max_rate_boost
    (qua tham số duration của VoiceStudio) -> vẫn dài thì nhờ Claude rút gọn rồi đọc lại."""
    from . import phrasing
    from .subtitles import shorten
    from .vi_numbers import spoken
    p = pace(cfg)
    rate, boost = p["rate"], p["boost"]
    for attempt in range(int(cfg.get("max_shorten", 2)) + 1):
        text = phrasing.fix_commas(text)
        nat = phrasing.natural_duration(spoken(text), rate)     # "2024" đọc thành 7 âm tiết
        dur = max(min(nat, window), nat / boost)
        if dur <= window + 0.05 or attempt == int(cfg.get("max_shorten", 2)):
            break
        text = shorten(text, phrasing.max_syllables(window * boost, rate), sub_cfg)
    d = _duration(vs.speak(text, clip, dur, voice, seed=seed))
    return text, d


# tiếng cười / khóc viết thành chữ ("Hu hu hu", "ha ha") — máy đọc lên nghe rất giả: bỏ khỏi câu đọc, giữ giọng gốc
_LAUGH = {"ha", "há", "hà", "haha", "hahaha", "hihi", "hì", "hi", "hí", "hehe", "hê", "hơ", "hu", "huhu", "hức", "hic",
          "hix", "oa", "oaoa", "ư", "ưm", "ừm", "hmm", "hừm", "á", "a", "aa", "ôô", "ối", "ui"}
_LAUGH_ONE = {"haha", "hahaha", "hihi", "hehe", "huhu", "oaoa", "hic", "hix", "hức"}   # 1 chữ cũng là tiếng cười / khóc


def strip_interjections(text: str) -> str:
    """Bỏ chuỗi tiếng cười / khóc ("Hu hu hu, anh sai rồi" -> "Anh sai rồi"; "Hết lạnh rồi, ha ha." -> "Hết lạnh
    rồi."): chuỗi ≥ 2 chữ cảm thán liền nhau, hoặc 1 chữ kiểu "haha". Chữ có nghĩa ("ôi", "ừ", "à") giữ nguyên.
    Cả câu chỉ là cảm thán -> "" (không lồng tiếng, giữ giọng gốc)."""
    import re
    toks = re.findall(r"\S+", text)
    keep, i, cap = [], 0, False
    while i < len(toks):
        j = i
        while j < len(toks) and _bare(toks[j]) in _LAUGH and _bare(toks[j]):
            j += 1
            if toks[j - 1][-1] in ",;:.!?…" and j - i >= 1:
                break
        run = toks[i:j]
        if run and (len(run) >= 2 or _bare(run[0]) in _LAUGH_ONE):
            # dấu kết câu của chuỗi bị bỏ chuyển sang chữ trước nó
            end = run[-1][-1] if run[-1][-1] in ".!?…" else ""
            if keep and end and keep[-1][-1] not in ".!?…":
                keep[-1] = keep[-1].rstrip(",;:") + end
            cap = not keep or keep[-1][-1] in ".!?…"      # chữ sau chuỗi bị bỏ mở đầu câu -> viết hoa
            i = j
            continue
        w = toks[i]
        if cap and w[:1].islower():
            w = w[0].upper() + w[1:]
        cap = False
        keep.append(w)
        i += 1
    return " ".join(keep).strip(" ,;:")


RECHECK_BELOW = 0.8        # máy nghe lại khớp dưới mức này = câu đọc lỗi (sai chữ, nuốt chữ, cụt chữ cuối)
RECHECK_TRIES = 3          # đọc tối đa bấy nhiêu lần (seed khác), giữ bản khớp nhất


def read_checked(vs: VoiceStudio, text: str, window: float, clip: Path, cfg: dict, sub_cfg: dict, voice: str,
                 start: float, seed: int | None = None, recheck: bool = True) -> dict:
    """Đọc 1 câu + Whisper nghe lại (vừa căn phụ đề vừa chấm câu đọc). Khớp kém và `recheck` -> đọc lại bằng seed
    khác, tối đa RECHECK_TRIES lần, giữ bản khớp nhất (người dùng 2026-12-02: "tự đọc lại câu bị lỗi"; 2026-12-04:
    ngưỡng 0,6 -> 0,8, 2 -> 3 lần — câu khớp 63 % từng được giữ). Chữ số ở CẢ 2 phía đổi sang cách đọc (Whisper ghi
    "687", câu đọc là "sáu trăm tám mươi bảy" -> trước đây bị chấm khớp thấp oan).
    Trả {text, d, subs, heard, score, rereads, seed}."""
    from .subtitles import listen, match_score
    from .vi_numbers import spoken
    from . import progress
    base = int(seed if seed is not None else cfg.get("voice_seed", 42))
    best, tmps = None, []
    for k in range(RECHECK_TRIES if recheck else 1):
        s = base + k * 101
        tmp = clip if k == 0 else clip.with_name(f"{clip.stem}_r{k}.wav")
        tmps.append(tmp)
        t, d = make_line(vs, text, window, tmp, cfg, sub_cfg, voice, seed=s)
        heard = listen(tmp)
        score = match_score(spoken(t), spoken(heard[1]))
        cur = {"text": t, "d": d, "heard": heard[1], "score": round(score, 3), "seed": s, "_clip": tmp, "_h": heard}
        if best is None or score > best["score"] + 0.03:
            best = cur
        text = t                # câu đã rút gọn ở lần 1 -> các lần sau đọc đúng câu đó
        if best["score"] >= RECHECK_BELOW:
            break
        if k + 1 < (RECHECK_TRIES if recheck else 1):
            progress.detail(f"câu đọc chưa khớp ({score:.0%}) — đọc lại lần {k + 2}")
    if best["_clip"] != clip:
        best["_clip"].replace(clip)
    for x in tmps:
        if x != clip:
            x.unlink(missing_ok=True)
    best["subs"] = align_subtitles(clip, start, best["text"], heard=best.pop("_h"))
    best.pop("_clip")
    best["rereads"] = k
    return best


# chữ hay đứng TRƯỚC danh từ / động từ nó đi kèm -> cụm không được kết thúc bằng chúng ("một / tâm hồn")
_NO_END = {"một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín", "mười", "mươi", "trăm", "nghìn", "ngàn",
           "triệu", "tỷ", "tỉ", "linh", "lẻ", "những", "các", "mọi", "mỗi", "mấy", "vài", "từng", "cái", "con",
           "chiếc", "thi", "gặp", "vào", "lên", "xuống", "tới", "đến", "rất", "hơi", "quá", "đã", "đang", "sẽ", "vẫn", "cứ", "bị", "được", "phải", "chẳng", "chả",
           "đừng", "hãy", "chưa", "không", "tui", "tôi", "em", "anh", "chị", "nó", "mình", "ta", "chúng", "họ",
           "này", "cô", "bạn", "người", "ông", "bà", "thầy", "con", "cháu", "bố", "mẹ", "cha", "vợ", "chồng"}
# đọc số bằng chữ ("sáu trăm tám mươi bảy") — không ngắt giữa
_NUM = {"không", "một", "hai", "ba", "bốn", "tư", "năm", "lăm", "sáu", "bảy", "tám", "chín", "mười", "mươi", "mốt",
        "trăm", "nghìn", "ngàn", "triệu", "tỷ", "tỉ", "linh", "lẻ", "rưỡi", "phẩy"}
# chữ cuối ngữ (chỉ định, trợ từ) — cụm không được BẮT ĐẦU bằng chúng ("cấp ba lần / này")
_NO_START = {"này", "đó", "kia", "ấy", "nọ", "nữa", "thôi", "nhé", "nhỉ", "à", "ạ", "hả", "vậy", "đâu", "chứ", "luôn",
             "lắm", "quá", "hết", "xong", "được", "rồi"}
# cặp từ ghép đẳng lập không có trong từ điển (vi_words.txt)
_PAIRS = {("bố", "mẹ"), ("cha", "mẹ"), ("ông", "bà"), ("anh", "chị"), ("anh", "em"), ("chị", "em"), ("vợ", "chồng"),
          ("cô", "chú"), ("chú", "bác"), ("cô", "dì"), ("thầy", "cô"), ("con", "cái"), ("ăn", "uống"),
          ("đi", "lại"), ("trên", "dưới"), ("trước", "sau"), ("ngày", "đêm"), ("sáng", "tối"), ("ưu", "tú")}
CUE_CHARS = 22            # cụm phụ đề lý tưởng (≈ 1–2 dòng ngắn)
CUE_MAX = 40              # quá thì bắt buộc tách (2 dòng đầy ở cỡ chữ mặc định ~20 chữ / dòng)
CUE_MIN_S = 0.9           # cụm hiện ngắn hơn bấy nhiêu giây thì khó đọc kịp


def _bare(w: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFC", w.strip(",;:.!?…\"'()“”").lower())


def _break_cost(words: list[str], j: int) -> float:
    """Giá của chỗ ngắt TRƯỚC words[j] (0 = rất đẹp)."""
    from .subtitles import _LEAD, splits_word
    prev, nxt = words[j - 1], words[j]
    if prev[-1] in ".!?…":
        return 0.0
    if prev[-1] in ",;:":
        return 0.0
    a, b = _bare(prev), _bare(nxt)
    c = 2.0
    if b in _LEAD:
        c = 1.0
    if b in _NO_START:
        c += 2.5
    if splits_word(words, j) or (a, b) in _PAIRS:
        c += 4.0
    if a in _NUM and b in _NUM:
        c += 6.0
    if a in _NO_END or a in _LEAD:
        c += 2.5
    return c


def split_cues(words: list[str], times: list | None = None, max_chars: int = CUE_MAX,
               target: int = CUE_CHARS) -> list[list[int]]:
    """Chia câu thành các cụm phụ đề (mỗi cụm ≤ 2 dòng). Quy hoạch động trên CẢ câu (người dùng 2026-12-04: phụ
    đề cắt đôi "bố / mẹ", "sáu trăm tám / mươi bảy", cụm "học suốt." hiện 0,48 s): chỗ ngắt cuối câu / dấu phẩy rẻ,
    trước chữ nối vừa, cắt từ ghép / con số / sau "một, những, rất…" đắt; cụm dài gần `target` chữ, không quá
    `max_chars`; có `times` (mốc từng từ) thì phạt cụm hiện < CUE_MIN_S giây và cụm chứa 2 câu dài."""
    n = len(words)
    if n == 0:
        return []
    lens = [len(w) for w in words]
    inf = float("inf")
    best = [0.0] + [inf] * n
    back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            ch = sum(lens[i:j]) + (j - i - 1)
            if ch > max_chars and j - i > 1:
                break
            c = ((ch - target) / target) ** 2
            if ch < 10:
                c += 0.8                                  # cụm cụt (1–2 chữ)
            # cụm chứa dấu hết câu ở giữa: chỉ được khi cả cụm ngắn ("Ừ, hết lạnh rồi.")
            mid_end = sum(1 for k in range(i, j - 1) if words[k][-1] in ".!?…")
            if mid_end:
                c += 0.0 if ch <= 18 else 3.0 * mid_end
            if times:
                d = float(times[j - 1][1]) - float(times[i][0])
                if d < CUE_MIN_S:
                    c += (CUE_MIN_S - d) * 6
                if ch / max(d, 0.2) > 22:                 # chữ nhiều hơn tốc độ đọc được
                    c += (ch / max(d, 0.2) - 22) * 0.15
            if j < n:
                c += _break_cost(words, j)
                # cụm đã có dấu phẩy bên trong mà lại ngắt giữa ngữ -> nên ngắt ở dấu phẩy đó
                if words[j - 1][-1] not in ",;:.!?…" and any(words[k][-1] in ",;:" for k in range(i, j - 1)):
                    c += 1.5
            if best[i] + c < best[j]:
                best[j], back[j] = best[i] + c, i
    out, j = [], n
    while j > 0:
        i = back[j]
        out.append(list(range(i, j)))
        j = i
    return out[::-1]


def align_subtitles(clip: Path, offset: float, text: str, heard=None) -> list[dict]:
    """Phụ đề khớp đúng giọng đọc: Whisper nghe lại clip TTS lấy mốc thời gian từng từ, chia cụm bằng
    split_cues. Ngắt dòng trong cụm do subtitles.write_ass làm theo độ rộng chữ. Không nhận dạng được
    thì chia đều. Chữ số ("2024") được đọc thành nhiều âm tiết -> 1 từ phụ đề = nhóm từ nghe được tương ứng."""
    from .subtitles import word_timestamps
    from .vi_numbers import spoken
    words = text.split()
    counts = [max(1, len(spoken(w).split())) for w in words]
    flat = word_timestamps(clip, sum(counts), heard)
    times, k = [], 0
    for c in counts:
        times.append((flat[k][0], flat[k + c - 1][1]))
        k += c
    lines = split_cues(words, times)
    out = []
    for idx in lines:
        t0, t1 = times[idx[0]][0], times[idx[-1]][1]
        # words: mốc từng từ (phụ đề nhấn từng từ theo giọng đọc — subtitles.write_ass karaoke)
        out.append({"start": offset + t0, "end": offset + t1,
                    "text": " ".join(words[k] for k in idx).rstrip(",;:"),
                    "words": [[round(offset + times[k][0], 3), round(offset + times[k][1], 3)] for k in idx]})
    return out


BG_UNDER_DB = 10.0         # nhạc nền phải nhỏ hơn giọng đọc ít nhất bấy nhiêu dB (mức trung bình)
ORIG_UNDER_DB = -16.0      # lồng tiếng đè: giọng gốc nhỏ hơn mức gốc bấy nhiêu dB trong lúc giọng Việt đọc


def _mean_db(paths) -> float | None:
    """Mức trung bình (dBFS) của các file âm thanh, cộng theo năng lượng, có trọng số độ dài (FFmpeg volumedetect)."""
    import math
    import re
    tot_e = tot_t = 0.0
    for p in paths:
        try:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p), "-af", "volumedetect", "-f", "null",
                                "-"], capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired):
            continue
        # FFmpeg in 2 khối kết quả (khối đầu "n_samples: 0") -> lấy khối cuối
        m = re.findall(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr or "")
        d = re.findall(r"n_samples:\s*(\d+)", r.stderr or "")
        if not m:
            continue
        w = float(d[-1]) if d else 1.0
        tot_e += w * 10 ** (float(m[-1]) / 10)
        tot_t += w
    return 10 * math.log10(tot_e / tot_t) if tot_t and tot_e > 0 else None


def voice_spans(vocals: Path, coarse) -> list[tuple[float, float]]:
    """Khúc có tiếng NGƯỜI trong phần giọng Demucs tách ra: VAD Silero (có sẵn trong faster-whisper) từng khúc ngắn,
    chỉ lấy phần nằm trong các câu Whisper nghe được (nới 0,3 s) — ngoài câu nói thì dù VAD bắt nhầm (mèo kêu) vẫn
    giữ. Câu Whisper gồm cả khoảng lặng / tiếng mèo giữa các từ; tắt cả câu thì mất tiếng mèo lúc đang lồng tiếng
    (người dùng 2026-11-27). Lỗi VAD -> dùng nguyên các câu Whisper."""
    coarse = [(float(a), float(b)) for a, b in coarse]
    if not coarse:
        return []
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        from .subtitles import load_pcm
        audio = load_pcm(vocals)
        ts = get_speech_timestamps(audio, VadOptions(threshold=0.5, min_speech_duration_ms=100,
                                                     min_silence_duration_ms=150, speech_pad_ms=50))
        vad = [(t["start"] / 16000, t["end"] / 16000) for t in ts]
    except Exception as e:                    # noqa: BLE001 — VAD chỉ để giữ thêm tiếng mèo, lỗi thì như cũ
        print(f"VAD lỗi, tắt tiếng gốc theo cả câu: {e}", flush=True)
        return coarse
    out = []
    for a, b in vad:
        for c, d in coarse:
            lo, hi = max(a, c - 0.3), min(b, d + 0.3)
            if hi - lo > 0.05:
                out.append((round(lo, 3), round(hi, 3)))
    return out


def mute_expr(spans, pad_before: float = 0.15, pad_after: float = 0.3, fade: float = 0.12,
              floor: float = 0.0) -> str:
    """Biểu thức FFmpeg `volume` (eval=frame): 1 ngoài các đoạn có người nói, `floor` trong đoạn, mép chuyển dần
    trong `fade` giây. Các đoạn (đã nới pad) chồng / sát nhau thì gộp — biểu thức ngắn lại."""
    iv = sorted((max(0.0, float(a) - pad_before), float(b) + pad_after) for a, b in spans if float(b) > float(a))
    merged: list[list[float]] = []
    for a, b in iv:
        if merged and a <= merged[-1][1] + 2 * fade:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if not merged:
        return "1"
    f = max(0.01, fade)
    # w = 1 trong [a, b], giảm dần về 0 trong f giây ngoài mép; gain = tích (1 - w)
    terms = [f"(1-clip((t-{a - f:.3f})/{f:.3f},0,1)*clip(({b + f:.3f}-t)/{f:.3f},0,1))" for a, b in merged]
    g = "*".join(terms)
    return f"max({floor:.3f},{g})" if floor > 0 else g


def dub_audio(video: Path, segments: list[dict], work: Path, cfg: dict,
              sub_cfg: dict | None = None, steps=None, speech_spans=None, proj: dict | None = None) -> tuple[Path, list[dict]]:
    """Lồng tiếng Việt. Trả về (file .m4a gồm nhạc nền + giọng Việt, các dòng phụ đề khớp giọng đọc).
    1. Gom đoạn Whisper thành lượt nói (đọc liền), nhận giọng nam/nữ từng lượt.
    2. Claude dịch từng lượt, có giới hạn âm tiết và quy tắc ngắt nghỉ học từ giọng đọc thật.
    3. OmniVoice đọc CẢ lượt trong 1 lần (ngữ điệu liền mạch), thời lượng = tốc độ người Việt thật; Whisper nghe lại,
       câu đọc lỗi thì đọc lại 1 lần (read_checked).
    4. Xếp lịch tuần tự: không chồng giọng, nghỉ giữa các lượt như người thật, trễ tối đa max_drift.
    5. Trộn (mix_dub) — tách riêng để cửa sổ Xem lại bản edit (editproj.py) trộn lại sau khi sửa 1 câu.
    steps (stepcache.Steps): bước nào xong ở lần trước (Demucs, nam / nữ, dịch, từng câu đọc) thì dùng lại.
    proj (dict, tuỳ chọn): ghi thông tin để giữ "dự án edit" — từng câu (gốc, dịch, clip, mốc), file tách giọng…"""
    from . import phrasing
    from .gender import detect_genders
    from .stepcache import NoSteps
    from .subtitles import translate_utterances
    from .editor import _ai_cfg
    sub_cfg = sub_cfg or {}
    steps = steps or NoSteps()
    vs = VoiceStudio(cfg)
    try:
        vs.check()
    except DubError:
        # máy chủ đang tắt (tự tắt khi rảnh / bước xoá chữ lần trước tắt nó): tự bật và chờ model nạp (≤ 5 phút) thay
        # vì báo lỗi sau khi đã chạy Whisper + OCR (soát 2026-12-05)
        from .autoio import _ensure_server
        if not _ensure_server(cfg):
            raise
        vs.check()
    from . import progress
    sep = steps.run("demucs", [], lambda: [str(p) for p in separate(video, work)],
                    label="Tách giọng gốc khỏi nhạc nền (Demucs)", files=lambda v: v)
    vocals, background = Path(sep[0]), Path(sep[1])
    total = _duration(video)
    utts = group_utterances(segments, float(cfg.get("merge_gap", 0.35)), float(cfg.get("max_utterance", 10.0)))
    mode = cfg.get("gender", "auto")
    if mode == "auto":
        genders = steps.run("gender", [[[u["start"], u["end"]] for u in utts]],
                            lambda: detect_genders(vocals, utts), label="Nhận giọng nam/nữ")
    else:
        genders = [mode] * len(utts)
    # mỗi nhân vật 1 giọng (speakers.py): gom các lượt theo giọng người nói; giới tính theo cả nhân vật
    ranks = [0] * len(utts)
    if cfg.get("speakers", True) and len(utts) > 1:
        from . import speakers
        try:
            r = steps.run("speakers", [[[u["start"], u["end"]] for u in utts], genders, mode, speakers.VERSION],
                          lambda: speakers.assign(vocals, utts, genders, fixed_gender=mode != "auto"),
                          label="Nhận ra từng nhân vật theo giọng nói")
            genders, ranks = r["genders"], r["speakers"]
            if r.get("n", 1) > 1:
                progress.detail(f"{r['n']} nhân vật")
        except Exception as e:      # noqa: BLE001 — chỉ là phần thêm: lỗi thì mỗi giới 1 giọng như trước
            progress.check()
            progress.detail(f"không nhận ra được nhân vật ({e}) — mỗi giới 1 giọng")
    keys = [voice_key(g, k) for g, k in zip(genders, ranks)]
    voice_names = {k: vs.ensure_voice(work, vs.voice_spec(k)) for k in dict.fromkeys(keys)}

    pc = pace(cfg)
    max_drift = pc["drift"]
    windows = [((utts[i + 1]["start"] if i + 1 < len(utts) else total) - u["start"]) for i, u in enumerate(utts)]
    src_lines, asr = [u["text"] for u in utts], [u["asr"] for u in utts]
    # dịch 3 bước (người dùng 2026-12-02 "dịch sát nghĩa hơn"): AI đọc cả video ghi chú nhân vật / xưng hô / chữ OCR
    # sai -> dịch kèm ghi chú -> AI soát lại từng câu so với câu gốc. sub_cfg["brief"] được giữ trong dự án edit (dịch
    # lại 1 câu ở timeline cũng dùng)
    from .subtitles import make_brief, review_translation
    review = bool(sub_cfg.get("review", True))
    if review:
        sub_cfg["brief"] = steps.run("brief", [src_lines, asr, _ai_cfg(sub_cfg)],
                                     lambda: make_brief(src_lines, asr, sub_cfg),
                                     label="AI đọc cả video: nhân vật, xưng hô, tên riêng")
    # bản dịch dài vừa tốc độ đọc đã chọn (đọc chậm hơn -> câu dịch gọn hơn), không phải đọc ép
    spk = [[g, k] for g, k in zip(genders, ranks)]       # người nói từng lượt -> xưng hô đúng giới tính giọng đọc
    texts = steps.run("translate_dub", [src_lines, windows, asr, _ai_cfg(sub_cfg), pc["rate"], spk, 2],
                      lambda: translate_utterances(src_lines, windows, sub_cfg, asr=asr, rate=pc["rate"], speakers=spk),
                      label=f"Dịch sang tiếng Việt (Claude) · {len(utts)} lượt nói")
    if review:
        limits = [phrasing.max_syllables(w, pc["rate"]) for w in windows]
        texts = steps.run("review_dub", [src_lines, asr, texts, limits, _ai_cfg(sub_cfg), spk, 2],
                          lambda: review_translation(src_lines, asr, texts, limits, sub_cfg, speakers=spk),
                          label="AI soát lại bản dịch")
    # từ nước ngoài / viết tắt (Olympic, KPI…): AI ghi cách đọc kiểu Việt, chỉ dùng cho giọng đọc
    if sub_cfg.get("translator", "claude") == "claude":
        from .subtitles import pronounce_map, foreign_words
        if foreign_words(texts):
            cfg["pron"] = steps.run("pronounce", [texts, _ai_cfg(sub_cfg)], lambda: pronounce_map(texts, sub_cfg),
                                    label="Cách đọc từ nước ngoài, viết tắt")
            vs.cfg["pron"] = cfg["pron"]
    progress.step("Lồng tiếng (OmniVoice)")

    clip_dir = work / f"{video.stem}_tts"
    clip_dir.mkdir(exist_ok=True)
    lines, subs, dropped = [], [], []
    cursor = 0.0
    recheck = bool(cfg.get("recheck", True))
    kept = []                 # lượt chỉ có tiếng cười / khóc -> không lồng tiếng, giữ giọng gốc
    for i, (u, text) in enumerate(zip(utts, texts)):
        if text.strip() and not strip_interjections(text):
            kept.append((float(u["start"]), float(u["end"])))
        text = strip_interjections(text)
        if not text.strip():
            continue
        start = max(u["start"], cursor)
        if start >= total - 0.3:
            # các câu trước đọc dài đẩy câu này ra sát / quá cuối video: bỏ câu (trước: atrim độ dài âm -> ffmpeg lỗi
            # cả video)
            progress.detail(f"bỏ câu {i + 1}: hết thời lượng video")
            dropped.append({"i": i, "zh": u["text"], "vi": text})
            continue
        nxt = utts[i + 1]["start"] if i + 1 < len(utts) else total
        window = max(0.4, min(total, nxt + max_drift) - start - phrasing.COMMA_PAUSE * 0.5)
        clip = clip_dir / f"{i:03d}.wav"
        progress.detail(f"câu {i + 1}/{len(utts)}: {text[:60]}")
        voice = voice_names[keys[i]]
        # câu đã đọc ở lần trước (cùng chữ, khung thời gian, giọng, cài đặt đọc) -> dùng lại clip + mốc phụ đề
        tts_cfg = {k: cfg.get(k) for k in ("pace", "max_shorten", "num_step", "language", "voice_seed", "model",
                                            "recheck", "pron")}
        tts_cfg["v"] = 4                     # 4 = đọc lại tới 3 lần, ngưỡng 0,8 (clip bản cũ không dùng lại)

        def read_line(text=text, window=window, clip=clip, voice=voice, start=start):
            return read_checked(vs, text, window, clip, cfg, sub_cfg, voice, start, recheck=recheck)
        line = steps.run(f"tts_{i:03d}", [text, round(window, 3), round(start, 3), voice, tts_cfg, _ai_cfg(sub_cfg)],
                         read_line, files=lambda v, clip=clip: [clip])
        said, d = line["text"], line["d"]
        d = min(d, total - start)
        if d <= 0.05:
            continue
        subs += line["subs"]
        lines.append({"i": i, "start": round(start, 3), "d": round(d, 3), "window": round(window, 3),
                      "src": [round(u["start"], 3), round(u["end"], 3)], "zh": u["text"], "asr": u.get("asr", ""),
                      "vi0": text, "vi": said, "gender": genders[i], "vkey": keys[i], "voice": voice,
                      "clip": str(clip),
                      "subs": line["subs"], "heard": line.get("heard", ""), "score": line.get("score"),
                      "seed": line.get("seed"), "rereads": line.get("rereads", 0),
                      "rate": round(phrasing.syl(said) / max(d, 0.1), 2)})
        # nghỉ giữa 2 lượt nói như người thật (~0.34s), nhưng không sớm hơn hình gốc
        cursor = start + d + phrasing.COMMA_PAUSE * 0.5

    fine = None
    if cfg.get("keep_sfx", True) and cfg.get("orig_mode") != "under":
        coarse = speech_spans if speech_spans is not None else [(s["start"], s["end"]) for s in segments]
        fine = steps.run("vad", [[[round(float(a), 3), round(float(b), 3)] for a, b in coarse]],
                         lambda: [list(x) for x in voice_spans(vocals, coarse)])
        # lượt cười / khóc không lồng tiếng: không tắt giọng gốc chỗ đó
        fine = [x for x in fine if not any(min(x[1], b) - max(x[0], a) > 0 for a, b in kept)]
    progress.step("Trộn giọng Việt với nhạc nền")
    out = work / f"{video.stem}_dub.m4a"
    mix_dub(lines, background, vocals, fine, total, cfg, out)
    (work / f"{video.stem}_dub.json").write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
    if proj is not None:
        proj.update(lines=lines, background=str(background), vocals=str(vocals), fine=fine, total=total,
                    dropped=dropped, voices=voice_names, rate=pc["rate"])
    return out, subs


def mix_dub(lines: list[dict], background: Path, vocals: Path, fine, total: float, cfg: dict, out: Path) -> Path:
    """Trộn nhạc nền + giọng Việt (+ tiếng gốc ngoài lời nói) thành 1 file .m4a.
    lines: [{start, d, clip, src: [a, b], muted?}] — câu `muted` (người dùng bấm "Bỏ lồng tiếng câu này") không đọc
    giọng Việt, giọng gốc của câu đó được giữ lại. fine: các khúc có tiếng người (voice_spans) — None = không giữ tiếng
    gốc ngoài lời nói (keep_sfx tắt)."""
    inputs, filters, labels = ["-i", str(background)], [], []
    muted = [ln for ln in lines if ln.get("muted")]
    polish = bool(cfg.get("polish"))
    use = [ln for ln in lines if not ln.get("muted") and Path(ln["clip"]).is_file()
           and min(float(ln["d"]), total - float(ln["start"])) > 0.05]
    gains = {}
    if polish and len(use) > 1:
        # mỗi câu model đọc to nhỏ khác nhau (nghe như nhiều người / nhảy âm lượng) -> kéo về mức chung (trung vị),
        # tối đa ±6 dB
        lv = {id(ln): _mean_db([Path(ln["clip"])]) for ln in use}
        vals = sorted(v for v in lv.values() if v is not None)
        if vals:
            mid = vals[len(vals) // 2]
            gains = {k: max(-6.0, min(6.0, mid - v)) for k, v in lv.items() if v is not None}
    for ln in use:
        d = min(float(ln["d"]), total - float(ln["start"]))
        n = len(inputs) // 2
        inputs += ["-i", str(ln["clip"])]
        delay = int(float(ln["start"]) * 1000)
        g = gains.get(id(ln), 0.0)
        filters.append(f"[{n}:a]atrim=0:{d:.3f},aresample=44100" + (f",volume={g:.2f}dB" if abs(g) > 0.3 else "")
                       + f",adelay={delay}|{delay}[v{n}]")
        labels.append(f"[v{n}]")
    bg_vol = float(cfg.get("background_volume", 0.9))
    voice_vol = float(cfg.get("voice_volume", 1.0))
    keep = float(cfg.get("original_voice_volume", 0.0))
    sfx = fine is not None
    duck = cfg.get("duck_bg", True) and bool(labels)
    thr_bg, thr_sfx = 0.03, 0.05           # ngưỡng ducking (biên độ giọng Việt); đo được mức giọng thì tính theo nó
    if duck:
        # nhạc nền to hơn giọng đọc (người dùng 2026-11-27: "nhạc nền to quá thì giảm bớt") -> hạ cho thấp hơn giọng
        # BG_UNDER_DB (so mức trung bình: nền cả bài, giọng = các câu đã đọc); không bao giờ tăng nhạc nền
        v_db = _mean_db([Path(x) for x in inputs[3::2]])
        b_db = _mean_db([background])
        if v_db is not None:
            # giọng đọc nhỏ / to khác nhau theo giọng mẫu -> ngưỡng theo mức giọng thật: nhạc nền nhỏ xuống ~9 dB
            # khi giọng ở mức trung bình (dưới giọng 14 dB, tỉ lệ 3), tiếng mèo chỉ ~3 dB (dưới 6 dB, tỉ lệ 2)
            v_lin = 10 ** (v_db / 20) * voice_vol
            thr_bg, thr_sfx = max(1e-4, v_lin * 10 ** (-14 / 20)), max(1e-4, v_lin * 10 ** (-6 / 20))
        if v_db is not None and b_db is not None:
            import math
            over = ((b_db + 20 * math.log10(max(bg_vol, 1e-4)))
                    - (v_db + 20 * math.log10(max(voice_vol, 1e-4)) - BG_UNDER_DB))
            if over > 0.5:
                bg_vol *= 10 ** (-over / 20)
                from . import progress
                progress.detail(f"nhạc nền to hơn giọng đọc — giảm {over:.0f} dB")
    parts = list(filters) + [f"[0:a]volume={bg_vol:.4f}[bg0]"]
    bed = ["[bg0]"]
    # khoảng giọng gốc được GIỮ (câu bị bỏ lồng tiếng): nới như lúc tắt để không cụt chữ
    keep_spans = [(float(ln["src"][0]), float(ln["src"][1])) for ln in muted if ln.get("src")]
    under = cfg.get("orig_mode") == "under" and labels
    if under:
        # lồng tiếng đè (voice-over, người dùng 2026-12-04): giọng gốc của nhân vật VẪN nghe, nhỏ xuống dưới giọng Việt
        # trong lúc câu đó được đọc (cả phần câu gốc tràn ra ngoài giọng Việt), ngoài đó (cười, khóc, tiếng động, câu
        # bỏ lồng tiếng) trở lại to như gốc. Giữ cảm xúc thật của diễn viên, không còn chỗ "lọt" nửa câu tiếng Trung.
        floor = 10 ** (max(-40.0, min(-3.0, float(cfg.get("orig_db", ORIG_UNDER_DB)))) / 20)
        spans = []
        for ln in use:
            a, b = float(ln["start"]), float(ln["start"]) + float(ln["d"])
            if ln.get("src"):
                a, b = min(a, float(ln["src"][0])), max(b, float(ln["src"][1]))
            spans.append((a, b))
        inputs += ["-i", str(vocals)]
        k = len(inputs) // 2 - 1
        gain = mute_expr(spans, pad_before=0.08, pad_after=0.2, fade=0.25, floor=floor)
        parts.append(f"[{k}:a]volume='{gain}':eval=frame[orig]")
        bed.append("[orig]")
        sfx = False                          # giọng gốc đã nằm trong nền, không trộn thêm lần nữa
    elif sfx:
        # Demucs xếp tiếng mèo kêu, tiếng cười, tiếng hát… vào phần "giọng" -> trước đây bỏ cả phần giọng thì mất
        # luôn tiếng mèo. Giờ trả phần giọng gốc lại, CHỈ tắt đúng các khúc có tiếng người (VAD trong câu Whisper
        # nghe được — tiếng mèo xen giữa các từ vẫn còn), mép mờ dần. keep > 0 = vẫn để lọt chút giọng Trung.
        spans = [(a, b) for a, b in fine
                 if not any(min(b, y + 0.3) - max(a, x - 0.15) > 0 for x, y in keep_spans)]
        inputs += ["-i", str(vocals)]
        k = len(inputs) // 2 - 1
        gain = mute_expr(spans, pad_before=0.06, pad_after=0.12, fade=0.08, floor=keep)
        parts.append(f"[{k}:a]volume='{gain}':eval=frame,volume={float(cfg.get('sfx_volume', 1.0))}[sfx0]")
        bed.append("[sfx0]")
    elif keep > 0 or keep_spans:
        inputs += ["-i", str(vocals)]
        k = len(inputs) // 2 - 1
        if keep_spans:      # chỉ mở giọng gốc ở câu bị bỏ lồng tiếng (còn lại giữ mức `keep`)
            g = mute_expr(keep_spans, pad_before=0.15, pad_after=0.3, fade=0.12)
            parts.append(f"[{k}:a]volume='max({keep:.3f},1-({g}))':eval=frame[orig]")
        else:
            parts.append(f"[{k}:a]volume={keep}[orig]")
        bed.append("[orig]")
    if labels:
        # giọng Việt kéo đủ dài cả video (apad) để làm tín hiệu điều khiển ducking không cắt cụt nền
        # giọng rõ, đều hơn (polish): bỏ ù tần thấp, nhấn nhẹ dải 3 kHz (độ rõ chữ), nén nhẹ cho câu nhỏ không chìm
        pol = (",highpass=f=70,equalizer=f=3200:t=q:w=1.0:g=2.5,"
               "acompressor=threshold=0.08:ratio=2.5:attack=6:release=120:makeup=1.5") if polish else ""
        vb = (f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0{pol},volume={voice_vol},"
              f"apad=whole_dur={total:.3f}")
        if duck:
            n_sc = 1 + (1 if sfx else 0)
            parts.append(vb + f",asplit={n_sc + 1}[voice]" + "".join(f"[sc{j}]" for j in range(n_sc)))
            # nhạc nền nhỏ xuống khi giọng Việt đang đọc, tiếng mèo chỉ hơi nhỏ, hết câu thì lên lại
            parts.append(f"[bg0][sc0]sidechaincompress=threshold={thr_bg:.5f}:ratio=3:attack=20:release=400:knee=4[bgd]")
            bed[0] = "[bgd]"
            if sfx:
                parts.append(f"[sfx0][sc1]sidechaincompress=threshold={thr_sfx:.5f}:ratio=2:attack=20:release=300:knee=4[sfxd]")
                bed[1] = "[sfxd]"
        else:
            parts.append(vb + "[voice]")
    if len(bed) > 1:
        parts.append(f"{''.join(bed)}amix=inputs={len(bed)}:normalize=0:duration=first[bed]")
    else:
        parts.append(f"{bed[0]}anull[bed]")
    parts.append("[bed][voice]amix=inputs=2:normalize=0:duration=first[out]" if labels else "[bed]anull[out]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(parts),
                    "-map", "[out]", "-t", f"{total:.3f}", "-c:a", "aac", "-b:a", "160k", str(out)], check=True)
    return out
