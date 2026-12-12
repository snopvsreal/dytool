"""Dịch mô tả (caption) video Douyin sang tiếng Việt NGAY SAU KHI QUÉT — trước khi tải / edit (người dùng 2026-11-30:
"dịch caption trước khi edit video hay tải về"): danh sách video hiện tiếng Việt để biết video nói gì, và bước edit
dùng lại bản dịch này cho caption đăng (`{desc_vi}` trong mẫu caption) thay vì dịch lại — người dùng sửa bản dịch
trong hộp xem video thì edit dùng đúng bản đã sửa.

Luồng nền riêng (KHÔNG giữ khoá `_busy` của worker — dịch không dùng GPU): mỗi lượt lấy ≤ BATCH video chưa dịch
(`desc_vi IS NULL`, trạng thái chưa edit), dịch 1 lần cả lô bằng `subtitles.translate` (AI theo Tài khoản › AI nếu
translator = claude, không thì Google), lỗi -> dịch máy Google cổng gtx từng câu. Mô tả trống / chỉ có hashtag kéo lượt xem ->
desc_vi = "" (đánh dấu đã xử lý). Lỗi cả 2 cách -> để NULL, thử lại sau RETRY_S."""
from __future__ import annotations

import threading
import time

BATCH = 20
RETRY_S = 600
TODO_STATUSES = ("new", "downloaded", "failed")     # video chưa edit (đã edit thì đã có caption tiếng Việt)

_lock = threading.Lock()
_thread: threading.Thread | None = None
_wake = threading.Event()
_failed_at = 0.0


def clean(desc: str) -> str:
    from .subtitles import desc_text     # bỏ hashtag; mô tả chỉ toàn hashtag -> hashtag tiêu đề
    return desc_text(desc)


def translate_many(descs: list[str], sub_cfg: dict) -> list[str]:
    """Dịch 1 lô mô tả (đã bỏ hashtag). Trả cùng số phần tử; lỗi -> ném lỗi."""
    from . import subtitles
    texts = [clean(d) for d in descs]
    idx = [i for i, t in enumerate(texts) if t]
    out = [""] * len(texts)
    if not idx:
        return out
    try:
        res = subtitles.translate([texts[i] for i in idx], sub_cfg)
        if len(res) != len(idx) or not all((r or "").strip() for r in res):
            raise ValueError("bản dịch thiếu câu")
    except Exception:
        from .keywords import _google       # dự phòng: Google cổng gtx (deep-translator hay bị chặn)
        res = [_google(texts[i], "zh-CN", "vi") for i in idx]
    for i, r in zip(idx, res):
        out[i] = " ".join((r or "").split())[:2000]
    return out


def translate_one(store, page_id: int, vid: str, sub_cfg: dict) -> str:
    """Dịch lại 1 video ngay (nút "Dịch lại" ở hộp xem). Lỗi -> ném lỗi."""
    row = store.one("SELECT desc FROM videos WHERE id=? AND page_id=?", (vid, page_id))
    if not row:
        raise ValueError("Không còn video này")
    vi = translate_many([row["desc"] or ""], sub_cfg)[0]
    store.set_video(vid, page_id, desc_vi=vi)
    return vi


def _pending(store):
    marks = ",".join("?" * len(TODO_STATUSES))
    return store.q(f"SELECT id, page_id, desc FROM videos WHERE desc_vi IS NULL AND status IN ({marks}) "
                   f"ORDER BY found_at DESC LIMIT ?", (*TODO_STATUSES, BATCH))


def _redo_tag_only(store) -> None:
    """Video có mô tả chỉ toàn hashtag bị bản cũ ghi desc_vi = "" (caption trống) -> dịch lại theo desc_text."""
    marks = ",".join("?" * len(TODO_STATUSES))
    rows = store.q(f"SELECT id, page_id, desc FROM videos WHERE desc_vi = '' AND desc LIKE '%#%' "
                   f"AND status IN ({marks})", TODO_STATUSES)
    for r in rows:
        if clean(r["desc"]):
            store.x("UPDATE videos SET desc_vi=NULL WHERE id=? AND page_id=? AND desc_vi=''", (r["id"], r["page_id"]))


def _loop(store, get_cfg) -> None:
    global _failed_at
    try:
        _redo_tag_only(store)
    except Exception as e:      # noqa: BLE001
        print("Không xét lại được mô tả chỉ có hashtag:", e, flush=True)
    while True:
        rows = _pending(store) if time.time() - _failed_at > RETRY_S else []
        if not rows:
            _wake.wait(RETRY_S)
            _wake.clear()
            continue
        try:
            vis = translate_many([r["desc"] or "" for r in rows], get_cfg())
        except Exception as e:      # noqa: BLE001 — mạng / AI lỗi: thử lại sau, không làm hỏng gì
            _failed_at = time.time()
            print("Dịch mô tả video lỗi, thử lại sau:", e, flush=True)
            continue
        for r, vi in zip(rows, vis):
            # chỉ ghi khi chưa có (người dùng vừa sửa tay trong hộp xem thì giữ bản của họ)
            store.x("UPDATE videos SET desc_vi=? WHERE id=? AND page_id=? AND desc_vi IS NULL", (vi, r["id"], r["page_id"]))


def kick(store, get_cfg) -> None:
    """Bật luồng nền (1 lần / tiến trình) và đánh thức nó — gọi sau mỗi lượt quét và lúc mở app."""
    global _thread
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, args=(store, get_cfg), daemon=True, name="desc-vi")
            _thread.start()
    _wake.set()
