"""Cổng nói kiểu ElevenLabs của API giọng nói (người dùng 2026-12-23, đợt 3): app chỉ biết ElevenLabs thì đổi địa chỉ gốc thành
http://127.0.0.1:3920/elevenlabs, dán khoá dytool vào ô API key (header xi-api-key). Đọc bằng giọng đã lưu trên máy này, KHÔNG gọi ElevenLabs.

Khác bản thật: đường /stream trả cả file 1 lần khi đọc xong; voice_settings chỉ dùng speed; voice_id lạ (app ghi cứng giọng Rachel…) báo 404 chứ
không lặng lẽ đọc bằng giọng khác. Đã đối chiếu dạng trả về bằng SDK Python `elevenlabs`."""
from __future__ import annotations

import base64
import re
import tempfile
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

ROOT = "/elevenlabs"
MAX_TEXT = 5000
_FMT = re.compile(r"(mp3|pcm|wav|opus|ulaw|alaw)_(8000|16000|22050|24000|32000|44100|48000)(?:_(\d{2,3}))?")
_MIME = {"mp3": "audio/mpeg", "pcm": "audio/pcm", "wav": "audio/wav", "opus": "audio/ogg", "ulaw": "audio/basic", "alaw": "audio/x-alaw-basic"}
_USED = {"text", "model_id", "language_code", "voice_settings", "seed", "output_format", "apply_text_normalization", "apply_language_text_normalization"}


def out_format(s: str) -> tuple[list, str]:
    """mp3_44100_128 -> (tham số FFmpeg, kiểu MIME)."""
    from .voice_api import Err
    m = _FMT.fullmatch(s or "mp3_44100_128")
    if not m or (m[1] in ("ulaw", "alaw") and m[2] != "8000") or (m[1] == "opus" and m[2] != "48000") or (m[1] == "mp3" and m[2] == "8000"):
        raise Err(400, f"output_format '{s[:40]}' không hỗ trợ. Ví dụ: mp3_44100_128, pcm_24000, wav_44100, opus_48000_64, ulaw_8000", "invalid_output_format", "output_format")
    kbps = min(320, max(16, int(m[3] or 128)))
    codec = {"mp3": ["-c:a", "libmp3lame", "-b:a", f"{kbps}k", "-f", "mp3"], "opus": ["-c:a", "libopus", "-b:a", f"{min(kbps, 192)}k", "-f", "ogg"],
             "pcm": ["-c:a", "pcm_s16le", "-f", "s16le"], "wav": ["-c:a", "pcm_s16le", "-f", "wav"],
             "ulaw": ["-c:a", "pcm_mulaw", "-f", "mulaw"], "alaw": ["-c:a", "pcm_alaw", "-f", "alaw"]}[m[1]]
    return ["-ar", m[2], *codec], _MIME[m[1]]


def by_char(text: str, words: list, total: float) -> dict:
    """Mốc từng từ -> mốc từng ký tự: chia đều trong từ, ký tự nằm giữa 2 từ (dấu cách, [pause]) chiếm khoảng giữa 2 từ."""
    chars, a, b, at, end = [], [], [], 0, 0.0

    def put(s: str, t0: float, t1: float):
        t0, t1 = max(end, t0), max(end, t0, t1)
        for i, c in enumerate(s):
            chars.append(c)
            a.append(round(t0 + (t1 - t0) * i / len(s), 3))
            b.append(round(t0 + (t1 - t0) * (i + 1) / len(s), 3))
    for w, t0, t1 in words:
        i = text.find(w, at)
        if i < 0:
            continue
        put(text[at:i], end, t0)
        end = max(end, t0)
        put(w, t0, t1)
        at, end = i + len(w), max(end, t1)
    put(text[at:], end, total)
    return {"characters": chars, "character_start_times_seconds": a, "character_end_times_seconds": b}


def add(app, api, track, body, open_form, store) -> None:
    from .voice_api import Err

    def voice(p: dict) -> dict:
        return {"voice_id": p["id"], "name": p.get("name") or p["id"], "samples": None, "category": "cloned", "fine_tuning": None,
                "labels": {"language": p.get("language") or "vi"}, "description": None, "preview_url": None, "available_for_tiers": [],
                "settings": SETTINGS, "sharing": None, "high_quality_base_model_ids": [], "is_owner": True, "is_legacy": False}
    SETTINGS = {"stability": 0.5, "similarity_boost": 0.75, "style": 0.0, "use_speaker_boost": True, "speed": 1.0}

    def find(vid: str) -> dict:
        p = next((x for x in api.voices() if x["id"] == vid), None)
        if p is None and vid == "default":
            p = api.find_voice("default")
        if p is None:
            raise Err(404, f"Không có giọng '{vid[:60]}' trong dytool. Lấy mã giọng ở GET /elevenlabs/v1/voices", "voice_not_found", "voice_id")
        return p

    async def say(request: Request, vid: str, stamps: bool, lines: bool = False) -> Response:
        async def make(row):
            b = await body(request)
            args, mime = out_format(str(request.query_params.get("output_format") or b.get("output_format") or ""))
            vs = b.get("voice_settings") or {}
            if not isinstance(vs, dict):
                raise Err(400, "voice_settings phải là 1 đối tượng", "invalid_value", "voice_settings")
            from . import vs_api
            lang = b.get("language_code")
            lang = lang if isinstance(lang, str) and lang in vs_api.LANG_NAMES else None

            def plan():
                q = {"input": b.get("text"), "voice": find(vid)["id"], "timestamps": stamps, "speed": vs.get("speed"), "seed": b.get("seed"), "language": lang}
                return api.plan({k: v for k, v in q.items() if v is not None}, row, MAX_TEXT)
            p = await run_in_threadpool(plan)
            p["format"] = args
            if odd := sorted(k for k in set(b) - _USED if b[k] not in (None, [], "", False)):
                row["note"] = "Bỏ qua tham số: " + ", ".join(str(x)[:30] for x in odd[:8])

            def reply(out):
                audio, t = out
                head = {"character-cost": str(row["chars"]), "request-id": request.scope["dy"]["rid"]}
                if not stamps:
                    return Response(audio, media_type=mime, headers=head)
                al = by_char(b["text"], t["words"], t["duration"])
                return JSONResponse({"audio_base64": base64.b64encode(audio).decode(), "alignment": al, "normalized_alignment": al}, headers=head,
                                    media_type="application/x-ndjson" if lines else "application/json")
            return lambda j: api.speak(j, p), reply
        return await track(request, "Đọc (kiểu ElevenLabs)", make)

    @app.post(ROOT + "/v1/text-to-speech/{vid}")
    @app.post(ROOT + "/v1/text-to-speech/{vid}/stream")
    async def tts(request: Request, vid: str):
        return await say(request, vid, False)

    @app.post(ROOT + "/v1/text-to-speech/{vid}/with-timestamps")
    async def tts_stamps(request: Request, vid: str):
        return await say(request, vid, True)

    @app.post(ROOT + "/v1/text-to-speech/{vid}/stream/with-timestamps")
    async def tts_stream_stamps(request: Request, vid: str):
        return await say(request, vid, True, True)

    @app.get(ROOT + "/v1/voices")
    def voices():
        return {"voices": [voice(p) for p in api.voices()]}

    @app.get(ROOT + "/v2/voices")
    def voices2(search: str = "", page_size: int = 10, next_page_token: str = ""):
        rows = [p for p in api.voices() if search.lower() in (p.get("name") or "").lower()]
        at, n = int(next_page_token) if next_page_token.isdecimal() else 0, min(100, max(1, page_size))
        more = at + n < len(rows)
        return {"voices": [voice(p) for p in rows[at:at + n]], "has_more": more, "total_count": len(rows), "next_page_token": str(at + n) if more else None}

    @app.get(ROOT + "/v1/voices/settings/default")
    def settings():
        return SETTINGS

    @app.get(ROOT + "/v1/voices/{vid}")
    def one(vid: str):
        return voice(find(vid))

    @app.get(ROOT + "/v1/voices/{vid}/settings")
    def one_settings(vid: str):
        find(vid)
        return SETTINGS

    @app.get(ROOT + "/v1/models")
    def models():
        m = lambda mid, name, tts: {"model_id": mid, "name": name, "can_do_text_to_speech": tts, "can_do_voice_conversion": False, "can_be_finetuned": False,
                                    "can_use_style": False, "can_use_speaker_boost": False, "serves_pro_voices": False, "token_cost_factor": 0.0,
                                    "requires_alpha_access": False, "description": "Chạy trên máy này", "max_characters_request_free_user": MAX_TEXT,
                                    "max_characters_request_subscribed_user": MAX_TEXT, "maximum_text_length_per_request": MAX_TEXT,
                                    "languages": [{"language_id": "vi", "name": "Vietnamese"}, {"language_id": "en", "name": "English"}]}
        return [m("omnivoice", "OmniVoice (dytool)", True)]

    SUB = {"tier": "local", "character_count": 0, "character_limit": 1_000_000_000, "max_character_limit_extension": None, "max_credit_limit_extension": 0,
           "can_extend_character_limit": False, "allowed_to_extend_character_limit": False, "voice_slots_used": 0, "professional_voice_slots_used": 0,
           "professional_voice_slots_used_in_workspace": 0, "voice_limit": 1000, "voice_add_edit_counter": 0, "professional_voice_limit": 0,
           "can_extend_voice_limit": False, "can_use_instant_voice_cloning": False, "can_use_professional_voice_cloning": False,
           "current_overage": {"amount": "0", "currency": "usd"}, "status": "active", "next_character_count_reset_unix": None}

    @app.get(ROOT + "/v1/user/subscription")
    def subscription():
        return SUB

    @app.get(ROOT + "/v1/user")
    def user(request: Request):
        k = request.scope["dy"]["key"]
        return {"user_id": k["id"], "workspace_id": "dytool", "subscription": SUB, "is_new_user": False, "xi_api_key": None, "first_name": k["name"], "email": "",
                "can_use_delayed_payment_methods": False, "is_onboarding_completed": True, "is_onboarding_checklist_completed": True, "created_at": k.get("created") or 0,
                "seat_type": "workspace_admin"}

    @app.post(ROOT + "/v1/speech-to-text")
    async def stt(request: Request):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        src = Path(tmp.name) / "in.bin"

        async def make(row):
            form, f = await open_form(request)
            g = lambda k: str(form.get(k) or "").strip()
            lang = {"vie": "vi", "eng": "en", "zho": "zh", "cmn": "zh", "jpn": "ja", "kor": "ko", "fra": "fr", "deu": "de", "spa": "es", "tha": "th"}.get(
                g("language_code").lower(), g("language_code").lower())
            try:
                if g("webhook").lower() == "true":
                    raise Err(400, "Không hỗ trợ webhook ở đây: dùng POST /v1/audio/transcriptions/jobs", "unsupported_parameter", "webhook")
                await store(f, src)
            finally:
                await form.close()

            def reply(d: dict):
                row["note"] = f"{d['duration']:.0f} giây tiếng"
                words, last = [], None
                for w, a, b in d["words"]:
                    if last is not None:
                        words.append({"text": " ", "start": last, "end": max(last, a), "type": "spacing", "logprob": 0.0})
                    words.append({"text": w, "start": a, "end": b, "type": "word", "logprob": 0.0})
                    last = b
                return JSONResponse({"language_code": d["language"], "language_probability": d.get("prob", 1.0), "text": " ".join(s[2] for s in d["segs"]),
                                     "words": words, "audio_duration_secs": round(d["duration"], 2)})
            return lambda j, _keep=tmp: api.listen(j, src, lang or None, None, words=True), reply
        return await track(request, "Nghe ra chữ (kiểu ElevenLabs)", make)
