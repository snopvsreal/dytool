"""Giọng tiếng Việt có sẵn để nhập vào Giọng đã lưu (trang Giọng nói › Giọng đã lưu).

Đoạn mẫu ~8 s đọc bằng 25 giọng preset của **VieNeu-TTS v3 Turbo** (github.com/pnnbao97/VieNeu-TTS, model
huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo, Apache-2.0). Thẻ model ghi rõ: người đọc các giọng preset đã đồng ý cho
dùng làm giọng AI, audio tạo ra được dùng cho nội dung thương mại / kiếm tiền — xem assets/voices/vieneu/NOTICE.txt.
File tạo 1 lần bằng scripts/make_vieneu_voices.py (môi trường tạm, không thêm gói vieneu vào dytool — nó kéo gradio /
librosa). "Nhập" = nhân bản đoạn mẫu bằng OmniVoice (POST /profiles), sau đó dùng như mọi giọng đã lưu.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parent / "assets" / "voices" / "vieneu"
KEY_RE = re.compile(r"^\d{2}$")
SUFFIX = " (VieNeu)"


@lru_cache(maxsize=1)
def _data() -> dict:
    try:
        return json.loads((DIR / "voices.json").read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {"text": "", "voices": []}


def ref_text() -> str:
    return _data().get("text", "")


@lru_cache(maxsize=1)
def catalog() -> tuple[dict, ...]:
    """[{key, id, name (tên lưu trong thư viện), gender (male/female), region, style, pick, dur}] — gợi ý (⭐) trước."""
    out = []
    for v in _data().get("voices", []):
        key = Path(v.get("file", "")).stem
        if not KEY_RE.match(key) or not (DIR / v["file"]).exists():
            continue
        # nhãn của VieNeu: "Hải Đăng — Nam · Bắc · Phong cách tự nhiên"
        parts = [p.strip() for p in (v.get("label", "").split("—", 1) + [""])[1].split("·")]
        gender = "female" if parts and parts[0].lower().startswith("nữ") else "male"
        region = parts[1] if len(parts) > 1 else ""
        style = re.sub(r"^(Phong cách|Giọng đọc)\s+", "", parts[2]) if len(parts) > 2 else ""
        out.append({"key": key, "id": v["id"], "name": (v["id"] + SUFFIX)[:40], "gender": gender, "region": region,
                    "style": style, "pick": bool(v.get("pick")), "dur": v.get("dur"), "file": DIR / v["file"]})
    return tuple(out)


def get(key: str) -> dict | None:
    if not KEY_RE.match(key or ""):
        return None
    return next((v for v in catalog() if v["key"] == key), None)


def import_voices(cfg: dict, keys: list[str]) -> tuple[list[str], list[str]]:
    """Nhân bản các giọng đã chọn vào Giọng đã lưu. Giọng đã có (cùng tên) thì bỏ qua. -> (đã thêm, đã có sẵn)."""
    from . import vs_api
    have = {(p.get("name") or "").lower() for p in vs_api.profiles(cfg)}
    added, skipped = [], []
    for key in keys:
        v = get(key)
        if not v:
            raise vs_api.VSError("Không có giọng này trong danh sách")
        if v["name"].lower() in have:
            skipped.append(v["name"])
            continue
        desc = " · ".join(x for x in ("Nữ" if v["gender"] == "female" else "Nam", v["region"], v["style"]) if x)
        vs_api._call(cfg, "POST", "/profiles", timeout=120,
                     data={"name": v["name"], "ref_text": ref_text(), "language": "vi", "kind": "clone",
                           "instruct": f"VieNeu-TTS · {desc}"},
                     files={"ref_audio": (v["file"].name, v["file"].read_bytes(), "audio/flac")})
        have.add(v["name"].lower())
        added.append(v["name"])
    return added, skipped
