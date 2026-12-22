"""Tài liệu API giọng nói: 1 bảng `ROUTES` -> OpenAPI 3.1 (GET /v1/openapi.json) và bản chữ để đưa cho AI viết script.

Viết tay vì các route đọc thân yêu cầu trực tiếp (lỗi đúng dạng OpenAI), FastAPI không tự suy ra được. Thêm / sửa route trong
voice_api.build_app thì sửa ở đây: scripts/check_voice_api.py so 2 bên."""
from __future__ import annotations

from .voice_api import FORMATS, KEEP_S, MAX_CHARS, MAX_LONG, STT_FORMATS
from .voice_api_more import FILE_FORMATS, MAX_ITEMS, MAX_SEP_S

S, B, I, N = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}, {"type": "number"}
SPEECH = {
    "input": ({**S}, "Văn bản cần đọc. [pause 500ms] = nghỉ, [[từ|cách đọc]] = sửa cách đọc 1 từ. Để nguyên chữ số.", True),
    "voice": ({**S}, "Tên hoặc mã giọng (GET /voices), hay default = Giọng mặc định", True),
    "model": ({**S, "default": "omnivoice"}, "omnivoice", False),
    "response_format": ({**S, "enum": list(FORMATS), "default": "mp3"}, "Định dạng file", False),
    "speed": ({**N, "minimum": 0.25, "maximum": 4, "default": 1}, "Tốc độ đọc", False),
    "pace": ({**S, "enum": ["relaxed", "flow"], "default": "relaxed"}, "relaxed = thong thả, flow = liền mạch", False),
    "language": ({**S}, "Mã ngôn ngữ, bỏ trống = theo giọng", False),
    "seed": ({**I, "minimum": 0}, "Cùng seed + cùng chữ = cùng cách đọc", False),
    "timestamps": ({**B, "default": False}, "true = kèm mốc từng từ và dòng phụ đề", False),
}
LISTEN = {
    "file": ({**S, "format": "binary"}, "File âm thanh / video", True),
    "model": ({**S, "default": "whisper-1"}, "whisper-1", False),
    "language": ({**S}, "Mã 2 chữ (vi, en…), bỏ trống = tự nhận", False),
    "prompt": ({**S}, "Tên riêng, thuật ngữ để nghe đúng hơn", False),
    "response_format": ({**S, "enum": list(STT_FORMATS), "default": "json"}, "Dạng kết quả", False),
    "timestamp_granularities[]": ({"type": "array", "items": {**S, "enum": ["word", "segment"]}}, "word = mốc từng từ (cần verbose_json)", False),
}
_SAME = {k: SPEECH[k] for k in ("speed", "pace", "language", "seed")}
_ITEM = {"id": {**S, "description": "Tên để nhận ra câu, không trùng. Bỏ trống = số thứ tự"}, "input": {**S, "description": "Câu cần đọc"},
         "voice": {**S, "description": "Giọng riêng của câu"}, **{k: {**sch, "description": d} for k, (sch, d, _) in _SAME.items()}}
BATCH = {
    "items": ({"type": "array", "maxItems": MAX_ITEMS, "items": {"type": "object", "required": ["input"], "properties": _ITEM}},
              "Các câu: {id, input, voice, speed, pace, language, seed}; trường bỏ trống lấy theo giá trị chung bên dưới", True),
    "voice": ({**S, "default": "default"}, "Giọng chung", False), "model": SPEECH["model"], "response_format": SPEECH["response_format"], **_SAME,
    "timestamps": SPEECH["timestamps"],
    "merge": ({**B, "default": False}, "true = thêm 1 file ghép các câu theo thứ tự", False),
    "gap_ms": ({**N, "minimum": 0, "maximum": 10000, "default": 400}, "Khoảng nghỉ giữa 2 câu trong file ghép", False),
}
_FILE = {"file": LISTEN["file"], "response_format": ({**S, "enum": list(FILE_FORMATS), "default": "mp3"}, "Định dạng file", False)}
CONVERT = {
    "file": _FILE["file"], "voice": ({**S, "default": "default"}, "Giọng đọc lại", False), "language": LISTEN["language"],
    "separate": ({**B, "default": False}, "true = tách nhạc nền ra rồi trộn lại với giọng mới", False),
    "keep_timing": ({**B, "default": True}, "true = mỗi câu vừa đúng thời lượng câu gốc", False), "response_format": _FILE["response_format"],
}
DUB = {
    "file": ({**S, "format": "binary"}, "Video tiếng Trung", True),
    "voice_male": ({**S}, "Giọng cho nhân vật nam, bỏ trống = dytool tự chọn", False), "voice_female": ({**S}, "Giọng cho nhân vật nữ, bỏ trống = dytool tự chọn", False),
    "subtitles": ({**B, "default": True}, "In phụ đề tiếng Việt lên video", False),
    "original_audio": ({**S, "enum": ["under", "replace"], "default": "under"}, "under = giữ giọng gốc nhỏ phía sau, replace = bỏ hẳn", False),
}
_HOOK = {"webhook_url": ({**S, "format": "uri"}, "Địa chỉ nhận POST khi việc kết thúc", False)}
_JID = ("jid", "path", S, "Mã việc")
_IDEM = ("Idempotency-Key", "header", S, "Gửi lại cùng mã + cùng nội dung thì nhận lại việc cũ, không đọc 2 lần")
# (phương thức, đường dẫn, tên, mô tả, tham số, thân: json | form, kết quả)
ROUTES = [
    ("GET", "/models", "Danh sách model", "", [], None, "json"),
    ("GET", "/models/{mid}", "1 model", "", [("mid", "path", S, "Mã model")], None, "json"),
    ("GET", "/voices", "Danh sách giọng", "Trả data[]: id, name, language, default.", [], None, "json"),
    ("GET", "/audio/voices", "Danh sách giọng (như /voices)", "", [], None, "json"),
    ("POST", "/audio/speech", "Đọc văn bản, chờ lấy file",
     f"Tối đa {MAX_CHARS} ký tự. Trả thẳng file âm thanh. timestamps=true thì trả JSON: audio (base64), format, duration, words[] (word, start, end), "
     "segments[] (start, end, text), matched (0–1: phần chữ máy nghe lại khớp).", [], ("json", SPEECH), "audio"),
    ("POST", "/audio/speech/jobs", "Giao việc đọc bài dài",
     f"Thân như /audio/speech, tối đa {MAX_LONG} ký tự. Trả 202 và 1 việc ngay; hỏi GET /jobs/{{jid}} mỗi vài giây tới khi status là completed.",
     [_IDEM], ("json", {**SPEECH, **_HOOK}), "job"),
    ("POST", "/audio/transcriptions", "Nghe ra chữ, chờ lấy kết quả", "File tối đa 25 MB, 2 giờ.", [], ("form", LISTEN), "json"),
    ("POST", "/audio/transcriptions/jobs", "Giao việc nghe ra chữ", "File tối đa 200 MB, 2 giờ. Trả 202 và 1 việc.", [_IDEM], ("form", {**LISTEN, **_HOOK}), "job"),
    ("POST", "/audio/batch/jobs", "Giao việc đọc hàng loạt, nhiều giọng",
     f"Tối đa {MAX_ITEMS} câu, mỗi câu {MAX_CHARS} ký tự, cả loạt {MAX_LONG}. Mỗi câu 1 file (items[].audio_url, có ngay khi câu đó xong) + all.zip; merge=true thêm file "
     "ghép ở result.audio_url. Câu lỗi không hỏng câu khác: xem result.failed và items[].error, gọi /retry để đọc lại riêng câu lỗi (còn câu lỗi thì chưa có file ghép).",
     [_IDEM], ("json", {**BATCH, **_HOOK}), "job"),
    ("POST", "/audio/voice-conversion/jobs", "Giao việc đổi giọng",
     f"Đọc lại lời trong file bằng giọng đã lưu. Tối đa 200 MB, 2 giờ (separate=true: {MAX_SEP_S // 60} phút). Kết quả result.audio_url, separate=true có thêm voice và background "
     "trong result.files.", [_IDEM], ("form", {**CONVERT, **_HOOK}), "job"),
    ("POST", "/audio/isolation/jobs", "Giao việc tách giọng khỏi nhạc", f"Tối đa 200 MB, {MAX_SEP_S // 60} phút. Kết quả 2 file vocals, background trong result.files.",
     [_IDEM], ("form", {**_FILE, **_HOOK}), "job"),
    ("POST", "/video/dubbing/jobs", "Giao việc lồng tiếng video",
     "Video tiếng Trung -> lồng tiếng + phụ đề tiếng Việt, xoá chữ Trung trên hình. Tối đa 500 MB, 30 phút; chạy lâu (clip 5 giây mất khoảng 8 phút trên GTX 1050 Ti). Kết quả video.mp4, audio.m4a trong result.files.",
     [_IDEM], ("form", {**DUB, **_HOOK}), "job"),
    ("GET", "/jobs", "Các việc của khoá này", "Mới nhất trước.",
     [("status", "query", {**S, "enum": ["queued", "running", "completed", "failed", "cancelled"]}, "Lọc"), ("limit", "query", {**I, "default": 20, "maximum": 100}, "Số việc"),
      ("after", "query", S, "Lấy tiếp sau mã việc này")], None, "json"),
    ("GET", "/jobs/{jid}", "Trạng thái 1 việc", "", [_JID], None, "job"),
    ("GET", "/jobs/{jid}/audio", "Tải file âm thanh chính", "409 khi việc chưa xong.", [_JID], None, "audio"),
    ("GET", "/jobs/{jid}/files/{name}", "Tải 1 file của việc", "Tên lấy ở result.files, items[].audio_url, items[].srt_url.", [_JID, ("name", "path", S, "Tên file")], None, "audio"),
    ("GET", "/jobs/{jid}/transcript", "Tải chữ / phụ đề / mốc từng từ", "Việc đọc: phải gửi timestamps=true lúc giao.",
     [_JID, ("format", "query", {**S, "enum": list(STT_FORMATS)}, "srt, vtt = phụ đề; verbose_json = mốc từng từ")], None, "json"),
    ("POST", "/jobs/{jid}/cancel", "Huỷ việc", "Đang đọc thì dừng sau đoạn hiện tại.", [_JID], None, "job"),
    ("POST", "/jobs/{jid}/retry", "Làm lại việc lỗi / đã huỷ", "Giữ phần đã làm xong. Việc hàng loạt còn câu lỗi cũng gọi được.", [_JID], None, "job"),
    ("DELETE", "/jobs/{jid}", "Xoá việc và file", "Chỉ xoá được việc đã kết thúc.", [_JID], None, "json"),
    ("GET", "/openapi.json", "Tài liệu này", "", [], None, "json"),
]
JOB = {"type": "object", "properties": {
    "id": S, "object": S, "type": {**S, "enum": ["speech", "transcription", "batch", "conversion", "isolation", "dubbing"]},
    "status": {**S, "enum": ["queued", "running", "cancelling", "completed", "failed", "cancelled"]},
    "stage": {"type": ["string", "null"], "description": "speaking, aligning, encoding, transcribing, separating, dubbing"},
    "progress": {"type": "object", "properties": {"done": I, "total": I, "unit": {**S, "enum": ["chunk", "second", "item", "part", "step"]}}},
    "created_at": I, "started_at": {"type": ["integer", "null"]}, "finished_at": {"type": ["integer", "null"]}, "expires_at": {"type": ["integer", "null"]},
    "error": {"type": ["object", "null"], "properties": {"code": S, "message": S}},
    "result": {"type": ["object", "null"], "properties": {"audio_url": S, "transcript_url": S, "format": S, "duration": N, "matched": N, "completed": I, "failed": I,
        "files": {"type": "array", "items": {"type": "object", "properties": {"name": S, "url": S}}}}},
    "items": {"type": "array", "description": "Chỉ có ở việc hàng loạt", "items": {"type": "object", "properties": {
        "index": I, "id": S, "status": S, "voice": S, "duration": {"type": ["number", "null"]}, "error": {"type": ["object", "null"]}, "audio_url": S, "srt_url": S}}}, "webhook": {**S, "enum": ["pending", "delivered", "failed"]}, "url": S}}
ERROR = {"type": "object", "properties": {"error": {"type": "object", "properties": {
    "message": S, "type": S, "param": {"type": ["string", "null"]}, "code": {"type": ["string", "null"]}}}}}


def spec(url: str) -> dict:
    paths: dict = {}
    ref = lambda n: {"$ref": f"#/components/schemas/{n}"}
    for method, path, title, desc, params, body, out in ROUTES:
        ok = {"audio": {"content": {k: {"schema": {**S, "format": "binary"}} for k in sorted({m for m, _ in FORMATS.values()})}},
              "job": {"content": {"application/json": {"schema": ref("Job")}}},
              "json": {"content": {"application/json": {"schema": {"type": "object"}}}}}[out]
        op = {"summary": title, "operationId": f"{method.lower()}{path}".translate(str.maketrans("/{}.", "____")).strip("_"),
              "parameters": [{"name": n, "in": where, "required": where == "path", "schema": sch, "description": d} for n, where, sch, d in params],
              "responses": {"202" if path.endswith("/jobs") and method == "POST" else "200": {"description": "OK", **ok},
                            "default": {"description": "Lỗi", "content": {"application/json": {"schema": ref("Error")}}}}}
        if desc:
            op["description"] = desc
        if body:
            kind, fields = body
            op["requestBody"] = {"required": True, "content": {"application/json" if kind == "json" else "multipart/form-data": {"schema": {
                "type": "object", "required": [k for k, f in fields.items() if f[2]],
                "properties": {k: {**sch, "description": d} for k, (sch, d, _) in fields.items()}}}}}
        paths.setdefault(path, {})[method.lower()] = op
    return {"openapi": "3.1.0", "info": {"title": "dytool voice API", "version": "1"}, "servers": [{"url": url}],
            "security": [{"bearer": []}], "paths": paths,
            "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}, "schemas": {"Job": JOB, "Error": ERROR}}}


def markdown(url: str) -> str:
    out = [f"""# API giọng nói dytool

Địa chỉ gốc: `{url}` (kiểu OpenAI, dùng được OpenAI SDK với base_url này). Mọi yêu cầu gửi header `Authorization: Bearer <khoá API>`; đọc khoá từ biến
môi trường DYTOOL_API_KEY, đừng ghi vào mã. Máy chỉ đọc 1 việc 1 lúc, vài giây tới vài chục giây mỗi câu: đặt timeout dài (30 phút) hoặc dùng việc nền
(`/audio/speech/jobs`). Kết quả việc nền giữ {KEEP_S // 3600} giờ. Lỗi: `{{"error": {{"message", "code"}}}}`; 429 = đang bận, chờ theo header Retry-After.

Việc nền: POST -> 202 `{{"id", "status": "queued", "url"}}` -> GET url mỗi 3–5 giây tới khi status là completed / failed / cancelled -> tải `result.audio_url`,
`result.transcript_url` (cũng cần header Authorization). progress = {{done, total, unit}} của bước đang làm (stage).

Webhook: gửi kèm `webhook_url` lúc giao việc nền -> khi kết thúc nhận POST `{{"type": "job.completed|job.failed|job.cancelled", "timestamp", "data": <việc>}}`,
ký theo chuẩn Standard Webhooks (webhook-id, webhook-timestamp, webhook-signature) bằng mã ký của khoá (dytool › Giọng nói › API › Kết nối). Trả 2xx trong
10 giây; không thì gửi lại sau 10, 60, 300 giây, cùng webhook-id. Gọi từ máy khác thì webhook_url chỉ được là chính máy đó hoặc https ngoài internet.

Quyền: mỗi khoá bật / tắt riêng Đọc, Nghe ra chữ, Đổi / tách giọng, Lồng tiếng; thiếu quyền -> 403 missing_permission.

Kiểu ElevenLabs: base_url `{url[:-3]}/elevenlabs`, header xi-api-key = khoá dytool. Có text-to-speech (+ /stream, /with-timestamps), voices, models, user,
speech-to-text. voice_id lấy ở GET /v1/voices của cổng này.

MCP: `{url[:-3]}/mcp` (Streamable HTTP, cùng khoá Bearer).

## Đường dẫn"""]
    for method, path, title, desc, params, body, _ in ROUTES:
        out.append(f"\n### {method} {path}\n{title}. {desc}".rstrip())
        out += [f"- `{n}` ({where}): {d}" for n, where, _s, d in params if where != "path"]
        if body:
            out.append("Thân JSON:" if body[0] == "json" else "Thân multipart/form-data:")
            for k, (sch, d, need) in body[1].items():
                extra = [x for x in ("bắt buộc" if need else "", "một trong " + ", ".join(sch["enum"]) if "enum" in sch else "",
                                     f"mặc định {sch['default']}" if "default" in sch else "") if x]
                out.append(f"- `{k}`" + (f" ({'; '.join(extra)})" if extra else "") + f": {d}")
    return "\n".join(out) + "\n"
