"""Dùng lại giọng theo Voice ID (trang Giọng nói › Theo Voice ID).

Voice ID = mã tự đặt cho 1 giọng đã lưu, hoặc Voice ID thật của ElevenLabs: ID mới dạng ElevenLabs được tra bằng
GET /v1/voices/{id} (`eleven.py`, chỉ đọc thông tin + bản thu gốc của giọng chính tài khoản tạo). Âm thanh luôn do
OmniVoice trên máy tạo:
- lần đầu: người dùng tải audio mẫu (giọng họ có quyền dùng) + lời thoại khớp audio (trống = Whisper tự nghe) ->
  `vs_api.clone` (POST /profiles của máy chủ giọng nói, file mẫu lưu ở data/voice/profiles/<id>.wav, mã giọng tính sẵn
  <id>.pt) -> ghi ID -> mã giọng vào data/voice_ids.json;
- lần sau: chỉ ID + văn bản -> `vs_api.generate(profile_id=…)`.
OmniVoice 0.2.1 `create_voice_clone_prompt(ref_audio, ref_text=None)`: thiếu lời thoại thì model phải tự nhận dạng
(máy chủ không nạp ASR của model) -> dytool luôn gửi lời thoại: người dùng gõ hoặc Whisper nghe hộ.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "data" / "voice_ids.json"
VID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
_lock = threading.Lock()


def clean(vid: str) -> str:
    vid = (vid or "").strip()
    if not VID_RE.match(vid):
        raise ValueError("Voice ID chỉ gồm chữ không dấu, số, - và _ (3–64 ký tự)")
    return vid


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text("utf-8-sig"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(FILE)


def all_ids() -> dict:
    """{voice_id: {profile_id, created_at, last_used}}"""
    return _load()


def find(profiles: list[dict], vid: str) -> dict | None:
    """Giọng đã lưu của 1 Voice ID (phân biệt hoa / thường như ID ElevenLabs). Mục trỏ tới giọng đã bị xoá = không có.
    Giọng đặt tên đúng bằng ID (tạo trước khi có tính năng này) cũng nhận."""
    e = _load().get(vid)
    by_id = {p.get("id"): p for p in profiles}
    if e and e.get("profile_id") in by_id:
        return by_id[e["profile_id"]]
    return next((p for p in profiles if p.get("name") == vid), None)


def register(vid: str, profile_id: str, **extra) -> None:
    """extra: source ("upload" / "elevenlabs"), el_name (tên giọng trên ElevenLabs), el_category."""
    with _lock:
        d = _load()
        d[vid] = {"profile_id": profile_id, "created_at": time.time(), "last_used": time.time(), **extra}
        _save(d)


def touch(vid: str, profile_id: str) -> None:
    with _lock:
        d = _load()
        e = d.get(vid) or {"profile_id": profile_id, "created_at": time.time()}
        e.update(profile_id=profile_id, last_used=time.time())
        d[vid] = e
        _save(d)


REVIEWS = ("", "rejected")


def set_review(vid: str, status: str, note: str = "") -> bool:
    """Đánh dấu giọng local đang gắn với ID: "rejected" = Đã nghe – chưa đạt (Tạo bị chặn tới khi gắn giọng khác hoặc
    bỏ đánh dấu); "" = bỏ đánh dấu."""
    if status not in REVIEWS:
        raise ValueError("Trạng thái không hợp lệ")
    with _lock:
        d = _load()
        e = d.get(vid)
        if not e:
            return False
        e["review"], e["review_note"], e["review_at"] = status, note[:200], time.time()
        _save(d)
        return True


def forget(vid: str) -> bool:
    with _lock:
        d = _load()
        if vid not in d:
            return False
        d.pop(vid)
        _save(d)
        return True


def listing(profiles: list[dict]) -> list[dict]:
    """[{vid, profile}] mới dùng trước — cho danh sách ID đã lưu."""
    by_id = {p.get("id"): p for p in profiles}
    rows = [{"vid": k, "profile": by_id.get(v.get("profile_id")), "last_used": v.get("last_used") or 0,
             "el_name": v.get("el_name") or ""}
            for k, v in _load().items()]
    return sorted(rows, key=lambda r: -r["last_used"])
