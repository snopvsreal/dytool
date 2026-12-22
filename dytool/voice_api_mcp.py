"""MCP cho Claude Code, Codex… ở /mcp của API giọng nói (người dùng 2026-12-23): "đọc file kịch bản này thành mp3" là AI tự gọi.

Tự viết thay gói `mcp` chính thức: chỉ cần công cụ + trả JSON 1 lần (đặc tả cho phép), gói đó kéo thêm chục thư viện vào bản cài. Nói được
2 đời đặc tả: không trạng thái (2026-07-28: mỗi yêu cầu tự ghi phiên bản trong params._meta + header khớp thân) và đời cũ (initialize).
Khoá Bearer, IP, Host do voice_api.Door kiểm trước. Trang web (có Origin lạ) bị chặn. File trên máy chỉ đọc khi gọi từ chính máy này,
đúng đuôi âm thanh / video, không đường mạng; kết quả nằm trong thư mục dữ liệu, trả đường dẫn cho AI tự chép."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

NEW = "2026-07-28"
OLD = ("2025-11-25", "2025-06-18", "2025-03-26")
META = "io.modelcontextprotocol/"
WAIT_S = 45                     # chờ việc xong tới mức này rồi trả mã việc: app gọi thường bỏ cuộc sau ~60 giây
MEDIA = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
INFO = {"name": "dytool-voice", "title": "dytool giọng nói", "version": "1"}
GUIDE = ("Giọng nói tiếng Việt chạy trên máy của người dùng (1 card đồ hoạ, mỗi câu vài giây tới vài chục giây). Bỏ trống voice = giọng mặc định. "
         "Công cụ chờ tối đa 45 giây; chưa xong thì trả job_id, gọi get_job để chờ tiếp. File kết quả giữ 24 giờ ở đường dẫn trả về: "
         "chép sang chỗ người dùng cần.")

_S, _B, _N = {"type": "string"}, {"type": "boolean"}, {"type": "number"}
_VOICE = {**_S, "description": "Tên hoặc mã giọng (list_voices). Bỏ trống = giọng mặc định"}
_SAY = {"voice": _VOICE, "speed": {**_N, "minimum": 0.25, "maximum": 4, "description": "Tốc độ, mặc định 1"},
        "pace": {**_S, "enum": ["relaxed", "flow"], "description": "relaxed = thong thả (mặc định), flow = liền mạch"}}
_FMT = {**_S, "enum": ["mp3", "wav", "flac", "opus", "aac"], "description": "Mặc định mp3"}
_PATH = {**_S, "description": "Đường dẫn đầy đủ tới file âm thanh / video trên máy này"}


def _tool(name: str, title: str, desc: str, props: dict, need=(), ro: bool = False) -> dict:
    return {"name": name, "title": title, "description": desc,
            "inputSchema": {"type": "object", "properties": props, "required": list(need), "additionalProperties": False},
            "annotations": {"readOnlyHint": ro, "destructiveHint": False, "openWorldHint": False}}


TOOLS = [
    _tool("list_voices", "Danh sách giọng", "Các giọng đã lưu trong dytool.", {}, ro=True),
    _tool("speak", "Đọc văn bản", "Đọc 1 bài (tối đa 100.000 ký tự) thành 1 file âm thanh. Viết số bằng chữ số. [pause 500ms] = nghỉ, [[từ|cách đọc]] = sửa cách đọc.",
          {"text": {**_S, "description": "Văn bản cần đọc"}, **_SAY, "format": _FMT, "subtitles": {**_B, "description": "true = kèm phụ đề .srt khớp lời"}}, ["text"]),
    _tool("speak_batch", "Đọc nhiều câu, nhiều giọng", "Mỗi câu 1 file (tối đa 500 câu), kèm file .zip. merge=true: ghép thành 1 file, dùng cho hội thoại nhiều nhân vật.",
          {"items": {"type": "array", "minItems": 1, "maxItems": 500, "items": {"type": "object", "properties": {"text": _S, "id": {**_S, "description": "Tên để nhận ra câu, không trùng"},
                     **_SAY}, "required": ["text"], "additionalProperties": False}}, **_SAY, "format": _FMT,
           "merge": {**_B, "description": "Ghép các câu theo thứ tự"}, "gap_ms": {**_N, "description": "Khoảng nghỉ giữa 2 câu khi ghép, mặc định 400"},
           "subtitles": {**_B, "description": "true = kèm phụ đề .srt"}}, ["items"]),
    _tool("transcribe", "Nghe ra chữ", "Nghe file âm thanh / video ra chữ và phụ đề .srt (tối đa 200 MB, 2 giờ).",
          {"path": _PATH, "language": {**_S, "description": "Mã 2 chữ (vi, en, zh…), bỏ trống = tự nhận"}}, ["path"]),
    _tool("convert_voice", "Đổi giọng", "Đọc lại lời trong file bằng giọng khác, giữ nhịp từng câu.",
          {"path": _PATH, "voice": _VOICE, "keep_background": {**_B, "description": "true = tách và giữ nhạc nền (tối đa 30 phút)"}, "format": _FMT}, ["path"]),
    _tool("isolate_voice", "Tách giọng khỏi nhạc", "Tách file thành 2 file: giọng nói và nhạc nền (tối đa 30 phút).", {"path": _PATH, "format": _FMT}, ["path"]),
    _tool("dub_video", "Lồng tiếng video", "Lồng tiếng + phụ đề tiếng Việt cho video tiếng Trung (tối đa 500 MB, 30 phút). Chạy lâu (clip 5 giây mất khoảng 8 phút trên GTX 1050 Ti): trả job_id, gọi get_job để chờ.",
          {"path": _PATH, "voice_male": {**_S, "description": "Giọng cho nhân vật nam, bỏ trống = dytool tự chọn"},
           "voice_female": {**_S, "description": "Giọng cho nhân vật nữ, bỏ trống = dytool tự chọn"}, "subtitles": {**_B, "description": "false = không in phụ đề"},
           "original_audio": {**_S, "enum": ["under", "replace"], "description": "under = giữ giọng gốc nhỏ phía sau (mặc định), replace = bỏ hẳn"}}, ["path"]),
    _tool("get_job", "Xem việc", "Chờ thêm tối đa 45 giây rồi trả trạng thái và file kết quả của 1 việc.", {"job_id": _S}, ["job_id"], ro=True),
    _tool("cancel_job", "Huỷ việc", "Dừng 1 việc đang chờ hoặc đang làm.", {"job_id": _S}, ["job_id"]),
]
_BY = {t["name"]: t for t in TOOLS}
_NEED = {"speak": "speech", "speak_batch": "speech", "transcribe": "listen", "convert_voice": "convert", "isolate_voice": "convert", "dub_video": "dub"}


class Rpc(Exception):
    def __init__(self, code: int, message: str, status: int = 200, data=None):
        super().__init__(message)
        self.code, self.status, self.data = code, status, data


def local_file(path) -> Path:
    """File âm thanh / video có thật trên ổ của máy này."""
    from .voice_api import MAX_VIDEO, Err
    bad = lambda m, c="invalid_path": Err(400, m, c, "path")
    if not isinstance(path, str) or not path.strip() or "\0" in path:
        raise bad("Thiếu path: đường dẫn đầy đủ tới file")
    unc = lambda p: str(p).replace("/", "\\").startswith("\\\\")
    p = Path(path.strip())
    if unc(p) or not p.is_absolute():       # đường mạng: chỉ cần hỏi là Windows đã gửi thông tin đăng nhập đi
        raise bad("path phải là đường dẫn đầy đủ trên ổ của máy này, ví dụ D:\\ghi-am\\a.mp3")
    try:
        p = p.resolve(strict=True)
    except (OSError, ValueError) as e:
        raise bad("Không thấy file này", "file_not_found") from e
    if unc(p) or not p.is_file():
        raise bad("Không phải file trên ổ của máy này")
    if p.suffix.lower() not in MEDIA:
        raise bad("Không phải file âm thanh / video: " + ", ".join(sorted(MEDIA)))
    if not 0 < p.stat().st_size <= MAX_VIDEO:
        raise bad("File trống hoặc quá 500 MB")
    return p


def _args(name: str, a) -> dict:
    """Kiểm theo inputSchema ở mức đủ dùng: tên lạ, thiếu, sai kiểu -> báo rõ để AI sửa rồi gọi lại."""
    from .voice_api import Err
    kinds = {"string": str, "boolean": bool, "number": (int, float), "array": list, "object": dict}

    def check(v, sch, at):
        if not isinstance(v, kinds[sch["type"]]) or sch["type"] == "number" and isinstance(v, bool):
            raise Err(400, f"{at} phải là kiểu {sch['type']}", "invalid_value", at)
        if "enum" in sch and v not in sch["enum"]:
            raise Err(400, f"{at} phải là 1 trong: {', '.join(sch['enum'])}", "invalid_value", at)
        if sch["type"] == "array":
            for i, x in enumerate(v):
                check(x, sch["items"], f"{at}[{i}]")
        if sch["type"] == "object":
            if odd := set(v) - set(sch["properties"]):
                raise Err(400, f"{at} có tham số lạ: {', '.join(sorted(odd))[:100]}. Dùng: {', '.join(sch['properties']) or '(không có)'}", "invalid_value", at)
            for k in sch.get("required", ()):
                if v.get(k) is None:
                    raise Err(400, f"Thiếu {at}.{k}", "missing_value", k)
            for k, x in v.items():
                if x is not None:
                    check(x, sch["properties"][k], f"{at}.{k}")
    check(a, _BY[name]["inputSchema"], "arguments")
    return {k: v for k, v in a.items() if v is not None}


def add(app, api) -> None:
    from .voice_api import MAX_AUDIO_LONG, Err, denied

    def answer(r: dict, base: str, near: bool) -> dict:
        """Việc -> gọn cho AI đọc: máy này thì đường dẫn file, máy khác thì địa chỉ tải (cần khoá)."""
        v, d = api.view(r, base), api.box.dir(r)
        out = {"job_id": r["id"], "status": v["status"]}
        if v["status"] in ("queued", "running", "cancelling"):
            return {**out, "stage": v["stage"], "progress": v["progress"], "next": "Chưa xong: gọi get_job với job_id này"}
        if v["error"]:
            return {**out, "error": v["error"]["message"]}
        res, at = v["result"], lambda f, url: str(f.resolve()) if near else url
        out["duration_seconds"] = res["duration"]
        if f := api.main_file(r):
            out["file"] = at(f, res["audio_url"])
        if (f := d / "transcript.srt").is_file():
            out["subtitles"] = at(f, res["transcript_url"] + "?format=srt")
        if r["kind"] == "transcription":
            t = json.loads((d / "transcript.json").read_text("utf-8"))
            text = " ".join(s[2] for s in t["segs"])
            out.update(language=t["language"], text=text[:20_000], **({"text_cut": f"Còn {len(text) - 20_000} ký tự, xem trong file subtitles"} if len(text) > 20_000 else {}))
        if "files" in res:
            out["files"] = [at(d / f["name"], f["url"]) for f in res["files"]]
        if "items" in v:
            out["items"] = [{"id": x["id"], **({"file": at(d / "items" / x["audio_url"].rsplit("/", 1)[1], x["audio_url"])} if "audio_url" in x else
                             {"error": (x["error"] or {}).get("message")})} for x in v["items"]]
        return out

    def begin(name: str, a: dict, key: dict, near: bool, row: dict) -> dict:
        """Giao việc -> bản ghi việc nền."""
        if name in ("speak", "speak_batch"):
            b = {"voice": "default", **{k: a[k] for k in ("voice", "speed", "pace", "merge", "gap_ms") if k in a}, "response_format": a.get("format", "mp3"),
                 "timestamps": a.get("subtitles", False)}
            if name == "speak":
                return api.give_speech(key, {**b, "input": a["text"]}, row)[0]
            return api.give_batch(key, {**b, "items": [{**{k: v for k, v in x.items() if k != "text" and v is not None}, "input": x["text"]} for x in a["items"]]}, row)[0]
        if not near:
            raise Err(403, "Chỉ đọc được file khi gọi từ chính máy chạy dytool. Máy khác: gửi file qua POST /v1/audio/…/jobs", "local_only")
        path = local_file(a["path"])
        api.box.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="up_", dir=api.box.root, ignore_cleanup_errors=True) as t:
            src = Path(t) / "in.bin"            # chép trước, ngoài khoá của kho việc; băm + đo độ dài đúng bản đã chép
            shutil.copyfile(path, src)
            with open(src, "rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            if name != "dub_video" and src.stat().st_size > MAX_AUDIO_LONG:
                raise Err(400, "File quá 200 MB", "file_too_large", "path")
            size, fill = src.stat().st_size, lambda d: shutil.move(src, d / "in.bin")
            if name == "transcribe":
                q = {"format": "srt", "language": (a.get("language") or "").lower() or None, "prompt": "", "words": False, "size": size}
                return api.give_listen(key, q, fill, sha)[0]
            if name == "dub_video":
                return api.give_file(key, "dubbing", {k: v for k, v in a.items() if k != "path"}, src, sha, size, fill, row)[0]
            b = {"response_format": a.get("format"), "voice": a.get("voice"), "separate": a.get("keep_background", False)}
            return api.give_file(key, "conversion" if name == "convert_voice" else "isolation", b, src, sha, size, fill, row)[0]

    async def call(request: Request, name: str, a: dict) -> dict:
        key, near = request.scope["dy"]["key"], request.scope["dy"]["ip"] in ("127.0.0.1", "::1")
        base, row = str(request.base_url).rstrip("/") + "/v1", {"at": time.time(), "key": key["name"], "ip": request.scope["dy"]["ip"], "what": "MCP · " + _BY[name]["title"]}
        try:
            if bad := denied(key, _NEED.get(name)):
                raise bad
            a = _args(name, a)
            if name == "list_voices":
                vs = await run_in_threadpool(api.voices)
                return {"voices": [{"name": p.get("name") or p["id"], "id": p["id"], "language": p.get("language") or "vi",
                                    **({"default": True} if p["id"] == api.set.get("voice") else {})} for p in vs]}
            if name in ("get_job", "cancel_job"):
                r = await run_in_threadpool(api.box.get, a["job_id"], key["id"])
                if not r:
                    raise Err(404, "Không có việc này: sai mã, của khoá khác, hoặc đã hết hạn 24 giờ", "job_not_found")
                if name == "cancel_job":
                    await run_in_threadpool(api.kept_cancel, r)
                    return answer(r, base, near)
            else:
                r = await run_in_threadpool(begin, name, a, key, near, row)
            end = time.monotonic() + WAIT_S
            while r["status"] in ("queued", "running") and time.monotonic() < end and not await request.is_disconnected():
                await asyncio.sleep(0.3)        # ngắt kết nối thì việc vẫn làm tiếp, get_job lấy lại được
            return await run_in_threadpool(answer, r, base, near)
        except Err as e:
            api.note({**row, "status": e.status, "note": e.message, "secs": round(time.time() - row["at"], 1)})
            raise

    def check_new(request: Request, method: str, params: dict) -> None:
        h, ver = request.headers, params["_meta"][META + "protocolVersion"]
        if ver != NEW:
            raise Rpc(-32022, "Unsupported protocol version", 400, {"supported": [NEW], "requested": ver})
        name = h.get("mcp-name", "")
        if name.startswith("=?base64?") and name.endswith("?="):
            try:
                name = base64.b64decode(name[9:-2], validate=True).decode("utf-8")
            except ValueError as e:
                raise Rpc(-32020, "Header mismatch: Mcp-Name is malformed", 400) from e
        for k, got, want in (("MCP-Protocol-Version", h.get("mcp-protocol-version"), ver), ("Mcp-Method", h.get("mcp-method"), method),
                             *((("Mcp-Name", name, params.get("name")),) if method == "tools/call" else ())):
            if got != want:
                raise Rpc(-32020, f"Header mismatch: {k} header does not match body", 400)

    async def handle(request: Request, m: dict):
        method, params = m["method"], m.get("params") or {}
        if not isinstance(params, dict):
            raise Rpc(-32602, "params must be an object")
        meta = params.get("_meta")
        new = isinstance(meta, dict) and META + "protocolVersion" in meta
        hv = request.headers.get("mcp-protocol-version")
        if new:
            check_new(request, method, params)
        elif hv == NEW:
            raise Rpc(-32020, "Header mismatch: params._meta has no protocol version", 400)
        elif hv and hv not in OLD:
            raise Rpc(-32022, "Unsupported protocol version", 400, {"supported": [NEW, *OLD], "requested": hv})
        done = lambda d, cache=False: {**({"resultType": "complete", **({"ttlMs": 300_000, "cacheScope": "private"} if cache else {})} if new else {}), **d}
        if method == "server/discover" and new:
            return done({"supportedVersions": [NEW], "capabilities": {"tools": {}}, "instructions": GUIDE, "_meta": {META + "serverInfo": INFO}}, True)
        if method == "initialize" and not new:
            ask = params.get("protocolVersion")
            return {"protocolVersion": ask if ask in OLD else OLD[0], "capabilities": {"tools": {}}, "serverInfo": INFO, "instructions": GUIDE}
        if method == "ping" and not new:
            return {}
        if method == "tools/list":
            return done({"tools": [t for t in TOOLS if not denied(request.scope["dy"]["key"], _NEED.get(t["name"]))]}, True)
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in _BY:
                raise Rpc(-32602, f"Unknown tool: {str(name)[:60]}")
            try:
                out, bad = await call(request, name, params.get("arguments") or {}), False
                bad = out.get("status") == "failed"
            except Err as e:
                out, bad = {"error": e.message}, True
            return done({"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "isError": bad})
        raise Rpc(-32601, f"Method not found: {method[:60]}", 404 if new else 200)

    @app.post("/mcp")
    async def mcp(request: Request):
        rid = None
        try:
            origin = request.headers.get("origin")
            if origin and (urlsplit(origin).hostname or "") not in ("localhost", "127.0.0.1"):
                raise Rpc(-32600, "Origin not allowed", 403)
            try:
                m = json.loads(await request.body())
            except (ValueError, RecursionError) as e:
                raise Rpc(-32700, "Parse error", 400) from e
            if not isinstance(m, dict) or m.get("jsonrpc") != "2.0":
                raise Rpc(-32600, "Invalid Request: one JSON-RPC 2.0 message per POST", 400)
            if "id" not in m or "method" not in m:          # thông báo / câu trả lời của app gọi: nhận rồi thôi
                return Response(status_code=202)
            if isinstance(m["id"], bool) or not isinstance(m["id"], (str, int)) or not isinstance(m["method"], str):
                raise Rpc(-32600, "Invalid Request", 400)
            rid = m["id"]
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": await handle(request, m)})
        except Rpc as e:
            err = {"code": e.code, "message": str(e), **({"data": e.data} if e.data else {})}
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": err}, e.status)
        except Err:
            raise
        except Exception as e:          # noqa: BLE001 — chi tiết vào nhật ký, không gửi ra ngoài
            api.note({"at": time.time(), "key": request.scope["dy"]["key"]["name"], "ip": request.scope["dy"]["ip"], "what": "MCP", "status": 500,
                      "note": f"{type(e).__name__}: {e}"[:300]})
            return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": -32603, "message": "Internal error"}}, 500)
