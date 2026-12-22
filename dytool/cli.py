import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from rich.console import Console

from . import config

con = Console()
ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor" / "TikTokDownloader"
TDL_REPO = "https://github.com/JoeanAmier/TikTokDownloader"


def cmd_server(cfg, args):
    """Chạy TikTokDownloader ở chế độ Web API (cổng 5555)."""
    if not VENDOR.exists():
        con.print("Đang tải TikTokDownloader ...")
        VENDOR.parent.mkdir(exist_ok=True)
        subprocess.run(["git", "clone", "--depth", "1", TDL_REPO, str(VENDOR)], check=True)
    if not (VENDOR / ".venv").exists():
        subprocess.run(["uv", "sync", "--python", "3.12"], cwd=VENDOR, check=True)
    # Ghi settings: tự chọn mục "Web API 模式" (mục 7) và cookie
    settings_path = VENDOR / "Volume" / "settings.json"
    settings_path.parent.mkdir(exist_ok=True)
    # utf-8-sig: file có thể bị ghi kèm BOM (sửa bằng Notepad / PowerShell) -> "utf-8" thường báo lỗi và backend tải
    # không bao giờ bật được. File hỏng hẳn -> làm lại từ đầu thay vì chết.
    try:
        settings = json.loads(settings_path.read_text("utf-8-sig")) if settings_path.exists() else {}
    except ValueError:
        settings = {}
    settings["run_command"] = "7"
    # mỗi lần gọi Douyin lỗi (bị chặn ngầm, trả rỗng / không phải JSON) backend tự thử lại max_retry lần (mặc định 5)
    # -> 1 nguồn thành ~18 lần gọi, Douyin đòi captcha rất nhanh (nhật ký 2026-11-26). dytool tự xử lý lỗi -> 1 lần
    settings["max_retry"] = 1
    if cfg["douyin"].get("cookie"):
        settings["cookie"] = cfg["douyin"]["cookie"]
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=4), "utf-8")
    con.print("Web API: http://127.0.0.1:5555/docs  (Ctrl+C để dừng)")
    # Lần đầu chạy, chương trình hỏi ngôn ngữ (1 = 简体中文) và xác nhận miễn trừ trách nhiệm (YES)
    vpy = (VENDOR / ".venv" / "Scripts" / "python.exe") if sys.platform == "win32" else (VENDOR / ".venv" / "bin" / "python")
    p = subprocess.Popen([str(vpy), "main.py"], cwd=VENDOR,
                         stdin=subprocess.PIPE, text=True)
    p.stdin.write("1\nYES\n")
    p.stdin.flush()
    try:
        p.wait()
    except KeyboardInterrupt:
        p.terminate()


def _pipe(cfg):
    from .pipeline import Pipeline
    return Pipeline(cfg)


def cmd_scan(cfg, args):
    _pipe(cfg).scan()


def cmd_run(cfg, args):
    _pipe(cfg).run_once(post=not args.no_post)


def cmd_watch(cfg, args):
    _pipe(cfg).watch(post=not args.no_post)


def cmd_upload(cfg, args):
    _pipe(cfg).upload(args.n)


def cmd_edit_file(cfg, args):
    """Edit thử 1 file bất kỳ để xem mẫu."""
    from .editor import edit
    src = Path(args.input)
    dst = Path(args.output or src.with_name(src.stem + "_edited.mp4"))
    info = edit(src, dst, cfg["_data"] / "work", cfg["edit"])
    con.print(f"[green]Xong:[/] {dst}  ({info['sub_lines']} câu sub)")


def cmd_status(cfg, args):
    from .db import DB
    db = DB(cfg["_data"] / "dytool.db")
    for status, n in db.stats():
        con.print(f"{status:12} {n}")


def cmd_cookie(cfg, args):
    """Lấy cookie douyin.com từ Chrome và ghi vào config.yaml (không in giá trị ra màn hình)."""
    from . import cookies
    try:
        data = cookies.read_douyin_cookie(args.profile)
    except Exception as e:
        sys.exit(f"Không đọc được cookie Chrome ({e}). Nếu báo 'unable to open database file': "
                 "cấp quyền Full Disk Access cho ứng dụng Terminal trong System Settings > "
                 "Privacy & Security, hoặc kiểm tra tên profile (--profile).")
    if not data:
        sys.exit(f"Không thấy cookie douyin.com trong Chrome profile '{args.profile}'. "
                 "Mở douyin.com trên Chrome trước, hoặc thử --profile 'Profile 1'.")
    if not cookies.is_logged_in(data):
        sys.exit(f"Có {len(data)} cookie nhưng chưa thấy cookie đăng nhập (sessionid). "
                 "Hãy đăng nhập douyin.com trên Chrome rồi chạy lại.")
    cookies.save_to_config(cookies.to_header(data), Path(args.config))
    con.print(f"[green]Đã lưu {len(data)} cookie douyin.com (có phiên đăng nhập) vào {args.config}[/]")


def cmd_ui(cfg, args):
    import uvicorn
    from .web.app import create_app
    if args.lan:    # mở toàn quyền cho cả mạng KHÔNG mật khẩu (review 2026-12-02) -> bỏ, dùng máy chủ điện thoại có mật khẩu
        con.print("[yellow]--lan đã bỏ (ai cùng mạng cũng điều khiển được dytool, không cần mật khẩu). Mở từ điện thoại: "
                  "Cài đặt › Điện thoại (có mật khẩu, chỉ mạng nhà).[/]")
    con.print(f"Giao diện: http://127.0.0.1:{args.port}")
    uvicorn.run(create_app(args.config, autostart=args.autostart), host="127.0.0.1", port=args.port,
                log_level="warning")


def cmd_fb_login(cfg, args):
    from . import fb_browser
    fb_browser.login(cfg["_data"])


def cmd_tt_dryrun(cfg, args):
    """Thử đăng TikTok: điền hết form (tải video, mô tả, hẹn giờ) rồi DỪNG trước nút Post — không đăng thật."""
    import datetime as dt
    from . import tt_browser
    acc_dir = Path(cfg["_data"]) / "accounts" / str(args.account)
    when = dt.datetime.strptime(args.schedule, "%Y-%m-%d %H:%M") if args.schedule else None
    res = tt_browser.publish(acc_dir, Path(args.video), args.caption, schedule_at=when, dry_run=True,
                             cover=Path(args.cover) if args.cover else None)
    con.print(f"[green]{res['status']}[/] — ảnh chụp form: {acc_dir / 'tt_logs'}")


def cmd_fb_probe(cfg, args):
    from . import fb_browser
    fb_browser.probe(cfg["_data"], args.url, cfg["_data"] / "fb_probe")


def cmd_douyin_login(cfg, args):
    """Đa nền tảng: đăng nhập douyin.com trong Chromium của tool rồi lưu cookie (dùng trên Windows)."""
    from . import cookies
    n = cookies.douyin_login(cfg["_data"], Path(args.config))
    con.print(f"[green]Đã lưu {n} cookie douyin.com vào {args.config}[/]")


def cmd_elevenlabs_login(cfg, args):
    """Mở cửa sổ ElevenLabs để tự đăng nhập, tool tạo + lưu API key (data/elevenlabs.json)."""
    from . import eleven
    try:
        con.print(eleven.browser_login(cfg["_data"]))
    except eleven.ELError as e:
        raise SystemExit(str(e))


def cmd_agy_login(cfg, args):
    """Đăng nhập Antigravity CLI trong trình duyệt của tool (agy_login.py)."""
    from . import agy_login
    try:
        con.print(agy_login.browser_login(cfg["_data"]))
    except agy_login.AgyError as e:
        con.print(str(e))
        raise SystemExit(1)


def cmd_hf_login(cfg, args):
    """Mở cửa sổ Hugging Face để tự đăng nhập, tool lấy token + đồng ý điều khoản G-OmniVoice."""
    from . import hf_login
    try:
        con.print(hf_login.browser_login(cfg["_data"]))
    except hf_login.HFError as e:
        raise SystemExit(str(e))


def cmd_fbcheck(cfg, args):
    from .facebook import FacebookPage
    con.print(FacebookPage(cfg["facebook"]).whoami())


def main():
    # in ra file / pipe (log, script khác gọi) thì Windows dùng bảng mã cũ (cp1252) -> chữ Việt làm lỗi ngay ở --help
    for stream in (sys.stdout, sys.stderr):
        if stream and not stream.isatty() and (stream.encoding or "").lower().replace("-", "") != "utf8":
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass
    # FFmpeg do trình cài tải về nằm ở tools\ffmpeg\bin (không thêm vào PATH của Windows) -> thêm cho lệnh dòng lệnh,
    # giống app desktop. Trước: mọi lệnh `dytool …` trên máy cài bằng trình cài đều báo "Chưa cài ffmpeg"
    root = Path(__file__).resolve().parent.parent
    extra = [p for p in (root / "tools" / "ffmpeg" / "bin", Path.home() / ".local" / "bin") if p.exists()]
    os.environ["PATH"] = os.pathsep.join(map(str, extra)) + os.pathsep + os.environ.get("PATH", "")
    os.environ.setdefault("UV_PYTHON_INSTALL_DIR", str(root / ".python"))   # không tải Python vào AppData (bị chặn)
    if not shutil.which("ffmpeg"):
        sys.exit("Chưa cài ffmpeg")
    ap = argparse.ArgumentParser(prog="dytool", description="Douyin -> edit -> Facebook Page")
    ap.add_argument("-c", "--config", default="config.yaml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("server", help="chạy backend TikTokDownloader (để ở 1 cửa sổ riêng)").set_defaults(f=cmd_server)
    sub.add_parser("scan", help="quét kênh/từ khóa, ghi video mới vào DB").set_defaults(f=cmd_scan)
    for name, f, h in (("run", cmd_run, "chạy 1 lượt: quét, tải, edit, đăng"),
                       ("watch", cmd_watch, "chạy liên tục theo poll_minutes")):
        p = sub.add_parser(name, help=h)
        p.add_argument("--no-post", action="store_true", help="không đăng Facebook")
        p.set_defaults(f=f)
    p = sub.add_parser("upload", help="đăng video đã edit (tôn trọng giới hạn/ngày)")
    p.add_argument("-n", type=int, default=1)
    p.set_defaults(f=cmd_upload)
    p = sub.add_parser("edit-file", help="edit thử 1 file video")
    p.add_argument("input")
    p.add_argument("-o", "--output")
    p.set_defaults(f=cmd_edit_file)
    sub.add_parser("status", help="thống kê trạng thái").set_defaults(f=cmd_status)
    sub.add_parser("fb-check", help="kiểm tra token Facebook").set_defaults(f=cmd_fbcheck)
    p = sub.add_parser("ui", help="mở giao diện web quản lý nhiều tài khoản / Page")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--lan", action="store_true", help="(đã bỏ — dùng Cài đặt › Điện thoại)")
    p.add_argument("--autostart", action="store_true", help="tự bật chạy tự động khi mở giao diện")
    p.set_defaults(f=cmd_ui)
    sub.add_parser("fb-login", help="mở trình duyệt để đăng nhập Facebook 1 lần (lưu phiên)").set_defaults(
        f=cmd_fb_login)
    p = sub.add_parser("tt-dryrun", help="thử đăng TikTok tới trước nút Post (không đăng thật)")
    p.add_argument("account", type=int, help="id tài khoản TikTok (số trong data/accounts/<id>)")
    p.add_argument("video")
    p.add_argument("--caption", default="dytool test #test")
    p.add_argument("--schedule", help='hẹn giờ thử, vd "2026-11-20 21:00"')
    p.add_argument("--cover", help="ảnh cover thử (jpg 1080x1920)")
    p.set_defaults(f=cmd_tt_dryrun)
    p = sub.add_parser("fb-probe", help="(dev) chụp 1 trang Facebook bằng phiên đã lưu")
    p.add_argument("url")
    p.set_defaults(f=cmd_fb_probe)
    sub.add_parser("elevenlabs-login", help="đăng nhập ElevenLabs trong trình duyệt của tool, tự tạo + lưu API key"
                   ).set_defaults(f=cmd_elevenlabs_login)
    sub.add_parser("hf-login", help="đăng nhập Hugging Face trong trình duyệt của tool, lấy token + đồng ý điều khoản "
                   "G-OmniVoice").set_defaults(f=cmd_hf_login)
    sub.add_parser("agy-login", help="đăng nhập Antigravity CLI (Google) trong trình duyệt của tool"
                   ).set_defaults(f=cmd_agy_login)
    sub.add_parser("douyin-login", help="đăng nhập douyin.com trong trình duyệt của tool, lưu cookie "
                   "(mọi hệ điều hành)").set_defaults(f=cmd_douyin_login)
    p = sub.add_parser("cookie", help="(chỉ macOS/Linux) lấy cookie douyin.com từ Chrome đã đăng nhập, ghi vào config")
    p.add_argument("--profile", default="Default", help="thư mục profile Chrome, vd 'Profile 1'")
    p.set_defaults(f=cmd_cookie)
    args = ap.parse_args()
    args.f(config.load(args.config), args)


if __name__ == "__main__":
    main()
