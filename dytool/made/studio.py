"""Hàng chờ + chạy việc tạo video tự tạo. Dữ liệu RIÊNG: data/made/<id>/ (meta.json, puzzle.json, video.mp4,
cover.jpg, clips/), cài đặt data/made/settings.json — không đụng bảng videos / pages (luồng reup).

Việc nặng (giọng OmniVoice trên GPU + FFmpeg) giữ khoá `worker._busy` như mọi việc nặng khác (1 GPU), hiện ở thanh
tiến trình chung (progress.begin kind "made"), bấm Dừng được.
"""
from __future__ import annotations

import json
import subprocess
import random
import re
import shutil
import threading
import time
from pathlib import Path

from . import brands, chat, formats, hyper, ideas, puzzles, render, script
from .batch import Batches
from .project import MadeError, Projects

ID_RE = re.compile(r"^m\d{8}-\d{6}-[0-9a-f]{3}$")
RATE = 4.7                 # âm tiết / giây — 4,3 làm giọng kéo dãn chỗ nghỉ tới ~1 s giữa câu
DEFAULT_VOICE = {"name": "dy-made-nu", "instruct": "female, young adult, moderate pitch", "seed": 21}
DEFAULTS = {"voice": "", "watermark": "", "tags": script.DEFAULT_TAGS, "sfx": True, "think": 3,
            "outro_text": "Bình luận đáp án của bạn nhé!",
            "subs": True,                                    # phụ đề (Video theo mô tả)
            "math_fps": 30, "math_mistake": True}        # Giải toán hoạt họa: khung / giây, bước sai cố ý
STAGES = [("Sinh đề", ("sinh đề",)), ("Caption", ("caption",)), ("Giọng đọc", ("giọng", "đọc câu")),
          ("Dựng video", ("dựng",)), ("Cover", ("cover",))]



def _trim(f: Path) -> None:
    """Cắt lặng đầu / cuối đoạn đọc (model để ~0,25 s đầu + ~0,16 s cuối), chừa 0,04 s đầu / 0,08 s cuối cho tự nhiên."""
    tmp = f.with_suffix(".t.wav")
    af = ("silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.04,"
          "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-af", af, str(tmp)], capture_output=True)
    if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 2000:
        tmp.replace(f)
    else:
        tmp.unlink(missing_ok=True)


class Studio(Projects, Batches):
    def __init__(self, data: Path, cfg: dict, worker, store=None):
        self.root = Path(data) / "made"
        self.root.mkdir(parents=True, exist_ok=True)
        self.cfg, self.worker, self.store = cfg, worker, store
        self._lock = threading.Lock()
        self._gate, self._chat_lock = threading.RLock(), threading.RLock()      # dự án (project.py): nhận việc / ghi trò chuyện
        self._thread: threading.Thread | None = None
        self.current = ""
        self.ideas = ideas.Ideas(self.root)
        self.chats = chat.Chats(self.root, self.ideas)
        self.brands = brands.Brands(self.root, self.settings())
        from . import product
        self.products = product.Templates(self.root)              # mẫu quảng cáo quần áo (product.py)
        self._recover()
        self._batch_repair()
        t = threading.Timer(20, hyper.ensure_shell)              # trình duyệt dựng hình riêng (tải 1 lần, nền)
        t.daemon = True
        t.start()
        if any(m.get("status") == "queued" for m in self.items()):      # còn việc chờ từ lần mở trước (vd. lô bài toán dở)
            self.kick()

    # ---------------------------------------------------------------- dữ liệu

    def settings(self) -> dict:
        try:
            s = json.loads((self.root / "settings.json").read_text("utf-8-sig"))
        except (OSError, ValueError):
            s = {}
        return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}

    def save_settings(self, **kw) -> dict:
        s = self.settings()
        for k, v in kw.items():
            if k not in DEFAULTS:
                continue
            if isinstance(DEFAULTS[k], bool):
                v = bool(v)
            elif k == "math_fps":
                v = 60 if str(v) == "60" else 30
            elif isinstance(DEFAULTS[k], int):
                v = max(0, min(6, int(v or 0)))
            else:
                v = " ".join(str(v or "").split())[:300]
            s[k] = v
        (self.root / "settings.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
        return s

    def brand_of(self, m: dict) -> dict:
        """Bộ nhận diện của dự án: bản sao lúc tạo; dự án tạo trước khi có bộ nhận diện = cấu hình cũ (legacy)."""
        return m.get("brand") or self.brands.legacy()

    def cfg_of(self, m: dict) -> dict:
        """Cài đặt kỹ thuật chung + bộ nhận diện của dự án (giọng, chữ in mờ, câu kết, hashtag, màu nhấn)."""
        b = self.brand_of(m)
        return {**self.settings(), **{k: b.get(k, "") for k in ("voice", "watermark", "outro_text", "tags", "accent")}}

    def dir(self, vid: str) -> Path:
        if not ID_RE.match(vid or ""):
            raise MadeError("Mã video không hợp lệ")
        return self.root / vid

    def meta(self, vid: str) -> dict | None:
        try:
            return json.loads((self.dir(vid) / "meta.json").read_text("utf-8"))
        except (OSError, ValueError, MadeError):
            return None

    def _write(self, vid: str, **kw) -> dict:
        with self._lock:
            m = self.meta(vid) or {"id": vid}
            m.update(kw, updated=time.time())
            (self.dir(vid) / "meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
            return m

    def items(self) -> list[dict]:
        out = []
        for d in self.root.iterdir():
            if d.is_dir() and ID_RE.match(d.name):
                m = self.meta(d.name)
                if m:
                    out.append(m)
        return sorted(out, key=lambda m: m.get("created", 0), reverse=True)

    def _recover(self) -> None:
        for m in self.items():
            if (m.get("export") or {}).get("state") in ("queued", "running"):    # app tắt lúc chờ / đang xuất MP4: bấm lại
                self._write(m["id"], export=None)
            if m.get("status") == "running":           # app tắt giữa lúc tạo
                self._write(m["id"], **self._failed(m["id"], m, "App bị tắt giữa lúc tạo"))
            elif m.get("status") == "writing":
                self._say(m["id"], role="ai", state="error", text="App bị tắt lúc đang soạn kịch bản.", retry="write")
                self._write(m["id"], status=self.rest(m["id"]), error="App bị tắt lúc đang soạn")
        self._recover_chats()

    def used_keys(self) -> set:
        """Khoá đề đã dùng (tránh 2 video cùng đề). Video cũ (trước khi có nhiều dạng) chỉ có terms."""
        out = set()
        for m in self.items():
            if m.get("key"):
                out.add(m["key"])
            elif m.get("terms"):
                out.add("seq:" + ",".join(map(str, m["terms"])))
        return out

    # ---------------------------------------------------------------- thao tác

    def enqueue(self, count: int = 1, kind: str = "", level: str = "", fmt: str = "seq", idea: dict | None = None,
                trap: str = "", script_: dict | None = None, style: str = "", brand: dict | None = None, batch: str = "",
                start: bool = True) -> list[str]:
        """Thêm video vào hàng chờ. idea = ý tưởng (ideas.py): lấy dạng / kiểu / độ khó / chủ đề / câu mở từ đó."""
        count = max(1, min(20, int(count or 1)))
        if idea:
            if idea.get("format") not in formats.FORMATS:
                raise MadeError("Ý tưởng này thuộc dạng chưa có — chưa dựng được video")
            fmt, kind, level = idea["format"], idea.get("kind", ""), idea.get("level", "")
        fmt = fmt if fmt in formats.FORMATS else "seq"
        from .algebra import topics as _tp
        kind = kind if kind in formats.FORMATS[fmt]["kinds"] or (fmt == "algebra" and kind in _tp.GROUP_ALL) else ""
        if script_ is not None:                  # kịch bản đã duyệt (màn duyệt Giải toán hoạt họa): đúng 1 video
            count = 1
        ids = []
        for _ in range(count):
            vid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
            while (self.root / vid).exists():
                vid = vid[:-3] + f"{random.randrange(4096):03x}"
            (self.root / vid).mkdir()
            self._write(vid, id=vid, created=time.time() + len(ids) * 1e-3, status="queued", format=fmt,
                        kind=kind, level=level if level in puzzles.LEVELS else "",
                        idea=({k: idea.get(k) for k in ("id", "title", "hook", "theme")} if idea else None),
                        trap=trap if fmt == "algebra" else "", reviewed=script_ is not None,
                        style=style if fmt == "algebra" and style in ("", "spot", "mix") else "", brand=brand or self.brands.snap(),
                        **({"batch": batch} if batch else {}))
            if script_ is not None:
                (self.root / vid / "script.json").write_text(json.dumps(script_, ensure_ascii=False, indent=1),
                                                             "utf-8")
            ids.append(vid)
        if start:
            self.kick()
        return ids

    def set_brand(self, vid: str, bid: str) -> int:
        """Đổi bộ nhận diện của dự án rồi dựng lại cho khớp. Lô: áp cho mọi bài, dựng lại bài đã xong / lỗi. -> số video dựng lại."""
        with self._gate:
            return self._set_brand(vid, bid)

    def _set_brand(self, vid: str, bid: str) -> int:
        m = self.meta(vid)
        if not m:
            raise MadeError("Không thấy dự án này")
        b = self.brands.snap(bid)
        if m.get("format") == "batch":
            kids = [k for r in m.get("rows") or [] for k in r[-1:]]
            if any((self.meta(k) or {}).get("status") == "running" for k in kids):
                raise MadeError("Đang dựng 1 bài trong lô — chờ xong hoặc bấm Dừng")
            self._write(vid, brand=b)
            n = 0
            for k in kids:
                km = self.meta(k) or {}
                self._write(k, brand=b)
                if km.get("status") in ("done", "error"):
                    self.redo(k)
                    n += 1
            return n
        if m.get("format") == "hyper":
            self._hyper(vid)
            self._write(vid, brand=b)
            if self.has_video(vid):
                self.hyper_build(vid)
                return 1
            return 0
        if m.get("status") in ("queued", "running"):
            raise MadeError("Video này đang chờ / đang dựng")
        self._write(vid, brand=b)
        self.redo(vid)
        return 1

    def redo(self, vid: str) -> None:
        m = self.meta(vid)
        if m and m.get("format") == "hyper":                 # vẽ lại từ đầu theo kịch bản đang có
            return self.hyper_build(vid, fresh=True)
        if not m or m.get("status") in ("queued", "running"):
            raise MadeError("Video này đang chờ / đang tạo")
        keep = {k: m.get(k) for k in ("id", "created", "format", "kind", "level", "idea", "trap", "reviewed", "brand", "batch", "style")}
        d = self.dir(vid)
        for f in d.iterdir():
            if f.name == "script.json" and m.get("reviewed"):      # kịch bản đã duyệt: dựng lại đúng kịch bản đó
                continue
            shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
        self._write(vid, **keep, status="queued", same=m.get("puzzle_seed"))
        self.kick()

    def delete(self, vid: str) -> None:
        if (self.meta(vid) or {}).get("format") == "batch":
            with self._gate:
                return self.batch_delete(vid)
        with self._gate:
            m = self.meta(vid)
            if m and m.get("batch"):
                if m.get("status") == "running":
                    raise MadeError("Đang làm video này — bấm Dừng trước")
                self.batch_forget(vid, m["batch"])
            if m and (m.get("status") == "running" or (m.get("export") or {}).get("state") == "running"):
                raise MadeError("Đang làm video này — bấm Dừng trước")
            shutil.rmtree(self.dir(vid), ignore_errors=True)

    def set_caption(self, vid: str, text: str) -> None:
        if not self.meta(vid):
            raise MadeError("Không thấy video")
        self._write(vid, caption=str(text or "")[:2200])
        sc = self.hyper_script(vid) if self.meta(vid).get("format") == "hyper" else None
        if sc:                                   # caption nằm cả trong kịch bản: lần lưu kịch bản sau không ghi đè bản vừa sửa
            sc["caption"] = " ".join(str(text or "").split())[:600]
            (self.dir(vid) / "script.json").write_text(json.dumps(sc, ensure_ascii=False, indent=1), "utf-8")

    def busy(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def kick(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, daemon=True, name="made-runner")
            self._thread.start()

    def _loop(self) -> None:
        from .. import progress
        while True:
            queued = [m for m in self.items() if m.get("status") == "queued" or (m.get("export") or {}).get("state") == "queued"]
            if not queued:
                return
            m = queued[-1]                         # cũ nhất trước
            vid = m["id"]
            if (m.get("export") or {}).get("state") == "queued":
                if self._run_export(vid):
                    continue
                return
            with self.worker._busy:
                with self._gate:                       # cùng khoá với đổi bộ nhận diện / thao tác lô: nhận việc không chen giữa
                    m = self.meta(vid) or {}
                    if m.get("status") != "queued":     # bị xoá trong lúc chờ
                        continue
                    self._write(vid, status="running", error="", started=time.time())
                progress.begin("made", "Tạo video tự tạo", "Video tự tạo", vid, "")
                progress.plan((hyper.PRODUCT_STAGES if (m.get("ask") or {}).get("product") else hyper.DATA_STAGES if (m.get("ask") or {}).get("data") else hyper.STAGES) if m.get("format") == "hyper" else STAGES)
                self.current = vid
                stop = False
                try:
                    self._make(vid, m)
                    self._write(vid, status="done", finished=time.time())
                    self._log(f"Đã tạo video {vid}")
                except progress.Cancelled:
                    self._write(vid, **self._failed(vid, m, "Đã dừng"))
                    stop = True
                except Exception as e:      # noqa: BLE001
                    err = str(e)[:300] or type(e).__name__
                    self._write(vid, **self._failed(vid, m, err))
                    self._log(f"Tạo video {vid} lỗi: {err}", "error")
                finally:
                    self.current = ""
                    progress.end()
            if stop:                                # Dừng = dừng cả hàng chờ (bấm Tạo để chạy tiếp)
                return

    def _run_export(self, vid: str) -> bool:
        """Xuất MP4 1 bản (project.Projects._export). -> False = bấm Dừng (dừng cả hàng chờ)."""
        from .. import progress
        with self.worker._busy:
            with self._gate:                                # cùng khoá với delete(): không xoá thư mục đúng lúc nhận việc
                m = self.meta(vid) or {}
                e = m.get("export") or {}
                if e.get("state") != "queued":              # bị xoá / bỏ trong lúc chờ
                    return True
                e = {**e, "state": "running", "started": time.time()}
                self._write(vid, export=e)

            def still() -> bool:
                return ((self.meta(vid) or {}).get("export") or {}).get("id") == e.get("id")
            progress.begin("made", "Xuất MP4", "Video tự tạo", vid, "")
            progress.plan(hyper.EXPORT_STAGES)
            self.current = vid
            try:
                self._export(vid, {**(self.meta(vid) or {}), "export": e})
                self._log(f"Đã xuất MP4 {vid}")
                return True
            except progress.Cancelled:
                if still():
                    self._write(vid, export=None)
                self._say(vid, role="ai", text="Đã dừng xuất MP4.")
                return False
            except Exception as e2:      # noqa: BLE001
                err = str(e2)[:300] or type(e2).__name__
                if still():
                    self._write(vid, export={**e, "state": "error", "err": err})
                self._say(vid, role="ai", state="error", text=f"Chưa xuất được MP4: {err}")
                self._log(f"Xuất MP4 {vid} lỗi: {err}", "error")
                return True
            finally:
                self.current = ""
                progress.end()

    def _failed(self, vid: str, m: dict, err: str) -> dict:
        """Video theo mô tả: sửa / dựng lại hỏng thì bản đã có vẫn xem được (Xong + lời báo)."""
        if m.get("format") != "hyper":
            return {"status": "error", "error": err}
        self._say(vid, role="ai", state="error", text="Đã dừng." if err == "Đã dừng" else f"Chưa dựng được video: {err}", retry="build")
        return {"status": "done" if self.has_video(vid) else "error", "error": err}

    def _log(self, msg: str, level: str = "info") -> None:
        if self.store:
            try:
                self.store.log(f"[Video tự tạo] {msg}", level)
            except Exception:       # noqa: BLE001
                pass

    # ---------------------------------------------------------------- tạo 1 video

    def _make(self, vid: str, m: dict) -> None:
        if m.get("format") == "hyper":
            return self._make_hyper(vid, m)
        if m.get("format") == "algebra":
            return self._make_algebra(vid, m)
        from .. import dub, phrasing, progress
        from ..autoio import _ensure_server
        from ..vi_numbers import spoken
        s = self.cfg_of(m)
        brands.use_accent(s["accent"])
        d = self.dir(vid)
        progress.step("Sinh đề")
        seed = m.get("same") or random.randrange(1 << 30)
        idea = m.get("idea") or None
        p = formats.make(m.get("format") or "seq", m.get("kind") or "", m.get("level") or "", seed=seed,
                         avoid=None if m.get("same") else self.used_keys(), theme=(idea or {}).get("theme"))
        if idea and idea.get("hook") and not re.search(r"\d", idea["hook"]):
            say0 = p["steps"][0]["say"]                   # câu mở của ý tưởng (không có số) thay câu mở mẫu
            hook = next((h for h in formats.W_HOOKS if say0.startswith(h)), None)
            p["steps"][0]["say"] = idea["hook"].strip() + say0[len(hook):] if hook else idea["hook"]
        script.engage(p, random.Random(seed), s["think"], keep_open=bool(idea and idea.get("hook")))
        formats.verify(p)
        q = next((e for e in p["els"] if e.get("zone") == "q"), None)
        summary = (", ".join(map(str, p["terms"][:-1])) + ", ?") if p.get("terms") else (
            p.get("cover_q") or (q or {}).get("text") or "")
        self._write(vid, puzzle_seed=seed, format=p.get("format", "seq"), kind=p["kind"], name=p["name"],
                    level=p["level"], terms=p.get("terms"), answer=p["answer"], rule=p["rule"], key=p["key"],
                    summary=str(summary)[:120])
        progress.step("Viết caption")
        cap = script.caption(p, s["tags"], idea)
        (d / "puzzle.json").write_text(json.dumps(p, ensure_ascii=False, indent=1), "utf-8")
        self._write(vid, caption=cap)

        progress.step("Bật giọng nói")
        dcfg = dict(self.cfg.get("edit", {}).get("dub", {}) or {})
        if not _ensure_server(dcfg):
            raise MadeError("Máy chủ giọng nói không bật được — xem trang Giọng nói")
        vs = dub.VoiceStudio(dcfg)
        clips = d / "clips"
        clips.mkdir(exist_ok=True)
        spec = {"name": s["voice"], "fixed": True} if s["voice"] else dict(DEFAULT_VOICE)
        voice = vs.ensure_voice(clips, spec)
        durs, files = [], []
        for i, st in enumerate(p["steps"]):
            progress.step(f"Đọc câu {i + 1}/{len(p['steps'])}", st["say"][:60])
            f = clips / f"{i:02d}.wav"
            vs.speak(st["say"], f, phrasing.natural_duration(spoken(st["say"]), RATE), voice, seed=7)
            _trim(f)
            durs.append(dub._duration(f))
            files.append(f)

        progress.step("Dựng video")
        tl = render.timeline(p, durs, think=s["think"])
        render.build_audio(tl, files, d / "audio.wav", sfx=s["sfx"])
        opts = {"watermark": s["watermark"], "outro_text": s["outro_text"]}
        tmp = d / "video.part.mp4"
        render.encode(p, tl, d / "audio.wav", tmp, opts, on_progress=lambda pc: progress.detail(f"{pc}%"))
        tmp.replace(d / "video.mp4")
        progress.step("Làm cover")
        render.cover(p, tl, d / "cover.jpg", {"watermark": s["watermark"]})
        (d / "audio.wav").unlink(missing_ok=True)
        self._write(vid, duration=round(tl["total"], 1),
                    size=(d / "video.mp4").stat().st_size, voice=s["voice"] or "Giọng mặc định")

    def _make_algebra(self, vid: str, m: dict) -> None:
        """Giải toán hoạt họa (docs/math-video-plan.md): kịch bản (đã duyệt / theo mã đề / sinh mới) -> kiểm chứng ->
        biên dịch cảnh MathFX -> giọng + nhịp (mathaudio) -> MP4 (mathvid) -> cover (1 khung lúc đếm ngược)."""
        from .. import progress
        from . import mathaudio, mathcheck, mathtok, mathvid
        from .algebra import linear, solve, topics
        s = self.cfg_of(m)
        d = self.dir(vid)
        progress.step("Sinh đề")
        sf = d / "script.json"
        if sf.is_file():
            sc = json.loads(sf.read_text("utf-8"))
        else:
            level = linear.LEVEL_MAP.get(m.get("level") or "") or random.choice(list(linear.LEVELS))
            used = self.used_keys()
            seed = m.get("same")
            kind = m.get("kind") or random.choice(["", "bpt", "hdt", "pt", "mm", "qe", "qd"])   # Ngẫu nhiên: cả 4 chuyên đề
            for _ in range(30):
                sc = topics.make(kind or None, level, seed=seed, trap=m.get("trap") or None,
                                 mistake=bool(s["math_mistake"]) or m.get("style") == "spot")
                if seed or ("algebra:" + sc["problem"]["math"]) not in used:
                    break
            if m.get("style") == "spot" or (m.get("style") == "mix" and random.random() < 0.5):
                from .algebra import spot
                sc = spot.transform(sc)
        think = int(s["think"] or 0)
        old_cd = sc.setdefault("options", {}).get("countdown") or {}
        sc["options"]["countdown"] = dict(old_cd, on=think > 0, sec=think or 3)   # giữ after / tease (Tìm chỗ sai)
        errs = mathcheck.errors(mathcheck.check_script(sc))
        if errs:
            raise MadeError("Kịch bản sai: " + errs[0]["msg"])
        scene = mathtok.compile_script(sc)
        bad = mathtok.verify_scene(sc, scene)
        if bad:
            raise MadeError("Không biên dịch được cảnh: " + bad[0])
        if s["watermark"]:
            scene["watermark"] = s["watermark"]
        scene["accent"] = s["accent"]
        sf.write_text(json.dumps(sc, ensure_ascii=False, indent=1), "utf-8")
        meta = sc.get("source_meta") or {}
        kind = meta.get("kind") or m.get("kind") or ""
        self._write(vid, kind=kind, name=("Đề có sẵn" if sc.get("mode") == "problem" else formats.FORMATS["algebra"]["kinds"].get(kind, "Phương trình")),
                    level=m.get("level") or {v: k for k, v in linear.LEVEL_MAP.items()}.get(meta.get("level"), ""),
                    answer=solve.pretty(sc["answer_first"].get("text") or sc["answer_first"]["answer"]), rule=topics.TRAPS.get(meta.get("focus_mistake"), ""),
                    key="algebra:" + sc["problem"]["math"], code=meta.get("code") or "", puzzle_seed=meta.get("seed"),
                    summary=solve.pretty(sc["problem"]["math"])[:120])
        progress.step("Viết caption")
        cap = sc.get("caption") or ""
        if s["tags"] and "#" not in cap:
            cap = f"{cap} {s['tags']}".strip()
        self._write(vid, caption=cap)

        progress.step("Bật giọng nói")
        wav = d / "audio.wav"

        def line(n, tot, text):
            progress.step(f"Đọc câu {n + 1}/{tot}", text[:60])
        scene2, tm = mathaudio.build(sc, scene, self.cfg, d / "clips", wav, voice=s["voice"], sfx=s["sfx"],
                                     on_line=line)
        (d / "scene.json").write_text(json.dumps(scene2, ensure_ascii=False), "utf-8")
        progress.step("Dựng video")
        tmp = d / "video.part.mp4"
        info = mathvid.render(scene2, tmp, fps=int(s["math_fps"]), audio=wav,
                              on_progress=lambda pc: progress.detail(f"{pc}%"))
        tmp.replace(d / "video.mp4")
        progress.step("Làm cover")
        mathvid.still(scene2, -1, d / "cover.jpg")
        wav.unlink(missing_ok=True)
        self._write(vid, duration=round(info["duration"], 1), size=(d / "video.mp4").stat().st_size,
                    voice=s["voice"] or "Giọng mặc định")

