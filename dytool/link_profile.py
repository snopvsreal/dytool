"""Link bấm trong dytool mở bằng hồ sơ trình duyệt nào (khung trình duyệt bên phải).

douyin.com  -> hồ sơ Douyin (data/browser.json)
facebook    -> hồ sơ của tài khoản Facebook quản lý Page trong link (hoặc kênh đang xem)
tiktok.com  -> hồ sơ của tài khoản TikTok có @tên trong link (hoặc kênh đang xem)
còn lại     -> hồ sơ "dytool mặc định" (data/browser_default/browser.json) — tạo lần đầu cần
Chưa có hồ sơ cho nền tảng đó (chưa đăng nhập) -> hồ sơ mặc định.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import browsers

DEFAULT_DIR = "browser_default"
DEFAULT_NAME = "dytool mặc định"
_lock = threading.Lock()


def default_profile(data: Path) -> dict:
    """Hồ sơ mặc định — tạo mới nếu chưa có / đã bị xoá."""
    with _lock:
        c, _ = browsers.ensure_profile(data / DEFAULT_DIR, DEFAULT_NAME)
        return c


def is_default(data: Path, pid: str) -> bool:
    return browsers.get_choice(data / DEFAULT_DIR).get("profile_id") == pid


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _on(host: str, *domains: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _fb_ids(url: str) -> set[str]:
    """Mã số có trong link Facebook: asset_id=, id=, đoạn đường dẫn toàn số."""
    p = urlsplit(url)
    ids = {v for k, vs in parse_qs(p.query).items() if k in ("asset_id", "id", "page_id") for v in vs}
    ids |= set(re.findall(r"/(\d{6,})(?=/|$)", p.path))
    return {i for i in ids if i.isdigit()}


def _acc_choice(data: Path, account_id) -> dict:
    return browsers.get_choice(data / "accounts" / str(account_id)) if account_id else {}


def pick(store, data: Path, url: str, page_hint: int | None = None) -> dict:
    """{'profile_id', 'profile_name', 'kind'} — kind: douyin | facebook | tiktok | default."""
    host = _host(url)
    hint = store.one("SELECT id, account_id, platform, profile_id, asset_id FROM pages WHERE id=?",
                    (page_hint,)) if page_hint else None

    def done(c: dict, kind: str) -> dict:
        return {**c, "kind": kind} if c else {**default_profile(data), "kind": "default"}

    if _on(host, "douyin.com", "iesdouyin.com", "douyinpic.com"):
        return done(browsers.get_choice(data), "douyin")
    if _on(host, "facebook.com", "fb.com", "fb.watch", "messenger.com"):
        rows = store.q("SELECT account_id, profile_id, asset_id FROM pages WHERE platform='facebook' "
                       "ORDER BY enabled DESC, id")
        ids = _fb_ids(url)
        acc = next((r["account_id"] for r in rows if ids & {str(r["asset_id"] or ""), str(r["profile_id"] or "")}), None)
        if not acc and hint and hint["platform"] == "facebook":
            acc = hint["account_id"]
        cands = [acc] if acc else []
        cands += [r["account_id"] for r in rows]      # Page không nhận ra: tài khoản FB nào cũng đã đăng nhập Facebook
        for a in cands:
            c = _acc_choice(data, a)
            if c:
                return done(c, "facebook")
        return done({}, "facebook")
    if _on(host, "tiktok.com"):
        rows = store.q("SELECT account_id, profile_id FROM pages WHERE platform='tiktok' ORDER BY enabled DESC, id")
        m = re.search(r"/@([\w.\-]+)", urlsplit(url).path)
        user = m.group(1).lower() if m else ""
        acc = next((r["account_id"] for r in rows if user and str(r["profile_id"] or "").lstrip("@").lower() == user),
                   None)
        if not acc and hint and hint["platform"] == "tiktok":
            acc = hint["account_id"]
        cands = ([acc] if acc else []) + [r["account_id"] for r in rows]
        for a in cands:
            c = _acc_choice(data, a)
            if c:
                return done(c, "tiktok")
        return done({}, "tiktok")
    return done({}, "default")
