"""AI cho dytool (dịch phụ đề, dịch lồng tiếng theo số âm tiết, rút gọn câu, từ khoá Douyin) qua CLI đăng nhập bằng
tài khoản — KHÔNG dùng API key (người dùng yêu cầu): Claude CLI (Claude Code), Codex CLI (ChatGPT), Antigravity CLI (Google).

Google đã khoá Gemini CLI với tài khoản cá nhân (2026-12) -> thay bằng Antigravity CLI `agy`. Khoá provider vẫn là "gemini"
để lựa chọn cũ (data/ai.json, dự án Create) còn đúng. agy không có trên npm: tải bản phát hành GitHub, khớp SHA256.

- Chọn CLI ở Tài khoản › AI, lưu ở data/ai.json {"provider": "codex"}.
- Cài: npm install -g --prefix <ROOT>/tools/ai-cli <gói> (Node.js có sẵn trên máy, không có thì tải Node bản zip chính thức
  vào tools/node, kiểm SHA256 theo SHASUMS256.txt của nodejs.org). CLI người dùng tự cài sẵn (PATH) cũng dùng được.
- Đăng nhập: mở 1 cửa sổ console riêng chạy lệnh đăng nhập của CLI (người dùng tự đăng nhập trong trình duyệt);
  đã đăng nhập = có file thông tin đăng nhập của CLI trong thư mục người dùng.
- Gọi: chạy CLI ở chế độ không tương tác, đề bài đưa qua stdin, trong 1 thư mục tạm trống (CLI không đọc dự án nào).
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CLI_DIR = ROOT / "tools" / "ai-cli"          # npm --prefix: CLI dytool tự cài
NODE_DIR = ROOT / "tools" / "node"           # Node.js bản zip khi máy chưa có
HOME = Path.home()
AGY_REPO = "google-antigravity/antigravity-cli"
AGY_ASSET = "agy_cli_windows_x64.zip"
AGY_REV = CLI_DIR / "agy.json"               # bản agy dytool đã cài: {"version": "1.6.2"}

PROVIDERS = {
    "claude": {"name": "Claude CLI", "by": "Anthropic · tài khoản Claude (Pro / Max)", "npm": "@anthropic-ai/claude-code",
               "bin": "claude", "login": ["auth", "login"], "creds": [HOME / ".claude" / ".credentials.json"],
               "status": ["auth", "status"],
               "login_hint": "Cửa sổ đăng nhập Claude mở ra và trình duyệt mở trang đăng nhập — đăng nhập bằng tài khoản Claude, "
                             "xong đóng cửa sổ đó."},
    "codex": {"name": "Codex CLI", "by": "OpenAI · tài khoản ChatGPT (Plus / Pro)", "npm": "@openai/codex",
              "bin": "codex", "login": ["login"], "creds": [HOME / ".codex" / "auth.json"], "status": ["login", "status"],
              "login_hint": "Trình duyệt mở trang đăng nhập ChatGPT — đăng nhập xong cửa sổ tự báo thành công."},
    # creds trống: phiên đăng nhập nằm trong Windows Credential Manager, chỉ hỏi được bằng `login --status` (mã thoát 0 / 1)
    "gemini": {"name": "Antigravity CLI", "by": "Google · tài khoản Google (miễn phí có giới hạn)", "github": AGY_REPO,
               "bin": "agy", "login": ["login"], "creds": [], "status": ["login", "--status"],
               "login_hint": "Trình duyệt mở trang đăng nhập Google — đăng nhập xong quay lại đây, đóng cửa sổ đen."},
}
# agy không có cờ tắt công cụ: cấm bằng quyền (deny thắng mọi quyền khác). Chỉ còn đọc file, để xem ảnh kèm đề bài
AGY_DENY = ["command(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "download_url(*)", "mcp(*)"]

_jobs: dict[str, dict] = {}        # cài đặt đang chạy: provider -> {state: installing|done|error, msg}
_lock = threading.Lock()


class AIError(RuntimeError):
    pass


# ---------------- tìm / trạng thái ----------------

def _bin_dirs() -> list[Path]:
    return [CLI_DIR, NODE_DIR]


def exe(provider: str) -> str | None:
    """Đường dẫn CLI: bản dytool tự cài (tools/ai-cli) trước, rồi PATH của máy."""
    name = PROVIDERS[provider]["bin"]
    for d in _bin_dirs():
        for ext in (".cmd", ".exe", ""):
            p = d / f"{name}{ext}"
            if p.is_file():
                return str(p)
    return shutil.which(name)


_login_cache: dict[str, tuple[float, bool]] = {}


def logged_in(provider: str, fresh: bool = False) -> bool:
    """Đã đăng nhập? Hỏi chính CLI (`claude auth status` JSON loggedIn, `codex login status`) — file đăng nhập cũ / hết
    hạn vẫn còn trên đĩa nên chỉ xem file là không đủ. Nhớ 20 giây.
    Hết 20 giây: trả ngay kết quả cũ, hỏi lại CLI ở luồng nền — hỏi CLI mất 1,5 s lúc rảnh, 5-10 s lúc máy bận (đang
    đăng bài); trang Hôm nay / Cài đặt đứng chờ việc này làm cả app như bị đơ."""
    hit = _login_cache.get(provider)
    if hit and not fresh:
        if time.time() - hit[0] >= 20 and provider not in _login_refreshing:
            _login_refreshing.add(provider)

            def bg():
                try:
                    _check_login(provider)
                finally:
                    _login_refreshing.discard(provider)
            threading.Thread(target=bg, daemon=True, name=f"ai-login-{provider}").start()
        return hit[1]
    return _check_login(provider)


_login_refreshing: set[str] = set()


def _check_login(provider: str) -> bool:
    info = PROVIDERS[provider]
    files = any(p.is_file() and p.stat().st_size > 2 for p in info["creds"])
    ok = files
    e = exe(provider)
    if not e:
        ok = False
    elif info.get("status"):
        try:
            p = _run([e, *info["status"]], 30, env=_env(), cwd=str(HOME))
            out = (p.stdout or "") + (p.stderr or "")
            if provider == "claude":
                ok = '"loggedIn": true' in out.replace("\n", "")
            elif provider == "gemini":
                ok = p.returncode == 0
            else:
                ok = p.returncode == 0 and "logged in" in out.lower() and "not logged in" not in out.lower()
        except (OSError, subprocess.SubprocessError):
            ok = files
    _login_cache[provider] = (time.time(), ok)
    return ok


def _env() -> dict:
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(CLI_DIR), str(NODE_DIR), env.get("PATH", "")])
    env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"               # agy cập nhật ở hộp Cập nhật, không tự đổi file giữa lúc chạy
    env.pop("ANTHROPIC_API_KEY", None)                        # dùng tài khoản đã đăng nhập, không dùng key
    return env


def chosen() -> str | None:
    try:
        p = json.loads((DATA / "ai.json").read_text("utf-8-sig")).get("provider")
        return p if p in PROVIDERS else None
    except (OSError, ValueError):
        return None


def choose(provider: str) -> None:
    if provider not in PROVIDERS:
        raise AIError("Không có CLI này")
    DATA.mkdir(exist_ok=True)
    (DATA / "ai.json").write_text(json.dumps({"provider": provider}), "utf-8")


def active() -> str | None:
    """CLI sẽ dùng: cái người dùng chọn; chưa chọn thì cái đầu tiên đã cài + đăng nhập."""
    c = chosen()
    if c:
        return c
    return next((p for p in PROVIDERS if exe(p) and logged_in(p)), None)


def ready() -> bool:
    p = active()
    return bool(p and exe(p) and logged_in(p))


def status() -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(3) as pool:                      # mỗi CLI hỏi trạng thái mất ~1-2 s: hỏi song song
        login = dict(zip(PROVIDERS, pool.map(logged_in, PROVIDERS)))
    cur = active()
    out = []
    for key, info in PROVIDERS.items():
        e = exe(key)
        out.append({"key": key, **{k: info[k] for k in ("name", "by", "login_hint")}, "installed": bool(e),
                    "logged_in": login[key], "active": key == cur, "path": e or "",
                    "managed": bool(e) and Path(e).parent == CLI_DIR, "job": _jobs.get(key)})
    return out


# ---------------- cài đặt ----------------

def _npm() -> str:
    for p in (NODE_DIR / "npm.cmd",):
        if p.is_file():
            return str(p)
    npm = shutil.which("npm")
    if npm:
        return npm
    if sys.platform != "win32":
        raise AIError("Chưa có Node.js — cài Node.js 20+ (nodejs.org) rồi bấm Cài lại")
    _install_node()
    return str(NODE_DIR / "npm.cmd")


def _install_node() -> None:
    """Node.js LTS bản zip chính thức cho Windows x64 -> tools/node, kiểm SHA256 theo SHASUMS256.txt."""
    import hashlib
    import io
    import zipfile
    import httpx
    base = "https://nodejs.org/dist/latest-v22.x/"
    sums = httpx.get(base + "SHASUMS256.txt", timeout=30, follow_redirects=True).text
    line = next((l for l in sums.splitlines() if l.endswith("-win-x64.zip")), None)
    if not line:
        raise AIError("Không tìm thấy bản Node.js cho Windows x64")
    digest, name = line.split()
    data = httpx.get(base + name, timeout=httpx.Timeout(600, connect=20), follow_redirects=True).content
    if hashlib.sha256(data).hexdigest() != digest:
        raise AIError("File Node.js tải về không khớp SHA256 — không cài")
    tmp = NODE_DIR.with_name("node.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(tmp)
    inner = next(tmp.iterdir())
    shutil.rmtree(NODE_DIR, ignore_errors=True)
    inner.replace(NODE_DIR)
    shutil.rmtree(tmp, ignore_errors=True)


def _install_agy() -> None:
    """Antigravity CLI: zip của bản phát hành GitHub mới nhất (1 file .exe) -> tools/ai-cli/agy.exe, bắt buộc khớp SHA256."""
    import hashlib
    import zipfile
    import httpx
    from . import updates
    if sys.platform != "win32":
        raise AIError("Máy này cài Antigravity CLI theo hướng dẫn ở antigravity.google rồi quay lại đăng nhập")
    rel = updates._gh(f"https://api.github.com/repos/{AGY_REPO}/releases/latest").json()
    a = next((x for x in rel.get("assets", []) if x["name"] == AGY_ASSET), None)
    digest = (a or {}).get("digest") or ""
    if not a or not digest.startswith("sha256:") \
            or not a["browser_download_url"].startswith(f"https://github.com/{AGY_REPO}/releases/download/"):
        raise AIError("Không tìm thấy bản Antigravity CLI cho Windows (kèm SHA256) trên GitHub")
    CLI_DIR.mkdir(parents=True, exist_ok=True)
    for old in CLI_DIR.glob("agy.old-*.exe"):                 # bản cũ lần trước còn chạy nên chưa xoá được
        try:
            old.unlink()
        except OSError:
            pass
    part, new, cur = CLI_DIR / "agy.zip.part", CLI_DIR / "agy.new.exe", CLI_DIR / "agy.exe"
    try:
        h, done, total, shown = hashlib.sha256(), 0, a.get("size") or 1, -1
        with httpx.stream("GET", a["browser_download_url"], timeout=httpx.Timeout(60, connect=20), follow_redirects=True) as r:
            r.raise_for_status()
            with part.open("wb") as f:
                for b in r.iter_bytes(1 << 20):
                    f.write(b)
                    h.update(b)
                    done += len(b)
                    if done * 100 // total != shown:
                        shown = done * 100 // total
                        _jobs["gemini"]["msg"] = f"Đang tải {done >> 20} / {total >> 20} MB"
        if h.hexdigest() != digest[7:].lower():
            raise AIError("File Antigravity CLI tải về không khớp SHA256 — không cài")
        _jobs["gemini"]["msg"] = "Đang giải nén…"
        with zipfile.ZipFile(part) as z:
            exes = [n for n in z.namelist() if n.lower().endswith(".exe")]
            if len(exes) != 1:
                raise AIError("Gói Antigravity CLI khác cấu trúc quen thuộc — không cài")
            with z.open(exes[0]) as src, new.open("wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        old = None
        if cur.exists():                                       # đang chạy thì không ghi đè được, nhưng đổi tên được
            old = CLI_DIR / f"agy.old-{int(time.time())}.exe"
            cur.replace(old)
        try:
            new.replace(cur)
        except OSError:
            if old:
                old.replace(cur)
            raise
        AGY_REV.write_text(json.dumps({"version": rel["tag_name"].lstrip("vV")}), "utf-8")
        if old:
            try:
                old.unlink()
            except OSError:
                pass
    finally:
        part.unlink(missing_ok=True)
        new.unlink(missing_ok=True)


def installed_version(provider: str) -> str | None:
    """Phiên bản CLI do dytool tự cài (None = chưa cài / người dùng tự cài)."""
    info = PROVIDERS[provider]
    files = [AGY_REV] if "github" in info and exe(provider) == str(CLI_DIR / "agy.exe") else \
        [CLI_DIR / d / info["npm"] / "package.json" for d in ("node_modules", "lib/node_modules")] if "npm" in info else []
    for f in files:
        try:
            if v := json.loads(f.read_text("utf-8-sig")).get("version"):
                return v
        except (OSError, ValueError):
            pass
    return None


def install(provider: str) -> None:
    """Cài / cập nhật CLI ở luồng nền (npm install -g --prefix tools/ai-cli; Antigravity: _install_agy). Tiến độ ở _jobs[provider]."""
    if provider not in PROVIDERS:
        raise AIError("Không có CLI này")
    with _lock:
        j = _jobs.get(provider)
        if j and j["state"] == "installing":
            return
        _jobs[provider] = {"state": "installing", "msg": "Đang cài…", "at": time.time()}

    def run():
        from . import notices
        try:
            if "github" in PROVIDERS[provider]:
                _install_agy()
                _login_cache.pop(provider, None)
                _jobs[provider] = {"state": "done", "msg": "Đã cài xong", "at": time.time()}
                notices.push(f"{PROVIDERS[provider]['name']}: đã cài xong", key=f"upd:ai-{provider}")
                return
            npm = _npm()
            CLI_DIR.mkdir(parents=True, exist_ok=True)
            env = dict(os.environ)
            node_dir = str(Path(npm).parent)
            env["PATH"] = node_dir + os.pathsep + env.get("PATH", "")          # npm.cmd cần node.exe cạnh nó
            p = subprocess.run([npm, "install", "-g", "--prefix", str(CLI_DIR), PROVIDERS[provider]["npm"] + "@latest",
                                "--no-fund", "--no-audit"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=env, timeout=1200)
            if p.returncode != 0 or not exe(provider):
                tail = (p.stderr or p.stdout or "").strip().splitlines()[-3:]
                raise AIError("npm báo lỗi: " + " | ".join(tail)[:300])
            _jobs[provider] = {"state": "done", "msg": "Đã cài xong", "at": time.time()}
            notices.push(f"{PROVIDERS[provider]['name']}: đã cài xong", key=f"upd:ai-{provider}")
        except Exception as e:
            _jobs[provider] = {"state": "error", "msg": str(e)[:300], "at": time.time()}
            notices.push(f"{PROVIDERS[provider]['name']}: cài lỗi", str(e), "err", key=f"upd:ai-{provider}")
    threading.Thread(target=run, daemon=True, name=f"ai-install-{provider}").start()


def login(provider: str) -> None:
    """Mở cửa sổ console riêng chạy lệnh đăng nhập của CLI (người dùng tự đăng nhập, dytool không nhập mật khẩu)."""
    e = exe(provider)
    if not e:
        raise AIError(f"Chưa cài {PROVIDERS[provider]['name']} — bấm Cài trước")
    info = PROVIDERS[provider]
    cmd = subprocess.list2cmdline([e, *info["login"]])
    env = _env()
    _login_cache.pop(provider, None)
    if sys.platform == "win32":
        # chuỗi lệnh (không phải list: list2cmdline bọc nháy làm hỏng `cmd /c`); chữ không dấu: cmd dùng bảng mã OEM
        title = f"Dang nhap {info['name']} - dytool"
        subprocess.Popen(f'cmd.exe /c "title {title} & {cmd} & echo. & echo Xong - dong cua so nay. & pause"',
                         creationflags=subprocess.CREATE_NEW_CONSOLE, cwd=str(HOME), env=env)
    else:
        subprocess.Popen([e, *info["login"]], cwd=str(HOME), env=env)


# ---------------- gọi ----------------

_codex_flag: dict[str, bool] = {}


def _run(argv: list, timeout: float, input: str | None = None, started=None, **kw) -> subprocess.CompletedProcess:
    """subprocess.run nhưng hết giờ thì tắt CẢ CÂY tiến trình: CLI npm là claude.cmd -> cmd.exe -> node.exe;
    subprocess.run chỉ tắt cmd.exe rồi đợi ống mãi (node.exe còn giữ stdout) -> luồng gọi AI treo vĩnh viễn."""
    p = subprocess.Popen(argv, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", **kw)
    if started:
        started(p)                                           # người gọi giữ tiến trình để Dừng được giữa chừng
    try:
        out, err = p.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=15)
        except (OSError, subprocess.SubprocessError):
            pass
        p.kill()
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        raise
    return subprocess.CompletedProcess(argv, p.returncode, out, err)


def _codex_ignore_cfg(e: str) -> bool:
    """Bản Codex CLI này có --ignore-user-config? (bản cũ không có -> báo lỗi tham số lạ). Nhớ theo đường dẫn."""
    if e not in _codex_flag:
        try:
            p = _run([e, "exec", "--help"], 30, env=_env(), cwd=str(HOME))
            _codex_flag[e] = "--ignore-user-config" in (p.stdout or "") + (p.stderr or "")
        except (OSError, subprocess.SubprocessError):
            return False
    return _codex_flag[e]


def _agy_reply(out: str) -> tuple[str, str]:
    """stdout stream-json của agy -> (câu trả lời, lỗi). Dòng không phải JSON (vd lời mời đăng nhập) bỏ qua."""
    text = err = ""
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("event") == "result":
            r = ev.get("result") or {}
            if r.get("status") == "SUCCESS":
                text, err = r.get("response") or "", ""
            else:
                text, err = "", str(r.get("error") or r.get("status") or "")
    return text, err


def ask(prompt: str, provider: str | None = None, timeout: int = 600, images: list[Path] | None = None,
        effort: str | None = None, started=None) -> str:
    """Gửi 1 đề bài, trả lời bằng chữ. Lỗi (chưa cài / chưa đăng nhập / CLI lỗi / hết hạn mức) -> AIError rõ ràng.
    images: ảnh kèm theo — chép vào thư mục làm việc tên 1.jpg, 2.jpg… (đề bài gọi theo tên đó); Claude đọc bằng công
    cụ Read (--allowedTools Read), Codex qua -i, Antigravity đọc bằng công cụ xem file (cover.py).
    effort: mức suy nghĩ ("low" = nhanh; Codex và Antigravity nhận). started(p): nhận tiến trình CLI để tắt giữa chừng (edit_chat.py)."""
    provider = provider or active()
    if not provider:
        raise AIError("Chưa chọn AI — vào Tài khoản › AI, cài và đăng nhập Claude / Codex / Antigravity CLI")
    info = PROVIDERS[provider]
    e = exe(provider)
    if not e:
        raise AIError(f"Chưa cài {info['name']} — vào Tài khoản › AI bấm Cài")
    if not logged_in(provider):
        raise AIError(f"{info['name']} chưa đăng nhập — vào Tài khoản › AI bấm Đăng nhập")
    work = Path(tempfile.mkdtemp(prefix="dy-ai-"))           # thư mục trống: CLI không đọc dự án / CLAUDE.md nào
    env = _env()
    try:
        names = []
        for i, img in enumerate(images or []):
            name = f"{i + 1}{Path(img).suffix.lower() or '.jpg'}"
            shutil.copyfile(img, work / name)
            names.append(name)
        stdin = prompt
        if provider == "claude":
            argv, out_file = [e, "-p", "--output-format", "text"], None
            if names:
                argv += ["--allowedTools", "Read"]
        elif provider == "codex":
            out_file = work / "out.txt"
            # --ignore-user-config: ~/.codex/config.toml là của app Codex desktop (model riêng như gpt-6.2-astra mà tài
            # khoản ChatGPT gọi qua CLI bị 400 model_not_found, cùng plugin / MCP nạp chậm) — đăng nhập vẫn dùng ~/.codex
            argv = [e, "exec", *(["--ignore-user-config"] if _codex_ignore_cfg(e) else []),
                    "--skip-git-repo-check", "--ephemeral", "-s", "read-only", "--color", "never"]
            if effort:
                argv += ["-c", f"model_reasoning_effort={effort}"]
            for n in names:
                argv += ["-i", n]
            argv += ["-o", str(out_file), "-"]
        else:
            # `agy -p` không đọc stdin, dòng lệnh Windows chỉ chứa ~32.000 ký tự -> đưa đề bài qua stdin kiểu stream-json
            # (chỉ nhận chữ; ảnh thì dặn agy tự mở). --no-server: không để lại tiến trình nền
            out_file = None
            deny = AGY_DENY if names else [*AGY_DENY, "read_file(*)"]
            argv = [e, "--no-server", "--input-format", "stream-json", "--output-format", "stream-json",
                    "--disable-slash-commands", "--settings", json.dumps({"permissions": {"deny": deny}})]
            if effort:
                argv += ["--effort", effort]
            body = (f"Mở xem các ảnh này trong thư mục làm việc trước khi trả lời: {', '.join(names)}\n\n" if names else "") + prompt
            stdin = json.dumps({"event": "user", "message": {"content": body}}) + "\n"
        try:
            p = _run(argv, timeout, input=stdin, cwd=str(work), env=env, started=started)
        except subprocess.TimeoutExpired as ex:
            raise AIError(f"{info['name']} không trả lời sau {timeout // 60} phút") from ex
        text = out_file.read_text("utf-8", "replace") if out_file and out_file.exists() else p.stdout
        agy_err = ""
        if provider == "gemini":
            text, agy_err = _agy_reply(p.stdout)
        if p.returncode != 0 or not text.strip():
            _login_cache.pop(provider, None)
            msg = (agy_err or p.stderr or p.stdout or "").strip().splitlines()
            raise AIError(f"{info['name']} lỗi (mã {p.returncode}): " + " | ".join(msg[-3:])[:300])
        return text.strip()
    finally:
        shutil.rmtree(work, ignore_errors=True)
