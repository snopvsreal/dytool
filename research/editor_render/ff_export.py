"""Cách B: xuất cùng timeline bằng công thức FFmpeg của trình edit HIỆN TẠI (lấy thẳng EFFECTS / _windowed trong dytool.nle).

  .venv\\Scripts\\python.exe research/editor_render/ff_export.py <thư mục> <ra.mp4> [preset]      (DY_TL = tên file timeline)"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dytool import nle  # noqa: E402

W = Path(sys.argv[1])
OUT = str(Path(sys.argv[2]).resolve())
PRESET = sys.argv[3] if len(sys.argv) > 3 else "slow"
TL = json.loads((W / os.environ.get("DY_TL", "timeline.json")).read_text("utf-8"))
w, h, fps = TL["w"], TL["h"], TL["fps"]
XF = {"fade": "fade", "circleopen": "circleopen", "wipe": "wipeleft"}      # wipe chéo mềm không có tên giống hệt trong xfade


class G:
    def __init__(self):
        self.parts, self.n = [], 0

    def add(self, s):
        self.parts.append(s)

    def lab(self, p="x"):
        self.n += 1
        return f"{p}{self.n}"


g, inp, start = G(), [], 0.0
cur, length = None, 0.0
for i, c in enumerate(TL["clips"]):
    inp += ["-ss", str(c["in"]), "-t", str(c["len"]), "-i", str((W / c["src"]).resolve())]
    lut = ",lut3d=file=look.cube" if c.get("lut") else ""
    g.add(f"[{i}:v]fps={fps},scale={w}:{h},setsar=1{lut},format=yuv420p,settb=1/{fps * 512},setpts=PTS-STARTPTS[v{i}]")
    if cur is None:
        cur, length = f"v{i}", c["len"]
    else:
        tr, x = TL["clips"][i - 1].get("tr"), g.lab("xf")
        if tr:
            g.add(f"[{cur}][v{i}]xfade=transition={XF[tr['k']]}:duration={tr['d']}:offset={length - tr['d']:.4f}[{x}]")
        else:                                                       # cắt thẳng: concat như nle.build
            g.add(f"[{cur}][v{i}]concat=n=2:v=1:a=0,settb=1/{fps * 512}[{x}]")
        cur, length = x, length + c["len"] - (tr or {}).get("d", 0)
    g.add(f"[{i}:a]adelay={int(start * 1000)}:all=1[a{i}]")
    start += c["len"] - c.get("tr", {}).get("d", 0)
for e in TL["fx"]:
    cur = nle._windowed(g, cur, nle.EFFECTS[e["k"]][1](e["amt"], w, h), e["start"], e["dur"])
n = len(TL["clips"])
g.add("".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:duration=longest:normalize=0[a]")
(W / "graph.txt").write_text(";\n".join(g.parts), "utf-8")
t0 = time.time()
r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inp, "-/filter_complex", "graph.txt", "-map", f"[{cur}]", "-map", "[a]", "-c:v", "libx264",
                    "-crf", "18", "-preset", PRESET, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", OUT], cwd=W)
print(json.dumps({"video_s": round(length, 2), "export_s": round(time.time() - t0, 1), "rc": r.returncode}))
