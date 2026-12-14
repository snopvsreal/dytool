"""Edit video bằng FFmpeg theo mẫu trong config:
che sub Trung (làm mờ dải) -> lật ngang -> nghiêng 1° (phóng to bù góc) -> phủ xanh 12% -> sub tiếng Việt."""

import json
import math
import subprocess
from pathlib import Path

from . import progress, subtitles


_codec_cache: dict[tuple[str, float], str] = {}


def video_codec(path: Path) -> str:
    """Mã hoá luồng hình ('h264', 'hevc'…; '' nếu không đọc được) — nhớ theo đường dẫn + giờ sửa file."""
    try:
        key = (str(path), path.stat().st_mtime)
    except OSError:
        return ""
    if key not in _codec_cache:
        if len(_codec_cache) > 500:
            _codec_cache.clear()
        try:
            _codec_cache[key] = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
                 "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return _codec_cache[key]


def probe(path: Path) -> tuple[int, int]:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height:stream_side_data=rotation", "-of", "json", str(path)],
        capture_output=True, text=True)
    try:
        st = json.loads(r.stdout)["streams"][0]
        w, h = int(st["width"]), int(st["height"])
    except (ValueError, KeyError, IndexError, TypeError):
        why = (r.stderr or "").strip().splitlines()[-1:] or ["không có hình"]
        raise RuntimeError(f"File không phải video đọc được (hỏng / tải dở?): {path.name} — {why[0][:160]}") from None
    rot = next((abs(int(d.get("rotation", 0))) for d in st.get("side_data_list", [])), 0)
    return (h, w) if rot in (90, 270) else (w, h)


def frame_rate(path: Path) -> str:
    """Tốc độ khung của video gốc dạng "30/1" / "30000/1001" (lỗi / lạ thì "30")."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=avg_frame_rate,r_frame_rate", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        st = json.loads(out)["streams"][0]
    except (ValueError, KeyError, IndexError):
        return "30"
    for r in (st.get("avg_frame_rate"), st.get("r_frame_rate")):
        try:
            n, d = (int(x) for x in str(r).split("/"))
            if d and 10 <= n / d <= 120:
                return f"{n}/{d}"
        except ValueError:
            pass
    return "30"


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(path)], capture_output=True, text=True, check=True).stdout
    return float(out.strip() or 0)


def _even(x: float) -> int:
    return int(round(x / 2)) * 2


# Thông số mã hoá bản cuối (người dùng 2026-12-04 "video chất lượng cao hơn về mọi mặt"): TikTok / Facebook nén lại
# mọi video — file gửi lên càng sạch thì bản sau nén càng đẹp. Trước: crf 20 + medium (ô crf / preset trong config.yaml
# nằm nhầm dưới `dub:` nên không có tác dụng). slow ~2 lần thời gian mã hoá của medium — máy chạy nền, chất lượng hơn
# tốc độ. Video đã edit trước đó giữ thông số cũ trong io.json (đoạn intro / outro nối không mã hoá lại phải khớp).
CRF, PRESET = 18, "slow"


def enc(cfg: dict) -> tuple[int, str]:
    """(crf, preset) xuất bản cuối theo cfg["output"], mặc định CRF / PRESET."""
    out = cfg.get("output") or {}
    return int(out.get("crf", CRF)), str(out.get("preset", PRESET))


def target_size(w: int, h: int, cfg: dict) -> tuple[int, int]:
    """Thu nhỏ để cạnh dài <= max_long_edge (mặc định 1920) — video 2K/4K encode rất chậm mà FB cũng nén lại.
    Cạnh ngắn < min_short_edge (mặc định 1080) -> phóng lên (lanczos + làm nét ở build_filter): video 720p / 540p của
    Douyin lên 1080×1920 — nền tảng xếp video 1080p vào bậc chất lượng cao hơn khi nén lại."""
    out = cfg.get("output", {})
    m, s = out.get("max_long_edge", 1920), out.get("min_short_edge", 1080)
    k = min(1.0, m / max(w, h))
    if s and min(w, h) < s:
        k = min(s / min(w, h), m / max(w, h))
    return _even(w * k), _even(h * k)


def band_rows(h: int, band: tuple[float, float], feather: int) -> tuple[int, int]:
    """Hàng trên / dưới (px) của dải làm mờ gồm cả phần mép mờ dần."""
    f = _even(feather)
    return max(0, _even(h * band[0]) - f), min(h, _even(h * band[1]) + f)


def feather_mask(work: Path, w: int, h: int, band: tuple[float, float], feather: int) -> Path:
    """Ảnh mặt nạ alpha cho dải mờ: 0 ở mép -> 255 khi vào tới lõi (smoothstep). Tạo 1 lần bằng geq rồi đưa
    vào FFmpeg dạng ảnh lặp — tính geq mỗi khung làm xuất chậm gấp đôi."""
    y1, y2 = band_rows(h, band, feather)
    f = max(1, _even(feather))
    out = work / f"mask_{w}x{y2 - y1}_{f}.png"
    if not out.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"color=c=black:s={w}x{y2 - y1}:d=0.04,format=gray,"
                        f"geq=lum='st(0,clip(min(Y,H-1-Y)/{f},0,1));255*ld(0)*ld(0)*(3-2*ld(0))'",
                        "-frames:v", "1", str(out)], check=True)
    return out


def build_filter(w: int, h: int, cfg: dict, ass_name: str | None, src_size: tuple[int, int] | None = None,
                 band: tuple[float, float] | None = None, feather: int = 0, mask_input: int | None = None,
                 fps: str = "30", boxes: list[dict] | None = None, enhance: bool = False,
                 overlay_ass: str | None = None) -> str:
    """boxes: vùng chữ Trung ngoài dải phụ đề cần làm mờ (hardsub.detect_text_boxes, tỉ lệ khung + giây).
    enhance: video gốc mờ / độ phân giải thấp -> khử nhiễu nhẹ + làm nét (người dùng 2026-12-02)."""
    chain = []
    if enhance:
        chain.append("hqdn3d=1.5:1.5:6:6")
    if src_size and src_size != (w, h):
        chain.append(f"scale={w}:{h}:flags=lanczos")
    if enhance:
        chain.append("unsharp=5:5:0.6:5:5:0")
    for i, bx in enumerate(boxes or []):
        if bx.get("off"):
            continue
        t0, t1 = float(bx.get("t0", 0)), float(bx.get("t1", 1e6))
        en = f"enable='between(t,{t0:.2f},{t1:.2f})'"
        if bx.get("erase"):
            # XOÁ chữ (người dùng 2026-12-02: dải mờ "to quá", muốn "đẹp, chuyên nghiệp"): delogo lấp ô chữ bằng điểm
            # ảnh viền quanh, chỉ trong lúc chữ hiện. Gần như không tốn thêm thời gian xuất (đo: 51 s video 23 s vs 22 s);
            # thêm lượt làm mềm (split + boxblur + overlay mỗi vùng) thì chậm gấp 8 -> bỏ
            x = max(2, int(bx["x"] * w))
            y = max(2, int(bx["y"] * h))
            bw = min(int(bx["w"] * w) + 1, w - x - 2)
            bh = min(int(bx["h"] * h) + 1, h - y - 2)
            if bw < 4 or bh < 4:
                continue
            chain.append(f"delogo=x={x}:y={y}:w={bw}:h={bh}:{en}")
            continue
        x, y = _even(bx["x"] * w), _even(bx["y"] * h)
        bw, bh = max(8, _even(bx["w"] * w)), max(8, _even(bx["h"] * h))
        bw, bh = min(bw, w - x), min(bh, h - y)
        if bw < 8 or bh < 8:
            continue
        r = max(1, min(18, min(bw, bh) // 4 - 1))
        chain.append(f"split[xa{i}][xb{i}];[xb{i}]crop={bw}:{bh}:{x}:{y},boxblur={r}:3[xc{i}];"
                     f"[xa{i}][xc{i}]overlay={x}:{y}:{en}")
    if band:
        # lõi mờ đặc = đúng dải sub Trung; thêm `feather` px mờ dần ở mép trên / dưới (không có cạnh cứng)
        f = _even(feather)
        y1, y2 = band_rows(h, band, feather)
        # boxblur yêu cầu bán kính < 1/2 cạnh nhỏ của kênh màu (= 1/4 chiều cao dải)
        b = max(1, min(int(cfg.get("hide_hardsub", {}).get("blur", 20)), (y2 - y1) // 4 - 1))
        blur = f"crop={w}:{y2 - y1}:0:{y1},boxblur={b}:2"
        if f and mask_input is not None:
            # mặt nạ alpha (feather_mask, ảnh PNG đưa vào bằng -loop 1): mép dải mờ tan dần vào hình
            chain.append(f"split[a][b];[{mask_input}:v]format=gray,scale={w}:{y2 - y1}[mk];[b]{blur}[bb];"
                         f"[bb][mk]alphamerge=shortest=1[bl];[a][bl]overlay=0:{y1}:shortest=1")
        else:
            chain.append(f"split[a][b];[b]{blur}[bl];[a][bl]overlay=0:{y1}")
    if cfg.get("hflip"):
        chain.append("hflip")
    deg = float(cfg.get("rotate_deg", 0))
    if deg:
        a = math.radians(abs(deg))
        # hệ số phóng to tối thiểu để khung xoay vẫn phủ kín khung gốc (không lộ góc đen)
        s = max(math.cos(a) + math.sin(a) * h / w, math.cos(a) + math.sin(a) * w / h) * 1.002
        chain.append(f"scale={_even(w * s)}:{_even(h * s)},rotate={math.radians(deg):.6f}:fillcolor=black,"
                     f"crop={w}:{h}")
    tint = cfg.get("tint")
    if tint and tint.get("opacity"):
        # pha màu chuẩn trên RGB: out = (1-a)*video + a*màu  (drawbox pha trong YUV cho màu đậm sai lệch)
        # r= tốc độ khung video gốc: blend lấy nhịp của lớp trên ([tint]) — thiếu r thì color mặc định 25 khung/s
        # -> video 30 khung/s ra còn 25 (mất khung, kém mượt)
        chain.append(f"format=gbrp[pre];color=c={tint['color']}:s={w}x{h}:r={fps},format=gbrp[tint];"
                     f"[tint][pre]blend=all_mode=normal:all_opacity={tint['opacity']}:shortest=1")
    if overlay_ass:
        # chữ Việt thay chữ Trung trên hình (screentext.write_ass) — dưới phụ đề
        chain.append(f"subtitles={overlay_ass}:fontsdir=fonts")
    if ass_name:
        chain.append(f"subtitles={ass_name}:fontsdir=fonts")
    chain.append("format=yuv420p")
    return "[0:v]" + ",".join(chain) + "[v]"


def _ai_cfg(sub_cfg: dict) -> dict:
    """Phần cài đặt phụ đề ảnh hưởng tới bản dịch (khoá lưu kết quả dịch): bỏ cách trình bày (font, cỡ, vị trí…)
    để sửa kiểu chữ sau khi lỗi không làm mất bản dịch đã có."""
    skip = ("font", "size", "color", "outline", "shadow", "margin", "style", "band", "pos", "box", "bold", "align",
            "highlight", "karaoke", "avoid_faces")
    return {k: v for k, v in sub_cfg.items() if not any(w in k for w in skip)}


def text_regions(cues: list[dict], dur: float, merge_gap: float = 0.3) -> list[dict]:
    """Ô chữ phụ đề Trung theo từng câu (hardsub.extract_cues "box") -> vùng xoá chữ cho build_filter: nới quanh chữ,
    hiện sớm / tắt muộn 0,1 s, câu liền nhau cùng chỗ thì gộp. Câu không có ô (dữ liệu bản cũ) -> bỏ qua.
    Vùng gộp giữ ô + lúc hiện RIÊNG từng câu (`parts`, xoá bằng AI: inpaint.py) — so nét chữ trong ô bao cả chục câu
    thì toàn là nền chuyển động, bước nối dài mặt nạ luôn tưởng chữ đã tắt -> sót vài khung đầu / cuối mỗi câu, chữ
    Trung nhấp nháy dưới phụ đề Việt (người dùng 2026-12-04)."""
    out: list[dict] = []
    for c in sorted(cues, key=lambda c: float(c["start"])):
        b = c.get("box")
        if not b:
            continue
        # nới rộng quanh ô OCR: ô OCR sát nét chữ, nét viền chữ còn dính ở mép thì delogo kéo thành vệt sọc
        th = max(0.012, b[3] - b[1])
        x0, y0 = max(0.0, b[0] - th * 0.6), max(0.0, b[1] - th * 0.45)
        x1, y1 = min(1.0, b[2] + th * 0.6), min(1.0, b[3] + th * 0.45)
        t0, t1 = max(0.0, float(c["start"]) - 0.1), min(dur, float(c["end"]) + 0.1)
        part = {"x": round(x0, 4), "y": round(y0, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4),
                "spans": [[round(t0, 3), round(t1, 3)]]}
        last = out[-1] if out else None
        if last and t0 - last["t1"] < merge_gap and abs((last["y"] + last["h"] / 2) - (y0 + y1) / 2) < 0.03:
            lx1, ly1 = last["x"] + last["w"], last["y"] + last["h"]
            last.update(x=min(last["x"], x0), y=min(last["y"], y0), t1=max(last["t1"], t1))
            last.update(w=max(lx1, x1) - last["x"], h=max(ly1, y1) - last["y"])
            last["spans"].append([round(t0, 3), round(t1, 3)])
            last["parts"].append(part)
            continue
        out.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "t0": t0, "t1": t1, "erase": True, "sub": True,
                    "spans": [[round(t0, 3), round(t1, 3)]],        # lúc chữ thật sự hiện (xoá bằng AI: inpaint.py)
                    "parts": [part]})
    return [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in out]


def _intro_src(spec: dict, src: Path, band, cfg: dict, proj: dict, dub_track, keep_proj, d: Path) -> None:
    """Thông tin intro tự động cần từ lần edit này (autoio.prepare_intro): file gốc, dải phụ đề, lật / màu, tiếng nền
    (video lồng tiếng: nhạc nền Demucs đã bỏ giọng — bản trong dự án edit nếu có, file đó còn giữ lâu hơn work/)."""
    spec.update(src=str(src.resolve()), band=list(band) if band else None,
                hflip=bool(cfg.get("hflip")), tint=cfg.get("tint") or {}, audio="bg" if dub_track else "orig")
    bg = Path(keep_proj) / "bg.flac" if keep_proj else None
    if not (bg and bg.is_file()):
        bg = Path(proj["background"]) if proj.get("background") else None
    spec["bg_src"] = str(bg) if bg and bg.is_file() else ""
    from . import autoio
    progress.step("Chuẩn bị intro (đoạn trong 1 cảnh, xoá chữ, chỗ đặt tiêu đề)")
    d.mkdir(parents=True, exist_ok=True)
    autoio.prepare_intro(spec, d)


def _ai_erase(src: Path, band, src_size, work: Path, cfg: dict, sub_cfg: dict, steps, found: dict):
    """Xoá MỌI chữ Trung bằng AI (người dùng 2026-12-03): phụ đề (ô chữ từng câu) + chữ khác trên hình (screentext) ->
    inpaint.clean ra video sạch. Chữ có ý nghĩa -> bản tiếng Việt vẽ lại đúng chỗ (trả danh sách overlay). Lỗi -> ném
    (edit dùng cách xoá thường)."""
    from . import inpaint, screentext
    if inpaint._device() != "cuda":
        raise inpaint.InpaintError("máy không có GPU NVIDIA (CPU quá chậm, vài giây / khung)")
    dur = duration(src)
    regions: list[dict] = []
    if band:
        cues = found.get("cues")
        if cues is None:
            from .hardsub import extract_cues
            cues = steps.run("ocr", [list(band), 2], lambda: extract_cues(src, band, *src_size, dur),
                             label="Đọc phụ đề trên video (OCR)")
        from .hardsub import edge_flashes
        flash = steps.run("flash", [list(band)], lambda: edge_flashes(src, band, *src_size, dur, cues or []))
        # gộp câu cách nhau < 0,8 s vào 1 vùng: khoảng hở giữa 2 câu (OCR đọc hụt khung mẫu) được nối mặt nạ trong
        # CÙNG 1 lượt STTN — 2 vùng riêng thì vùng sau mượn chữ câu trước chưa xoá trong khung cắt của nó, vẽ bóng chữ
        regions += text_regions(list(cues or []) + list(flash or []), dur, merge_gap=0.8)
    items: list[dict] = []
    if cfg.get("hide_text", True):
        items = steps.run("screentext", [list(band) if band else None, 2],
                          lambda: screentext.detect_items(src, dur, *src_size, band),
                          label="Tìm mọi chữ Trung trên hình")
        regions += screentext.erase_regions(items, dur)
    blur = [{k: r[k] for k in ("x", "y", "w", "h", "t0", "t1")} for r in regions if r.get("blur")]
    regions = [r for r in regions if not r.get("blur")]
    overlay: list[dict] = []
    if items and cfg.get("text_translate", True):
        vi = steps.run("screentext_vi", [[it["text"] for it in items], _ai_cfg(sub_cfg)],
                       lambda: {str(k): v for k, v in screentext.translate(items, sub_cfg).items()},
                       label="AI dịch chữ trên hình, bỏ quảng cáo / tên kênh")
        overlay = screentext.overlay_items(items, {int(k): v for k, v in (vi or {}).items()})
        if band:
            # chữ Việt in lại nằm trong dải phụ đề -> đè phụ đề Việt (thử 2026-12-03: "Nhà hàng Hồng Vận" chồng lên câu
            # thoại) -> chỉ xoá, không in lại
            overlay = [o for o in overlay if not (band[0] - 0.06 <= (o["box"][1] + o["box"][3]) / 2 <= band[1] + 0.06)]
    if not regions and not blur:
        return None, overlay, []
    out = work / f"{src.stem}_clean.mp4"
    progress.step(f"Xoá chữ Trung bằng AI ({len(regions)} vùng)")
    # máy chủ giọng nói giữ ~2,2 GB VRAM sau lồng tiếng: STTN thêm ~1,7 GB thì card 4 GB tràn sang RAM chung, chậm
    # gấp ~3–10 lần (đo trong app thật) -> TẮT máy chủ (lệnh giải phóng VRAM /system/flush-memory không đủ: vẫn
    # thấy 2 tiến trình giữ 3,9 GB). Lời mời outro đọc sau đó tự bật lại máy chủ (autoio.add_voice start=True)
    from . import gpu, services, vs_api

    def clean():
        with gpu.hold("xoá chữ bằng AI"):
            try:
                if not services.free_voice(cfg.get("dub") or {}):
                    vs_api.flush_memory(cfg.get("dub") or {})       # máy chủ ở nơi khác
            except Exception:       # noqa: BLE001 — máy chủ đang tắt / bận
                pass
            return inpaint.clean(src, regions, out, work, frame_rate(src), dur, blur=blur)
    n = steps.run("inpaint", [regions, blur, inpaint.MODEL_SHA256[:8], inpaint.EDGE_EXT], clean, files=lambda v: [out] if v else [])
    # chữ chạy theo cảnh đã làm mờ ngay trong video sạch -> không còn vùng nào cho bước xuất
    return (out if n and out.is_file() else None), overlay, []


def _ai_upscale(src: Path, src_size, size, work: Path, steps, tag: str) -> Path | None:
    """Phóng video gốc độ phân giải thấp lên cỡ xuất bằng Real-ESRGAN (upscale.py) — thay cho làm nét giả hqdn3d +
    unsharp. Lỗi -> ném (edit dùng cách cũ). tag: nguồn là video gốc hay video đã xoá chữ (khoá stepcache)."""
    from . import inpaint, upscale
    dev = inpaint._device()
    if dev != "cuda":
        raise upscale.UpscaleError("máy không có GPU NVIDIA (CPU quá chậm, vài giây / khung)")
    out = work / f"{Path(src).stem}_up.mp4"
    dur, fps = duration(src), frame_rate(src)
    n = upscale.count_frames(src, fps, dur)
    from . import gpu
    from .stepcache import _fsig

    def run():
        with gpu.hold("phóng to bằng AI"):
            return upscale.upscale(src, out, tuple(src_size), tuple(size), fps, dur, dev) or 1
    steps.run("upscale", [upscale.VERSION, list(src_size), list(size), tag, _fsig(Path(src))], run,
              label=f"Phóng to bằng AI (Real-ESRGAN) {src_size[0]}×{src_size[1]} → {size[0]}×{size[1]}, {n} khung",
              files=lambda v: [out])
    return out if out.is_file() else None


def pick_source(src: Path, band, src_size, work: Path, sub_cfg: dict, mode: str = "auto", steps=None,
                found: dict | None = None):
    """Chọn nguồn chữ để dịch. Trả về (các câu [{start,end,text,asr?}], "ocr"|"asr", có_giọng_nói, các đoạn
    Whisper nghe được tiếng người [(start, end)] — lồng tiếng chỉ tắt tiếng gốc ở các đoạn này, giữ tiếng mèo…).
    - Có phụ đề in cứng (OCR đọc được): dùng chữ OCR làm chính, đính kèm lời Whisper nghe được cùng
      khoảng thời gian để Claude đối chiếu (OCR đúng chữ hơn nhưng đôi khi đọc lỗi).
    - Không có phụ đề: dùng giọng nói (Whisper).
    - Chỉ có chữ, không có lời: vẫn dùng OCR (has_speech=False -> chỉ làm phụ đề, trừ khi bật dub.text_only)."""
    from .stepcache import NoSteps
    steps = steps or NoSteps()
    model, lang = sub_cfg.get("whisper_model", "small"), sub_cfg.get("source_lang", "zh")
    speech = steps.run("whisper", [model, lang],
                       lambda: subtitles.transcribe(src, work, model, lang, split=False),
                       label="Nghe giọng nói (Whisper)")
    spans = [(x["start"], x["end"]) for x in speech]
    speech_secs = sum(x["end"] - x["start"] for x in speech)
    has_speech = speech_secs >= 1.0
    cues = []
    if band and mode in ("auto", "ocr"):
        from .hardsub import extract_cues
        cues = steps.run("ocr", [list(band), 2], lambda: extract_cues(src, band, *src_size, duration(src)),
                         label="Đọc phụ đề trên video (OCR)")
        if found is not None:
            found["cues"] = cues            # ô chữ từng câu -> xoá chữ đúng chỗ, đúng lúc (text_regions)
    total = duration(src)
    use_ocr = mode == "ocr" or (mode == "auto" and cues and
                                sum(c["end"] - c["start"] for c in cues) >= min(3.0, 0.15 * total))
    if use_ocr and cues:
        for c in cues:
            c["asr"] = "".join(x["text"] for x in speech
                               if min(c["end"], x["end"]) - max(c["start"], x["start"]) > 0.2)
        return cues, "ocr", has_speech, spans
    return speech, "asr", has_speech, spans


def audio_rate(path: Path) -> int:
    """Tần số lấy mẫu luồng tiếng đầu tiên (0 = không có tiếng)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    try:
        return int(float(out.splitlines()[0])) if out else 0
    except (ValueError, IndexError):
        return 0


def needs_enhance(src_size: tuple[int, int]) -> bool:
    """Video gốc độ phân giải thấp (cạnh ngắn < 1000 px — Douyin hay trả 720p) -> khử nhiễu + làm nét nhẹ."""
    return min(src_size) < 1000


def export(src: Path, dst: Path, work: Path, cfg: dict, w: int, h: int, src_size, band, feather: int,
           ass_name: str | None, audio_track: Path | None, boxes=None, enhance: bool = False,
           overlay_ass: str | None = None) -> None:
    """Xuất video chính 1 lần bằng FFmpeg (che chữ, lật, nghiêng, phủ màu, phụ đề, tiếng lồng / tiếng gốc).
    Dùng chung cho edit() và cửa sổ Xem lại bản edit (editproj.rerender)."""
    mask_args, mask_input = [], None
    if band and feather:
        mask_input = 2 if audio_track else 1
        mask_args = ["-loop", "1", "-framerate", "30", "-t", f"{duration(src) + 1:.2f}",
                     "-i", str(feather_mask(work, w, h, band, feather).resolve())]
    crf, preset = enc(cfg)
    a_src = audio_track or src
    rate = audio_rate(a_src)
    # cân âm lượng (người dùng 2026-12-02): video nào cũng to như nhau ~ -14 LUFS (chuẩn Reels / TikTok). loudnorm
    # xuất 192 kHz -> trả về đúng tần số cũ (đoạn intro / outro nối không mã hoá lại phải cùng tần số)
    af = (["-af", f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample={rate}"] if cfg.get("audio_norm") and rate else [])
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(src.resolve()),
        *(["-i", str(Path(audio_track).resolve())] if audio_track else []),
        *mask_args,
        "-filter_complex", build_filter(w, h, cfg, ass_name, src_size, band, feather, mask_input,
                                        frame_rate(src), boxes=boxes, enhance=enhance, overlay_ass=overlay_ass),
        "-map", "[v]", "-map", "1:a" if audio_track else "0:a?", *af,
        # aq-mode 3: dồn bit cho vùng tối / trơn (trời, tường) — nguồn Douyin hay bị dải màu ở đó. Không đổi tiêu đề
        # luồng H.264 nên đoạn intro / outro (vtemplate.render_piece) vẫn nối không mã hoá lại được
        "-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-x264-params", "aq-mode=3",
        *(["-g", str(cfg["gop"])] if cfg.get("gop") else []),          # mở trong dytool Edit: tua từng khung cho nhẹ
        "-c:a", "aac", "-b:a", "192k", "-map_metadata", "-1", "-movflags", "+faststart",
        str(Path(dst).resolve()),
    ]
    progress.step("Xuất video (FFmpeg)")
    # chạy trong thư mục work để filter subtitles đọc file .ass bằng tên ngắn (tránh lỗi escape đường dẫn)
    subprocess.run(cmd, cwd=work, check=True)


def edit(src: Path, dst: Path, work: Path, cfg: dict) -> dict:
    """Trả về thông tin phụ: số câu sub. Kết quả từng bước tốn thời gian lưu ở work/<id>_steps (stepcache):
    edit lỗi / bị Dừng rồi Thử lại thì dùng lại, không chạy lại từ đầu; edit xong thì xoá.
    cfg["keep_project"] = thư mục giữ "dự án edit" (editproj.py) để sửa từng câu sau này."""
    from .stepcache import Steps
    steps = Steps(work, src)
    src_size = probe(src)
    w, h = target_size(*src_size, cfg)
    ass_name = None
    n_lines = 0
    sub_cfg = dict(cfg.get("subtitles", {}))
    proj: dict = {}

    # vị trí sub Trung cần che: auto = dò bằng OCR, fixed = dùng y_from/y_to, off = không che
    hs = cfg.get("hide_hardsub", {})
    mode = hs.get("mode", "auto") if hs.get("enabled", True) else "off"
    band = None
    if mode == "fixed":
        band = (hs["y_from"], hs["y_to"])
    elif mode == "auto":
        from .hardsub import detect_band
        band = steps.run("band", [], lambda: detect_band(src, duration(src), *src_size),
                         label="Dò vị trí phụ đề Trung")
        band = tuple(band) if band else None          # JSON trả list
    boxes = []
    ai_hide = cfg.get("hide_style") == "ai"
    if cfg.get("hide_text") and not ai_hide:
        # chữ Trung ngoài dải phụ đề (tiêu đề, chú thích…) — làm mờ từng vùng trong lúc nó hiện
        from .hardsub import detect_text_boxes
        try:
            boxes = steps.run("textboxes", [list(band) if band else None],
                              lambda: detect_text_boxes(src, duration(src), *src_size, band),
                              label="Tìm chữ Trung khác trên hình")
        except progress.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 — chỉ là phần thêm, lỗi thì bỏ qua
            print(f"Tìm chữ Trung ngoài phụ đề lỗi: {e}", flush=True)
            boxes = []
    enhance = bool(cfg.get("enhance")) and needs_enhance(src_size)
    if band:
        # đặt sub tiếng Việt đè lên đúng chỗ sub Trung cũ: căn giữa dải (write_ass dùng sub_cfg["band"])
        sub_cfg["margin_v_pct"] = max(0.02, 1 - band[1] + 0.005)
        sub_cfg["band"] = band
    dub_cfg = cfg.get("dub", {})
    dub_track = None
    source = "none"
    sub_lines, sub_texts, hl_src = [], [], []
    found: dict = {}
    if sub_cfg.get("enabled") or dub_cfg.get("enabled"):
        segs, source, has_speech, spans = pick_source(src, band, src_size, work, sub_cfg, cfg.get("text_source", "auto"),
                                               steps, found=found)
        # 3 trường hợp: có sub -> chữ OCR (+ giọng để đối chiếu) | không sub -> giọng nói | chỉ có chữ -> OCR
        want_dub = dub_cfg.get("enabled") and segs and (has_speech or dub_cfg.get("text_only", False))
        if want_dub:
            from .dub import dub_audio
            dub_track, sub_lines = dub_audio(src, segs, work, dub_cfg, sub_cfg, steps, speech_spans=spans, proj=proj)
            sub_texts = [x["text"] for x in sub_lines]
            n_lines = len(sub_lines)
            hl_src = [ln["vi"] for ln in proj.get("lines", [])]
        elif sub_cfg.get("enabled") and segs:
            n_lines = len(segs)
            lines, wins = [x["text"] for x in segs], [x["end"] - x["start"] + 0.3 for x in segs]
            asr = [x.get("asr", "") for x in segs]
            if sub_cfg.get("review", True):
                sub_cfg["brief"] = steps.run("brief", [lines, asr, _ai_cfg(sub_cfg)],
                                             lambda: subtitles.make_brief(lines, asr, sub_cfg),
                                             label="AI đọc cả video: nhân vật, xưng hô, tên riêng")
            texts = steps.run("translate_sub", [lines, wins, asr, _ai_cfg(sub_cfg)],
                              lambda: subtitles.translate_utterances(lines, wins, sub_cfg, asr=asr),
                              label="Dịch phụ đề (Claude)")
            if sub_cfg.get("review", True):
                texts = steps.run("review_sub", [lines, asr, texts, _ai_cfg(sub_cfg)],
                                  lambda: subtitles.review_translation(lines, asr, texts, None, sub_cfg),
                                  label="AI soát lại bản dịch")
            sub_lines, sub_texts = segs, texts
            hl_src = texts
            proj["sub_only"] = [{"start": round(float(s["start"]), 3), "end": round(float(s["end"]), 3),
                                 "zh": s["text"], "asr": s.get("asr", ""), "vi": t} for s, t in zip(segs, texts)]
        if sub_cfg.get("enabled") and sub_lines:
            if sub_cfg.get("highlight"):
                # tô vàng 1 cụm đáng nhấn mỗi câu (AI chọn) — lỗi / không có AI thì phụ đề như cũ
                sub_cfg["highlights"] = steps.run("highlight", [hl_src],
                                                  lambda: subtitles.pick_highlights(hl_src, sub_cfg),
                                                  label="Chọn từ khoá tô màu phụ đề")
            if sub_cfg.get("avoid_faces", True) and cfg.get("hide_style") != "blur":
                # phụ đề đè mặt người -> dời câu đó lên / xuống (y lưu trong câu phụ đề: dự án edit xuất lại vẫn giữ)
                ys = steps.run("subpos", [[[round(float(s["start"]), 3), round(float(s["end"]), 3)] for s in sub_lines],
                                          sub_texts, [w, h], sub_cfg.get("band"), 1],
                               lambda: subtitles.face_safe_y(src, sub_lines, sub_texts, w, h, sub_cfg),
                               label="Phụ đề tránh đè mặt người")
                for s, y in zip(sub_lines, ys):
                    if y is None:
                        s.pop("y", None)
                    else:
                        s["y"] = y
                moved = sum(1 for y in ys if y is not None)
                if moved:
                    progress.detail(f"dời {moved} câu phụ đề khỏi khuôn mặt")
            ass_name = subtitles.write_ass(sub_lines, sub_texts, work / f"{src.stem}.ass", w, h, sub_cfg).name

    # che phụ đề Trung: "erase" (mặc định kênh) = xoá đúng ô chữ của từng câu lúc câu hiện (text_regions) — dải mờ cả
    # bề ngang bị chê "to quá"; không đọc được ô chữ (nguồn chữ = giọng nói, OCR bản cũ…) thì vẫn dải mờ như cũ
    blur_band = band
    clean_src, overlay, overlay_ass, moving = None, [], None, []
    ai_ok = False
    if ai_hide:
        try:
            clean_src, overlay, moving = _ai_erase(src, band, src_size, work, cfg, sub_cfg, steps, found)
            ai_ok = True
        except progress.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 — không xoá được bằng AI (không có GPU, card lỗi…) -> delogo như cũ
            print(f"Xoá chữ bằng AI không chạy được: {e} — dùng cách xoá thường", flush=True)
            progress.detail(f"xoá chữ bằng AI không chạy được ({e}) — dùng cách xoá thường")
            clean_src, overlay, moving = None, [], []
        if ai_ok:
            # chữ chạy theo cảnh: làm mờ (build_filter) trên video đã xoá chữ; không có vùng nào cần xoá = không có
            # phụ đề / chữ đứng yên -> không còn gì để che thêm
            boxes = moving
            if clean_src or not band:
                blur_band = None
            if overlay:
                from . import screentext
                p = screentext.write_ass(overlay, work / f"{src.stem}_text.ass", w, h, bool(cfg.get("hflip")))
                overlay_ass = p.name if p else None
        elif cfg.get("hide_text"):
            from .hardsub import detect_text_boxes
            try:
                boxes = steps.run("textboxes", [list(band) if band else None],
                                  lambda: detect_text_boxes(src, duration(src), *src_size, band),
                                  label="Tìm chữ Trung khác trên hình")
            except progress.Cancelled:
                raise
            except Exception as e:      # noqa: BLE001
                print(f"Tìm chữ Trung ngoài phụ đề lỗi: {e}", flush=True)
    if band and not ai_ok and cfg.get("hide_style") in ("erase", "ai"):
        cues = found.get("cues")
        if cues is None:
            from .hardsub import extract_cues
            cues = steps.run("ocr", [list(band), 2], lambda: extract_cues(src, band, *src_size, duration(src)),
                             label="Đọc phụ đề trên video (OCR)")
        from .hardsub import edge_flashes
        flash = steps.run("flash", [list(band)],
                          lambda: edge_flashes(src, band, *src_size, duration(src), cues or []))
        regions = text_regions(list(cues or []) + list(flash or []), duration(src))
        if regions:
            boxes = regions + list(boxes or [])
            blur_band = None
    feather = 0
    if blur_band:
        # mép mờ dần: đủ rộng để chữ Việt 2 dòng (căn giữa dải) tràn ra mà không thấy "lòi khỏi khung"
        feather = round(subtitles.feather_px(band, w, h, sub_cfg))
    if ass_name or overlay_ass:
        subtitles.ensure_fonts(work)
    tpl = cfg.get("template")
    auto = cfg.get("auto_io") or None       # intro / outro tự động (autoio.py)
    # không có mẫu edit: video chính XUẤT 1 LẦN, intro / outro là đoạn riêng nối vào không mã hoá lại (autoio.assemble)
    # — người dùng 2026-12-01. Có mẫu edit (hiệu ứng cả video, nhạc nền…): áp mẫu thêm 1 lần như trước.
    seg = bool(auto and not tpl)
    final = dst
    if tpl:
        dst = work / f"{src.stem}_base.mp4"      # bản edit chính -> áp mẫu (vtemplate) ra file cuối
    elif seg:
        dst = Path(cfg["keep_base"]) if cfg.get("keep_base") else work / f"{src.stem}_base.mp4"
        dst.parent.mkdir(parents=True, exist_ok=True)
    vsrc = clean_src or src          # đã xoá chữ bằng AI: xuất từ video sạch
    x_size, x_enh, up_src = src_size, enhance, None
    erased = bool(clean_src)
    if enhance and cfg.get("upscale_ai", True):
        # nguồn độ phân giải thấp: phóng to bằng AI (Real-ESRGAN) thay làm nét giả — người dùng 2026-12-04
        try:
            up_src = _ai_upscale(vsrc, src_size, (w, h), work, steps, "clean" if clean_src else "raw")
        except progress.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001 — không GPU / card lỗi / hết VRAM -> làm nét như cũ
            print(f"Phóng to bằng AI không chạy được: {e} — làm nét thường", flush=True)
            progress.detail(f"phóng to bằng AI không chạy được ({e}) — làm nét thường")
            up_src = None
        if up_src:
            vsrc, x_size, x_enh = up_src, (w, h), False
    export(vsrc, dst, work, cfg, w, h, x_size, blur_band, feather, ass_name, dub_track, boxes=boxes, enhance=x_enh,
           overlay_ass=overlay_ass)
    keep_proj = cfg.get("keep_project")
    if keep_proj:
        # dự án edit: đủ để sửa từng câu / xuất lại mà không lồng tiếng lại cả video (editproj.py). Lỗi chỉ ghi log
        try:
            from . import editproj
            # đã phóng to bằng AI: dự án giữ bản phóng to (xuất lại không phóng lại vài phút)
            editproj.capture(Path(keep_proj), src, proj, cfg=cfg, sub_cfg=sub_cfg, w=w, h=h, src_size=x_size,
                             band=band, feather=feather, boxes=boxes, enhance=x_enh, blur_band=bool(blur_band),
                             main_kind="autoio" if auto else ("proj" if tpl else "edited"), tpl=tpl,
                             sub_lines=sub_lines if not proj.get("lines") else None, clean=up_src or clean_src,
                             overlay=overlay)
            if (up_src or clean_src) and (Path(keep_proj) / "clean.mp4").is_file():
                clean_src = Path(keep_proj) / "clean.mp4"      # giữ lâu hơn work/: intro + xuất lại dùng bản này
        except progress.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001
            import traceback
            print(f"Không giữ được dự án edit: {e}", flush=True)
            traceback.print_exc()
    if seg:
        from . import autoio
        it = auto.get("intro")
        if it and it.get("style") == "hook":
            # mở đầu bằng cao trào: đoạn 2–4 s hấp dẫn nhất cắt từ chính bản edit vừa xuất (autoio.pick_hook)
            cues = [(float(x["start"]), float(x["end"]), t) for x, t in zip(sub_lines, sub_texts)]
            progress.step("Chọn đoạn cao trào để mở đầu video")
            pick = steps.run("hook", [cues, it.get("tc")],
                             lambda: autoio.pick_hook(cues, duration(src), sub_cfg.get("context", ""), it.get("tc")),
                             label="AI chọn đoạn cao trào để mở đầu")
            autoio.apply_hook(it, dst, pick, overlay)
        elif it:
            _intro_src(it, clean_src or src, band, cfg, proj, dub_track, keep_proj, dst.parent)
        if cfg.get("auto_io_finish"):
            cfg["auto_io_finish"](auto)      # giọng đọc lời mời outro: đọc sau lồng tiếng (máy chủ giọng nói đang bật)
        try:
            autoio.assemble(dst.parent, dst, final, auto, *enc(cfg), work / f"{src.stem}_io")
        finally:
            if not cfg.get("keep_base"):
                dst.unlink(missing_ok=True)
    if tpl:
        from . import vtemplate
        if auto and auto.get("intro"):
            # intro lấy từ video GỐC: xoá chữ Trung, lật / phủ màu như bản edit (vtemplate._auto_hook)
            _intro_src(auto["intro"], clean_src or src, band, cfg, proj, dub_track, keep_proj,
                       Path(cfg["keep_base"]).parent if cfg.get("keep_base") else work)
        if auto and cfg.get("auto_io_finish"):
            cfg["auto_io_finish"](auto)      # giọng đọc lời mời outro: đọc sau lồng tiếng (máy chủ giọng nói đang bật)
        progress.step("Áp mẫu edit (intro / outro, hiệu ứng)")
        keep = cfg.get("keep_base") if auto else None
        try:
            vtemplate.apply(dst, final, work, tpl, work.parent, crf=enc(cfg)[0], preset=enc(cfg)[1], auto=auto)
            if keep:
                # giữ bản edit chưa intro / outro: sửa chữ intro / outro sau này chỉ dựng lại bước này (autoio.rerender)
                Path(keep).parent.mkdir(parents=True, exist_ok=True)
                dst.replace(keep)
            elif keep_proj:
                # mẫu edit không intro / outro tự động: giữ bản chính trong dự án edit (timeline phát bản này)
                Path(keep_proj).mkdir(parents=True, exist_ok=True)
                dst.replace(Path(keep_proj) / "main.mp4")
        finally:
            dst.unlink(missing_ok=True)
    steps.clear()            # edit xong: lần Edit lại sau dịch / đọc mới
    return {"sub_lines": n_lines, "band": band, "dubbed": bool(dub_track), "text_source": source,
            "boxes": len(boxes), "ai_erased": erased, "text_vi": len(overlay),
            "upscaled": bool(up_src)}
