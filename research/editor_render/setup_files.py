"""Bản thử dựng hình (bước 1, docs/editor-plan.md) — KHÔNG thuộc app. Tạo shader, LUT, timeline và video mẫu vào thư mục làm việc.

  python setup_files.py <thư mục làm việc>      # cần ffmpeg trong PATH
Chuyển cảnh lấy nguyên từ github.com/gl-transitions/gl-transitions (MIT, tác giả gre, commit fb93ad3)."""
import json
import subprocess
import sys
from pathlib import Path

W = Path(sys.argv[1])
(W / "shaders").mkdir(parents=True, exist_ok=True)

TRANS = {
    "fade": """// gl-transitions · Author: gre · License: MIT
vec4 transition (vec2 uv) { return mix(getFromColor(uv), getToColor(uv), progress); }
""",
    "circleopen": """// gl-transitions · Author: gre · License: MIT
uniform float smoothness; // = 0.3
uniform bool opening; // = true
const vec2 center = vec2(0.5, 0.5);
const float SQRT_2 = 1.414213562373;
vec4 transition (vec2 uv) {
  float x = opening ? progress : 1.-progress;
  float m = smoothstep(-smoothness, 0.0, SQRT_2*distance(center, uv) - x*(1.+smoothness));
  return mix(getFromColor(uv), getToColor(uv), opening ? 1.-m : m);
}
""",
    "wipe": """// gl-transitions · Author: gre · License: MIT
uniform vec2 direction; // = vec2(1.0, -1.0)
uniform float smoothness; // = 0.5
const vec2 center = vec2(0.5, 0.5);
vec4 transition (vec2 uv) {
  vec2 v = normalize(direction);
  v /= abs(v.x)+abs(v.y);
  float d = v.x * center.x + v.y * center.y;
  float m = (1.0-step(progress, 0.0)) *
    (1.0 - smoothstep(-smoothness, 0.0, v.x * uv.x + v.y * uv.y - (d-0.5+progress*(1.+smoothness))));
  return mix(getFromColor(uv), getToColor(uv), m);
}
"""}
# hiệu ứng: tex(uv) = ảnh đã ghép, t = giây trong hiệu ứng, amt 0..1, res = cỡ khung (pixel)
FX = {
    "mirror": "vec4 effect(vec2 uv) { return tex(vec2(uv.x < 0.5 ? uv.x : 1.0 - uv.x, uv.y)); }\n",
    "shake": """vec4 effect(vec2 uv) {
  float a = max(4.0, min(res.x, res.y) * 0.02 * (0.5 + amt));
  vec2 m = vec2(a) / (res + 2.0 * a);
  vec2 o = vec2(sin(t * 37.0), sin(t * 29.0 + 1.0)) * m;
  return tex(m + o + uv * (1.0 - 2.0 * m));
}
""",
    "rgb": """vec4 effect(vec2 uv) {
  float d = (3.0 + 14.0 * amt) / res.x;
  return vec4(tex(uv + vec2(d, 0.0)).r, tex(uv).g, tex(uv - vec2(d, 0.0)).b, 1.0);
}
""",
    "pixel": """vec4 effect(vec2 uv) {
  float s = floor(8.0 + 32.0 * amt);
  vec2 c = (floor(uv * res / s) + 0.5) * s / res;
  return tex(min(c, vec2(1.0) - 0.5 / res));
}
""",
    "fisheye": """vec4 effect(vec2 uv) {
  vec2 p = (uv - 0.5) * res / length(res) * 2.0;
  float r2 = dot(p, p);
  vec2 q = p * (1.0 + (0.2 + 0.5 * amt) * (r2 - 1.0) * 0.5);
  return tex(clamp(q * length(res) / 2.0 / res + 0.5, 0.0, 1.0));
}
"""}
for k, s in TRANS.items():
    (W / "shaders" / f"tr_{k}.glsl").write_text(s, "utf-8")
for k, s in FX.items():
    (W / "shaders" / f"fx_{k}.glsl").write_text(s, "utf-8")

N = 17                                             # LUT .cube kiểu phim: ngả cam ở sáng, xanh ở tối
out = [f"LUT_3D_SIZE {N}"]
for b in range(N):
    for g in range(N):
        for r in range(N):
            R, G, B = r / (N - 1), g / (N - 1), b / (N - 1)
            y = 0.2126 * R + 0.7152 * G + 0.0722 * B
            c = [R + 0.12 * (y - 0.4), G + 0.02 * (y - 0.4), B - 0.14 * (y - 0.4)]
            out.append(" ".join(f"{min(1, max(0, v * v * (3 - 2 * v) * 0.5 + v * 0.5)):.6f}" for v in c))
(W / "look.cube").write_text("\n".join(out) + "\n", "ascii")

clips = [{"src": f"c{i}.mp4", "in": 0.5, "len": 6.0} for i in range(4)]
for c, k in zip(clips, ("fade", "circleopen", "wipe")):
    c["tr"] = {"k": k, "d": 0.5}
clips[1]["lut"] = 1
fx = [{"k": k, "start": s, "dur": 3.0, "amt": 0.5} for k, s in (("mirror", 1), ("shake", 5), ("rgb", 9), ("pixel", 13.5), ("fisheye", 18))]
(W / "timeline.json").write_text(json.dumps({"w": 1080, "h": 1920, "fps": 30, "clips": clips, "fx": fx}, indent=1), "utf-8")

SRC = ["mandelbrot=s=1080x1920:r=30:end_scale=0.02:end_pts=300", "testsrc2=s=1080x1920:r=30",
       "gradients=s=1080x1920:r=30:n=8:speed=0.06:seed=4", "mandelbrot=s=1080x1920:r=30:start_x=-0.75:start_y=0.1:start_scale=0.4:end_scale=0.01:end_pts=300"]
for i, s in enumerate(SRC):
    f = W / f"c{i}.mp4"
    if not f.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", s, "-f", "lavfi", "-i", f"sine=f={220 + 110 * i}", "-t", "8",
                        "-vf", "noise=alls=4:allf=t,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", "16M", "-g", "30", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
                        "-c:a", "aac", str(f)], check=True)
print("ready", W)
