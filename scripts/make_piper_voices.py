"""Tạo đoạn mẫu cho dytool/assets/voices/piper (giọng có sẵn ở trang Giọng nói › Giọng đã lưu).

Chạy trong môi trường TẠM (không thêm gói piper-tts vào dytool):

    uv run --isolated --no-project --python 3.12 --with piper-tts==1.9.0 python -I scripts/make_piper_voices.py dytool/assets/voices/piper 9642c3d66c983be64ac78d7c95eaa30aee17f638

Giọng `vi_VN-vais1000-medium` của Piper (huggingface.co/rhasspy/piper-voices, MIT) huấn luyện trên kho VAIS-1000 —
1 người đọc nữ thu âm riêng để làm giọng tổng hợp, phát hành CC BY 4.0 (xem NOTICE.txt). Model ghim theo commit (tham số 2), in SHA256 để đối chiếu NOTICE.txt.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path

from piper import PiperVoice

ROOT = Path(__file__).resolve().parent.parent
TEXT = json.loads((ROOT / "dytool/assets/voices/vieneu/voices.json").read_text("utf-8"))["text"]
REV = "https://huggingface.co/rhasspy/piper-voices/resolve/{rev}/vi/vi_VN/vais1000/medium/"
VOICES = [("vais1000", "VAIS-1000 Nữ", "female", "vi_VN-vais1000-medium.onnx")]


def main(out: Path, rev: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    voices = []
    with tempfile.TemporaryDirectory() as td:
        for n, (vid, name, g, model) in enumerate(VOICES, 1):
            for f in (model, model + ".json"):
                urllib.request.urlretrieve(REV.format(rev=rev) + f, Path(td) / f)
            print(vid, hashlib.sha256((Path(td) / model).read_bytes()).hexdigest())
            voice = PiperVoice.load(str(Path(td) / model))
            tmp = Path(td) / "a.wav"
            with wave.open(str(tmp), "wb") as w:
                voice.synthesize_wav(TEXT, w)
            f = f"p{n:02d}.flac"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-c:a", "flac", str(out / f)], check=True)
            with wave.open(str(tmp)) as w:
                dur = w.getnframes() / w.getframerate()
            voices.append({"id": name, "preset": vid, "gender": g,
                           "file": f, "dur": round(dur, 2)})
    (out / "voices.json").write_text(json.dumps(
        {"source": f"Piper rhasspy/piper-voices@{rev}", "text": TEXT, "voices": voices},
        ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "main")
