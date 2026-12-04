"""Tạo đoạn mẫu cho dytool/assets/voices/supertonic (giọng có sẵn ở trang Giọng nói › Giọng đã lưu).

Chạy trong môi trường TẠM (không thêm gói supertonic vào dytool):

    uv run --isolated --no-project --python 3.12 --with supertonic==1.3.1 python -I scripts/make_supertonic_voices.py dytool/assets/voices/supertonic

10 giọng preset (F1–F5 nữ, M1–M5 nam) của Supertonic 3 (Supertone Inc., model OpenRAIL-M — cho dùng thương mại, có
danh sách cách dùng bị cấm, xem LICENSE.txt / NOTICE.txt) đọc cùng câu mẫu với thư mục vieneu, lưu FLAC + voices.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from importlib import metadata as md
from pathlib import Path

from supertonic import TTS

ROOT = Path(__file__).resolve().parent.parent
TEXT = json.loads((ROOT / "dytool/assets/voices/vieneu/voices.json").read_text("utf-8"))["text"]
VOICES = [(f"F{i}", "female") for i in range(1, 6)] + [(f"M{i}", "male") for i in range(1, 6)]


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tts = TTS(auto_download=True)
    voices = []
    for n, (vid, g) in enumerate(VOICES, 1):
        wav, dur = tts.synthesize(TEXT, voice_style=tts.get_voice_style(voice_name=vid), lang="vi")
        f = f"s{n:02d}.flac"
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "a.wav"
            tts.save_audio(wav, str(tmp))
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-af",
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                            "silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                            "-c:a", "flac", str(out / f)], check=True)
        num = vid[1:]
        name = f"Supertonic {'Nữ' if g == 'female' else 'Nam'} {num}"
        voices.append({"id": name, "preset": vid, "gender": g, "file": f, "dur": round(float(dur[0]), 2)})
        print(vid, f, flush=True)
    (out / "voices.json").write_text(json.dumps(
        {"source": f"Supertonic 3 (SDK supertonic {md.version('supertonic')})", "text": TEXT, "voices": voices},
        ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
