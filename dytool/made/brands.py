"""Bộ nhận diện của Create (đợt 3, bàn với Codex 2026-12-15) — thay phần "kênh" của Cài đặt video chung.

data/made/brands.json = {"list": [{id, name, voice, watermark, outro_text, tags, accent}], "default": id, "legacy": {…}}.
- Lần đầu: tạo bộ "Mặc định" từ settings.json cũ; "legacy" = cấu hình lúc đó, dùng cho dự án tạo trước khi có bộ nhận diện
  (meta không có "brand") -> video cũ dựng lại vẫn y như trước.
- Dự án lưu BẢN SAO bộ đã dùng lúc tạo (meta.brand) -> sửa bộ không đổi video cũ; đổi bộ ở dự án = áp + dựng lại.
- Màu nhấn: toán Python (render / board), giải toán hoạt họa (MathFX scene.accent), video theo mô tả (biến CSS --dy-accent).
"""
from __future__ import annotations

import json
import random
import re
import threading
from pathlib import Path

FIELDS = ("name", "voice", "watermark", "outro_text", "tags", "accent")
ACCENT = "#FFD54A"
ACCENTS = {"#FFD54A": "Vàng", "#FF8A3D": "Cam", "#FF5C7A": "Hồng", "#4FD1C5": "Ngọc", "#5AA9FF": "Xanh", "#A78BFA": "Tím",
           "#7BE3A0": "Lá"}
MAX = 12
_lock = threading.RLock()            # tạo lần đầu + mọi lần ghi (2 yêu cầu cùng lúc không đè file tạm của nhau)


def clean(b: dict) -> dict:
    s = lambda k, n: " ".join(str(b.get(k) or "").split())[:n]      # noqa: E731
    acc = str(b.get("accent") or "").strip()
    return {"id": str(b.get("id") or ""), "name": s("name", 40) or "Bộ nhận diện", "voice": s("voice", 80), "watermark": s("watermark", 40),
            "outro_text": s("outro_text", 60), "tags": s("tags", 300),
            "accent": acc.upper() if re.fullmatch(r"#[0-9a-fA-F]{6}", acc) else ACCENT}


class Brands:
    def __init__(self, root: Path, settings: dict):
        self.f = Path(root) / "brands.json"
        self._seed = settings

    def _read(self) -> dict | None:
        try:
            d = json.loads(self.f.read_text("utf-8-sig"))
            return d if d.get("list") else None
        except (OSError, ValueError):
            return None

    def _load(self) -> dict:
        d = self._read()
        if d:
            return d
        with _lock:
            return self._read() or self._first()

    def _first(self) -> dict:
        s = self._seed
        first = clean({"id": "b1", "name": "Mặc định", **{k: s.get(k, "") for k in FIELDS if k not in ("name", "accent")}})
        d = {"list": [first], "default": "b1", "legacy": {k: v for k, v in first.items() if k not in ("id", "name")}}
        self._save(d)
        return d

    def _save(self, d: dict) -> None:
        tmp = self.f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.f)

    def all(self) -> list[dict]:
        return self._load()["list"]

    def default_id(self) -> str:
        d = self._load()
        return d["default"] if any(b["id"] == d["default"] for b in d["list"]) else d["list"][0]["id"]

    def get(self, bid: str = "") -> dict:
        d = self._load()
        bid = bid or self.default_id()
        return next((b for b in d["list"] if b["id"] == bid), d["list"][0])

    def legacy(self) -> dict:
        d = self._load()
        return d.get("legacy") or {k: v for k, v in d["list"][0].items() if k not in ("id", "name")}

    def snap(self, bid: str = "") -> dict:
        """Bản sao lưu vào dự án lúc tạo."""
        return dict(self.get(bid))

    def save(self, bid: str, **kw) -> dict:
        with _lock:
            d = self._load()
            for i, b in enumerate(d["list"]):
                if b["id"] == bid:
                    d["list"][i] = clean({**b, **{k: v for k, v in kw.items() if k in FIELDS}, "id": bid})
                    self._save(d)
                    return d["list"][i]
        raise KeyError(bid)

    def add(self, copy_of: str = "") -> dict:
        with _lock:
            d = self._load()
            if len(d["list"]) >= MAX:
                raise ValueError(f"Tối đa {MAX} bộ nhận diện")
            src = next((b for b in d["list"] if b["id"] == copy_of), None)
            bid = "b" + "".join(random.choices("0123456789abcdef", k=6))
            b = clean({**(src or {"accent": random.choice(list(ACCENTS))}), "id": bid,
                       "name": (src["name"] + " (bản sao)") if src else f"Bộ {len(d['list']) + 1}"})
            d["list"].append(b)
            self._save(d)
            return b

    def remove(self, bid: str) -> None:
        with _lock:
            d = self._load()
            if len(d["list"]) <= 1:
                raise ValueError("Cần giữ ít nhất 1 bộ nhận diện")
            d["list"] = [b for b in d["list"] if b["id"] != bid]
            if d["default"] == bid:
                d["default"] = d["list"][0]["id"]
            self._save(d)

    def set_default(self, bid: str) -> None:
        with _lock:
            d = self._load()
            if any(b["id"] == bid for b in d["list"]):
                d["default"] = bid
                self._save(d)


def use_accent(hex_: str) -> None:
    """Màu nhấn cho lần dựng toán Python sắp chạy (render.py / board.py đọc hằng số module; dựng 1 video / lần dưới khoá _busy)."""
    from . import board, render
    c = hex_ if re.fullmatch(r"#[0-9A-Fa-f]{6}", hex_ or "") else ACCENT
    render.ACCENT = render.ORANGE = render.YELLOW = board.ACCENT = board.HL = board.YELLOW = c
