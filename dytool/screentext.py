"""Chữ Trung trên hình NGOÀI phụ đề (người dùng 2026-12-03: "video chính cũng xoá hết chữ Trung, thay bằng chữ tiếng
Việt nếu chữ đó có ý nghĩa, còn quảng cáo / tên kênh của họ thì bỏ hẳn"):

1. `detect_items` — OCR 2 khung / giây (khung gần giống khung trước dùng lại kết quả), nối các ô chữ cùng nội dung qua
   các khung thành 1 "dòng chữ" (đứng yên: nhãn tên nhân vật, tiêu đề; chạy theo cảnh: băng rôn, màn hình điện thoại…);
2. `erase_regions` — vùng cần xoá (kèm lúc chữ thật sự hiện) cho inpaint.clean (AI) / delogo;
3. `translate` — AI đọc mọi dòng chữ đứng yên: chữ có ý nghĩa -> bản tiếng Việt ngắn, quảng cáo / tên kênh / tài khoản
   / "文案 / 剪辑 / 出品" / kêu gọi theo dõi -> bỏ;
4. `write_ass` — vẽ chữ Việt ĐÚNG chỗ chữ cũ (cỡ chữ theo ô chữ cũ, chữ dọc -> nhiều dòng ngắn), cùng lúc chữ cũ hiện.
Chữ chạy theo cảnh chỉ xoá, không vẽ lại (chữ đứng yên đè lên cảnh đang chạy trông lạc)."""
from __future__ import annotations

import json
import re
import subprocess
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from . import progress
from .hardsub import CJK, _ocr


def _similar(a: str, b: str) -> bool:
    return bool(a and b) and (a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.5)


def detect_items(video: Path, duration: float, w: int, h: int, band=None, fps: float = 2.0,
                 max_samples: int = 360) -> list[dict]:
    k = min(1.0, 540 / min(w, h))
    sw, sh = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    n = max(1, min(max_samples, int(duration * fps)))
    rate = n / max(duration, 0.1)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf", f"fps={rate:.5f},scale={sw}:{sh}",
                          "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    m = len(raw) // (sw * sh * 3)
    frames = np.frombuffer(raw[: m * sw * sh * 3], np.uint8).reshape(m, sh, sw, 3)
    dt = 1 / rate
    tracks: list[dict] = []
    last, last_res = None, []
    for i, img in enumerate(frames):
        if i % 10 == 0:
            progress.detail(f"tìm chữ Trung trên hình: khung {i + 1}/{m}")
            progress.check()
        t = (i + 0.5) * dt
        small = img[::8, ::8].astype(np.int16)
        if last is not None and np.abs(small - last).mean() < 3:
            res = last_res                               # cảnh đứng yên: chữ vẫn ở đó
        else:
            last, res = small, []
            r = _ocr()(img)
            if r.boxes is not None:
                for box, txt, score in zip(r.boxes, r.txts, r.scores):
                    nz = len(CJK.findall(txt))
                    if score < 0.5 or nz == 0 or (nz < 2 and score < 0.85):
                        continue
                    xs, ys = box[:, 0] / sw, box[:, 1] / sh
                    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
                    if band and band[0] - 0.02 <= (y0 + y1) / 2 <= band[1] + 0.02 and (x1 - x0) > (y1 - y0):
                        continue                         # phụ đề — đọc / xoá riêng (hardsub.extract_cues)
                    if (x1 - x0) * (y1 - y0) > 0.3:
                        continue
                    res.append((txt.strip(), float(score), (x0, y0, x1, y1)))
            last_res = res
        for txt, score, bx in res:
            cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            best = None
            for tr in tracks:
                if tr["last_i"] < i - 2 or tr["last_i"] == i:
                    continue
                pb = tr["boxes"][-1]
                d = abs((pb[0] + pb[2]) / 2 - cx) + abs((pb[1] + pb[3]) / 2 - cy)
                # băng rôn lia máy trôi ~0,1 khung / nửa giây; xa hơn = chữ khác cùng nội dung (không nối — nối nhầm thì
                # vùng xoá thành cả khung hình, đã gặp)
                if d < 0.15 and _similar(tr["texts"][-1], txt) and (best is None or d < best[0]):
                    best = (d, tr)
            if best:
                tr = best[1]
            else:
                tr = {"texts": [], "boxes": [], "ts": [], "scores": []}
                tracks.append(tr)
            tr["texts"].append(txt)
            tr["boxes"].append(bx)
            tr["ts"].append(t)
            tr["scores"].append(score)
            tr["last_i"] = i
    items = []
    for tr in tracks:
        # bản đọc hay gặp nhất (cùng số lần thì dài nhất) — OCR đôi khi đọc thiếu 1 chữ ở mép
        cnt: dict = {}
        for x in tr["texts"]:
            cnt[x] = cnt.get(x, 0) + 1
        text = max(cnt, key=lambda x: (cnt[x], len(x)))
        bs = np.array(tr["boxes"])
        centers = np.c_[(bs[:, 0] + bs[:, 2]) / 2, (bs[:, 1] + bs[:, 3]) / 2]
        # đứng yên = ô chữ gần như không đổi chỗ (nhãn tên trượt vào / mờ dần thì ô hơi xê dịch: vẫn tính đứng yên khi
        # ô bao mọi lần chỉ to hơn ô trung bình ≤ 1,6 lần)
        area = (bs[:, 2] - bs[:, 0]) * (bs[:, 3] - bs[:, 1])
        union = (bs[:, 2].max() - bs[:, 0].min()) * (bs[:, 3].max() - bs[:, 1].min())
        static = bool(float(np.abs(centers - centers.mean(0)).max()) < 0.015 or union <= 1.6 * float(area.mean()))
        t0 = max(0.0, tr["ts"][0] - dt * 0.6)
        t1 = min(duration, tr["ts"][-1] + dt * 0.6)
        if t0 <= dt:
            t0 = 0.0
        if t1 >= duration - dt:
            t1 = duration
        items.append({"text": text, "static": static, "t0": round(t0, 2), "t1": round(t1, 2), "dt": dt,
                      "box": [float(bs[:, 0].min()), float(bs[:, 1].min()), float(bs[:, 2].max()), float(bs[:, 3].max())],
                      "samples": [[round(t, 3), *[round(v, 4) for v in b]] for t, b in zip(tr["ts"], tr["boxes"])],
                      "score": round(float(np.mean(tr["scores"])), 3)})
    items.sort(key=lambda x: (x["t0"], x["box"][1]))
    for i, it in enumerate(items, 1):
        it["id"] = i
    return items


def _pad(b) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = b
    th = max(0.01, min(x1 - x0, (y1 - y0) * 1.0) if (y1 - y0) > (x1 - x0) else y1 - y0)   # cỡ 1 chữ
    return max(0.0, x0 - th * 0.5), max(0.0, y0 - th * 0.4), min(1.0, x1 + th * 0.5), min(1.0, y1 + th * 0.4)


def _runs(ts: list[float], dt: float) -> list[list[float]]:
    runs, cur = [], [ts[0]]
    for t in ts[1:]:
        if t - cur[-1] > dt * 1.6:
            runs.append(cur)
            cur = [t]
        else:
            cur.append(t)
    runs.append(cur)
    return runs


def erase_regions(items: list[dict], duration: float) -> list[dict]:
    """Vùng xoá chữ cho inpaint.clean: chữ đứng yên = 1 vùng (mỗi lần hiện 1 khoảng `spans`); chữ chạy theo cảnh = mỗi
    quãng giữa 2 khung mẫu 1 vùng nhỏ (gộp ô 2 khung) — không gộp cả quãng (băng rôn lướt qua nửa màn hình thành 1 ô
    khổng lồ)."""
    out = []
    for it in items:
        dt = it["dt"]
        ts = [s[0] for s in it["samples"]]
        if it["static"]:
            x0, y0, x1, y1 = _pad(it["box"])
            spans = [[max(0.0, r[0] - dt * 0.6), min(duration, r[-1] + dt * 0.6)] for r in _runs(ts, dt)]
            out.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "t0": spans[0][0], "t1": spans[-1][1],
                        "spans": spans, "item": it["id"]})
            continue
        # chạy theo cảnh: mỗi khung mẫu 1 vùng quanh ô chữ lúc đó, nới theo quãng chữ trôi tới khung mẫu kề (nửa mỗi
        # bên), trong nửa quãng thời gian quanh khung mẫu — các vùng nối đuôi, không gộp thành 1 ô khổng lồ. Vùng này
        # LÀM MỜ ("blur"), không xoá bằng AI: STTN mượn hình khung bên cạnh — chỗ đó chữ vẫn còn — vẽ ra bóng chữ (đã thử)
        ss = it["samples"]
        for k, smp in enumerate(ss):
            t, b = smp[0], smp[1:]
            mx = my = 0.0
            for nb in (ss[k - 1] if k else None, ss[k + 1] if k + 1 < len(ss) else None):
                if nb and abs(nb[0] - t) <= dt * 1.6:
                    dx = abs((nb[1] + nb[3]) - (b[0] + b[2])) / 2
                    dy = abs((nb[2] + nb[4]) - (b[1] + b[3])) / 2
                    if dx < 0.15 and dy < 0.15:
                        mx, my = max(mx, dx / 2), max(my, dy / 2)
            x0, y0, x1, y1 = _pad([b[0] - mx, b[1] - my, b[2] + mx, b[3] + my])
            t0, t1 = max(0.0, t - dt / 2), min(duration, t + dt / 2)
            if t1 - t0 > 0.01:
                out.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "t0": t0, "t1": t1,
                            "spans": [[t0, t1]], "item": it["id"], "blur": True})
    return [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()} for r in out]


def _where(b) -> str:
    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    v = "trên" if cy < 0.33 else ("giữa" if cy < 0.66 else "dưới")
    hz = "trái" if cx < 0.33 else ("giữa" if cx < 0.66 else "phải")
    return f"{v} {hz}"


def translate(items: list[dict], cfg: dict) -> dict:
    """{id: "bản tiếng Việt"} cho các dòng chữ đứng yên đáng giữ; dòng bị bỏ (quảng cáo, tên kênh…) không có trong kết
    quả. Không có AI / lỗi -> {} (chỉ xoá, không vẽ lại)."""
    from . import ai, subtitles
    cand = [it for it in items if it["static"] and it["t1"] - it["t0"] >= 0.5]
    if not cand or not ai.ready():
        return {}
    rows = [{"id": it["id"], "zh": it["text"], "lúc": f"{it['t0']:.1f}–{it['t1']:.1f}s", "chỗ": _where(it["box"]),
             **({"chữ_dọc": True} if (it["box"][3] - it["box"][1]) > 1.5 * (it["box"][2] - it["box"][0]) else {})}
            for it in cand]
    prompt = (
        "Đây là các dòng chữ tiếng Trung in trên 1 video ngắn Douyin (ngoài phụ đề lời thoại), đọc bằng OCR. Video sẽ "
        "đăng cho người Việt xem: chữ Trung bị xoá, dòng nào CÓ Ý NGHĨA với người xem thì in lại bằng tiếng Việt ở đúng "
        "chỗ đó.\n"
        "Với MỖI dòng, trả \"vi\":\n"
        "- bản tiếng Việt NGẮN GỌN (độ dài gần như bản gốc, kiểu chữ trên màn hình, không thêm chấm câu cuối) nếu dòng "
        "có ý nghĩa: tiêu đề, nhãn tên / vai nhân vật (女主 = Nữ chính, 苏父 = Bố Tô…), chú thích tình huống, tin nhắn / "
        "thông báo trong truyện, con số quan trọng. Tên người Trung dịch Hán-Việt (苏苒 = Tô Nhiễm), thống nhất với ghi "
        "chú ngữ cảnh nếu có;\n"
        "- chuỗi rỗng \"\" nếu là quảng cáo, tên / ID kênh, tài khoản, logo, watermark, ghi công (文案, 剪辑, 出品, 作者, "
        "导演…), kêu gọi theo dõi / thích / bình luận, số điện thoại, đường link, chữ trên biển hiệu không cần cho câu "
        "chuyện, hoặc chữ vô nghĩa / OCR đọc sai.\n"
        + subtitles.style_rules(cfg) +
        "Chỉ trả về mảng JSON [{\"id\": số, \"vi\": \"...\"}], đủ mọi id.\n\n" + json.dumps(rows, ensure_ascii=False))
    try:
        text = ai.ask(prompt)
        res = json.loads(text[text.find("["): text.rfind("]") + 1])
    except Exception as e:      # noqa: BLE001 — lỗi thì chỉ xoá chữ, không vẽ lại
        print(f"Dịch chữ trên hình lỗi: {e}", flush=True)
        return {}
    ids = {it["id"] for it in cand}
    out = {}
    for r in res if isinstance(res, list) else []:
        try:
            i, vi = int(r.get("id")), " ".join(str(r.get("vi") or "").split())
        except (AttributeError, TypeError, ValueError):
            continue
        vi = vi.strip(" .。")
        if i in ids and vi and not CJK.search(vi):
            out[i] = vi if len(vi) <= 120 else vi[:120].rsplit(" ", 1)[0]     # cắt ở ranh giới từ
    return out


def _paragraphs(overlay: list[dict]) -> list[dict]:
    """Các dòng nằm sát nhau trên dưới, hiện cùng lúc (tin nhắn, thông báo nhiều dòng) -> 1 đoạn ("n" dòng gốc): bản
    dịch từng dòng nối lại rồi xuống dòng theo tiếng Việt — mỗi dòng 1 cỡ chữ trông lộn xộn (đã gặp)."""
    out: list[dict] = []
    for o in sorted(overlay, key=lambda o: (o["t0"], o["box"][1])):
        b = o["box"]
        vert = (b[3] - b[1]) > 1.5 * (b[2] - b[0])
        for g in out:
            gb, last = g["box"], g["last"]
            lh = last[3] - last[1]
            if (not vert and not g["vert"] and abs(o["t0"] - g["t0"]) < 0.3 and abs(o["t1"] - g["t1"]) < 0.3
                    and abs(b[0] - last[0]) < 0.05            # cùng mép trái (dòng ngày giờ căn giữa thì riêng)
                    and -lh < b[1] - last[1] < lh * 1.6):
                prev = g["vi"].rstrip()
                cont = prev[-1:] in ",;:–-" or not o["vi"][:1].isupper()
                g["vi"] = prev + (" " if cont or prev[-1:] in ".!?…" else ". ") + o["vi"]
                g["box"] = [min(gb[0], b[0]), min(gb[1], b[1]), max(gb[2], b[2]), max(gb[3], b[3])]
                g["last"] = b
                g["n"] += 1
                break
        else:
            out.append({**o, "box": list(b), "last": b, "n": 1, "vert": vert})
    return out


def write_ass(overlay: list[dict], path: Path, width: int, height: int, hflip: bool = False) -> Path | None:
    """Chữ Việt thay chữ Trung, đúng chỗ + đúng lúc. Cỡ chữ = chiều cao 1 chữ cũ (chữ dọc: bề ngang cột chữ), chữ dài
    hơn ô cũ thì xuống dòng / nhỏ lại cho vừa (rộng tối đa ~1,6 lần ô cũ, không tràn khung hình). Trắng, viền tối như
    phụ đề. Lật video (hflip) thì đặt ở vị trí đã lật."""
    from . import subtitles
    font = subtitles.DEFAULT_FONT
    events, placed = [], []          # placed: (t0, t1, x0, y0, x1, y1) chữ đã đặt — tránh đè nhau
    for it in _paragraphs([o for o in overlay if o.get("vi") and not o.get("off")]):
        # chữ AI dịch / người dùng sửa có thể chứa { } \ -> libass hiểu là thẻ định dạng / xuống dòng (như subtitles)
        text = it["vi"].replace("\\", "/").replace("{", "(").replace("}", ")")
        x0, y0, x1, y1 = it["box"]
        spans = it.get("spans") or [[it["t0"], it["t1"]]]
        if it.get("n", 1) > 1:
            # đoạn nhiều dòng (tin nhắn, thông báo): 1 cỡ chữ cho cả đoạn, căn trái như bản gốc, tự xuống dòng theo
            # bề ngang đoạn. Cỡ theo khoảng cách dòng (ô OCR của chữ nghiêng cao hơn chữ thật)
            bw, bh = (x1 - x0) * width, (y1 - y0) * height
            size = max(14, min(int(bh / it["n"] * 0.62), int(height * 0.05)))
            max_w = min(width * 0.94, bw * 1.08)
            while True:
                meas = subtitles._measure(font, size)
                lines = subtitles.wrap_line(text, max_w, meas, max_lines=it["n"] + 3, hard_w=max_w)
                if size <= 14 or (size * 1.3 * len(lines) <= bh * 1.2 and max(meas(x) for x in lines) <= max_w):
                    break
                size = max(14, int(size * 0.92))
            lx = width - x1 * width if hflip else x0 * width
            lx = min(max(lx, 6), width - max(meas(x) for x in lines) - 6)
            ty = min(y0 * height, height - size * 1.3 * len(lines) - 4)
            placed.append((spans[0][0], spans[-1][1], lx, ty, lx + max_w, ty + size * 1.3 * len(lines)))
            ol, sh = max(2, round(size * 0.1)), max(1, round(size * 0.05))
            tag = f"{{\\an7\\pos({round(lx)},{round(ty)})\\fs{size}\\bord{ol}\\shad{sh}}}"
            for a, b in spans:
                events.append(f"Dialogue: 1,{subtitles._ts(a)},{subtitles._ts(b)},Default,,0,0,0,,{tag}"
                              + "\\N".join(lines))
            continue
        bw, bh = (x1 - x0) * width, (y1 - y0) * height
        vertical = bh > 1.5 * bw
        glyph = bw if vertical else bh
        start = max(14, min(int(glyph * 0.82), int(height * 0.06)))
        max_w = min(width * 0.9, max(bw * (1.0 if vertical else 1.25), glyph * 4.5))
        # ưu tiên 1 dòng (nhỏ chữ tới ~60 %), không vừa mới xuống dòng — dòng tin nhắn / thông báo nằm sát nhau
        size, lines = start, [text]
        for n_lines, floor in (((1, start * 0.6), (2, 14)) if not vertical else ((4, 14),)):
            size = start
            fit = False
            while size >= floor:
                meas = subtitles._measure(font, int(size))
                lines = subtitles.wrap_line(text, max_w, meas, max_lines=n_lines, hard_w=max_w)
                if len(lines) <= n_lines and max(meas(x) for x in lines) <= max_w:
                    fit = True
                    break
                size *= 0.92
            if fit:
                break
        size = max(14, int(size))
        meas = subtitles._measure(font, size)
        half_w = max(meas(x) for x in lines) / 2
        block = size * 1.22 * len(lines)
        cx = (x0 + x1) / 2 * width
        if hflip:
            cx = width - cx
        cx = min(max(cx, half_w + 6), width - half_w - 6)
        cy = min(max((y0 + y1) / 2 * height, block / 2 + 4), height - block / 2 - 4)
        ta, tb = spans[0][0], spans[-1][1]
        for _ in range(12):           # đè chữ đã đặt cùng lúc -> dời xuống dưới chữ đó
            hit = next((p for p in placed if p[0] < tb and ta < p[1] and p[2] < cx + half_w and cx - half_w < p[4]
                        and p[3] < cy + block / 2 and cy - block / 2 < p[5]), None)
            if not hit:
                break
            cy = hit[5] + block / 2 + 4
        if cy + block / 2 > height:
            continue
        placed.append((ta, tb, cx - half_w, cy - block / 2, cx + half_w, cy + block / 2))
        ol, sh = max(2, round(size * 0.1)), max(1, round(size * 0.05))
        tag = f"{{\\an5\\pos({round(cx)},{round(cy)})\\fs{size}\\bord{ol}\\shad{sh}}}"
        for a, b in spans:
            events.append(f"Dialogue: 1,{subtitles._ts(a)},{subtitles._ts(b)},Default,,0,0,0,,{tag}" + "\\N".join(lines))
    if not events:
        return None
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},40,&H00FFFFFF,&H00FFFFFF,&H00101010,&H8C000000,0,0,0,0,100,100,0,0,1,3,2,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return path


def overlay_items(items: list[dict], vi: dict) -> list[dict]:
    """Phần gọn để lưu vào dự án edit (xuất lại ở cửa sổ Xem lại bản edit vẽ lại đúng như lúc edit)."""
    out = []
    for it in items:
        if vi.get(it["id"]):
            ts = [s[0] for s in it["samples"]]
            spans = [[max(0.0, r[0] - it["dt"] * 0.6), r[-1] + it["dt"] * 0.6] for r in _runs(ts, it["dt"])]
            out.append({"id": it["id"], "zh": it["text"], "vi": vi[it["id"]], "box": it["box"], "t0": it["t0"],
                        "t1": it["t1"], "spans": spans})
    return out

