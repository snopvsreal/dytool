"""Dự án Create = 1 video theo mô tả (made/hyper.py) làm trọn trong 1 màn /made/p/<id>: trò chuyện với AI | kịch bản | video.

Dữ liệu ở data/made/<id>/: meta.json (status, ver = bản đang dùng, vers = danh sách bản, export = việc xuất MP4 đang chờ), script.json,
chat.json, parts.json, tm.json, thumbs/<cảnh>.jpg, cover.jpg, hf/ (chỗ dựng) + versions/<n>/ (bản sao đủ bộ của từng lần dựng, giữ KEEP
bản: hf/index.html + giọng để XEM NGAY bằng <hyperframes-player>, video.mp4 chỉ có khi đã xuất). video.mp4 ở ngoài = file đưa sang
dytool Edit / Edit gửi về (edited_ver = bản đó); dự án đợt 1 (chưa có hf/) vẫn phát MP4 như cũ.

Luật (bàn với Codex 2026-12-15):
- Cảnh có mã cố định (hyper.clean_script) -> thêm / xoá / đảo cảnh không phải vẽ lại cả video.
- Dựng xong mới thay video đang xem và ghi thành 1 bản; lỗi / Dừng -> bản cũ còn nguyên. Về bản cũ = chép file, không dựng lại.
- Dựng = bản xem HTML (không MP4). MP4 xuất khi bấm Lưu / Mở trong Edit, từ ĐÚNG bộ file của bản đang xem (đợt 2, bàn với Codex).
- AI chỉ sửa khi được bảo sửa; gắn nhãn "Cảnh 3" thì MÁY chỉ nhận thay đổi của cảnh đó, AI có viết thêm cũng bỏ.
- Đang trả lời / soạn / dựng thì không sửa kịch bản được; mỗi lần lưu kèm số `rev`, lệch thì từ chối (2 cửa sổ cùng mở).
"""
from __future__ import annotations

import json
import os
import random
import shutil
import threading
import time
from pathlib import Path

from . import formats, hyper
from . import ideas as I

KEEP = 8
HISTORY = 14
FILES = ("script.json", "parts.json", "tm.json", "cover.jpg")        # video.mp4 (liên kết cứng) + thumbs/ xử lý riêng


class MadeError(RuntimeError):
    pass


def _dump(f: Path, data) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(f)


def _load(f: Path, default=None):
    try:
        return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _link(a: Path, b: Path) -> None:
    """Video nặng: liên kết cứng (không tốn ổ); video mới luôn vào bằng replace() nên bản cũ không bị ghi đè."""
    tmp = b.with_name(b.name + ".tmp")
    tmp.unlink(missing_ok=True)
    try:
        os.link(a, tmp)
    except OSError:
        shutil.copyfile(a, tmp)
    hyper.swap_in(tmp, b)


TALK = """Bạn là biên tập video ngắn dọc (TikTok / Reels), làm cùng chủ kênh người Việt trong phần mềm dytool. Trả lời tin nhắn CUỐI của họ.
Phần mềm vẽ video bằng hình khối, đường nét, chữ lớn, biểu đồ, sơ đồ chuyển động (không có ảnh chụp, không có video quay) rồi tự
thêm giọng đọc và phụ đề.

Trả về DUY NHẤT một JSON, chỉ ghi những khoá cần dùng:
{"reply": "câu trả lời tiếng Việt, tự nhiên, dưới 60 từ, không Markdown, nói đúng việc đã làm",
 "ideas": [ý tưởng, chỉ khi họ xin ý tưởng],
 "write": "chủ đề đầy đủ để soạn kịch bản (chỉ khi CHƯA có kịch bản và họ muốn làm video về việc đó)",
 "scenes": [{"id": "s1", "say": "lời đọc", "show": "hình"}],
 "title": "…", "caption": "…", "look": "khoá phong cách",
 "draw": "yêu cầu cho người vẽ"}

QUY TẮC
- Họ chỉ hỏi, khen hay bàn bạc: chỉ có "reply". Không tự ý sửa khi chưa được bảo.
- Họ bảo sửa kịch bản: "scenes" = TOÀN BỘ các cảnh sau khi sửa, đúng thứ tự, giữ nguyên "id" của cảnh cũ; cảnh mới ghi "id": "new"; cảnh
  không được nhắc tới chép lại y nguyên từng chữ. Không đổi gì thì không ghi "scenes".
- Chỉ đổi cách vẽ (màu, cỡ, vị trí, nhịp chuyển động, chữ trên hình): nếu ĐÃ có video thì ghi "draw", nói rõ cảnh nào, và KHÔNG ghi
  "scenes" trừ khi mục "show" của cảnh đó không còn đúng. Chưa có video thì sửa "show".
- Tin có nhãn [Cảnh …]: chỉ động tới đúng cảnh đó.
- Lời đọc: câu ngắn, tự nhiên, mỗi cảnh không quá 30 tiếng, không ký hiệu, không emoji. Không bịa số liệu; dữ kiện mới không chắc thì nói
  trong "reply".
- "reply" không hứa việc phần mềm không làm được (nhạc nền, đăng bài, ảnh thật)."""


class Projects:
    """Phần dự án của Studio (dùng _lock, _write, meta, dir, items, kick, cfg, settings, enqueue của Studio)."""

    # ---------------------------------------------------------------- tạo, soạn

    def hyper_new(self, topic: str, secs: int = 45, way: str = "", look: str = "", provider: str = "", mode: str = "write") -> str:
        """Dự án mới. mode "write" = soạn kịch bản luôn; "talk" = AI trả lời (nghĩ ý tưởng) trước. -> mã."""
        topic = str(topic or "").strip()[:2000]
        if len(topic) < 3:
            raise MadeError("Gõ chủ đề trước")
        vid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
        (self.root / vid).mkdir()
        self._write(vid, id=vid, created=time.time(), format="hyper", name=" ".join(topic.split())[:80], status="draft", rev=0,
                    brand=self.brands.snap(),
                    ask={"topic": topic, "secs": secs if secs in hyper.LENGTHS else 45, "way": way if way in hyper.WAYS else "",
                         "look": look if look in hyper.LOOKS else "", "provider": provider})
        if mode == "talk":
            self.chat_send(vid, topic)
        else:
            self._say(vid, role="user", text=topic)
            self.hyper_write(vid)
        return vid

    # ---------------------------------------------------------------- mẫu số liệu (datavid.py — Python làm hết, không AI)

    def data_new(self, d: dict, brand: str = "") -> str:
        """Dự án Biểu đồ / Xếp hạng: kịch bản sinh từ số liệu, vào hàng chờ dựng luôn. -> mã."""
        from . import datavid
        d = datavid.clean(d)
        b = self.brands.snap(brand) if brand else self.brands.snap()
        vid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
        (self.root / vid).mkdir()
        self._write(vid, id=vid, created=time.time(), format="hyper", name=d["title"][:80] or datavid.KINDS[d["kind"]], status="draft", rev=0,
                    brand=b, ask={"topic": d["title"], "secs": 45, "way": "", "look": "", "provider": "", "data": d["kind"]})
        self._put_script(vid, datavid.script(d, b.get("outro_text") or ""))
        if hyper.installed():
            self.hyper_build(vid)
        return vid

    def data_save(self, vid: str, d: dict) -> dict:
        """Sửa số liệu ở màn dự án: viết lại lời đọc theo số mới (chưa dựng — người dùng bấm Dựng bản mới)."""
        from . import datavid
        with self._gate:
            m, old = self._hyper(vid), self.hyper_script(vid)
            if not old or not old.get("data"):
                raise MadeError("Dự án này không phải mẫu số liệu")
            if int(d.get("rev") or 0) != int(m.get("rev") or 0):
                raise MadeError("Số liệu vừa đổi ở cửa sổ khác. Tải lại trang để sửa tiếp")
            sc = datavid.script(d, self.brand_of(m).get("outro_text") or "")
            auto = datavid.script(old["data"], self.brand_of(m).get("outro_text") or "")["caption"]
            if m.get("caption") and m.get("caption") != auto:          # caption người dùng đã sửa tay: giữ
                sc["caption"] = m["caption"]
            self._write(vid, ask={**m["ask"], "topic": sc["data"]["title"], "data": sc["data"]["kind"]})
            return self._put_script(vid, sc)

    # ---------------------------------------------------------------- quảng cáo quần áo (product.py)

    UP_RE = r"[0-9a-f]{16}"

    def up_dir(self, tok: str) -> Path:
        import re as _re
        if not _re.fullmatch(self.UP_RE, tok or ""):
            raise MadeError("Phiên tải ảnh không hợp lệ — tải ảnh lại")
        return self.root / "_up" / tok

    def product_upload(self, files: list[tuple[str, bytes]]) -> tuple[str, list[dict]]:
        """Ảnh người dùng gửi -> thư mục tạm _up/<tok>/p1.jpg… (xoay đúng chiều, ≤ 1600px). -> (tok, photos)."""
        import secrets
        from . import product
        if not files:
            raise MadeError("Chưa chọn ảnh nào")
        if len(files) > product.MAX_PHOTOS:
            raise MadeError(f"Tối đa {product.MAX_PHOTOS} ảnh mỗi sản phẩm")
        self._up_cleanup()
        tok = secrets.token_hex(8)
        d = self.up_dir(tok)
        d.mkdir(parents=True)
        photos = []
        try:
            for i, (name, data) in enumerate(files):
                if len(data) > 40 * 1024 * 1024:
                    raise MadeError(f"{name}: ảnh quá lớn (> 40 MB)")
                raw = d / f"raw{i}"
                raw.write_bytes(data)
                try:
                    w, h = product.prepare_photo(raw, d / f"p{i + 1}.jpg")
                except ValueError as e:
                    raise MadeError(str(e)) from e
                finally:
                    raw.unlink(missing_ok=True)
                photos.append({"f": f"p{i + 1}.jpg", "w": w, "h": h})
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise
        return tok, photos

    def _up_cleanup(self) -> None:
        for x in (self.root / "_up").glob("*") if (self.root / "_up").is_dir() else []:
            try:
                if time.time() - x.stat().st_mtime > 86400:
                    shutil.rmtree(x, ignore_errors=True)
            except OSError:
                pass

    def product_analyze(self, tok: str, photos: list[dict], provider: str = "") -> dict:
        """AI đọc ảnh (bản thu nhỏ 1024px) -> gợi ý điền form."""
        from PIL import Image
        from . import product
        d = self.up_dir(tok)
        small = []
        for p in photos[:product.MAX_PHOTOS]:
            src, dst = d / p["f"], d / ("ai-" + p["f"])
            if not dst.is_file():
                with Image.open(src) as im:
                    im.thumbnail((1024, 1024))
                    im.save(dst, quality=85)
            small.append(dst)
        from . import product_ai
        try:
            r = product_ai.read_photos(small, provider or None)          # bước 1: loại sản phẩm, điều nhìn thấy, điểm, phong cách hợp
        except Exception as e:      # noqa: BLE001 — AIError / JSON hỏng: người dùng vẫn tự điền được
            raise MadeError(f"AI chưa đọc được ảnh: {str(e)[:200]}") from e
        tpl = next((t for t in self.products.all() if t["builtin"] and t["style"] == r["styles"][0]), self.products.all()[0])
        p = product.clean({**r, "photos": photos, "tpl": tpl})
        try:
            w = product_ai.write_lines(p, tpl["style"], provider or None)  # bước 2: lời theo giọng của mẫu gợi ý
        except Exception as e:      # noqa: BLE001 — có điều đọc được rồi: vẫn điền, lời để trống
            return {**r, "tpl": tpl, "lines_err": f"AI chưa viết được lời: {str(e)[:160]}"}
        for pt, say in zip(r["points"], w["says"]):
            pt["say"] = say
        return {**r, **{k: w[k] for k in ("hook", "mix", "cta", "caption")}, "tpl": tpl}

    def product_rewrite(self, p: dict, style: str, provider: str = "") -> dict:
        """Đổi mẫu: viết lại lời theo giọng phong cách mới từ điều đã đọc (không gửi lại ảnh)."""
        from . import product, product_ai
        p = product.clean(p)
        try:
            return product_ai.write_lines(p, style, provider or None)
        except Exception as e:      # noqa: BLE001
            raise MadeError(f"AI chưa viết được lời: {str(e)[:200]}") from e

    def product_new(self, tok: str, d: dict, caption: str = "", brand: str = "") -> str:
        """Tạo dự án từ ảnh đã tải + form đã duyệt, vào hàng chờ dựng. -> mã."""
        from . import product
        src = self.up_dir(tok)
        d = product.clean(d)
        if not d["photos"]:
            raise MadeError("Chưa có ảnh sản phẩm")
        b = self.brands.snap(brand) if brand else self.brands.snap()
        with self._gate:                                     # bấm Dựng 2 lần: lần 2 thấy thư mục tạm đã chuyển đi
            if not all((src / p["f"]).is_file() for p in d["photos"]):
                raise MadeError("Ảnh đã hết hạn hoặc đã dùng — tải ảnh lại")
            vid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
            while (self.root / vid).exists():
                vid = time.strftime("m%Y%m%d-%H%M%S-") + f"{random.randrange(4096):03x}"
            (self.root / vid).mkdir()
            src.rename(self.root / vid / "photos")              # chuyển nguyên thư mục (cùng ổ) — không còn ở _up
        sc = product.script(d, b.get("outro_text") or "")
        if caption.strip():
            sc["caption"] = " ".join(caption.split())[:600]
        self._write(vid, id=vid, created=time.time(), format="hyper", name=sc["title"][:80], status="draft", rev=0, brand=b,
                    ask={"topic": sc["title"], "secs": 30, "way": "", "look": "", "provider": "", "product": d["tpl"]["id"] or "custom"})
        self._put_script(vid, sc)
        for f in (self.root / vid / "photos").glob("ai-*"):  # bản thu nhỏ gửi AI
            f.unlink(missing_ok=True)
        if hyper.installed():
            self.hyper_build(vid)
        return vid

    def product_save(self, vid: str, d: dict, rev: int) -> dict:
        """Sửa sản phẩm / mẫu ở màn dự án: viết lại lời đọc (chưa dựng). Ảnh giữ nguyên (đã chép trong dự án)."""
        from . import product
        with self._gate:
            m, old = self._hyper(vid), self.hyper_script(vid)
            if not old or not old.get("product"):
                raise MadeError("Dự án này không phải mẫu quần áo")
            if int(rev or 0) != int(m.get("rev") or 0):
                raise MadeError("Dự án vừa đổi ở cửa sổ khác. Tải lại trang để sửa tiếp")
            d = dict(d, photos=old["product"]["photos"])
            outro = self.brand_of(m).get("outro_text") or ""
            sc = product.script(d, outro)
            auto = product.script(old["product"], outro)["caption"]
            if m.get("caption") and m.get("caption") != auto:          # caption người dùng đã sửa tay: giữ
                sc["caption"] = m["caption"]
            self._write(vid, ask={**m["ask"], "topic": sc["title"], "product": sc["product"]["tpl"]["id"] or "custom"})
            return self._put_script(vid, sc)

    def _hyper(self, vid: str, free: bool = True) -> dict:
        m = self.meta(vid)
        if not m or m.get("format") != "hyper":
            raise MadeError("Không thấy dự án này (có thể đã xoá)")
        if free and (m.get("status") in ("queued", "running", "writing") or self.chat_pending(vid)):
            raise MadeError("Đang làm việc trước, chờ xong rồi thử lại")
        return m

    def preview(self, vid: str, m: dict | None = None) -> int:
        """Số bản có trang xem HTML (đang dùng), 0 = không có (dự án đợt 1 / chưa dựng)."""
        m = m or self.meta(vid) or {}
        n = int(m.get("ver") or 0)
        return n if n and (self.dir(vid) / "versions" / str(n) / "hf" / "index.html").is_file() else 0

    def mp4(self, vid: str, m: dict | None = None) -> Path | None:
        """MP4 của bản đang dùng: bản dytool Edit gửi về > bản đã xuất > video đợt 1. None = chưa xuất."""
        m, d = m or self.meta(vid) or {}, self.dir(vid)
        n = int(m.get("ver") or 0)
        for f, ok in ((d / "video.mp4", n and m.get("edited_ver") == n), (d / "versions" / str(n) / "video.mp4", n),
                      (d / "video.mp4", not m.get("vers"))):
            if ok and f.is_file():
                return f
        return None

    def has_video(self, vid: str) -> bool:
        m = self.meta(vid) or {}
        return bool(self.preview(vid, m) or self.mp4(vid, m))

    def rest(self, vid: str) -> str:
        """Trạng thái lúc không làm gì: có video = Xong, chưa có = Bản nháp."""
        return "done" if self.has_video(vid) else "draft"

    def hyper_write(self, vid: str, topic: str = "") -> None:
        """AI soạn kịch bản ở luồng nền (không giữ khoá việc nặng)."""
        with self._gate:
            m = self._hyper(vid)
            a = dict(m["ask"])
            if topic:
                a["topic"] = str(topic)[:2000]
            self._write(vid, status="writing", error="", writing_at=time.time(), ask=a)

        def run():
            try:
                sc = hyper.write_script(a["topic"], a["secs"], a["way"], "", a.get("provider") or None)
                sc["look"] = a["look"]
                sc = self._put_script(vid, sc)
                n = len(sc["facts"])
                self._say(vid, role="ai", text=f"Đã soạn {len(sc['scenes'])} cảnh" + (f", {n} dữ kiện có nguồn." if n else "."))
                self._write(vid, status=self.rest(vid), error="")
            except Exception as e:      # noqa: BLE001
                if self.meta(vid):
                    err = str(e)[:300] or type(e).__name__
                    self._say(vid, role="ai", state="error", text=f"Chưa soạn được kịch bản: {err}", retry="write")
                    self._write(vid, status=self.rest(vid), error=err)
        threading.Thread(target=run, daemon=True, name="hyper-script").start()

    # ---------------------------------------------------------------- kịch bản

    def hyper_script(self, vid: str) -> dict | None:
        try:
            return _load(self.dir(vid) / "script.json")
        except MadeError:
            return None

    def _put_script(self, vid: str, sc: dict) -> dict:
        m = self.meta(vid)
        if not m:
            raise MadeError("Không thấy dự án này (có thể đã xoá)")
        self._first_version(vid)
        sc = dict(hyper.clean_script(sc), look=sc.get("look") if sc.get("look") in hyper.LOOKS else "")
        _dump(self.dir(vid) / "script.json", sc)
        self._write(vid, rev=int(m.get("rev") or 0) + 1, name=sc["title"] or m.get("name"), caption=sc["caption"],
                    summary=(sc["scenes"][0]["say"] if sc["scenes"] else "")[:120])
        return sc

    def hyper_save(self, vid: str, body: dict) -> dict:
        """Người dùng sửa tay (tự lưu). body = kịch bản + rev trang đang giữ."""
        with self._gate:
            m, old = self._hyper(vid), self.hyper_script(vid)
            if not old:
                raise MadeError("Chưa có kịch bản")
            if int(body.get("rev") or 0) != int(m.get("rev") or 0):
                raise MadeError("Kịch bản vừa đổi ở cửa sổ khác. Tải lại trang để sửa tiếp")
            new = {**old, **{k: body[k] for k in ("title", "look", "scenes") if k in body}}
            if old.get("product") and isinstance(new.get("scenes"), list):     # quần áo: giữ loại cảnh theo mã (form chỉ gửi lời)
                was = {x["id"]: x for x in old["scenes"]}
                new["scenes"] = [dict(x, **{k: was[x.get("id")][k] for k in ("kind", "pt") if k in was.get(x.get("id"), {})})
                                 for x in new["scenes"] if isinstance(x, dict)]
            if len(hyper.clean_script(new)["scenes"]) < 2:
                raise MadeError("Kịch bản cần ít nhất 2 cảnh có lời đọc")
            return self._put_script(vid, new)

    def set_provider(self, vid: str, provider: str) -> None:
        m = self._hyper(vid, free=False)
        self._write(vid, ask={**m["ask"], "provider": provider})

    def dirty(self, vid: str, m: dict | None = None, sc: dict | None = None) -> bool:
        """Kịch bản đã đổi so với video đang xem?"""
        m, sc = m or self.meta(vid) or {}, sc or self.hyper_script(vid)
        cur = next((v for v in m.get("vers") or [] if v["n"] == m.get("ver")), None)
        return bool(cur and sc and cur.get("key") != hyper.script_key(sc))

    # ---------------------------------------------------------------- dựng, các bản

    def hyper_build(self, vid: str, want: str = "", scene: str = "", fresh: bool = False) -> None:
        """Vào hàng chờ dựng. want = yêu cầu vẽ; scene = chỉ cảnh này; fresh = bỏ hình cũ, vẽ lại từ đầu."""
        with self._gate:
            self._queue(vid, want, scene, fresh)

    def _queue(self, vid: str, want: str, scene: str, fresh: bool, talking: bool = False) -> None:
        m, sc = self._hyper(vid, free=not talking), self.hyper_script(vid)
        if talking and m.get("status") in ("queued", "running", "writing"):
            raise MadeError("Đang làm việc trước, chờ xong rồi thử lại")
        if not sc or len(sc["scenes"]) < 2:
            raise MadeError("Kịch bản cần ít nhất 2 cảnh")
        if not hyper.installed():
            raise MadeError("Chưa cài HyperFrames")
        self._first_version(vid)
        want = str(want or "").strip()[:1500]
        if talking:                                          # tên bản = câu người dùng nhắn, không phải yêu cầu đã diễn giải cho AI
            note = next((x["text"] for x in reversed(self.chat(vid)) if x.get("role") == "user"), "")
        else:
            note = m.get("want_note") or "" if want and want == m.get("want") else ""
        self._write(vid, status="queued", error="", want=want, want_note=note, want_scene=scene, fresh=bool(fresh))
        self.kick()

    def _first_version(self, vid: str) -> None:
        """Video dựng trước khi có các bản: ghi lại thành bản 1 (trước lần sửa đầu tiên) để còn quay về được."""
        m = self.meta(vid)
        if not m.get("vers") and self.has_video(vid) and (self.dir(vid) / "parts.json").is_file():
            self._add_version(vid, "", float(m.get("duration") or 0), legacy=True)

    def _add_version(self, vid: str, label: str, duration: float, legacy: bool = False) -> int:
        d, m = self.dir(vid), self.meta(vid)
        vers = list(m.get("vers") or [])
        n = max([v["n"] for v in vers] or [0]) + 1
        out = d / "versions" / str(n)
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        for f in FILES:
            if (d / f).is_file():
                shutil.copyfile(d / f, out / f)
        if (d / "thumbs").is_dir():
            shutil.copytree(d / "thumbs", out / "thumbs")
        hf, size = d / "hf", 0
        if (hf / "index.html").is_file():                    # bản xem: trang + giọng CHÉP (lần dựng sau ghi đè voice.wav tại chỗ)
            for f in hf.rglob("*"):
                if f.is_file() and not f.name.endswith((".tmp", ".part.mp4")):
                    t = out / "hf" / f.relative_to(hf)
                    t.parent.mkdir(parents=True, exist_ok=True)
                    if f.parent.name == "fonts":                 # font không bao giờ bị ghi lại: liên kết cứng
                        try:
                            os.link(f, t)
                            continue
                        except OSError:
                            pass
                    shutil.copyfile(f, t)
        if legacy and (d / "video.mp4").is_file():           # video dựng từ trước khi có các bản (MP4)
            _link(d / "video.mp4", out / "video.mp4")
            size = (d / "video.mp4").stat().st_size
        vers.append({"n": n, "at": time.time(), "label": " ".join(label.split())[:120], "key": hyper.script_key(self.hyper_script(vid)),
                     "duration": duration, "mp4": size})
        keep = {int((m.get("export") or {}).get("n") or 0)}                   # bản đang chờ xuất MP4: không dọn
        gone = [v for v in vers[:-KEEP] if v["n"] not in keep]
        vers = [v for v in vers if v not in gone]
        self._write(vid, ver=n, vers=vers, duration=duration, size=size)
        for v in gone:                                       # ghi xong danh sách rồi mới dọn bản cũ
            shutil.rmtree(d / "versions" / str(v["n"]), ignore_errors=True)
        return n

    def hyper_restore(self, vid: str, n: int) -> None:
        with self._gate:
            m, d = self._hyper(vid), self.dir(vid)
            v = next((x for x in m.get("vers") or [] if x["n"] == n), None)
            src = d / "versions" / str(n)
            if not v or not ((src / "hf" / "index.html").is_file() or (src / "video.mp4").is_file()):
                raise MadeError("Không còn bản này")
            if not (src / "hf").is_dir():                    # bản đợt 1: video.mp4 ngoài = MP4 của bản đó
                _link(src / "video.mp4", d / "video.mp4")    # trước tiên: file đang mở thì dừng ở đây, chưa đổi gì
                self._write(vid, edited_ver=None)
            for f in FILES:
                if (src / f).is_file():
                    tmp = d / (f + ".tmp")
                    shutil.copyfile(src / f, tmp)
                    hyper.swap_in(tmp, d / f)
                else:
                    (d / f).unlink(missing_ok=True)
            shutil.rmtree(d / "thumbs", ignore_errors=True)
            if (src / "thumbs").is_dir():
                shutil.copytree(src / "thumbs", d / "thumbs")
            sc = self.hyper_script(vid) or {}
            self._write(vid, ver=n, rev=int(m.get("rev") or 0) + 1, status="done", error="", duration=v["duration"], size=v.get("mp4", v.get("size", 0)),
                        name=sc.get("title") or m.get("name"), caption=sc.get("caption") or "")
            self._say(vid, role="ai", text=f"Đã về bản {n}.")

    # ---------------------------------------------------------------- xuất MP4 (chỉ khi cần)

    def hyper_export(self, vid: str, then: str = "", want_n: int = 0, send: int = 0) -> bool:
        """Xếp việc xuất MP4 cho bản đang xem. then = việc người dùng đang muốn làm (save / edit) để nút đó sáng lên khi xong.
        -> True nếu MP4 đã có sẵn (làm luôn được)."""
        with self._gate:
            m = self._hyper(vid, free=False)
            if m.get("status") in ("queued", "running", "writing"):
                raise MadeError("Đang dựng bản mới, chờ xong rồi xuất")
            n, then = self.preview(vid, m), then if then in ("save", "edit", "send") else ""
            if want_n and want_n != int(m.get("ver") or 0):
                raise MadeError("Bản đang xem vừa đổi ở cửa sổ khác. Tải lại trang")
            if self.mp4(vid, m):
                if (m.get("export") or {}).get("state") == "done":
                    self._write(vid, export=None)
                return True
            if not n:
                raise MadeError("Chưa có bản nào để xuất")
            if not hyper.installed():
                raise MadeError("Chưa cài HyperFrames")
            e = m.get("export") or {}
            had = e.get("send") or []
            had = had if isinstance(had, list) else [had]
            sp = {"send": sorted(set(had) | {int(send)}) if e.get("n") == n else [int(send)]} if send else {}
            if e.get("n") == n and e.get("state") in ("queued", "running"):       # xuất xong tự gửi ĐÚNG bản n vào các kênh này
                self._write(vid, export={**e, "then": then or e.get("then", ""), **sp})
            else:
                self._write(vid, export={"id": f"{time.time():.6f}", "n": n, "state": "queued", "then": then, "at": time.time(), **sp})
        self.kick()
        return False

    def export_clear(self, vid: str) -> None:
        m = self.meta(vid) or {}
        if (m.get("export") or {}).get("state") in ("done", "error"):
            self._write(vid, export=None)

    def _export(self, vid: str, m: dict) -> None:
        """Chạy trong hàng chờ (khoá việc nặng, thanh tiến trình chung): render versions/<n>/hf -> versions/<n>/video.mp4."""
        from .. import progress
        e, d = m["export"], self.dir(vid)
        n = int(e["n"])
        src = d / "versions" / str(n)
        if not (src / "hf" / "index.html").is_file():
            raise MadeError(f"Không còn bản {n}")
        progress.step("Xuất MP4", f"Bản {n}")
        dur = hyper.export(src / "hf", src / "video.mp4", fps=int(self.settings().get("fps") or 30),
                           on_progress=progress.detail)
        size = (src / "video.mp4").stat().st_size
        with self._gate:
            cur = self.meta(vid) or {}
            vers = [{**v, "mp4": size} if v["n"] == n else v for v in cur.get("vers") or []]
            ce = cur.get("export") or {}
            mine = ce.get("id") == e.get("id")      # trong lúc xuất người dùng đã xếp việc khác: giữ việc đó
            sends = (ce if mine else e).get("send") or []       # gồm cả kênh bấm thêm lúc đang xuất
            self._write(vid, vers=vers, **({"export": {**ce, "state": "done", "at": time.time()}} if mine else {}),
                        **({"size": size} if cur.get("ver") == n else {}))
        self._say(vid, role="ai", text=f"Đã xuất MP4 bản {n} ({round(dur)} giây).")
        if sends and getattr(self, "on_send", None):      # bấm Gửi vào kênh lúc chưa có MP4: gửi bản vừa xuất
            for pid in (sends if isinstance(sends, list) else [sends]):
                try:
                    r = self.on_send(vid, int(pid), src / "video.mp4")
                    self._log(f"{m.get('name') or vid}: {r['msg']}")
                except Exception as x:      # noqa: BLE001 — MP4 đã xuất xong, gửi lại bằng nút được
                    self._log(f"{m.get('name') or vid}: chưa gửi được vào kênh — {x}", "warn")

    def times(self, vid: str, m: dict, sc: dict | None) -> dict:
        """Mốc giây từng cảnh của video đang xem; video cũ chưa ghi mốc thì ước lượng theo lời đọc."""
        tm = _load(self.dir(vid) / "tm.json")
        if tm or not sc or not self.has_video(vid):
            return {k["id"]: [k["at"], k["end"]] for k in (tm or {}).get("scenes", [])}
        est = hyper.plan_times(sc, [hyper.syllables(x["say"]) / 4.9 for x in sc["scenes"]])
        k = (m.get("duration") or est["total"]) / (est["total"] or 1)
        return {s["id"]: [round(s["at"] * k, 2), round(s["end"] * k, 2)] for s in est["scenes"]}

    def _make_hyper(self, vid: str, m: dict) -> None:
        s, d, sc = self.cfg_of(m), self.dir(vid), self.hyper_script(vid)
        if not sc:
            raise MadeError("Chưa có kịch bản")
        want, scene = m.get("want") or "", m.get("want_scene") or ""
        info = hyper.build(sc, d, self.cfg, {"voice": s["voice"], "watermark": s["watermark"], "subs": s["subs"], "accent": s["accent"],
                                             "provider": (m.get("ask") or {}).get("provider"), "fresh": m.get("fresh"), "scene": scene},
                           want=want, on_note=lambda t: self._log(t, "warn"))
        n = self._add_version(vid, m.get("want_note") or ("Vẽ lại từ đầu" if m.get("fresh") else ""), round(info["duration"], 1))
        self._write(vid, want="", want_note="", want_scene="", fresh=False, voice=s["voice"] or "Giọng mặc định")
        self.export_clear(vid)
        self._say(vid, role="ai", ver=n, text=f"Bản {n} đã xong, xem ngay được." if n > 1 else "Video đã xong, xem ngay được.")

    # ---------------------------------------------------------------- trò chuyện

    def chat(self, vid: str) -> list[dict]:
        try:
            return _load(self.dir(vid) / "chat.json", []) or []
        except MadeError:
            return []

    def chat_pending(self, vid: str) -> bool:
        c = self.chat(vid)
        return bool(c and c[-1].get("state") == "pending")

    def _say(self, vid: str, **msg) -> None:
        with self._chat_lock:
            if self.meta(vid):
                _dump(self.dir(vid) / "chat.json", [*self.chat(vid), {"at": time.time(), **msg}][-200:])

    def _answer_put(self, vid: str, **msg) -> None:
        """Điền câu trả lời vào tin đang chờ."""
        with self._chat_lock:
            c = self.chat(vid)
            if c and c[-1].get("state") == "pending" and self.meta(vid):
                c[-1] = {**{k: v for k, v in c[-1].items() if k != "state"}, "at": time.time(), **msg}
                _dump(self.dir(vid) / "chat.json", c)

    def chat_send(self, vid: str, text: str, scene: str = "") -> None:
        text = str(text or "").strip()[:2000]
        if not text:
            raise MadeError("Chưa gõ gì")
        with self._gate:
            self._hyper(vid)
            sc = self.hyper_script(vid)
            if scene and not any(x["id"] == scene for x in (sc or {}).get("scenes", [])):
                raise MadeError("Cảnh này không còn")
            self._say(vid, role="user", text=text, scene=scene)
            self._say(vid, role="ai", state="pending", text="")
        threading.Thread(target=self._answer, args=(vid, scene), daemon=True, name="made-talk").start()

    def chat_retry(self, vid: str) -> None:
        """Làm lại việc vừa hỏng (tin cuối là lỗi)."""
        with self._gate:
            m = self._hyper(vid)
            with self._chat_lock:
                c = self.chat(vid)
                if not c or c[-1].get("state") != "error":
                    raise MadeError("Không có gì để thử lại")
                last = c[-1]
            if last.get("retry") == "build":
                return self._queue(vid, m.get("want") or "", m.get("want_scene") or "", bool(m.get("fresh")))
            if last.get("retry") == "write":
                return self.hyper_write(vid)
            ask = next((x for x in reversed(c) if x["role"] == "user"), {})
            with self._chat_lock:
                _dump(self.dir(vid) / "chat.json", [*c[:-1], {"at": time.time(), "role": "ai", "state": "pending", "text": ""}])
        threading.Thread(target=self._answer, args=(vid, ask.get("scene") or ""), daemon=True, name="made-talk").start()

    def _prompt(self, vid: str, sc: dict | None) -> str:
        idx = {x["id"]: i + 1 for i, x in enumerate((sc or {}).get("scenes", []))}
        hist = []
        for x in self.chat(vid)[:-1][-HISTORY:]:
            t = x.get("text") or ""
            if x["role"] == "user":
                lab = f"[Cảnh {idx[x['scene']]} (id {x['scene']})] " if x.get("scene") in idx else ""
                hist.append(f"CHỦ KÊNH: {lab}{t}")
            elif x.get("state") != "error":
                if x.get("ideas"):
                    t += " (Ý tưởng đã đưa: " + "; ".join(i["title"] for i in x["ideas"]) + ")"
                hist.append(f"BẠN: {t}")
        if sc:
            now = ("KỊCH BẢN HIỆN TẠI (" + ("ĐÃ có video" if self.has_video(vid) else "CHƯA dựng video") + "):\n"
                   + json.dumps({k: sc.get(k) for k in ("title", "look", "scenes", "caption")}, ensure_ascii=False, indent=1))
        else:
            now = "CHƯA có kịch bản."
        looks = ", ".join(f"{k or '(trống)'} = {v}" for k, v in hyper.LOOKS.items())
        return (TALK + f"\n\nPHONG CÁCH (look): {looks}\n\nMỖI Ý TƯỞNG trong \"ideas\" là: "
                + I.SCHEMA.replace('"why":', '"desc": "chỉ với format new: video trông thế nào, 1–3 câu", "why":')
                + "\nVideo đồ hoạ mọi chủ đề = format \"new\". Các dạng toán dưới đây do phần mềm tự sinh đề, không nêu con số:\n" + I.catalog()
                + "\n\n" + now + "\n\nHỘI THOẠI:\n" + "\n".join(hist))

    def _answer(self, vid: str, scene: str) -> None:
        from .. import ai
        try:
            m, sc = self.meta(vid), self.hyper_script(vid)
            raw = ai.ask(self._prompt(vid, sc), (m.get("ask") or {}).get("provider") or None, timeout=600)
            d = hyper._json_block(raw)
            if not d:
                if not raw.strip() or "{" in raw:
                    raise MadeError("AI trả lời không đúng dạng")
                d = {"reply": raw.strip()[:1200]}
            self._apply(vid, self.hyper_script(vid), d, scene)          # đọc lại: caption sửa được cả lúc AI đang nghĩ
        except Exception as e:      # noqa: BLE001
            self._answer_put(vid, state="error", text=str(e)[:300] or type(e).__name__)

    def _apply(self, vid: str, sc: dict | None, d: dict, scene: str) -> None:
        def one(v, n: int) -> str:
            return " ".join(str(v or "").split())[:n]
        reply, xs = one(d.get("reply"), 1200), []
        for x in (d.get("ideas") if isinstance(d.get("ideas"), list) else [])[:12]:
            c = I._clean(x)
            if c:
                xs.append({**c, "iid": "k" + "".join(random.choice("0123456789abcdef") for _ in range(10))})
        if not sc:
            topic = str(d.get("write") or "").strip()
            self._answer_put(vid, text=reply or ("Để mình soạn kịch bản." if topic else "Bạn nói rõ hơn một chút nhé?"), ideas=xs)
            if topic:
                self.hyper_write(vid, topic)
            return
        new = merge(sc, d, scene)
        draw = one(d.get("draw"), 1500) if self.has_video(vid) else ""
        moved = hyper.script_key(new) != hyper.script_key(sc)
        did = moved or any(new[k] != (sc.get(k) or "") for k in ("title", "caption"))
        note = ""
        with self._gate:
            if did:
                self._put_script(vid, new)
            if self.has_video(vid) and (moved or draw):      # đã có video: sửa xong dựng luôn bản mới
                try:
                    self._queue(vid, draw, scene, False, talking=True)
                except MadeError as e:
                    note = f" {e}."
            self._answer_put(vid, text=(reply or ("Đã sửa." if did or draw else "Bạn nói rõ hơn một chút nhé?")) + note, ideas=xs)

    def idea(self, vid: str, key: str) -> dict:
        for x in self.chat(vid):
            for i in x.get("ideas") or []:
                if i.get("iid") == key:
                    return i
        raise MadeError("Không thấy ý tưởng này")

    def use_idea(self, vid: str, key: str) -> str:
        """Bấm 1 ý tưởng trong trò chuyện: dạng toán -> video toán mới; còn lại -> soạn kịch bản ngay trong dự án này
        (dự án đã có kịch bản thì mở dự án mới). -> mã dự án cần mở."""
        m, x = self._hyper(vid), self.idea(vid, key)
        if x["format"] in formats.FORMATS:
            return self.enqueue(1, idea={**x, "id": x["iid"]})[0]
        rows = (x["title"], x.get("desc") or x.get("angle"), f"Câu mở gợi ý: {x['hook']}" if x.get("hook") else "")
        topic, a = "\n".join(t for t in rows if t), m["ask"]
        if self.hyper_script(vid):
            return self.hyper_new(topic, a["secs"], a["way"], a["look"], a.get("provider") or "")
        self._say(vid, role="user", text=x["title"])
        self._write(vid, name=x["title"])
        self.hyper_write(vid, topic)
        return vid

    def _recover_chats(self) -> None:
        for m in self.items():
            if m.get("format") == "hyper" and self.chat_pending(m["id"]):
                self._answer_put(m["id"], state="error", text="App tắt lúc AI đang trả lời.")


def merge(sc: dict, d: dict, scene: str = "") -> dict:
    """Ghép phần AI trả vào kịch bản đang có. Có nhãn cảnh = chỉ nhận đúng cảnh đó."""
    old = {x["id"]: x for x in sc["scenes"]}
    rows = [x for x in (d.get("scenes") if isinstance(d.get("scenes"), list) else []) if isinstance(x, dict)]
    new = dict(sc)
    if scene:
        hit = next((x for x in rows if x.get("id") == scene), None)
        if hit:
            new["scenes"] = [{**x, **{k: hit[k] for k in ("say", "show") if str(hit.get(k) or "").strip()}} if x["id"] == scene else x
                             for x in sc["scenes"]]
    elif rows:
        seen, out = set(), []
        for x in rows:
            i = x.get("id")
            base = old.get(i) if i not in seen else None
            seen.add(i)
            row = {k: str(x.get(k) or "").strip() or (base or {}).get(k, "") for k in ("say", "show")}
            if row["say"]:
                out.append({**row, "id": i if base else ""})
        if len(out) < 2:
            raise MadeError("AI trả kịch bản thiếu cảnh, giữ nguyên bản đang có")
        new["scenes"] = out
    if not scene:
        for k in ("title", "caption"):
            if isinstance(d.get(k), str) and d[k].strip():
                new[k] = d[k]
        if isinstance(d.get("look"), str) and d["look"] in hyper.LOOKS:
            new["look"] = d["look"]
    return dict(hyper.clean_script(new), look=new.get("look") or "")
