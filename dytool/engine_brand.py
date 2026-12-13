"""Đặt tên no1tdBrowser cho nhân trình duyệt vừa cài (cửa sổ, menu, thanh taskbar, Task Manager).

Nhân gốc là ShardX (ProxyShard/ShardBrowser, MIT — cho phép sửa, phải giữ ghi công: README + dòng bản quyền trong file
giữ nguyên). Chạy ở 2 nơi, CÙNG file này (sửa thì chép sang nơi kia): GitHub Actions của kho nhân đặt tên sẵn trước
khi đăng bản phát hành; dytool chạy lại sau khi SDK giải nén — đã có dấu thì bỏ qua (bản phát hành cũ chưa đặt tên).
Chỉ đổi CHỮ:
- `locales/*.pak`: chữ giao diện của Chromium ("<trang> - ShardX" trên tiêu đề cửa sổ…).
- `chrome.exe`: FileDescription / ProductName / ProductShortName (taskbar, Task Manager đọc ở đây).
- `chrome.dll`: CHỈ trang chủ — trang HTML quảng cáo của ShardX nằm nguyên văn trong file -> `browser_home.html` (≤ ~11 KB,
  đệm dấu cách cho đúng độ dài cũ; CSP của trang cấm JavaScript), và địa chỉ chrome://shardx -> chrome://no1td
  (`address_edits`). Không byte nào khác đổi chỗ; không nhận ra đúng chỗ thì giữ nguyên phần đó.
Phần "ShardX (tên mẫu máy) — " ở đầu tiêu đề cửa sổ tắt bằng tuỳ chọn hide_profile_name lúc mở (browsers._launch_kwargs).
KHÔNG đổi tên thư mục `ShardX-Windows` (SDK tìm nhân theo tên đó).
Nhân được thay cả thư mục khi có bản mới -> dấu `.no1td-brand` mất theo -> đặt tên lại.
"""

from __future__ import annotations

import os
import re
import struct
import sys
from pathlib import Path

OLD, NAME = "ShardX", "no1tdBrowser"
MARK = ".no1td-brand"
MARK_TEXT = f"{NAME} 3"           # đổi số khi đổi cách đặt tên -> làm lại trên máy đã đặt


def _replace(path: Path, data: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------- .pak (Chromium data pack v5) ----------
def rename_pak(b: bytes) -> bytes | None:
    """Đổi OLD -> NAME trong mọi chuỗi. Không có gì để đổi -> None. Định dạng lạ -> ValueError."""
    ver, enc, n, n_alias = struct.unpack_from("<IIHH", b, 0)
    if ver != 5 or enc & 0xFF != 1:            # 1 = chữ UTF-8
        raise ValueError(f"file .pak kiểu lạ (v{ver}, mã chữ {enc & 0xFF})")
    idx = [struct.unpack_from("<HI", b, 12 + 6 * i) for i in range(n + 1)]
    alias_at = 12 + 6 * (n + 1)
    body_at = alias_at + 4 * n_alias
    if idx[0][1] != body_at or idx[n][1] != len(b):
        raise ValueError("file .pak có bảng mục lục lạ")
    old, new = OLD.encode(), NAME.encode()
    if old not in b:
        return None
    parts = [b[idx[i][1]:idx[i + 1][1]].replace(old, new) for i in range(n)]
    out = bytearray(b[:12])
    at = body_at
    for (rid, _), p in zip(idx, parts):
        out += struct.pack("<HI", rid, at)
        at += len(p)
    out += struct.pack("<HI", idx[n][0], at)
    out += b[alias_at:body_at]
    return bytes(out) + b"".join(parts)


# ---------- thông tin phiên bản của .exe (VS_VERSIONINFO) ----------
def _pad(x: bytes) -> bytes:
    return x + b"\0" * (-len(x) % 4)


def rename_version_info(b: bytes) -> bytes:
    """Đổi tên trong các chuỗi bằng đúng OLD (FileDescription, ProductName, ProductShortName); còn lại giữ nguyên."""
    def node(at: int) -> tuple[bytes, int]:
        size, vlen, typ = struct.unpack_from("<HHH", b, at)
        end = at + size
        k = at + 6
        while b[k:k + 2] != b"\0\0":
            k += 2
        key = b[at + 6:k + 2]
        v = (k + 2 + 3) & ~3
        vsize = vlen * 2 if typ == 1 else vlen
        val = b[v:min(v + vsize, end)]
        if typ == 1 and val.decode("utf-16le").rstrip("\0") == OLD:
            val = (NAME + "\0").encode("utf-16le")
            vlen = len(val) // 2
        c = (v + vsize + 3) & ~3
        kids = []
        while c < end:
            kid, c = node(c)
            kids.append(kid)
        # đầu nút 6 byte + khoá, đệm 4 byte tính từ đầu nút (mọi nút bắt đầu ở bội số 4)
        out = _pad(b"\0" * 6 + key) if val or kids else b"\0" * 6 + key
        out += val
        for kid in kids:
            out = _pad(out) + kid
        return struct.pack("<HHH", len(out), vlen, typ) + out[6:], (end + 3) & ~3
    return node(0)[0]


def _rename_exe(path: Path) -> None:
    import ctypes
    import shutil
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    P = ctypes.c_void_p
    k.LoadLibraryExW.restype, k.LoadLibraryExW.argtypes = P, [w.LPCWSTR, P, w.DWORD]
    k.FindResourceExW.restype, k.FindResourceExW.argtypes = P, [P, P, P, w.WORD]
    k.SizeofResource.restype, k.SizeofResource.argtypes = w.DWORD, [P, P]
    k.LoadResource.restype, k.LoadResource.argtypes = P, [P, P]
    k.LockResource.restype, k.LockResource.argtypes = P, [P]
    k.FreeLibrary.argtypes = [P]
    k.BeginUpdateResourceW.restype, k.BeginUpdateResourceW.argtypes = P, [w.LPCWSTR, w.BOOL]
    k.UpdateResourceW.argtypes = [P, P, P, w.WORD, P, w.DWORD]
    k.EndUpdateResourceW.argtypes = [P, w.BOOL]
    rt_version, res_id, lang = 16, 1, 0x409
    h = k.LoadLibraryExW(str(path), None, 0x22)            # chỉ đọc dữ liệu, không chạy mã
    if not h:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        r = k.FindResourceExW(h, rt_version, res_id, lang)
        if not r:
            raise ctypes.WinError(ctypes.get_last_error())
        old = ctypes.string_at(k.LockResource(k.LoadResource(h, r)), k.SizeofResource(h, r))
    finally:
        k.FreeLibrary(h)
    new = rename_version_info(old)
    if new == old:
        return
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        shutil.copy2(path, tmp)
        u = k.BeginUpdateResourceW(str(tmp), False)
        if not u:
            raise ctypes.WinError(ctypes.get_last_error())
        ok = k.UpdateResourceW(u, rt_version, res_id, lang, new, len(new))
        if not k.EndUpdateResourceW(u, not ok) or not ok:
            raise ctypes.WinError(ctypes.get_last_error())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# ---------- chrome.dll: trang chủ + địa chỉ của nó ----------
HOME_URL = "chrome://no1td/"
HOME_FILE = Path(__file__).with_name("browser_home.html")
HOME_MARK = b"<!--no1td-->"
_OLD_URL, _OLD_HOST = b"chrome://shardx/", b"shardx"


def home_page() -> bytes:
    return HOME_FILE.read_bytes().strip()


def find_start_page(b) -> tuple[int, int] | None:
    """(đầu, cuối) chỗ của trang HTML trong chrome.dll, kể cả dấu cách đệm; không có đúng 1 trang -> None."""
    hits = [(b.find(t), t) for t in (b"<title>ShardBrowser</title>", HOME_MARK,
                                  "<title>Tab mới</title>".encode())]      # trang trống của bản đặt tên 2
    hits = [(i, t) for i, t in hits if i >= 0]
    if len(hits) != 1 or b.find(hits[0][1], hits[0][0] + 1) >= 0:
        return None
    t = hits[0][0]
    start = max(b.rfind(h, max(0, t - 4000), t) for h in (b"<!doctype html", b"<!DOCTYPE html"))
    end = b.find(b"</html>", t, t + 60000)
    if start < 0 or end < 0 or b"\0" in b[start:end]:
        return None
    end += len(b"</html>")
    while b[end:end + 1] == b" ":
        end += 1
    return start, end


def _sections(b) -> dict[str, tuple[int, int, int]]:
    """{tên: (địa chỉ khi nạp, cỡ trong file, vị trí trong file)} của file .dll 64 bit."""
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    n, opt = struct.unpack_from("<H", b, pe + 6)[0], struct.unpack_from("<H", b, pe + 20)[0]
    out = {}
    for i in range(n):
        o = pe + 24 + opt + 40 * i
        _, va, size, at = struct.unpack_from("<IIII", b, o + 8)
        out[bytes(b[o:o + 8]).rstrip(b"\0").decode("latin1")] = (va, size, at)
    return out


def address_edits(b) -> list[tuple[int, bytes]]:
    """Các chỗ sửa để trang chủ nằm ở chrome://no1td thay chrome://shardx. Tên mới ngắn hơn 1 chữ nên ngoài chữ còn phải
    sửa độ dài ghi trong mã lệnh; mọi chỗ dùng 2 chuỗi đó phải đúng dạng đã biết, lạ 1 chỗ là ValueError -> không sửa gì."""
    tva, tsize, tat = _sections(b)[".text"]
    rva_at, rsize, rat = _sections(b)[".rdata"]

    def text_at(pat: bytes) -> int:
        i = b.find(b"\0" + pat + b"\0", rat, rat + rsize)
        if i < 0 or b.find(b"\0" + pat + b"\0", i + 1, rat + rsize) >= 0:
            raise ValueError(f"không thấy đúng 1 chuỗi {pat.decode()}")
        return i + 1
    url, host = text_at(_OLD_URL), text_at(_OLD_HOST)
    want = {url - rat + rva_at: "url", host - rat + rva_at: "host"}
    refs: dict[str, list[int]] = {"url": [], "host": []}
    for m in re.compile(rb"[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]").finditer(b, tat, tat + tsize - 8):
        i = m.start()
        k = want.get(i - tat + tva + 7 + int.from_bytes(b[i + 3:i + 7], "little", signed=True))
        if k:
            refs[k].append(i)
    edits = [(url, HOME_URL.encode() + b"\0"), (host, b"no1td\0")]
    # lea rax,[url]; lea r,[rsp+x]; mov [r],rax; mov qword [r+8],16  -> 15
    for i in refs["url"]:
        m = re.compile(rb"\x48\x8d\x05....\x48\x8d.\x24.\x48\x89.\x48\xc7.\x08\x10\x00\x00\x00", re.S).match(b, i)
        if not m:
            raise ValueError("chỗ dùng địa chỉ trang chủ có dạng lạ")
        edits.append((m.end() - 4, b"\x0f"))
    cfg = src = 0
    for i in refs["host"]:
        # đăng ký trang: {"chrome", "shardx"} dùng chung thanh ghi r12 = 6 cho cả 2 độ dài. Viết lại đúng 30 byte đó: độ
        # dài tên ghi thẳng số 5, bù chỗ bằng "lea rbx,[rdi+16]" (cùng địa chỉ, lệnh ngắn hơn)
        m = re.compile(rb"\x48\x8d\x05....(\x48\x89\x03\x4c\x89\x63\x08\x4c\x89\x3f\x4c\x89\x67\x08"
                       rb"(\x48\x8d\xbc\x24(....))\x48\x8d\x9c\x24(....))", re.S).match(b, i)
        if m and int.from_bytes(m[4], "little") == int.from_bytes(m[3], "little") + 16:
            edits.append((m.start(1), b"\x48\x89\x03\x48\xc7\x43\x08\x05\0\0\0\x4c\x89\x3f\x4c\x89\x67\x08" + m[2]
                          + b"\x48\x8d\x5f\x10"))
            cfg += 1
            continue
        # nguồn dữ liệu của trang: std::string dựng ngay trong lệnh — byte độ dài 6, "shar", "dx"
        m = re.compile(rb"\xc6\x41\x17(\x06)\x48\x8d\x05.{20,60}?\x66\x41\xc7\x46\x04(dx)\x41\xc7\x06(shar)\x41\xc6\x46\x06\x00",
                       re.S).match(b, i - 4)
        if not m:
            raise ValueError("chỗ đăng ký trang chủ có dạng lạ")
        edits += [(m.start(1), b"\x05"), (m.start(2), b"d\0"), (m.start(3), b"no1t")]
        src += 1
    if not refs["url"] or (cfg, src) != (1, 1):
        raise ValueError(f"số chỗ dùng khác dự kiến: {len(refs['url'])} / {cfg} / {src}")
    return edits


def has_new_address(b) -> bool:
    return b.find(b"\0" + HOME_URL.encode() + b"\0") >= 0


def _brand_dll(path: Path) -> None:
    import mmap
    import shutil
    edits = []
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        at, page = find_start_page(m), home_page()
        if at and len(page) <= at[1] - at[0]:
            edits.append((at[0], page.ljust(at[1] - at[0], b" ")))
        else:
            print("Trang chủ: không thấy chỗ của trang gốc (hoặc trang mới dài quá) — giữ trang cũ", flush=True)
        if not has_new_address(m):
            try:
                edits += address_edits(m)
            except (ValueError, KeyError, struct.error) as e:
                print(f"Trang chủ: giữ địa chỉ chrome://shardx ({e})", flush=True)
    if not edits:
        return
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        shutil.copy2(path, tmp)
        with tmp.open("r+b") as f:
            for off, new in edits:
                f.seek(off)
                f.write(new)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def done(tree: Path) -> bool:
    try:
        return (tree / MARK).read_text("utf-8") == MARK_TEXT
    except OSError:
        return False


def apply(tree: Path) -> bool:
    """Đặt tên cho nhân ở thư mục `tree` (Windows). True = vừa đặt. Nhân đang chạy thì file bị khoá -> OSError: nơi gọi
    bỏ qua, lần sau làm tiếp (mỗi file thay nguyên vẹn, làm lại không sao)."""
    if sys.platform != "win32" or not (tree / "chrome.exe").exists() or done(tree):
        return False
    for p in sorted((tree / "locales").glob("*.pak")):
        new = rename_pak(p.read_bytes())
        if new is not None:
            _replace(p, new)
    _brand_dll(tree / "chrome.dll")
    _rename_exe(tree / "chrome.exe")
    (tree / MARK).write_text(MARK_TEXT, "utf-8")
    return True
