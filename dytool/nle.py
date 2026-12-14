"""Trình dựng phim kiểu CapCut cho từng video (người dùng 2026-12-04: "nghiên cứu tất cả các tính năng của CapCut, cho
hết vào, từ giao diện tới các thao tác"). Chạy trong cửa sổ Xem lại bản edit (studio.html + static/nle.js).

Cách nối với luồng edit sẵn có — NLE là lớp CUỐI CÙNG trên video thành phẩm:
- nguồn "main" = video thành phẩm của luồng tự động (lồng tiếng, phụ đề, intro / outro, mẫu edit đã có). Lần đầu dựng
  bằng NLE chép data/edited/p<pid>_<vid>.mp4 ra editproj/…/final_src.mp4 rồi mới ghi đè bản edit; luồng tự động dựng lại
  (sửa câu lồng tiếng, chữ intro / outro, Cài đặt riêng…) gọi `after_pipeline` -> chép bản mới làm final_src rồi dựng lại
  timeline lên trên. Nhờ vậy NLE không phải biết mẫu edit / intro kiểu gì.
- timeline.json (cùng thư mục dự án edit, Edit lại = xoá cả thư mục = timeline mới).

Dữ liệu timeline (đã qua `normalize`, mọi số bị kẹp, tên chọn từ danh mục, chữ ghi ra file ASS — không ghép thẳng vào
lệnh FFmpeg):
  canvas {ratio, bg: blur|color|image, bg_color, bg_image, bg_blur}, export {res, fps, quality, codec},
  tracks [{id, type: video|audio|text|sticker|effect|adjust, main, hide, mute, lock}] (đầu danh sách = trên cùng),
  clips [{id, track, type: video|image|audio|text|sticker|effect|filter|adjust, start, …}], markers [{t, c}].
Track chính (main) là track video có hút: đoạn xếp liền nhau, chuyển cảnh `tr` làm 2 đoạn gối lên nhau td giây
(giống CapCut). Đoạn media giữ `in` / `len` (giây trong nguồn) + `speed` hoặc `curve` (đường cong tốc độ); độ dài trên
timeline tính bằng `clip_dur` — nle.js có hàm giống hệt.

Dựng (`render`): 1 lệnh FFmpeg filter_complex — track chính = chuỗi đoạn (mỗi đoạn: nội dung -> chỉnh màu / bộ lọc /
LUT / phông xanh / mặt nạ -> xoay / thu phóng theo keyframe + hoạt ảnh -> đặt lên nền canvas) nối bằng xfade; các track
trên cùng dựng từ dưới lên: video / ảnh / sticker = overlay (chế độ hoà trộn = blend trên lớp trung tính), chữ = file ASS
(libass), hiệu ứng / bộ lọc / chỉnh màu = áp lên ảnh đã ghép trong khoảng thời gian của đoạn; tiếng = mọi đoạn có tiếng
(tốc độ, đảo ngược, đổi giọng, khử ồn, âm lượng theo keyframe, mờ vào / ra) adelay rồi amix."""
from __future__ import annotations

import colorsys
import hashlib
import json
import math
import re
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

VERSION = 1
FPS_STEP = 25            # chữ có hoạt ảnh: số mẫu / giây khi ghi ASS
KPIECES = 12             # đường cong tốc độ: số đoạn chia nguồn (nle.js dùng cùng số)
MAX_CLIPS = 400
MAX_TRACKS = 30

ID_RE = re.compile(r"[a-z0-9]{1,16}")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
ASSET_RE = re.compile(r"[0-9a-f]{16}\.(png|jpg|jpeg|webp|mp4|mov|webm|mp3|m4a|wav|aac|ogg|cube)")
SRC_RE = re.compile(r"main|orig|a:[0-9a-f]{16}\.[a-z0-9]{2,4}|st:[a-z0-9_]{1,24}|sfx:[a-z0-9_]{1,24}")
FONT_DIR = Path(__file__).parent / "assets" / "fonts"

_lock_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def _lock(pid: int, vid: str) -> threading.RLock:
    with _lock_guard:
        return _locks.setdefault(f"{pid}_{vid}", threading.RLock())


# ======================================================================================================================
# Danh mục (gửi nguyên cho nle.js — 1 nguồn duy nhất)
# ======================================================================================================================

TRACK_TYPES = {"video": ("video", "image"), "sticker": ("sticker",), "text": ("text",), "audio": ("audio",),
               "effect": ("effect",), "adjust": ("filter", "adjust")}

RATIOS = {"keep": "Gốc", "9:16": "9:16", "16:9": "16:9", "1:1": "1:1", "4:5": "4:5", "3:4": "3:4", "4:3": "4:3",
          "2:1": "2:1", "21:9": "21:9"}

# chuyển cảnh = tên xfade của FFmpeg
TRANSITIONS = {
    "fade": "Mờ dần", "dissolve": "Tan", "fadeblack": "Qua màu đen", "fadewhite": "Qua màu trắng",
    "fadegrays": "Qua xám", "distance": "Khoảng cách", "wipeleft": "Gạt trái", "wiperight": "Gạt phải",
    "wipeup": "Gạt lên", "wipedown": "Gạt xuống", "slideleft": "Trượt trái", "slideright": "Trượt phải",
    "slideup": "Trượt lên", "slidedown": "Trượt xuống", "smoothleft": "Lướt trái", "smoothright": "Lướt phải",
    "smoothup": "Lướt lên", "smoothdown": "Lướt xuống", "circleopen": "Mở tròn", "circleclose": "Đóng tròn",
    "circlecrop": "Khung tròn", "rectcrop": "Khung vuông", "horzopen": "Mở ngang", "horzclose": "Đóng ngang",
    "vertopen": "Mở dọc", "vertclose": "Đóng dọc", "diagtl": "Chéo trên trái", "diagbr": "Chéo dưới phải",
    "hlslice": "Lát ngang", "vuslice": "Lát dọc", "radial": "Quét tròn", "pixelize": "Vỡ điểm ảnh",
    "zoomin": "Phóng to", "hblur": "Nhoè ngang", "squeezeh": "Ép ngang", "squeezev": "Ép dọc",
    "coverleft": "Phủ trái", "revealright": "Lộ phải", "hlwind": "Gió", "wipetl": "Gạt góc",
}

# hoạt ảnh đoạn video / ảnh / sticker (Vào · Ra) và chữ
ANIMS = {"fade": "Hiện dần", "zoom_in": "Phóng to", "zoom_out": "Thu nhỏ", "slide_left": "Trượt từ trái",
         "slide_right": "Trượt từ phải", "slide_up": "Trượt lên", "slide_down": "Trượt xuống", "spin": "Xoay",
         "pop": "Nảy", "bounce": "Nhún"}
TEXT_ANIMS = {**ANIMS, "type": "Đánh máy", "blur": "Nhoè"}
LOOPS = {"pulse": "Nhịp đập", "shake": "Rung", "swing": "Đung đưa", "float": "Lơ lửng", "spinloop": "Quay tròn"}
TEXT_LOOPS = {**LOOPS, "blink": "Nhấp nháy", "rainbow": "Cầu vồng"}

BLENDS = {"normal": "Bình thường", "multiply": "Nhân", "screen": "Sáng lên", "overlay": "Phủ", "darken": "Tối hơn",
          "lighten": "Sáng hơn", "softlight": "Ánh sáng dịu", "hardlight": "Ánh sáng gắt", "difference": "Hiệu",
          "addition": "Cộng"}
MASKS = {"none": "Không", "rect": "Chữ nhật", "circle": "Tròn", "linear": "Tuyến tính", "mirror": "Gương",
         "heart": "Trái tim", "star": "Ngôi sao"}

SPEED_CURVES = {
    "montage": ("Dựng phim", [[0, 1], [0.3, 3.5], [0.5, 0.6], [0.7, 3.5], [1, 1]]),
    "hero": ("Anh hùng", [[0, 1.5], [0.35, 1.5], [0.5, 0.3], [0.65, 1.5], [1, 1.5]]),
    "bullet": ("Viên đạn", [[0, 3], [0.4, 3], [0.5, 0.25], [0.6, 3], [1, 3]]),
    "jump": ("Nhảy cắt", [[0, 1], [0.45, 1], [0.5, 5], [0.55, 1], [1, 1]]),
    "flash_in": ("Loé vào", [[0, 5], [0.3, 1], [1, 1]]),
    "flash_out": ("Loé ra", [[0, 1], [0.7, 1], [1, 5]]),
}

VOICES = {"none": "Không", "chipmunk": "Sóc chuột", "high": "Cao", "deep": "Trầm", "monster": "Quái vật",
          "robot": "Robot", "echo": "Vang", "radio": "Radio", "phone": "Điện thoại", "megaphone": "Loa phóng thanh",
          "cave": "Hang động", "underwater": "Dưới nước"}
_VOICE_AF = {
    "chipmunk": "rubberband=pitch=1.6", "high": "rubberband=pitch=1.25", "deep": "rubberband=pitch=0.8",
    "monster": "rubberband=pitch=0.6,aecho=0.8:0.5:30:0.3",
    "robot": "afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75",
    "echo": "aecho=0.8:0.85:350:0.35", "radio": "highpass=f=400,lowpass=f=3200,acompressor=threshold=0.1:ratio=4",
    "phone": "highpass=f=500,lowpass=f=2400,acrusher=bits=8:mix=0.3", "megaphone": "highpass=f=600,lowpass=f=3000,volume=2,asoftclip",
    "cave": "aecho=0.8:0.88:60|120|200:0.4|0.3|0.2", "underwater": "lowpass=f=500,aecho=0.8:0.6:40:0.3",
}

# hiệu ứng áp lên ảnh đã ghép (track Hiệu ứng). Mỗi mục: (tên, tạo chuỗi bộ lọc từ cường độ k 0..1, W, H)
def _fx_shake(k, W, H):
    a = max(4, int(min(W, H) * 0.02 * (0.5 + k)))
    return (f"scale={W + 2 * a}:{H + 2 * a},crop={W}:{H}:x='{a}+{a}*sin(t*37)':y='{a}+{a}*sin(t*29+1)'")


def _fx_zoom(k, W, H):
    z = 0.06 + 0.14 * k
    return (f"scale=w='2*trunc({W}*(1+{z:.3f}*abs(sin(t*PI*1.6)))/2)':h=-2:eval=frame,"
            f"crop={W}:{H}:x='(iw-{W})/2':y='(ih-{H})/2'")


EFFECTS = {
    "blur": ("Mờ", lambda k, W, H: f"boxblur={max(2, int(4 + 22 * k))}:1"),
    "bw": ("Đen trắng", lambda k, W, H: "hue=s=0,eq=contrast=1.15"),
    "sepia": ("Hoài cổ", lambda k, W, H: "colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131,"
                                          f"noise=alls={int(6 + 14 * k)}:allf=t,vignette=angle=PI/4"),
    "vignette": ("Tối góc", lambda k, W, H: f"vignette=angle={0.4 + 0.9 * k:.3f}"),
    "grain": ("Nhiễu hạt", lambda k, W, H: f"noise=alls={int(10 + 35 * k)}:allf=t"),
    "rgb": ("Tách màu RGB", lambda k, W, H: f"format=gbrp,rgbashift=rh={-int(3 + 14 * k)}:bh={int(3 + 14 * k)}"),
    "shake": ("Rung lắc", _fx_shake),
    "zoom": ("Nhịp phóng to", _fx_zoom),
    "flash": ("Loé sáng", lambda k, W, H: f"eq=brightness='{0.25 + 0.5 * k:.3f}*max(0,1-mod(t,0.6)*4)':eval=frame"),
    "strobe": ("Nhấp nháy", lambda k, W, H: f"eq=brightness='{0.15 + 0.35 * k:.3f}*gt(sin(t*PI*8),0)':eval=frame"),
    "glitch": ("Glitch", lambda k, W, H: f"format=gbrp,rgbashift=rh={-int(6 + 12 * k)}:gv={int(3 + 6 * k)}:bh={int(5 + 10 * k)},"
                                         f"noise=alls={int(8 + 20 * k)}:allf=t,"
                                         f"scale={W + 24}:{H},crop={W}:{H}:x='12+12*gt(sin(t*53),0.7)*sin(t*91)':y=0"),
    "vhs": ("VHS", lambda k, W, H: f"format=gbrp,rgbashift=rh=-4:bh=4,eq=saturation=1.3:contrast=1.1,"
                                   f"noise=alls={int(12 + 18 * k)}:allf=t,gblur=sigma=0.8"),
    "pixel": ("Vỡ điểm ảnh", lambda k, W, H: f"pixelize=w={int(8 + 32 * k)}:h={int(8 + 32 * k)}"),
    "mirror": ("Gương", lambda k, W, H: f"crop={W // 4 * 2}:{H}:0:0,split[_l][_r];[_r]hflip[_rf];[_l][_rf]hstack"),
    "invert": ("Âm bản", lambda k, W, H: "negate"),
    "sketch": ("Phác thảo", lambda k, W, H: "edgedetect=mode=colormix:high=0.15:low=0.05"),
    "fisheye": ("Mắt cá", lambda k, W, H: f"lenscorrection=k1={-0.2 - 0.5 * k:.3f}:k2=0.05"),
    "letterbox": ("Viền điện ảnh", lambda k, W, H: f"drawbox=x=0:y=0:w=iw:h={int(H * (0.06 + 0.08 * k))}:color=black:t=fill,"
                                                   f"drawbox=x=0:y=ih-{int(H * (0.06 + 0.08 * k))}:w=iw:h={int(H * (0.06 + 0.08 * k))}:color=black:t=fill"),
    "dream": ("Mơ màng", lambda k, W, H: f"split[_a][_b];[_b]gblur=sigma={10 + 20 * k:.1f}[_g];[_a][_g]blend=all_mode=screen:all_opacity={0.35 + 0.4 * k:.2f}"),
    "ghost": ("Bóng mờ", lambda k, W, H: f"lagfun=decay={0.9 + 0.08 * k:.3f}"),
    "split2": ("Chia đôi", lambda k, W, H: f"scale={W}:{H // 4 * 2},split[_a][_b];[_a][_b]vstack,scale={W}:{H}"),
    "split3": ("Chia ba", lambda k, W, H: f"scale={W}:{H // 6 * 2},split=3[_a][_b][_c];[_a][_b][_c]vstack=3,scale={W}:{H}"),
    "warm": ("Ấm lên", lambda k, W, H: f"colortemperature=temperature={int(5200 - 2000 * k)}"),
    "cool": ("Lạnh đi", lambda k, W, H: f"colortemperature=temperature={int(8000 + 3000 * k)}"),
}

# bộ lọc màu (track Chỉnh màu hoặc gắn vào 1 đoạn) = bộ tham số chỉnh màu; amt 0..1 trộn từ gốc tới bộ lọc
FILTERS = {
    "vivid": ("Rực rỡ", {"sat": 0.55, "contrast": 0.18, "sharp": 0.3}),
    "bright": ("Sáng trong", {"bright": 0.22, "expo": 0.12, "sat": 0.15, "contrast": -0.05}),
    "cinema": ("Điện ảnh", {"contrast": 0.3, "sat": -0.2, "temp": -0.1, "sh": -0.25, "vig": 0.35, "grain": 0.1}),
    "teal": ("Xanh cam", {"temp": 0.15, "contrast": 0.2, "hsl": {"b": [0, 0.3, 0], "c": [0, 0.3, 0], "r": [0, 0.2, 0]}}),
    "warm": ("Ấm áp", {"temp": 0.4, "sat": 0.1, "bright": 0.05}),
    "cool": ("Mát lạnh", {"temp": -0.4, "sat": -0.05, "contrast": 0.05}),
    "retro": ("Cổ điển", {"sat": -0.35, "contrast": -0.1, "fade": 0.4, "temp": 0.2, "grain": 0.3, "vig": 0.3}),
    "film": ("Phim nhựa", {"fade": 0.25, "contrast": 0.15, "sat": -0.1, "grain": 0.35, "temp": 0.1}),
    "bw": ("Đen trắng", {"sat": -1, "contrast": 0.25}),
    "noir": ("Noir", {"sat": -1, "contrast": 0.55, "bright": -0.08, "vig": 0.5}),
    "dreamy": ("Mơ màng", {"bright": 0.15, "contrast": -0.2, "sat": -0.1, "fade": 0.3, "hue": -6}),
    "food": ("Món ăn", {"sat": 0.35, "temp": 0.25, "contrast": 0.1, "sharp": 0.3}),
    "fresh": ("Tươi mát", {"sat": 0.25, "temp": -0.15, "bright": 0.1, "hsl": {"g": [0, 0.3, 0.1]}}),
    "pink": ("Hồng", {"tint": 0.35, "bright": 0.08, "sat": 0.1}),
    "moody": ("Trầm buồn", {"sat": -0.4, "contrast": 0.2, "bright": -0.1, "temp": -0.15, "sh": -0.2}),
    "hdr": ("HDR", {"contrast": 0.35, "hl": -0.4, "sh": 0.4, "sat": 0.25, "sharp": 0.5}),
}

ADJ_KEYS = {"bright": (-1, 1), "contrast": (-1, 1), "sat": (-1, 1), "expo": (-1, 1), "temp": (-1, 1), "tint": (-1, 1),
            "hue": (-180, 180), "sharp": (0, 1), "vig": (0, 1), "grain": (0, 1), "hl": (-1, 1), "sh": (-1, 1),
            "fade": (0, 1)}
HSL_COLORS = ("r", "y", "g", "c", "b", "m")

# phông chữ: khoá -> (tên hiện, file trong assets/fonts, tên cho libass, \b mặc định)
FONTS = {
    "bvp8": ("Be Vietnam Pro ExtraBold", "BeVietnamPro-ExtraBold.ttf", "Be Vietnam Pro ExtraBold", 0),
    "bvp7": ("Be Vietnam Pro Bold", "BeVietnamPro-Bold.ttf", "Be Vietnam Pro", 1),
    "bvp6": ("Be Vietnam Pro SemiBold", "BeVietnamPro-SemiBold.ttf", "Be Vietnam Pro SemiBold", 0),
    "bvp5": ("Be Vietnam Pro Medium", "BeVietnamPro-Medium.ttf", "Be Vietnam Pro Medium", 0),
    "bvp4": ("Be Vietnam Pro", "BeVietnamPro-Regular.ttf", "Be Vietnam Pro", 0),
    "anton": ("Anton", "nle/Anton-Regular.ttf", "Anton", 0),
    "bangers": ("Bangers", "nle/Bangers-Regular.ttf", "Bangers", 0),
    "bungee": ("Bungee", "nle/Bungee-Regular.ttf", "Bungee", 0),
    "chakra": ("Chakra Petch", "nle/ChakraPetch-Bold.ttf", "Chakra Petch", 1),
    "lobster": ("Lobster", "nle/Lobster-Regular.ttf", "Lobster", 0),
    "pacifico": ("Pacifico", "nle/Pacifico-Regular.ttf", "Pacifico", 0),
    "patrick": ("Patrick Hand", "nle/PatrickHand-Regular.ttf", "Patrick Hand", 0),
    "paytone": ("Paytone One", "nle/PaytoneOne-Regular.ttf", "Paytone One", 0),
}

# mẫu chữ (thư viện Chữ): kiểu + hoạt ảnh
TEXT_PRESETS = [
    {"n": "Chữ thường", "font": "bvp8", "color": "#ffffff", "stroke_w": 0.0},
    {"n": "Viền đen", "font": "bvp8", "color": "#ffffff", "stroke": "#000000", "stroke_w": 0.12},
    {"n": "Vàng nổi", "font": "bvp8", "color": "#ffd60a", "stroke": "#000000", "stroke_w": 0.14, "shadow": True},
    {"n": "Nền đen", "font": "bvp7", "color": "#ffffff", "bg": True, "bg_color": "#000000", "bg_alpha": 0.75},
    {"n": "Nền trắng", "font": "bvp7", "color": "#111111", "bg": True, "bg_color": "#ffffff", "bg_alpha": 1.0},
    {"n": "Đỏ cảnh báo", "font": "bvp8", "color": "#ffffff", "bg": True, "bg_color": "#e11d48", "bg_alpha": 1.0},
    {"n": "Tiêu đề lớn", "font": "anton", "color": "#ffffff", "stroke": "#000000", "stroke_w": 0.08, "size": 0.085,
     "anim_in": {"k": "pop", "d": 0.5}},
    {"n": "Truyện tranh", "font": "bangers", "color": "#ffe14d", "stroke": "#1a1a1a", "stroke_w": 0.16, "size": 0.07,
     "anim_in": {"k": "bounce", "d": 0.6}},
    {"n": "Neon", "font": "bungee", "color": "#7df9ff", "stroke": "#0066ff", "stroke_w": 0.08, "shadow": True,
     "shadow_color": "#00b3ff", "loop": {"k": "blink", "sp": 0.5}},
    {"n": "Viết tay", "font": "patrick", "color": "#ffffff", "shadow": True, "size": 0.06,
     "anim_in": {"k": "type", "d": 1.2}},
    {"n": "Mềm mại", "font": "pacifico", "color": "#ffffff", "shadow": True, "shadow_color": "#000000", "size": 0.06,
     "anim_in": {"k": "fade", "d": 0.6}},
    {"n": "Lobster", "font": "lobster", "color": "#ff7aa2", "stroke": "#ffffff", "stroke_w": 0.08, "size": 0.065},
    {"n": "Công nghệ", "font": "chakra", "color": "#00ffa3", "stroke": "#002b1c", "stroke_w": 0.06,
     "anim_in": {"k": "type", "d": 0.8}},
    {"n": "Đánh máy", "font": "bvp6", "color": "#ffffff", "bg": True, "bg_color": "#000000", "bg_alpha": 0.6,
     "anim_in": {"k": "type", "d": 1.0}},
    {"n": "Trượt lên", "font": "bvp8", "color": "#ffffff", "stroke": "#000000", "stroke_w": 0.1,
     "anim_in": {"k": "slide_up", "d": 0.4}, "anim_out": {"k": "fade", "d": 0.3}},
    {"n": "Cầu vồng", "font": "paytone", "color": "#ff4d4d", "stroke": "#000000", "stroke_w": 0.1,
     "loop": {"k": "rainbow", "sp": 1.0}},
]

STICKERS = {
    "arrow_r": "Mũi tên phải", "arrow_l": "Mũi tên trái", "arrow_d": "Mũi tên xuống", "arrow_u": "Mũi tên lên",
    "circle": "Khoanh tròn", "rect": "Khung", "star": "Ngôi sao", "heart": "Trái tim", "check": "Dấu đúng",
    "cross": "Dấu sai", "bubble": "Bong bóng thoại", "exclaim": "Chấm than", "question": "Dấu hỏi",
    "sparkle": "Lấp lánh", "bolt": "Tia chớp", "sub": "Nút Đăng ký", "follow": "Nút Theo dõi", "like": "Nút Thích",
    "hot": "Nhãn HOT", "new": "Nhãn MỚI", "underline": "Gạch chân", "marker": "Bút dạ quang",
}

SFX = {"whoosh": "Vút", "pop": "Bụp", "ding": "Ding", "click": "Tách", "boom": "Bùm", "rise": "Dâng lên",
       "drop": "Rơi xuống", "beep": "Bíp", "swish": "Lướt", "tick": "Tích tắc"}
_SFX_SRC = {
    "whoosh": "anoisesrc=c=pink:d=0.9:a=0.6,highpass=f=300,lowpass=f=4000,afade=t=in:d=0.55,afade=t=out:st=0.55:d=0.35",
    "pop": "sine=f=700:d=0.12,afade=t=out:st=0.02:d=0.1,volume=1.5",
    "ding": "sine=f=1320:d=1.2,afade=t=out:st=0:d=1.2:curve=exp",
    "click": "anoisesrc=c=white:d=0.03:a=0.8,highpass=f=2000",
    "boom": "sine=f=50:d=1.4,afade=t=out:st=0.05:d=1.3:curve=exp,volume=4",
    "rise": "aevalsrc='0.5*sin(2*PI*(200*t+300*t*t))':d=2,afade=t=in:d=1.5,afade=t=out:st=1.8:d=0.2",
    "drop": "aevalsrc='0.5*sin(2*PI*(900*t-180*t*t))':d=1.6,afade=t=out:st=0.6:d=1",
    "beep": "sine=f=1000:d=0.35,afade=t=out:st=0.3:d=0.05",
    "swish": "anoisesrc=c=white:d=0.4:a=0.4,bandpass=f=3000:w=2000,afade=t=in:d=0.2,afade=t=out:st=0.2:d=0.2",
    "tick": "sine=f=2400:d=0.03,afade=t=out:d=0.03,apad=pad_dur=0.47,aloop=loop=3:size=22050",
}

EXPORT_RES = {0: "Như video gốc", 480: "480p", 720: "720p", 1080: "1080p", 1440: "2K", 2160: "4K"}
EXPORT_FPS = {0: "Như video gốc", 24: "24", 25: "25", 30: "30", 50: "50", 60: "60"}
QUALITY = {"low": ("Nhẹ", 26), "normal": ("Khuyên dùng", 21), "high": ("Cao", 18), "max": ("Cao nhất", 15)}
CODECS = {"h264": "H.264", "h265": "H.265 (HEVC)"}


def _font_ratio(path: Path) -> float:
    """em / (ascent + descent của Windows) — libass đo cỡ chữ theo chiều cao ô chữ, trình duyệt theo em."""
    try:
        b = path.read_bytes()
        n = struct.unpack(">H", b[4:6])[0]
        tabs = {}
        for i in range(n):
            tag, _cs, off, _ln = struct.unpack(">4sIII", b[12 + 16 * i:28 + 16 * i])
            tabs[tag] = off
        upm = struct.unpack(">H", b[tabs[b"head"] + 18:tabs[b"head"] + 20])[0]
        o = tabs[b"OS/2"]
        asc, desc = struct.unpack(">HH", b[o + 74:o + 78])
        return upm / max(1, asc + desc)
    except (OSError, KeyError, struct.error):
        return 0.8


_ratios: dict[str, float] = {}


def font_ratio(key: str) -> float:
    if key not in _ratios:
        _ratios[key] = _font_ratio(FONT_DIR / FONTS[key][1])
    return _ratios[key]


def catalogs() -> dict:
    return {
        "ratios": RATIOS, "transitions": TRANSITIONS, "anims": ANIMS, "text_anims": TEXT_ANIMS, "loops": LOOPS,
        "text_loops": TEXT_LOOPS, "blends": BLENDS, "masks": MASKS,
        "curves": {k: {"n": v[0], "pts": v[1]} for k, v in SPEED_CURVES.items()},
        "voices": VOICES, "effects": {k: v[0] for k, v in EFFECTS.items()},
        "filters": {k: {"n": v[0], "adj": v[1]} for k, v in FILTERS.items()},
        "fonts": {k: {"n": v[0], "file": v[1], "ratio": round(font_ratio(k), 4)} for k, v in FONTS.items()},
        "text_presets": TEXT_PRESETS, "stickers": STICKERS, "sfx": SFX,
        "export_res": EXPORT_RES, "export_fps": EXPORT_FPS, "quality": {k: v[0] for k, v in QUALITY.items()},
        "codecs": CODECS, "kpieces": KPIECES,
    }


# ======================================================================================================================
# Đường dẫn, nguồn
# ======================================================================================================================

def pdir(data: Path, pid: int, vid: str) -> Path:
    from .editproj import pdir as p
    return p(data, pid, vid)


def edited_path(data: Path, pid: int, vid: str) -> Path:
    return Path(data) / "edited" / f"p{int(pid)}_{vid}.mp4"


def cache_dir(data: Path) -> Path:
    d = Path(data) / "nle_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


_probe_cache: dict[tuple, dict] = {}


def probe(path: Path) -> dict:
    """{dur, w, h, fps, audio, video} — nhớ theo (đường dẫn, giờ sửa, cỡ)."""
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key in _probe_cache:
        return _probe_cache[key]
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration:stream=codec_type,width,height,r_frame_rate,duration",
                        "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = {"dur": 0.0, "w": 0, "h": 0, "fps": 30.0, "audio": False, "video": False}
    try:
        j = json.loads(r.stdout or "{}")
        out["dur"] = float((j.get("format") or {}).get("duration") or 0)
        for s in j.get("streams", []):
            if s.get("codec_type") == "video" and not out["video"]:
                out.update(video=True, w=int(s.get("width") or 0), h=int(s.get("height") or 0))
                a, _, b = str(s.get("r_frame_rate") or "30/1").partition("/")
                try:
                    f = float(a) / float(b or 1)
                    out["fps"] = f if 1 <= f <= 120 else 30.0
                except (ValueError, ZeroDivisionError):
                    pass
            elif s.get("codec_type") == "audio":
                out["audio"] = True
    except (ValueError, TypeError):
        pass
    _probe_cache[key] = out
    return out


def _stat(p: Path) -> list | None:
    try:
        st = p.stat()
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return None


def main_source(data: Path, pid: int, vid: str) -> Path | None:
    """Video thành phẩm của luồng tự động (chưa qua NLE). Bản edit bị luồng khác ghi lại (khác bản NLE xuất lần cuối
    — `out` trong timeline.json) = bản mới của luồng tự động -> làm nguồn mới."""
    f = pdir(data, pid, vid) / "final_src.mp4"
    e = edited_path(data, pid, vid)
    if f.is_file():
        out = load_raw(data, pid, vid).get("out")
        cur = _stat(e)
        if out and cur and cur != out:
            with _lock(pid, vid):
                raw = load_raw(data, pid, vid)       # đọc lại trong khoá: export có thể vừa ghi xong `out`
                cur = _stat(e)
                if raw.get("out") and cur and cur != raw.get("out"):
                    _drop_default_tl(data, pid, vid, raw, f)
                    _copy(e, f)
                    raw["out"] = None
                    raw["rendered"] = ""
                    _write(data, pid, vid, raw)
        return f
    return e if e.is_file() else None


def _drop_default_tl(data: Path, pid: int, vid: str, raw: dict, old_main: Path) -> None:
    """Sắp thay nguồn "main" bằng bản mới của luồng tự động: timeline đã lưu mà vẫn là mặc định (so với nguồn CŨ) thì
    bỏ đi — không thì đoạn mặc định giữ độ dài cũ, nguồn mới dài hơn bị cắt mất phần cuối."""
    if not raw.get("tl") or not old_main.is_file():
        return
    old = {"kind": "video", **probe(old_main), "mt": int(old_main.stat().st_mtime)}

    def si(k):
        return old if k == "main" else source_info(data, pid, vid, k)
    try:
        if is_noop(normalize(raw["tl"], si), si):
            raw.pop("tl", None)
    except Exception:       # noqa: BLE001 — timeline hỏng: để normalize lo như cũ
        pass


def source_path(data: Path, pid: int, vid: str, key: str) -> Path | None:
    if not key or not SRC_RE.fullmatch(key):
        return None
    if key == "main":
        return main_source(data, pid, vid)
    if key == "orig":
        p = Path(data) / "raw" / f"{vid}.mp4"
        return p if p.is_file() else None
    if key.startswith("a:"):
        from .vtemplate import asset_path
        name = key[2:]
        if name.endswith(".cube"):
            from .vtemplate import tdir
            p = tdir(data) / "assets" / name
            return p if p.is_file() and ASSET_RE.fullmatch(name) else None
        return asset_path(data, name)
    if key.startswith("st:"):
        return sticker_png(data, key[3:])
    if key.startswith("sfx:"):
        return sfx_wav(data, key[4:])
    return None


def source_kind(path: Path) -> str:
    ext = path.suffix[1:].lower()
    if ext in ("png", "jpg", "jpeg", "webp"):
        return "image"
    if ext in ("mp3", "m4a", "wav", "aac", "ogg", "flac"):
        return "audio"
    return "video"


def source_info(data: Path, pid: int, vid: str, key: str) -> dict | None:
    p = source_path(data, pid, vid, key)
    if not p:
        return None
    kind = source_kind(p)
    if kind == "image":
        try:
            from PIL import Image
            with Image.open(p) as im:
                w, h = im.size
        except Exception:      # noqa: BLE001
            return None
        return {"kind": "image", "dur": 0.0, "w": w, "h": h, "fps": 30.0, "audio": False, "video": True,
                "mt": int(p.stat().st_mtime)}
    info = probe(p)
    if kind == "video" and not info["video"]:
        kind = "audio"
    return {"kind": kind, **info, "mt": int(p.stat().st_mtime)}


def strip_n(dur: float) -> int:
    return int(min(60, max(6, dur / 1.0)))


def preview_image(data: Path, src: Path, what: str) -> Path | None:
    """Dải khung hình (strip) / dạng sóng (wave) của 1 nguồn cho dòng thời gian — nhớ theo file + giờ sửa."""
    st = src.stat()
    h = hashlib.md5(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}|{what}".encode()).hexdigest()[:20]
    out = cache_dir(data) / f"{h}.{'jpg' if what == 'strip' else 'png'}"
    if out.is_file():
        return out
    tmp = out.with_name(f"tmp{threading.get_ident()}_" + out.name)
    kind = source_kind(src)
    if what == "strip":
        if kind == "image":
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", "scale=-2:72", "-frames:v", "1",
                   "-q:v", "5", str(tmp)]
        else:
            dur = max(0.5, probe(src)["dur"])
            n = strip_n(dur)
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf",
                   f"fps={n / dur:.5f},scale=-2:72,tile={n}x1", "-frames:v", "1", "-q:v", "5", str(tmp)]
    else:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter_complex",
               "aformat=channel_layouts=mono,showwavespic=s=2400x64:colors=#7dd3c8", "-frames:v", "1", str(tmp)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        return None
    tmp.replace(out)
    return out


# ---------------- sticker / hiệu ứng âm thanh dựng sẵn ----------------

def sticker_png(data: Path, name: str) -> Path | None:
    if name not in STICKERS:
        return None
    d = Path(data) / "nle_cache" / "stickers"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{name}_v1.png"
    if not out.is_file():
        img = _draw_sticker(name)
        tmp = out.with_suffix(f".tmp{threading.get_ident()}.png")
        img.save(tmp)
        tmp.replace(out)
    return out


def _draw_sticker(name: str):
    from PIL import Image, ImageDraw, ImageFont
    S = 512
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    red, yellow, white, black = (239, 35, 60, 255), (255, 214, 10, 255), (255, 255, 255, 255), (20, 20, 20, 255)
    font = lambda sz: ImageFont.truetype(str(FONT_DIR / "BeVietnamPro-ExtraBold.ttf"), sz)

    def arrow(rot):
        pts = [(60, 206), (300, 206), (300, 110), (460, 256), (300, 402), (300, 306), (60, 306)]
        a = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(a).polygon(pts, fill=red, outline=white, width=14)
        return a.rotate(rot, resample=Image.BICUBIC)

    def star(cx, cy, r1, r2, n=5, fill=yellow, outline=None, width=0):
        pts = []
        for i in range(n * 2):
            r = r1 if i % 2 == 0 else r2
            a = -math.pi / 2 + i * math.pi / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        d.polygon(pts, fill=fill, outline=outline, width=width)

    def button(text, bg):
        d.rounded_rectangle((20, 170, 492, 342), radius=40, fill=bg, outline=white, width=8)
        f = font(78)
        w = d.textlength(text, font=f)
        d.text(((S - w) / 2, 256), text, font=f, fill=white, anchor="lm")

    if name.startswith("arrow"):
        return arrow({"arrow_r": 0, "arrow_u": 90, "arrow_l": 180, "arrow_d": 270}[name])
    if name == "circle":
        d.ellipse((40, 90, 472, 422), outline=red, width=26)
    elif name == "rect":
        d.rectangle((40, 100, 472, 412), outline=yellow, width=24)
    elif name == "star":
        star(256, 270, 230, 95, outline=(180, 120, 0, 255), width=10)
    elif name == "heart":
        d.ellipse((60, 90, 270, 300), fill=red)
        d.ellipse((242, 90, 452, 300), fill=red)
        d.polygon([(72, 235), (440, 235), (256, 455)], fill=red)
    elif name == "check":
        d.line([(80, 270), (210, 400), (440, 120)], fill=(34, 197, 94, 255), width=70, joint="curve")
    elif name == "cross":
        d.line([(110, 110), (402, 402)], fill=red, width=70)
        d.line([(402, 110), (110, 402)], fill=red, width=70)
    elif name == "bubble":
        d.rounded_rectangle((30, 70, 482, 360), radius=70, fill=white, outline=black, width=10)
        d.polygon([(120, 350), (200, 350), (110, 460)], fill=white, outline=black)
        d.line([(120, 356), (110, 460), (200, 356)], fill=black, width=10)
    elif name in ("exclaim", "question"):
        d.ellipse((56, 56, 456, 456), fill=yellow if name == "exclaim" else (59, 130, 246, 255), outline=white, width=14)
        f = font(300)
        ch = "!" if name == "exclaim" else "?"
        w = d.textlength(ch, font=f)
        d.text(((S - w) / 2, 270), ch, font=f, fill=black if name == "exclaim" else white, anchor="lm")
    elif name == "sparkle":
        star(256, 256, 230, 40, n=4, fill=white)
        star(410, 110, 80, 16, n=4, fill=yellow)
        star(110, 400, 60, 12, n=4, fill=yellow)
    elif name == "bolt":
        d.polygon([(300, 20), (110, 290), (240, 290), (190, 492), (400, 200), (270, 200), (340, 20)], fill=yellow,
                  outline=(180, 120, 0, 255), width=8)
    elif name == "sub":
        button("ĐĂNG KÝ", red)
    elif name == "follow":
        button("THEO DÕI", (254, 44, 85, 255))
    elif name == "like":
        button("THÍCH", (24, 119, 242, 255))
    elif name in ("hot", "new"):
        star(256, 256, 240, 190, n=14, fill=red if name == "hot" else (34, 197, 94, 255))
        f = font(130)
        t = "HOT" if name == "hot" else "MỚI"
        w = d.textlength(t, font=f)
        d.text(((S - w) / 2, 262), t, font=f, fill=white, anchor="lm")
    elif name == "underline":
        d.line([(30, 300), (180, 285), (330, 296), (482, 280)], fill=red, width=34, joint="curve")
    elif name == "marker":
        d.rectangle((20, 196, 492, 316), fill=(255, 230, 0, 150))
    return im


def sfx_wav(data: Path, name: str) -> Path | None:
    if name not in SFX:
        return None
    d = Path(data) / "nle_cache" / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{name}_v1.wav"
    if not out.is_file():
        tmp = out.with_suffix(f".tmp{threading.get_ident()}.wav")
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", _SFX_SRC[name],
                            "-ac", "2", "-ar", "44100", str(tmp)], capture_output=True)
        if r.returncode or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(out)
    return out


# ======================================================================================================================
# Chuẩn hoá dữ liệu từ trình duyệt
# ======================================================================================================================

def _num(v, lo, hi, default):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f or f in (float("inf"), float("-inf")):
        return default
    return max(lo, min(hi, f))


def _col(v, default):
    return v.lower() if isinstance(v, str) and COLOR_RE.fullmatch(v) else default


def _pick(v, options, default):
    return v if isinstance(v, str) and v in options else default


def _id(v) -> str:
    s = str(v or "")
    return s if ID_RE.fullmatch(s) else ""


def _adj(a) -> dict:
    a = a if isinstance(a, dict) else {}
    out = {}
    for k, (lo, hi) in ADJ_KEYS.items():
        v = _num(a.get(k), lo, hi, 0.0)
        if v:
            out[k] = round(v, 4)
    hsl = a.get("hsl") if isinstance(a.get("hsl"), dict) else {}
    h2 = {}
    for c in HSL_COLORS:
        x = hsl.get(c)
        if isinstance(x, (list, tuple)) and len(x) == 3:
            vals = [round(_num(x[0], -1, 1, 0), 3), round(_num(x[1], -1, 1, 0), 3), round(_num(x[2], -1, 1, 0), 3)]
            if any(vals):
                h2[c] = vals
    if h2:
        out["hsl"] = h2
    return out


def _kf(k) -> dict:
    out = {}
    if not isinstance(k, dict):
        return out
    lim = {"x": (-2, 3), "y": (-2, 3), "scale": (0.02, 10), "rot": (-3600, 3600), "opacity": (0, 1), "volume": (0, 4)}
    for prop, (lo, hi) in lim.items():
        pts = k.get(prop)
        if not isinstance(pts, list):
            continue
        clean = {}
        for p in pts[:60]:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                t = round(_num(p[0], 0, 36000, 0), 3)
                clean[t] = round(_num(p[1], lo, hi, lo), 4)
        if clean:
            out[prop] = [[t, v] for t, v in sorted(clean.items())]
    return out


def _anim(a, options) -> dict | None:
    if not isinstance(a, dict) or a.get("k") not in options:
        return None
    return {"k": a["k"], "d": round(_num(a.get("d"), 0.1, 10, 0.5), 3)}


def _loop(a, options) -> dict | None:
    if not isinstance(a, dict) or a.get("k") not in options:
        return None
    return {"k": a["k"], "sp": round(_num(a.get("sp"), 0.1, 5, 1.0), 3)}


def _curve(c) -> list | None:
    if not isinstance(c, list) or len(c) < 2:
        return None
    pts = {}
    for p in c[:12]:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            pts[round(_num(p[0], 0, 1, 0), 4)] = round(_num(p[1], 0.1, 10, 1), 4)
    if len(pts) < 2:
        return None
    pts.setdefault(0.0, pts[min(pts)])
    pts.setdefault(1.0, pts[max(pts)])
    return [[k, v] for k, v in sorted(pts.items())]


def curve_speed(pts: list, p: float) -> float:
    """Tốc độ tại vị trí p (0..1 trong nguồn) — nội suy tuyến tính."""
    if p <= pts[0][0]:
        return pts[0][1]
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if p <= b:
            return va + (vb - va) * (p - a) / max(1e-9, b - a)
    return pts[-1][1]


def clip_dur(c: dict) -> float:
    """Độ dài trên dòng thời gian (nle.js: clipDur — giữ giống hệt)."""
    if c["type"] in ("video", "audio"):
        if c.get("curve"):
            L = c["len"] / KPIECES
            return round(sum(L / curve_speed(c["curve"], (k + 0.5) / KPIECES) for k in range(KPIECES)), 4)
        return round(c["len"] / c.get("speed", 1.0), 4)
    return c["dur"]


def default_export() -> dict:
    return {"res": 0, "fps": 0, "quality": "high", "codec": "h264"}


def default_timeline(info: dict | None) -> dict:
    dur = round(float((info or {}).get("dur") or 10.0), 3)
    return {
        "v": VERSION,
        "canvas": {"ratio": "keep", "bg": "blur", "bg_color": "#000000", "bg_image": "", "bg_blur": 0.5},
        "export": default_export(),
        "tracks": [{"id": "main", "type": "video", "main": True, "hide": False, "mute": False, "lock": False}],
        "clips": [_clip_defaults({"id": "c1", "track": "main", "type": "video", "src": "main", "in": 0.0, "len": dur,
                                  "name": "Video đã edit"})],
        "markers": [],
    }


def _clip_defaults(c: dict) -> dict:
    base = {"start": 0.0, "speed": 1.0, "volume": 1.0, "x": 0.5, "y": 0.5, "scale": 1.0, "rot": 0.0, "opacity": 1.0,
            "flip_h": False, "flip_v": False, "blend": "normal", "mute": False, "reverse": False, "fade_in": 0.0,
            "fade_out": 0.0, "voice": "none", "denoise": False, "normalize": False, "stab": False}
    return {**base, **c}


def normalize(tl: dict, srcinfo) -> dict:
    """Timeline từ trình duyệt -> bản sạch. `srcinfo(key)` -> thông tin nguồn hoặc None (nguồn không còn -> bỏ đoạn)."""
    tl = tl if isinstance(tl, dict) else {}
    out = {"v": VERSION}
    c = tl.get("canvas") if isinstance(tl.get("canvas"), dict) else {}
    out["canvas"] = {"ratio": _pick(c.get("ratio"), RATIOS, "keep"), "bg": _pick(c.get("bg"), ("blur", "color", "image"), "blur"),
                     "bg_color": _col(c.get("bg_color"), "#000000"),
                     "bg_image": c.get("bg_image") if isinstance(c.get("bg_image"), str) and ASSET_RE.fullmatch(c.get("bg_image") or "") else "",
                     "bg_blur": round(_num(c.get("bg_blur"), 0, 1, 0.5), 3)}
    if out["canvas"]["bg"] == "image" and not out["canvas"]["bg_image"]:
        out["canvas"]["bg"] = "blur"
    e = tl.get("export") if isinstance(tl.get("export"), dict) else {}
    try:
        res = int(e.get("res") or 0)
    except (TypeError, ValueError):
        res = 0
    try:
        fps = int(e.get("fps") or 0)
    except (TypeError, ValueError):
        fps = 0
    out["export"] = {"res": res if res in EXPORT_RES else 0, "fps": fps if fps in EXPORT_FPS else 0,
                     "quality": _pick(e.get("quality"), QUALITY, "high"), "codec": _pick(e.get("codec"), CODECS, "h264")}
    tracks, seen = [], set()
    for t in (tl.get("tracks") or [])[:MAX_TRACKS]:
        if not isinstance(t, dict):
            continue
        tid = _id(t.get("id"))
        if not tid or tid in seen or t.get("type") not in TRACK_TYPES:
            continue
        seen.add(tid)
        tracks.append({"id": tid, "type": t["type"], "main": bool(t.get("main")) and t["type"] == "video",
                       "hide": bool(t.get("hide")), "mute": bool(t.get("mute")), "lock": bool(t.get("lock"))})
    mains = [t for t in tracks if t["main"]]
    for t in mains[1:]:
        t["main"] = False
    if not mains:
        mid = "main" if "main" not in seen else next(f"main{i}" for i in range(2, 99) if f"main{i}" not in seen)
        tracks.append({"id": mid, "type": "video", "main": True, "hide": False, "mute": False, "lock": False})
    # thứ tự: track hình (trên) … track chính … track tiếng (dưới)
    main = next(t for t in tracks if t["main"])
    vis = [t for t in tracks if t["type"] != "audio" and not t["main"]]
    aud = [t for t in tracks if t["type"] == "audio"]
    tracks = vis + [main] + aud
    out["tracks"] = tracks
    tmap = {t["id"]: t for t in tracks}
    clips, ids = [], set()
    for x in (tl.get("clips") or [])[:MAX_CLIPS]:
        cc = _norm_clip(x, tmap, srcinfo)
        if cc and cc["id"] not in ids:
            ids.add(cc["id"])
            clips.append(cc)
    # track chính: xếp liền nhau theo thứ tự start (có hút), chuyển cảnh = gối đầu td giây
    layout_main(clips, main["id"])
    out["clips"] = clips
    marks = []
    for m in (tl.get("markers") or [])[:200]:
        if isinstance(m, dict):
            marks.append({"t": round(_num(m.get("t"), 0, 36000, 0), 3), "c": _col(m.get("c"), "#f0a346")})
    out["markers"] = sorted(marks, key=lambda m: m["t"])
    return out


def trans_dur(a: dict, b: dict) -> float:
    tr = a.get("tr")
    if not tr:
        return 0.0
    return round(min(tr["d"], clip_dur(a) / 2, clip_dur(b) / 2), 4)


def layout_main(clips: list, main_id: str) -> None:
    mc = sorted([c for c in clips if c["track"] == main_id], key=lambda c: c["start"])
    t = 0.0
    for k, c in enumerate(mc):
        c["start"] = round(t, 4)
        nxt = mc[k + 1] if k + 1 < len(mc) else None
        if not nxt:
            c.pop("tr", None)
        t += clip_dur(c) - (trans_dur(c, nxt) if nxt else 0.0)


def _norm_clip(x, tmap, srcinfo) -> dict | None:
    if not isinstance(x, dict):
        return None
    cid, tid, typ = _id(x.get("id")), _id(x.get("track")), x.get("type")
    tr = tmap.get(tid)
    if not cid or not tr or typ not in TRACK_TYPES[tr["type"]]:
        return None
    c = {"id": cid, "track": tid, "type": typ, "start": round(_num(x.get("start"), 0, 36000, 0), 4),
         "name": str(x.get("name") or "")[:80]}
    if typ in ("video", "image", "audio", "sticker"):
        src = x.get("src")
        if not isinstance(src, str) or not SRC_RE.fullmatch(src):
            return None
        info = srcinfo(src)
        if not info:
            return None
        if typ in ("video", "audio") and info["kind"] == "image":
            return None
        if typ == "video" and info["kind"] == "audio":
            return None
        if typ in ("image", "sticker") and info["kind"] != "image":
            return None
        c["src"] = src
    if typ in ("video", "audio"):
        sdur = max(0.05, float(info["dur"] or 0))
        c["in"] = round(_num(x.get("in"), 0, max(0.0, sdur - 0.05), 0), 4)
        c["len"] = round(_num(x.get("len"), 0.05, sdur - c["in"], sdur - c["in"]), 4)
        c["speed"] = round(_num(x.get("speed"), 0.1, 10, 1), 4)
        cv = _curve(x.get("curve"))
        if cv:
            c["curve"] = cv
        c["reverse"] = bool(x.get("reverse"))
        c["volume"] = round(_num(x.get("volume"), 0, 4, 1), 4)
        c["mute"] = bool(x.get("mute"))
        c["fade_in"] = round(_num(x.get("fade_in"), 0, 10, 0), 3)
        c["fade_out"] = round(_num(x.get("fade_out"), 0, 10, 0), 3)
        c["voice"] = _pick(x.get("voice"), VOICES, "none")
        c["denoise"] = bool(x.get("denoise"))
        c["normalize"] = bool(x.get("normalize"))
        if info.get("audio") is False and typ == "video":
            c["mute"] = True
    else:
        c["dur"] = round(_num(x.get("dur"), 0.1, 3600, 3), 4)
    if typ in ("video", "image", "sticker", "text"):
        c.update(x=round(_num(x.get("x"), -2, 3, 0.5), 4), y=round(_num(x.get("y"), -2, 3, 0.5), 4),
                 scale=round(_num(x.get("scale"), 0.02, 10, 1), 4), rot=round(_num(x.get("rot"), -3600, 3600, 0), 3),
                 opacity=round(_num(x.get("opacity"), 0, 1, 1), 4), flip_h=bool(x.get("flip_h")),
                 flip_v=bool(x.get("flip_v")), blend=_pick(x.get("blend"), BLENDS, "normal"))
        anims = TEXT_ANIMS if typ == "text" else ANIMS
        for k in ("anim_in", "anim_out"):
            a = _anim(x.get(k), anims)
            if a:
                c[k] = a
        lp = _loop(x.get("loop"), TEXT_LOOPS if typ == "text" else LOOPS)
        if lp:
            c["loop"] = lp
        kf = _kf(x.get("kf"))
        kf.pop("volume", None) if typ not in ("video",) else None
        if kf:
            c["kf"] = kf
    if typ in ("video", "image"):
        cr = x.get("crop") if isinstance(x.get("crop"), dict) else {}
        crop = {k: round(_num(cr.get(k), 0, 0.45, 0), 4) for k in ("l", "t", "r", "b")}
        if any(crop.values()):
            c["crop"] = crop
        adj = _adj(x.get("adj"))
        if adj:
            c["adj"] = adj
        f = x.get("filter") if isinstance(x.get("filter"), dict) else {}
        if f.get("k") in FILTERS:
            c["filter"] = {"k": f["k"], "amt": round(_num(f.get("amt"), 0, 1, 1), 3)}
        lut = x.get("lut")
        if isinstance(lut, str) and re.fullmatch(r"[0-9a-f]{16}\.cube", lut):
            c["lut"] = lut
        m = x.get("mask") if isinstance(x.get("mask"), dict) else {}
        if m.get("k") in MASKS and m["k"] != "none":
            c["mask"] = {"k": m["k"], "x": round(_num(m.get("x"), 0, 1, 0.5), 4), "y": round(_num(m.get("y"), 0, 1, 0.5), 4),
                         "w": round(_num(m.get("w"), 0.02, 2, 0.6), 4), "h": round(_num(m.get("h"), 0.02, 2, 0.6), 4),
                         "rot": round(_num(m.get("rot"), -180, 180, 0), 2), "feather": round(_num(m.get("feather"), 0, 1, 0.1), 3),
                         "inv": bool(m.get("inv"))}
        ck = x.get("chroma") if isinstance(x.get("chroma"), dict) else {}
        if ck.get("on"):
            c["chroma"] = {"on": True, "color": _col(ck.get("color"), "#00ff00"),
                           "sim": round(_num(ck.get("sim"), 0.01, 1, 0.3), 3), "blend": round(_num(ck.get("blend"), 0, 1, 0.1), 3)}
        if typ == "video":
            c["stab"] = bool(x.get("stab"))
            kv = _kf(x.get("kf")).get("volume")
            if kv:
                c.setdefault("kf", {})["volume"] = kv
    if typ == "audio":
        kv = _kf(x.get("kf")).get("volume")
        if kv:
            c["kf"] = {"volume": kv}
    if typ == "text":
        c.update(text=str(x.get("text") or "").replace("\r", "")[:500] or "Chữ",
                 font=_pick(x.get("font"), FONTS, "bvp8"), size=round(_num(x.get("size"), 0.01, 0.4, 0.05), 4),
                 color=_col(x.get("color"), "#ffffff"), stroke=_col(x.get("stroke"), "#000000"),
                 stroke_w=round(_num(x.get("stroke_w"), 0, 0.4, 0), 4), shadow=bool(x.get("shadow")),
                 shadow_color=_col(x.get("shadow_color"), "#000000"), bg=bool(x.get("bg")),
                 bg_color=_col(x.get("bg_color"), "#000000"), bg_alpha=round(_num(x.get("bg_alpha"), 0, 1, 0.7), 3),
                 align=_pick(x.get("align"), ("left", "center", "right"), "center"), bold=bool(x.get("bold")),
                 italic=bool(x.get("italic")), underline=bool(x.get("underline")),
                 spacing=round(_num(x.get("spacing"), -0.2, 1, 0), 4))
    if typ == "effect":
        c["k"] = _pick(x.get("k"), EFFECTS, "blur")
        c["amt"] = round(_num(x.get("amt"), 0, 1, 0.5), 3)
    if typ == "filter":
        c["k"] = _pick(x.get("k"), FILTERS, "vivid")
        c["amt"] = round(_num(x.get("amt"), 0, 1, 1), 3)
    if typ == "adjust":
        c["adj"] = _adj(x.get("adj"))
        lut = x.get("lut")
        if isinstance(lut, str) and re.fullmatch(r"[0-9a-f]{16}\.cube", lut):
            c["lut"] = lut
    if tr["main"] and isinstance(x.get("tr"), dict) and x["tr"].get("k") in TRANSITIONS:
        c["tr"] = {"k": x["tr"]["k"], "d": round(_num(x["tr"].get("d"), 0.1, 3, 0.5), 3)}
    return c


def sig(tl: dict) -> str:
    return hashlib.md5(json.dumps(tl, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _bare(tl: dict) -> dict:
    """Bỏ thứ không đổi hình / tiếng (mã đoạn, tên đoạn, điểm đánh dấu) — để so "chưa sửa gì"."""
    out = {k: v for k, v in tl.items() if k != "markers"}
    out["clips"] = [{k: v for k, v in c.items() if k not in ("id", "name")} for c in tl.get("clips") or []]
    return out


def is_noop(tl: dict, srcinfo) -> bool:
    return sig(_bare(tl)) == sig(_bare(normalize(default_timeline(srcinfo("main")), srcinfo)))


# ======================================================================================================================
# Lưu / đọc
# ======================================================================================================================

def _tfile(data: Path, pid: int, vid: str) -> Path:
    return pdir(data, pid, vid) / "timeline.json"


def load_raw(data: Path, pid: int, vid: str) -> dict:
    try:
        j = json.loads(_tfile(data, pid, vid).read_text("utf-8"))
        return j if isinstance(j, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: Path, pid: int, vid: str, j: dict) -> None:
    f = _tfile(data, pid, vid)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(j, ensure_ascii=False), "utf-8")
    tmp.replace(f)


def srcinfo_fn(data: Path, pid: int, vid: str):
    memo: dict = {}

    def f(key):
        if key not in memo:
            memo[key] = source_info(data, pid, vid, key)
        return memo[key]
    return f


def get(data: Path, pid: int, vid: str) -> dict:
    """{tl, rev, rendered, dirty, noop} — timeline chưa từng lưu = mặc định (1 đoạn video thành phẩm)."""
    si = srcinfo_fn(data, pid, vid)
    raw = load_raw(data, pid, vid)
    main_info = si("main")
    tl = normalize(raw["tl"] if raw.get("tl") else default_timeline(main_info), si)
    noop = is_noop(tl, si)
    s = sig(tl)
    rendered = raw.get("rendered") or ""
    dirty = (s != rendered) if (not noop or rendered) else False
    return {"tl": tl, "rev": int(raw.get("rev") or 0), "rendered": rendered, "dirty": dirty, "noop": noop}


def save(data: Path, pid: int, vid: str, tl: dict, bump: bool = False, rev: int | None = None) -> dict | None:
    """`rev` = bản cửa sổ đang có; nhỏ hơn bản đã lưu (việc nền vừa thêm đoạn) -> None, không ghi đè."""
    si = srcinfo_fn(data, pid, vid)
    with _lock(pid, vid):
        raw = load_raw(data, pid, vid)
        if rev is not None and rev < int(raw.get("rev") or 0):
            return None
        clean = normalize(tl, si)
        raw["tl"] = clean
        if bump:
            raw["rev"] = int(raw.get("rev") or 0) + 1
        _write(data, pid, vid, raw)
    return get(data, pid, vid)


def add_clip_server(data: Path, pid: int, vid: str, clip: dict, track_type: str) -> None:
    """Việc nền (đọc chữ thành giọng…) thêm 1 đoạn vào timeline: track mới cùng loại ở đúng chỗ, rev + 1 để cửa sổ nạp lại."""
    with _lock(pid, vid):
        raw = load_raw(data, pid, vid)
        si = srcinfo_fn(data, pid, vid)
        tl = raw.get("tl") or default_timeline(si("main"))
        tid = "t" + hashlib.md5(f"{time.time()}{clip}".encode()).hexdigest()[:8]
        tl.setdefault("tracks", []).append({"id": tid, "type": track_type})
        tl.setdefault("clips", []).append({**_clip_defaults({}), **clip, "track": tid})
        raw["tl"] = normalize(tl, si)
        raw["rev"] = int(raw.get("rev") or 0) + 1
        _write(data, pid, vid, raw)


# ======================================================================================================================
# Dựng FFmpeg
# ======================================================================================================================

def _q(v: float) -> str:
    return f"{float(v):.4f}".rstrip("0").rstrip(".") or "0"


def _ff(c: str) -> str:
    return "0x" + c[1:]


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def _ease(p: float) -> float:
    p = max(0.0, min(1.0, p))
    return p * p * (3 - 2 * p)


def anim_mod(kind: str, p: float) -> dict:
    """Ảnh hưởng của hoạt ảnh vào / ra ở tiến độ p (0 = chưa hiện, 1 = xong). nle.js: animMod — giữ giống hệt."""
    e, q = _ease(p), 1 - _ease(p)
    if kind == "fade":
        return {"a": e}
    if kind == "zoom_in":
        return {"s": 0.6 + 0.4 * e, "a": e}
    if kind == "zoom_out":
        return {"s": 1.6 - 0.6 * e, "a": e}
    if kind == "slide_left":
        return {"dx": -0.6 * q, "a": min(1.0, e * 2)}
    if kind == "slide_right":
        return {"dx": 0.6 * q, "a": min(1.0, e * 2)}
    if kind == "slide_up":
        return {"dy": 0.3 * q, "a": min(1.0, e * 2)}
    if kind == "slide_down":
        return {"dy": -0.3 * q, "a": min(1.0, e * 2)}
    if kind == "spin":
        return {"r": -180 * q, "s": 0.3 + 0.7 * e, "a": e}
    if kind == "pop":
        s = 1.18 * p / 0.7 if p < 0.7 else 1.18 - 0.18 * (p - 0.7) / 0.3
        return {"s": max(0.01, s), "a": min(1.0, p * 3)}
    if kind == "bounce":
        return {"dy": -0.12 * abs(math.cos(p * math.pi * 2.5)) * (1 - p), "a": min(1.0, p * 4)}
    if kind == "blur":
        return {"blur": 14 * q, "a": e}
    if kind == "type":
        return {"chars": p}
    return {}


def loop_mod(kind: str, sp: float, t: float) -> dict:
    w = 2 * math.pi * sp
    if kind == "pulse":
        return {"s": 1 + 0.06 * math.sin(w * 1.2 * t)}
    if kind == "shake":
        return {"dx": 0.008 * math.sin(w * 9 * t), "dy": 0.006 * math.sin(w * 11 * t + 1)}
    if kind == "swing":
        return {"r": 6 * math.sin(w * 0.8 * t)}
    if kind == "float":
        return {"dy": 0.012 * math.sin(w * 0.6 * t)}
    if kind == "spinloop":
        return {"r": 90 * sp * t}
    if kind == "blink":
        return {"a": 0.55 + 0.45 * math.cos(w * 2 * t)}
    if kind == "rainbow":
        return {"hue": (t * 0.5 * sp) % 1.0}
    return {}


def _loop_expr(kind: str, sp: float, T: str) -> dict:
    """Biểu thức FFmpeg của hoạt ảnh lặp (cùng công thức loop_mod)."""
    w = 2 * math.pi * sp
    if kind == "pulse":
        return {"s": f"(1+0.06*sin({_q(w * 1.2)}*{T}))"}
    if kind == "shake":
        return {"dx": f"0.008*sin({_q(w * 9)}*{T})", "dy": f"0.006*sin({_q(w * 11)}*{T}+1)"}
    if kind == "swing":
        return {"r": f"6*sin({_q(w * 0.8)}*{T})"}
    if kind == "float":
        return {"dy": f"0.012*sin({_q(w * 0.6)}*{T})"}
    if kind == "spinloop":
        return {"r": f"{_q(90 * sp)}*{T}"}
    return {}


def kf_value(pts: list | None, t: float, default: float) -> float:
    if not pts:
        return default
    if t <= pts[0][0]:
        return pts[0][1]
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if t <= b:
            return va + (vb - va) * (t - a) / max(1e-9, b - a)
    return pts[-1][1]


def _pw(points: list, T: str) -> str:
    """Hàm tuyến tính từng khúc -> biểu thức FFmpeg theo biến T."""
    if len(points) == 1 or all(abs(v - points[0][1]) < 1e-6 for _, v in points):
        return _q(points[0][1])
    expr = _q(points[-1][1])
    for (a, va), (b, vb) in reversed(list(zip(points, points[1:]))):
        if b - a < 1e-6:
            continue
        seg = f"({_q(va)}+({_q(vb - va)})*({T}-{_q(a)})/{_q(b - a)})"
        expr = f"if(lt({T},{_q(b)}),{seg},{expr})"
    return f"if(lt({T},{_q(points[0][0])}),{_q(points[0][1])},{expr})"


def _visual_tracks(c: dict, D: float) -> dict:
    """Điểm (t, giá trị) cho x, y, s, r của 1 đoạn hình: keyframe người dùng × hoạt ảnh vào / ra (lấy mẫu). Độ mờ
    của hoạt ảnh tách riêng (bộ lọc fade, nhanh hơn geq)."""
    kf = c.get("kf") or {}
    times = {0.0, round(D, 4)}
    for pts in kf.values():
        times.update(p[0] for p in pts if p[0] <= D)
    ai, ao = c.get("anim_in"), c.get("anim_out")
    if ai:
        d = min(ai["d"], D)
        times.update(round(d * k / 10, 4) for k in range(11))
    if ao:
        d = min(ao["d"], D)
        times.update(round(D - d * k / 10, 4) for k in range(11))
    out = {"x": [], "y": [], "s": [], "r": []}
    for t in sorted(times):
        x = kf_value(kf.get("x"), t, c["x"])
        y = kf_value(kf.get("y"), t, c["y"])
        s = kf_value(kf.get("scale"), t, c["scale"])
        r = kf_value(kf.get("rot"), t, c["rot"])
        for an, p in ((ai, (t / ai["d"]) if ai else 1), (ao, ((D - t) / ao["d"]) if ao else 1)):
            if not an or p >= 1:
                continue
            m = anim_mod(an["k"], max(0.0, p))
            x += m.get("dx", 0)
            y += m.get("dy", 0)
            s *= m.get("s", 1)
            r += m.get("r", 0)
        out["x"].append([t, x])
        out["y"].append([t, y])
        out["s"].append([t, max(0.01, s)])
        out["r"].append([t, r])
    return out


class _G:
    def __init__(self, work: Path):
        self.inputs: list[list[str]] = []
        self.parts: list[str] = []
        self.work = work
        self.n = 0

    def input(self, *args: str) -> int:
        self.inputs.append(list(args))
        return len(self.inputs) - 1

    def lab(self, p="n") -> str:
        self.n += 1
        return f"{p}{self.n}"

    def add(self, s: str) -> None:
        self.parts.append(s)


def _adj_filters(adj: dict, amt: float = 1.0) -> list[str]:
    if not adj:
        return []
    g = lambda k: float(adj.get(k, 0)) * amt
    f = []
    b, c, s = g("bright"), g("contrast"), g("sat")
    if b or c or s:
        f.append(f"eq=brightness={_q(0.25 * b)}:contrast={_q(1 + 0.6 * c)}:saturation={_q(max(0, 1 + s))}")
    if g("expo"):
        f.append(f"exposure=exposure={_q(1.5 * g('expo'))}")
    if g("temp"):
        f.append(f"colortemperature=temperature={int(6500 - 3500 * g('temp'))}")
    if g("tint"):
        t = g("tint")
        f.append(f"colorbalance=rm={_q(0.08 * t)}:gm={_q(-0.2 * t)}:bm={_q(0.08 * t)}")
    if g("hue"):
        f.append(f"hue=h={_q(g('hue'))}")
    hl, sh, fd = g("hl"), g("sh"), g("fade")
    if hl or sh or fd:
        f.append(f"curves=master='0/{_q(0.18 * fd)} 0.25/{_q(max(0, min(1, 0.25 + 0.12 * sh)))} "
                 f"0.75/{_q(max(0, min(1, 0.75 + 0.12 * hl)))} 1/{_q(1 - 0.08 * fd)}'")
    for col, (h, sa, l) in (adj.get("hsl") or {}).items():
        if h or sa or l:
            f.append(f"huesaturation=hue={_q(h * amt * 60)}:saturation={_q(sa * amt)}:intensity={_q(l * amt * 0.5)}:colors={col}")
    if g("sharp"):
        f.append(f"unsharp=5:5:{_q(1.5 * g('sharp'))}")
    if g("vig"):
        f.append(f"vignette=angle={_q(0.15 + 1.0 * g('vig'))}")
    if g("grain"):
        f.append(f"noise=alls={int(40 * g('grain'))}:allf=t")
    return f


def _color_filters(c: dict, work: Path, data: Path) -> list[str]:
    f = []
    if c.get("filter"):
        k = c["filter"]["k"]
        f += _adj_filters(FILTERS[k][1], c["filter"]["amt"])
    f += _adj_filters(c.get("adj") or {})
    if c.get("lut"):
        from .vtemplate import tdir
        src = tdir(data) / "assets" / c["lut"]
        if src.is_file():
            dst = work / f"lut_{c['lut']}"
            if not dst.exists():
                shutil.copy2(src, dst)
            f.append(f"lut3d=file={dst.name}")
    return f


def _mask_png(c: dict, w: int, h: int, out: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter
    m = c["mask"]
    im = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(im)
    cx, cy = m["x"] * w, m["y"] * h
    mw, mh = m["w"] * w / 2, m["h"] * h / 2
    k = m["k"]
    if k == "rect":
        d.rectangle((cx - mw, cy - mh, cx + mw, cy + mh), fill=255)
    elif k == "circle":
        d.ellipse((cx - mw, cy - mh, cx + mw, cy + mh), fill=255)
    elif k == "linear":
        d.rectangle((-w, cy, 2 * w, 3 * h), fill=255)
    elif k == "mirror":
        d.rectangle((-w, cy - mh, 2 * w, cy + mh), fill=255)
    elif k == "heart":
        r = mw / 2
        d.ellipse((cx - mw, cy - mh, cx, cy - mh + 2 * r), fill=255)
        d.ellipse((cx, cy - mh, cx + mw, cy - mh + 2 * r), fill=255)
        d.polygon([(cx - mw, cy - mh + r * 1.2), (cx + mw, cy - mh + r * 1.2), (cx, cy + mh)], fill=255)
    elif k == "star":
        pts = []
        for i in range(10):
            r = 1.0 if i % 2 == 0 else 0.42
            a = -math.pi / 2 + i * math.pi / 5
            pts.append((cx + mw * r * math.cos(a), cy + mh * r * math.sin(a)))
        d.polygon(pts, fill=255)
    if m["rot"]:
        im = im.rotate(-m["rot"], center=(cx, cy), resample=Image.BICUBIC)
    if m["feather"]:
        im = im.filter(ImageFilter.GaussianBlur(max(1, m["feather"] * min(w, h) * 0.15)))
    if m["inv"]:
        im = Image.eval(im, lambda v: 255 - v)
    im.save(out)


def _src_video_chain(g: _G, c: dict, path: Path, info: dict, fps: float, data: Path, want_audio: bool):
    """Nội dung 1 đoạn video / ảnh: -> (nhãn hình, nhãn tiếng hoặc None, cỡ hiện tại (w, h)). Thời gian bắt đầu 0,
    đúng độ dài trên timeline."""
    D = clip_dur(c)
    if c["type"] in ("image", "sticker"):
        i = g.input("-loop", "1", "-framerate", _q(fps), "-t", _q(D + 0.2), "-i", str(path.resolve()))
        v = g.lab("v")
        g.add(f"[{i}:v]fps={_q(fps)},setsar=1,trim=duration={_q(D)},setpts=PTS-STARTPTS[{v}]")
        return v, None, (info["w"], info["h"])
    pad = 0.15
    i = g.input("-ss", _q(c["in"]), "-t", _q(c["len"] + pad), "-i", str(path.resolve()))
    v, a = g.lab("v"), g.lab("a")
    has_a = want_audio and info.get("audio")
    curve = c.get("curve")
    rev = ",reverse" if c.get("reverse") else ""
    arev = ",areverse" if c.get("reverse") else ""
    if curve:
        K = KPIECES
        L = c["len"] / K
        vs, as_ = [g.lab("cv") for _ in range(K)], [g.lab("ca") for _ in range(K)]
        g.add(f"[{i}:v]trim=duration={_q(c['len'])},setpts=PTS-STARTPTS{rev},split={K}" + "".join(f"[{x}]" for x in vs))
        segs = []
        for k in range(K):
            sp = curve_speed(curve, (k + 0.5) / K)
            o = g.lab("cs")
            g.add(f"[{vs[k]}]trim=start={_q(k * L)}:end={_q((k + 1) * L)},setpts=(PTS-STARTPTS)/{_q(sp)}[{o}]")
            segs.append(o)
        g.add("".join(f"[{s}]" for s in segs) + f"concat=n={K}:v=1:a=0,fps={_q(fps)},setsar=1[{v}]")
        if has_a:
            g.add(f"[{i}:a]atrim=duration={_q(c['len'])},asetpts=PTS-STARTPTS{arev},asplit={K}" + "".join(f"[{x}]" for x in as_))
            asegs = []
            for k in range(K):
                sp = curve_speed(curve, (k + 0.5) / K)
                o = g.lab("cq")
                g.add(f"[{as_[k]}]atrim=start={_q(k * L)}:end={_q((k + 1) * L)},asetpts=PTS-STARTPTS,{_atempo(sp)}[{o}]")
                asegs.append(o)
            g.add("".join(f"[{s}]" for s in asegs) + f"concat=n={K}:v=0:a=1[{a}]")
    else:
        sp = c["speed"]
        g.add(f"[{i}:v]trim=duration={_q(c['len'])},setpts=PTS-STARTPTS{rev},setpts=PTS/{_q(sp)},fps={_q(fps)},setsar=1[{v}]")
        if has_a:
            g.add(f"[{i}:a]atrim=duration={_q(c['len'])},asetpts=PTS-STARTPTS{arev},{_atempo(sp)}[{a}]")
    v2 = g.lab("v")
    g.add(f"[{v}]tpad=stop_mode=clone:stop_duration=1,trim=duration={_q(D)},setpts=PTS-STARTPTS[{v2}]")
    return v2, (a if has_a else None), (info["w"], info["h"])


def _atempo(sp: float) -> str:
    parts = []
    while sp > 2.0:
        parts.append("atempo=2")
        sp /= 2
    while sp < 0.5:
        parts.append("atempo=0.5")
        sp /= 0.5
    parts.append(f"atempo={_q(sp)}")
    return ",".join(parts)


def _audio_post(g: _G, a: str, c: dict, D: float, start: float | None) -> str:
    """Tiếng của 1 đoạn: đổi giọng, khử ồn, chuẩn hoá, âm lượng (keyframe), mờ vào / ra, đúng độ dài, dời tới `start`."""
    f = []
    if c.get("denoise"):
        f.append("afftdn=nf=-25")
    if c.get("voice", "none") != "none":
        f.append(_VOICE_AF[c["voice"]])
    if c.get("normalize"):
        f.append("loudnorm=I=-16:TP=-1.5")
    f.append("aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo")
    kv = (c.get("kf") or {}).get("volume")
    if kv:
        f.append(f"volume=volume='{_pw(kv, 't')}':eval=frame")
    elif c.get("volume", 1) != 1:
        f.append(f"volume={_q(c['volume'])}")
    f.append(f"apad,atrim=duration={_q(D)}")
    if c.get("fade_in"):
        f.append(f"afade=t=in:st=0:d={_q(min(c['fade_in'], D))}")
    if c.get("fade_out"):
        f.append(f"afade=t=out:st={_q(max(0, D - c['fade_out']))}:d={_q(min(c['fade_out'], D))}")
    if start:
        f.append(f"adelay=delays={int(round(start * 1000))}:all=1")
    o = g.lab("ap")
    g.add(f"[{a}]" + ",".join(f) + f"[{o}]")
    return o


def _layer(g: _G, c: dict, vlab: str, size: tuple, W: int, H: int, fps: float, work: Path, data: Path,
           bg_split: bool = False):
    """Biến nội dung đoạn hình thành lớp RGBA đã xoay / thu phóng. -> (nhãn lớp, biểu thức x, y theo biến {T},
    nhãn nền mờ (nếu bg_split))."""
    D = clip_dur(c)
    w0, h0 = size
    cr = c.get("crop") or {}
    pre = []
    if cr:
        cw, ch = _even(w0 * (1 - cr.get("l", 0) - cr.get("r", 0))), _even(h0 * (1 - cr.get("t", 0) - cr.get("b", 0)))
        pre.append(f"crop={cw}:{ch}:{int(w0 * cr.get('l', 0))}:{int(h0 * cr.get('t', 0))}")
    else:
        cw, ch = w0, h0
    if c.get("flip_h"):
        pre.append("hflip")
    if c.get("flip_v"):
        pre.append("vflip")
    if c.get("stab"):
        pre.append("deshake")
    pre += _color_filters(c, work, data)
    tr = _visual_tracks(c, D)
    fit = min(W / cw, H / ch)
    smax = max(v for _, v in tr["s"])
    lp = c.get("loop")
    lexp = _loop_expr(lp["k"], lp["sp"], "{T}") if lp else {}
    if "s" in lexp:
        smax *= 1.07
    # thu nhỏ sớm về cỡ cần nhất (đỡ tốn cho các bước sau)
    k0 = min(1.0, fit * smax * 1.02)
    pw_, ph_ = _even(cw * k0), _even(ch * k0)
    if (pw_, ph_) != (cw, ch):
        pre.append(f"scale={pw_}:{ph_}")
    bgl = None
    src = vlab
    if pre:
        o = g.lab("pp")
        g.add(f"[{vlab}]" + ",".join(pre) + f"[{o}]")
        src = o
    if bg_split:
        a1, a2 = g.lab("sp"), g.lab("sp")
        g.add(f"[{src}]split[{a1}][{a2}]")
        src, bgl = a1, a2
    post = []
    if c.get("chroma"):
        ck = c["chroma"]
        post.append(f"format=yuva420p,chromakey=color={_ff(ck['color'])}:similarity={_q(ck['sim'])}:blend={_q(ck['blend'])}")
    post.append("format=rgba")
    k_alpha = len(post)     # từ đây: lọc chỉnh kênh alpha (độ mờ, fade) — phải chạy SAU mặt nạ
    mask_in = None
    if c.get("mask"):
        mf = work / f"mask_{c['id']}.png"
        _mask_png(c, pw_, ph_, mf)
        mask_in = g.input("-loop", "1", "-framerate", _q(fps), "-t", _q(D + 0.2), "-i", mf.name)
    if c.get("opacity", 1) < 1 and not (c.get("kf") or {}).get("opacity"):
        post.append(f"colorchannelmixer=aa={_q(c['opacity'])}")
    ko = (c.get("kf") or {}).get("opacity")
    if ko:
        post.append(f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*({_pw(ko, 'T')})'")
    if lp and lp["k"] == "blink":
        pass
    for an, kind in ((c.get("anim_in"), "in"), (c.get("anim_out"), "out")):
        if an and "a" in anim_mod(an["k"], 0.0):
            d = min(an["d"], D)
            st = 0 if kind == "in" else max(0, D - d)
            post.append(f"fade=t={kind}:st={_q(st)}:d={_q(d)}:alpha=1")
    o = g.lab("ly")
    chain = ",".join(post)
    if mask_in is not None:
        # alphamerge THAY kênh alpha -> ghép mặt nạ trước, rồi mới độ mờ / fade (trước: mặt nạ xoá mất chúng — soát 2026-12-05)
        m1, m2 = g.lab("mk"), g.lab("mm")
        g.add(f"[{src}]{','.join(post[:k_alpha])}[{m1}]")
        g.add(f"[{mask_in}:v]format=gray,scale={pw_}:{ph_}[{m2}]")
        g.add(f"[{m1}][{m2}]alphamerge=shortest=1[{o}]")
        src = o
        o = g.lab("ly")
        g.add(f"[{src}]{','.join(post[k_alpha:]) or 'null'}[{o}]")
    else:
        g.add(f"[{src}]{chain}[{o}]")
    # xoay (trước thu phóng: rotate cần cỡ khung cố định)
    r_pts = tr["r"]
    rx = _pw([[t, math.radians(v)] for t, v in r_pts], "t")
    if "r" in lexp:
        rx = f"({rx})+({lexp['r'].replace('{T}', 't')})*PI/180"
    rotating = rx != "0"
    if rotating:
        dd = _even(math.hypot(pw_, ph_))
        o2 = g.lab("ro")
        g.add(f"[{o}]rotate=a='{rx}':ow={dd}:oh={dd}:c=none[{o2}]")
        o, bw = o2, dd
    else:
        bw = pw_
    # thu phóng: cỡ cuối = cw * fit * s ; khung hiện tại rộng pw_ (= cw*k0) -> hệ số s*fit/k0
    sx = _pw([[t, v * fit / k0] for t, v in tr["s"]], "t")
    if "s" in lexp:
        sx = f"({sx})*{lexp['s'].replace('{T}', 't')}"
    try:
        const_s = float(sx)
    except ValueError:
        const_s = None
    o3 = g.lab("sc")
    if const_s is not None:
        if abs(const_s - 1) > 1e-3:
            g.add(f"[{o}]scale={_even(bw * const_s)}:-2[{o3}]")
        else:
            g.add(f"[{o}]null[{o3}]")
    else:
        g.add(f"[{o}]scale=w='max(2,2*trunc({bw}*({sx})/2))':h=-2:eval=frame[{o3}]")
    xe = _pw(tr["x"], "{T}")
    ye = _pw(tr["y"], "{T}")
    if "dx" in lexp:
        xe = f"({xe})+{lexp['dx']}"
    if "dy" in lexp:
        ye = f"({ye})+{lexp['dy']}"
    return o3, f"({xe})*{W}-w/2", f"({ye})*{H}-h/2", bgl


def _bg_canvas(g: _G, tl: dict, bgl: str | None, W: int, H: int, fps: float, D: float, data: Path) -> str:
    cv = tl["canvas"]
    o = g.lab("bg")
    if cv["bg"] == "blur" and bgl:
        bw, bh = _even(W / 4), _even(H / 4)
        r = max(2, int(2 + 16 * cv["bg_blur"]))
        g.add(f"[{bgl}]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},boxblur={r}:2,"
              f"eq=brightness=-0.06,scale={W}:{H},setsar=1,format=yuv420p[{o}]")
        return o
    if bgl:
        g.add(f"[{bgl}]nullsink")
    if cv["bg"] == "image" and cv["bg_image"]:
        from .vtemplate import asset_path
        p = asset_path(data, cv["bg_image"])
        if p:
            i = g.input("-loop", "1", "-framerate", _q(fps), "-t", _q(D + 0.2), "-i", str(p.resolve()))
            g.add(f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={_q(fps)},"
                  f"trim=duration={_q(D)},setpts=PTS-STARTPTS,format=yuv420p[{o}]")
            return o
    g.add(f"color=c={_ff(cv['bg_color'])}:s={W}x{H}:r={_q(fps)}:d={_q(D)},format=yuv420p[{o}]")
    return o


# ---------------- chữ -> ASS ----------------

def _ass_color(hexc: str) -> str:
    return f"&H{hexc[5:7]}{hexc[3:5]}{hexc[1:3]}&".upper()


def _ass_alpha(a: float) -> str:
    return f"&H{int(round(255 * (1 - max(0.0, min(1.0, a))))):02X}&"


def _ass_text(s: str) -> str:
    return s.replace("\\", "＼").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def _measure(c: dict, fs: float) -> tuple[float, float]:
    from PIL import Image, ImageDraw, ImageFont
    em = max(4, int(round(fs * font_ratio(c["font"]))))
    try:
        f = ImageFont.truetype(str(FONT_DIR / FONTS[c["font"]][1]), em)
    except OSError:
        return fs * len(c["text"]) * 0.5, fs
    d = ImageDraw.Draw(Image.new("L", (4, 4)))
    lines = c["text"].split("\n")
    w = max((d.textlength(ln, font=f) for ln in lines), default=0) + max(0, len(max(lines, key=len)) - 1) * c["spacing"] * fs
    return w, fs * len(lines)


def _text_events(c: dict, W: int, H: int) -> list[str]:
    D = clip_dur(c)
    fs = c["size"] * H
    bw, bh = _measure(c, fs)
    kf = c.get("kf") or {}
    ai, ao, lp = c.get("anim_in"), c.get("anim_out"), c.get("loop")
    animated = bool(kf or ai or ao or lp)
    step = 1.0 / FPS_STEP
    times = [0.0]
    if animated:
        n = max(1, int(math.ceil(D / step)))
        times = [round(k * step, 4) for k in range(n)]
    fn, bold0 = FONTS[c["font"]][2], FONTS[c["font"]][3]
    an = {"left": 4, "center": 5, "right": 6}[c["align"]]
    events, prev = [], None
    for k, t in enumerate(times):
        x = kf_value(kf.get("x"), t, c["x"])
        y = kf_value(kf.get("y"), t, c["y"])
        s = kf_value(kf.get("scale"), t, c["scale"])
        r = kf_value(kf.get("rot"), t, c["rot"])
        a = kf_value(kf.get("opacity"), t, c["opacity"])
        blur, chars, hue = 0.0, 1.0, None
        mods = []
        if ai and t < ai["d"]:
            mods.append(anim_mod(ai["k"], t / ai["d"]))
        if ao and D - t < ao["d"]:
            mods.append(anim_mod(ao["k"], max(0.0, (D - t - step) / ao["d"])))
        if lp:
            mods.append(loop_mod(lp["k"], lp["sp"], t))
        for m in mods:
            x += m.get("dx", 0)
            y += m.get("dy", 0)
            s *= m.get("s", 1)
            r += m.get("r", 0)
            a *= m.get("a", 1)
            blur += m.get("blur", 0)
            chars = min(chars, m.get("chars", 1))
            if "hue" in m:
                hue = m["hue"]
        color = c["color"]
        if hue is not None:
            h0, l0, s0 = colorsys.rgb_to_hls(*(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)))
            rr, gg, bb = colorsys.hls_to_rgb((h0 + hue) % 1, l0, max(0.6, s0))
            color = "#%02x%02x%02x" % (int(rr * 255), int(gg * 255), int(bb * 255))
        px, py = x * W, y * H
        ax = px + (-bw / 2 * s if an == 4 else bw / 2 * s if an == 6 else 0)
        sc = round(100 * s, 2)
        # lật = xoay 3D 180° (fry180 ngang, frx180 dọc): libass coi fscx / fscy âm là 0 -> chữ biến mất khi xuất
        # (Codex soát 2026-12-05, đã thử). libass lật SAU khi xoay, khung xem (CSS) lật TRƯỚC -> lật đúng 1 trục thì
        # đảo dấu góc xoay cho khớp.
        fh, fv = bool(c.get("flip_h")), bool(c.get("flip_v"))
        flip = ("\\fry180" if fh else "") + ("\\frx180" if fv else "")
        rz = r if fh != fv else -r
        common = f"\\org({_q(px)},{_q(py)})\\frz{_q(rz)}{flip}\\fscx{_q(sc)}\\fscy{_q(sc)}"
        tags = (f"{{\\an{an}\\pos({_q(ax)},{_q(py)}){common}\\fn{fn}\\fs{_q(fs)}\\b{1 if (c['bold'] or bold0) else 0}"
                f"\\i{1 if c['italic'] else 0}\\u{1 if c['underline'] else 0}\\fsp{_q(c['spacing'] * fs)}"
                f"\\c{_ass_color(color)}\\3c{_ass_color(c['stroke'])}\\bord{_q(c['stroke_w'] * fs)}"
                f"\\4c{_ass_color(c['shadow_color'])}\\shad{_q(fs * 0.06 if c['shadow'] else 0)}"
                f"\\alpha{_ass_alpha(a)}" + (f"\\blur{_q(blur)}" if blur > 0.3 else "") + "}")
        txt = c["text"]
        if chars < 1:
            n = int(round(len(txt) * chars))
            body = _ass_text(txt[:n]) + "{\\alpha&HFF&}" + _ass_text(txt[n:])
        else:
            body = _ass_text(txt)
        box = ""
        if c["bg"]:
            padx, pady = fs * 0.25, fs * 0.12
            hw, hh = bw / 2 + padx, bh / 2 + pady
            box = (f"{{\\an7\\pos({_q(px - hw * s)},{_q(py - hh * s)}){common}\\bord0\\shad0\\c{_ass_color(c['bg_color'])}"
                   f"\\alpha{_ass_alpha(a * c['bg_alpha'])}\\p1}}m 0 0 l {_q(2 * hw)} 0 {_q(2 * hw)} {_q(2 * hh)} 0 {_q(2 * hh)}{{\\p0}}")
        key = (tags, body, box)
        t0 = t
        t1 = times[k + 1] if k + 1 < len(times) else D
        if prev and prev[0] == key:
            prev[2] = t1
        else:
            prev = [key, t0, t1]
            events.append(prev)
    st = c["start"]
    out = []
    for (tags, body, box), t0, t1 in events:
        a, b = _ass_time(st + t0), _ass_time(st + t1)
        if box:
            out.append(f"Dialogue: 0,{a},{b},Default,,0,0,0,,{box}")
        out.append(f"Dialogue: 1,{a},{b},Default,,0,0,0,,{tags}{body}")
    return out


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def write_ass(clips: list, W: int, H: int, out: Path) -> None:
    head = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {W}\nPlayResY: {H}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
            "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
            "MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Be Vietnam Pro ExtraBold,48,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    lines = []
    for c in clips:
        lines += _text_events(c, W, H)
    out.write_text(head + "\n".join(lines) + "\n", "utf-8")


def ensure_fonts(work: Path) -> None:
    d = work / "fonts"
    d.mkdir(parents=True, exist_ok=True)
    for _k, (_n, f, _a, _b) in FONTS.items():
        src = FONT_DIR / f
        dst = d / Path(f).name
        if src.is_file() and not dst.exists():
            shutil.copy2(src, dst)


# ---------------- ghép cả timeline ----------------

def canvas_size(tl: dict, main_info: dict | None, preview: bool) -> tuple[int, int]:
    w0, h0 = (main_info or {}).get("w") or 1080, (main_info or {}).get("h") or 1920
    ratio = tl["canvas"]["ratio"]
    if ratio == "keep":
        a, b = w0, h0
    else:
        a, b = (float(x) for x in ratio.split(":"))
    res = tl["export"]["res"] or min(w0, h0)
    if preview:
        res = min(res, 540)
    short = min(res, 2160)
    if a <= b:
        W, H = short, short * b / a
    else:
        W, H = short * a / b, short
    return _even(W), _even(H)


def total_dur(tl: dict) -> float:
    return max([c["start"] + clip_dur(c) for c in tl["clips"]] + [0.5])


def build(data: Path, pid: int, vid: str, tl: dict, work: Path, preview: bool = False):
    """-> (đồ thị, nhãn hình, nhãn tiếng, W, H, fps, tổng độ dài)."""
    si = srcinfo_fn(data, pid, vid)
    main_info = si("main")
    W, H = canvas_size(tl, main_info, preview)
    fps = float(tl["export"]["fps"] or (main_info or {}).get("fps") or 30)
    if preview:
        fps = min(fps, 30.0)
    total = total_dur(tl)
    g = _G(work)
    tracks = tl["tracks"]
    tmap = {t["id"]: t for t in tracks}
    by_track: dict[str, list] = {}
    for c in tl["clips"]:
        by_track.setdefault(c["track"], []).append(c)
    for v in by_track.values():
        v.sort(key=lambda c: c["start"])
    audio_labels: list[str] = []
    main = next(t for t in tracks if t["main"])

    def media(c):
        return source_path(data, pid, vid, c["src"]), si(c["src"])

    # ---- track chính ----
    mclips = by_track.get(main["id"], [])      # ẩn track chính: vẫn dựng để lấy tiếng, hình thay bằng nền
    chain_v, chain_a, chain_len = None, None, 0.0
    for k, c in enumerate(mclips):
        path, info = media(c)
        if not path:
            continue
        D = clip_dur(c)
        v, a, size = _src_video_chain(g, c, path, info, fps, data, want_audio=c["type"] == "video" and not c["mute"]
                                      and not main["mute"])
        lay, xe, ye, bgl = _layer(g, c, v, size, W, H, fps, work, data, bg_split=tl["canvas"]["bg"] == "blur")
        bg = _bg_canvas(g, tl, bgl, W, H, fps, D, data)
        seg = g.lab("seg")
        g.add(f"[{bg}][{lay}]overlay=x='{xe.replace('{T}', 't')}':y='{ye.replace('{T}', 't')}':eval=frame:shortest=1,"
              f"format=yuv420p,setsar=1[{seg}]")
        if a:
            alab = _audio_post(g, a, c, D, None)
        else:
            alab = g.lab("sil")
            g.add(f"anullsrc=r=44100:cl=stereo,atrim=duration={_q(D)}[{alab}]")
        if chain_v is None:
            chain_v, chain_a, chain_len = seg, alab, D
            continue
        prev = mclips[k - 1]
        td = trans_dur(prev, c)
        nv, na = g.lab("jv"), g.lab("ja")
        if td > 0:
            # xfade đòi 2 đầu vào cùng timebase: sau 1 chỗ nối concat (cắt thẳng) timebase là 1/1000000 -> FFmpeg lỗi
            # "Nothing was written" (QA 2026-12-05: cắt thẳng rồi tới chuyển cảnh) -> đưa cả 2 về AVTB
            t1, t2 = g.lab("tb"), g.lab("tb")
            g.add(f"[{chain_v}]settb=AVTB[{t1}]")
            g.add(f"[{seg}]settb=AVTB[{t2}]")
            g.add(f"[{t1}][{t2}]xfade=transition={prev['tr']['k']}:duration={_q(td)}:offset={_q(max(0, chain_len - td))}[{nv}]")
            g.add(f"[{chain_a}][{alab}]acrossfade=d={_q(td)}[{na}]")
        else:
            g.add(f"[{chain_v}][{chain_a}][{seg}][{alab}]concat=n=2:v=1:a=1[{nv}][{na}]")
        chain_v, chain_a, chain_len = nv, na, chain_len + D - td
    comp = g.lab("cp")
    if chain_v is None or main["hide"]:
        g.add(f"color=c={_ff(tl['canvas']['bg_color'])}:s={W}x{H}:r={_q(fps)}:d={_q(total)},format=yuv420p,setsar=1[{comp}]")
        a0 = g.lab("a0")
        if chain_v is None:
            g.add(f"anullsrc=r=44100:cl=stereo,atrim=duration={_q(total)}[{a0}]")
        else:
            g.add(f"[{chain_v}]nullsink")
            g.add(f"[{chain_a}]apad,atrim=duration={_q(total)}[{a0}]")
    else:
        extra = max(0.0, total - chain_len)
        g.add(f"[{chain_v}]tpad=stop_mode=add:stop_duration={_q(extra + 0.1)}:color={_ff(tl['canvas']['bg_color'])},"
              f"trim=duration={_q(total)},setpts=PTS-STARTPTS[{comp}]")
        a0 = g.lab("a0")
        g.add(f"[{chain_a}]apad,atrim=duration={_q(total)}[{a0}]")
    audio_labels.append(a0)

    # ---- các track trên track chính, từ dưới lên ----
    above = [t for t in tracks if t["type"] != "audio" and not t["main"]]
    for t in reversed(above):
        clips = by_track.get(t["id"], [])
        if not clips or t["hide"]:
            # track ẩn: vẫn giữ tiếng của video trong track (như CapCut: ẩn hình, tiếng tắt riêng bằng nút loa)
            if t["type"] != "video" or t["mute"]:
                continue
        if t["type"] in ("video", "sticker"):
            for c in clips:
                path, info = media(c)
                if not path:
                    continue
                D = clip_dur(c)
                want_a = c["type"] == "video" and not c["mute"] and not t["mute"]
                v, a, size = _src_video_chain(g, c, path, info, fps, data, want_audio=want_a)
                if a:
                    audio_labels.append(_audio_post(g, a, c, D, c["start"]))
                if t["hide"]:
                    g.add(f"[{v}]nullsink")
                    continue
                lay, xe, ye, _ = _layer(g, c, v, size, W, H, fps, work, data)
                sh = g.lab("sh")
                g.add(f"[{lay}]setpts=PTS+{_q(c['start'])}/TB[{sh}]")
                T = f"(t-{_q(c['start'])})"
                en = f"between(t,{_q(c['start'])},{_q(c['start'] + D)})"
                nxt = g.lab("cp")
                if c.get("blend", "normal") == "normal":
                    g.add(f"[{comp}][{sh}]overlay=x='{xe.replace('{T}', T)}':y='{ye.replace('{T}', T)}':eval=frame:"
                          f"eof_action=pass:enable='{en}',format=yuv420p[{nxt}]")
                else:
                    neutral = {"multiply": "white", "darken": "white"}.get(c["blend"],
                                                                         "gray" if c["blend"] in ("overlay", "softlight", "hardlight") else "black")
                    nb, lyr, c1, c2 = g.lab("nb"), g.lab("lr"), g.lab("b1"), g.lab("b2")
                    g.add(f"color=c={neutral}:s={W}x{H}:r={_q(fps)}:d={_q(total)},format=gbrp[{nb}]")
                    g.add(f"[{nb}][{sh}]overlay=x='{xe.replace('{T}', T)}':y='{ye.replace('{T}', T)}':eval=frame:"
                          f"eof_action=pass,format=gbrp[{lyr}]")
                    g.add(f"[{comp}]format=gbrp[{c1}]")
                    g.add(f"[{c1}][{lyr}]blend=all_mode={c['blend']}:enable='{en}',format=yuv420p[{c2}]")
                    nxt = c2
                comp = nxt
        elif t["type"] == "text":
            ass = work / f"text_{t['id']}.ass"
            write_ass(clips, W, H, ass)
            nxt = g.lab("cp")
            g.add(f"[{comp}]subtitles=f={ass.name}:fontsdir=fonts[{nxt}]")
            comp = nxt
        elif t["type"] in ("effect", "adjust"):
            for c in clips:
                D = clip_dur(c)
                if c["type"] == "effect":
                    fx = EFFECTS[c["k"]][1](c["amt"], W, H)
                elif c["type"] == "filter":
                    fx = ",".join(_adj_filters(FILTERS[c["k"]][1], c["amt"])) or "null"
                else:
                    fx = ",".join(_color_filters(c, work, data)) or "null"
                comp = _windowed(g, comp, fx, c["start"], D)

    # ---- track tiếng ----
    for t in tracks:
        if t["type"] != "audio" or t["mute"]:
            continue
        for c in by_track.get(t["id"], []):
            path, info = media(c)
            if not path or not info.get("audio") or c.get("mute"):     # đoạn tắt tiếng (xem trước cũng tắt)
                continue
            D = clip_dur(c)
            i = g.input("-ss", _q(c["in"]), "-t", _q(c["len"] + 0.1), "-i", str(path.resolve()))
            a = g.lab("au")
            rev = ",areverse" if c.get("reverse") else ""
            if c.get("curve"):
                K, L = KPIECES, c["len"] / KPIECES
                ps = [g.lab("cq") for _ in range(K)]
                g.add(f"[{i}:a]atrim=duration={_q(c['len'])},asetpts=PTS-STARTPTS{rev},asplit={K}" + "".join(f"[{x}]" for x in ps))
                outs = []
                for k in range(K):
                    o = g.lab("cr")
                    g.add(f"[{ps[k]}]atrim=start={_q(k * L)}:end={_q((k + 1) * L)},asetpts=PTS-STARTPTS,"
                          f"{_atempo(curve_speed(c['curve'], (k + 0.5) / K))}[{o}]")
                    outs.append(o)
                g.add("".join(f"[{o}]" for o in outs) + f"concat=n={K}:v=0:a=1[{a}]")
            else:
                g.add(f"[{i}:a]atrim=duration={_q(c['len'])},asetpts=PTS-STARTPTS{rev},{_atempo(c['speed'])}[{a}]")
            audio_labels.append(_audio_post(g, a, c, D, c["start"]))

    va = g.lab("vo")
    g.add(f"[{comp}]trim=duration={_q(total)},setpts=PTS-STARTPTS,format=yuv420p[{va}]")
    ao = g.lab("ao")
    if len(audio_labels) == 1:
        g.add(f"[{audio_labels[0]}]atrim=duration={_q(total)},alimiter=limit=0.95[{ao}]")
    else:
        g.add("".join(f"[{x}]" for x in audio_labels) +
              f"amix=inputs={len(audio_labels)}:duration=first:normalize=0,atrim=duration={_q(total)},alimiter=limit=0.95[{ao}]")
    return g, va, ao, W, H, fps, total


def _windowed(g: _G, comp: str, fx: str, a: float, D: float) -> str:
    """Áp chuỗi bộ lọc `fx` lên ảnh đã ghép chỉ trong [a, a + D] (cắt khúc đó, xử lý, đặt lại đè lên)."""
    c1, c2, e, o = g.lab("w1"), g.lab("w2"), g.lab("we"), g.lab("cp")
    g.add(f"[{comp}]split[{c1}][{c2}]")
    if ";" in fx:      # bộ lọc nhiều nhánh (gương, mơ màng…): nhãn tạm riêng cho mỗi lần dùng
        u = g.lab("u")
        fx = re.sub(r"\[_(\w+)\]", lambda m: f"[{u}_{m.group(1)}]", fx)
    g.add(f"[{c2}]trim=start={_q(a)}:end={_q(a + D)},setpts=PTS-STARTPTS,{fx},format=yuv420p,"
          f"setpts=PTS+{_q(a)}/TB[{e}]")
    g.add(f"[{c1}][{e}]overlay=eof_action=pass:enable='between(t,{_q(a)},{_q(a + D)})',format=yuv420p[{o}]")
    return o


def render(data: Path, pid: int, vid: str, tl: dict, out: Path, preview: bool = False) -> float:
    """Dựng timeline ra file `out`. Trả độ dài (giây)."""
    from . import progress
    work = Path(data) / "work" / f"nle_{int(pid)}_{vid}{'_pv' if preview else ''}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    try:
        ensure_fonts(work)
        g, v, a, W, H, fps, total = build(data, pid, vid, tl, work, preview)
        (work / "graph.txt").write_text(";\n".join(g.parts), "utf-8")
        ex = tl["export"]
        crf = 28 if preview else QUALITY[ex["quality"]][1]
        if ex["codec"] == "h265" and not preview:
            venc = ["-c:v", "libx265", "-crf", str(crf + 2), "-preset", "medium", "-tag:v", "hvc1"]
        else:
            venc = ["-c:v", "libx264", "-crf", str(crf), "-preset", "veryfast" if preview else "slow",
                    "-profile:v", "high"]
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats"]
        for args in g.inputs:
            cmd += args
        cmd += ["-/filter_complex", "graph.txt", "-map", f"[{v}]", "-map", f"[{a}]", "-r", _q(fps), *venc,
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-map_metadata", "-1",
                "-movflags", "+faststart", str(Path(out).resolve())]
        progress.check()
        _run_progress(cmd, work, total, "Xem thử" if preview else "Xuất video")
        return total
    finally:
        if not preview:
            shutil.rmtree(work, ignore_errors=True)


def _run_progress(cmd: list, work: Path, total: float, label: str) -> None:
    from . import progress
    p = subprocess.Popen(cmd, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace")
    err: list[str] = []

    def drain():
        for ln in p.stderr:
            err.append(ln)
    th = threading.Thread(target=drain, daemon=True)
    th.start()
    last = 0.0
    try:
        for ln in p.stdout:
            if ln.startswith("out_time_us="):
                try:
                    sec = int(ln.split("=")[1]) / 1e6
                except ValueError:
                    continue
                if time.time() - last > 1.0:
                    last = time.time()
                    progress.detail(f"{label}: {min(100, int(100 * sec / max(0.1, total)))}%")
    except progress.Cancelled:
        p.kill()
        raise
    rc = p.wait()
    th.join(timeout=2)
    if rc:
        lines = [x.strip() for x in "".join(err).strip().splitlines() if x.strip()]
        print("FFmpeg (nle) lỗi:\n" + "".join(err)[-4000:], flush=True)
        # dòng cuối thường chỉ là "Nothing was written…" / "Conversion failed!" — lấy dòng nói nguyên nhân thật
        generic = ("Nothing was written", "Conversion failed", "Error while filtering", "Terminating thread")
        cause = [x for x in lines if not any(g in x for g in generic)
                 and any(k in x.lower() for k in ("error", "invalid", "not match", "failed", "no such", "cannot"))]
        why = (cause or lines or [f"mã {rc}"])[-1]
        raise RuntimeError("Không dựng được video — thử bỏ thao tác vừa thêm (chuyển cảnh, hiệu ứng…) rồi dựng lại. "
                           "Chi tiết: " + why[:300])


# ======================================================================================================================
# Nối với luồng tự động
# ======================================================================================================================

def _copy(src: Path, dst: Path) -> None:
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copy2(src, tmp)
    tmp.replace(dst)


def has_timeline(data: Path, pid: int, vid: str) -> bool:
    try:
        return _tfile(data, pid, vid).is_file()
    except ValueError:
        return False


def export(data: Path, pid: int, vid: str, still_ok=None) -> str:
    """Dựng timeline lên bản edit (data/edited). Timeline mặc định -> trả lại bản của luồng tự động."""
    from . import progress
    edited = edited_path(data, pid, vid)
    d = pdir(data, pid, vid)
    fs = d / "final_src.mp4"
    if not fs.is_file():
        if not edited.is_file():
            raise RuntimeError("Không còn video đã edit trên máy")
        d.mkdir(parents=True, exist_ok=True)
        _copy(edited, fs)
    st = get(data, pid, vid)
    if st["noop"]:
        if still_ok and not still_ok():
            raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
        _copy(fs, edited)
        msg = "Đã trả về bản edit tự động"
    else:
        progress.step("Dựng video theo dòng thời gian (FFmpeg)")
        tmp = edited.with_name(edited.stem + ".nle.mp4")
        try:
            render(data, pid, vid, st["tl"], tmp)
            if still_ok and not still_ok():
                raise RuntimeError("Video đã được đăng / đang đăng — không thay bản edit")
            with _lock(pid, vid):          # thay file + ghi `out` cùng 1 khoá: main_source không nhận nhầm bản NLE
                tmp.replace(edited)
                raw = load_raw(data, pid, vid)
                raw["out"] = _stat(edited)
                _write(data, pid, vid, raw)
        finally:
            tmp.unlink(missing_ok=True)
        msg = "Đã xuất video"
    with _lock(pid, vid):
        raw = load_raw(data, pid, vid)
        raw["rendered"] = "" if st["noop"] else sig(st["tl"])
        raw["out"] = _stat(edited)
        if "tl" not in raw:
            raw["tl"] = st["tl"]
        _write(data, pid, vid, raw)
    return msg


def after_pipeline(data: Path, pid: int, vid: str, still_ok=None) -> str:
    """Luồng tự động vừa ghi lại data/edited (xuất lại câu lồng tiếng, dựng lại intro / outro…): nếu video có timeline
    thì bản mới làm nguồn "main" rồi dựng timeline lên trên. Trả lời nhắn thêm ('' = không có timeline)."""
    if not has_timeline(data, pid, vid):
        from . import edit_render
        return edit_render.again(data, pid, vid, still_ok)
    edited = edited_path(data, pid, vid)
    if not edited.is_file():
        return ""
    fs = pdir(data, pid, vid) / "final_src.mp4"
    with _lock(pid, vid):
        raw = load_raw(data, pid, vid)
        _drop_default_tl(data, pid, vid, raw, fs)
        _copy(edited, fs)
        _write(data, pid, vid, raw)
    st = get(data, pid, vid)
    if st["noop"]:
        with _lock(pid, vid):
            raw = load_raw(data, pid, vid)
            raw["rendered"] = ""
            raw["out"] = _stat(edited)
            _write(data, pid, vid, raw)
        return ""
    export(data, pid, vid, still_ok)
    return "đã dựng lại theo dòng thời gian"


def preview_path(data: Path, pid: int, vid: str) -> Path:
    return Path(data) / "work" / f"nle_preview_{int(pid)}_{vid}.mp4"


def render_preview(data: Path, pid: int, vid: str) -> str:
    st = get(data, pid, vid)
    out = preview_path(data, pid, vid)
    tmp = out.with_name(out.stem + ".tmp.mp4")
    try:
        render(data, pid, vid, st["tl"], tmp, preview=True)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return "Đã dựng bản xem thử"


# ======================================================================================================================
# Công cụ
# ======================================================================================================================

def freeze_frame(data: Path, src: Path, t: float) -> str:
    """Dừng hình: chụp 1 khung ở giây t -> ảnh trong thư viện (tên asset)."""
    from .vtemplate import store_asset
    tmp = cache_dir(data) / f"freeze_{int(time.time() * 1000)}.png"
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", _q(max(0, t)), "-i", str(src), "-frames:v", "1",
                        str(tmp)], capture_output=True)
    if r.returncode or not tmp.is_file():
        raise RuntimeError("Không chụp được khung hình")
    try:
        from .vtemplate import _meta, hide_asset
        raw = tmp.read_bytes()
        import hashlib
        known = f"{hashlib.sha256(raw).hexdigest()[:16]}.png" in _meta(data)
        name = store_asset(data, raw, "dung-hinh.png")
        if not known:       # ảnh tạm của 1 video: không hiện trong thư viện Tư liệu dùng chung (file vẫn giữ)
            hide_asset(data, name)
        return name
    finally:
        tmp.unlink(missing_ok=True)


def beats(src: Path) -> list[float]:
    """Dò nhịp (điểm nhạc mạnh) bằng năng lượng phổ tăng đột ngột — giây trong nguồn."""
    import numpy as np
    sr = 11025
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le",
                        "-t", "900", "-"], capture_output=True)
    x = np.frombuffer(r.stdout, dtype=np.float32)
    if x.size < sr:
        return []
    hop, win = 256, 1024
    n = 1 + (x.size - win) // hop
    # tính theo khúc 4096 khung (~16 MB / khúc): cả 15 phút 1 lần = ~1,2 GB RAM (máy 8 GB — soát 2026-12-05)
    hann = np.hanning(win).astype(np.float32)
    flux_parts, prev = [], None
    for a0 in range(0, n, 4096):
        idx = np.arange(win)[None, :] + hop * np.arange(a0, min(n, a0 + 4096))[:, None]
        mag = np.log1p(np.abs(np.fft.rfft(x[idx] * hann[None, :], axis=1))).astype(np.float32)
        if prev is not None:
            mag = np.vstack([prev, mag])
        flux_parts.append(np.maximum(0, np.diff(mag, axis=0)).sum(axis=1))
        prev = mag[-1:]
    flux = np.concatenate(flux_parts) if flux_parts else np.zeros(0)
    if flux.size < 3:
        return []
    k = 16
    local = np.convolve(flux, np.ones(k) / k, mode="same")
    thr = local + 0.5 * flux.std()
    out, last = [], -1.0
    for i in range(1, flux.size - 1):
        if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            t = (i + 1) * hop / sr
            if t - last >= 0.25:
                out.append(round(t, 3))
                last = t
    return out[:2000]


def tts(data: Path, pid: int, vid: str, ecfg: dict, text: str, voice: str, start: float) -> str:
    """Đọc chữ thành giọng (máy chủ giọng nói, giọng của kênh) -> đoạn tiếng mới trên timeline ở giây `start`."""
    from . import autoio, editproj, progress
    from .dub import VOICE_LABELS, VoiceStudio
    from .vtemplate import store_asset
    proj = editproj.load(data, pid, vid) or {}
    dub_cfg = {**(proj.get("dub_cfg") or {}), **{k: v for k, v in (ecfg.get("dub") or {}).items()
                                                  if k in ("voices", "pace", "voice_seed", "model", "language", "api")}}
    progress.step("Bật máy chủ giọng nói")
    if not autoio._ensure_server(dub_cfg):
        raise RuntimeError("Máy chủ giọng nói chưa bật được — xem trang Giọng nói")
    vs = VoiceStudio(dub_cfg)
    key = voice if voice in VOICE_LABELS else "female"
    work = Path(data) / "work" / f"nle_tts_{int(pid)}_{vid}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        name = vs.ensure_voice(work, vs.voice_spec(key))
        progress.step(f"Đọc: {text[:50]}")
        out = work / "tts.wav"
        vs.speak(text, out, voice=name)
        progress.check()
        asset = store_asset(data, out.read_bytes(), "doc-chu.wav")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    from .vtemplate import asset_path
    p = asset_path(data, asset)
    dur = probe(p)["dur"] if p else 2.0
    add_clip_server(data, pid, vid, {"id": "c" + asset[:10], "type": "audio", "src": "a:" + asset, "in": 0.0,
                                     "len": dur, "start": start, "name": "Đọc: " + text[:40]}, "audio")
    return "Đã đọc chữ thành giọng"
