"""Chạy 2 cách xuất trên cùng timeline, đo giờ + RAM đỉnh cả cây tiến trình.   python compare.py <thư mục> [short|long]"""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

HERE, W, MODE = Path(__file__).parent, Path(sys.argv[1]), sys.argv[2]
ROOT = HERE.parents[1]
A = [str(ROOT / "tools/uv/uv.exe"), "run", "--isolated", "--no-project", "--python", "3.12", "--with", "moderngl", "--with", "numpy", "python", str(HERE / "gl_export.py")]
B = [sys.executable, str(HERE / "ff_export.py")]


def long_tl(n):
    tl = json.loads((W / "timeline.json").read_text("utf-8"))
    ks = ["fade", "circleopen", "wipe"]
    tl["clips"] = [{"src": f"c{i % 4}.mp4", "in": (i * 0.37) % 4, "len": 3.0, **({"tr": {"k": ks[i % 3], "d": 0.5}} if i < n - 1 and i % 2 else {})} for i in range(n)]
    tl["fx"] = [{"k": k, "start": 10.0 * j + 2, "dur": 2.0, "amt": 0.5} for j, k in enumerate(["mirror", "shake", "rgb", "pixel", "fisheye"])]
    (W / f"tl{n}.json").write_text(json.dumps(tl), "utf-8")
    return f"tl{n}.json"


def run(name, cmd, out, preset, tl):
    p = subprocess.Popen([*cmd, str(W), str(W / out), preset], env={**os.environ, "DY_TL": tl}, stdout=subprocess.PIPE, text=True)
    peak, stop = [0], threading.Event()

    def watch():
        me = psutil.Process(p.pid)
        while not stop.wait(0.3):
            try:
                peak[0] = max(peak[0], sum(x.memory_info().rss for x in [me, *me.children(recursive=True)] if x.is_running()))
            except psutil.Error:
                pass
    threading.Thread(target=watch, daemon=True).start()
    t = time.time()
    s = p.communicate()[0].strip()
    stop.set()
    print(f"{name:3} {tl:14} {preset:9} wall {time.time() - t:6.1f}s  RAM {peak[0] / 1e6:6.0f} MB  {s}", flush=True)


if MODE == "short":
    for pr in ("slow", "veryfast"):
        run("A", A, f"A_{pr}.mp4", pr, "timeline.json")
        run("B", B, f"B_{pr}.mp4", pr, "timeline.json")
else:
    for n in (20, 80):
        tl = long_tl(n)
        run("A", A, f"A_{n}.mp4", "veryfast", tl)
        run("B", B, f"B_{n}.mp4", "veryfast", tl)
