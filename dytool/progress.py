"""Theo dõi tiến trình của việc đang chạy để hiện trên giao diện + nút Dừng.
Worker gọi begin(); các hàm edit/lồng tiếng/đăng gọi step()/detail() — không cần truyền tham số qua lại.

Dừng (`cancel()`, nút Dừng ở thẻ Chạy tự động / trang Hôm nay): đặt cờ, step() / detail() / check() kế tiếp của luồng
đang làm ném `Cancelled`. Việc nặng (tải / edit / quét) còn tắt luôn chương trình con đang chạy cho việc đó (ffmpeg,
Demucs…) để không phải chờ hết bước. Lúc đăng: chỉ dừng được TRƯỚC khi bấm nút đăng / lên lịch cuối cùng
(`no_return()`); sau đó việc đăng phải chạy xong — dừng giữa chừng thì không biết bài đã lên chưa."""

import subprocess
import threading
import time
import weakref

_lock = threading.Lock()
STATE: dict = {"task": None, "last": None}
_cancel = threading.Event()
_ctl = {"owner": None, "no_return": False}
_tl = threading.local()                      # luồng phụ có chỗ báo tiến độ riêng (divert)
_procs: "weakref.WeakSet[subprocess.Popen]" = weakref.WeakSet()
KILLABLE = ("edit", "download", "scan")     # đăng: KHÔNG tắt tiến trình con (Playwright / trình duyệt giữa lúc bấm đăng)


class Cancelled(Exception):
    """Người dùng bấm Dừng."""

    def __init__(self, msg: str = "Bạn đã bấm Dừng"):
        super().__init__(msg)


def begin(kind: str, title: str, page: str = "", video: str = "", caption: str = "") -> None:
    with _lock:
        _cancel.clear()
        _ctl.update(owner=threading.get_ident(), no_return=False)
        STATE["task"] = {"kind": kind, "title": title, "page": page, "video": video, "caption": caption,
                         "started": time.time(), "steps": [], "detail": "", "stopping": False}


def plan(stages: list) -> None:
    """Khai báo trước các giai đoạn của việc (người dùng 2026-12-06: hộp Chạy tự động hiện ĐỦ các bước ngay từ đầu,
    không hiện dần). stages = [(tên, (từ khoá, …)), …] theo đúng thứ tự làm; step() có tên chứa 1 từ khoá (chữ
    thường) = đang ở giai đoạn đó. Không khớp giai đoạn nào thì bước đó thuộc giai đoạn đang chạy. Giai đoạn bị nhảy
    qua (không có bước nào) = "bỏ qua"."""
    with _lock:
        t = STATE["task"]
        if t:
            t["plan"] = [{"name": n, "keys": tuple(k.lower() for k in keys)} for n, keys in stages]
            t["at"] = -1


def _stage_of(t: dict, name: str) -> int:
    pl, at, low = t.get("plan") or [], t.get("at", -1), name.lower()
    for i in range(max(at, 0), len(pl)):          # ưu tiên giai đoạn hiện tại trở đi (không lùi lại)
        if any(k in low for k in pl[i]["keys"]):
            return i
    return max(at, 0) if pl else -1


def divert(sink) -> None:
    """Luồng gọi hàm này (API giọng nói) dùng chung dub / gpu với worker: step() / detail() của nó đi vào sink(chữ), không đè lên bảng
    tiến trình của việc worker đang làm."""
    _tl.sink = sink


def check() -> None:
    """Ném Cancelled nếu người dùng đã bấm Dừng (gọi trong vòng lặp dài). Chỉ tác dụng trên luồng đang làm việc."""
    if _cancel.is_set() and threading.get_ident() == _ctl["owner"] and not _ctl["no_return"]:
        raise Cancelled()


def step(name: str, detail: str = "") -> None:
    """Bắt đầu 1 bước mới (bước trước tự đánh dấu xong)."""
    if sink := getattr(_tl, "sink", None):
        return sink(name)
    check()
    with _lock:
        t = STATE["task"]
        if not t:
            return
        now = time.time()
        for s in t["steps"]:
            if s["end"] is None:
                s["end"] = now
        st = _stage_of(t, name)
        if st >= 0:
            t["at"] = max(t.get("at", -1), st)
        t["steps"].append({"name": name, "start": now, "end": None, "stage": t.get("at", -1)})
        t["detail"] = detail


def detail(text: str) -> None:
    if sink := getattr(_tl, "sink", None):
        return sink(text)
    check()
    with _lock:
        if STATE["task"]:
            STATE["task"]["detail"] = text


def no_return() -> None:
    """Sắp bấm nút đăng / lên lịch cuối cùng: từ đây không dừng nữa (dừng thì không biết bài đã lên chưa)."""
    with _lock:                # kiểm tra + đặt cờ trong cùng khoá: cancel() không chen vào giữa được
        check()                # bấm Dừng ngay trước đó thì vẫn kịp dừng
        _ctl["no_return"] = True


def end() -> None:
    with _lock:
        t = STATE["task"]
        if t:       # việc vừa xong -> thanh Chạy tự động báo "Xong / Lỗi" (app.run_last đọc kết quả theo trạng thái video)
            STATE["last"] = {"kind": t["kind"], "title": t["title"], "page": t["page"], "video": t["video"],
                             "stopped": bool(t["stopping"] or _cancel.is_set()), "at": time.time(),
                             "id": int(time.time() * 1000)}
        STATE["task"] = None
        _ctl.update(owner=None, no_return=False)
        _cancel.clear()


def last() -> dict | None:
    """Việc vừa kết thúc gần nhất (begin -> end), None nếu chưa có / đã bỏ qua (dismiss)."""
    with _lock:
        x = STATE.get("last")
        return dict(x) if x else None


def dismiss(lid: int) -> None:
    """Người dùng bấm × trên dòng báo lỗi của thanh Chạy tự động."""
    with _lock:
        if STATE.get("last") and STATE["last"]["id"] == lid:
            STATE["last"] = None


def cancelled() -> bool:
    return _cancel.is_set()


def cancel(caption: str | None = None) -> str:
    """Nút Dừng. Trả về 'none' (không có việc), 'late' (đã bấm đăng — để chạy xong), 'ok'. caption = chỉ dừng nếu đúng là việc có nhãn đó
    (API giọng nói huỷ việc của nó, không được đụng video khác vừa chen vào)."""
    with _lock:
        t = STATE["task"]
        if not t or caption is not None and t["caption"] != caption:
            return "none"
        if _ctl["no_return"]:
            return "late"
        _cancel.set()
        t["stopping"] = True
        kill = t["kind"] in KILLABLE
        procs = [p for p in list(_procs) if p.poll() is None] if kill else []
    for p in procs:            # cả cây tiến trình (Demucs / ffmpeg có thể sinh tiến trình con)
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=10)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    return "ok"


def snapshot() -> dict | None:
    with _lock:
        t = STATE["task"]
        if not t:
            return None
        now = time.time()
        steps = [{**s, "secs": (s["end"] or now) - s["start"], "running": s["end"] is None} for s in t["steps"]]
        stages = []
        at = t.get("at", -1)
        for i, g in enumerate(t.get("plan") or []):
            mine = [s for s in steps if s.get("stage") == i]
            state = "run" if i == at else ("todo" if i > at else ("done" if mine else "skip"))
            stages.append({"name": g["name"], "state": state, "secs": sum(s["secs"] for s in mine),
                           "cur": mine[-1]["name"] if (state == "run" and mine) else ""})
        return {**t, "elapsed": now - t["started"], "no_return": _ctl["no_return"], "steps": steps,
                "stages": stages, "stage_at": at}


def _track_children() -> None:
    """Ghi lại tiến trình con do luồng đang làm việc mở (để nút Dừng tắt được ffmpeg / Demucs đang chạy)."""
    if getattr(subprocess.Popen, "_dytool_tracked", False):
        return
    orig = subprocess.Popen.__init__

    def __init__(self, *args, **kwargs):
        orig(self, *args, **kwargs)
        if _ctl["owner"] is not None and threading.get_ident() == _ctl["owner"]:
            _procs.add(self)

    subprocess.Popen.__init__ = __init__
    subprocess.Popen._dytool_tracked = True


_track_children()
