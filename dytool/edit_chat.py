"""Trợ lý AI của dytool Edit chạy bằng CLI đã đăng nhập trong dytool (ai.py) — không API key.

Trang nói chuyện theo kiểu API OpenAI (POST /host/llm/chat/completions: messages + tools + ảnh khung hình); CLI chỉ nhận 1 đề bài chữ
và trả chữ. File này dịch qua lại: gói hội thoại + danh sách công cụ thành đề bài, đọc JSON trả về thành tool_calls. CLI không bị ép
đúng khuôn như API thật, mà trình edit bỏ cả lượt khi 1 lệnh sai -> kiểm tra lệnh theo khuôn ở đây, sai thì bắt sửa trước khi đưa ra."""
from __future__ import annotations

import base64
import json
import re
import tempfile
import uuid
from pathlib import Path

from . import ai

TRIES = 3                   # 1 lần trả lời + 2 lần bắt sửa
MAX_IMAGES = 12
IMG_RE = re.compile(r"data:image/(png|jpeg|jpg|webp);base64,")

RULES = """You are the assistant inside a video editor. You have NO shell, files or web here: never run commands, never read files. \
The ONLY way to act is to ask the editor to run the tools listed below.

Reply with exactly ONE JSON object and nothing else (no markdown fence, no text around it):
{"text": "<message for the user>", "calls": [{"name": "<tool name>", "input": {<arguments>}}]}

- "calls" run in order; their results come back in the next message. Every reply takes the user 10-30 seconds of waiting, so put every \
call you can already fill in into the same reply (for example all the inspections at once, then all the edits at once). \
Never guess an ID that a call has yet to return.
- Arguments must match the tool's JSON schema exactly: only the listed keys, right types, inside the ranges.
- When the work is finished, or you only need to answer or ask: "calls": [] and the final message in "text".
- "text" is in the language the user writes in (Vietnamese by default), short and plain, no IDs and no tool names. While "calls" is not \
empty, "text" may be ""."""


def check(v, s: dict, at: str = "input") -> str | None:
    """Lỗi đầu tiên của v theo JSON schema (phần mà các công cụ dùng), None = đúng."""
    for k in ("anyOf", "oneOf"):
        if k in s:
            errs = [check(v, x, at) for x in s[k]]
            return None if None in errs else errs[0]
    t = s.get("type")
    ok = {"object": isinstance(v, dict), "array": isinstance(v, list), "string": isinstance(v, str), "boolean": isinstance(v, bool),
          "number": isinstance(v, (int, float)) and not isinstance(v, bool), "integer": isinstance(v, int) and not isinstance(v, bool)}
    if isinstance(t, str) and not ok.get(t, True):
        return f"{at} must be {t}"
    if "enum" in s and v not in s["enum"]:
        return f"{at} must be one of {json.dumps(s['enum'])[:600]}"
    if t in ("number", "integer") and not s.get("minimum", v) <= v <= s.get("maximum", v):
        return f"{at} must be within {s.get('minimum')}..{s.get('maximum')}"
    if t == "object":
        props = s.get("properties") or {}
        miss = [k for k in s.get("required") or [] if k not in v]
        if miss:
            return f"{at} is missing {', '.join(miss)}"
        for k, x in v.items():
            if k in props:
                if e := check(x, props[k], f"{at}.{k}"):
                    return e
            elif s.get("additionalProperties") is False:
                return f"{at} does not accept \"{k}\" (allowed: {', '.join(props) or 'nothing'})"
    if t == "array":
        for i, x in enumerate(v):
            if e := check(x, s.get("items") or {}, f"{at}[{i}]"):
                return e
    return None


def first_object(text: str) -> dict | None:
    """Đối tượng JSON đầu tiên có "text" hoặc "calls" (CLI hay bọc ``` hoặc thêm 1 câu dẫn)."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", text):
        try:
            o, _ = dec.raw_decode(text, m.start())
        except ValueError:
            continue
        if isinstance(o, dict) and ("calls" in o or "text" in o):
            return o
    return None


def read_reply(text: str, tools: dict[str, dict]) -> tuple[str, list[dict], str | None]:
    """(lời, lệnh, lỗi cần bắt sửa)."""
    o = first_object(text)
    if o is None:
        # trả lời thẳng bằng chữ thay vì JSON: coi là lời nói, trừ khi đang viết dở 1 lệnh
        return (text.strip(), [], None) if '"calls"' not in text else ("", [], "That was not valid JSON.")
    calls = []
    for c in o.get("calls") or []:
        name, inp = (c.get("name"), c.get("input") or {}) if isinstance(c, dict) else (None, {})
        if name not in tools:
            return "", [], f"There is no tool named {json.dumps(name)}."
        if e := check(inp, tools[name]):
            return "", [], f"{name}: {e}."
        calls.append({"name": name, "input": inp})
    words = o.get("text") if isinstance(o.get("text"), str) else ""
    if not calls and not words.strip():
        return "", [], 'The reply was empty: give "calls" or a "text" for the user.'
    return words.strip(), calls, None


def build(body: dict) -> tuple[str, dict[str, dict], list[tuple[str, bytes]]]:
    """Đề bài chữ + khuôn từng công cụ + ảnh kèm theo (đuôi, dữ liệu)."""
    tools = {t["function"]["name"]: t["function"] for t in body.get("tools") or []}
    system, talk, images = [], [], []
    for m in body["messages"]:
        c = m.get("content")
        if m["role"] == "system":
            system.append(str(c))
        elif m["role"] == "assistant":
            calls = [{"id": x["id"], "name": x["function"]["name"], "input": json.loads(x["function"]["arguments"] or "{}")}
                     for x in m.get("tool_calls") or []]
            talk.append("[YOU]\n" + (json.dumps({"text": c or "", "calls": calls}, ensure_ascii=False) if tools else str(c or "")))
        elif m["role"] == "tool":
            talk.append(f"[RESULT of call {m['tool_call_id']}]\n{c}")
        elif isinstance(c, list):
            names = []
            for p in c:
                url = (p.get("image_url") or {}).get("url") or ""
                if p.get("type") == "text":
                    talk.append("[USER]\n" + str(p.get("text")))
                elif (h := IMG_RE.match(url)) and len(images) < MAX_IMAGES:
                    ext = "jpg" if h[1] in ("jpeg", "jpg") else h[1]
                    images.append((ext, base64.b64decode(url[h.end():])))
                    names.append(f"{len(images)}.{ext}")
            if names:
                talk.append(f"[FRAMES from the results above, in order: attached images {', '.join(names)}]")
        else:
            talk.append("[USER]\n" + str(c))
    parts = ["\n\n".join(system)]
    if tools:
        listing = "\n".join(json.dumps({"name": n, "description": f.get("description", ""), "input": f.get("parameters") or {}}, ensure_ascii=False)
                            for n, f in tools.items())
        parts = [RULES, *parts, "TOOLS (one JSON per line; \"input\" is the schema):\n" + listing]
    parts.append("CONVERSATION:\n\n" + "\n\n".join(talk))
    if tools:
        parts.append("Reply now with the single JSON object.")
    return "\n\n".join(p for p in parts if p), {n: f.get("parameters") or {} for n, f in tools.items()}, images


def complete(body: dict, started=None, stopped=lambda: False) -> dict:
    """1 lượt của trợ lý, trả về theo kiểu API OpenAI. Lỗi AI -> ai.AIError (lời tiếng Việt, hiện thẳng)."""
    prompt, tools, images = build(body)
    with tempfile.TemporaryDirectory(prefix="dy-edit-chat-") as d:
        files = []
        for i, (ext, data) in enumerate(images):
            files.append(Path(d) / f"{i + 1}.{ext}")
            files[-1].write_bytes(data)
        ask = prompt
        for k in range(TRIES):
            text = ai.ask(ask, timeout=300, images=files, effort="low", started=started)
            if not tools:
                return _message(text, [])
            words, calls, err = read_reply(text, tools)
            if err is None:
                return _message(words, calls)
            print(f"Trợ lý trả sai khuôn (lần {k + 1}): {err}", flush=True)
            if stopped():
                break
            ask = f"{prompt}\n\n[YOUR LAST REPLY, rejected, nothing was run]\n{text[:6000]}\n\n[ERROR]\n{err} Send the whole corrected JSON object again."
    raise ai.AIError("AI trả lời không đúng dạng trình edit cần. Nói lại rõ hơn hoặc chia việc nhỏ ra.")


def _message(text: str, calls: list[dict]) -> dict:
    m = {"role": "assistant", "content": text}
    if calls:
        m["tool_calls"] = [{"id": "call_" + uuid.uuid4().hex[:12], "type": "function",
                            "function": {"name": c["name"], "arguments": json.dumps(c["input"], ensure_ascii=False)}} for c in calls]
    return {"choices": [{"index": 0, "message": m, "finish_reason": "tool_calls" if calls else "stop"}]}
