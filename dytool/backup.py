"""Sao lưu / khôi phục dữ liệu dytool (người dùng 2026-11-30, gợi ý tính năng số 8): chuyển máy, phòng hỏng ổ.

File sao lưu = .zip gồm:
- app.db (chép bằng sqlite backup — an toàn khi app đang chạy): kênh + cài đặt kênh, nguồn, danh sách video, lịch,
  tài khoản (chỉ tên / trạng thái), nhật ký;
- giọng đã lưu + từ điển phát âm (data/voice/), cấu hình đọc (voice_styles.json),
  danh sách giọng (vs_profiles.json), mẫu edit (data/templates/), ảnh kênh (data/avatars/), AI đang chọn (ai.json);
- dytool Edit: mẫu (data/edit/templates) + mọi dự án kèm video / ảnh / tiếng của nó (edit_store.py; file > 200 MB thì bỏ, báo lại);
- manifest.json (phiên bản, giờ tạo).
KHÔNG gồm (bí mật / quá nặng): phiên đăng nhập Facebook / TikTok / Douyin (data/accounts, hồ sơ trình duyệt, cookie
trong config.yaml), token Telegram, mật khẩu điện thoại, API key, video tải / đã edit, model giọng nói. Khôi phục xong
phải đăng nhập lại các tài khoản.

Khôi phục: chỉ khi worker rảnh; tự sao lưu dữ liệu hiện tại vào data/backups/ trước; app.db chép đè bằng sqlite
backup vào kết nối đang mở (không cần khởi động lại); file khác chỉ giải nén đúng danh sách cho phép (chặn ../)."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

DIRS = ("voice", "templates", "avatars", "edit/templates")
FILES = ("voice_styles.json", "vs_profiles.json", "ai.json")
SKIP_IN_DIRS = ("settings.json",)       # data/voice/settings.json: cài đặt máy (offload, cpu_fallback) — giữ của máy mới


class BackupError(RuntimeError):
    pass


EDIT = "edit/store/"                    # dự án dytool Edit trong .zip -> data/edit/restore (edit_store.py)


def _edit_projects(data: Path) -> dict | None:
    from . import edit_store
    if data.resolve() != edit_store.DUMP.parent.parent.resolve():       # app mẫu / beta: không lấy dự án của app khác
        return None
    return edit_store.collect()


def export(store, data: Path, version: str = "", info: dict | None = None) -> Path:
    """Tạo file .zip sao lưu trong thư mục tạm. Trả đường dẫn (nơi gọi xoá sau khi gửi). info: nhận {"edit": {projects, skipped}}
    hoặc {"edit_error": lý do} — không lấy được dự án Edit thì phần còn lại vẫn sao lưu."""
    from . import edit_store
    info = {} if info is None else info
    try:
        info["edit"] = _edit_projects(data)
    except edit_store.StoreError as e:
        info["edit_error"] = str(e)
    try:
        return _export(store, data, version, edit_store.DUMP if info.get("edit") else None)
    finally:
        edit_store.drop_dump()


def _export(store, data: Path, version: str, dump: Path | None) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="dytool-backup-"))
    db_copy = tmp / "app.db"
    dst = sqlite3.connect(db_copy)
    with store.lock:
        store.conn.backup(dst)
    dst.close()
    out = tmp / f"dytool-backup-{time.strftime('%Y%m%d-%H%M')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"app": "dytool", "version": version, "created": int(time.time())}))
        z.write(db_copy, "app.db")
        for name in FILES:
            f = data / name
            if f.is_file():
                z.write(f, name)
        for d in DIRS:
            base = data / d
            if not base.is_dir():
                continue
            for f in base.rglob("*"):
                if f.is_file() and f.name not in SKIP_IN_DIRS and f.stat().st_size < 200_000_000:
                    z.write(f, f"{d}/{f.relative_to(base).as_posix()}")
        for f in dump.iterdir() if dump else ():
            if f.name == "index.json" or f.name.startswith("b"):     # video đã nén sẵn: chép thẳng cho nhanh
                z.write(f, EDIT + f.name, zipfile.ZIP_DEFLATED if f.name == "index.json" else zipfile.ZIP_STORED)
    db_copy.unlink(missing_ok=True)
    return out


MAX_UNPACKED = 4 * 1024 ** 3


def _allowed(name: str) -> bool:
    if name.startswith("/") or "\\" in name or ".." in Path(name).parts or ":" in name:
        return False
    return name in FILES or any(name.startswith(d + "/") for d in DIRS)


def _put(z: zipfile.ZipFile, name: str, target: Path) -> None:
    import shutil
    target.parent.mkdir(parents=True, exist_ok=True)
    with z.open(name) as r, open(target, "wb") as w:
        shutil.copyfileobj(r, w, 1 << 20)


def restore(store, data: Path, zip_path: Path, version: str = "") -> dict:
    """Khôi phục từ file .zip. Trả {"auto_backup": đường dẫn bản sao lưu tự động, "files": số file, "edit": "" / "ok" / lý do}."""
    from . import edit_store
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise BackupError("File không phải bản sao lưu dytool (.zip)") from e
    with z:
        names = set(z.namelist())
        # chống file .zip "bom" (vài KB nén thành hàng chục GB): bản sao lưu thật chỉ vài trăm MB
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise BackupError("Bản sao lưu giải nén ra quá lớn (> 4 GB) — không phải bản sao lưu dytool")
        if "manifest.json" not in names or "app.db" not in names:
            raise BackupError("File .zip không phải bản sao lưu dytool (thiếu manifest.json / app.db)")
        try:
            man = json.loads(z.read("manifest.json"))
        except ValueError as e:
            raise BackupError("manifest.json hỏng") from e
        if man.get("app") != "dytool":
            raise BackupError("File .zip không phải bản sao lưu dytool")
        tmp = Path(tempfile.mkdtemp(prefix="dytool-restore-"))
        db_new = tmp / "app.db"
        db_new.write_bytes(z.read("app.db"))
        try:
            src = sqlite3.connect(f"file:{db_new.as_posix()}?mode=ro", uri=True)
            ok = src.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and \
                src.execute("SELECT 1 FROM sqlite_master WHERE name='videos'").fetchone()
        except sqlite3.Error as e:
            raise BackupError(f"app.db trong bản sao lưu hỏng: {e}") from e
        if not ok:
            src.close()
            raise BackupError("app.db trong bản sao lưu hỏng")
        # sao lưu dữ liệu hiện tại trước khi chép đè
        auto_dir = data / "backups"
        auto_dir.mkdir(parents=True, exist_ok=True)
        info: dict = {}
        auto = export(store, data, version, info)
        # tên có giây + số thứ tự: khôi phục 2 lần trong 1 phút không được ghi đè bản sao lưu trước đó
        stamp = time.strftime("%Y%m%d-%H%M%S")
        kept = auto_dir / f"auto-before-restore-{stamp}.zip"
        n = 1
        while kept.exists():
            n += 1
            kept = auto_dir / f"auto-before-restore-{stamp}-{n}.zip"
        import shutil
        shutil.move(str(auto), str(kept))     # thư mục tạm (C:) khác ổ dữ liệu (D:) -> Path.replace lỗi, move thì chép
        with store.lock:
            src.backup(store.conn)
            store.migrate()         # bản sao lưu từ bản dytool cũ: thêm cột còn thiếu
            held = store.hold_uploads()     # video chờ đăng trong bản sao lưu có thể đã đăng rồi -> không tự đăng
            store.bump_rev()        # backup() không đổi total_changes -> giao diện phải biết dữ liệu đã đổi
        src.close()
        n = 0
        for name in names:
            if name.endswith("/") or not _allowed(name):
                continue
            target = (data / name).resolve()
            if data.resolve() not in target.parents:
                continue
            _put(z, name, target)
            n += 1
        # dự án dytool Edit: để sẵn, lần mở Edit kế tiếp tự nhập. Dự án đang có chưa sao lưu được thì không đụng tới
        edit = ""
        mine = [x for x in names if x.startswith(EDIT) and edit_store.NAME_RE.fullmatch(x[len(EDIT):])]
        if EDIT + "index.json" in mine:
            edit = info.get("edit_error") or "ok"
            if edit == "ok":
                box = data / "edit" / "restore"
                shutil.rmtree(box, ignore_errors=True)
                for x in sorted(mine, reverse=True):
                    if not x.endswith("index.json"):
                        _put(z, x, box / x[len(EDIT):])
                _put(z, EDIT + "index.json", box / "index.json")     # sau cùng: có file này = đã đủ
    db_new.unlink(missing_ok=True)
    return {"auto_backup": str(kept), "files": n, "edit": edit, "held": held, "from_version": man.get("version", ""), "created": man.get("created")}
