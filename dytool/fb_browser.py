"""Đăng Reels lên Facebook Page bằng trình duyệt (Playwright), không cần Graph API token.
Trình duyệt = hồ sơ trình duyệt nhúng (nhân no1tdBrowser) gắn với tài khoản (browsers.py); phiên đăng nhập nằm trong hồ sơ đó.
Đăng qua Meta Business Suite (business.facebook.com) — giao diện ổn định nhất cho Page."""

import time
from pathlib import Path

from . import browsers

STATE = "fb_state.json"   # bản sao cookie phiên sau khi đăng nhập (nhạy cảm, nằm trong data/ đã .gitignore)
LOGIN_STATE = "login_state.json"   # bước đăng nhập hiện tại cho thanh tiến trình trên giao diện (loginstate.py)


class FBError(RuntimeError):
    pass


def _noop(pct: int, text: str) -> None:
    pass


def _context(pw, data_dir: Path, headless: bool):
    from . import browsers
    # hồ sơ Facebook phải báo tiếng Việt (mẫu dấu vân tay ngẫu nhiên có thể là pl-PL / en-US) — bộ dò nút viết theo
    # chữ tiếng Việt (+ tiếng Anh dự phòng, xem _btn)
    browsers.ensure_vietnamese(data_dir)
    return browsers.attach(pw, data_dir, headless)


def _save_state(ctx, data_dir: Path) -> None:
    import os
    path = data_dir / STATE
    ctx.storage_state(path=str(path))
    try:
        os.chmod(path, 0o600)       # Windows bỏ qua quyền kiểu Unix
    except OSError:
        pass


def logged_in(ctx) -> bool:
    return any(c["name"] == "c_user" for c in ctx.cookies("https://www.facebook.com"))


def login(data_dir: Path, timeout_min: int = 10) -> None:
    """Mở Chromium để BẠN tự đăng nhập Facebook (kể cả 2FA). Tự đóng khi đăng nhập xong."""
    from playwright.sync_api import sync_playwright
    from . import loginstate as ls
    st = data_dir / LOGIN_STATE
    steps = ls.FB_STEPS

    def fail(msg: str):
        ls.fail(st, msg)
        raise FBError(msg)

    ls.write(st, steps, "Mở trình duyệt")
    with sync_playwright() as pw:
        from . import browsers
        try:
            ctx = _context(pw, data_dir, headless=False)
        except browsers.BrowserError as e:     # chưa có hồ sơ / nhân trình duyệt chưa tải xong
            fail(str(e))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        ls.write(st, steps, "Tải facebook.com", wait_sec=90)
        try:   # mạng chậm: không chờ "load", hết giờ vẫn giữ cửa sổ cho người dùng đăng nhập
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=90_000)
        except Exception as e:
            if not ctx.pages:
                fail("Bạn đã đóng cửa sổ đăng nhập")
            print(f"Trang facebook.com tải chậm ({type(e).__name__}) — cứ đăng nhập trong cửa sổ đang mở")
        print("Hãy đăng nhập Facebook trong cửa sổ vừa mở (tool không đọc mật khẩu)...", flush=True)
        ls.write(st, steps, "Chờ bạn đăng nhập", wait_sec=timeout_min * 60)
        deadline = time.time() + timeout_min * 60
        while time.time() < deadline:
            try:
                if not ctx.pages:
                    raise RuntimeError("không còn tab nào")
                if logged_in(ctx):
                    break
            except Exception:   # TargetClosedError: cửa sổ bị đóng (bởi người dùng hoặc Chromium tự tắt)
                fail("Cửa sổ đăng nhập đã bị đóng trước khi đăng nhập xong — bấm Đăng nhập Facebook để thử lại")
            time.sleep(2)
        if not logged_in(ctx):
            ctx.close()
            fail(f"Hết {timeout_min} phút chờ mà chưa đăng nhập Facebook — bấm Đăng nhập Facebook để thử lại")
        ls.write(st, steps, "Lưu phiên")
        time.sleep(3)
        _save_state(ctx, data_dir)
        ctx.close()
    print("Đã lưu phiên đăng nhập.")


def probe(data_dir: Path, url: str, out: Path) -> None:
    """Mở 1 trang bằng phiên đã lưu, chụp màn hình + lưu HTML để dò giao diện (dùng khi phát triển)."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        ctx = _context(pw, data_dir, headless=True)
        if not logged_in(ctx):
            raise FBError("Chưa đăng nhập. Chạy `uv run dytool fb-login` trước.")
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        out.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(out / "probe.png"), full_page=False)
        (out / "probe.html").write_text(page.content(), encoding="utf-8")
        print(page.url)
        ctx.close()


COMPOSER = "https://business.facebook.com/latest/reels_composer/?asset_id={asset_id}&locale=vi_VN"
SAFE_TEXT = "an toàn để đăng"            # "Video của bạn an toàn để đăng! Không phát hiện vấn đề nào về bản quyền."
SAFE_TEXTS = (SAFE_TEXT, "safe to post", "no copyright issues", "không phát hiện vấn đề")
COPYRIGHT_WARN = ("bản quyền", "copyright")

# Chữ trên nút của Business Suite — tiếng Việt + tiếng Anh dự phòng (người dùng 2026-11-30: đăng lỗi "Timeout 60000ms"
# = chờ 1 nút KHÔNG BAO GIỜ hiện vì giao diện khác ngôn ngữ / Facebook đổi bước -> dò cả 2 thứ tiếng)
L_ADD_VIDEO = ("Thêm video", "Add video", "Upload video", "Tải video lên")
L_NEXT = ("Tiếp", "Next")
L_SHARE_NOW = ("Chia sẻ ngay", "Share now", "Publish now", "Đăng ngay")
L_SCHEDULE = ("Lên lịch", "Schedule")
L_SHARE = ("Chia sẻ", "Share", "Publish", "Đăng")
L_DONE = ("Xong", "Done")
L_DETAILS = ("Chi tiết về thước phim", "Reel details")
DONE_PHRASES = ("đang xử lý thước phim", "đã được chia sẻ", "đã lên lịch", "your reel is processing",
                "processing your reel", "reel is being processed", "has been shared", "was shared", "scheduled your",
                "has been scheduled", "was scheduled")


def _url_asset(url: str) -> str:
    """Giá trị asset_id trên địa chỉ Business Suite (so khớp đúng cả số, không tìm chuỗi con: asset_id=12 nằm trong
    asset_id=123)."""
    from urllib.parse import parse_qs, urlsplit
    try:
        return (parse_qs(urlsplit(url).query).get("asset_id") or [""])[0]
    except ValueError:
        return ""


def _names(labels):
    import re
    return re.compile("^(" + "|".join(re.escape(x) for x in labels) + ")$", re.I)


def _btn(page, labels):
    """Nút có chữ đúng 1 trong các nhãn (không phân biệt hoa thường)."""
    return page.get_by_role("button", name=_names(labels))


def _click_away(page) -> None:
    """Đóng gợi ý #hashtag sau khi gõ mô tả bằng cách bấm vào tiêu đề "Chi tiết về thước phim". Không bao giờ ném lỗi:
    tiêu đề bị lớp khác che / nằm ngoài màn hình (máy khác, cửa sổ hẹp) thì click thường chờ mãi -> chỉ chờ 3 s, rồi
    bấm bằng JS, rồi bỏ focus ô soạn thảo. KHÔNG bấm Escape (có thể hỏi huỷ bài)."""
    try:
        det = page.get_by_text(_names(L_DETAILS)).first
        if det.count():
            try:
                det.click(timeout=3000)
                return
            except Exception:       # noqa: BLE001
                pass
            try:
                det.dispatch_event("mousedown", timeout=2000)
                det.dispatch_event("mouseup", timeout=2000)
                det.dispatch_event("click", timeout=2000)
            except Exception:       # noqa: BLE001
                pass
        page.evaluate("() => { const a = document.activeElement; if (a && a.blur) a.blur(); }")
    except Exception as e:      # noqa: BLE001
        print(f"Không đóng được gợi ý hashtag (bỏ qua): {e}", flush=True)


# ô mô tả của trình đăng thước phim: ưu tiên ô có nhãn / chữ gợi ý về mô tả, không thì ô soạn thảo đầu tiên đang hiện
_CAPTION_HINT = ("mô tả", "description", "describe", "caption", "viết gì", "write something", "chú thích")


def _norm_text(t: str) -> str:
    """Chỉ giữ chữ + số, chữ thường — so mô tả đã điền (Facebook đổi hashtag thành link, gộp khoảng trắng, emoji…)."""
    return "".join(ch for ch in (t or "").lower() if ch.isalnum())


def _caption_box(page):
    boxes = page.locator('[contenteditable="true"][role="textbox"], [contenteditable="true"][aria-multiline="true"], '
                         'textarea')
    best = None
    for i in range(min(boxes.count(), 12)):
        b = boxes.nth(i)
        try:
            if not b.is_visible():
                continue
            label = " ".join(filter(None, [b.get_attribute("aria-label"), b.get_attribute("aria-placeholder"),
                                           b.get_attribute("placeholder"), b.get_attribute("data-placeholder")])).lower()
        except Exception:       # noqa: BLE001
            continue
        if any(h in label for h in _CAPTION_HINT):
            return b
        best = best or b
    return best


def _fill_caption(page, caption: str, log_dir: Path, stamp: str) -> None:
    """Điền mô tả (người dùng 2026-11-30: "kẹt ở bước điền phụ đề"). Trước: bấm ô soạn thảo ĐẦU TIÊN rồi gõ —
    ô đầu có thể không phải ô mô tả, hoặc bị gợi ý / thông báo che làm lần bấm chờ tới hết giờ; so chữ quá chặt.
    Giờ: tìm đúng ô mô tả, bấm (bị che thì đặt con trỏ bằng JS — KHÔNG bấm Escape: có thể hỏi huỷ bài), gõ; kiểm tra bằng chữ đã chuẩn
    hoá; chưa thấy thì thử lại kiểu khác (fill). Vẫn không được -> báo kẹt kèm ảnh."""
    want = _norm_text(caption.strip().splitlines()[0])[:15] or _norm_text(caption)[:15]
    for attempt in range(3):
        box = None
        for _ in range(20):                         # ô mô tả hiện sau khi chọn video — chờ tối đa ~20 s
            box = _caption_box(page)
            if box:
                break
            page.wait_for_timeout(1000)
        if not box:
            raise _stuck(page, log_dir, stamp, "Điền mô tả", "không thấy ô mô tả")
        try:
            box.scroll_into_view_if_needed(timeout=10_000)
            box.click(timeout=15_000)
        except Exception:       # noqa: BLE001 — bị lớp khác che: đặt con trỏ thẳng vào ô
            box.evaluate("el => { el.focus(); const r = document.createRange(); r.selectNodeContents(el); "
                         "r.collapse(false); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }")
        if attempt == 0:
            page.keyboard.insert_text(caption)
        else:                                       # lần sau: xoá rồi điền lại bằng cách khác
            page.keyboard.press("ControlOrMeta+A")
            page.keyboard.press("Delete")
            try:
                box.fill(caption, timeout=15_000)
            except Exception:       # noqa: BLE001
                page.keyboard.insert_text(caption)
        page.wait_for_timeout(1000)
        try:
            got = _norm_text(box.inner_text(timeout=5_000) if box.evaluate("el => el.tagName") != "TEXTAREA"
                             else box.input_value(timeout=5_000))
        except Exception:       # noqa: BLE001
            got = ""
        if not want or want in got:
            return
    raise _stuck(page, log_dir, stamp, "Điền mô tả", "đã gõ nhưng ô mô tả không có chữ (Facebook chặn gõ / sai ô)")


# ---------- ảnh cover (ảnh thu nhỏ) của thước phim — người dùng 2026-12-02 "up video có cover trên facebook" ----------
# CHƯA thử trên Facebook thật (máy chưa có Page): dò theo nhãn Việt + Anh, đặt file thẳng vào ô chọn ẢNH (bỏ ô nhận
# video — ô "Thêm video" cũng là input[type=file]), xác nhận bằng ảnh blob / data mới hiện trên trang.
L_COVER = ("Ảnh thu nhỏ", "Ảnh bìa", "Chỉnh sửa ảnh thu nhỏ", "Chỉnh sửa ảnh bìa", "Thumbnail", "Edit thumbnail",
           "Cover", "Cover image", "Edit cover", "Chọn ảnh thu nhỏ", "Choose thumbnail")
L_COVER_SAVE = ("Lưu", "Save", "Xong", "Done", "Áp dụng", "Apply", "Xác nhận", "Confirm")

_IMG_INPUT_JS = """() => {
  document.querySelectorAll('[data-dy-img]').forEach(e => e.removeAttribute('data-dy-img'));
  const ins = [...document.querySelectorAll('input[type=file]')].filter(i => {
    const a = (i.accept || '').toLowerCase();
    return a && !a.includes('video') && (a.includes('image') || /\\.(jpe?g|png)/.test(a)); });
  if (ins.length) ins[ins.length - 1].setAttribute('data-dy-img', '1');
  return ins.length;
}"""
_BLOB_IMGS_JS = """() => [...document.querySelectorAll('img')].filter(i => {
  const r = i.getBoundingClientRect();
  return r.width > 30 && r.height > 30 && /^(blob:|data:image)/.test(i.currentSrc || i.src || ''); }).length"""


def _img_input(page):
    try:
        return page.locator("[data-dy-img]").first if page.evaluate(_IMG_INPUT_JS) else None
    except Exception:       # noqa: BLE001
        return None


def _visible_first(loc):
    try:
        n = min(loc.count(), 8)
    except Exception:       # noqa: BLE001
        return None
    for i in range(n):
        el = loc.nth(i)
        try:
            if el.is_visible() and el.is_enabled():
                return el
        except Exception:       # noqa: BLE001
            continue
    return None


L_COVER_CLOSE = ("Huỷ", "Hủy", "Cancel", "Đóng", "Close")
_DIALOGS_JS = """() => [...document.querySelectorAll('[role=dialog]')].filter(d => {
  const r = d.getBoundingClientRect(); return r.width > 0 && r.height > 0; }).length"""


def _top_dialog(page):
    """Hộp thoại đang hiện TRÊN CÙNG (mở sau cùng) — chỉ tìm nút Lưu / Huỷ trong đó, không tìm cả trang."""
    loc = page.locator("[role=dialog]")
    try:
        n = loc.count()
    except Exception:       # noqa: BLE001
        return None
    for i in range(n - 1, -1, -1):
        d = loc.nth(i)
        try:
            if d.is_visible():
                return d
        except Exception:       # noqa: BLE001
            continue
    return None


def _close_new_dialog(page, base: int) -> None:
    """Đặt cover lỗi giữa chừng: hộp cover mở thêm (so với `base`) còn che trang -> đóng bằng nút Huỷ / Đóng CỦA HỘP
    ĐÓ (không Escape: có thể hỏi bỏ cả bài). Không có hộp mới thì thôi."""
    for _ in range(2):
        try:
            if page.evaluate(_DIALOGS_JS) <= base:
                return
        except Exception:       # noqa: BLE001
            return
        d = _top_dialog(page)
        btn = _visible_first(d.get_by_role("button", name=_names(L_COVER_CLOSE))) if d is not None else None
        if btn is None:
            return
        try:
            btn.click(timeout=5000)
            page.wait_for_timeout(1000)
        except Exception:       # noqa: BLE001
            return


L_THUMB_HEAD = ("Hình thu nhỏ", "Thumbnail")
L_THUMB_UPLOAD = ("Tải hình ảnh lên", "Tải ảnh lên", "Upload image", "Upload")
L_THUMB_CHANGE = ("Thay đổi hình ảnh", "Change image")


def _set_reel_thumb(page, path: str, log_dir: Path, stamp: str) -> str | None:
    """Mục "Hình thu nhỏ" của trình đăng thước phim Business Suite (đo trên Facebook thật 2026-12-04): tab nút
    "Tải hình ảnh lên" -> trong mục hiện liên kết "Tải hình ảnh lên" -> hộp chọn file accept image/* -> xong thì liên
    kết đổi thành "Thay đổi hình ảnh", ảnh hiện viền chọn. Không có ô input sẵn trên trang (Facebook tạo lúc bấm).
    None = xong; "no_ui" = không có mục này; chuỗi khác = lỗi."""
    head = page.locator("xpath=//*[@role='heading' and (" + " or ".join(
        f"normalize-space(.)='{t}'" for t in L_THUMB_HEAD) + ")]").first
    try:
        if not head.count():
            return "no_ui"
        head.scroll_into_view_if_needed(timeout=5000)
    except Exception:       # noqa: BLE001
        return "no_ui"
    sec = head.locator("xpath=ancestor::*[6]")
    tab = sec.get_by_role("button", name=_names(L_THUMB_UPLOAD))
    # mục nạp chậm (các ảnh gợi ý tạo xong mới hiện nút) — chờ tối đa 40 s
    for _ in range(40):
        if _visible_first(tab) is not None:
            break
        page.wait_for_timeout(1000)
    btn = _visible_first(tab)
    if btn is None:
        return "mục Hình thu nhỏ không có nút Tải hình ảnh lên"
    try:
        btn.click(timeout=10_000)
        page.wait_for_timeout(1500)
    except Exception as e:      # noqa: BLE001
        return f"không bấm được Tải hình ảnh lên ({type(e).__name__})"
    link = _visible_first(sec.get_by_role("link", name=_names(L_THUMB_UPLOAD + L_THUMB_CHANGE)))
    if link is None:
        return "không thấy liên kết tải ảnh trong mục Hình thu nhỏ"
    try:
        with page.expect_file_chooser(timeout=15_000) as fc:
            link.click(timeout=10_000)
        chooser = fc.value
    except Exception as e:      # noqa: BLE001
        return f"bấm tải ảnh nhưng không mở hộp chọn file ({type(e).__name__})"
    acc = (chooser.element.get_attribute("accept") or "").lower()
    if "video" in acc or "image" not in acc:
        return f"ô chọn file không phải ô ảnh (accept={acc!r}) — không đưa file vào"
    try:
        browsers.set_files(page, chooser.element, path, timeout=60_000)
    except Exception as e:      # noqa: BLE001
        return f"không đưa được ảnh vào Facebook ({type(e).__name__})"
    for _ in range(20):
        page.wait_for_timeout(1000)
        if _visible_first(sec.get_by_role("link", name=_names(L_THUMB_CHANGE))) is not None:
            break
    else:
        try:
            page.screenshot(path=str(log_dir / f"{stamp}_cover.png"))
        except Exception:       # noqa: BLE001
            pass
        return "đã đưa ảnh nhưng Facebook không nhận (không thấy Thay đổi hình ảnh) — xem *_cover.png trong fb_logs"
    try:
        sec.screenshot(path=str(log_dir / f"{stamp}_cover.png"))
    except Exception:       # noqa: BLE001
        pass
    return None


def _set_cover_fb(page, cover: Path, log_dir: Path, stamp: str) -> str | None:
    """Đặt ảnh cover cho thước phim. None = xong; "no_ui" = bước này không có mục ảnh thu nhỏ (thử lại ở bước sau);
    chuỗi khác = lý do không đặt được (hộp cover đã mở thì được đóng lại để bước đăng tiếp tục được).
    An toàn: chỉ đưa file vào input[type=file] CHỈ nhận ảnh (không bao giờ ô nhận video, không bấm nút "Upload" chung
    chung rồi chọn file qua hộp chọn file — ô đó có thể là ô video); nút Lưu chỉ tìm trong hộp thoại trên cùng."""
    if not cover.is_file():
        return f"không thấy file cover {cover.name}"
    path = str(cover.resolve())
    # trình đăng thước phim hiện tại (kiểm tra thật 2026-12-04 trên Page Meow Meow): mục "Hình thu nhỏ" ngay bước đầu
    res = _set_reel_thumb(page, path, log_dir, stamp)
    if res != "no_ui":
        return res
    try:
        base = page.evaluate(_DIALOGS_JS)
        before = page.evaluate(_BLOB_IMGS_JS)
    except Exception as e:      # noqa: BLE001
        return f"không đọc được trang ({type(e).__name__})"
    inp = _img_input(page)
    if inp is None:
        opener = _visible_first(page.get_by_role("button", name=_names(L_COVER)))
        if opener is None:
            return "no_ui"
        try:
            opener.scroll_into_view_if_needed(timeout=5000)
            opener.click(timeout=10_000)
        except Exception as e:      # noqa: BLE001
            return f"không bấm được mục ảnh thu nhỏ ({type(e).__name__})"
        page.wait_for_timeout(1500)
        inp = _img_input(page)
        if inp is None:
            _close_new_dialog(page, base)
            return "mở được mục ảnh thu nhỏ nhưng không thấy ô chọn ảnh"
    try:
        browsers.set_files(page, inp, path, timeout=60_000)
    except Exception as e:      # noqa: BLE001
        _close_new_dialog(page, base)
        return f"không đưa được ảnh vào Facebook ({type(e).__name__})"
    page.wait_for_timeout(3000)
    # hộp cắt / xem trước ảnh (nếu có) mở THÊM so với lúc đầu: bấm Lưu / Xong trong hộp trên cùng đó. Không có hộp mới
    # thì không bấm gì (trình đăng cũng có thể là 1 hộp thoại — nút "Lưu" của nó không phải của ảnh)
    try:
        grew = page.evaluate(_DIALOGS_JS) > base
    except Exception:       # noqa: BLE001
        grew = False
    if grew:
        d = _top_dialog(page)
        btn = _visible_first(d.get_by_role("button", name=_names(L_COVER_SAVE))) if d is not None else None
        if btn is not None:
            try:
                btn.click(timeout=10_000)
                page.wait_for_timeout(2000)
            except Exception:       # noqa: BLE001
                pass
    try:
        page.screenshot(path=str(log_dir / f"{stamp}_cover.png"))
    except Exception:       # noqa: BLE001
        pass
    for _ in range(10):
        try:
            if page.evaluate(_BLOB_IMGS_JS) > before:
                return None
        except Exception:       # noqa: BLE001
            break
        page.wait_for_timeout(1000)
    _close_new_dialog(page, base)
    return "đã đưa ảnh lên nhưng không thấy ảnh thu nhỏ mới trên trang (xem ảnh *_cover.png trong data/fb_logs)"


def _ui_lang(page) -> str:
    try:
        return page.evaluate("() => document.documentElement.lang || navigator.language || ''") or "?"
    except Exception:       # noqa: BLE001
        return "?"


def _stuck(page, log_dir: Path, stamp: str, step: str, hint: str = ""):
    """Lỗi kẹt ở 1 bước: chụp ảnh, ghi tên bước + ngôn ngữ giao diện để biết vì sao (thay cho 'Timeout 60000ms')."""
    shot = log_dir / f"{stamp}_stuck.png"
    try:
        page.screenshot(path=str(shot))
    except Exception:       # noqa: BLE001
        pass
    return FBError(f"Kẹt ở bước '{step}' (giao diện: {_ui_lang(page)}, trang: {page.url[:90]}) — "
                   f"{hint or 'Facebook không hiện nút cần bấm'}; ảnh: {shot}")


FB_TZ_OK = ("Asia/Jakarta", "Asia/Ho_Chi_Minh", "Asia/Saigon", "Asia/Bangkok")   # cùng UTC+7 với giờ Việt Nam


_MONTHS = {1: ("jan",), 2: ("feb",), 3: ("mar",), 4: ("apr",), 5: ("may",), 6: ("jun",), 7: ("jul",),
           8: ("aug",), 9: ("sep",), 10: ("oct",), 11: ("nov",), 12: ("dec",)}


def _date_ok(shown: str, when, md: bool | None = None) -> bool:
    """Ô ngày hiện đúng ngày cần hẹn chưa — chấp nhận mọi kiểu Facebook hiện (người dùng 2026-11-30: "không điền được
    giờ lên lịch" — trước so đúng chữ "30 Tháng 11, 2026", đổi hồ sơ sang vi-VN thì Facebook hiện "30 thg 11, 2026" /
    "30/11/2026" -> báo lỗi dù đã điền đúng): có ngày + năm, và có tháng (số hoặc tên tháng tiếng Anh)."""
    import re
    t = (shown or "").lower()
    nums = [int(x) for x in re.findall(r"\d+", t)]
    if when.day not in nums or when.year not in nums:
        return False
    # chỉ toàn số ("05/11/2026"): phải đúng thứ tự placeholder đã gõ (md = mm/dd) — không thì 5/11 và 11/5 đều "đúng"
    if md is not None and len(nums) == 3 and not re.search(r"[a-zà-ỹ]", t):
        a, b = (nums[1], nums[0]) if md else (nums[0], nums[1])      # (ngày, tháng)
        yi = [i for i, n in enumerate(nums) if n == when.year]
        if yi and yi[-1] == 2:
            return (a, b) == (when.day, when.month)
    return when.month in [n for n in nums if n != when.year] or any(m in t for m in _MONTHS[when.month])


def _time_ok(shown: str, when) -> bool:
    """Dòng giờ hiện đúng giờ:phút chưa — 24 giờ ("19:30") hoặc 12 giờ ("7:30 CH" / "7:30 PM")."""
    import re
    t = re.sub(r"\s+", "", (shown or "").lower())
    h12 = when.hour % 12 or 12
    pm = when.hour >= 12
    ampm = re.search(r"am|pm|sa|ch", t)     # có chữ buổi = kiểu 12 giờ: "12:30 AM" KHÔNG phải 12:30 trưa
    for h, mm in re.findall(r"(\d{1,2}):?(\d{2})", t):
        if int(mm) != when.minute:
            continue
        if int(h) == when.hour and not ampm:
            return True
        if int(h) == h12 and (("ch" in t or "pm" in t) if pm else ("sa" in t or "am" in t)):
            return True
    return False


_GMT_RE = r"(?:GMT|UTC)\s*([+\-−])\s*(\d{1,2})(?::?(\d{2}))?(?!\d)"


def _gmt_offsets(page_or_text) -> set:
    """Các độ lệch giờ "GMT+07:00" / "UTC+7" / "GMT−5:30" trên trang -> {(giờ có dấu, phút)}."""
    import re
    try:
        text = page_or_text if isinstance(page_or_text, str) else page_or_text.inner_text("body")
    except Exception:       # noqa: BLE001
        return set()
    out = set()
    for sign, h, m in re.findall(_GMT_RE, text):
        out.add(((-1 if sign in "-−" else 1) * int(h), int(m or 0)))
    return out


def _set_schedule(page, when, log_dir: Path | None = None, stamp: str = "") -> None:
    """Chọn tab Lên lịch rồi điền ngày/giờ (giờ Việt Nam). Kiểm tra múi giờ của Page là UTC+7.
    Ô ngày gõ theo đúng thứ tự placeholder (dd/mm hay mm/dd); ô giờ 12 giờ (có ô SA/CH, AM/PM) thì gõ giờ 12 + buổi."""
    import re
    _btn(page, L_SCHEDULE).first.click()
    page.wait_for_timeout(1500)
    tz = page.get_by_text(re.compile(r"^[A-Z][a-z]+/[A-Za-z_]+$")).first.inner_text() \
        if page.get_by_text(re.compile(r"^[A-Z][a-z]+/[A-Za-z_]+$")).count() else ""
    if tz and tz not in FB_TZ_OK:
        raise FBError(f"Múi giờ lên lịch của Page là {tz}, khác giờ Việt Nam — dừng để tránh đăng sai giờ")
    if not tz:      # giao diện có thể ghi lệch giờ dạng "GMT+07:00" / "UTC+7" thay cho tên vùng
        offs = _gmt_offsets(page)
        if offs and offs != {(7, 0)}:
            bad = sorted(o for o in offs if o != (7, 0))[0]
            raise FBError(f"Múi giờ lên lịch của Page là GMT{bad[0]:+d}:{bad[1]:02d}, khác giờ Việt Nam (GMT+7) — dừng "
                          "để tránh đăng sai giờ")
        if not offs:
            print("Không đọc được múi giờ lên lịch của Page — vẫn đặt lịch theo giờ Việt Nam", flush=True)
    date = page.locator('input[placeholder*="yyyy" i], input[placeholder*="yy" i]').first
    if not date.count():
        date = page.locator('input[placeholder="dd/mm/yyyy"]').first
    ph = (date.get_attribute("placeholder") or "dd/mm/yyyy").lower()
    sep = "-" if "-" in ph else "." if "." in ph else "/"
    fmt = sep.join(("%m", "%d", "%Y") if ph.startswith("mm") else ("%d", "%m", "%Y"))
    date.click(); page.keyboard.press("ControlOrMeta+A"); page.keyboard.type(when.strftime(fmt)); page.keyboard.press("Enter")
    page.wait_for_timeout(600)
    hh = page.locator('input[aria-label="giờ"], input[aria-label="hours" i], input[aria-label="hour" i]').first
    mm = page.locator('input[aria-label="phút"], input[aria-label="minutes" i], input[aria-label="minute" i]').first
    ap = page.locator('input[aria-label*="SA/CH" i], input[aria-label*="AM/PM" i], input[aria-label*="meridiem" i], '
                      'input[aria-label*="buổi" i]').first
    twelve = ap.count() > 0
    hh.click(); page.keyboard.press("ControlOrMeta+A")
    page.keyboard.type(f"{(when.hour % 12 or 12):02d}" if twelve else when.strftime("%H"))
    mm.click(); page.keyboard.press("ControlOrMeta+A"); page.keyboard.type(when.strftime("%M"))
    if twelve:                  # ô buổi: gõ chữ đầu (S/C hoặc A/P tuỳ ngôn ngữ ô đó đang hiện)
        cur = (ap.input_value() or ap.get_attribute("aria-valuetext") or "").upper()
        key = ("C" if when.hour >= 12 else "S") if cur[:1] in ("S", "C") else ("P" if when.hour >= 12 else "A")
        ap.click(); page.keyboard.type(key)
    page.get_by_text(re.compile(r"Chọn ngày và giờ trong tương lai|future date and time", re.I)).first.click()
    page.wait_for_timeout(800)
    # kiểm tra lại bằng chữ hiển thị (ô giờ/phút là ô có định dạng, không đọc được value)
    shown_date = date.input_value()
    row = hh.locator("xpath=ancestor::div[4]").text_content() or ""
    try:                        # ô giờ thường (không phải ô có định dạng của Facebook) thì giá trị nằm trong value
        hv, mv = hh.input_value(), mm.input_value()
        if hv and mv:
            row += f" {hv}:{mv}"
    except Exception:       # noqa: BLE001
        pass
    if twelve:
        row += " " + (ap.input_value() or ap.get_attribute("aria-valuetext") or "")
    if not _date_ok(shown_date, when, ph.startswith("mm")) or not _time_ok(row, when):
        hint = (f"cần {when:%d/%m/%Y %H:%M}, ô ngày hiện '{shown_date}', ô giờ hiện '{re.sub(r'\s+', ' ', row).strip()[:40]}'")
        if log_dir is not None:
            raise _stuck(page, log_dir, stamp, "Điền giờ lên lịch", hint)
        raise FBError(f"Không điền được giờ lên lịch ({hint})")


def _set_groups(page, groups: list[str], text: str = "") -> list[str]:
    """Bật "Chia sẻ lên nhóm" và chọn các nhóm (Page phải đã tham gia nhóm). Trả về danh sách nhóm đã chọn.
    Lỗi thì tắt lại công tắc để bài vẫn đăng lên Page bình thường."""
    toggle = page.locator('input[aria-label="Chia sẻ lên nhóm"]').first
    if not toggle.is_checked():
        toggle.click()
        page.wait_for_timeout(1500)
    chosen = []
    try:
        for g in groups[:3]:
            combo = page.get_by_role("combobox").filter(has_text="nhóm").first
            combo.scroll_into_view_if_needed()
            combo.click()
            search = page.get_by_placeholder("Tìm kiếm nhóm").first
            search.wait_for(timeout=30_000)
            search.fill(g)
            page.wait_for_timeout(2500)
            if page.get_by_text("Không có kết quả phù hợp").count():
                raise FBError(f"Không tìm thấy nhóm '{g}' — Page đã tham gia nhóm này chưa?")
            opt = page.get_by_role("option").filter(has_text=g).first
            if not opt.count():
                opt = page.get_by_text(g, exact=True).last
            opt.click()
            page.wait_for_timeout(1200)
            page.keyboard.press("Escape")
            chosen.append(g)
        if text:
            page.get_by_role("button", name="Thêm văn bản").first.click()
            page.wait_for_timeout(1200)
            box = page.locator('[role="dialog"] [contenteditable="true"], [role="dialog"] textarea').first
            if box.count():
                box.click()
                page.keyboard.insert_text(text)
                done = page.locator('[role="dialog"]').get_by_role("button", name="Lưu")
                (done.first if done.count() else page.locator('[role="dialog"]').get_by_role("button").last).click()
                page.wait_for_timeout(800)
        return chosen
    except Exception:
        page.keyboard.press("Escape")
        if toggle.is_checked():
            toggle.click()            # tắt chia sẻ nhóm để không chặn việc đăng lên Page
        raise


# Thời gian chờ khi đăng (người dùng 2026-11-30: "lỗi đăng facebook time out 60000ms, tăng thời gian lên"). Mạng / máy
# chậm, video nặng, Business Suite tải lâu: mọi bước chờ dài ra — chờ lâu hơn không hại gì (chỉ chậm khi thật sự lỗi).
WAIT_MS = 180_000           # chờ 1 nút / màn hình của Business Suite hiện ra (trước: 60 s)
NAV_MS = 180_000            # mở trang (trước: mặc định 30 s của Playwright)
ACTION_MS = 120_000         # mặc định cho mọi thao tác khác (bấm, gõ…) — trước: 30 s
UPLOAD_S = 1200             # chờ upload video xong (trước: 600 s)
COPYRIGHT_TRIES = 120       # × 2 s = 4 phút chờ "an toàn để đăng" (trước: 2 phút)
CONFIRM_TRIES = 150         # × 2 s = 5 phút chờ Facebook báo đã đăng / đã lên lịch (trước: 3 phút)


def publish(data_dir: Path, video: Path, caption: str, cfg: dict, dry_run: bool = False, schedule_at=None) -> dict:
    """Đăng 1 Reels lên Page qua Meta Business Suite. dry_run=True: đi hết các bước nhưng KHÔNG bấm Chia sẻ.
    schedule_at (datetime giờ Việt Nam): dùng tính năng Lên lịch của Facebook — Facebook tự đăng đúng giờ.
    Dừng (không đăng) nếu: sai Page, upload lỗi, hoặc Facebook báo vấn đề bản quyền."""
    from playwright.sync_api import sync_playwright
    asset_id, page_name = cfg["asset_id"], cfg["page_name"]
    log_dir = data_dir / "fb_logs"
    log_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with sync_playwright() as pw:
        # ẩn khi đăng, trừ khi Cài đặt › Gỡ lỗi bật (worker truyền show_browser = debugmode; browsers.attach cũng ép hiện)
        ctx = _context(pw, data_dir, headless=not cfg.get("show_browser", False))
        if not logged_in(ctx):
            ctx.close()
            raise FBError("Phiên Facebook hết hạn. Chạy `uv run dytool fb-login`.")
        from . import progress
        try:        # lỗi ngay khi mở tab: vẫn phải đóng phiên (không thì hồ sơ ẩn chạy mãi, _inuse không giảm)
            page = ctx.new_page()
            page.set_default_timeout(ACTION_MS)
            page.set_default_navigation_timeout(NAV_MS)
        except Exception:
            ctx.close()
            raise
        try:
            progress.step("Mở Meta Business Suite")
            page.goto(COMPOSER.format(asset_id=asset_id), wait_until="domcontentloaded", timeout=NAV_MS)
            try:
                _btn(page, L_ADD_VIDEO).first.wait_for(timeout=WAIT_MS)
            except Exception as e:
                if any(w in page.url for w in ("/login", "checkpoint")):
                    raise FBError("Facebook bắt đăng nhập lại / kiểm tra bảo mật — vào Tài khoản bấm Đăng nhập") from e
                raise _stuck(page, log_dir, stamp, "Mở trình đăng thước phim", "không thấy nút Thêm video") from e
            page.wait_for_timeout(2000)
            # an toàn: Business Suite phải vẫn ở đúng Page (asset_id trên địa chỉ — tài khoản không quản lý Page đó thì
            # Business Suite tự chuyển sang Page khác) VÀ có tên Page trên trang
            if _url_asset(page.url) != str(asset_id):
                raise FBError(f"Business Suite đã chuyển sang Page khác (không còn asset_id {asset_id}) — dừng để "
                              f"tránh đăng nhầm. Tài khoản này còn quản lý Page '{page_name}' không?")
            if page.get_by_text(page_name, exact=True).count() == 0:
                raise FBError(f"Ô 'Đăng lên' không phải Page '{page_name}' — dừng để tránh đăng nhầm")

            with page.expect_file_chooser(timeout=60_000) as fc:
                _btn(page, L_ADD_VIDEO).first.click()
            # gắn file chỉ xong khi Facebook xử lý xong sự kiện chọn file: video ~20 MB mất ~35 s (đo trên nhân
            # no1tdBrowser) — mặc định 30 s của Playwright làm lỗi "FileChooser.set_files: Timeout 30000ms exceeded"
            # file > 40 MB: qua CDP bằng đường dẫn (Playwright chặn gửi file > 50 MB tới trình duyệt nối qua CDP)
            browsers.set_files(page, fc.value.element, video, timeout=600_000)
            progress.step("Tải video lên Facebook")
            # chờ upload xong: nút Tiếp cuối trang bật lên
            nxt = _btn(page, L_NEXT).last
            deadline = time.time() + UPLOAD_S
            while time.time() < deadline and (not nxt.count() or nxt.is_disabled()):
                page.wait_for_timeout(2000)
            if not nxt.count() or nxt.is_disabled():
                raise _stuck(page, log_dir, stamp, "Tải video lên Facebook",
                             f"sau {UPLOAD_S // 60} phút nút Tiếp vẫn chưa bấm được")

            if caption:
                progress.step("Điền mô tả")
                _fill_caption(page, caption, log_dir, stamp)
                page.screenshot(path=str(log_dir / f"{stamp}_{video.stem}_caption.png"))
                # đóng gợi ý hashtag đang mở bằng cách bấm ra ngoài
                # Chỉ để đóng gợi ý — KHÔNG được làm hỏng lượt đăng: máy khác có lớp phủ / cửa sổ hẹp che tiêu đề
                # -> click thường chờ hết 120 s rồi lỗi "Locator.click: Timeout" (người dùng 2026-12-04)
                _click_away(page)
                page.wait_for_timeout(500)

            # ảnh cover: thử ở bước Chi tiết; bước này không có mục ảnh thu nhỏ thì thử ở từng bước sau (Chỉnh sửa…)
            cover = cfg.get("cover")
            cover_err = "no_ui" if cover else None

            def try_cover():
                nonlocal cover_err
                if cover_err != "no_ui":
                    return
                progress.check()
                progress.step("Đặt ảnh cover")
                cover_err = _set_cover_fb(page, Path(cover), log_dir, stamp)
                if cover_err and cover_err != "no_ui":
                    print(f"Chưa đặt được cover: {cover_err}", flush=True)
            try_cover()

            # Chi tiết -> (Chỉnh sửa) -> Chia sẻ: bấm Tiếp tới khi hiện lựa chọn "Chia sẻ ngay". Không chờ 1 nút cố định của
            # bước giữa ("Âm thanh") — Facebook hay đổi / bỏ bước đó (trước: chờ "Âm thanh" 60 s rồi Timeout)
            share_now = _btn(page, L_SHARE_NOW).first
            deadline, clicks = time.time() + WAIT_MS / 1000, 0
            while not share_now.is_visible():
                n2 = _btn(page, L_NEXT).last
                if clicks < 4 and n2.count() and n2.is_visible() and n2.is_enabled():
                    n2.click()
                    clicks += 1
                    page.wait_for_timeout(2500)
                    try_cover()
                    continue
                if time.time() > deadline:
                    raise _stuck(page, log_dir, stamp, "Sang bước Chia sẻ", "không thấy lựa chọn Chia sẻ ngay")
                page.wait_for_timeout(1500)
            if cover_err == "no_ui":
                cover_err = "không thấy mục ảnh thu nhỏ / ảnh bìa trong trình đăng thước phim"
            group_info = {}
            if cover_err:
                if cfg.get("cover_fail") == "stop":
                    raise FBError(f"Không đặt được ảnh cover: {cover_err} — chưa đăng gì. Muốn đăng không cover: mở "
                                  "video, tab Cover tắt “Dùng khi đăng” (hoặc Cài đặt kênh › Cover: vẫn đăng khi lỗi)")
                group_info["cover_error"] = cover_err[:300]
            share_now.click()
            if schedule_at:
                _set_schedule(page, schedule_at, log_dir, stamp)
            if cfg.get("groups"):
                try:
                    group_info["groups"] = _set_groups(page, cfg["groups"], cfg.get("group_text", ""))
                except Exception as e:      # lỗi nhóm không chặn việc đăng lên Page
                    group_info["group_error"] = str(e)[:200]

            progress.step("Facebook kiểm tra bản quyền")
            # chờ Facebook kiểm tra bản quyền
            verdict = "unknown"
            cap_low = (caption or "").lower()
            for _ in range(COPYRIGHT_TRIES):
                # bỏ chữ caption khỏi trang: caption có "an toàn để đăng" không được coi là Facebook đã báo an toàn
                body = page.inner_text("body").lower().replace(cap_low, " ") if cap_low else page.inner_text("body").lower()
                if any(t in body for t in SAFE_TEXTS):
                    verdict = "safe"
                    break
                page.wait_for_timeout(2000)
            if verdict != "safe" and any(w in page.inner_text("body").lower() for w in COPYRIGHT_WARN):
                verdict = "copyright_issue"
            page.screenshot(path=str(log_dir / f"{stamp}_{video.stem}_share.png"))
            # không rõ (không thấy câu "an toàn để đăng" lẫn chữ bản quyền) cũng DỪNG: không biết video có vướng gì
            if verdict != "safe" and not cfg.get("post_on_copyright_issue", False):
                why = "có thể vướng bản quyền" if verdict == "copyright_issue" else "không đọc được kết quả kiểm tra"
                raise FBError(f"Sau 4 phút Facebook chưa báo 'an toàn để đăng' ({why}, hoặc kiểm tra lâu) — chưa đăng; "
                              "xem ảnh *_share.png trong data/fb_logs rồi duyệt lại nếu ổn")
            if dry_run:
                return {"status": "dry_run", "copyright": verdict, **group_info}

            final = "Lên lịch" if schedule_at else "Chia sẻ"
            final_btn = _btn(page, L_SCHEDULE if schedule_at else L_SHARE).last
            if not final_btn.count():
                raise _stuck(page, log_dir, stamp, "Bấm " + final, f"không thấy nút {final}")
            progress.step("Xác nhận " + ("lên lịch" if schedule_at else "đăng"))
            before = page.inner_text("body").lower()
            progress.no_return()       # từ đây không dừng được nữa: bấm rồi thì phải chờ biết bài đã lên chưa
            final_btn.click()
            # thành công = HIỆN RA câu báo đã đăng / đã lên lịch mà trước khi bấm chưa có trên trang.
            # Không còn coi "rời trang composer" là thành công: bị đá sang trang đăng nhập / checkpoint cũng rời trang
            done_phrases = DONE_PHRASES
            ok = False
            for _ in range(CONFIRM_TRIES):
                page.wait_for_timeout(2000)
                body = page.inner_text("body").lower()
                # "Đang xử lý thước phim — Khi xử lý xong, hệ thống sẽ đăng thước phim..." = đã gửi đăng thành công
                if any(p in body and p not in before for p in done_phrases):
                    ok = True
                    break
                if any(w in page.url for w in ("/login", "checkpoint")):
                    raise FBError("Facebook chuyển sang trang đăng nhập / kiểm tra bảo mật sau khi bấm "
                                  f"{final} — chưa chắc đã đăng, xem ảnh trong data/fb_logs")
            try:    # bài đã lên: lỗi chụp ảnh / bấm Xong không được làm lượt đăng bị coi là lỗi
                page.screenshot(path=str(log_dir / f"{stamp}_{video.stem}_done.png"))
                if ok and _btn(page, L_DONE).count():
                    _btn(page, L_DONE).first.click()
                    page.wait_for_timeout(1500)
            except Exception:       # noqa: BLE001
                if not ok:
                    raise
            if not ok:
                raise FBError("Không xác nhận được đã đăng — xem ảnh trong data/fb_logs")
            return {"status": "scheduled" if schedule_at else "published", "copyright": verdict, "url": page.url,
                    **group_info}
        except Exception:
            page.screenshot(path=str(log_dir / f"{stamp}_{video.stem}_error.png"))
            raise
        finally:
            ctx.close()


def _page_links(page) -> dict[str, str]:
    import re
    found: dict[str, str] = {}
    for a in page.query_selector_all('a[href*="facebook.com/"]'):
        name = (a.inner_text() or "").strip()
        href = a.get_attribute("href") or ""
        m = re.search(r"profile\.php\?id=(\d+)|facebook\.com/([A-Za-z0-9.]{5,})/?$", href)
        if not name or "\n" in name or len(name) > 80 or not m or name == "Meta Business Suite":
            continue
        found.setdefault(name, m.group(1) or m.group(2))
    return found


def account_name(html: str) -> str:
    """Tên hiển thị của tài khoản Facebook đang đăng nhập, đọc từ dữ liệu trang (khối CurrentUserInitialData:
    "USER_ID":"…","ACCOUNT_ID":"…","NAME":"Tên đầy đủ","SHORT_NAME":"…"). Không thấy -> "". Dùng làm tên tài khoản
    trong dytool (người dùng 2026-11-30: bỏ ô "tên gợi nhớ" lúc thêm tài khoản)."""
    import json
    import re
    for pat in (r'"CurrentUserInitialData",\[\],\{[^{}]*?"NAME":"((?:[^"\\]|\\.)*)"',
                r'"USER_ID":"\d+"[^{}]{0,200}?"NAME":"((?:[^"\\]|\\.)*)"'):
        m = re.search(pat, html or "")
        if m:
            try:
                name = json.loads(f'"{m.group(1)}"')
            except ValueError:
                continue
            name = " ".join(str(name).split())[:80]
            if name:
                return name
    return ""


def discover_pages(acc_dir: Path, on_step=_noop) -> dict:
    """Quét các Page mà tài khoản quản lý. Trả về {"fb_user": tên, "pages": [{name, profile_id, asset_id}]}.
    asset_id (Page ID trong Business Suite) đọc từ trường delegate_page_id trong trang Page."""
    import re
    from playwright.sync_api import sync_playwright
    on_step(40, "Mở danh sách Page bạn quản lý")
    with sync_playwright() as pw:
        ctx = _context(pw, acc_dir, headless=True)
        try:
            if not logged_in(ctx):
                raise FBError("Tài khoản chưa đăng nhập")
            page = ctx.new_page()
            found: dict[str, str] = {}
            fb_name = ""
            # ngay sau khi đăng nhập, danh sách Page tải chậm -> chờ tới khi số Page đứng yên (tối đa ~30s, thử 2 lần)
            for attempt in range(2):
                page.goto("https://www.facebook.com/pages/?category=your_pages", wait_until="domcontentloaded")
                fb_name = fb_name or account_name(page.content())
                prev, stable = -1, 0
                for _ in range(15):
                    page.wait_for_timeout(2000)
                    found = _page_links(page)
                    on_step(45, f"Đang đọc danh sách Page… thấy {len(found)}")
                    stable = stable + 1 if len(found) == prev and found else 0
                    prev = len(found)
                    if stable >= 2:
                        break
                if found:
                    break
            pages = []
            total = len(found)
            for i, (name, pid) in enumerate(found.items()):
                on_step(50 + 45 * i // max(total, 1), f"Lấy mã Page {i + 1}/{total}: {name}")
                url = (f"https://www.facebook.com/profile.php?id={pid}" if pid.isdecimal()
                       else f"https://www.facebook.com/{pid}")
                page.goto(url, wait_until="domcontentloaded")
                m = None
                for _ in range(5):          # chờ tối đa ~10s cho tới khi có delegate_page_id
                    page.wait_for_timeout(2000)
                    m = re.search(r'"delegate_page_id":"(\d+)"', page.content())
                    if m:
                        break
                if m:
                    pages.append({"name": name, "profile_id": pid, "asset_id": m.group(1)})
            user = next((c["value"] for c in ctx.cookies("https://www.facebook.com") if c["name"] == "c_user"), "")
            on_step(100, f"Xong — tìm thấy {len(pages)} Page")
            return {"fb_user": user, "fb_name": fb_name, "pages": pages}
        finally:
            ctx.close()


def login_and_discover(acc_dir: Path) -> dict:
    """Giao diện gọi trong tiến trình riêng: đăng nhập rồi tìm Page, ghi từng bước cho thanh tiến trình."""
    from . import loginstate as ls
    st = acc_dir / LOGIN_STATE
    login(acc_dir)
    ls.write(st, ls.FB_STEPS, "Tìm các Page")
    try:
        res = discover_pages(acc_dir)
    except Exception as e:
        ls.fail(st, f"Đã đăng nhập nhưng không tìm được Page: {e}")
        raise
    ls.write(st, ls.FB_STEPS, "Tìm các Page", state="done",
             msg=f"Đã đăng nhập Facebook, tìm thấy {len(res['pages'])} Page")
    return res


# ---------- bài đã đăng (đổi trạng thái bài hẹn giờ khi Facebook đã đăng + lấy link bài) ----------
PUBLISHED = "https://business.facebook.com/latest/posts/published_posts?asset_id={asset_id}"


def _metrics(o) -> dict:
    from .poststats import metrics
    return metrics(o)


def _walk_posts(o, out: dict) -> None:
    """Tìm các bài trong dữ liệu GraphQL của Business Suite (bảng Nội dung): nút có entity_id + title + post_type."""
    if isinstance(o, dict):
        if o.get("entity_type") == "FB_PAGE_POST" and o.get("entity_id") and "title" in o:
            vid = (o.get("video") or {}).get("id") or ""
            owner = str((o.get("owner") or {}).get("entity_id") or "")
            pid = str(o["entity_id"])
            state = (o.get("video") or {}).get("publishing_state_enum") or \
                (o.get("tofu_business_content_info") or {}).get("unpublished_content_publishing_stage") or ""
            out[pid] = {
                "post_id": pid, "video_id": str(vid), "owner_id": owner, "title": o.get("title") or "",
                "created_at": int(o.get("created_at") or 0), "state": state,
                "url": (f"https://www.facebook.com/reel/{vid}" if vid else
                        f"https://www.facebook.com/{owner}/posts/{pid}" if owner else ""),
                "stats": _metrics(o),       # lượt xem / like / bình luận nếu Business Suite gửi kèm (poststats.py)
            }
        for v in o.values():
            _walk_posts(v, out)
    elif isinstance(o, list):
        for v in o:
            _walk_posts(v, out)


def parse_posts(texts: list[str]) -> list[dict]:
    """texts: phản hồi GraphQL (mỗi dòng 1 JSON) + nội dung các thẻ <script type=application/json> của trang."""
    import json
    out: dict[str, dict] = {}
    for t in texts:
        if "FB_PAGE_POST" not in t:
            continue
        for line in t.splitlines():
            line = line.strip()
            if line.startswith("for (;;);"):
                line = line[9:]
            try:
                _walk_posts(json.loads(line), out)
            except ValueError:
                continue
    return sorted(out.values(), key=lambda p: -p["created_at"])


# chữ hiện trên dòng của từng bài trong bảng (lý do / trạng thái nền tảng báo: "Under review", "Only me"…).
# Tìm phần tử sâu nhất chứa đầu caption rồi leo lên cha tới khi cha chứa cả bài khác -> đó là 1 dòng.
ROW_JS = """(keys) => {
  const norm = t => (t || '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const out = {};
  const skip = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'svg']);
  const all = [...document.querySelectorAll('body *')].filter(e => !skip.has(e.tagName) && e.getClientRects().length);
  for (const k of keys) {
    const key = norm(k).slice(0, 30);
    if (!key) continue;
    let el = null;
    for (const e of all) {
      if (norm(e.innerText).includes(key) && ![...e.children].some(c => norm(c.innerText).includes(key))) { el = e; break; }
    }
    if (!el) continue;
    const others = keys.map(x => norm(x).slice(0, 30)).filter(x => x && x !== key);
    while (el.parentElement && el.parentElement !== document.body) {
      const pt = norm(el.parentElement.innerText);
      if (others.some(o => pt.includes(o)) || pt.length > 600) break;
      el = el.parentElement;
    }
    out[k] = (el.innerText || '').replace(/\\s*\\n\\s*/g, ' · ').slice(0, 300);
  }
  return out;
}"""

SCHEDULED = "https://business.facebook.com/latest/posts/scheduled_posts?asset_id={asset_id}"


def read_tab(acc_dir: Path, asset_id: str, page_name: str = "", tab: str = "published",
             find: list[str] | None = None) -> dict:
    """CHỈ ĐỌC 1 bảng trong Business Suite › Nội dung: tab "published" (Đã đăng) / "scheduled" (Đã lên lịch).
    Trả về {"posts": [...], "rows": {caption: chữ trên dòng của bài đó}} — rows chỉ cho các caption trong find."""
    from playwright.sync_api import sync_playwright
    bodies: list[str] = []
    with sync_playwright() as pw:
        ctx = _context(pw, acc_dir, headless=True)
        try:
            if not logged_in(ctx):
                raise FBError("Phiên Facebook hết hạn — đăng nhập lại ở trang Tài khoản")
            page = ctx.new_page()

            def on_resp(r):
                if "graphql" in r.url:
                    try:
                        bodies.append(r.text())
                    except Exception:
                        pass
            page.on("response", on_resp)
            url = (SCHEDULED if tab == "scheduled" else PUBLISHED).format(asset_id=asset_id)
            page.goto(url, wait_until="domcontentloaded", timeout=NAV_MS)
            if _url_asset(page.url) != str(asset_id):
                raise FBError(f"Business Suite không mở được Page {page_name or asset_id} (tài khoản còn quản lý Page?)")
            posts: list[dict] = []
            prev = -1
            for i in range(20):                     # chờ bảng tải xong: số bài đứng yên (tối đa ~40 s)
                page.wait_for_timeout(2000)
                scripts = page.evaluate("() => [...document.querySelectorAll('script[type=\"application/json\"]')]"
                                        ".map(s => s.textContent).filter(t => t.includes('FB_PAGE_POST'))")
                posts = parse_posts(list(bodies) + scripts)
                if len(posts) == prev and (posts or i >= 5):     # bảng trống (vd. không còn bài hẹn giờ): ~12 s
                    break
                prev = len(posts)
            rows = page.evaluate(ROW_JS, [c for c in (find or []) if c]) if find else {}
            return {"posts": posts, "rows": rows}
        finally:
            ctx.close()


def published_posts(acc_dir: Path, asset_id: str, page_name: str = "") -> list[dict]:
    """CHỈ ĐỌC: bài đã đăng gần đây của Page (bảng 'Đã đăng' trong Business Suite, mới nhất trước).
    Mỗi bài: post_id, video_id, owner_id, title (= caption), created_at (giờ đăng thật), url (link reel / bài)."""
    return read_tab(acc_dir, asset_id, page_name)["posts"]


def _norm(s: str) -> str:
    import re
    return re.sub(r"\s+", " ", s or "").strip().lower()


def match_posts(videos: list[dict], posts: list[dict]) -> dict[str, dict]:
    """Ghép video trong dytool với bài trên Page. videos: {id, caption, ref_ts (giờ hẹn / giờ đăng), window: (trước, sau)
    giây}. Cùng caption (hoặc cùng 40 ký tự đầu) + giờ đăng trong cửa sổ; nhiều bài khớp -> bài gần giờ nhất.
    Mỗi bài chỉ ghép 1 video. Trả về {video_id: post}."""
    used: set[str] = set()
    res: dict[str, dict] = {}
    for v in sorted(videos, key=lambda x: x["ref_ts"]):
        nv = _norm(v.get("caption", ""))
        before, after = v.get("window", (15 * 60, 12 * 3600))
        best = None
        for p in posts:
            if p["post_id"] in used or not p["created_at"] or p.get("state") not in ("", "PUBLISHED"):
                continue
            if not (v["ref_ts"] - before <= p["created_at"] <= v["ref_ts"] + after):
                continue
            np_ = _norm(p["title"])
            if nv:
                if not (nv == np_ or (len(nv) >= 12 and len(np_) >= 12
                                      and (np_.startswith(nv[:40]) or nv.startswith(np_[:40])))):
                    continue
            elif np_:
                continue
            if best is None or abs(p["created_at"] - v["ref_ts"]) < abs(best["created_at"] - v["ref_ts"]):
                best = p
        if best:
            used.add(best["post_id"])
            res[v["id"]] = best
    return res
