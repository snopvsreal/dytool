"""Tính năng giọng nói bổ sung (đợt "làm hết tính năng VoiceStudio", người dùng 2026-12-06):
- Đổi giọng: file ghi âm / video (hoặc link) -> nghe ra lời -> đọc lại đúng lời đó bằng 1 giọng đã lưu, giữ nhịp từng câu
- Giọng đã lưu: sửa lời mẫu / ngôn ngữ, thay đoạn mẫu, xuất / nhập file giọng (.dyvoice)
- Thiết kế giọng: thử nhiều seed 1 lần rồi chọn
- Từ điển phát âm: xuất / nhập .json
- Tải bản đọc / lịch sử dạng WAV / MP3 / FLAC / M4A
Dùng chung khung việc dài của trang Giọng nói qua đối tượng h (app.py)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse

FMT_TYPES = {"wav": ("Âm thanh WAV (*.wav)",), "mp3": ("Âm thanh MP3 (*.mp3)",), "flac": ("Âm thanh FLAC (*.flac)",),
             "m4a": ("Âm thanh M4A (*.m4a)",)}
MEDIA_EXT = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".mov", ".mkv", ".avi",
             ".m4v", ".flv", ".wma")
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".flv")
SEED_COUNT = 4


def _safe_file(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name or "").strip(" .")
    return (s or "giong")[:60]


def register(app, h) -> None:
    register_convert(app, h)
    register_voices(app, h)
    register_seeds(app, h)
    register_pron(app, h)
    register_audio(app, h)


# ================================================================ Đổi giọng
def register_convert(app, h) -> None:
    from .. import voicelab as vl
    h.task_keys.append("convert")

    @app.post("/voicestudio/convert", response_class=HTMLResponse)
    async def vs_convert(request: Request):
        """Đọc lại lời của 1 file / link bằng giọng đã lưu. Khớp nhịp: mỗi câu đọc vừa đúng thời lượng câu gốc (tham
        số duration của OmniVoice — không tua nhanh / chậm âm thanh), đặt đúng mốc. Video -> kèm video đã thay tiếng."""
        from .. import voice_import as vi, vs_api
        if (bad := h.vs_ready()):
            return bad
        if h.task_busy("convert"):
            return PlainTextResponse("Đang đổi giọng 1 file — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        g = lambda k, d="": str(form.get(k, d) or d)
        voice = g("voice")
        if not voice:
            return PlainTextResponse("Chọn giọng sẽ đọc lại", 400)
        lang = g("language")
        lang = lang if lang in dict(h.stt_langs) else ""
        match, keep_bg = g("match", "") == "on", g("keep_bg", "") == "on"
        effect = g("effect", "broadcast")
        url = g("url").strip()
        f = form.get("file")
        d = h.fresh_task_dir("convert")
        label = ""
        src: Path | None = None
        if getattr(f, "filename", None):
            ext = Path(f.filename).suffix.lower()
            if ext not in MEDIA_EXT:
                return PlainTextResponse("Chọn file âm thanh / video (.mp3, .wav, .m4a, .mp4…)", 400)
            src = d / ("goc" + ext)
            try:
                await h.save_upload(f, src, 1024)
            except ValueError as e:
                return PlainTextResponse(str(e), 400)
            label = Path(f.filename).name[:80]
        elif url:
            if not vi.URL_RE.match(url):
                return PlainTextResponse("Dán 1 link video bắt đầu bằng http:// hoặc https://", 400)
            label = url[:80]
        else:
            return PlainTextResponse("Chọn file hoặc dán link", 400)
        prof = next((p for p in h.safe_profiles() if p.get("id") == voice), None)
        if not prof:
            return PlainTextResponse("Không còn giọng này", 400)

        def fn(t):
            import numpy as np
            import subprocess
            from .. import services, subtitles
            nonlocal src
            if src is None:
                src, info = vi.download_media(url, d, video=True, note=lambda s: t.update(detail=s))
            t["detail"] = "Đang đọc file…"
            try:
                pcm = subtitles.load_pcm(src)
            except Exception:
                raise RuntimeError("Không đọc được âm thanh trong file này — thử file khác")
            total = len(pcm) / 16000
            if total < 0.5:
                raise RuntimeError("File không có tiếng (hoặc quá ngắn)")
            t["detail"] = "Đang nghe ra lời (lần đầu phải tải model nhận giọng)…"
            segs_it, info = subtitles._whisper("small").transcribe(pcm, language=lang or None, vad_filter=True)
            segs = []
            for sg in segs_it:
                if t["stop"]:
                    return
                if sg.text.strip():
                    segs.append((float(sg.start), float(sg.end), sg.text.strip()))
                t["detail"] = f"Nghe được: {sg.text.strip()[:90]}"
            if not segs:
                raise RuntimeError("Không nghe ra lời nào trong file")
            read_lang = info.language if info.language in vs_api.LANG_NAMES else (prof.get("language") or "vi")
            t["total"] = len(segs)
            parts, out_segs, pos = [], [], 0.0
            for i, (a, b, text) in enumerate(segs):
                if t["stop"]:
                    return
                t["detail"] = text[:100]
                wav, _m = vs_api.generate(h.cfg, text, profile_id=voice, language=read_lang, effect=effect,
                                          duration=max(0.4, b - a) if match else None, record=False)
                services.vs_touch()
                x = vl.read_wav(wav)
                start = a if match else pos
                parts.append((start, x))
                dur = len(x) / vl.SR
                out_segs.append((start, start + dur, text))
                pos = start + dur + 0.3
                t["done"] = i + 1
            voice_track = vl.place(parts, total if match else None)
            vl.write_wav(d / "giong-moi.wav", voice_track)
            final = d / "giong-moi.wav"
            if keep_bg:
                t["detail"] = "Đang tách tiếng nền (Demucs)…"
                from ..dub import separate
                _voc, bg = separate(src, d)
                t["detail"] = "Đang trộn giọng mới với tiếng nền…"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(bg), "-i", str(final), "-filter_complex",
                                "[0:a]aresample=24000,pan=mono|c0=0.5*c0+0.5*c1[b];[b][1:a]amix=inputs=2:normalize=0:duration=longest",
                                "-c:a", "pcm_s16le", str(d / "doi-giong.wav")], check=True)
                final = d / "doi-giong.wav"
            else:
                final = final.rename(d / "doi-giong.wav")
            vl.encode(final, d / "doi-giong.mp3", 192)
            files = {"doi-giong.mp3": "Giọng mới (.mp3)", "doi-giong.wav": "Bản .wav"}
            if src.suffix.lower() in VIDEO_EXT:
                t["detail"] = "Đang ghép tiếng mới vào video…"
                r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-i", str(final), "-map", "0:v:0",
                                    "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                                    str(d / "video-giong-moi.mp4")], capture_output=True)
                if r.returncode == 0:
                    files = {"video-giong-moi.mp4": "Video đã thay giọng (.mp4)", **files}
            files.update(vl.write_subs(d / "loi", out_segs))
            (d / "loi.txt").write_text("\n".join(x[2] for x in out_segs), "utf-8")
            files["loi.txt"] = "Lời (.txt)"
            src.unlink(missing_ok=True)
            import shutil
            shutil.rmtree(d / "sep", ignore_errors=True)
            t["text"] = "\n".join(x[2] for x in out_segs)
            t["files"] = files
            t["detail"] = ""
            h.store.log(f"Giọng nói: đổi giọng '{label}' sang giọng '{prof.get('name')}' ({len(out_segs)} câu)")
        return h.start_task(request, "convert", f"{label} → {prof.get('name')}", fn)


# ================================================================ Giọng đã lưu: sửa / thay mẫu / xuất / nhập
def register_voices(app, h) -> None:
    from starlette.concurrency import run_in_threadpool
    from .. import voicelab as vl

    def _back(msg: str = ""):
        if msg:
            h.store.log(msg)
        return HTMLResponse("", headers={"HX-Redirect": "/voicestudio?tab=voices"})

    @app.post("/voicestudio/voices/{vid}/edit")
    async def vs_voice_edit(request: Request, vid: str):
        """Sửa lời mẫu + ngôn ngữ (lời mẫu sai -> giọng nhân bản đọc lệch)."""
        from .. import vs_api
        if (bad := h.vs_ready()):
            return bad
        form = await request.form()
        try:
            await run_in_threadpool(vs_api.edit_profile, h.cfg, vid, str(form.get("ref_text") or ""),
                                    str(form.get("language") or "vi"))
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return _back("Giọng nói: đã sửa lời mẫu / ngôn ngữ của 1 giọng")

    @app.post("/voicestudio/voices/{vid}/replace")
    async def vs_voice_replace(request: Request, vid: str):
        """Thay đoạn mẫu (giữ tên + mã -> kênh đang dùng giọng này dùng luôn mẫu mới). Phải xác nhận quyền như nhân bản."""
        from .. import voice_import as vi, vs_api
        if (bad := h.vs_ready()):
            return bad
        form = await request.form()
        f = form.get("file")
        if not getattr(f, "filename", None):
            return PlainTextResponse("Chọn file ghi âm giọng mẫu mới", 400)
        basis = str(form.get("basis") or "")
        if basis not in dict(vi.BASIS) or form.get("consent") != "on":
            return PlainTextResponse("Chọn và xác nhận quyền dùng giọng trong file mới", 400)
        prof = next((p for p in h.safe_profiles() if p.get("id") == vid), None)
        if not prof:
            return PlainTextResponse("Không còn giọng này", 404)
        try:
            audio, picked = await h.voice_sample(f)
            await run_in_threadpool(vs_api.replace_audio, h.cfg, vid, audio, "mau.wav",
                                    "" if picked else str(form.get("ref_text") or ""), prof.get("language") or "vi")
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        vi.record_consent(h.data, vid, prof.get("name") or vid, {"title": f"File {Path(f.filename).name[:80]}"}, basis)
        used = h.voice_usage().get((prof.get("name") or "").lower())
        return _back(f"Giọng nói: đã thay đoạn mẫu của giọng '{prof.get('name')}'" + h.picked_note(picked)
                     + (f" (đang dùng cho {', '.join(used)})" if used else ""))

    def _export(vid: str) -> tuple[bytes, str]:
        from .. import voice_import as vi, vs_api
        prof = next((p for p in vs_api.profiles(h.cfg) if p.get("id") == vid), None)
        if not prof:
            raise vs_api.VSError("Không còn giọng này")
        wav = vs_api.profile_audio(h.cfg, vid)
        return vl.pack_voice(prof, wav, vi.consents(h.data).get(vid)), _safe_file(prof.get("name")) + vl.VOICE_EXT

    @app.post("/voicestudio/voices/{vid}/export")
    async def vs_voice_export_save(vid: str):
        from .. import vs_api
        if not h.can_save_dialog():
            return Response(status_code=404)
        try:
            data, name = await run_in_threadpool(_export, vid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return await run_in_threadpool(h.save_as, None, data, name, vl.VOICE_EXT, ("Giọng dytool (*.dyvoice)",),
                                       "file giọng")

    @app.get("/voicestudio/voices/{vid}/export")
    async def vs_voice_export(vid: str):
        from urllib.parse import quote
        from .. import vs_api
        try:
            data, name = await run_in_threadpool(_export, vid)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return Response(data, media_type="application/zip", headers={
            "Content-Disposition": f"attachment; filename=\"giong{vl.VOICE_EXT}\"; filename*=UTF-8''{quote(name)}"})

    @app.post("/voicestudio/voices/import")
    async def vs_voice_import(request: Request):
        """Nhập file .dyvoice (xuất từ dytool ở máy khác). Vẫn phải xác nhận quyền dùng giọng."""
        from .. import voice_import as vi, vs_api
        if (bad := h.vs_ready()):
            return bad
        form = await request.form()
        f = form.get("file")
        if not getattr(f, "filename", None):
            return PlainTextResponse("Chọn file giọng (.dyvoice)", 400)
        basis = str(form.get("basis") or "")
        if basis not in dict(vi.BASIS) or form.get("consent") != "on":
            return PlainTextResponse("Chọn và xác nhận quyền dùng giọng trong file", 400)
        raw = await f.read(40 * 1024 * 1024 + 1)
        if len(raw) > 40 * 1024 * 1024:
            return PlainTextResponse("File quá lớn", 400)
        try:
            meta, wav = vl.unpack_voice(raw)
        except ValueError as e:
            return PlainTextResponse(str(e), 400)
        name = str(form.get("name") or "").strip() or str(meta.get("name") or "Giọng nhập")
        lang = str(meta.get("language") or "vi")
        lang = lang if lang in vs_api.LANG_NAMES else "vi"
        try:
            prof = await run_in_threadpool(vs_api.add_profile, h.cfg, name, wav, str(meta.get("ref_text") or ""), lang,
                                           str(meta.get("kind") or "clone"), str(meta.get("instruct") or ""),
                                           meta.get("seed"))
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        vi.record_consent(h.data, str(prof.get("id")), prof.get("name") or name,
                          {"title": f"Nhập từ file {Path(f.filename).name[:80]}"}, basis)
        return _back(f"Giọng nói: đã nhập giọng '{prof.get('name') or name}' từ file")


# ================================================================ Thiết kế: thử nhiều seed
def register_seeds(app, h) -> None:
    import random
    h.task_keys.append("seeds")
    h.task_tpl["seeds"] = "_vs_seeds.html"

    @app.post("/voicestudio/voices/seeds", response_class=HTMLResponse)
    async def vs_seeds(request: Request):
        """Cùng 1 mô tả, SEED_COUNT seed khác nhau -> SEED_COUNT giọng nghe thử để chọn (seed quyết định giọng cụ thể)."""
        from .. import vs_api
        if (bad := h.vs_ready()):
            return bad
        if h.task_busy("seeds"):
            return PlainTextResponse("Đang thử — đợi xong hoặc bấm Dừng", 400)
        form = await request.form()
        instruct = vs_api.instruct_of(extra=str(form.get("vd_extra", "")), **h.vd(form))
        if not instruct:
            return PlainTextResponse("Chọn ít nhất 1 đặc điểm giọng (giới tính, tuổi…) hoặc mô tả", 400)
        lang = str(form.get("language") or "vi")
        lang = lang if lang in vs_api.LANG_NAMES else "vi"
        seeds = random.sample(range(1, 100000), SEED_COUNT)
        d = h.fresh_task_dir("seeds")

        def fn(t):
            from .. import services
            t.update(total=len(seeds), instruct=instruct, lang=lang, seeds=[])
            for i, sd in enumerate(seeds):
                if t["stop"]:
                    return
                t["detail"] = f"Giọng {i + 1} / {len(seeds)} · seed {sd}"
                wav = vs_api.design_preview(h.cfg, instruct, sd, "", lang)
                services.vs_touch()
                name = f"s{i}.wav"
                (d / name).write_bytes(wav)
                t["seeds"].append(sd)
                t["files"][name] = f"Seed {sd}"
                t["done"] = i + 1
            t["detail"] = ""
        return h.start_task(request, "seeds", f"{SEED_COUNT} giọng · {instruct[:60]}", fn)

    @app.post("/voicestudio/voices/seeds/save")
    async def vs_seeds_save(request: Request):
        """Lưu đúng bản vừa nghe (cùng âm thanh) thành giọng cố định."""
        from starlette.concurrency import run_in_threadpool
        from .. import vs_api
        if (bad := h.vs_ready()):
            return bad
        t = h.tasks.get("seeds") or {}
        form = await request.form()
        try:
            i = int(str(form.get("i")))
            sd = t["seeds"][i]
        except (ValueError, KeyError, IndexError, TypeError):
            return PlainTextResponse("Không còn bản nghe thử này — thử lại", 400)
        f = h.task_dir("seeds") / f"s{i}.wav"
        if not f.is_file():
            return PlainTextResponse("Không còn bản nghe thử này — thử lại", 400)
        name = str(form.get("name") or form.get("seed_name") or "")
        if not name.strip():
            return PlainTextResponse("Đặt tên cho giọng trước khi lưu", 400)
        try:
            await run_in_threadpool(vs_api.save_design_ref, h.cfg, name, f.read_bytes(), t["instruct"], sd, t["lang"])
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        h.store.log(f"Giọng nói: đã lưu giọng thiết kế '{name.strip()}' (seed {sd})")
        return HTMLResponse("", headers={"HX-Redirect": "/voicestudio?tab=voices"})


# ================================================================ Từ điển phát âm: xuất / nhập
def register_pron(app, h) -> None:
    from starlette.concurrency import run_in_threadpool

    def _dump() -> bytes:
        from .. import vs_api
        rows = [{k: e.get(k) for k in ("term", "replacement", "language", "enabled")} for e in vs_api.pron_list(h.cfg)]
        return json.dumps({"format": "dytool-pronunciation", "v": 1, "entries": rows}, ensure_ascii=False,
                          indent=1).encode("utf-8")

    @app.post("/voicestudio/pron/export")
    async def vs_pron_export_save():
        from .. import vs_api
        if not h.can_save_dialog():
            return Response(status_code=404)
        try:
            data = await run_in_threadpool(_dump)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return await run_in_threadpool(h.save_as, None, data, f"phat-am-{time.strftime('%Y%m%d')}.json", ".json",
                                       ("Từ điển phát âm (*.json)",), "từ điển phát âm")

    @app.get("/voicestudio/pron/export")
    async def vs_pron_export():
        from .. import vs_api
        try:
            data = await run_in_threadpool(_dump)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        return Response(data, media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="phat-am.json"'})

    @app.post("/voicestudio/pron/import")
    async def vs_pron_import(request: Request):
        """Nhập .json đã xuất (hoặc danh sách [{term, replacement}]). Từ đã có thì bỏ qua (giữ cách đọc đang dùng)."""
        from .. import vs_api
        if (bad := h.vs_ready()):
            return bad
        form = await request.form()
        f = form.get("file")
        if not getattr(f, "filename", None):
            return PlainTextResponse("Chọn file .json", 400)
        try:
            obj = json.loads((await f.read(2 * 1024 * 1024)).decode("utf-8-sig"))
        except (ValueError, UnicodeDecodeError):
            return PlainTextResponse("File không phải JSON", 400)
        rows = obj.get("entries") if isinstance(obj, dict) else obj
        if not isinstance(rows, list):
            return PlainTextResponse("Không thấy danh sách từ trong file", 400)

        def run() -> tuple[int, int]:
            have = {(e.get("term") or "").lower() for e in vs_api.pron_list(h.cfg)}
            added = skipped = 0
            for e in rows[:2000]:
                if not isinstance(e, dict):
                    continue
                term, rep = str(e.get("term") or "").strip(), str(e.get("replacement") or "").strip()
                lang = str(e.get("language") or "*")
                if not term or not rep or term.lower() in have:
                    skipped += 1
                    continue
                vs_api.pron_add(h.cfg, term, rep, lang if lang == "*" or lang in vs_api.LANG_NAMES else "*")
                have.add(term.lower())
                added += 1
            return added, skipped
        try:
            added, skipped = await run_in_threadpool(run)
        except vs_api.VSError as e:
            return PlainTextResponse(str(e), 400)
        h.store.log(f"Giọng nói: nhập từ điển phát âm — thêm {added} từ, bỏ qua {skipped}")
        return RedirectResponse("/voicestudio?tab=pron", 303)


# ================================================================ tải bản đọc / lịch sử theo định dạng
def register_audio(app, h) -> None:
    from starlette.concurrency import run_in_threadpool
    from .. import voicelab as vl
    SRC_RE = re.compile(r"^(job|hist):([A-Za-z0-9_-]{1,64})$")

    def _get(src: str, fmt: str) -> tuple[bytes, str]:
        from .. import vs_api
        m = SRC_RE.match(src or "")
        if not m or fmt not in vl.AUDIO_FMT:
            raise ValueError("Yêu cầu không hợp lệ")
        kind, key = m.groups()
        if kind == "job":
            f = h.job_file(key)
            if not f.is_file():
                raise ValueError("Không còn bản đọc này")
            raw = f.read_bytes()
        else:
            raw, _mime = vs_api.history_audio(h.cfg, key)
        out = raw if fmt == "wav" and raw[:4] == b"RIFF" else vl.convert(raw, fmt, h.data / "work")
        return out, f"dytool-{key}-{time.strftime('%Y%m%d-%H%M%S')}.{fmt}"

    @app.post("/voicestudio/audio/save")
    async def vs_audio_save(src: str = "", fmt: str = "wav"):
        from .. import vs_api
        if not h.can_save_dialog():
            return Response(status_code=404)
        try:
            data, name = await run_in_threadpool(_get, src, fmt)
        except (ValueError, vs_api.VSError) as e:
            return PlainTextResponse(str(e), 400)
        return await run_in_threadpool(h.save_as, None, data, name, "." + fmt, FMT_TYPES[fmt], "bản đọc")

    @app.get("/voicestudio/audio/file")
    async def vs_audio_file(src: str = "", fmt: str = "wav"):
        from .. import vs_api
        try:
            data, name = await run_in_threadpool(_get, src, fmt)
        except (ValueError, vs_api.VSError) as e:
            return PlainTextResponse(str(e), 400)
        return Response(data, media_type=vl.AUDIO_FMT[fmt][0],
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
