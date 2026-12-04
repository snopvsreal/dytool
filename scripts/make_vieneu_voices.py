"""Tạo đoạn mẫu cho dytool/assets/voices/vieneu (giọng có sẵn ở trang Giọng nói › Giọng đã lưu).

Chạy trong môi trường TẠM (gói vieneu kéo gradio / librosa — không thêm vào dytool):

    uv run --isolated --python 3.12 --with vieneu==3.8.6 python -I scripts/make_vieneu_voices.py dytool/assets/voices/vieneu

Đã có voices.json -> chỉ đọc giọng MỚI (id chưa có), thêm vào cuối với số file kế tiếp: số / tên giọng cũ giữ nguyên
(giọng đã nhập vào Giọng đã lưu, kênh đang chọn giọng đó vẫn đúng). Giọng bị VieNeu bỏ khỏi bản mới vẫn giữ.

Mỗi giọng preset của VieNeu-TTS v3 Turbo (Apache-2.0, người đọc đã đồng ý — xem NOTICE.txt) đọc 1 câu mẫu, lưu FLAC
mono 24 kHz + voices.json (câu mẫu = lời của file, OmniVoice cần khi nhân bản). Cần ffmpeg trong PATH.
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf
import soxr
from vieneu import Vieneu

sys.stdout.reconfigure(encoding="utf-8")
# Giọng preset mới chỉ có trong bản GGUF của kho model (gguf/voices: ref_codes.txt + speaker.emb.txt, cùng định dạng
# assets/voices_v3_turbo.json của SDK — đã so trên Mai Anh: khớp từng số). Cùng kho VieNeu-TTS-v3-Turbo nên cùng
# giấy phép + sự đồng ý của người đọc (NOTICE.txt). Ghim bản kho để chạy lại ra đúng giọng.
REPO = "https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo/resolve/61b85e3d937fbbacb387714180e8182823512523/gguf/voices/"


def add_repo_voices(tts) -> None:
    """Nạp các giọng của gguf/voices/manifest.json mà SDK chưa có vào danh sách preset của SDK."""
    import urllib.request
    from vieneu.v3turbo import strip_encoder_pad_frame

    def get(name: str) -> str:
        with urllib.request.urlopen(REPO + name, timeout=60) as r:
            return r.read().decode("utf-8")
    have = {n for _, n in tts.list_preset_voices()}
    for v in json.loads(get("manifest.json"))["voices"]:
        if v["name"] in have:
            continue
        codes = np.array(get(f"{v['id']}/ref_codes.txt").split(), dtype=np.int64).reshape(-1, 16)
        emb = np.array(get(f"{v['id']}/speaker.emb.txt").replace(",", " ").split(), dtype=np.float32)
        label = v["label"].replace("⭐", "").strip()
        tts._preset_voices[v["name"]] = {
            "description": label.split("—", 1)[-1].strip(), "gender": "", "style": tts.default_style,
            "featured": None, "aliases": [], "speaker_emb": emb, "codes": strip_encoder_pad_frame(codes)}
        print("thêm giọng từ kho model:", v["name"], codes.shape, flush=True)


TEXT = ("Xin chào các bạn, hôm nay mình sẽ kể cho các bạn nghe một câu chuyện rất thú vị. "
        "Nhớ theo dõi đến cuối video nhé.")


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tts = Vieneu()
    add_repo_voices(tts)
    old = {}
    if (out / "voices.json").exists():
        old = json.loads((out / "voices.json").read_text("utf-8-sig"))
    meta = list(old.get("voices", []))
    have = {v["id"] for v in meta}
    for label, vid in tts.list_preset_voices():
        if vid in have:
            continue
        t0 = time.time()
        a = np.asarray(tts.infer(TEXT, voice=vid, temperature=0.6), dtype=np.float32).reshape(-1)
        a = soxr.resample(a, 48000, 24000)
        fn = f"{len(meta):02d}.flac"
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "a.wav"
            sf.write(wav, a, 24000, subtype="PCM_16")
            # bỏ lặng đầu / cuối để đoạn mẫu gọn
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af",
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                            "-c:a", "flac", str(out / fn)], check=True)
        info = sf.info(out / fn)
        meta.append({"id": vid, "label": label.replace("⭐", "").strip(), "pick": label.startswith("⭐"),
                     "file": fn, "dur": round(info.duration, 2)})
        print(vid, meta[-1]["dur"], f"{time.time() - t0:.1f}s", flush=True)
    import importlib.metadata as md
    src = old.get("source") or "VieNeu-TTS v3 Turbo"
    ver = f"SDK vieneu {md.version('vieneu')}"
    if ver not in src:
        src = f"{src} + {ver}" if old else f"VieNeu-TTS v3 Turbo ({ver})"
    (out / "voices.json").write_text(json.dumps({"source": src, "text": TEXT,
                                                 "voices": meta}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
