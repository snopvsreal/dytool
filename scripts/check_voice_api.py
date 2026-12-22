"""Kiểm tra API giọng nói không cần card đồ hoạ: giọng đọc + Whisper giả, còn lại (HTTP, hàng chờ, ổ đĩa, FFmpeg) là thật.
  uv run --no-sync python scripts/check_voice_api.py"""
import base64, http.server, io, json, shutil, subprocess, sys, tempfile, threading, time, wave, zipfile          # noqa: E401
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
import httpx                                                    # noqa: E402
import numpy as np                                              # noqa: E402
import soundfile as sf                                          # noqa: E402

from dytool import dub, services, subtitles, voice_align, voice_api, voice_api_docs, voice_api_eleven, voice_api_hook, voice_api_jobs, voice_api_mcp, voice_api_more, vs_api     # noqa: E402

GATE, SPOKEN, BODY, FAIL, SEPS = threading.Event(), [], [], set(), []
GATE.set()
PROF = {"id": "v1", "name": "Trúc Ly", "language": "vi", "seed": 5}


def fake_speech(self, body):
    SPOKEN.append(body["input"])
    BODY.append(body)
    GATE.wait(20)
    if any(x in body["input"] for x in FAIL):
        return httpx.Response(500, json={"detail": "giả lỗi"})
    n = int(voice_api.SR * (body.get("duration") or max(0.3, len(body["input"].split()) * 0.1)))
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(voice_api.SR)        # noqa: E702
        w.writeframes((np.sin(np.arange(n) / 9) * 8000).astype("<i2").tobytes())
    return httpx.Response(200, content=b.getvalue())


dub.VoiceStudio._speech = fake_speech
vs_api.profiles = lambda cfg: [PROF, {"id": "v2", "name": "Thanh Bình", "language": "vi"}]


def fake_separate(src, work):                   # "giọng" = 3/4, "nhạc" = 1/4: cộng lại phải ra bản gốc
    x, sr = sf.read(src, dtype="float32", always_2d=True)
    SEPS.append(len(x) / sr)
    out = work / "sep" / "htdemucs"
    out.mkdir(parents=True, exist_ok=True)
    for name, k in (("vocals", 0.75), ("no_vocals", 0.25)):
        sf.write(out / f"{name}.wav", x * k, sr, subtype="PCM_16")
    return out / "vocals.wav", out / "no_vocals.wav"


dub.separate = fake_separate
services.vs_model_ready = lambda: True
HEAR = [None]
voice_align.hear = lambda pcm, rate, lang: HEAR[0] or []


class Seg:
    def __init__(self, a, b, t):
        self.start, self.end, self.text = a, b, t
        self.words = [type("W", (), {"start": a, "end": b, "word": t})()]


class Fake:
    def transcribe(self, audio, **k):
        return iter([Seg(0, 1, " Xin chào"), Seg(1, 2, " các bạn")]), type("I", (), {"language": "vi"})()


subtitles._whisper = lambda m: Fake()
tmp = Path(tempfile.mkdtemp())


GOT, REPLY = [], [500, 204]


class Sink(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        GOT.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["content-length"]))))
        self.send_response(REPLY.pop(0) if REPLY else 204)
        self.end_headers()

    def log_message(self, *a):
        pass


def third(api, A):
    """Đợt 3: quyền từng khoá, webhook, kiểu ElevenLabs, lồng tiếng video."""
    wait = lambda j, c=A: until(lambda: (v := c.get(j["url"]).json())["status"] in ("completed", "failed", "cancelled") and v)
    say = {"voice": "v1", "input": "Xin chào các bạn."}
    HEAR[0] = [(0.0, 0.2, "xin"), (0.2, 0.4, "chào")]
    # --- quyền
    tok = api.new_key("ít", ["listen"])
    C = httpx.Client(base_url="http://127.0.0.1:3987/v1", headers={"Authorization": "Bearer " + tok}, timeout=30)
    kid = next(k["id"] for k in api.keys if k["name"] == "ít")
    r = C.post("/audio/speech", json=say)
    ok("thiếu quyền -> 403", r.status_code == 403 and r.json()["error"]["code"] == "missing_permission", r.text)
    ok("mọi đường dẫn POST tạo việc đều cần quyền", all(voice_api.scope_of(p.path) for p in voice_api.build_app(api).app.routes
       if "POST" in getattr(p, "methods", ()) and "{jid}" not in p.path and p.path != "/mcp"))
    ok("kiểu ElevenLabs cũng kiểm quyền", C.post("http://127.0.0.1:3987/elevenlabs/v1/text-to-speech/v1", json={"text": "a"}).status_code == 403)
    ok("xem giọng thì được", C.get("/voices").status_code == 200)
    m = lambda method, p=None: C.post("http://127.0.0.1:3987/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": p or {}}).json()["result"]
    ok("MCP chỉ hiện công cụ có quyền", [t["name"] for t in m("tools/list")["tools"]] == ["list_voices", "transcribe", "get_job", "cancel_job"])
    ok("MCP gọi công cụ không có quyền -> lỗi", m("tools/call", {"name": "speak", "arguments": {"text": "a"}})["isError"])
    api.set_scope(kid, "speech", True)
    ok("bật quyền có hiệu lực ngay", C.post("/audio/speech", json=say).status_code == 200)
    GATE.clear(); SPOKEN.clear()                                    # noqa: E702
    j1, j2 = (C.post("/audio/speech/jobs", json=say).json() for _ in range(2))
    until(lambda: SPOKEN)
    api.set_scope(kid, "speech", False)
    GATE.set()
    ok("tắt quyền: việc còn chờ không chạy nữa", wait(j2, C)["error"]["code"] == "missing_permission")
    old = next(k for k in api.keys if k["name"] == "A")
    ok("khoá mới mặc định đủ quyền", old["scopes"] == list(voice_api.SCOPES))
    del old["scopes"]
    ok("khoá cũ chưa có trường quyền vẫn dùng được", A.post("/audio/speech", json=say).status_code == 200)

    # --- webhook
    srv = http.server.HTTPServer(("127.0.0.1", 0), Sink)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://localhost:{srv.server_port}/nhan?x=1".replace("nhan", "in")
    voice_api_hook.TRIES = (0, 1, 1, 1)
    j = A.post("/audio/speech/jobs", json={**say, "webhook_url": url}).json()
    ok("webhook chờ", j["webhook"] == "pending", j)
    v = until(lambda: (v := A.get(j["url"]).json())["webhook"] == "delivered" and v)
    ok("lỗi 500 thì gửi lại, cùng mã sự kiện", len(GOT) == 2 and GOT[0][1]["webhook-id"] == GOT[1][1]["webhook-id"] and GOT[0][0] == "/in?x=1", GOT)
    path, h, raw = GOT[-1]
    d = json.loads(raw)
    ok("nội dung: trạng thái + chỗ tải, không có chữ của bài", d["type"] == "job.completed" and d["data"]["id"] == j["id"] and d["data"]["result"]["audio_url"] == v["result"]["audio_url"]
       and "Xin chào" not in raw.decode(), d)
    sec = api.hook_secret(old["id"])
    ok("chữ ký đúng chuẩn Standard Webhooks", h["webhook-signature"] == voice_api_hook.sign(sec, h["webhook-id"], int(h["webhook-timestamp"]), raw) and sec.startswith("whsec_")
       and abs(int(h["webhook-timestamp"]) - time.time()) < 20)
    GOT.clear()
    wav = {"file": ("a.wav", A.get(v["result"]["audio_url"]).content)}
    j = A.post("/audio/transcriptions/jobs", files=wav, data={"webhook_url": url}).json()
    until(lambda: GOT)
    ok("webhook qua form", json.loads(GOT[0][2])["data"]["id"] == j["id"])
    GOT.clear(); FAIL.add("hỏng")                                   # noqa: E702
    A.post("/audio/speech/jobs", json={**say, "input": "hỏng rồi", "webhook_url": url})
    until(lambda: GOT)
    ok("việc lỗi cũng báo", json.loads(GOT[0][2])["type"] == "job.failed")
    FAIL.clear()
    REPLY[:] = [500] * 9
    j = A.post("/audio/speech/jobs", json={**say, "webhook_url": url}).json()
    ok("gửi 4 lần không được thì thôi", until(lambda: (v := A.get(j["url"]).json())["webhook"] == "failed" and v)["status"] == "completed" and len(GOT) == 5, len(GOT))
    REPLY.clear()
    for bad in ("ftp://a/b", "http://u:p@localhost/x", "http://127.0.0.1:3987/v1", "http://127.0.0.1:3910/x", "http://169.254.169.254/latest", "http://0.0.0.0/x", "khong", 5,
                "http://may-khong-co.invalid/x"):
        ok(f"webhook_url {bad} -> 400", A.post("/audio/speech/jobs", json={**say, "webhook_url": bad}).status_code == 400)

    def far(u):
        try:
            return voice_api_hook.target(u, "192.168.1.50", {3920})[0]
        except ValueError:
            return None
    ok("máy khác: chỉ về chính nó hoặc https internet", far("http://192.168.1.50:5678/x") == "192.168.1.50" and far("https://1.1.1.1/x") == "1.1.1.1"
       and not any(map(far, ("http://127.0.0.1:9/x", "http://192.168.1.51/x", "http://1.1.1.1/x", "http://[::ffff:127.0.0.1]/x"))))
    srv.shutdown()

    # --- kiểu ElevenLabs
    E = httpx.Client(base_url="http://127.0.0.1:3987/elevenlabs", headers={"xi-api-key": A.headers["authorization"].split()[1]}, timeout=30)
    ok("voices", [x["voice_id"] for x in E.get("/v1/voices").json()["voices"]] == ["v1", "v2"])
    v = E.get("/v2/voices", params={"page_size": 1}).json()
    ok("v2 chia trang", v["has_more"] and E.get("/v2/voices", params={"page_size": 1, "next_page_token": v["next_page_token"]}).json()["voices"][0]["voice_id"] == "v2")
    for fmt, mime, head in (("mp3_44100_128", "audio/mpeg", b""), ("pcm_16000", "audio/pcm", b""), ("wav_44100", "audio/wav", b"RIFF"), ("opus_48000_64", "audio/ogg", b"OggS"), ("ulaw_8000", "audio/basic", b"")):
        r = E.post("/v1/text-to-speech/v1", params={"output_format": fmt}, json={"text": "Xin chào", "model_id": "eleven_v3"})
        ok("đọc ra " + fmt, r.status_code == 200 and r.headers["content-type"].startswith(mime) and r.content.startswith(head) and len(r.content) > 300, r.text[:200])
    ok("đường /stream", len(E.post("/v1/text-to-speech/v1/stream", json={"text": "Xin chào"}).content) > 300)
    BODY.clear()
    r = E.post("/v1/text-to-speech/v1/with-timestamps", json={"text": "Xin chào [pause 200ms] các bạn!", "voice_settings": {"stability": 0.4, "speed": 1.1}, "seed": 9}).json()
    al = r["alignment"]
    ok("mốc từng ký tự đủ chữ, không lùi", "".join(al["characters"]) == "Xin chào [pause 200ms] các bạn!" and al["character_end_times_seconds"] == sorted(al["character_end_times_seconds"])
       and all(a <= b for a, b in zip(al["character_start_times_seconds"], al["character_end_times_seconds"])), al)
    ok("dùng speed + seed", BODY[-1]["speed"] == 1.1 and BODY[-1]["seed"] == 9, BODY[-1])
    r = E.post("/v1/text-to-speech/21m00Tcm4TlvDq8ikWAM", json={"text": "a"})
    ok("giọng lạ -> 404 dạng ElevenLabs", r.status_code == 404 and r.json()["detail"]["status"] == "voice_not_found", r.text)
    ok("sai khoá -> 401 dạng ElevenLabs", "detail" in httpx.get("http://127.0.0.1:3987/elevenlabs/v1/voices", headers={"xi-api-key": "x"}).json())
    ok("output_format lạ -> 400", E.post("/v1/text-to-speech/v1", params={"output_format": "mp3_1"}, json={"text": "a"}).status_code == 400)
    r = E.post("/v1/speech-to-text", files=wav, data={"model_id": "scribe_v2", "language_code": "vie"}).json()
    ok("nghe ra chữ", r["text"] == "Xin chào các bạn" and [w["type"] for w in r["words"]] == ["word", "spacing", "word"], r)
    ok("models, user", E.get("/v1/models").json()[0]["can_do_text_to_speech"] and E.get("/v1/user").json()["subscription"]["status"] == "active")

    # --- lồng tiếng video (luồng edit giả, tiến trình + khoá thật)
    from dytool import progress
    clip = tmp / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=128x128:d=2", "-f", "lavfi", "-i", "sine=d=2", "-shortest", str(clip)], check=True)
    ok("app chưa nối luồng edit -> 503", A.post("/video/dubbing/jobs", files={"file": ("v.mp4", clip.read_bytes())}).status_code == 503)
    hold, seen = threading.Event(), []

    def edit_file(pid, src, dst, label="", should_stop=None, page=None):
        seen.append((json.loads(page["settings"]), src.name))
        progress.begin("edit", "Lồng tiếng file", "API", "", label)
        try:
            progress.step("Dịch")
            while not hold.wait(0.05):
                progress.check()
            shutil.copyfile(src, dst)
        finally:
            progress.end()
    api.dub_file = edit_file
    up = {"file": ("v.mp4", clip.read_bytes())}
    j = A.post("/video/dubbing/jobs", files=up, data={"voice_female": "Thanh Bình", "original_audio": "replace", "subtitles": "false"}).json()
    until(lambda: seen)
    ok("đang lồng tiếng vẫn đọc được yêu cầu gấp", A.post("/audio/speech", json=say).status_code == 200)
    until(lambda: A.get(j["url"]).json()["progress"]["done"] == 1)
    hold.set()
    v = wait(j)
    ok("ra video + tiếng", v["status"] == "completed" and [x["name"] for x in v["result"]["files"]] == ["video.mp4", "audio.m4a"]
       and A.get(v["result"]["files"][0]["url"]).headers["content-type"] == "video/mp4", v)
    ok("đúng cài đặt gửi kèm", seen[0][0]["voice_female_profile"] == "v2" and seen[0][0]["dub_orig"] == "replace" and not seen[0][0]["subs_enabled"], seen)
    ok("dọn file gốc", sorted(x.name for x in api.box.dir(api.box.get(v["id"])).iterdir()) == ["audio.m4a", "job.json", "video.mp4"])
    hold.clear(); seen.clear()                                      # noqa: E702
    j = A.post("/video/dubbing/jobs", files=up).json()
    until(lambda: seen)
    A.post(f"/jobs/{j['id']}/cancel")
    ok("huỷ = dừng đúng việc đó", wait(j)["status"] == "cancelled" and progress.snapshot() is None)
    j = A.post("/video/dubbing/jobs", files=up).json()
    until(lambda: len(seen) == 2 and progress.snapshot())
    progress.cancel()
    v = wait(j)
    ok("huỷ theo nhãn không đụng việc khác", progress.cancel("việc khác") == "none")
    ok("bấm Dừng trong dytool -> việc huỷ, có lý do", v["status"] == "cancelled" and "Đã dừng" in v["error"]["message"], v)
    ok("không phải video -> 400", A.post("/video/dubbing/jobs", files=wav).status_code == 400)


def more(api, A, B, wav):
    """Đợt 2: hàng loạt, đổi giọng, tách nhạc, MCP."""
    wait = lambda j: until(lambda: (v := A.get(j["url"]).json())["status"] in ("completed", "failed", "cancelled") and v)
    HEAR[0] = [(0.0, 0.1, "một")]
    items = [{"id": "mở", "input": "Một câu."}, {"id": "CON", "input": "Hai câu hỏng.", "voice": "Thanh Bình"}, "Ba câu."]
    FAIL.add("hỏng"); BODY.clear()                                  # noqa: E702
    b = {"items": items, "voice": "v1", "merge": True, "timestamps": True, "gap_ms": 500, "response_format": "wav"}
    j = A.post("/audio/batch/jobs", json=b)
    ok("hàng loạt -> 202", j.status_code == 202, j.text)
    v = wait(j.json())
    st = [x["status"] for x in v["items"]]
    ok("câu lỗi không hỏng câu khác", v["status"] == "completed" and st == ["completed", "failed", "completed"] and v["result"]["failed"] == 1, v)
    ok("mỗi câu đúng giọng", [x["voice"] for x in BODY] == ["v1", "v2", "v1"], BODY)
    ok("thiếu câu thì chưa ghép", "audio_url" not in v["result"] and [f["name"] for f in v["result"]["files"]] == ["all.zip"], v["result"])
    ok("tải riêng từng câu + srt", A.get(v["items"][0]["audio_url"]).content[:4] == b"RIFF" and "Một câu" in A.get(v["items"][0]["srt_url"]).text)
    ok("file lạ / đường dẫn lạ -> 404", all(A.get(f"/jobs/{v['id']}/files/{x}").status_code == 404 for x in ("job.json", "plan.json", "..%2Fjob.json", "002.wav")))
    FAIL.clear(); BODY.clear()                                      # noqa: E702
    ok("làm lại việc còn câu lỗi", A.post(f"/jobs/{v['id']}/retry").status_code == 200)
    v = wait(v)
    ok("chỉ đọc lại câu lỗi, giờ có file ghép", len(BODY) == 1 and v["result"]["failed"] == 0 and "audio_url" in v["result"], (len(BODY), v["result"]))
    with wave.open(io.BytesIO(A.get(v["result"]["audio_url"]).content)) as w:
        got = w.getnframes() / w.getframerate()
    ok("độ dài ghép = các câu + khoảng nghỉ", abs(got - sum(x["duration"] for x in v["items"]) - 1.0) < 0.05 and abs(got - v["result"]["duration"]) < 0.05, got)
    t = A.get(v["result"]["transcript_url"]).json()
    ok("mốc bài ghép dời theo câu", t["segments"][1]["start"] >= v["items"][0]["duration"] + 0.49 and len(t["words"]) == 7, t["segments"])
    z = zipfile.ZipFile(io.BytesIO(A.get(v["result"]["files"][-1]["url"]).content))
    ok("zip: tên an toàn, đủ file, có manifest", sorted(z.namelist()) == ["001-mở.srt", "001-mở.wav", "002-CON.srt", "002-CON.wav", "003.srt", "003.wav", "manifest.json",
                                                                       "merged.wav"], z.namelist())
    ok("danh sách việc không kèm từng câu", "items" not in A.get("/jobs").json()["data"][0])
    ok("xong hẳn thì dọn bài gửi + PCM", not list(api.box.dir(api.box.get(v["id"])).rglob("*.raw")) and not (api.box.dir(api.box.get(v["id"])) / "plan.json").exists())
    r = api.box.get(v["id"])
    ok("mở lại app: việc đã xong vẫn là xong", voice_api_jobs.Box(api.box.root).get(v["id"])["status"] == "completed" and "drop" not in r["result"])
    ok("làm lại việc đã xong hẳn -> 409", A.post(f"/jobs/{v['id']}/retry").status_code == 409)
    for what, bad in (("rỗng", {"items": []}), ("id trùng", {"items": [{"id": "a", "input": "x"}, {"id": "a", "input": "y"}]}), ("giọng lạ", {"items": [{"input": "x", "voice": "ai"}]}),
                      ("tham số lạ trong câu", {"items": [{"input": "x", "text": "y"}]}), ("quá dài", {"items": ["ab " * 1300] * 30}), ("gap_ms", {"items": ["x"], "gap_ms": -1})):
        r = A.post("/audio/batch/jobs", json={"voice": "v1", **bad})
        ok(f"hàng loạt sai ({what}) -> 400", r.status_code == 400 and "error" in r.json(), r.text)
    FAIL.add("hỏng")
    v = wait(A.post("/audio/batch/jobs", json={"voice": "v1", "items": ["hỏng 1", "hỏng 2"]}).json())
    ok("mọi câu lỗi -> việc lỗi", v["status"] == "failed" and v["error"]["code"] == "speech_failed", v)
    FAIL.clear(); GATE.clear(); SPOKEN.clear()                      # noqa: E702
    j = A.post("/audio/batch/jobs", json={"voice": "v1", "items": ["câu một", "câu hai", "câu ba"]}).json()
    until(lambda: SPOKEN)
    A.post(f"/jobs/{j['id']}/cancel"); GATE.set()                   # noqa: E702
    ok("huỷ giữa loạt", wait(j)["status"] == "cancelled")
    A.post(f"/jobs/{j['id']}/retry")
    ok("làm tiếp, không đọc lại câu đã xong", wait(j)["result"]["completed"] == 3 and SPOKEN.count("câu một") <= 2 and SPOKEN[-2:] == ["câu hai", "câu ba"], SPOKEN)

    # --- tách nhạc
    sr = voice_api_more.SEP_SR
    ok("chia khúc phủ hết, chồng đúng", voice_api_more.sep_parts(300, 1) == [(0, 121), (120, 241), (240, 300)] and voice_api_more.sep_parts(130, 1) == [(0, 130)])
    old, voice_api_more.SEP_S, voice_api_more.SEP_TAIL = (voice_api_more.SEP_S, voice_api_more.SEP_TAIL), 2, 1
    song = np.stack([np.sin(np.arange(sr * 7) / 40) * 0.5, np.sin(np.arange(sr * 7) / 90) * 0.4], 1).astype("float32")
    f = io.BytesIO(); sf.write(f, song, sr, format="WAV", subtype="PCM_16")      # noqa: E702
    form = {"file": ("bai.wav", f.getvalue())}
    v = wait(A.post("/audio/isolation/jobs", files=form, data={"response_format": "wav"}).json())
    ok("tách nhạc ra 2 file", v["status"] == "completed" and [x["name"] for x in v["result"]["files"]] == ["vocals.wav", "background.wav"] and len(SEPS) == 3, (v, SEPS))
    a, c = (sf.read(io.BytesIO(A.get(x["url"]).content), dtype="float32")[0] for x in v["result"]["files"])
    ok("ghép khúc không lệch, không hở (giọng + nhạc = gốc)", a.shape == song.shape and np.abs(a + c - song).max() < 0.002, (a.shape, np.abs(a + c - song).max()))
    ok("dọn file tạm", sorted(x.name for x in api.box.dir(api.box.get(v["id"])).iterdir()) == ["background.wav", "job.json", "vocals.wav"])
    ok("file rác -> việc lỗi rõ ràng", wait(A.post("/audio/isolation/jobs", files={"file": ("a.wav", b"abc")}).json())["error"]["code"] == "invalid_audio")

    # --- đổi giọng (Whisper giả: 0–1 "Xin chào", 1–2 "các bạn")
    BODY.clear()
    v = wait(A.post("/audio/voice-conversion/jobs", files=form, data={"voice": "Thanh Bình", "separate": "true", "response_format": "wav"}).json())
    ok("đổi giọng xong, đủ 3 file", v["status"] == "completed" and len(v["result"]["files"]) == 3, v)
    ok("mỗi câu vừa thời lượng gốc, đúng giọng", [(x["duration"], x["voice"]) for x in BODY] == [(1.0, "v2")] * 2, BODY)
    x = sf.info(io.BytesIO(A.get(v["result"]["audio_url"]).content))
    ok("dài bằng file gốc, giữ 2 kênh hoà âm", abs(x.duration - 7) < 0.05 and x.samplerate == sr, x)
    ok("có phụ đề", A.get(v["result"]["transcript_url"], params={"format": "srt"}).text.startswith("1\n00:00:00"))
    v = wait(A.post("/audio/voice-conversion/jobs", files=form, data={"voice": "v1", "keep_timing": "false"}).json())
    ok("không giữ nhịp, không tách nhạc", v["status"] == "completed" and v["result"]["duration"] < 3 and BODY[-1].get("duration") is None, v)
    ok("cờ sai -> 400", A.post("/audio/voice-conversion/jobs", files=form, data={"separate": "có"}).status_code == 400)
    voice_api_more.SEP_S, voice_api_more.SEP_TAIL = old

    # --- MCP
    hc = httpx.Client(headers=A.headers, timeout=60)
    U, V = "http://127.0.0.1:3987/mcp", "2026-07-28"
    rpc = lambda method, params=None, headers=None, i=1: hc.post(U, json={"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}, headers=headers or {})
    ini = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    ok("MCP đời cũ: initialize", ini["protocolVersion"] == "2025-06-18" and "tools" in ini["capabilities"])
    ok("phiên bản lạ -> đưa bản mình có", rpc("initialize", {"protocolVersion": "1999"}).json()["result"]["protocolVersion"] == "2025-11-25")
    ok("notification -> 202", hc.post(U, json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202)
    ok("GET -> 405", hc.get(U).status_code == 405)
    tools = [t["name"] for t in rpc("tools/list").json()["result"]["tools"]]
    ok("đủ công cụ", tools == [t["name"] for t in voice_api_mcp.TOOLS] and len(tools) == 9)
    meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": V, "io.modelcontextprotocol/clientCapabilities": {}}}
    H = lambda m, n="": {"MCP-Protocol-Version": V, "Mcp-Method": m, **({"Mcp-Name": n} if n else {})}
    d = rpc("server/discover", meta, H("server/discover")).json()["result"]
    ok("MCP đời mới: discover", d["supportedVersions"] == [V] and d["resultType"] == "complete")
    r = rpc("tools/list", meta, H("tools/call"))
    ok("header lệch thân -> 400 -32020", r.status_code == 400 and r.json()["error"]["code"] == -32020)
    ok("thiếu phiên bản trong thân -> -32020", rpc("tools/list", {}, H("tools/list")).json()["error"]["code"] == -32020)
    r = rpc("resources/list", meta, H("resources/list"))
    ok("phương thức lạ -> 404 -32601", r.status_code == 404 and r.json()["error"]["code"] == -32601)
    r = rpc("tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": "2030-01-01"}}, {"MCP-Protocol-Version": "2030-01-01", "Mcp-Method": "tools/list"})
    ok("bản tương lai -> 400 -32022 kèm bản có", r.status_code == 400 and r.json()["error"]["data"]["supported"] == [V], r.text)
    ok("trang web gọi -> 403", rpc("tools/list", None, {"Origin": "https://evil.example"}).status_code == 403)
    ok("thiếu khoá -> 401", httpx.post(U, json={}).status_code == 401)
    ok("JSON hỏng -> -32700", hc.post(U, content=b"{").json()["error"]["code"] == -32700)

    def call(name, new=False, **a):
        n64 = "=?base64?" + base64.b64encode(name.encode()).decode() + "?="
        r = rpc("tools/call", {"name": name, "arguments": a, **(meta if new else {})}, H("tools/call", n64) if new else None).json()["result"]
        return r["isError"], json.loads(r["content"][0]["text"])
    ok("list_voices", call("list_voices")[1]["voices"][0] == {"name": "Trúc Ly", "id": "v1", "language": "vi", "default": True})
    bad, r = call("speak", True, text="Xin chào", subtitles=True)
    ok("speak trả file có thật trên máy", not bad and r["status"] == "completed" and Path(r["file"]).is_file() and Path(r["subtitles"]).is_file(), r)
    bad, r = call("speak_batch", items=[{"text": "Câu một"}, {"text": "Câu hai", "voice": "Thanh Bình"}], merge=True)
    ok("speak_batch", not bad and len(r["items"]) == 2 and Path(r["file"]).is_file() and all(Path(x["file"]).is_file() for x in r["items"]), r)
    p = tmp / "thu.wav"
    p.write_bytes(f.getvalue())
    bad, r = call("transcribe", path=str(p))
    ok("transcribe file trên máy", not bad and r["text"] == "Xin chào các bạn" and Path(r["subtitles"]).is_file(), r)
    bad, r = call("isolate_voice", path=str(p))
    ok("isolate_voice", not bad and len(r["files"]) == 2 and all(Path(x).is_file() for x in r["files"]), r)
    ok("file gốc còn nguyên", p.read_bytes() == f.getvalue())
    for what, x in (("không phải âm thanh", str(tmp / "voice_api.json")), ("đường mạng", r"\\may\o\a.wav"), ("đường mạng kiểu /", "//may/o/a.wav"), ("tương đối", "a.wav"), ("không có", str(tmp / "k.wav"))):
        ok(f"path {what} -> lỗi", call("transcribe", path=x)[0])
    ok("tham số lạ -> lỗi dễ hiểu", "tham số lạ" in call("speak", text="a", voices="b")[1]["error"])
    ok("công cụ lạ -> -32602", rpc("tools/call", {"name": "rm"}).json()["error"]["code"] == -32602)
    old, voice_api_mcp.WAIT_S = voice_api_mcp.WAIT_S, 0.5
    GATE.clear()
    bad, r = call("speak", text="Chờ lâu")
    ok("quá lâu -> trả mã việc", not bad and r["status"] == "running" and "get_job" in r["next"], r)
    GATE.set(); voice_api_mcp.WAIT_S = old                          # noqa: E702
    ok("get_job lấy tiếp", Path(call("get_job", job_id=r["job_id"])[1]["file"]).is_file())
    r = B.post("http://127.0.0.1:3987/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_job", "arguments": {"job_id": r["job_id"]}}})
    ok("khoá khác không xem được việc", r.json()["result"]["isError"])


n = 0


def ok(what, cond, extra=""):
    global n
    n += 1
    print(("  ok  " if cond else "HỎNG  ") + what, "" if cond else extra)
    if not cond:
        sys.exit(1)


def until(f, s=20):
    end = time.time() + s
    while time.time() < end:
        if v := f():
            return v
        time.sleep(0.03)
    raise SystemExit("HỎNG  chờ quá lâu")


try:
    # --- căn từ
    w = voice_align.split_words("Giá BTC tăng [pause 1s] 24%, – [[ETH|i ti hát]].", "vi")
    ok("tách từ: ẩn [pause], giữ chữ gốc", [x[0] for x in w] == ["Giá", "BTC", "tăng", "24%,", "–", "ETH."], w)
    ok("BTC / 24% / ETH nghe nhiều âm tiết", w[1][1] == ["bi", "ti", "xi"] and len(w[3][1]) == 5 and w[5][1] == ["i", "ti", "hát"] and w[4][1] == [], w)
    t, g = voice_align.match(list("abcde"), [(0, 1, "a"), (1, 2, "x"), (4, 5, "e")], 6)
    ok("mốc khớp lấy thật, chỗ lệch chia trong khoảng", g == 2 and t[0] == (0, 1) and t[4] == (4, 5) and all(t[i][1] <= t[i + 1][0] + 1e-9 for i in range(4)), t)
    t, g = voice_align.match(list("abc"), [(0, 1, "a"), (1, 2, "c")], 2)
    ok("từ không nghe ra vẫn có thời lượng", all(b > a for a, b in t), t)
    ok("không nghe được gì: chia đều", len(voice_align.match(list("ab"), [], 2)[0]) == 2)
    HEAR[0] = [(0.0, 0.2, "xin"), (0.2, 0.4, "chào")]
    a = voice_align.align(b"\0\0" * voice_api.SR, voice_api.SR, "Xin chào", "vi")
    ok("align ra từ + dòng phụ đề", a["good"] == 2 and a["segs"] == [[0.0, 0.4, "Xin chào"]], a)
    j = voice_align.join([a, a], [0, 1.0], 2.0)
    ok("ghép đoạn: dời chỗ + tốc độ", j["words"][2] == ["Xin", 0.5, 0.6] and j["matched"] == 1, j)
    ok("số để nguyên chữ số", voice_api.split_text("Từ 1.500 lên 67,5%.") == [("Từ 1.500 lên 67,5%.", 0.0)])
    many = "[a]b " * 20000
    ok("100.000 ký tự toàn ký hiệu không hỏng", "".join(x for x, _ in voice_api.split_text(many)).replace(" ", "") == many.replace(" ", ""))

    # --- máy chủ thật
    api = voice_api.VoiceApi({"edit": {"dub": {}}}, tmp)
    api.save(on=True, port=3987, voice="v1")
    ok("mở cổng", api.apply(), api.error)
    A, B = (httpx.Client(base_url="http://127.0.0.1:3987/v1", headers={"Authorization": "Bearer " + api.new_key(x)}, timeout=30) for x in "AB")
    say = {"voice": "Trúc Ly", "input": "Xin chào các bạn."}
    r = A.post("/audio/speech", json=say)
    ok("đọc ngay ra mp3", r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and len(r.content) > 500, r.text[:200])
    r = A.post("/audio/speech", json={**say, "timestamps": True}).json()
    ok("timestamps trả JSON", set(r) >= {"audio", "words", "segments", "duration", "matched"} and len(r["words"]) == 4, list(r))
    ok("timestamps sai kiểu -> 400", A.post("/audio/speech", json={**say, "timestamps": "yes"}).status_code == 400)
    ok("quá dài thì chỉ sang việc nền", "speech/jobs" in A.post("/audio/speech", json={**say, "input": "a " * 3000}).text)

    long = " ".join(f"Câu số {i} trong một bài khá dài để chia thành nhiều đoạn khác nhau." for i in range(20))
    r = A.post("/audio/speech/jobs", json={**say, "input": long, "timestamps": True})
    job = r.json()
    ok("giao việc -> 202", r.status_code == 202 and job["status"] in ("queued", "running") and r.headers["location"] == job["url"], r.text)
    done = until(lambda: (v := A.get(job["url"]).json())["status"] == "completed" and v)
    ok("việc xong, tiến độ đủ", done["progress"]["done"] == done["progress"]["total"] > 3, done["progress"])
    r = A.get(done["result"]["audio_url"])
    ok("tải mp3", r.status_code == 200 and r.headers["content-type"] == "audio/mpeg")
    srt = A.get(done["result"]["transcript_url"], params={"format": "srt"})
    ok("tải srt", srt.text.startswith("1\n00:00:0") and "Câu số" in srt.text, srt.text[:200])
    v = A.get(done["result"]["transcript_url"]).json()
    ok("mốc từ đủ chữ, đi tới, trong bài", " ".join(w["word"] for w in v["words"]) == long and all(x["end"] <= y["start"] + 1e-3 for x, y in zip(v["words"], v["words"][1:]))
       and v["words"][-1]["end"] <= v["duration"] + 0.01)
    d = api.box.dir(api.box.get(job["id"]))
    ok("xong thì xoá bài gửi + file tạm", sorted(f.name for f in d.iterdir()) == ["job.json", "result.mp3", "transcript.json", "transcript.srt"], list(d.iterdir()))
    ok("nhật ký không có nội dung", "Câu số" not in (tmp / "voice_api_log.json").read_text("utf-8"))
    ok("khoá khác không thấy việc", B.get(f"/jobs/{job['id']}").status_code == 404 and B.get("/jobs").json()["data"] == [])

    H = {"Idempotency-Key": "k1"}
    a, b = (A.post("/audio/speech/jobs", json=say, headers=H) for _ in range(2))
    ok("Idempotency-Key: gửi lại nhận việc cũ", a.status_code == 202 and b.status_code == 200 and a.json()["id"] == b.json()["id"])
    ok("cùng mã khác nội dung -> 409", A.post("/audio/speech/jobs", json={**say, "input": "Khác"}, headers=H).status_code == 409)
    ok("khoá khác dùng cùng mã: việc mới", B.post("/audio/speech/jobs", json=say, headers=H).status_code == 202)
    until(lambda: not api.jobs())

    # --- chen giữa, huỷ, làm lại
    GATE.clear(); SPOKEN.clear()                                    # noqa: E702
    job = A.post("/audio/speech/jobs", json={**say, "input": long}).json()
    until(lambda: SPOKEN)
    ok("chưa xong: tải file -> 409", A.get(f"/jobs/{job['id']}/audio").status_code == 409)
    ok("đang chạy không xoá được", A.delete(f"/jobs/{job['id']}").status_code == 409)
    got = []
    th = threading.Thread(target=lambda: got.append(B.post("/audio/speech", json={**say, "input": "Chen ngang nhé."}).status_code))
    th.start()
    until(lambda: len(api.jobs()) == 2)
    GATE.set(); th.join()                                           # noqa: E702
    ok("yêu cầu gấp chen giữa bài dài", got == [200] and SPOKEN.index("Chen ngang nhé.") == 1, SPOKEN[:3])
    until(lambda: A.get(job["url"]).json()["status"] == "completed")
    ok("bài dài vẫn đủ đoạn, đúng thứ tự", " ".join(x for x in SPOKEN if "Chen" not in x) == long)

    GATE.clear(); SPOKEN.clear()                                    # noqa: E702
    job = A.post("/audio/speech/jobs", json={**say, "input": long, "response_format": "wav"}).json()
    until(lambda: SPOKEN)
    ok("huỷ lúc đang đọc -> cancelling", A.post(f"/jobs/{job['id']}/cancel").json()["status"] == "cancelling")
    GATE.set()
    until(lambda: A.get(job["url"]).json()["status"] == "cancelled")
    first = len(SPOKEN)
    ok("làm lại đọc tiếp từ đoạn dở", A.post(f"/jobs/{job['id']}/retry").status_code == 200)
    until(lambda: A.get(job["url"]).json()["status"] == "completed")
    ok("không đọc lại đoạn đã xong", " ".join(SPOKEN) == long and first == 1, first)

    # --- API tắt giữa chừng rồi "mở lại app"
    GATE.clear(); SPOKEN.clear()                                    # noqa: E702
    job = A.post("/audio/speech/jobs", json={**say, "input": long, "response_format": "wav"}).json()
    until(lambda: SPOKEN)
    api.stop()
    GATE.set()
    until(lambda: not api.jobs())
    r = api.box.get(job["id"])
    ok("API tắt: việc về hàng chờ, giữ đoạn đã đọc", r["status"] == "queued" and len(r["marks"]) == 1, r)
    r["status"] = "running"                                         # như app chết ngang: job.json còn ghi running + phần ghi dở
    api.box.save(r)
    with open(api.box.dir(r) / "audio.pcm", "ab") as f:
        f.write(b"\1" * 999)
    (tmp / "voice_api_jobs" / "up_x").mkdir()
    api = voice_api.VoiceApi({"edit": {"dub": {}}}, tmp)
    ok("mở lại", api.apply(), api.error)
    done = until(lambda: (v := A.get(job["url"]).json())["status"] == "completed" and v)
    whole = A.get(done["result"]["audio_url"]).content
    ok("đọc tiếp sau khi mở lại, không trùng đoạn", " ".join(SPOKEN) == long, len(SPOKEN))
    with wave.open(io.BytesIO(whole)) as w:
        ok("độ dài file = độ dài báo, phần ghi dở bị cắt", abs(w.getnframes() / w.getframerate() - done["result"]["duration"]) < 0.05)
    ok("dọn file nhận dở", not (tmp / "voice_api_jobs" / "up_x").exists())

    # --- nghe ra chữ
    wav = {"file": ("a.wav", whole)}
    r = A.post("/audio/transcriptions", files=wav, data={"response_format": "verbose_json", "timestamp_granularities[]": "word"}).json()
    ok("nghe ra chữ có mốc từ", len(r["words"]) == 2 and len(r["segments"]) == 2, r)
    ok("mốc từ mà không verbose_json -> 400", A.post("/audio/transcriptions", files=wav, data={"timestamp_granularities[]": "word"}).status_code == 400)
    job = A.post("/audio/transcriptions/jobs", files=wav, data={"response_format": "srt"}).json()
    done = until(lambda: (v := A.get(job["url"]).json())["status"] == "completed" and v)
    ok("việc nghe ra chữ -> srt", A.get(done["result"]["transcript_url"]).text.startswith("1\n") and "audio_url" not in done["result"], done)
    ok("xoá việc", A.delete(job["url"]).json()["deleted"] and A.get(job["url"]).status_code == 404)

    more(api, A, B, whole)
    third(api, A)

    # --- giới hạn, thu hồi khoá, hết hạn
    v = A.get("/jobs", params={"limit": 2}).json()
    ok("chia trang", len(v["data"]) == 2 and v["has_more"] and A.get("/jobs", params={"after": v["data"][1]["id"]}).json()["data"][0]["id"] != v["data"][1]["id"])
    ok("tham số sai -> lỗi kiểu OpenAI", A.get("/jobs", params={"limit": "x"}).json()["error"]["code"] == "invalid_value")
    old, voice_api_jobs.MAX_BYTES = voice_api_jobs.MAX_BYTES, 10
    ok("kho đầy -> 507", A.post("/audio/speech/jobs", json=say).status_code == 507)
    voice_api_jobs.MAX_BYTES = old
    GATE.clear(); SPOKEN.clear()                                    # noqa: E702
    b1, b2 = (B.post("/audio/speech/jobs", json=say).json()["id"] for _ in range(2))
    until(lambda: SPOKEN)
    api.drop_key(next(k["id"] for k in api.keys if k["name"] == "B"))
    GATE.set()
    until(lambda: api.box.get(b1)["status"] == "cancelled" == api.box.get(b2)["status"])
    ok("thu hồi khoá: huỷ hết việc của khoá đó", B.get("/jobs").status_code == 401)
    x = api.box.get(b1)
    x["finished"] = time.time() - voice_api_jobs.KEEP_S - 5
    ok("quá 24 giờ tự xoá", api.box.get(b1) is None and not (tmp / "voice_api_jobs" / b1).exists())
    api.try_say("v1", "Thử nhé", "flow", True)
    until(api.trial["job"].finished.is_set)
    ok("ô thử", api.trial["job"].result[0] and api.trial["job"].result[1]["words"], api.trial["job"].error)

    # --- tài liệu khớp mã
    s = A.get("/openapi.json").json()
    real = {(m, r.path.removeprefix("/v1")) for r in voice_api.build_app(api).app.routes if r.path != "/mcp" and not r.path.startswith("/elevenlabs") for m in getattr(r, "methods", ()) if m != "HEAD"}
    ok("tài liệu đủ mọi đường dẫn", {(m.upper(), p) for p, x in s["paths"].items() for m in x} == real, real)
    ok("tài liệu việc nền có webhook_url", all("webhook_url" in str(x["post"]["requestBody"]) for p, x in s["paths"].items() if p.endswith("/jobs") and "post" in x))
    ok("tài liệu đủ tham số đọc", voice_api.SPEECH_KEYS - {"instructions", "stream_format"} == set(voice_api_docs.SPEECH))
    ok("tài liệu đủ tham số hàng loạt", voice_api_more.BATCH_KEYS == set(voice_api_docs.BATCH))
    ok("bản chữ cho AI", "/audio/speech/jobs" in voice_api_docs.markdown("http://x/v1"))
    ok("openapi cần khoá", httpx.get("http://127.0.0.1:3987/v1/openapi.json").status_code == 401)
    api.stop()
    print(f"\nĐạt {n} mục")
finally:
    GATE.set()
    shutil.rmtree(tmp, ignore_errors=True)
