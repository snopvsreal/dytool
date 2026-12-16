"""Video theo mô tả — HyperFrames (github.com/heygen-com/hyperframes, Apache-2.0: viết HTML -> MP4 chạy trên máy).

Người dùng 2026-12-15: "hyperframes này hay, tôi muốn nó thành 1 phần của create" + "không bỏ chức năng bằng python" ->
dạng "hyper" đứng CẠNH các dạng toán (formats.py, algebra/), không thay gì của chúng.

Đường đi: mô tả -> `write_script` (AI soạn lời từng cảnh, người dùng sửa ở /made/p/<mã>) -> giọng OmniVoice -> `author` (AI viết
HTML + chuyển động) -> `check` (HyperFrames tự soi) -> AI sửa -> `render`. Sửa sau: `revise` (nói bằng lời) -> dựng lại.

- AI chỉ viết 4 phần (nền, từng cảnh, CSS, JS); khung trang, font, giọng, phụ đề, mốc giờ do `assemble` ghép. Mốc giờ nằm ở
  biến S / hàm at() nên đổi lời đọc = ghép lại với mốc mới, không phải gọi AI viết lại hình.
- HyperFrames cài riêng ở tools/hyperframes bằng npm (ghim bản, --ignore-scripts), dùng Edge có sẵn + FFmpeg của dytool, tắt
  gửi số liệu. Trang do AI viết: bỏ mọi địa chỉ mạng (`_clean`), chỉ giữ GSAP — bản HyperFrames đóng gói sẵn.
"""
from __future__ import annotations

import html as _html
import json
import unicodedata
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
VERSION = "0.10.44"
DIR = ROOT / "tools" / "hyperframes"
CLI = DIR / "node_modules" / "hyperframes" / "dist" / "cli.js"
CACHE = DIR / "cache"                                          # HYPERFRAMES_CACHE_DIR: trình duyệt dựng hình riêng nằm trong thư mục dytool
SKILL = CLI.parent / "skills" / "hyperframes"
PLAYER = CLI.parent / "hyperframes-player.global.js"          # trình phát nhúng: xem bản HTML có giọng ngay, không cần MP4
RUNTIME = CLI.parent / "hyperframe.runtime.iife.js"
GSAP_FILE = CLI.parent / "vendor" / "npm" / "gsap@3.14.2" / "dist" / "gsap.min.js"
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
GSAP = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"      # HyperFrames thay bằng bản đóng gói sẵn lúc dựng
WEIGHTS = {"Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700, "ExtraBold": 800}
LEAD, GAP, TAIL = 0.35, 0.3, 1.2             # giây: trước câu đầu, giữa 2 cảnh, sau câu cuối
SYL = 4.3                                    # âm tiết / giây (tính cả chỗ nghỉ) — ước lượng độ dài kịch bản

# cách kể: hình là một phần của nội dung, người xem có lý do ở lại tới cuối
WAYS = {
    "": ("AI tự chọn", "Chọn cách kể hợp chủ đề nhất trong các cách: đoán qua manh mối, tìm lỗi sai, chọn A hay B, giải thích bằng hình, kể chuyện."),
    "clue": ("Đoán qua manh mối", "Đặt câu hỏi ngay câu đầu, mở 3–4 manh mối từ khó tới dễ, mời người xem đoán, rồi mới lộ đáp án và giải thích ngắn."),
    "wrong": ("Tìm lỗi sai", "Nêu một điều nhiều người tin hoặc một cảnh có chỗ sai, mời người xem tìm, rồi chỉ đúng chỗ sai và sửa lại."),
    "ab": ("Chọn A hay B", "Đưa một tình huống với 2 lựa chọn A và B, mời người xem chọn, rồi cho thấy kết quả của từng lựa chọn."),
    "explain": ("Giải thích bằng hình", "Bắt đầu từ một tình huống quen thuộc và một câu hỏi, dựng dần một sơ đồ duy nhất, mỗi câu thêm một phần, cuối cùng trả lời câu hỏi."),
    "story": ("Kể chuyện", "Kể một câu chuyện có nhân vật, có biến cố, có kết thúc; mỗi cảnh là một hành động nhìn thấy được."),
}
# phong cách hình = bộ mẫu FRAME.md có sẵn của HyperFrames (chữ đổi sang Be Vietnam Pro vì font gốc thiếu dấu tiếng Việt)
LOOKS = {
    "": "AI tự chọn",
    "bold-poster": "Áp phích",
    "daisy-days": "Vui tươi",
    "blockframe": "Khối màu",
    "editorial-forest": "Tạp chí",
    "cobalt-grid": "Công nghệ",
    "creative-mode": "Sáng tạo",
}
LENGTHS = {30: "30 giây", 45: "45 giây", 60: "1 phút", 90: "1 phút rưỡi"}


class HyperError(RuntimeError):
    pass


# ---------------------------------------------------------------- cài đặt

_job: dict = {}
_lock = threading.Lock()


def installed() -> bool:
    return CLI.is_file()


def status() -> dict:
    return {"installed": installed(), "job": dict(_job) or None, "version": VERSION}


def install() -> None:
    """npm install bản ghim vào tools/hyperframes (~120 MB), chạy nền; tiến độ ở status()["job"]."""
    with _lock:
        if _job.get("state") == "installing":
            return
        _job.clear()
        _job.update(state="installing", msg="Đang tải HyperFrames…", at=time.time())

    def run():
        try:
            from .. import ai
            npm = ai._npm()
            DIR.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            env["PATH"] = str(Path(npm).parent) + os.pathsep + env.get("PATH", "")
            p = subprocess.run([npm, "install", f"hyperframes@{VERSION}", "--prefix", str(DIR), "--ignore-scripts", "--no-fund",
                                "--no-audit"], cwd=str(DIR), capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=env, timeout=1200)
            if p.returncode != 0 or not installed():
                tail = (p.stderr or p.stdout or "").strip().splitlines()[-3:]
                raise HyperError("npm báo lỗi: " + " | ".join(tail)[:300])
            _job.update(state="done", msg="Đã cài xong", at=time.time())
            ensure_shell()
        except Exception as e:      # noqa: BLE001
            _job.update(state="error", msg=str(e)[:300], at=time.time())
    threading.Thread(target=run, daemon=True, name="hyperframes-install").start()


# ---------------------------------------------------------------- gọi CLI

def _node() -> str:
    from .. import ai
    p = ai.NODE_DIR / "node.exe"
    n = str(p) if p.is_file() else shutil.which("node")
    if not n:
        raise HyperError("Chưa có Node.js — bấm Cài lại HyperFrames")
    return n


def _shell_ok(exe: Path) -> bool:
    """Bản chép / tải dở (thiếu DLL…) thì không chạy được --version -> coi như chưa có."""
    try:
        r = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30)
        return r.returncode == 0 and "Chrome" in (r.stdout or "")
    except (OSError, subprocess.SubprocessError):
        return False


_shell_cache: dict = {}


def shell() -> str | None:
    """chrome-headless-shell của HyperFrames (tải về CACHE). Khởi động ~1 s / lần — Edge mất ~50 s mỗi lần mở các luồng chụp
    (đo 2026-12-16: xuất video 16 s 88 s -> 38 s). Đã kiểm tra chạy được (nhớ theo đường dẫn + giờ sửa)."""
    hit = [p for p in CACHE.glob("chrome/chrome-headless-shell/win64-*/chrome-headless-shell-win64/chrome-headless-shell.exe")]
    hit.sort(key=lambda p: [int(x) for x in re.findall(r"\d+", p.parent.parent.name)], reverse=True)
    for p in hit:
        k = (str(p), p.stat().st_mtime)
        if k not in _shell_cache:
            _shell_cache[k] = _shell_ok(p)
        if _shell_cache[k]:
            return str(p)
    return None


_shell_job: dict = {}


def ensure_shell() -> None:
    """Tải trình duyệt dựng hình 1 lần ở nền (~110 MB tải, ~290 MB giải nén). Máy đã có bản trong ~/.cache/hyperframes
    (dùng CLI trước đây) thì chép vào. Lỗi -> vẫn dựng bằng Edge; thử lại sau 30 phút. App chính + Beta dùng chung tools/:
    chép vào thư mục tạm riêng từng tiến trình, chỉ đổi tên khi đích chưa có (không xoá bản đang được dùng)."""
    if not installed() or shell():
        return
    with _lock:
        if _shell_job.get("state") == "running" or (_shell_job.get("state") == "error" and time.time() - _shell_job["at"] < 1800):
            return
        _shell_job.clear()
        _shell_job.update(state="running", at=time.time())

    def copy_home() -> None:
        home = sorted((Path.home() / ".cache" / "hyperframes" / "chrome" / "chrome-headless-shell").glob("win64-*"))
        if not home or not _shell_ok(home[-1] / "chrome-headless-shell-win64" / "chrome-headless-shell.exe"):
            return
        dst = CACHE / "chrome" / "chrome-headless-shell" / home[-1].name
        if dst.exists():
            return
        tmp = dst.with_name(f"{dst.name}.part{os.getpid()}")
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            shutil.copytree(home[-1], tmp)
            tmp.rename(dst)
        except OSError:
            pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def run():
        try:
            copy_home()
            if not shell():
                env = _env(pick=False)
                args = [_node(), str(CLI), "browser", "ensure"]
                r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", env=env, cwd=str(DIR), timeout=1800)
                if r.returncode != 0 or not shell():            # tải dở / hỏng: tải lại từ đầu
                    r = subprocess.run(args + ["--force"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                       encoding="utf-8", errors="replace", env=env, cwd=str(DIR), timeout=1800)
                if not shell():
                    raise HyperError(" | ".join((r.stderr or r.stdout or "").strip().splitlines()[-2:])[:200] or "tải không xong")
            _shell_job.update(state="done", at=time.time())
        except Exception as e:      # noqa: BLE001
            _shell_job.update(state="error", msg=str(e)[:200], at=time.time())
    threading.Thread(target=run, daemon=True, name="hyperframes-shell").start()


def _free_ram_gb() -> float:
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("avail", ctypes.c_ulonglong)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(5)]
        m = MS()
        m.len = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.avail / 2 ** 30
    except Exception:       # noqa: BLE001
        pass
    return 8.0


def workers() -> int:
    """Số luồng chụp khung: đo trên i3-10100F (8 luồng) video 47 s: 2 -> 98 s, 4 -> 69 s, 6 -> 62 s. Chừa 2 luồng CPU cho app,
    mỗi luồng ~0,5 GB RAM (Chrome + khung đệm) trên phần RAM còn trống, chừa 1,5 GB."""
    by_ram = int((_free_ram_gb() - 1.5) / 0.5)
    return max(1, min(6, (os.cpu_count() or 4) - 2, by_ram))


def browser() -> str | None:
    """Trình duyệt dự phòng khi chưa có shell(): Edge có sẵn trên Windows, không có thì Chromium của Playwright / nhân no1tdBrowser."""
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        p = Path(os.environ.get(base, "") or "x") / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if p.is_file():
            return str(p)
    for pat in ("chromium-*/chrome-win*/chrome.exe",):
        hit = sorted((Path(os.environ.get("LOCALAPPDATA", "x")) / "ms-playwright").glob(pat))
        if hit:
            return str(hit[-1])
    try:
        from .. import browsers
        hit = sorted(browsers.SDK_DIR.glob("ShardX-*/chrome.exe"))
        if hit:
            return str(hit[-1])
    except Exception:       # noqa: BLE001
        pass
    return None                                             # không có: để HyperFrames tự tìm / tự tải trình duyệt của nó


def _env(pick: bool = True) -> dict:
    cfg = DIR / "config"
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    node = str(Path(_node()).parent)
    env.update(PATH=node + os.pathsep + env.get("PATH", ""), HYPERFRAMES_NO_TELEMETRY="1", DO_NOT_TRACK="1",
               HYPERFRAMES_CONFIG_DIR=str(cfg), HYPERFRAMES_FONT_CACHE_DIR=str(cfg / "fonts"),
               HYPERFRAMES_CACHE_DIR=str(CACHE), HYPERFRAMES_SKIP_SKILLS="1", NO_COLOR="1")
    env.pop("HYPERFRAMES_BROWSER_PATH", None)
    if pick:
        exe = shell()
        if not exe:
            ensure_shell()
            exe = browser()
        if exe:
            env["HYPERFRAMES_BROWSER_PATH"] = exe
    for key, name in (("HYPERFRAMES_FFMPEG_PATH", "ffmpeg"), ("HYPERFRAMES_FFPROBE_PATH", "ffprobe")):
        f = shutil.which(name)
        if f:
            env[key] = f
    return env


def _cli(args: list, timeout: float, on_line=None) -> tuple[int, str, str]:
    """Chạy hyperframes <args>; on_line(dòng) cho từng dòng. stderr gộp vào stdout trừ khi cần JSON (on_line None)."""
    if not installed():
        raise HyperError("Chưa cài HyperFrames")
    p = subprocess.Popen([_node(), str(CLI), *map(str, args)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT if on_line else subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", env=_env(), cwd=str(DIR))
    killer = threading.Timer(timeout, lambda: subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True))
    killer.daemon = True
    killer.start()
    try:
        if not on_line:
            out, err = p.communicate()
            return p.returncode, out, err
        buf = []
        for ln in p.stdout:
            buf.append(ln.rstrip())
            del buf[:-60]
            on_line(ln.strip())
        p.wait()
        return p.returncode, "\n".join(buf), ""
    except BaseException:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        raise
    finally:
        killer.cancel()


def check(proj: Path) -> list[dict]:
    """Soi lỗi bản dựng -> [{level: error|warning, msg, at, what}], nặng trước."""
    rc, out, err = _cli(["check", proj, "--json", "--no-cache", "--safe-zone", "tiktok"], 240)
    i = out.find("{")
    try:
        d = json.loads(out[i:])
    except ValueError:
        raise HyperError("HyperFrames không soi được bản dựng: " + " | ".join((err or out).strip().splitlines()[-2:])[:240]) from None
    rows = []
    for part in ("lint", "runtime", "layout", "motion", "contrast", "craft"):
        for f in ((d.get(part) or {}).get("findings") or []):
            if f.get("severity") not in ("error", "warning") or _own(f) or (part == "lint" and f["severity"] != "error"):
                continue
            rows.append({"level": f["severity"], "code": f.get("code") or "", "at": f.get("time"),
                         "what": f.get("selector") or "", "msg": (f.get("message") or "")[:260], "fix": (f.get("fixHint") or "")[:200]})
    rows.sort(key=lambda r: r["level"] != "error")
    return rows


def _own(f: dict) -> bool:
    """Phần khung do dytool ghép (phụ đề, chữ chìm) — không bắt AI sửa. (Cảnh báo của lint chỉ là khuyên chia nhiều file -> bỏ.)"""
    return bool(re.search(r"dy-(sub|wm)", json.dumps([f.get("selector"), f.get("containerSelector")])))


def snapshots(proj: Path, times: list[float], out: Path) -> list[Path]:
    shutil.rmtree(out, ignore_errors=True)
    rc, so, se = _cli(["snapshot", proj, "--at", ",".join(f"{t:.2f}" for t in times), "--no-end", "-o", out], 240)
    pics = sorted((p for p in out.glob("*.png") if "sheet" not in p.name), key=lambda p: p.name)
    if rc != 0 or not pics:
        raise HyperError("Không chụp được khung hình: " + " | ".join((se or so).strip().splitlines()[-2:])[:240])
    return pics


STAGE_VI = (("checking effects", "soát hiệu ứng"), ("processing audio", "xử lý tiếng"), ("encod", "ghép video"),
            ("assembl", "ghép video"), ("captur", "chụp khung hình"), ("compil", "chuẩn bị"), ("measuring", "chuẩn bị"),
            ("browser", "chuẩn bị"))


def render(proj: Path, out: Path, fps: int = 30, draft: bool = False, on_progress=None) -> None:
    """on_progress(chữ): "25% · soát hiệu ứng 120/820 khung". HyperFrames chỉ in số % máy đọc ở vài chặng — đoạn soát hiệu ứng
    (có khi vài phút) chỉ có dòng chữ cho người đọc, nên đọc cả dòng đó."""
    st = {"pct": 0, "what": ""}

    def line(ln: str) -> None:
        if not on_progress:
            return
        if ln.startswith("@hf-progress"):
            try:
                st["pct"] = int(json.loads(ln.split(" ", 1)[1]).get("pct") or 0)
            except ValueError:
                return
        else:
            m = re.search(r"(\d+)%\s+(.+)$", ln)
            if not m:
                return
            low = m.group(2).lower()
            vi = next((v for k, v in STAGE_VI if k in low), "")
            n = re.search(r"(\d+) of (\d+)", low)
            st.update(pct=int(m.group(1)), what=(vi + (f" {n.group(1)}/{n.group(2)} khung" if n else "")) if vi else "")
        on_progress(f"{st['pct']}%" + (f" · {st['what']}" if st["what"] else ""))
    args = ["render", proj, "-o", out, "--fps", fps, "--workers", workers()]
    args += ["--quality", "draft"] if draft else ["--quality", "looks"]
    rc, log, _ = _cli(args, 3600, line)
    if rc != 0 or not Path(out).is_file():
        tail = [x for x in log.splitlines() if x.strip() and not x.startswith("@hf") and "█" not in x][-3:]
        raise HyperError("Dựng video lỗi: " + " | ".join(tail)[:300])


# ---------------------------------------------------------------- kịch bản (AI soạn, người dùng sửa)

def _json_block(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def clean_script(d: dict) -> dict:
    """Chuẩn hoá kịch bản (từ AI hoặc từ form): bỏ cảnh trống, cắt độ dài. Mã cảnh giữ cố định; cảnh mới nhận mã chưa từng dùng
    ("last" = số lớn nhất đã cấp): xoá rồi thêm cảnh không lấy nhầm hình của cảnh cũ."""
    txt = lambda v, n: " ".join(str(v or "").split())[:n]        # noqa: E731
    scenes = [{"id": str(x.get("id") or ""), "say": txt(x.get("say"), 400), "show": txt(x.get("show"), 600)} for x in (d.get("scenes") or []) if isinstance(x, dict)]
    if isinstance(d.get("product"), dict):                   # mẫu quần áo (product.py): loại cảnh + chi tiết thứ mấy
        for x, y in zip(scenes, [x for x in (d.get("scenes") or []) if isinstance(x, dict)]):
            if y.get("kind") in ("hook", "detail", "mix", "colors", "sizes", "price", "cta"):
                x["kind"] = y["kind"]
            if isinstance(y.get("pt"), int) and 0 <= y["pt"] < 8:
                x["pt"] = y["pt"]
    scenes = [x for x in scenes if x["say"]][:MAX_SCENES]
    last = max([int(d.get("last") or 0)] + [int(x["id"][1:]) for x in scenes if re.fullmatch(r"s\d{1,4}", x["id"])])
    seen: set = set()
    for x in scenes:
        if not re.fullmatch(r"s\d{1,4}", x["id"]) or x["id"] in seen:
            last += 1
            x["id"] = f"s{last}"
        seen.add(x["id"])
    facts = [{"claim": txt(f.get("claim"), 240), "source": txt(f.get("source"), 400), "sure": bool(f.get("sure", True))}
             for f in (d.get("facts") or []) if isinstance(f, dict) and f.get("claim")][:12]
    out = {"title": txt(d.get("title"), 120), "way": d.get("way") if d.get("way") in WAYS else "",
           "scenes": scenes, "last": last, "facts": facts, "caption": txt(d.get("caption"), 600)}
    if isinstance(d.get("data"), dict):                      # mẫu số liệu (datavid.py): hình do Python vẽ
        from . import datavid
        out["data"] = datavid.clean(d["data"])
    if isinstance(d.get("product"), dict):
        from . import product
        out["product"] = product.clean(d["product"])
    return out


def syllables(text: str) -> int:
    from ..vi_numbers import spoken
    return len(re.findall(r"\w+", spoken(text)))


def seconds(sc: dict) -> int:
    """Ước lượng độ dài video từ lời đọc."""
    return round(LEAD + TAIL + sum(syllables(x["say"]) / SYL + GAP for x in sc["scenes"]))


def write_script(topic: str, secs: int = 45, way: str = "", extra: str = "", provider: str | None = None) -> dict:
    from .. import ai
    words = int(secs * SYL * 0.93)
    prompt = f"""Bạn là biên kịch video ngắn dọc (TikTok / Reels) cho người Việt. Viết kịch bản video theo yêu cầu dưới đây.

YÊU CẦU: {topic}
{('GHI CHÚ THÊM: ' + extra) if extra else ''}
CÁCH KỂ: {WAYS.get(way, WAYS[''])[1]}
ĐỘ DÀI: khoảng {secs} giây, tổng lời đọc khoảng {words} tiếng (âm tiết), chia {max(4, secs // 7)}–{max(6, secs // 5)} cảnh.

LỜI ĐỌC ("say"): câu nói tự nhiên của người Việt, ngắn, đọc thành tiếng nghe thuận; mỗi cảnh 1–2 câu, không quá 30 tiếng. Câu đầu
tiên phải khiến người ta dừng lướt ngay (một câu hỏi, một điều lạ, một thử thách) — không chào hỏi, không "trong video này".
Không dùng ký hiệu, emoji, ngoặc. Số viết bằng chữ số. Tên nước ngoài viết theo cách người Việt đọc được.
HÌNH ("show"): tả đúng cái người xem NHÌN THẤY và nó CHUYỂN ĐỘNG thế nào trong cảnh đó, để người dựng vẽ bằng hình khối, đường nét,
chữ lớn, biểu đồ, sơ đồ (không có ảnh chụp, không có video quay). Hình phải mang thông tin, không chỉ chép lại lời đọc.
Giữ một hình chính lớn dần hoặc biến đổi qua các cảnh thay vì mỗi cảnh một thứ rời rạc.
SỰ THẬT ("facts"): liệt kê mọi dữ kiện có thể kiểm tra (con số, tên, mốc thời gian, nhân quả) đã dùng, kèm nơi người dùng có thể đối
chiếu; không chắc thì "sure": false. Không bịa số liệu, không bịa nguồn.
CAPTION: 1–2 câu để đăng kèm + 3–5 hashtag.

Trả về DUY NHẤT một JSON:
{{"title": "tên ngắn của video", "way": "clue|wrong|ab|explain|story", "scenes": [{{"say": "…", "show": "…"}}],
 "facts": [{{"claim": "…", "source": "…", "sure": true}}], "caption": "…"}}"""
    sc = clean_script(_json_block(ai.ask(prompt, provider, timeout=420)))
    if len(sc["scenes"]) < 2:
        raise HyperError("AI trả kịch bản không đúng dạng — bấm Soạn lại")
    return sc


# ---------------------------------------------------------------- mốc giờ

def word_times(say: str, start: float, dur: float) -> list[list]:
    """Ước lượng lúc đọc tới từng chữ: chia theo số tiếng, dấu câu nghỉ thêm."""
    toks = say.split()
    w = []
    for t in toks:
        n = max(1, syllables(t))
        w.append(n + (1.6 if re.search(r"[.!?…:]$", t) else 0.9 if re.search(r"[,;]$", t) else 0))
    if w:
        w[-1] = max(1, syllables(toks[-1]))
    k, t0, out = dur / (sum(w) or 1), start, []
    for t, x in zip(toks, w):
        out.append([t, round(t0, 2)])
        t0 += x * k
    return out


def plan_times(sc: dict, durs: list[float]) -> dict:
    """{"scenes": [{id, at, end, say_at, dur, words}], "total"} — cảnh nối liền nhau, hết câu thì sang cảnh."""
    t, rows = 0.0, []
    for i, (x, d) in enumerate(zip(sc["scenes"], durs)):
        say_at = t + (LEAD if i == 0 else 0.12)
        end = say_at + d + (TAIL if i == len(durs) - 1 else GAP)
        rows.append({"id": x["id"], "at": round(t, 2), "end": round(end, 2), "say_at": round(say_at, 2), "dur": round(d, 2),
                     "words": word_times(x["say"], say_at, d)})
        t = round(end, 2)
    return {"scenes": rows, "total": round(t, 2)}


def subtitles(tm: dict) -> list[dict]:
    """Phụ đề ngắn 1 dòng theo mốc chữ; chỗ ngắt do dub.split_cues chọn (không cắt đôi từ ghép, ngắt ở dấu câu)."""
    from ..dub import split_cues
    out = []
    for s in tm["scenes"]:
        ws, stop = s["words"], s["say_at"] + s["dur"] + 0.15
        if not ws:
            continue
        times = [(t, (ws[i + 1][1] if i + 1 < len(ws) else stop)) for i, (_w, t) in enumerate(ws)]
        for idx in split_cues([w for w, _ in ws], times, max_chars=30, target=24):
            out.append({"t0": times[idx[0]][0], "t1": round(times[idx[-1]][1], 2),
                        "text": " ".join(ws[k][0] for k in idx).rstrip(".,;:")})
    return [x for x in out if x["t1"] > x["t0"] and x["text"]]


# ---------------------------------------------------------------- ghép trang

PARTS = ("BACKGROUND", "CSS", "JS")


def parse_parts(text: str, ids: list[str]) -> dict:
    """Câu trả lời của AI ("=== CSS", "=== SCENE s1"…) -> {"BACKGROUND", "CSS", "JS", "scenes": {id: html}}."""
    out: dict = {"BACKGROUND": "", "CSS": "", "JS": "", "scenes": {}}
    for m in re.finditer(r"^===\s*(BACKGROUND|CSS|JS|SCENE\s+(s\d+))\s*=*\s*$\n(.*?)(?=^===\s*(?:BACKGROUND|CSS|JS|SCENE|END)\b|\Z)", text, re.S | re.M):
        body = re.sub(r"^\s*```\w*\s*\n|\n\s*```\s*$", "", m.group(3).strip("\n")).strip()
        if m.group(2):
            out["scenes"][m.group(2)] = body
        else:
            out[m.group(1)] = body
    missing = [i for i in ids if not out["scenes"].get(i)]
    if missing or not out["JS"]:
        raise HyperError("AI trả thiếu phần " + ", ".join(missing or ["JS"]))
    return _clean(out)


def _clean(parts: dict) -> dict:
    """Trang AI viết không được gọi mạng / mở thứ ngoài: bỏ thẻ script, iframe, link, địa chỉ http, fetch…"""
    def mark(s: str) -> str:
        s = re.sub(r"<\s*(script|iframe|object|embed|link|meta|base|form)\b[^>]*>(.*?<\s*/\s*\1\s*>)?", "", s, flags=re.S | re.I)
        s = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*')", "", s, flags=re.I)
        s = re.sub(r"(xmlns(?::\w+)?\s*=\s*\"[^\"]*\")|(https?:)?//[\w.-]+\.[a-z]{2,}[^\s\"')]*", lambda m: m.group(1) or "", s, flags=re.I)
        return s
    css = re.sub(r"@import[^;]*;", "", re.sub(r"</?style[^>]*>", "", parts["CSS"]))
    css = re.sub(r"url\(\s*['\"]?(?!data:image|#)[^)]*\)", "none", css)
    js = re.sub(r"</?script[^>]*>", "", parts["JS"])
    bad = re.search(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|importScripts|sendBeacon|localStorage|indexedDB|eval)\b|\bimport\s*\(|new\s+Function", js)
    if bad:
        raise HyperError(f"AI viết mã không cho phép ({bad.group(0)})")
    return {"BACKGROUND": mark(parts["BACKGROUND"]), "CSS": css, "JS": js.replace("</script", "<\\/script"),
            "scenes": {k: mark(v) for k, v in parts["scenes"].items()}}


def assemble(proj: Path, parts: dict, tm: dict, opts: dict | None = None) -> None:
    """Ghi trang HyperFrames hoàn chỉnh vào proj/index.html (font, giọng, phụ đề, mốc giờ do dytool đặt)."""
    o = opts or {}
    fd = proj / "assets" / "fonts"
    fd.mkdir(parents=True, exist_ok=True)
    face = []
    for name, w in WEIGHTS.items():
        f = FONTS / f"BeVietnamPro-{name}.ttf"
        if f.is_file():
            if not (fd / f.name).exists():
                shutil.copyfile(f, fd / f.name)
            face.append(f'@font-face{{font-family:"Be Vietnam Pro";src:url("assets/fonts/{f.name}");font-weight:{w}}}')
    gsap = GSAP                                           # GSAP nằm trong bản dựng: trình phát, soi lỗi, chụp, xuất MP4 dùng cùng 1 file
    if GSAP_FILE.is_file():
        if not (proj / "assets" / "gsap.min.js").is_file():
            shutil.copyfile(GSAP_FILE, proj / "assets" / "gsap.min.js")
        gsap = "assets/gsap.min.js"
    esc = lambda s: _html.escape(str(s), quote=True)        # noqa: E731
    acc = o.get("accent") if re.fullmatch(r"#[0-9A-Fa-f]{6}", str(o.get("accent") or "")) else "#FFD54A"   # bộ nhận diện (brands.py)
    from . import kit
    kit_warn = o.get("kit_warn") if isinstance(o.get("kit_warn"), list) else []

    def say_at(s: dict, phrase: str) -> float:              # như hàm at() trong trang: giây giọng đọc tới cụm từ
        norm = lambda x: re.sub(r"[^\w ]", " ", unicodedata.normalize("NFC", x.lower())).split()      # noqa: E731
        w = [(n, t) for x, t in s.get("words") or [] for n in norm(x)]
        q = norm(phrase)
        for i in range(len(w) - len(q) + 1 if q else 0):
            if all(w[i + k][0] == q[k] for k in range(len(q))):
                return w[i][1]
        return s["say_at"]
    secs = "\n".join(f'<section id="{s["id"]}" class="scene clip" data-start="{s["at"]}" data-duration="{round(s["end"] - s["at"], 2)}" '
                     f'data-track-index="1">\n{kit.expand(parts["scenes"].get(s["id"], ""), s, lambda p, s=s: say_at(s, p), proj, kit_warn)}\n</section>'
                     for s in tm["scenes"])
    subs = "" if o.get("subs") is False else "\n".join(
        f'<div id="dy-sub-{i}" class="dy-sub clip" data-start="{x["t0"]}" data-duration="{round(x["t1"] - x["t0"], 2)}" data-track-index="3">'
        f'<span>{esc(x["text"])}</span></div>' for i, x in enumerate(subtitles(tm)))
    wm = f'<div class="dy-wm">{esc(o["watermark"])}</div>' if o.get("watermark") else ""
    S = {s["id"]: {k: s[k] for k in ("at", "end", "say_at", "dur", "words")} for s in tm["scenes"]}
    audio = f'<audio id="voice" data-start="0" data-duration="{tm["total"]}" data-track-index="5" data-volume="1" src="assets/voice.wav"></audio>' \
        if (proj / "assets" / "voice.wav").is_file() else ""
    page = f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><title>{esc(o.get("title") or "dytool")}</title>
<style>
{"".join(face)}
html,body{{margin:0}}
#root{{--dy-accent:{acc};--font-display:"Be Vietnam Pro";--font-body:"Be Vietnam Pro";--brand:var(--dy-accent);--accent:var(--dy-accent);--bg:#14171c;--fg:#fff;position:relative;width:1080px;height:1920px;overflow:hidden;font-family:"Be Vietnam Pro";background:#14171c;color:#fff}}
#root *{{box-sizing:border-box}}
#bg,.scene{{position:absolute;inset:0}} #bg{{z-index:0}} .scene{{z-index:2}}
.dy-sub{{position:absolute;z-index:40;left:80px;width:920px;top:1330px;text-align:center}}
.dy-sub span{{display:inline-block;padding:10px 26px 14px;background:rgba(12,14,18,.82);color:#fff;font-weight:700;font-size:50px;line-height:1.25}}
.dy-wm{{position:absolute;z-index:41;left:0;right:0;top:226px;text-align:center;font-weight:600;font-size:30px;opacity:.6}}
{parts["CSS"]}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{tm["total"]}" data-width="1080" data-height="1920">
<div id="bg">{parts["BACKGROUND"]}</div>
{secs}
{subs}{wm}{audio}
</div>
<script src="{gsap}"></script>
<script>
const S = {json.dumps(S, ensure_ascii=False)}, TOTAL = {tm["total"]};
const norm = (x) => x.toLowerCase().normalize("NFC").replace(/[^\\p{{L}}\\p{{N}} ]/gu, " ").split(/ +/).filter(Boolean);
// giây mà giọng đọc tới cụm từ `phrase` trong cảnh `id`; không tìm thấy = lúc bắt đầu đọc cảnh đó
function at(id, phrase) {{
  const s = S[id]; if (!s) return 0;
  const w = s.words.flatMap(([x, t]) => norm(x).map((n) => [n, t])), q = norm(phrase || "");
  for (let i = 0; q.length && i + q.length <= w.length; i++) if (q.every((x, k) => w[i + k][0] === x)) return w[i][1];
  return s.say_at;
}}
const tl = gsap.timeline({{ paused: true }});
(() => {{
{parts["JS"]}
}})();
tl.set({{}}, {{}}, TOTAL);
window.__timelines = window.__timelines || {{}};
window.__timelines["main"] = tl;
</script></body></html>"""
    (proj / "index.html").write_text(page, "utf-8")


# ---------------------------------------------------------------- AI dựng hình

RULES = """KHUNG DỰNG (bắt buộc)
- Màu nhấn của kênh là biến CSS var(--dy-accent): dùng nó (không viết mã màu) cho 1–2 thứ quan trọng nhất mỗi cảnh (chữ khoá,
  mũi tên chính, đáp án) để đổi màu kênh không phải vẽ lại.
- Khung 1080×1920. dytool đã có sẵn: #root, #bg (nền suốt video), mỗi cảnh 1 thẻ <section id="s1" class="scene"> phủ kín khung (tự hiện /
  tự ẩn đúng giờ), giọng đọc, phụ đề ở y 1320–1440. Bạn KHÔNG viết các thứ đó, không viết <html>, <script>, <style>, <audio>.
- Mọi chữ và hình quan trọng nằm trong x 90–890, y 290–1230 (ngoài vùng đó bị nút TikTok hoặc phụ đề che). Nền, hoạ tiết được tràn ra.
- Chữ: font "Be Vietnam Pro" (400 500 600 700 800), tối thiểu 34px, chữ chính 72–140px. Tiếng Việt có dấu: line-height ≥ 1.15.
  Mỗi lúc trên màn hình không quá ~12 chữ. Không chép nguyên câu đang đọc (đã có phụ đề).
- Không ảnh, không video, không địa chỉ mạng, không emoji: vẽ bằng SVG / CSS / chữ.
- JS: có sẵn `tl` (gsap.timeline đã paused), `S.s1.at`, `S.s1.end`, `S.s1.say_at`, `S.s1.dur`, `TOTAL`, và hàm `at("s1", "cụm từ")` = giây mà
  giọng đọc tới cụm từ đó. LUÔN đặt mốc bằng các biến này (giây tuyệt đối của cả video), không viết số giây cứng.
- Chỉ dùng tl.to / tl.fromTo / tl.set với chọn phần tử trong trang, id không trùng giữa các cảnh (đặt #s1-tieude…). Dùng fromTo cho phần tử
  hiện ra. Không setTimeout, Date, Math.random, requestAnimationFrame, repeat: -1, không play(). Không animate display / visibility.
- Không đặt CSS transform trên phần tử mà GSAP biến đổi (đặt trong fromTo). Xoay / phóng SVG: dùng svgOrigin.
- Không đụng opacity của chính thẻ .scene; animate phần tử con. Mỗi cảnh phải có hình ngay từ giây đầu, không để khung trống.
- Mỗi cảnh luôn có ít nhất 1 thứ còn chuyển động nhẹ tới hết cảnh (không đứng hình quá 2 giây)."""

TASTE = """CHẤT LƯỢNG
- Hình phải giải thích được nội dung: vẽ đúng vật / sơ đồ đang nói tới bằng SVG có chi tiết, bố cục lớn, chiếm phần lớn vùng an toàn.
- Một bảng màu tối đa 4 màu, tương phản rõ, hợp chủ đề. Giữ nhất quán suốt video: cùng kiểu nét, cùng kiểu chữ, cùng nhịp.
- Hiện từng phần đúng lúc giọng nhắc tới (at()). Chuyển cảnh liền mạch: vật chính của cảnh trước tiếp tục ở cảnh sau nếu được.
- Chữ mới đặt ở chỗ chữ cũ: chữ cũ phải tắt HẲN rồi chữ mới mới hiện (không để 2 dòng chữ mờ chồng lên nhau lúc chuyển cảnh).
- Tránh: 3 thẻ bo góc xếp hàng, biểu tượng trong vòng tròn, gradient tím, gạch đầu dòng, mọi thứ mờ dần như nhau, chữ nhỏ li ti."""

OUT = """TRẢ VỀ đúng các phần sau, không lời giải thích, không ```:
=== CSS
…
=== BACKGROUND
…
=== SCENE s1
…
(đủ mọi cảnh)
=== JS
…
=== END"""


def _ref(*names: str, limit: int = 9000) -> str:
    out = []
    for n in names:
        try:
            out.append((SKILL / n).read_text("utf-8")[:limit])
        except OSError:
            pass
    return "\n\n".join(out)


def _look(key: str) -> str:
    if key not in LOOKS or not key:
        return ""
    t = _ref(f"assets/frame-presets/{key}/FRAME.md", limit=9000)
    return ("\n\nPHONG CÁCH HÌNH (theo bảng màu, kiểu khối, kiểu nhấn của mẫu này; thay MỌI font bằng Be Vietnam Pro, đổi bố cục ngang sang "
            "dọc 1080×1920):\n" + t) if t else ""


def _board(sc: dict, tm: dict) -> str:
    return "\n".join(f'{t["id"]} · {t["at"]:.1f}–{t["end"]:.1f}s\n  LỜI: {x["say"]}\n  HÌNH: {x["show"] or "(tự nghĩ)"}'
                     for x, t in zip(sc["scenes"], tm["scenes"]))


def dump_parts(parts: dict) -> str:
    return "\n".join(["=== CSS", parts["CSS"], "=== BACKGROUND", parts["BACKGROUND"],
                      *[f"=== SCENE {k}\n{v}" for k, v in parts["scenes"].items()], "=== JS", parts["JS"], "=== END"])


def author(sc: dict, tm: dict, look: str = "", provider: str | None = None) -> dict:
    """AI viết phần hình cho cả video."""
    from .. import ai
    from . import kit
    prompt = f"""Bạn là nhà thiết kế chuyển động giỏi. Viết phần hình cho video dọc "{sc['title']}" bằng HTML / SVG / CSS + GSAP.

{RULES}

{kit.prompt()}

{TASTE}{_look(look)}

THAM KHẢO (quy ước của HyperFrames; KHUNG DỰNG ở trên được ưu tiên khi khác nhau):
{_ref("references/types/vertical.md", "references/types/explainer.md", limit=5000)}

KỊCH BẢN ({tm['total']:.0f} giây):
{_board(sc, tm)}

{OUT}"""
    return parse_parts(ai.ask(prompt, provider, timeout=1200), [s["id"] for s in tm["scenes"]])


def revise(sc: dict, tm: dict, parts: dict, want: str, provider: str | None = None, images: list[Path] | None = None,
           scene: str = "") -> dict:
    """Sửa phần hình theo yêu cầu (người dùng nói, hoặc danh sách lỗi soi được). AI trả lại phần nào đổi thì thay phần đó.
    scene = chỉ nhận HTML mới của cảnh này (người dùng chọn 1 cảnh rồi mới bảo sửa)."""
    from .. import ai
    from . import kit
    ids = [s["id"] for s in tm["scenes"]]
    prompt = f"""Đây là phần hình của video dọc "{sc['title']}" (HTML / SVG / CSS + GSAP). Sửa đúng theo yêu cầu, giữ nguyên những gì không được nhắc tới.

YÊU CẦU SỬA:
{want}

{RULES}

{kit.prompt()}

KỊCH BẢN:
{_board(sc, tm)}

BẢN HIỆN TẠI:
{dump_parts(parts)}

TRẢ VỀ chỉ những phần CÓ THAY ĐỔI, mỗi phần viết lại ĐẦY ĐỦ, cùng kiểu đánh dấu "=== CSS", "=== BACKGROUND", "=== SCENE s2", "=== JS", kết thúc
bằng "=== END". Không lời giải thích, không ```. Không có gì cần sửa thì trả đúng một dòng: OK"""
    txt = ai.ask(prompt, provider, timeout=1200, images=images)
    if re.fullmatch(r"\W*OK\W*", txt.strip(), re.I):
        return parts
    got: dict = {"BACKGROUND": parts["BACKGROUND"], "CSS": parts["CSS"], "JS": parts["JS"],
                 "scenes": {i: parts["scenes"].get(i, "") for i in ids}}
    n = 0
    for m in re.finditer(r"^===\s*(BACKGROUND|CSS|JS|SCENE\s+(s\d+))\s*=*\s*$\n(.*?)(?=^===\s*(?:BACKGROUND|CSS|JS|SCENE|END)\b|\Z)", txt, re.S | re.M):
        body = re.sub(r"^\s*```\w*\s*\n|\n\s*```\s*$", "", m.group(3).strip("\n")).strip()
        if m.group(2):
            if m.group(2) not in ids or (scene and m.group(2) != scene):
                continue
            got["scenes"][m.group(2)] = body
        elif scene and m.group(1) == "BACKGROUND":           # nền dùng chung mọi cảnh
            continue
        else:
            got[m.group(1)] = body
        n += 1
    if not n:
        raise HyperError("AI trả lời không đúng dạng — thử lại")
    empty = [i for i in ids if not got["scenes"][i]]
    if empty:
        raise HyperError("AI chưa vẽ cảnh " + ", ".join(empty))
    return _clean(got)


def issues_text(rows: list[dict], n: int = 16) -> str:
    return "\n".join(f"- [{'LỖI' if r['level'] == 'error' else 'nên sửa'}] {('giây ' + str(round(r['at'], 1)) + ' · ') if isinstance(r['at'], (int, float)) else ''}"
                     f"{r['what']} {r['msg']} {r['fix']}".strip() for r in rows[:n])


REVIEW = """Ảnh kèm theo là khung chụp từng cảnh theo đúng thứ tự s1, s2… (mỗi ảnh 1 cảnh); ảnh cuối cùng ghép
các lúc CHUYỂN CẢNH (trái sang phải: s1 sang s2, s2 sang s3…, mỗi chỗ 2 khung cách nhau 0,25 giây). Nhìn kỹ như người xem TikTok khó tính rồi sửa những chỗ:
chữ đè chữ / đè hình (cả lúc chuyển cảnh: 2 tiêu đề mờ chồng nhau), chữ bị cắt, hình quá nhỏ hoặc lệch, khoảng trống lớn vô nghĩa, hình vẽ không nhận ra là vật gì, hình không khớp lời đọc,
màu chìm vào nền. Cảnh nào đã ổn thì không đụng."""


# ---------------------------------------------------------------- dựng trọn 1 video (studio.Studio._make_hyper gọi)

STAGES = [("Giọng đọc", ("giọng", "đọc câu")), ("AI vẽ hình", ("ai vẽ", "ai sửa")), ("Soi lỗi", ("soi", "ai xem lại")),
          ("Cover", ("cover",))]
PRODUCT_STAGES = [("Giọng đọc", ("giọng", "đọc câu")), ("Dựng cảnh", ("sản phẩm",)), ("Soi lỗi", ("soi",)), ("Cover", ("cover",))]
DATA_STAGES = [("Giọng đọc", ("giọng", "đọc câu")), ("Vẽ biểu đồ", ("biểu đồ",)), ("Soi lỗi", ("soi",)), ("Cover", ("cover",))]
EXPORT_STAGES = [("Xuất MP4", ("xuất",))]


def look_key(sc: dict) -> str:
    """Dấu nhận biết phần HÌNH của kịch bản: chỉ đổi lời đọc thì giữ hình cũ, không gọi AI vẽ lại."""
    import hashlib
    return hashlib.md5(json.dumps([sc.get("look") or "", [x["show"] for x in sc["scenes"]]], ensure_ascii=False).encode()).hexdigest()


def swap_in(tmp: Path, dst: Path) -> None:
    """tmp.replace(dst), thử lại vài giây: trình phát đang đọc file cũ thì Windows chưa cho thay."""
    for k in range(20):
        try:
            tmp.replace(dst)
            return
        except PermissionError:
            if k == 19:
                raise
            time.sleep(0.25)


MAX_SCENES = 24


def script_key(sc: dict) -> str:
    """Dấu nhận biết mọi thứ làm đổi VIDEO (lời, hình, thứ tự cảnh, phong cách) — tiêu đề, caption không tính."""
    import hashlib
    rows = [sc.get("look") or "", [[x.get("id") or "", x["say"], x["show"]] for x in sc.get("scenes") or []]]
    if sc.get("data"):
        rows.append(sc["data"])
    if sc.get("product"):
        rows.append(sc["product"])
        rows.append([x.get("kind") or "" for x in sc.get("scenes") or []])
    return hashlib.md5(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()


def _diff(sc: dict, old: dict) -> tuple[str, set]:
    """Phần HÌNH của kịch bản đổi gì so với bản đang có -> (yêu cầu cho AI, các cảnh đổi); "" = không đổi, kể cả khi chỉ đảo
    thứ tự cảnh. "*" trong tập = đổi cả video."""
    shows, now = old.get("shows"), {x["id"]: x["show"] for x in sc["scenes"]}
    if shows is None:                                        # bản vẽ từ trước khi ghi "shows"
        same = old.get("key") == look_key(sc)
        return ("", set()) if same else ("Kịch bản vừa đổi phần HÌNH — vẽ lại những cảnh không còn khớp với mục HÌNH.", {"*"})
    rows, hit = [], {i for i in {**shows, **now} if shows.get(i) != now.get(i)}
    for i, t in now.items():
        if i not in shows:
            rows.append(f"Cảnh {i} MỚI THÊM: viết đủ phần SCENE {i} và chuyển động của nó trong JS.")
        elif shows[i] != t:
            rows.append(f"Cảnh {i}: mục HÌNH vừa đổi, vẽ lại cảnh này cho khớp.")
    rows += [f"Cảnh {i} đã BỎ: xoá mọi chỗ nhắc tới #{i} và S.{i} trong JS và CSS." for i in shows if i not in now]
    if (old.get("look") or "") != (sc.get("look") or ""):
        rows.append(f"Đổi phong cách hình cả video sang: {LOOKS.get(sc.get('look') or '', '')}.")
        hit.add("*")
    return "\n".join(rows), hit


def _bg(fn):
    """Chạy fn(started) ở luồng phụ (gọi AI), luồng chính vẫn bấm Dừng được. -> hàm chờ kết quả."""
    from .. import progress
    box: dict = {}

    def run():
        try:
            box["ok"] = fn()
        except BaseException as e:      # noqa: BLE001
            box["err"] = e
    t = threading.Thread(target=run, daemon=True, name="hyper-ai")
    t.start()

    def wait():
        t0 = time.time()
        while t.is_alive():
            t.join(0.5)
            progress.detail(f"{int(time.time() - t0)} giây")          # detail() ném Cancelled khi bấm Dừng
        if "err" in box:
            raise box["err"]
        return box["ok"]
    return wait


def _voice(sc: dict, d: Path, cfg: dict, voice: str) -> list[Path]:
    from .. import progress
    from . import mathaudio
    files = mathaudio.read([x["say"] for x in sc["scenes"]], d / "clips", cfg, voice,
                           on_line=lambda n, tot, text: progress.step(f"Đọc câu {n + 1}/{tot}", text[:60]))
    return files


def _strip(pics: list[Path], out: Path) -> list[Path]:
    """Ghép nhiều khung thành 1 ảnh cho AI xem (đỡ gửi cả chục ảnh)."""
    from PIL import Image
    w, h, n = 324, 576, 8
    img = Image.new("RGB", (min(n, len(pics)) * (w + 6), -(-len(pics) // n) * (h + 6)), "white")
    for i, p in enumerate(pics):
        with Image.open(p) as im:
            img.paste(im.convert("RGB").resize((w, h)), ((i % n) * (w + 6), (i // n) * (h + 6)))
    img.save(out, quality=88)
    return [out]


def build(sc: dict, d: Path, cfg: dict, opts: dict, want: str = "", on_note=None) -> dict:
    """Kịch bản đã duyệt -> bản xem d/hf (index.html + giọng, phát bằng <hyperframes-player>) + cover.jpg + ảnh từng cảnh. KHÔNG xuất
    MP4 (export() làm khi người dùng cần). want = yêu cầu sửa bằng lời (có bản hình cũ thì chỉ sửa bản đó).
    opts: voice, watermark, subs, review, provider, fresh (bỏ hình cũ), scene (chỉ sửa cảnh này).
    Xong mới thay cover / mốc giờ / ảnh cảnh đang có: lỗi, Dừng thì bản cũ còn nguyên. -> {"duration", "warnings"}"""
    from .. import dub, progress
    from . import render as R
    proj = d / "hf"
    (proj / "assets").mkdir(parents=True, exist_ok=True)
    pf, shows = d / "parts.json", {x["id"]: x["show"] for x in sc["scenes"]}
    old = json.loads(pf.read_text("utf-8")) if pf.is_file() and not opts.get("fresh") else None
    ids = [x["id"] for x in sc["scenes"]]
    if old and len(set(ids) & set(old["parts"]["scenes"])) * 2 < len(ids):
        old = None                                            # hơn nửa số cảnh là mới: vẽ lại cả video
    one = opts.get("scene") if opts.get("scene") in ids else ""
    prov = opts.get("provider") or None
    est = plan_times(sc, [syllables(x["say"]) / 4.9 for x in sc["scenes"]])
    pv = bool(sc.get("product"))                              # mẫu quần áo: hình do product.py vẽ từ ảnh của shop
    dv = bool(sc.get("data")) or pv                           # mẫu số liệu: hình do datavid vẽ, không gọi AI
    if dv:
        old, want = None, ""
    fresh = old is None and not dv
    diff, hit = _diff(sc, old) if old else ("", set())
    changed, tag = bool(diff), one
    if hit - {one}:                                          # còn cảnh khác cũng vừa đổi: phải nhận cả phần vẽ của chúng
        one = ""
    ask = None
    if fresh:                                                 # AI vẽ song song lúc máy đọc giọng: mốc giờ là biến, ghép sau
        ask = _bg(lambda: author(sc, est, sc.get("look") or "", prov))
    elif changed or want:
        w = "\n".join(x for x in (f"Riêng cảnh {tag}: {want}" if want and tag else want, diff, f"CHỈ sửa cảnh {one}, các cảnh khác giữ nguyên." if one else "") if x)
        ask = _bg(lambda: revise(sc, est, old["parts"], w, prov, scene=one))
    progress.step("Bật giọng nói")
    files = _voice(sc, d, cfg, opts.get("voice") or "")
    durs = [dub._duration(f) for f in files]
    tm = plan_times(sc, durs)
    R.build_audio({"total": tm["total"], "say": [(s["say_at"], s["dur"]) for s in tm["scenes"]], "show": {}, "count": None, "think": 0},
                  files, proj / "assets" / "voice.wav", sfx=False)
    if pv:
        from . import product
        progress.step("Dựng cảnh sản phẩm")
        product.copy_assets(sc, d, proj)
        parts = product.parts(sc)
        if sc["product"]["tpl"].get("subs") is False:
            opts = dict(opts, subs=False)
    elif dv:
        from . import datavid
        progress.step("Vẽ biểu đồ")
        parts = datavid.parts(sc)
    elif ask:
        progress.step("AI vẽ hình" if fresh else "AI sửa hình")
        parts = ask()
    else:
        parts = old["parts"]
    o = {"title": sc["title"], "watermark": opts.get("watermark"), "subs": opts.get("subs", True), "accent": opts.get("accent")}
    mids = [round(s["at"] + (s["end"] - s["at"]) * 0.7, 2) for s in tm["scenes"]]

    def look_at(pt):
        assemble(proj, pt, tm, o)
        return check(proj)
    progress.step("Soi lỗi")
    rows = look_at(parts)
    bad = lambda rs: sum(r["level"] == "error" for r in rs)        # noqa: E731
    if ask and ((opts.get("review", True) and fresh) or bad(rows)):      # sửa: chỉ xem lại khi máy soi ra lỗi (đỡ 2–3 phút chờ)
        cuts = [round(s["at"] + x, 2) for s in tm["scenes"][1:] for x in (0.12, 0.37)]
        pics = snapshots(proj, mids, d / "snap") + _strip(snapshots(proj, cuts, d / "snap2"), d / "snap2" / "strip.jpg")
        progress.step("AI xem lại hình")
        txt = (REVIEW if fresh else REVIEW + "\nGiữ nguyên yêu cầu vừa sửa: " + (want or "theo kịch bản")) + (
            "\nMáy soi được:\n" + issues_text(rows) if rows else "")
        try:
            new = _bg(lambda: revise(sc, tm, parts, txt, prov, images=pics, scene=one))()
            progress.step("Soi lại")
            nr = look_at(new)
            if bad(nr) <= bad(rows):
                parts, rows = new, nr
            else:
                rows = look_at(parts)
        except progress.Cancelled:
            raise
        except Exception as e:      # noqa: BLE001  — bản đầu vẫn dùng được: không bỏ cả video vì lần xem lại hỏng
            if on_note:
                on_note(f"AI không xem lại được hình: {str(e)[:160]}")
            rows = look_at(parts)
    if bad(rows) and not dv:
        progress.step("AI sửa lỗi hình")
        new = _bg(lambda: revise(sc, tm, parts, "Sửa hết các lỗi máy soi được:\n" + issues_text(rows), prov, scene=one))()
        nr = look_at(new)
        if bad(nr) < bad(rows):
            parts, rows = new, nr
        else:
            look_at(parts)
    data = json.dumps({"look": sc.get("look") or "", "shows": shows, "parts": parts}, ensure_ascii=False, indent=1)

    def put(f: Path, text: str) -> None:                     # ghi qua file tạm: không bao giờ có file dở
        t = f.with_name(f.name + ".tmp")
        t.write_text(text, "utf-8")
        t.replace(f)
    if not pf.is_file():                                     # bản đầu tiên: giữ hình ngay (Dừng lúc chụp cover thì lần sau không vẽ lại)
        put(pf, data)
    new_t = d / "thumbs.part"
    progress.step("Làm cover")
    a = tm["scenes"][0]                                      # khung không phụ đề: giữa cảnh 1 = cover, 70 % mỗi cảnh = ảnh cảnh
    cov = round(a["at"] + (a["end"] - a["at"]) * 0.45, 2)
    if pv:                                                   # quần áo: cuối cảnh mở đầu (ảnh + tên đã hiện đủ)
        cov = round(a["end"] - 0.3, 2)
    elif dv:                                                 # biểu đồ: lúc đã hiện đủ số
        from . import datavid
        cov = round(tm["scenes"][datavid.cover_scene(sc)]["end"] - 0.25, 2)
    assemble(proj, parts, tm, dict(o, subs=False))
    try:
        from PIL import Image
        pics = snapshots(proj, [cov, *mids], d / "snap")
        shutil.rmtree(new_t, ignore_errors=True)
        new_t.mkdir()
        with Image.open(pics[0]) as im:
            im.convert("RGB").save(d / "cover.part.jpg", quality=92)
        for i, p in zip(ids, pics[1:]):
            with Image.open(p) as im:
                im.convert("RGB").resize((180, 320)).save(new_t / f"{i}.jpg", quality=86)
    finally:
        assemble(proj, parts, tm, o)
    put(pf, data)
    put(d / "tm.json", json.dumps(tm, ensure_ascii=False))
    swap_in(d / "cover.part.jpg", d / "cover.jpg")
    shutil.rmtree(d / "thumbs", ignore_errors=True)
    new_t.rename(d / "thumbs")
    for n in ("snap", "snap2"):
        shutil.rmtree(d / n, ignore_errors=True)
    return {"duration": tm["total"], "warnings": [r["msg"] for r in rows if r["level"] == "error"][:3]}


def export(hf: Path, out: Path, fps: int = 30, on_progress=None) -> float:
    """Xuất MP4 từ đúng bộ file của 1 bản (versions/<n>/hf): ra file tạm, đọc lại được mới đổi tên. -> số giây."""
    from .. import dub
    tmp = out.with_name(out.stem + ".part.mp4")
    tmp.unlink(missing_ok=True)
    try:
        render(hf, tmp, fps=fps, on_progress=on_progress)
        try:
            dur = dub._duration(tmp)
        except (subprocess.SubprocessError, ValueError):
            dur = 0
        if not dur or dur < 1:
            raise HyperError("MP4 vừa xuất không đọc được")
        swap_in(tmp, out)
        return dur
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        for x in out.parent.glob(f".{tmp.stem}.hf-transaction-*"):      # HyperFrames bị Dừng giữa chừng để lại thư mục tạm
            shutil.rmtree(x, ignore_errors=True)
