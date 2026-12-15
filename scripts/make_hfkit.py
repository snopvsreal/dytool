"""Đóng gói bộ thành phần HyperFrames cho dytool (dytool/made/kit.py) vào dytool/assets/hfkit/.

  uv run --no-sync python scripts/make_hfkit.py            # tải các thành phần trong kit.KIT bằng CLI HyperFrames đã ghim

Thành phần lấy từ registry của HyperFrames (github.com/heygen-com/hyperframes/registry, Apache-2.0) qua `hyperframes add` của
bản CLI dytool ghim (tools/hyperframes) -> cùng bản với runtime dựng video. Vá mỗi file:
  - bỏ thẻ <script src=…cdn…gsap…>: trang của dytool đã nạp GSAP (bản đóng gói, không mạng)
  - lớp .clip bên trong đặt cứng thời lượng mẫu (3 s, 3,5 s…) -> 600: thành phần sống đúng data-duration mà dytool gắn
Thành phần dùng file phụ (assets/…: phông, ảnh) bị bỏ qua — chỉ đóng gói file .html tự chứa."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dytool.made import hyper, kit  # noqa: E402


def patch(src: str) -> str:
    src = re.sub(r'\s*<script src="https://cdn\.jsdelivr\.net/npm/gsap[^"]*"></script>', "", src)
    return re.sub(r'(class="[^"]*\bclip\b[^"]*"[^>]*?)data-duration="[\d.]+"', r'\1data-duration="600"', src)


def main() -> None:
    names = sys.argv[1:] or list(kit.KIT)
    bad = [n for n in names if n not in kit.KIT or not kit.NAME.fullmatch(n)]
    if bad:
        raise SystemExit(f"không có trong kit.KIT: {bad}")
    with tempfile.TemporaryDirectory(prefix="hfkit-") as t:
        pack(names, Path(t))


def pack(names: list[str], tmp: Path) -> None:
    (tmp / "hyperframes.json").write_text("{}")
    env = dict(os.environ, PATH=str(ROOT / "tools" / "node") + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run(["node", str(hyper.CLI), "add", *names, "--dir", str(tmp), "--json", "--no-clipboard"],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    if r.returncode:
        raise SystemExit(r.stdout[-800:] + r.stderr[-800:])
    kit.DIR.mkdir(parents=True, exist_ok=True)
    ok = []
    for n in names:
        f = tmp / "compositions" / "components" / f"{n}.html"
        if not f.is_file():
            print("không có", n)
            continue
        src = f.read_text("utf-8")
        if re.search(r"""(?:\b(?:src|href|poster)\s*=\s*|url\()\s*["']?(?:\./)?assets/""", src):
            print("bỏ (cần file phụ)", n)
            continue
        (kit.DIR / f.name).write_text(patch(src), "utf-8")
        ok.append(n)
    (kit.DIR / "NOTICE.txt").write_text(
        "Các file .html trong thư mục này lấy từ registry của HyperFrames (https://github.com/heygen-com/hyperframes, thư mục registry/),\n"
        f"bản CLI {hyper.VERSION}, giấy phép Apache License 2.0 (https://www.apache.org/licenses/LICENSE-2.0).\n"
        "dytool đã sửa: bỏ thẻ nạp GSAP qua mạng, nới thời lượng đặt cứng của lớp .clip bên trong (scripts/make_hfkit.py).\n", "utf-8")
    print(f"{len(ok)} thành phần -> {kit.DIR}")


if __name__ == "__main__":
    main()
