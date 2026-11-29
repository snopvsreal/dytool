"""Tạo đoạn mẫu cho dytool/assets/voices/vieneu (giọng có sẵn ở trang Giọng nói › Giọng đã lưu).

Chạy trong môi trường TẠM (gói vieneu kéo gradio / librosa — không thêm vào dytool):

    uv run --isolated --python 3.12 --with vieneu==3.8.5 python -I scripts/make_vieneu_voices.py dytool/assets/voices/vieneu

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
TEXT = ("Xin chào các bạn, hôm nay mình sẽ kể cho các bạn nghe một câu chuyện rất thú vị. "
        "Nhớ theo dõi đến cuối video nhé.")


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tts = Vieneu()
    meta = []
    for label, vid in tts.list_preset_voices():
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
    (out / "voices.json").write_text(json.dumps({"source": "VieNeu-TTS v3 Turbo (SDK vieneu 3.8.5)", "text": TEXT,
                                                 "voices": meta}, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
