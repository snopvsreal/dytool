"""Create -> Chờ duyệt của 1 kênh reup (đợt 4, người dùng 2026-12-15 "Làm đợt 4"; bàn với Codex).

Chỉ đưa vào Chờ duyệt, KHÔNG đăng: dòng mới luôn ở "review" (kể cả kênh bật Tự đăng không duyệt), người dùng duyệt như video reup.
- Khoá gửi = "<mã Create>:<cỡ>-<giờ sửa file MP4>" ghi trên dòng kênh (videos.meta.made): cùng bản + cùng kênh chỉ 1 dòng, kể cả
  2 lần bấm cùng lúc / thử lại (kiểm + ghi dưới 1 khoá). Dựng / xuất lại = file khác = gửi được dòng mới.
- File chép (không liên kết cứng) sang data/edited/p<kênh>_<mã>.mp4 + cover trước, rồi mới ghi dòng (không có dòng thiếu file).
- Caption = caption của Create (đã có hashtag bộ nhận diện), cover = ảnh cover của Create (cover.use_image). Không viết lại.
- Mã dòng = mili giây (13 số, như video tự dựng trong dytool Edit), không trùng mã đã có.
- Lịch sử gửi ghi ở meta Create ("sent"): dòng bị xoá khỏi kênh vẫn biết là "Đã xoá".
"""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

SOURCE = "made"
_lock = threading.Lock()
STATUS = {"review": "Chờ duyệt", "approved": "Đã duyệt", "publish_now": "Đã duyệt", "schedule_pending": "Đã duyệt",
          "uploading": "Đang đăng", "scheduled": "Đã lên lịch", "uploaded": "Đã đăng", "rejected": "Đã bỏ", "failed": "Lỗi"}


class SendError(RuntimeError):
    pass


def key_of(vid: str, f: Path) -> str:
    """Khoá = mã Create + băm NỘI DUNG file (cỡ + giờ sửa có thể trùng giữa 2 bản khác nhau)."""
    import hashlib
    h = hashlib.sha1()
    with open(f, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return f"{vid}:{h.hexdigest()[:16]}"


def find(store, pid: int, key: str):
    return store.one(f"SELECT id, status FROM videos WHERE page_id=? AND source='{SOURCE}' AND json_extract(meta, '$.made')=?", (pid, key))


def send(studio, store, data: Path, vid: str, pid: int, src: Path | None = None) -> dict:
    """-> {"state": "sent" | "exists" | "back", "id", "page", "msg"}. src = MP4 cụ thể (bản vừa xuất), None = bản đang dùng."""
    from .. import cover
    m = studio.meta(vid)
    if not m or m.get("format") == "batch":
        raise SendError("Không thấy video này ở Create")
    page = store.one("SELECT * FROM pages WHERE id=?", (int(pid),))
    if not page:
        raise SendError("Không còn kênh này")
    f = src or studio.mp4(vid, m)
    if not f or not f.is_file():
        raise SendError("Video chưa có file MP4")
    cv = f.parent / "cover.jpg" if (f.parent / "cover.jpg").is_file() else studio.dir(vid) / "cover.jpg"     # cover CÙNG bản với MP4
    name = (m.get("name") or "Video Create")[:100]
    with _lock:
        new = str(int(time.time() * 1000))
        while store.one("SELECT 1 FROM videos WHERE id=? AND page_id=?", (new, pid)):
            new = str(int(new) + 1)
        dst = data / "edited" / f"p{pid}_{new}.mp4"
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".part")
        shutil.copyfile(f, tmp)                               # chốt bản: khoá tính trên CHÍNH file đã chép
        try:
            key = key_of(vid, tmp)
            old = find(store, pid, key)
            if old and old["status"] == "rejected" and store.set_video_if(old["id"], pid, ("rejected",), status="review", error=None):
                tmp.unlink(missing_ok=True)                   # đã Bỏ ở kênh: gửi lại = về Chờ duyệt
                store.log(f"[{page['name']}] {old['id']}: gửi lại từ Create -> Chờ duyệt", page_id=pid)
                _remember(studio, vid, pid, old["id"], key)
                return {"state": "back", "id": old["id"], "page": page["name"], "msg": f"Đã đưa lại vào Chờ duyệt kênh {page['name']}"}
            old = find(store, pid, key)                       # đọc lại: dòng vừa bị xoá / đổi trạng thái
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        if old:
            tmp.unlink(missing_ok=True)
            _remember(studio, vid, pid, old["id"], key)         # app tắt giữa lúc gửi lần trước: lịch sử vẫn đủ
            return {"state": "exists", "id": old["id"], "page": page["name"],
                    "msg": f"Bản này đã ở kênh {page['name']} ({STATUS.get(old['status'], old['status'])})"}
        try:
            tmp.replace(dst)
            if cv.is_file():
                cover.use_image(data, pid, new, cv, name)
            dur = float(m.get("duration") or 0)
            store.add_made(pid, {"id": new, "desc": name, "desc_vi": name, "caption": m.get("caption") or name, "duration": dur,
                                 "meta": {"made": key, "made_vid": vid, "made_name": name}})
        except Exception:
            tmp.unlink(missing_ok=True)
            dst.unlink(missing_ok=True)
            cover.remove(data, pid, new)
            raise
        store.log(f"[{page['name']}] {new}: video từ Create ({name}) -> Chờ duyệt", page_id=pid)
        _remember(studio, vid, pid, new, key)
    return {"state": "sent", "id": new, "page": page["name"], "msg": f"Đã vào Chờ duyệt kênh {page['name']}"}


def _remember(studio, vid: str, pid: int, row: str, key: str) -> None:
    with studio._gate:                                       # _gate (RLock); _write tự lấy _lock bên trong
        m = studio.meta(vid) or {}
        sent = [x for x in m.get("sent") or [] if not (x.get("pid") == pid and x.get("id") == row)]
        sent.append({"pid": pid, "id": row, "key": key, "at": time.time()})
        studio._write(vid, sent=sent[-30:])


def history(studio, store, vid: str, m: dict | None = None) -> list[dict]:
    """[{pid, page, id, status, label, at, cur}] mới nhất trước; cur = bản đang có ở Create (gửi rồi thì khỏi gửi lại)."""
    m = m or studio.meta(vid) or {}
    f = studio.mp4(vid, m) if m.get("format") != "batch" else None
    now = key_of(vid, f) if f and f.is_file() else ""
    out = []
    for x in reversed(m.get("sent") or []):
        r = store.one("SELECT v.status, p.name FROM videos v JOIN pages p ON p.id = v.page_id WHERE v.id=? AND v.page_id=?", (x["id"], x["pid"]))
        p = r["name"] if r else ((store.one("SELECT name FROM pages WHERE id=?", (x["pid"],)) or {"name": "Kênh đã xoá"})["name"])
        st = r["status"] if r else "deleted"
        out.append({"pid": x["pid"], "page": p, "id": x["id"], "status": st, "label": STATUS.get(st, "Đã xoá khỏi kênh" if not r else st),
                    "at": x.get("at"), "cur": x.get("key") == now and bool(r) and st != "rejected"})
    return out


def channels(store) -> list[dict]:
    return [dict(r) for r in store.q("SELECT id, name, platform, enabled FROM pages ORDER BY enabled DESC, name")]
