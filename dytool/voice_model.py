"""Model giọng nói cho lồng tiếng — tải về data/models/<tên>.

2 bản (cùng kiến trúc OmniVoice, cùng bộ mã âm thanh):
- OMNI: OmniVoice gốc (github.com/k2-fsa/OmniVoice, Apache-2.0) — mặc định, bắt buộc.
- G: G-OmniVoice (huggingface.co/g-group-ai-lab/g-omnivoice, Apache-2.0; bộ mã âm thanh Higgs Audio 2 giống bản gốc)
  — tinh chỉnh cho tiếng Việt, tuỳ chọn (người dùng 2026-12-12: "mặc định OmniVoice, thêm lựa chọn tải G-OmniVoice").
  Kho model bị khoá: tài khoản Hugging Face phải bấm đồng ý điều khoản + token (hf_token).

Ghim đúng 1 bản trên Hugging Face (revision) và kiểm tra từng file: file lớn (LFS) theo SHA256, file nhỏ theo mã
blob git (SHA1) — sai là xoá, không dùng. File đã có ở chỗ khác trên máy (app VoiceStudio cũ, bộ nhớ đệm Hugging Face,
bản OmniVoice gốc cho file giống hệt) -> liên kết cứng (không tốn thêm ổ đĩa) thay vì tải lại. Tiến độ ghi ra
data/voice_model*.json cho giao diện."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
_DATA = ROOT / "data"


class ModelError(RuntimeError):
    pass


class Model:
    def __init__(self, key: str, name: str, repo: str, revision: str, files: tuple, gated: bool = False):
        self.key, self.name, self.repo, self.revision, self.files, self.gated = key, name, repo, revision, files, gated
        self.dir = _DATA / "models" / key
        self.state_file = _DATA / ("voice_model.json" if key == "omnivoice" else f"voice_model_{key}.json")
        self.total = sum(f[1] for f in files)
        self._ready = self.dir / ".ready"
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ---------------- trạng thái ----------------

    def ready(self) -> bool:
        try:    # file đánh dấu đang được ghi / bị khoá -> coi là chưa sẵn sàng, không làm lỗi trang
            return (self._ready.exists() and self._ready.read_text("utf-8").strip() == self.revision
                    and all((self.dir / p).is_file() and (self.dir / p).stat().st_size == n for p, n, _ in self.files))
        except OSError:
            return False

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def state(self) -> dict:
        """{'phase': 'ready'|'missing'|'downloading'|'verifying'|'error', 'done', 'total', 'error', 'code'}."""
        if self.ready():
            return {"phase": "ready", "done": self.total, "total": self.total}
        try:
            s = json.loads(self.state_file.read_text("utf-8"))
            if s.get("phase") in ("downloading", "verifying") and not self.busy() \
                    and time.time() - float(s.get("at", 0)) > 30:
                s["phase"] = "missing"            # tiến trình tải lần trước đã thoát giữa chừng
            return s
        except (OSError, ValueError):
            return {"phase": "missing", "done": 0, "total": self.total}

    def _put(self, **kw) -> None:
        kw.setdefault("total", self.total)
        kw["at"] = time.time()
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(kw, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.state_file)
        except OSError:
            pass

    # ---------------- tải ----------------

    def _sources(self) -> list[Path]:
        """Thư mục có thể có sẵn file giống hệt (liên kết cứng thay vì tải)."""
        out = []
        if self is OMNI:
            snap = _vs_snapshot()
            if snap:
                out.append(snap)
        else:
            out.append(OMNI.dir)               # bộ mã âm thanh, tokenizer giống hệt bản gốc
        for hub in _hf_hubs():
            snap = hub / f"models--{self.repo.replace('/', '--')}" / "snapshots" / self.revision
            if snap.is_dir():
                out.append(snap)
        return out

    def ensure(self, progress=None) -> Path:
        """Có model (đủ file, đúng mã băm) trong self.dir; chưa có thì liên kết cứng từ chỗ có sẵn hoặc tải.
        progress(done, total) tuỳ chọn. Lỗi -> ModelError (lời nhắn tiếng Việt)."""
        if self.ready():
            return self.dir
        with self._lock:
            if self.ready():
                return self.dir
            self.dir.mkdir(parents=True, exist_ok=True)
            self._ready.unlink(missing_ok=True)
            srcs = self._sources()
            done = 0
            report = progress or (lambda d, t: None)
            try:
                if self.gated:
                    self._check_access()
                for rel, size, want in self.files:
                    dest = self.dir / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.is_file() and dest.stat().st_size == size and _digest(dest, want):
                        done += size
                        continue
                    dest.unlink(missing_ok=True)
                    if self._link(rel, size, want, dest, srcs, done):
                        done += size
                        report(done, self.total)
                        continue
                    done = self._download(rel, size, want, dest, done, report)
            except ModelError as e:
                self._put(phase="error", done=done, error=str(e), code=getattr(e, "code", ""))
                raise
            except Exception as e:
                self._put(phase="error", done=done, error=f"{type(e).__name__}: {e}")
                raise ModelError(f"Không tải được {self.name}: {e}") from e
            self._ready.write_text(self.revision, "utf-8")
            self._put(phase="ready", done=self.total)
            return self.dir

    def _link(self, rel, size, want, dest: Path, srcs: list[Path], done: int) -> bool:
        for s in srcs:
            src = s / rel
            if not (src.is_file() and src.stat().st_size == size):
                continue
            self._put(phase="verifying", done=done, file=rel)
            try:
                os.link(src, dest)            # cùng ổ -> không tốn thêm chỗ
            except OSError:
                shutil.copyfile(src, dest)
            if _digest(dest, want):
                return True
            dest.unlink(missing_ok=True)
        return False

    def _headers(self) -> dict:
        tok = hf_token() if self.gated else ""
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def _check_access(self) -> None:
        """Kho khoá: thử 1 file nhỏ trước để báo đúng lý do (chưa có token / chưa đồng ý điều khoản)."""
        if not hf_token():
            raise _gate_error("token")
        url = f"https://huggingface.co/{self.repo}/resolve/{self.revision}/config.json"
        try:
            r = httpx.get(url, headers=self._headers(), follow_redirects=True, timeout=30)
        except httpx.HTTPError as e:
            raise ModelError(f"Không kết nối được Hugging Face: {e}") from e
        if r.status_code == 401:
            raise _gate_error("token")
        if r.status_code == 403:
            raise _gate_error("terms")
        if r.status_code != 200:
            raise ModelError(f"Hugging Face trả lỗi {r.status_code}")

    def _download(self, rel: str, size: int, want: str, dest: Path, done: int, report) -> int:
        url = f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{rel}"
        part = dest.with_name(dest.name + ".part")
        for attempt in range(4):
            have = part.stat().st_size if part.exists() else 0
            if have > size:
                part.unlink()
                have = 0
            headers = {**self._headers(), **({"Range": f"bytes={have}-"} if have else {})}
            try:
                with httpx.stream("GET", url, headers=headers, follow_redirects=True,
                                  timeout=httpx.Timeout(60, connect=20)) as r:
                    if r.status_code == 200 and have:          # máy chủ không cho tải tiếp -> tải lại từ đầu
                        have = 0
                    elif r.status_code in (401, 403) and self.gated:
                        raise _gate_error("token" if r.status_code == 401 else "terms")
                    elif r.status_code not in (200, 206):
                        raise ModelError(f"Hugging Face trả lỗi {r.status_code} khi tải {rel}")
                    last = 0.0
                    with open(part, "ab" if have else "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                            have += len(chunk)
                            if time.time() - last > 0.5:
                                last = time.time()
                                self._put(phase="downloading", done=done + have, file=rel)
                                report(done + have, self.total)
                if have == size:
                    break
            except (httpx.HTTPError, OSError) as e:
                if attempt == 3:
                    raise ModelError(f"Mạng lỗi khi tải {rel}: {e} — thử lại sau") from e
                time.sleep(3 * (attempt + 1))
        self._put(phase="verifying", done=done + size, file=rel)
        if part.stat().st_size != size or not _digest(part, want):
            part.unlink(missing_ok=True)
            raise ModelError(f"File {rel} tải về không khớp mã băm — đã xoá, thử tải lại")
        os.replace(part, dest)
        return done + size

    def ensure_background(self) -> None:
        """Tải ở luồng nền (mở app / bấm nút). Đang tải thì thôi."""
        if self.ready() or self.busy():
            return

        def run():
            try:
                if self is not OMNI:
                    OMNI.ensure()              # file chung lấy từ bản gốc
                self.ensure()
            except Exception as e:             # đã ghi vào state_file
                print(f"Tải {self.name} lỗi: {e}", flush=True)
        self._put(phase="downloading", done=0)
        self._thread = threading.Thread(target=run, daemon=True, name=f"voice-model-{self.key}")
        self._thread.start()

    def remove(self) -> None:
        """Xoá bản đã tải (chỉ bản tuỳ chọn)."""
        if self is OMNI or self.busy():
            return
        shutil.rmtree(self.dir, ignore_errors=True)
        self.state_file.unlink(missing_ok=True)


def _gate_error(code: str) -> ModelError:
    e = ModelError("Chưa có token Hugging Face" if code == "token"
                   else "Tài khoản Hugging Face chưa được cấp quyền model này — bấm đồng ý điều khoản trên trang model")
    e.code = code
    return e


def _digest(path: Path, want: str) -> bool:
    kind, hexd = want.split(":", 1)
    if kind == "sha256":
        h = hashlib.sha256()
    else:                                     # mã blob git = sha1("blob <cỡ>\0" + nội dung)
        h = hashlib.sha1()
        h.update(f"blob {path.stat().st_size}\0".encode())
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == hexd


def _vs_snapshot() -> Path | None:
    """Bản model app VoiceStudio đã tải (cùng revision OmniVoice gốc) trên máy này, hoặc None."""
    roots = [Path(r"C:\VoiceStudio\runtime\VoiceStudio")]
    try:
        loc = json.loads((Path(os.environ.get("APPDATA", "")) / "VoiceStudio" / "runtime-location.json")
                         .read_text("utf-8-sig"))
        if isinstance(loc.get("root"), str) and loc["root"].strip():
            roots.insert(0, Path(loc["root"].strip()))
    except (OSError, ValueError, AttributeError):
        pass
    for r in roots:
        snap = r / "models" / "models--k2-fsa--OmniVoice" / "snapshots" / REVISION
        if (snap / "model.safetensors").exists():
            return snap
    return None


def _hf_homes() -> list[Path]:
    """Thư mục Hugging Face có thể có token / bộ nhớ đệm: HF_HOME của dytool (bản cài: trong thư mục cài) + của
    người dùng (lệnh `hf auth login` chạy ngoài dytool ghi vào ~/.cache/huggingface)."""
    out = []
    if os.environ.get("HF_HOME"):
        out.append(Path(os.environ["HF_HOME"]))
    out.append(Path.home() / ".cache" / "huggingface")
    return list(dict.fromkeys(out))


def _hf_hubs() -> list[Path]:
    return [h / "hub" for h in _hf_homes()]


# ---------------- token Hugging Face (chỉ cho kho bị khoá) ----------------

_TOKEN_FILE = _DATA / "huggingface.json"


def hf_token() -> str:
    """Token người dùng dán ở dytool > biến HF_TOKEN > token của lệnh `hf auth login`."""
    try:
        t = json.loads(_TOKEN_FILE.read_text("utf-8-sig")).get("token")
        if isinstance(t, str) and t.strip():
            return t.strip()
    except (OSError, ValueError, AttributeError):
        pass
    if os.environ.get("HF_TOKEN", "").strip():
        return os.environ["HF_TOKEN"].strip()
    try:        # token lưu bằng huggingface_hub (đăng nhập trong dytool / `hf auth login`), tự làm mới token OAuth
        from huggingface_hub import get_token
        t = get_token()
        if t:
            return t
    except Exception:
        pass
    for h in _hf_homes():
        try:
            t = (h / "token").read_text("utf-8").strip()
            if t:
                return t
        except OSError:
            pass
    return ""


def set_hf_token(token: str) -> None:
    token = token.strip()
    _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not token:
        _TOKEN_FILE.unlink(missing_ok=True)
        return
    tmp = _TOKEN_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"token": token}), "utf-8")
    os.replace(tmp, _TOKEN_FILE)


# ---------------- các bản ----------------

REPO = "k2-fsa/OmniVoice"
# Bản có sẵn audio_tokenizer bên trong (bản main mới hơn bỏ thư mục này -> phải tải thêm repo khác)
REVISION = "c5fdb5ccb189668d56333f77ba2629f4cd7535f4"
# (đường dẫn, cỡ, "sha256:…" cho file LFS | "git:…" mã blob git)
_TOK = (
    ("chat_template.jinja", 4168, "git:01be9b307daa2d425f7c168c9fb145a286e0afb4"),
    ("tokenizer.json", 11423986, "sha256:408f669b7e2b045fdf54201d815bd364e6667dbd845115da81239c40bc6dcfd1"),
    ("audio_tokenizer/config.json", 2531, "git:3f9e5ee43d2134dfdc1e38055fbcb24a18af1635"),
    ("audio_tokenizer/preprocessor_config.json", 206, "git:aa7431e986f9e13157c60e04be8f52501b718254"),
    ("audio_tokenizer/LICENSE", 9171, "git:000139f87ffdc03106fc422a3bd3cebebb9808b3"),
    ("audio_tokenizer/model.safetensors", 805665628,
     "sha256:fe7c5e8785e0a05833e1bfc3e002ec7f55af21e306b2e7154a448c1f54ccfb0d"),
)
FILES = (
    ("config.json", 2238, "git:dd518e816a5c4c8eba90820bb7efa49ceafbe223"),
    ("tokenizer_config.json", 533, "git:a7fb6f8558cce2a23d4cbb186a4a740bd2d9d481"),
    *_TOK,
    ("model.safetensors", 2450344112, "sha256:730839316de585f4c8298ec0e1712efc10fb19c6fa4e36eb741cb8d51ebcf6aa"),
)
OMNI = Model("omnivoice", "OmniVoice", REPO, REVISION, FILES)
G = Model("g-omnivoice", "G-OmniVoice", "g-group-ai-lab/g-omnivoice", "f2b73211e57db389d81ab817987f90c02e0898ba", (
    ("config.json", 2238, "git:9f4338ea752eac32d62934080f98e01122838079"),
    ("tokenizer_config.json", 562, "git:4310af8dce4dcbf6aefe4d020b11f743557619d3"),
    *_TOK,
    ("model.safetensors", 2450344144, "sha256:182bc2ac8143ac7d0536854c5e66219d9f74a1062e002c6b8376a0bd34df7a2b"),
), gated=True)
MODELS = {m.key: m for m in (OMNI, G)}

# tên cũ (mã khác dùng)
MODEL_DIR, STATE, TOTAL = OMNI.dir, OMNI.state_file, OMNI.total
ready, state, ensure, ensure_background = OMNI.ready, OMNI.state, OMNI.ensure, OMNI.ensure_background


# ---------------- bản đang chọn ----------------

_CHOICE = _DATA / "voice" / "model.json"


def choice() -> str:
    """Bản người dùng chọn (Giọng nói › Máy chủ), mặc định OmniVoice gốc."""
    try:
        k = json.loads(_CHOICE.read_text("utf-8-sig")).get("model")
    except (OSError, ValueError, AttributeError):
        k = None
    return k if k in MODELS else OMNI.key


def set_choice(key: str) -> None:
    if key not in MODELS:
        raise ValueError(key)
    _CHOICE.parent.mkdir(parents=True, exist_ok=True)
    tmp = _CHOICE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"model": key}), "utf-8")
    os.replace(tmp, _CHOICE)


def active() -> Model:
    """Bản máy chủ giọng nói nạp: bản đã chọn nếu đã tải đủ, không thì OmniVoice gốc."""
    m = MODELS[choice()]
    return m if m is OMNI or m.ready() else OMNI


def main() -> None:
    """`python -m dytool.voice_model [--machine]` — bước tải model của trình cài (chỉ bản gốc). Thường: in tiến độ
    từng 5%. --machine (cửa sổ cài dytool-Setup.exe): in "@@p|đã tải|tổng|tên" tối đa ~2 lần / giây."""
    import sys
    machine = "--machine" in sys.argv[1:]
    step, last = [-1], [0.0]
    if _vs_snapshot() and not ready():
        print("Dùng lại model của app VoiceStudio có sẵn trên máy (không tải lại)", flush=True)

    def show(d, t):
        if machine:
            if time.time() - last[0] >= 0.5 or d >= t:
                last[0] = time.time()
                print(f"@@p|{d}|{t}|OmniVoice (huggingface.co/{REPO})", flush=True)
            return
        p = int(d * 100 / t) // 5 * 5
        if p != step[0]:
            step[0] = p
            print(f"  model giong noi: {p}%", flush=True)
    ensure(show)
    print("Model giọng nói đã kiểm tra mã băm" if machine else "  model giong noi: xong", flush=True)


if __name__ == "__main__":
    main()
