"""Bộ thành phần dựng sẵn cho video theo mô tả (HyperFrames registry, github.com/heygen-com/hyperframes/registry — Apache-2.0).

Người dùng 2026-12-15 chọn "kho khối dựng sẵn" (bàn với Codex): thay vì AI tự vẽ tay mọi chuyển động, dytool đóng gói sẵn 1 bộ
thành phần đã thử chạy đúng ở khung dọc 1080×1920 với chữ tiếng Việt, AI chỉ chọn thành phần + điền chữ / số.

Cách dùng trong cảnh (AI viết):
  <div data-kit="headline-slam" data-at="0.4" data-for="2.5" data-vars='{"text": "Ăn sáng đúng cách"}'
       style="left:90px;top:380px;width:900px;height:420px"></div>
  data-at = giây tính từ đầu cảnh, hoặc "@cụm từ" = lúc giọng đọc tới cụm từ đó; data-for = số giây (bỏ trống = tới hết cảnh).
`expand` (hyper.assemble gọi) đổi thành thẻ gắn thật của HyperFrames (data-composition-src, giờ TUYỆT ĐỐI theo mốc giọng đọc của
lần dựng này -> đọc lại giọng thì tự khớp, không phải nhờ AI vẽ lại), lọc biến theo khai báo của thành phần, chép file vào bản dựng.

File thành phần ở dytool/assets/hfkit/<tên>.html, tạo bằng scripts/make_hfkit.py (tải đúng bản HyperFrames ghim, bỏ thẻ nạp GSAP
qua mạng, nới thời lượng đặt cứng bên trong để thành phần sống đúng data-for). Danh sách + mô tả tiếng Việt: KIT dưới đây."""
from __future__ import annotations

import html as _html
import json
import math
import re
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "assets" / "hfkit"

# tên -> (nhóm, mô tả cho AI: khi nào dùng, biến quan trọng). Chỉ những thành phần đã thử: hiện đúng ở khung dọc, chữ tiếng Việt,
# không cần GPU / WebGL, tua tới lui ra đúng hình (scripts/make_hfkit.py chạy lại bài thử).
KIT: dict[str, tuple[str, str]] = {
    "headline-slam": ("text", "tiêu đề đập mạnh vào màn hình rồi rung nhẹ — câu mở gây sốc; accent_word_index = từ thứ mấy (từ 0) tô màu kênh"),
    "per-word-rise": ("text", "từng từ nổi lên từ mờ sang nét — câu khẳng định bình tĩnh"),
    "text-shimmer": ("text", "tiêu đề lớn có vệt sáng lướt qua chữ — từ khoá / tên chủ đề (≤ 4 từ)"),
    "titlecard-calm": ("text", "thẻ tiêu đề: dòng nhỏ kicker ở trên + tiêu đề lớn — mở đầu / sang phần mới"),
    "titlecard-lockup": ("text", "tiêu đề + dòng mô tả + vạch kẻ, kiểu bìa — mở / kết video"),
    "ticker-takeover": ("text", "chữ quay như máy đánh bạc qua các lựa chọn rồi dừng ở đáp án — options = các từ cách nhau dấu phẩy, final_word = từ cuối"),
    "push-in": ("text", "1 cụm chữ to giữa màn hình, máy đẩy chậm vào — nhấn 1 ý quan trọng"),
    "marker-highlight": ("mark", "câu chữ có 1 từ được bút dạ tô / khoanh / gạch chân — emphasis_word là từ CÓ trong text; style: highlight/circle/underline/scribble"),
    "outline-draw": ("mark", "khung viền tự vẽ quanh 1 vùng — đặt div đúng bằng vùng cần khoanh"),
    "count-up": ("num", "số lớn đếm chạy từ start tới end, có prefix / suffix (vd suffix \"%\", \" triệu\")"),
    "conic-progress-ring": ("num", "vòng tròn phần trăm tự đầy tới progress (0–100), label = chữ giữa vòng (vd \"73%\")"),
    "chart-story": ("num", "biểu đồ nhỏ tự vẽ: type bars/line/donut/progress, data = số cách dấu phẩy, labels = nhãn cách dấu phẩy, emphasize = chỉ số cột nhấn, unit"),
    "decline-chart": ("num", "đường đi xuống + số đếm lùi — thứ giảm dần (label, start_value, end_value)"),
    "star-rating-fill": ("num", "hàng sao đánh giá tự tô tới rating"),
    "beat-pulse-background": ("bg", "nền mờ đổi sắc nhịp nhàng theo màu kênh — đặt phủ cả khung ở cảnh mở / kết (left:0;top:0;width:1080px;height:1920px)"),
    "grain-field": ("bg", "nền lưới chấm nhỏ trôi nhẹ — nền cho cảnh số liệu / kỹ thuật"),
    "curtain-reveal": ("fx", "rèm sân khấu kéo sang 2 bên — màn mở đầu kịch tính, đặt phủ cả khung, nội dung của bạn nằm SAU nó"),
    "cta-lockup": ("end", "màn kết: câu kêu gọi + nút + dòng nhỏ (action_line, button_label, microcopy)"),
    "cta-close": ("end", "câu kết lớn hiện từng từ + nút (action_line, button_label)"),
    "logo-sting": ("end", "tên kênh / thương hiệu đập vào + vòng sáng — dấu ấn cuối video (wordmark)"),
    "chat-message": ("ui", "1 tin nhắn bong bóng như iMessage — type sent/recv, text"),
    "native-notification-pop": ("ui", "thông báo điện thoại rơi xuống — title, body, app_label"),
    "notes-typing": ("ui", "ứng dụng ghi chú tự gõ — title, lines (các dòng cách nhau dấu |)"),
}

GROUPS = {"text": "Chữ / tiêu đề", "mark": "Nhấn mạnh", "num": "Số liệu", "bg": "Nền", "fx": "Hiệu ứng", "end": "Kết video", "ui": "Giao diện điện thoại"}


def available() -> dict[str, tuple[str, str]]:
    return {k: v for k, v in KIT.items() if (DIR / f"{k}.html").is_file()}


NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")


def schema(name: str) -> list[dict]:
    """Biến mà thành phần khai báo (data-composition-variables)."""
    if name not in KIT or not NAME.fullmatch(name):
        return []
    try:
        src = (DIR / f"{name}.html").read_text("utf-8")
    except OSError:
        return []
    m = re.search(r"data-composition-variables='(\[.*?\])'", src, re.S)
    try:
        return json.loads(m.group(1)) if m else []
    except ValueError:
        return []


def _num(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def _vars(name: str, raw: str) -> dict:
    """Biến AI điền -> chỉ biến có khai báo, đúng kiểu (enum ngoài danh sách / số hỏng bị bỏ = dùng mặc định)."""
    try:
        got = json.loads(_html.unescape(raw or "{}"))
    except ValueError:
        return {}
    if not isinstance(got, dict):
        return {}
    out = {}
    for v in schema(name):
        k = v.get("id")
        if k not in got or k == "accent":                    # accent "green" = màu kênh (--brand), không cho đổi
            continue
        x, t = got[k], v.get("type")
        if t == "string" and isinstance(x, (str, int, float)) and not isinstance(x, bool):
            out[k] = str(x)[:int(_num(v.get("maxLength")) or 160)]
        elif t == "number" and not isinstance(x, bool) and _num(x) is not None:
            n = _num(x)
            out[k] = int(n) if n == int(n) and abs(n) < 1e15 else n
        elif t == "boolean" and x in (True, False, "true", "false"):
            out[k] = x in (True, "true")
        elif t == "enum" and x in [o.get("value") for o in v.get("options") or []]:
            out[k] = x
        elif t == "color" and isinstance(x, str) and re.fullmatch(r"#[0-9a-fA-F]{6}|var\(--[\w-]+\)", x):
            out[k] = x
    return out


# thẻ div RỖNG có thuộc tính data-kit (nháy kép / đơn, cách quanh dấu =); giá trị thuộc tính có thể chứa ">"
TAG = re.compile(r"""<div\b((?:[^>"']|"[^"]*"|'[^']*')*?(?<![\w-])data-kit\s*=\s*["']([a-z0-9-]+)["'](?:[^>"']|"[^"]*"|'[^']*')*)>\s*</div>""", re.S)
# thuộc tính gắn thành phần chỉ dytool được sinh: AI tự viết = lách danh sách đã duyệt / bỏ qua lọc biến
RESERVED = re.compile(r"""(?<![\w-])(?:data-composition-src|data-composition-id|data-variable-values)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)


def _attr(attrs: str, k: str) -> str | None:
    m = re.search(rf"""(?<![\w-]){k}\s*=\s*(?:"([^"]*)"|'([^']*)')""", attrs)
    return None if not m else (m.group(1) if m.group(1) is not None else m.group(2))


MIN_W, MIN_H = 600, 300                                     # khung nhỏ hơn: thành phần co theo khung -> chữ li ti (đã gặp 600×134)
SAFE = (90, 290, 990, 1230)                                 # x0, y0, x1, y1 vùng an toàn (hyper.RULES)
FULL = "left:0px;top:0px;width:1080px;height:1920px"


def _box(style: str) -> str:
    """style AI viết -> CHỈ left / top / width / height (px) + biến màu --bg / --fg. Khung quá nhỏ nới quanh đúng tâm AI chọn,
    quá lớn thu lại, giữ trong vùng an toàn; khung phủ cả khung hình (nền) để nguyên."""
    px, extra = {}, []
    for decl in style.split(";"):
        k, _, v = decl.partition(":")
        k, v = k.strip().lower(), v.strip()
        if k in ("left", "top", "width", "height"):
            m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(?:px)?", v)
            n = _num(m.group(1)) if m else None
            if n is not None:
                px[k] = n
        elif k in ("--bg", "--fg") and re.fullmatch(r"#[0-9a-fA-F]{3,8}|rgba?\([\d\s.,%]+\)", v):
            extra.append(f"{k}:{v}")
    tail = "".join(";" + x for x in extra)
    if not all(k in px for k in ("left", "top", "width", "height")):
        return f"left:{SAFE[0]}px;top:{SAFE[1]}px;width:{SAFE[2] - SAFE[0]}px;height:{SAFE[3] - SAFE[1]}px" + tail
    if px["width"] >= 1000 and px["height"] >= 1700:
        return FULL + tail
    w = min(max(px["width"], MIN_W), SAFE[2] - SAFE[0])
    h = min(max(px["height"], MIN_H), SAFE[3] - SAFE[1])
    cx, cy = px["left"] + px["width"] / 2, px["top"] + px["height"] / 2
    x = min(max(cx - w / 2, SAFE[0]), SAFE[2] - w)
    y = min(max(cy - h / 2, SAFE[1]), SAFE[3] - h)
    return f"left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px" + tail


def _install(name: str, proj: Path) -> None:
    """Chép file thành phần vào bản dựng (so NỘI DUNG; đích phải nằm trong proj, ghi qua file tạm)."""
    src = (DIR / f"{name}.html").read_bytes()
    d = proj / "compositions" / "components"
    d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{name}.html"
    if proj.resolve() not in dst.resolve().parents:
        raise ValueError("thư mục thành phần nằm ngoài bản dựng")
    try:
        if dst.read_bytes() == src:
            return
    except OSError:
        pass
    tmp = d / f".{name}.tmp"
    tmp.write_bytes(src)
    tmp.replace(dst)


def expand(html: str, s: dict, find=None, proj: Path | None = None, warn: list | None = None) -> str:
    """Thẻ data-kit trong 1 cảnh -> thẻ gắn thành phần HyperFrames. s = mốc cảnh {at, end}; find(cụm từ) -> giây (giọng đọc).
    Thuộc tính gắn thành phần AI tự viết bị bỏ (chỉ gắn được thành phần trong danh sách đã duyệt)."""
    html = RESERVED.sub("", html or "")
    if "data-kit" not in html:
        return html
    have = available()
    span = max(0.0, s["end"] - s["at"])

    def one(m: re.Match) -> str:
        attrs, name = m.group(1), m.group(2)
        if name not in have:
            if warn is not None:
                warn.append(f"không có thành phần {name}")
            return ""
        if span < 0.3:
            return ""
        at = _attr(attrs, "data-at") or "0"
        if at.startswith("@") and find:
            t0 = _num(find(at[1:]))
            t0 = s["at"] if t0 is None else t0
        else:
            n = _num(at)
            t0 = s["at"] + max(0.0, n) if n is not None else s["at"]
        t0 = min(max(s["at"], t0), s["end"] - 0.3)
        d = _num(_attr(attrs, "data-for") or 0) or 0
        dur = s["end"] - t0 if d <= 0 else min(d, s["end"] - t0)
        dur = round(max(dur, 0.3), 3)
        vals = json.dumps(_vars(name, _attr(attrs, "data-vars") or "{}"), ensure_ascii=False, allow_nan=False)
        style = _box(_attr(attrs, "style") or "")
        hid = _attr(attrs, "id")
        if proj is not None:
            _install(name, proj)
        return (f'<div{f" id={chr(34)}{hid}{chr(34)}" if hid and re.fullmatch(r"[A-Za-z][\w-]{0,60}", hid) else ""} '
                f'data-composition-id="{name}" data-composition-src="compositions/components/{name}.html" '
                f'data-start="{round(t0, 3)}" data-duration="{dur}" data-track-index="2" '
                f"data-variable-values='{_html.escape(vals, quote=True)}' "
                f'style="position:absolute;{style}"></div>')
    return TAG.sub(one, html)


def prompt() -> str:
    """Phần hướng dẫn AI dùng bộ thành phần (chèn vào RULES của hyper.author / revise)."""
    have = available()
    if not have:
        return ""
    rows = []
    for g, gname in GROUPS.items():
        items = [(k, d) for k, (gg, d) in have.items() if gg == g]
        if not items:
            continue
        rows.append(f"[{gname}]")
        for k, d in items:
            vs = ", ".join(f'{v["id"]}' + (f' ({"/".join(o["value"] for o in v.get("options") or [])})' if v.get("type") == "enum" else
                                           f' ({v.get("type")})') for v in schema(k) if v.get("role", "content") in ("content", "style") and v.get("id") != "accent")
            rows.append(f"- {k}: {d}" + (f" — biến: {vs}" if vs else ""))
    return """BỘ THÀNH PHẦN DỰNG SẴN (ưu tiên dùng: đã đẹp, đã chạy đúng; bạn chỉ chọn + điền chữ / số, không phải tự viết chuyển động)
Đặt trong SCENE 1 thẻ div rỗng:
  <div data-kit="TÊN" data-at="0.4" data-for="2.5" data-vars='{"text": "Chữ tiếng Việt"}' style="left:90px;top:380px;width:900px;height:420px"></div>
- data-at: giây tính từ đầu cảnh, hoặc "@cụm từ" = đúng lúc giọng đọc tới cụm từ đó. data-for: số giây (bỏ trống = tới hết cảnh).
- style: left / top / width / height (px, trong vùng an toàn); thành phần tự co chữ theo khung. Màu nhấn / phông đã theo kênh.
  Mặc định thành phần vẽ cho nền tối #14171c, chữ trắng. Cảnh của bạn nền KHÁC thì thêm vào style 2 biến màu đúng với cảnh:
  --bg:<màu nền cảnh>;--fg:<màu chữ chính> (vd nền kem: --bg:#f6f1e6;--fg:#1b1b1d) — không thì chữ trắng chìm trên nền sáng.
- data-vars: JSON chỉ với các biến liệt kê; chữ ngắn (≤ 6 từ cho tiêu đề). Không viết JS / CSS cho thành phần, không trỏ id vào bên trong nó.
- Mỗi cảnh 0–2 thành phần, phối với hình SVG / CSS của bạn; không lặp 1 thành phần ở mọi cảnh.
""" + "\n".join(rows)
