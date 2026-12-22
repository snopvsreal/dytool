"""Việc nền của API giọng nói (người dùng 2026-12-23 "Làm đợt 1"; thiết kế bàn với Codex): gửi bài, nhận mã, quay lại lấy kết quả.

data/voice_api_jobs/<mã>/
  job.json     trạng thái + tham số đã chốt lúc nhận (ghi nguyên tử sau mỗi đoạn)
  chunks.json  [[đoạn, giây lặng]] · in.bin = file cần nghe — xoá khi xong; còn giữ khi lỗi / huỷ để Thử lại
  audio.pcm    các đoạn đã đọc xong nối nhau; job.json ghi `marks` (chỗ kết thúc từng đoạn) -> mở lại app thì cắt phần ghi dở, đọc tiếp
  result.<đuôi>, transcript.json, transcript.srt   kết quả (việc hàng loạt / đổi giọng / tách nhạc: xem voice_api_more.py), giữ KEEP_S sau khi kết thúc
Không ghi nội dung vào nhật ký. App tắt / API tắt giữa chừng: việc về hàng chờ, làm tiếp khi API mở lại."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

KEEP_S = 24 * 3600
MAX_QUEUED = 50
MAX_BYTES = 2 * 1024 ** 3           # tổng chỗ trên ổ cho mọi việc (kể cả phần ước tính của việc chưa xong)
SPARE = 1024 ** 3                   # luôn chừa ổ đĩa
MAX_CRASH = 3                       # app chết 3 lần liền mà việc không nhích được đoạn nào -> thôi
ACTIVE = ("queued", "running")
_ID = re.compile(r"job_[0-9a-f]{20}")


def write_json(f: Path, v) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(v, ensure_ascii=False), "utf-8")
    os.replace(tmp, f)


class Full(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class Clash(Exception):
    """Cùng Idempotency-Key nhưng nội dung khác."""


class Box:
    def __init__(self, root: Path):
        self.root = root
        self._lock = threading.RLock()
        self.recs: dict[str, dict] = {}
        for d in sorted(root.glob("job_*")) if root.is_dir() else []:
            if not _ID.fullmatch(d.name):
                continue
            try:
                r = json.loads((d / "job.json").read_text("utf-8"))
                assert r["id"] == d.name and r["status"] in (*ACTIVE, "completed", "failed", "cancelled")
            except FileNotFoundError:
                shutil.rmtree(d, ignore_errors=True)        # nhận dở lúc app tắt
                continue
            except (OSError, ValueError, KeyError, TypeError, AssertionError):
                continue                                    # không đọc được lúc này: để yên, đừng xoá nhầm kết quả
            if r["status"] == "running":
                r["status"], r["crash"] = "queued", r.get("crash", 0) + 1
                if r["crash"] >= MAX_CRASH:
                    r.update(status="failed", finished=time.time(), error={"code": "interrupted", "message": "dytool bị tắt giữa chừng nhiều lần"})
            self.recs[d.name] = r
        for d in root.glob("up_*") if root.is_dir() else []:     # file đang nhận dở lúc app tắt
            shutil.rmtree(d, ignore_errors=True)
        self.sweep()

    def dir(self, r: dict) -> Path:
        return self.root / r["id"]

    def save(self, r: dict) -> None:
        with self._lock:
            if r["id"] in self.recs:            # đã bị xoá thì không dựng lại
                write_json(self.dir(r) / "job.json", r)

    def all(self, key: str | None = None) -> list[dict]:
        """Mới nhất trước. key = chỉ việc của khoá đó."""
        self.sweep()
        with self._lock:
            return sorted((r for r in self.recs.values() if key is None or r["key"] == key), key=lambda r: -r["created"])

    def get(self, jid: str, key: str | None = None) -> dict | None:
        self.sweep()
        r = self.recs.get(jid)
        return r if r and (key is None or r["key"] == key) else None

    def next(self) -> dict | None:
        with self._lock:
            return min((r for r in self.recs.values() if r["status"] == "queued"), key=lambda r: r["queued"], default=None)

    def sweep(self) -> None:
        now = time.time()
        with self._lock:
            for r in [r for r in self.recs.values() if r["status"] not in ACTIVE and now - (r.get("finished") or r["created"]) > KEEP_S]:
                self.remove(r)          # trong khoá: không xoá nhầm việc vừa bấm Thử lại

    def remove(self, r: dict) -> None:
        with self._lock:
            self.recs.pop(r["id"], None)
        d = self.dir(r)
        (d / "job.json").unlink(missing_ok=True)        # file kết quả đang tải thì chưa xoá được: lần mở app sau dọn nốt
        shutil.rmtree(d, ignore_errors=True)

    # ----- nhận việc -----
    def seen(self, key: str, idem: str, sig: str) -> dict | None:
        """Việc đã nhận với cùng Idempotency-Key. Khác nội dung -> Clash."""
        if not idem:
            return None
        with self._lock:
            r = next((x for x in self.recs.values() if x["key"] == key and x.get("idem") == idem), None)
        if r and r["sig"] != sig:
            raise Clash()
        return r

    def room(self, need: int) -> None:
        with self._lock:
            if sum(r["status"] in ACTIVE for r in self.recs.values()) >= MAX_QUEUED:
                raise Full("queue_full", f"Đã có {MAX_QUEUED} việc đang chờ, thử lại sau")
            used = sum(r.get("bytes") or 0 for r in self.recs.values())
        if used + need > MAX_BYTES:
            raise Full("storage_full", "Kho kết quả đầy (2 GB): xoá bớt việc đã xong rồi gửi lại")
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free < need + SPARE:
            raise Full("disk_full", "Ổ đĩa gần hết chỗ")

    def add(self, key: dict, kind: str, req: dict, fill, need: int, idem: str = "", sig: str = "", total: int = 0, **more) -> tuple[dict, bool]:
        """fill(thư mục) đặt file đầu vào. -> (việc, True nếu mới)."""
        with self._lock:                # 2 yêu cầu trùng Idempotency-Key tới cùng lúc: chỉ 1 cái tạo việc
            if r := self.seen(key["id"], idem, sig):
                return r, False
            self.room(need)
            now = time.time()
            r = {"id": "job_" + secrets.token_hex(10), "key": key["id"], "key_name": key["name"], "kind": kind, "status": "queued",
                 "created": now, "queued": now, "started": 0, "finished": 0, "stage": "", "done": 0, "total": total, "req": req, "marks": [],
                 "bytes": need, "need": need, "idem": idem, "sig": sig, "error": None, "result": None, "crash": 0, **more}
            d = self.dir(r)
            d.mkdir(parents=True)
            try:
                fill(d)
                write_json(d / "job.json", r)
            except BaseException:
                shutil.rmtree(d, ignore_errors=True)
                raise
            self.recs[r["id"]] = r
        return r, True

    # ----- kết thúc / làm lại -----
    def finish(self, r: dict, status: str, error: dict | None = None, result: dict | None = None) -> None:
        d, drop = self.dir(r), []
        if status == "completed":
            result = dict(result or {})
            drop = ["chunks.json", "in.bin", "audio.pcm", *result.pop("drop", [])]
            r.update(stage="", finished=time.time(), error=error, result=result)
            self.save({**r, "status": status})          # ghi "xong" trước rồi mới xoá đầu vào: app chết giữa 2 bước vẫn còn kết quả
            for f in drop:
                (d / f).unlink(missing_ok=True)
        try:
            size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        except OSError:
            size = 0
        r.update(stage="", finished=time.time(), error=error, result=result, bytes=size)
        r["status"] = status            # sau cùng: app hỏi đúng lúc này không thấy "completed" mà chưa có kết quả
        self.save(r)

    def again(self, r: dict) -> None:
        """Thử lại việc lỗi / đã huỷ: phần đã đọc xong giữ nguyên."""
        with self._lock:
            self.room(r["need"] - (r.get("bytes") or 0))        # chỗ việc này đang chiếm đã tính rồi
        if h := r.get("hook"):              # làm lại = sự kiện mới
            h.update(state="wait", tries=0, next=0, id="msg_" + secrets.token_hex(12))
        r.update(bytes=max(r["need"], r.get("bytes") or 0), queued=time.time(), finished=0, error=None, result=None, stage="", crash=0)
        r["status"] = "queued"
        self.save(r)
