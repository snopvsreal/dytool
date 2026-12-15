"""Lô bài toán (đợt 3, bàn với Codex 2026-12-15): 1 lô = 1 dự án cha (format "batch") gom N video toán con.

meta.json của lô: fmt / kind / level / trap / style = tham số sinh đề, rows = [[mã con, …], …] — mỗi dòng là 1 bài, mã CUỐI là bài đang
dùng, mã trước đó = đề cũ của dòng đó (Đổi đề giữ video cũ, bản mới lỗi vẫn mở lại được đề cũ). Video con là video toán bình thường,
meta.batch = mã lô; Thư viện / Gần đây chỉ hiện lô (Studio.listing).

- Đổi đề = video con mới cùng dạng / kiểu / mức, đề khác (seed mới, tránh đề đã dùng). Thử lại = cùng đề (Studio.redo).
- Bài đang chờ / đang dựng: không đổi đề, không bỏ.
"""
from __future__ import annotations

import random
import shutil
import time

from . import formats, puzzles
from .project import MadeError

MAX_ROWS = 40
WORKING = ("queued", "running")


class Batches:
    """Phần lô của Studio (dùng _gate, _write, meta, dir, items, enqueue, redo, kick)."""

    def batch_new(self, count: int, fmt: str, kind: str = "", level: str = "", trap: str = "", style: str = "") -> str:
        count = max(1, min(20, int(count or 1)))
        fmt = fmt if fmt in formats.FORMATS else "seq"
        bid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
        while (self.root / bid).exists():
            bid = bid[:-3] + f"{random.randrange(4096):03x}"
        (self.root / bid).mkdir()
        kname = formats.FORMATS[fmt]["kinds"].get(kind, "") if kind else ""
        name = f"{count} bài {formats.FORMATS[fmt]['name'].lower()}" + (f" · {kname.lower()}" if kname else "")
        self._write(bid, id=bid, created=time.time(), format="batch", status="done", name=name, fmt=fmt, kind=kind,
                    level=level if level in puzzles.LEVELS else "", trap=trap, style=style, rows=[], brand=self.brands.snap())
        self._batch_add_rows(bid, count)
        return bid

    def batch(self, bid: str) -> dict:
        m = self.meta(bid)
        if not m or m.get("format") != "batch":
            raise MadeError("Không thấy lô này (có thể đã xoá)")
        return m

    def _batch_kids(self, bid: str, n: int, m: dict) -> list[str]:
        """Video con ghi sẵn batch=bid ngay lúc tạo, CHƯA chạy (kick sau khi ghi rows — _batch_repair lo trường hợp app tắt giữa chừng)."""
        return self.enqueue(n, m.get("kind") or "", m.get("level") or "", m.get("fmt") or "seq", trap=m.get("trap") or "",
                            style=m.get("style") or "", brand=self.brand_of(m), batch=bid, start=False)

    def _batch_add_rows(self, bid: str, n: int) -> None:
        with self._gate:
            m = self.batch(bid)
            n = max(1, min(int(n or 1), MAX_ROWS - len(m.get("rows") or [])))
            if n <= 0 or len(m.get("rows") or []) >= MAX_ROWS:
                raise MadeError(f"Một lô tối đa {MAX_ROWS} bài")
            ids = self._batch_kids(bid, n, m)
            self._write(bid, rows=(m.get("rows") or []) + [[k] for k in ids])
        self.kick()

    def batch_add(self, bid: str, n: int = 1) -> None:
        self._batch_add_rows(bid, n)

    def _row(self, m: dict, i: int, cur: str = "") -> list[str]:
        """Dòng i, đối chiếu mã đề đang dùng `cur` (trang gửi kèm): lô vừa đổi ở cửa sổ khác thì từ chối, không đụng nhầm bài."""
        rows = m.get("rows") or []
        if not 0 <= i < len(rows) or (cur and rows[i][-1] != cur):
            raise MadeError("Lô vừa đổi ở cửa sổ khác — tải lại trang rồi thử lại")
        return rows[i]

    def batch_swap(self, bid: str, i: int, cur: str = "") -> str:
        """Đổi đề bài i: video con mới (đề khác), đề cũ giữ trong dòng."""
        with self._gate:
            m = self.batch(bid)
            row = self._row(m, i, cur)
            cur = self.meta(row[-1]) or {}
            if cur.get("status") in WORKING:
                raise MadeError("Bài này đang chờ / đang dựng, xong rồi hãy đổi đề")
            k = self._batch_kids(bid, 1, m)[0]
            rows = m["rows"]
            rows[i] = row + [k]
            self._write(bid, rows=rows)
        self.kick()
        return k

    def batch_pick(self, bid: str, i: int, kid: str, cur: str = "") -> None:
        """Dùng lại 1 đề cũ của dòng i (đưa lên cuối dòng). Đề đang dùng còn chờ / đang dựng thì không (mất dấu việc đang chạy)."""
        with self._gate:
            m = self.batch(bid)
            row = self._row(m, i, cur)
            if kid not in row:
                raise MadeError("Không thấy đề này")
            if (self.meta(row[-1]) or {}).get("status") in WORKING:
                raise MadeError("Đề mới của bài này đang chờ / đang dựng, xong rồi hãy đổi")
            rows = m["rows"]
            rows[i] = [x for x in row if x != kid] + [kid]
            self._write(bid, rows=rows)

    def batch_retry(self, bid: str, i: int, cur: str = "") -> None:
        with self._gate:
            m = self.batch(bid)
            self.redo(self._row(m, i, cur)[-1])

    def batch_drop(self, bid: str, i: int, cur: str = "") -> None:
        """Bỏ bài i khỏi lô (xoá cả các đề cũ của dòng)."""
        with self._gate:
            m = self.batch(bid)
            row = self._row(m, i, cur)
            if any((self.meta(k) or {}).get("status") == "running" for k in row):
                raise MadeError("Bài này đang dựng — bấm Dừng trước")
            rows = m["rows"]
            del rows[i]
            self._write(bid, rows=rows)
            for k in row:
                shutil.rmtree(self.dir(k), ignore_errors=True)

    def batch_forget(self, kid: str, bid: str) -> None:
        """Video con bị xoá ở màn riêng của nó: gỡ khỏi dòng (dòng trống thì bỏ dòng)."""
        with self._gate:
            m = self.meta(bid)
            if not m or m.get("format") != "batch":
                return
            rows = [[k for k in r if k != kid] for r in m.get("rows") or []]
            self._write(bid, rows=[r for r in rows if r])

    def batch_delete(self, bid: str) -> None:
        m = self.batch(bid)
        kids = [k for r in m.get("rows") or [] for k in r]
        if any((self.meta(k) or {}).get("status") == "running" for k in kids):
            raise MadeError("Đang dựng 1 bài trong lô — bấm Dừng trước")
        for k in kids:
            if (self.meta(k) or {}).get("status") == "queued":
                self._write(k, status="error", error="Đã xoá lô")      # hàng chờ không nhặt nữa
        for k in kids:
            shutil.rmtree(self.dir(k), ignore_errors=True)
        shutil.rmtree(self.dir(bid), ignore_errors=True)

    def batch_view(self, m: dict) -> dict:
        """Tóm tắt lô cho danh sách + màn lô: rows (meta bài đang dùng + số đề cũ), đếm, trạng thái chung, ảnh bìa."""
        rows, n = [], {"done": 0, "running": 0, "queued": 0, "error": 0}
        for i, r in enumerate(m.get("rows") or []):
            cur = self.meta(r[-1]) or {"id": r[-1], "status": "error", "error": "Không còn video"}
            st = cur.get("status") or "queued"
            n[st if st in n else "error"] += 1
            rows.append({"i": i, "m": cur, "old": [self.meta(k) or {"id": k} for k in r[:-1]][::-1]})
        total = len(rows)
        status = "running" if n["running"] else "queued" if n["queued"] else "done" if n["done"] == total and total else (
            "error" if n["error"] else "done")
        cover = next((x["m"]["id"] for x in rows if x["m"].get("status") == "done"), "")
        cm = self.meta(cover) or {} if cover else {}
        return {"rows": rows, "n": n, "total": total, "status": status, "cover": cover, "cover_t": cm.get("size") or 0}

    def _batch_repair(self) -> None:
        """Mở app: video con có batch mà không nằm trong dòng nào (app tắt giữa lúc thêm bài) -> thêm thành dòng mới;
        lô đã mất -> bỏ dấu batch (hiện như video thường)."""
        items = self.items()
        lots = {m["id"]: m for m in items if m.get("format") == "batch"}
        for m in items:
            bid = m.get("batch")
            if not bid:
                continue
            lot = lots.get(bid)
            if not lot:
                self._write(m["id"], batch=None)
            elif not any(m["id"] in r for r in lot.get("rows") or []):
                lot["rows"] = (lot.get("rows") or []) + [[m["id"]]]
                self._write(bid, rows=lot["rows"])

    def listing(self) -> list[dict]:
        """Thư viện / Gần đây: lô hiện 1 mục (kèm kids_done / kids_total / cover_of), video con ẩn."""
        out = []
        for m in self.items():
            if m.get("batch"):
                continue
            if m.get("format") == "batch":
                v = self.batch_view(m)
                m = {**m, "status": v["status"], "kids_done": v["n"]["done"], "kids_total": v["total"],
                     "kids_err": v["n"]["error"], "cover_of": v["cover"], "cover_t": v["cover_t"]}
            out.append(m)
        return out
