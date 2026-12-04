"""Giọng tiếng Việt có sẵn để nhập vào Giọng đã lưu (trang Giọng nói › Giọng đã lưu).

Chỉ nhận nguồn có giấy phép cho dùng thương mại VÀ giọng do chính tác giả model phát hành (người đọc đã đồng ý / giọng
mẫu của hãng) — không nhân bản giọng người thật chưa đồng ý, giọng thư viện của dịch vụ khác.

- `vieneu/`: 28 giọng preset của **VieNeu-TTS v3 Turbo** (github.com/pnnbao97/VieNeu-TTS, Apache-2.0; thẻ model ghi
  người đọc đã đồng ý, audio dùng thương mại được) — scripts/make_vieneu_voices.py.
- `supertonic/`: 10 giọng preset (5 nữ, 5 nam) của **Supertonic 3** (Supertone Inc., Open RAIL-M: dùng thương mại được,
  có danh sách cách dùng bị cấm — nội dung phải ghi là AI tạo) — scripts/make_supertonic_voices.py.
- `piper/`: 1 giọng nữ của kho VAIS-1000 (người đọc thu âm để làm giọng tổng hợp, CC BY 4.0 — ghi nguồn) qua giọng
  Piper vi_VN-vais1000-medium (MIT) — scripts/make_piper_voices.py.

Đoạn mẫu tạo 1 lần trong môi trường tạm (không thêm gói vieneu / supertonic vào dytool). "Nhập" = nhân bản đoạn mẫu
bằng OmniVoice (POST /profiles), sau đó dùng như mọi giọng đã lưu. Mã giọng: "NN" (VieNeu), "sNN" (Supertonic), "pNN" (VAIS-1000).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).parent / "assets" / "voices"
DIR = BASE / "vieneu"
KEY_RE = re.compile(r"^[sp]?\d{2}$")
# thư mục, hậu tố tên trong thư viện, tên nguồn (hiện trên thẻ + mô tả giọng đã lưu)
SOURCES = (("vieneu", " (VieNeu)", "VieNeu-TTS"), ("supertonic", " (Supertonic)", "Supertonic 3"),
           ("piper", " (Piper)", "VAIS-1000"))
SUFFIX = " (VieNeu)"


@lru_cache(maxsize=4)
def _data(folder: str = "vieneu") -> dict:
    try:
        return json.loads((BASE / folder / "voices.json").read_text("utf-8-sig"))
    except (OSError, ValueError):
        return {"text": "", "voices": []}


def ref_text(folder: str = "vieneu") -> str:
    return _data(folder).get("text", "")


@lru_cache(maxsize=1)
def catalog() -> tuple[dict, ...]:
    """[{key, id, name (tên lưu trong thư viện), gender (male/female), region, style, src, pick, dur, file, text}] —
    VieNeu trước, rồi Supertonic."""
    out = []
    for folder, suffix, src in SOURCES:
        d = BASE / folder
        for v in _data(folder).get("voices", []):
            key = Path(v.get("file", "")).stem
            if not KEY_RE.match(key) or not (d / v["file"]).exists():
                continue
            if v.get("gender") in ("male", "female"):
                gender, region, style = v["gender"], v.get("region", ""), v.get("style", "")
            else:
                # nhãn của VieNeu: "Hải Đăng — Nam · Bắc · Phong cách tự nhiên"
                parts = [p.strip() for p in (v.get("label", "").split("—", 1) + [""])[1].split("·")]
                gender = "female" if parts and parts[0].lower().startswith("nữ") else "male"
                region = parts[1] if len(parts) > 1 else ""
                style = re.sub(r"^(Phong cách|Giọng đọc)\s+", "", parts[2]) if len(parts) > 2 else ""
            name = v["id"] if v["id"].startswith(src.split()[0]) else v["id"] + suffix
            out.append({"key": key, "id": v["id"], "name": name[:40], "gender": gender, "region": region,
                        "style": style, "src": src, "pick": bool(v.get("pick")), "dur": v.get("dur"),
                        "file": d / v["file"], "text": ref_text(folder)})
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
                     data={"name": v["name"], "ref_text": v["text"], "language": "vi", "kind": "clone",
                           "instruct": f"{v['src']} · {desc}"},
                     files={"ref_audio": (v["file"].name, v["file"].read_bytes(), "audio/flac")})
        have.add(v["name"].lower())
        added.append(v["name"])
    return added, skipped
