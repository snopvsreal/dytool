"""Cách A: xuất bằng CHÍNH shader của khung xem (moderngl), FFmpeg chỉ giải mã / mã hoá / tiếng.

  uv run --isolated --no-project --python 3.12 --with moderngl --with numpy python gl_export.py <thư mục> <ra.mp4> [preset]"""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import moderngl
import numpy as np

W = Path(sys.argv[1])
OUT = sys.argv[2]
PRESET = sys.argv[3] if len(sys.argv) > 3 else "slow"
TL = json.loads((W / os.environ.get("DY_TL", "timeline.json")).read_text("utf-8"))
w, h, fps = TL["w"], TL["h"], TL["fps"]

ctx = moderngl.create_standalone_context(require=330)
VS = "#version 330\nin vec2 p; out vec2 vuv; void main(){ vuv = p * 0.5 + 0.5; gl_Position = vec4(p, 0.0, 1.0); }"
HEAD = "#version 330\nprecision highp float;\nin vec2 vuv; out vec4 o;\n"
quad = ctx.buffer(np.array([-1, -1, 3, -1, -1, 3], "f4").tobytes())


def prog(body):
    p = ctx.program(vertex_shader=VS, fragment_shader=HEAD + body)
    return p, ctx.vertex_array(p, [(quad, "2f", "p")])


def defaults(s):
    return re.sub(r"uniform (\w+) (\w+); // = (.+)", r"const \1 \2 = \3;", s)


YUV = prog("""uniform sampler2D Y, C;
void main(){ vec2 u = vec2(vuv.x, 1.0 - vuv.y); float y = (texture(Y, u).r * 255.0 - 16.0) / 219.0; vec2 c = (texture(C, u).rg * 255.0 - 128.0) / 224.0;
 o = vec4(clamp(vec3(y + 1.5748 * c.y, y - 0.1873 * c.x - 0.4681 * c.y, y + 1.8556 * c.x), 0.0, 1.0), 1.0); }""")
LUT = prog("uniform sampler2D src; uniform sampler3D lut; uniform float n;\nvoid main(){ vec3 c = texture(src, vuv).rgb; o = vec4(texture(lut, (c * (n - 1.0) + 0.5) / n).rgb, 1.0); }")
# NV12 gộp 1 ảnh cao h * 1.5: phần trên Y, phần dưới UV xen kẽ
PACK = prog("""uniform sampler2D src; uniform vec2 res;
void main(){ ivec2 p = ivec2(gl_FragCoord.xy); vec3 k = vec3(0.2126, 0.7152, 0.0722);
 if (p.y < int(res.y)) { vec3 c = texelFetch(src, ivec2(p.x, int(res.y) - 1 - p.y), 0).rgb; o = vec4((16.0 + 219.0 * dot(c, k)) / 255.0); }
 else { int y = p.y - int(res.y); vec2 u = vec2(float(p.x / 2) * 2.0 + 1.0, res.y - (float(y) * 2.0 + 1.0)) / res; vec3 c = texture(src, u).rgb; float l = dot(c, k);
  float v = (p.x % 2 == 0) ? (c.b - l) / 1.8556 : (c.r - l) / 1.5748; o = vec4((128.0 + 224.0 * v) / 255.0); } }""")
TR = {f.stem[3:]: prog("uniform sampler2D A, B; uniform float progress, ratio;\nvec4 getFromColor(vec2 u){ return texture(A, u); }\nvec4 getToColor(vec2 u){ return texture(B, u); }\n"
                       + defaults(f.read_text("utf-8")) + "\nvoid main(){ o = transition(vuv); }") for f in (W / "shaders").glob("tr_*.glsl")}
FX = {f.stem[3:]: prog("uniform sampler2D src; uniform float t, amt; uniform vec2 res;\nvec4 tex(vec2 u){ return texture(src, u); }\n" + f.read_text("utf-8")
                       + "\nvoid main(){ o = effect(vuv); }") for f in (W / "shaders").glob("fx_*.glsl")}


def target(size=(w, h), comps=4):
    tx = ctx.texture(size, comps)
    tx.repeat_x = tx.repeat_y = False
    return tx, ctx.framebuffer([tx])


def draw(pr, fbo, tex=(), **uni):
    p, vao = pr
    fbo.use()
    for i, (name, tx) in enumerate(tex):
        tx.use(i)
        p[name] = i
    for k, v in uni.items():
        if k in p:
            p[k] = v
    vao.render(moderngl.TRIANGLES)


rows = [tuple(map(float, x.split())) for x in (W / "look.cube").read_text("ascii").splitlines() if x[:1].isdigit()]
n = round(len(rows) ** (1 / 3))
lut = ctx.texture3d((n, n, n), 3, np.array(rows, "f4").tobytes(), dtype="f4")
lut.repeat_x = lut.repeat_y = lut.repeat_z = False

clips, s = TL["clips"], 0.0
for c in clips:
    c["start"] = s
    s += c["len"] - c.get("tr", {}).get("d", 0)
total = max(c["start"] + c["len"] for c in clips)


class Reader:
    def __init__(self, c):
        self.q = queue.Queue(8)
        self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", str(c["in"]), "-i", str(W / c["src"]), "-t", str(c["len"]), "-vf",
                                   f"fps={fps},scale={w}:{h},format=nv12", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, bufsize=0)
        threading.Thread(target=self.run, daemon=True).start()
        self.Y, self.C = ctx.texture((w, h), 1), ctx.texture((w // 2, h // 2), 2)
        for tx in (self.Y, self.C):
            tx.repeat_x = tx.repeat_y = False
        self.rgb, self.last = [target(), target()], None

    def run(self):
        size = w * h * 3 // 2
        while True:
            b = bytearray(size)
            v, got = memoryview(b), 0
            while got < size:
                k = self.p.stdout.readinto(v[got:])
                if not k:
                    self.q.put(None)
                    return
                got += k
            self.q.put(b)

    def frame(self, c):
        b = self.q.get() if self.last != "end" else None
        if b is None:
            self.last = "end"
        else:
            m = memoryview(b)
            self.Y.write(m[:w * h])
            self.C.write(m[w * h:])
            draw(YUV, self.rgb[0][1], (("Y", self.Y), ("C", self.C)))
            if c.get("lut"):
                draw(LUT, self.rgb[1][1], (("src", self.rgb[0][0]), ("lut", lut)), n=float(n))
        return self.rgb[1 if c.get("lut") else 0][0]


inp, flt = [], []
for i, c in enumerate(clips):
    inp += ["-ss", str(c["in"]), "-t", str(c["len"]), "-i", str(W / c["src"])]
    flt.append(f"[{i + 1}:a]adelay={int(c['start'] * 1000)}:all=1[a{i}]")
enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "nv12", "-s", f"{w}x{h}", "-r", str(fps), "-color_range", "tv",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-i", "-", *inp, "-filter_complex",
                        ";".join(flt) + ";" + "".join(f"[a{i}]" for i in range(len(clips))) + f"amix=inputs={len(clips)}:duration=longest:normalize=0[a]",
                        "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-crf", "18", "-preset", PRESET, "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                        "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", OUT],
                       stdin=subprocess.PIPE, bufsize=0)
outq = queue.Queue(8)


def feed():
    while (b := outq.get()) is not None:
        enc.stdin.write(b)
    enc.stdin.close()


th = threading.Thread(target=feed)
th.start()
ping = [target(), target()]
pack = target((w, h * 3 // 2), 1)
pbo = [ctx.buffer(reserve=w * h * 3 // 2) for _ in range(3)]
readers, gpu, t0 = {}, 0.0, time.time()
N = round(total * fps)
for f in range(N):
    t = f / fps
    live = [i for i, c in enumerate(clips) if c["start"] - 1e-6 <= t < c["start"] + c["len"] - 1e-6]
    for i in list(readers):
        if i not in live:
            readers.pop(i).p.kill()
    tx = []
    for i in live:
        if i not in readers:
            readers[i] = Reader(clips[i])
        tx.append(readers[i].frame(clips[i]))
    g0 = time.perf_counter()
    cur, k = tx[0], 0
    if len(tx) > 1:
        tr = clips[live[0]]["tr"]
        draw(TR[tr["k"]], ping[0][1], (("A", tx[0]), ("B", tx[1])), progress=min(1.0, (t - clips[live[1]]["start"]) / tr["d"]), ratio=w / h)
        cur, k = ping[0][0], 1
    for e in TL["fx"]:
        if e["start"] <= t < e["start"] + e["dur"]:
            draw(FX[e["k"]], ping[k][1], (("src", cur),), t=t - e["start"], amt=e["amt"], res=(float(w), float(h)))
            cur, k = ping[k][0], 1 - k
    draw(PACK, pack[1], (("src", cur),), res=(float(w), float(h)))
    pack[1].read_into(pbo[f % 3], components=1, alignment=1)
    if f >= 2:
        outq.put(pbo[(f - 2) % 3].read())
    gpu += time.perf_counter() - g0
for f in range(max(0, N - 2), N):
    outq.put(pbo[f % 3].read())
outq.put(None)
th.join()
enc.wait()
el = time.time() - t0
print(json.dumps({"video_s": round(total, 2), "export_s": round(el, 1), "fps": round(N / el, 1), "gl_s": round(gpu, 1), "rc": enc.returncode}))
