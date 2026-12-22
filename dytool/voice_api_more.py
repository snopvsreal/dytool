"""API giọng nói đợt 2 (người dùng 2026-12-23): đọc hàng loạt / nhiều giọng, đổi giọng, tách giọng khỏi nhạc; đợt 3: lồng tiếng video. Đều là việc nền
(voice_api_jobs.py); `More` là phần trộn vào voice_api.VoiceApi, dùng chung cho đường dẫn HTTP và MCP (voice_api_mcp.py).

Hàng loạt: <việc>/plan.json (đã chốt giọng, seed từng câu) + items/001.<đuôi> · 001.json · 001.srt · 001.raw (PCM đã xử lý, để ghép). Trạng
thái từng câu nằm trong job.json `items`. Câu lỗi không hỏng câu khác; Thử lại chỉ đọc câu lỗi rồi ghép / đóng gói lại.
Đổi giọng: (tách nhạc) -> Whisper -> đọc lại từng câu vừa đúng thời lượng câu gốc -> đặt đúng mốc -> trộn. Cắt ngang được sau mỗi câu.
Tách giọng: Demucs theo khúc SEP_S giây, chồng OVER_S giây rồi hoà vào nhau: huỷ được giữa 2 khúc, yêu cầu gấp chen được, không ngốn RAM.
Lồng tiếng: Worker.edit_file (luồng edit của app, giữ khoá việc nặng, chạy lâu) chạy ở luồng phụ; luồng của API đứng canh, vẫn làm yêu cầu gấp."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from .voice_api_jobs import write_json

MAX_ITEMS = 500
MAX_SEP_S = 30 * 60             # tách nhạc: WAV 44,1 kHz tạm ~10 MB / phút x 3
SEP_S, OVER_S, SEP_TAIL = 120, 1, 15
SEP_SR = 44100
MAX_VIDEO, MAX_VIDEO_S = 500 * 1024 * 1024, 30 * 60
ITEM_KEYS = ("voice", "speed", "seed", "pace", "language")
BATCH_KEYS = {"items", "model", "response_format", "timestamps", "merge", "gap_ms", *ITEM_KEYS}
FILE_FORMATS = ("mp3", "wav", "flac", "opus", "aac")


def probe(src: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(src)], capture_output=True, timeout=60)
    try:
        return float(r.stdout.decode().strip() or 0)
    except ValueError:
        return 0.0


def sep_parts(total: int, sr: int = SEP_SR) -> list[tuple[int, int]]:
    """Các khúc (đầu, cuối) theo mẫu; khúc sau chồng lên OVER_S giây cuối của khúc trước, khúc cuối không ngắn quá."""
    out, a, step, over = [], 0, SEP_S * sr, OVER_S * sr
    while total - a > step + SEP_TAIL * sr:
        out.append((a, a + step + over))
        a += step
    return out + [(a, total)]


class More:
    # ---------------------------------------------------------------- nhận việc (HTTP + MCP)
    def give_speech(self, key: dict, b: dict, row: dict, idem: str = "", hook: dict | None = None) -> tuple[dict, bool]:
        from .voice_api import MAX_LONG, SR
        p = self.plan(b, row, MAX_LONG)
        req = {**{k: p[k] for k in ("language", "seed", "speed", "format", "style", "pace", "timestamps")}, "voice": p["prof"]["id"],
               "voice_name": row["voice"], "chars": row["chars"]}
        sig = hashlib.sha256(json.dumps(["speech", b], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        # ~12 ký tự / giây; lúc đổi định dạng có cả PCM lẫn file kết quả
        need = int(row["chars"] / 12 / p["speed"] * SR * 2 * (2 if p["format"] in ("wav", "pcm", "flac") else 1.3))
        return self.keep(key, "speech", req, lambda d: write_json(d / "chunks.json", p["chunks"]), need, idem, sig, len(p["chunks"]), hook=hook)

    def give_batch(self, key: dict, b: dict, row: dict, idem: str = "", hook: dict | None = None) -> tuple[dict, bool]:
        from .voice_api import FORMATS, MAX_CHARS, MAX_LONG, SR, Err
        items = b.get("items")
        if not isinstance(items, list) or not items:
            raise Err(400, "Thiếu items: danh sách câu cần đọc", "missing_items", "items")
        if len(items) > MAX_ITEMS:
            raise Err(400, f"items có {len(items)} câu, tối đa {MAX_ITEMS}", "too_many_items", "items")
        for k in ("merge", "timestamps"):
            if b.get(k) is not None and not isinstance(b[k], bool):
                raise Err(400, f"{k} phải là true hoặc false", "invalid_value", k)
        gap = b.get("gap_ms", 400)
        if isinstance(gap, bool) or not isinstance(gap, (int, float)) or not 0 <= gap <= 10_000:
            raise Err(400, "gap_ms phải là số từ 0 tới 10000", "invalid_value", "gap_ms")
        base = {k: b[k] for k in (*ITEM_KEYS, "model", "response_format", "timestamps") if b.get(k) is not None}
        voices, plan, total, seen, names, seed = self.voices(), [], 0, set(), [], random.randrange(2 ** 31)
        for i, x in enumerate(items):
            at = f"items[{i}]"
            if isinstance(x, str):
                x = {"input": x}
            if not isinstance(x, dict):
                raise Err(400, f"{at} phải là chữ hoặc 1 đối tượng có input", "invalid_value", at)
            if odd := set(x) - {"id", "input", *ITEM_KEYS}:
                raise Err(400, f"{at} có tham số lạ: {', '.join(sorted(map(str, odd)))[:100]}", "invalid_value", at)
            iid = str(x.get("id") if x.get("id") is not None else i + 1).strip()[:100]
            if not iid or iid in seen:
                raise Err(400, f"{at}: id trống hoặc trùng", "invalid_value", f"{at}.id")
            seen.add(iid)
            own = {k: x[k] for k in ITEM_KEYS if x.get(k) is not None}
            r: dict = {}
            try:
                p = self.plan({"voice": "default", **base, **own, "input": x.get("input")}, r, MAX_CHARS, voices)
            except Err as e:
                raise Err(e.status, f"{at}: {e.message}", e.code or "", f"{at}.{e.param}" if e.param else at) from e
            if "seed" not in own and "seed" not in base and p["prof"].get("seed") is None:
                p["seed"] = seed                # cả loạt cùng 1 số
            total += r["chars"]
            if r["voice"] not in names:
                names.append(r["voice"])
            plan.append({"id": iid, "chars": r["chars"], "voice": p["prof"]["id"], "voice_name": r["voice"],
                         **{k: p[k] for k in ("chunks", "language", "seed", "speed", "style", "pace")}})
        if total > MAX_LONG:
            raise Err(400, f"Cả loạt dài {total} ký tự, tối đa {MAX_LONG}: chia thành nhiều việc", "string_above_max_length", "items")
        if extra := sorted(set(b) - BATCH_KEYS):
            row["note"] = "Bỏ qua tham số: " + ", ".join(str(x)[:30] for x in extra[:8])
        fmt, merge = b.get("response_format") or "mp3", bool(b.get("merge"))
        row.update(chars=total, voice=", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else ""))
        req = {"format": fmt, "timestamps": bool(b.get("timestamps")), "merge": merge, "gap": gap / 1000, "voice_name": row["voice"], "chars": total}
        sig = hashlib.sha256(json.dumps(["batch", b], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        assert fmt in FORMATS
        raw = sum(p["chars"] / 12 / p["speed"] for p in plan) * SR * 2
        need = int(raw * ((3 if fmt in ("wav", "pcm", "flac") else 0.8) + (3 if merge else 0)) + (len(plan) * gap / 1000 * SR * 2 * 3 if merge else 0) + 1e6)
        view = [{"id": p["id"], "status": "queued", "voice": p["voice_name"], "chars": p["chars"]} for p in plan]

        def fill(d: Path):
            (d / "items").mkdir()
            write_json(d / "plan.json", plan)
        return self.keep(key, "batch", req, fill, need, idem, sig, len(plan), items=view, hook=hook)

    def give_listen(self, key: dict, q: dict, fill, sha: str, idem: str = "", hook: dict | None = None) -> tuple[dict, bool]:
        sig = hashlib.sha256(json.dumps(["transcription", sha, q], sort_keys=True).encode()).hexdigest()
        return self.keep(key, "transcription", q, fill, q["size"], idem, sig, hook=hook)

    def give_file(self, key: dict, kind: str, b: dict, src: Path, sha: str, size: int, fill, row: dict, idem: str = "",
                  hook: dict | None = None) -> tuple[dict, bool]:
        """conversion | isolation | dubbing. b: voice, language, response_format, separate, keep_timing (bool). src = file đã có trên ổ (đo độ dài)."""
        from . import services, voice_brief, vs_api
        from .voice_api import MAX_AUDIO_S, Err
        if kind == "dubbing":
            return self._give_dubbing(key, b, src, sha, size, fill, row, idem, hook)
        fmt = b.get("response_format") or "mp3"
        if fmt not in FILE_FORMATS:
            raise Err(400, f"response_format phải là 1 trong: {', '.join(FILE_FORMATS)}", "invalid_value", "response_format")
        q = {"format": fmt, "size": size, "separate": kind == "isolation" or bool(b.get("separate"))}
        if kind == "conversion":
            prof = self.find_voice(b.get("voice") or "default")
            lang = b.get("language") or None
            if lang and lang not in vs_api.LANG_NAMES:
                raise Err(400, f"Không có ngôn ngữ '{str(lang)[:20]}'", "invalid_language", "language")
            if vs_api._is_local(self.cfg) and not services.vs_model_ready():
                raise Err(503, "Chưa có model giọng nói: tải ở dytool › Giọng nói › Máy chủ", "model_not_ready")
            row["voice"] = prof.get("name") or prof["id"]
            seed = prof.get("seed")
            q.update(voice=prof["id"], voice_name=row["voice"], language=lang, keep_timing=b.get("keep_timing", True) is not False,
                     seed=int(random.randrange(2 ** 31) if seed is None else seed),
                     style=voice_brief.style_for(prof["id"]) or voice_brief.style_for(prof.get("name") or "") or None)
        secs = probe(src)
        most = MAX_SEP_S if q["separate"] else MAX_AUDIO_S
        if secs > most:
            raise Err(400, f"File dài {secs / 60:.0f} phút, tối đa {most // 60} phút", "audio_too_long", "file")
        need = size + int((secs or most) * (SEP_SR * 4 * 5 if q["separate"] else 48_000 * 3))
        sig = hashlib.sha256(json.dumps([kind, sha, fmt, *(str(b.get(k)) for k in ("voice", "language", "separate", "keep_timing"))]).encode()).hexdigest()
        return self.keep(key, kind, q, fill, need, idem, sig, hook=hook)

    def _give_dubbing(self, key: dict, b: dict, src: Path, sha: str, size: int, fill, row: dict, idem: str, hook: dict | None) -> tuple[dict, bool]:
        from . import services
        from .voice_api import Err
        if not self.dub_file:
            raise Err(503, "Lồng tiếng chỉ chạy khi app dytool đang mở", "unavailable")
        if (mode := b.get("original_audio") or "under") not in ("under", "replace"):
            raise Err(400, "original_audio phải là under (giữ nhỏ phía sau) hoặc replace (bỏ hẳn)", "invalid_value", "original_audio")
        if size > MAX_VIDEO:
            raise Err(400, "File quá 500 MB", "file_too_large", "file")
        if not services.vs_model_ready():
            raise Err(503, "Chưa có model giọng nói: tải ở dytool › Giọng nói › Máy chủ", "model_not_ready")
        voices, names = self.voices(), []
        q = {"format": "mp4", "size": size, "subtitles": b.get("subtitles", True) is not False, "original_audio": mode, "voice_name": ""}
        for k in ("voice_male", "voice_female"):
            p = self.find_voice(b[k], voices) if b.get(k) else None
            q[k] = p["id"] if p else ""
            if p:
                names.append(p.get("name") or p["id"])
        q["voice_name"] = row["voice"] = ", ".join(dict.fromkeys(names)) or "tự chọn"
        c = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(src)],
                           capture_output=True, timeout=60)
        secs = probe(src)
        if b"video" not in c.stdout or not secs:
            raise Err(400, "File này không phải video đọc được", "invalid_video", "file")
        if secs > MAX_VIDEO_S:
            raise Err(400, f"Video dài {secs / 60:.0f} phút, tối đa {MAX_VIDEO_S // 60} phút", "video_too_long", "file")
        sig = hashlib.sha256(json.dumps(["dubbing", sha, q], sort_keys=True).encode()).hexdigest()
        return self.keep(key, "dubbing", q, fill, size + int(secs * 1_500_000) + 20_000_000, idem, sig, hook=hook)

    # ---------------------------------------------------------------- hàng loạt
    def _keep_batch(self, j, r: dict, d: Path) -> dict:
        from . import voice_align
        from .voice_api import SR, Err, encode, plain, subs
        q, plan, rows = r["req"], json.loads((d / "plan.json").read_text("utf-8")), r["items"]
        profs, fmt, n = {p["id"]: p for p in self.voices()}, q["format"], len(plan)
        for x in rows:
            if x["status"] != "completed":
                x.update(status="queued", error=None)
        r["unit"], r["stage"] = "item", "speaking"
        j.total = r["total"] = n
        for i, (p, x) in enumerate(zip(plan, rows)):
            j.done = r["done"] = sum(y["status"] == "completed" for y in rows)
            if x["status"] == "completed":
                continue
            f, j.detail = d / "items" / f"{i + 1:03d}", f"Đọc câu {i + 1}/{n}"
            chunks, x["status"] = [tuple(c) for c in p["chunks"]], "running"
            try:
                if p["voice"] not in profs:
                    raise Err(400, "Giọng của câu này đã bị xoá trong dytool", "voice_not_found")
                pcm, tempo = [], 1.0
                for y, tempo in self.read(j, chunks, profs[p["voice"]], p["language"], p["seed"], p["speed"], p["style"], p["pace"], tick=False):
                    pcm.append(y)
                raw = encode(b"".join(pcm), "pcm", (p["style"] or {}).get("effect") or "broadcast", tempo)       # tiếng đã xử lý xong
                if q["timestamps"]:
                    j.detail = f"Căn mốc câu {i + 1}/{n}"
                    parts, starts, at = [], [], 0
                    for y, (text, gap) in zip(pcm, chunks):
                        parts.append(voice_align.align(y[:len(y) - 2 * int(SR * gap)] if gap else y, SR, text, p["language"]))
                        starts.append(at / 2 / SR)
                        at += len(y)
                    t = {**voice_align.join(parts, starts, tempo), "language": p["language"], "text": plain(chunks), "duration": len(raw) / 2 / SR}
                    write_json(f.with_suffix(".json"), t)
                    f.with_suffix(".srt").write_text(subs(t["segs"], "srt"), "utf-8")
                if q["merge"]:
                    f.with_suffix(".raw").write_bytes(raw)
                f.with_suffix(f".{fmt}").write_bytes(raw if fmt == "pcm" else encode(raw, fmt, "raw"))
                x.update(status="completed", duration=round(len(raw) / 2 / SR, 2))
                r["crash"] = 0
            except Err as e:
                if e.code not in ("speech_failed", "voice_not_found"):      # máy chủ giọng nói không chạy: cả việc dừng, Thử lại làm tiếp
                    x["status"] = "queued"
                    raise
                x.update(status="failed", error={"code": e.code, "message": e.message})
            except BaseException:
                x["status"] = "queued"
                raise
            self.box.save(r)
        j.done = r["done"] = sum(y["status"] == "completed" for y in rows)
        bad = [x for x in rows if x["status"] == "failed"]
        if len(bad) == n:
            raise Err(500, bad[0]["error"]["message"], bad[0]["error"]["code"])
        j.check()
        r["stage"], j.detail = "encoding", "Ghép và đóng gói"
        files, secs = [], sum(x.get("duration") or 0 for x in rows)
        for f in ("transcript.json", "transcript.srt", f"merged.{fmt}"):
            (d / f).unlink(missing_ok=True)
        if q["merge"] and not bad:              # thiếu câu thì không ghép: hội thoại hụt câu mà vẫn báo xong là sai
            secs = self._merge(d, rows, q)
            files.append(f"merged.{fmt}")
        self._zip(d, plan, rows, q, files)
        drop = [] if bad else ["plan.json", *(f"items/{f.name}" for f in (d / "items").glob("*.raw"))]
        return {"drop": drop, "format": fmt, "duration": round(secs, 2), "completed": n - len(bad), "failed": len(bad),
                "files": [*files, "all.zip"], **({"main": files[0]} if files else {})}

    def _merge(self, d: Path, rows: list, q: dict) -> float:
        from .voice_api import SR, encode
        gap, at, words, segs, good, text, lang = int(q["gap"] * SR) * 2, 0, [], [], [], [], ""
        with open(d / "merged.raw", "wb") as out:
            for i in range(len(rows)):
                f = d / "items" / f"{i + 1:03d}"
                if i:
                    out.write(b"\0" * gap)
                    at += gap
                if q["timestamps"]:
                    t, s = json.loads(f.with_suffix(".json").read_text("utf-8")), at / 2 / SR
                    words += [[w, round(a + s, 3), round(b + s, 3)] for w, a, b in t["words"]]
                    segs += [[round(a + s, 3), round(b + s, 3), x] for a, b, x in t["segs"]]
                    good.append(t["matched"])
                    text.append(t["text"])
                    lang = lang or t["language"]
                raw = f.with_suffix(".raw").read_bytes()
                out.write(raw)
                at += len(raw)
        encode(d / "merged.raw", q["format"], "raw", 1.0, d / f"merged.{q['format']}")
        (d / "merged.raw").unlink(missing_ok=True)
        if q["timestamps"]:
            write_json(d / "transcript.json", {"words": words, "segs": segs, "matched": round(sum(good) / len(good), 3), "language": lang,
                                               "text": "\n".join(text), "duration": round(at / 2 / SR, 2)})
        return at / 2 / SR

    @staticmethod
    def _zip(d: Path, plan: list, rows: list, q: dict, files: list) -> None:
        man, tmp = [], d / "all.tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for i, (p, x) in enumerate(zip(plan, rows)):
                name = f"{i + 1:03d}"
                nice = re.sub(r"[^\w-]+", "_", x["id"]).strip("_")[:40]
                nice = name + (f"-{nice}" if nice and nice != str(i + 1) else "")
                man.append({"index": i + 1, "id": x["id"], "status": x["status"], "voice": x["voice"], "seed": p["seed"], "speed": p["speed"], "pace": p["pace"],
                            "text": " ".join(c[0] for c in p["chunks"]), "duration": x.get("duration"), "error": x.get("error"),
                            "file": f"{nice}.{q['format']}" if x["status"] == "completed" else None})
                for ext in (q["format"], "srt"):
                    if x["status"] == "completed" and (f := d / "items" / f"{name}.{ext}").is_file():
                        z.write(f, f"{nice}.{ext}")
            for f in files:
                z.write(d / f, f)
            z.writestr("manifest.json", json.dumps(man, ensure_ascii=False, indent=1))
        os.replace(tmp, d / "all.zip")

    # ---------------------------------------------------------------- tách giọng khỏi nhạc
    def _separate(self, j, r: dict, d: Path) -> None:
        """in.bin -> vocals.wav + background.wav (44,1 kHz, 2 kênh). Đã có thì thôi."""
        import numpy as np
        import soundfile as sf
        from . import dub
        from .voice_api import Err
        voc, bg, sep, full = d / "vocals.wav", d / "background.wav", d / "sep", d / "full.wav"
        if voc.is_file() and bg.is_file():
            return
        r["stage"], r["unit"], j.detail = "separating", "part", "Tách giọng khỏi nhạc"
        shutil.rmtree(sep / "run", ignore_errors=True)
        sep.mkdir(exist_ok=True)
        tmp = d / "full.tmp.wav"
        if not full.is_file():
            c = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(d / "in.bin"), "-vn", "-t", str(MAX_SEP_S + 1), "-ac", "2", "-ar",
                                str(SEP_SR), "-c:a", "pcm_s16le", str(tmp)], capture_output=True, stdin=subprocess.DEVNULL, timeout=1800)
            if c.returncode or not tmp.is_file() or sf.info(tmp).frames < SEP_SR // 10:
                raise Err(400, "Không đọc được âm thanh trong file này", "invalid_audio", "file")
            os.replace(tmp, full)
        n = sf.info(full).frames
        if n > MAX_SEP_S * SEP_SR:
            raise Err(400, f"File dài quá {MAX_SEP_S // 60} phút", "audio_too_long", "file")
        parts = sep_parts(n)
        j.total = r["total"] = len(parts)
        for i, (a, b) in enumerate(parts):
            j.done = r["done"] = i
            done = [sep / f"{i:03d}-{x}.wav" for x in "vb"]
            if all(f.is_file() for f in done):
                continue
            self._breathe(j)
            j.detail = f"Tách giọng khỏi nhạc {i + 1}/{len(parts)}" if len(parts) > 1 else "Tách giọng khỏi nhạc"
            run = sep / "run"
            run.mkdir(exist_ok=True)
            x, _ = sf.read(full, start=a, stop=b, dtype="int16", always_2d=True)
            sf.write(run / "p.wav", x, SEP_SR, subtype="PCM_16")
            for src, dst in zip(dub.separate(run / "p.wav", run), done):
                os.replace(src, dst)
            shutil.rmtree(run, ignore_errors=True)
        j.check()
        for k, out in (("v", voc), ("b", bg)):
            part = out.with_suffix(".tmp.wav")
            with sf.SoundFile(part, "w", SEP_SR, 2, "PCM_16") as w:
                tail = None
                for i, (a, b) in enumerate(parts):
                    x, _ = sf.read(sep / f"{i:03d}-{k}.wav", dtype="float32", always_2d=True)
                    x = np.pad(x, ((0, max(0, b - a - len(x))), (0, 0)))[:b - a]
                    if tail is not None:
                        up = np.linspace(0, 1, len(tail), dtype="float32")[:, None]
                        x[:len(tail)] = tail * (1 - up) + x[:len(tail)] * up
                    tail = x[-OVER_S * SEP_SR:].copy() if i < len(parts) - 1 else None
                    w.write(x[:len(x) - len(tail)] if tail is not None else x)
            os.replace(part, out)
        shutil.rmtree(sep, ignore_errors=True)
        full.unlink(missing_ok=True)

    @staticmethod
    def _ff(args: list, fmt: str, dst: Path) -> None:
        from .voice_api import FORMATS, SR
        enc = [str(SEP_SR) if x == str(SR) else x for x in FORMATS[fmt][1]]
        c = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args, *enc, str(dst)], capture_output=True, stdin=subprocess.DEVNULL, timeout=1800)
        if c.returncode or not dst.is_file() or not dst.stat().st_size:
            raise RuntimeError(f"FFmpeg: {c.stderr.decode('utf-8', 'replace')[-300:]}")

    def _keep_isolation(self, j, r: dict, d: Path) -> dict:
        self._separate(j, r, d)
        fmt = r["req"]["format"]
        r["stage"], j.detail = "encoding", "Đổi định dạng"
        for x in ("vocals", "background"):
            self._ff(["-i", str(d / f"{x}.wav")], fmt, d / f"out-{x}.{fmt}")
        secs = probe(d / "vocals.wav")
        for x in ("vocals", "background"):
            os.replace(d / f"out-{x}.{fmt}", d / f"{x}.{fmt}")
        r["done"] = r["total"]
        return {"drop": [] if fmt == "wav" else ["vocals.wav", "background.wav"], "format": fmt, "duration": round(secs, 2), "files": [f"vocals.{fmt}", f"background.{fmt}"], "main": f"vocals.{fmt}"}

    # ---------------------------------------------------------------- đổi giọng
    def _keep_conversion(self, j, r: dict, d: Path) -> dict:
        from . import vs_api
        from .voice_api import SR, Err
        from .voice_server import EFFECTS
        q, fmt, heard, raw = r["req"], r["req"]["format"], d / "heard.json", d / "audio.pcm"
        prof = next((p for p in self.voices() if p["id"] == q["voice"]), None)
        if prof is None:
            raise Err(400, "Giọng của việc này đã bị xoá trong dytool", "voice_not_found", "voice")
        if q["separate"]:
            self._separate(j, r, d)
        if not heard.is_file():
            r["stage"], r["unit"] = "transcribing", "second"
            t = self.listen(j, d / ("vocals.wav" if q["separate"] else "in.bin"), q["language"], None, keep=True)
            if not t["segs"]:
                raise Err(400, "Không nghe ra lời nào trong file", "no_speech", "file")
            write_json(heard, t)
            r["marks"] = []
        t = json.loads(heard.read_text("utf-8"))
        segs, lang = t["segs"], t["language"] if t["language"] in vs_api.LANG_NAMES else prof.get("language") or "vi"
        r["stage"], r["unit"] = "speaking", "chunk"
        j.total = r["total"] = len(segs)
        if r["marks"] and (not raw.is_file() or raw.stat().st_size < r["marks"][-1]):
            r["marks"] = []
        fit = [max(0.4, b - a) for a, b, _ in segs] if q["keep_timing"] else None
        with open(raw, "r+b" if raw.is_file() else "w+b") as f:
            f.truncate(r["marks"][-1] if r["marks"] else 0)
            f.seek(0, 2)
            for pcm, _ in self.read(j, [(x, 0.0) for _, _, x in segs], prof, lang, q["seed"], 1.0, q["style"], "relaxed", skip=len(r["marks"]), fit=fit):
                f.write(pcm)
                f.flush()
                os.fsync(f.fileno())
                r["marks"].append(f.tell())
                r.update(done=len(r["marks"]), crash=0)
                self.box.save(r)
        j.check()
        r["stage"], j.detail = "encoding", "Ghép giọng mới"
        out, end, a = [], 0, 0
        placed = d / "placed.pcm"
        with open(raw, "rb") as f, open(placed, "wb") as w:         # đặt đúng mốc câu gốc; câu trước lấn sang thì lùi lại, không chồng giọng
            for (s, _, text), b in zip(segs, r["marks"]):
                pcm, at = f.read(b - a), max(int(s * SR), end) if q["keep_timing"] else end + (int(0.3 * SR) if out else 0)
                a = b
                w.seek(at * 2)
                w.write(pcm)
                end = at + len(pcm) // 2
                out.append([round(at / SR, 3), round(end / SR, 3), text])
            if q["keep_timing"] and end < int(t["duration"] * SR):
                w.truncate(int(t["duration"] * SR) * 2)
        fx = EFFECTS.get((q["style"] or {}).get("effect") or "broadcast") or "anull"
        secs = placed.stat().st_size / 2 / SR
        new, files = ["-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", str(placed)], [f"result.{fmt}"]
        if q["separate"]:
            self._ff([*new, "-i", str(d / "background.wav"), "-filter_complex",
                      f"[0:a]{fx},aresample={SEP_SR},pan=stereo|c0=c0|c1=c0[v];[v][1:a]amix=inputs=2:normalize=0:duration=longest,alimiter=limit=0.95:level=false"],
                     fmt, d / f"result.{fmt}")
            self._ff([*new, "-af", fx], fmt, d / f"voice.{fmt}")
            self._ff(["-i", str(d / "background.wav")], fmt, d / f"out.{fmt}")
            files += [f"voice.{fmt}", f"background.{fmt}"]
            secs = max(secs, probe(d / "background.wav"))
        else:
            self._ff([*new, "-af", fx], fmt, d / f"result.{fmt}")
        write_json(d / "transcript.json", {"language": lang, "duration": round(secs, 2), "segs": out})
        if q["separate"]:
            os.replace(d / f"out.{fmt}", d / f"background.{fmt}")
        drop = [x for x in ("vocals.wav", "background.wav", "placed.pcm", "heard.json") if x not in files]
        return {"drop": drop, "format": fmt, "duration": round(secs, 2), "files": files, "main": f"result.{fmt}"}

    # ---------------------------------------------------------------- lồng tiếng video
    def _keep_dubbing(self, j, r: dict, d: Path) -> dict:
        import threading
        from . import progress
        from .voice_api import Err, Gone
        if not self.dub_file:
            raise Err(503, "Lồng tiếng chỉ chạy khi app dytool đang mở", "unavailable")
        q, label = r["req"], f"API {r['key_name']} {r['id'][4:12]}"
        src, out, box = d / f"{r['id']}.mp4", d / "video.mp4", {}       # tên file = mã việc: luồng edit nhớ từng bước theo tên này
        if not src.is_file():
            os.replace(d / "in.bin", src)
        page = {"id": 0, "name": "API", "settings": json.dumps({
            "dub_enabled": True, "subs_enabled": q["subtitles"], "hflip": False, "rotate_deg": 0, "tint_opacity": 0, "dub_orig": q["original_audio"],
            "voice_male_profile": q["voice_male"], "voice_female_profile": q["voice_female"]})}
        r["stage"], r["unit"] = "dubbing", "step"

        def work():
            try:
                self.dub_file(0, src, out, label=label, should_stop=j.cancel.is_set, page=page)
            except BaseException as e:      # noqa: BLE001 — chuyển cho luồng của API
                box["err"] = e
        t = threading.Thread(target=work, daemon=True, name="voice-api-dub")
        t.start()
        mine = lambda s: s and s.get("caption") == label
        while t.is_alive():
            if j.cancel.is_set():
                progress.cancel(label)              # chỉ dừng đúng việc này, không đụng video dytool đang edit
            else:
                try:
                    self._breathe(j)
                except Gone:
                    continue
                s = progress.snapshot()
                if mine(s):
                    now = next((x["name"] for x in reversed(s["steps"]) if x["running"]), "")
                    j.done, j.detail = len(s["steps"]), now or "Lồng tiếng video"
                    r["done"] = j.done
                else:
                    j.detail = "Chờ việc khác của dytool xong"
            t.join(0.3)
        if e := box.get("err"):
            if isinstance(e, progress.Cancelled):
                j.stop("Đã dừng trong dytool")
                raise Gone()
            raise e
        j.check()
        r["stage"], files = "encoding", ["video.mp4"]
        c = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-vn", "-c:a", "copy", str(d / "audio.m4a")], capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=600)
        if c.returncode == 0:
            files.append("audio.m4a")
        r["total"] = r["done"]
        return {"drop": [src.name], "format": "mp4", "duration": round(probe(out), 2), "files": files}
