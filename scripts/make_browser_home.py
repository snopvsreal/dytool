"""Dựng dytool/browser_home.html (trang chủ chrome://no1td của no1tdBrowser; engine_brand.py ghi vào nhân).
Phông Be Vietnam Pro chỉ giữ chữ cần dùng (OFL) + icon Simple Icons (CC0). Cả trang phải ≤ ROOM byte, không JavaScript.
  uv run --no-project --isolated --with fonttools --with brotli python scripts/make_browser_home.py
Xong: tăng MARK_TEXT trong engine_brand.py, chép engine_brand.py + browser_home.html sang kho no1tdBrowser-engine."""
import base64
import io
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
ROOM = 11263
BRANDS = {
    "facebook": "M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z",
    "tiktok": "M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z",
    "youtube": "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z",
    "gmail": "M24 5.457v13.909c0 .904-.732 1.636-1.636 1.636h-3.819V11.73L12 16.64l-6.545-4.91v9.273H1.636A1.636 1.636 0 0 1 0 19.366V5.457c0-2.023 2.309-3.178 3.927-1.964L5.455 4.64 12 9.548l6.545-4.91 1.528-1.145C21.69 2.28 24 3.434 24 5.457z",
}
GROUPS = [
    ("Đăng bài", [("fb", "Facebook", "https://www.facebook.com/"), ("bs", "Business Suite", "https://business.facebook.com/latest/home"),
                  ("tt", "TikTok Studio", "https://www.tiktok.com/tiktokstudio"), ("yt", "YouTube Studio", "https://studio.youtube.com/")]),
    ("Tìm video", [("tt", "Douyin", "https://www.douyin.com/"), ("tt", "TikTok", "https://www.tiktok.com/"),
                   ("yt", "YouTube", "https://www.youtube.com/"), ("up", "TikTok Xu hướng", "https://ads.tiktok.com/business/creativecenter/inspiration/popular/hashtag/pc/vi")]),
    ("Công cụ", [("gm", "Gmail", "https://mail.google.com/"), ("tr", "Google Dịch", "https://translate.google.com/?sl=zh-CN&amp;tl=vi"),
                 ("ip", "Kiểm tra IP", "https://browserleaks.com/ip"), ("fp", "Kiểm tra vân tay", "https://www.browserscan.net/")]),
]


def brand(n):
    return f'<path d="{BRANDS[n]}"/>'


L = '<path class="l" d="%s"/>'
ICONS = {"fb": brand("facebook"), "tt": brand("tiktok"), "yt": brand("youtube"), "gm": brand("gmail"),
         "bs": L % "M3 8h18v12H3zM8 8V4h8v4M3 13h18", "up": L % "M3 17l6-6 4 4 8-9M15 6h6v6",
         "tr": L % "M3 6h11M8 3v3M12 6c-1 5-4 8-8 10M5 10c2 3 4 5 7 6M12 21l5-11 5 11M14 17h6",
         "ip": L % "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18",
         "fp": L % "M6 18c1-2 1-4 1-6a5 5 0 0 1 10 0c0 3 0 5-1 8M12 12c0 4 0 6-2 9M3 13c0-6 4-9 9-9s9 4 9 9v3"}
used = {"fb", "tt", "yt", "gm", "bs", "up", "tr", "ip", "fp"}
text = "no1tdBrowser" + "".join(g + "".join(x[1] for x in ls) for g, ls in GROUPS) + "Tìm trên Google"


def font(weight):
    f = TTFont(next((ROOT / "installer" / "fonts").glob(f"*-{weight}.ttf")))
    o = subset.Options(flavor="woff2", layout_features=["kern", "mark", "ccmp"], hinting=False, desubroutinize=True, name_IDs=[], notdef_outline=False)
    s = subset.Subsetter(o)
    s.populate(text=text)
    s.subset(f)
    f.flavor = "woff2"
    b = io.BytesIO()
    f.save(b)
    return base64.b64encode(b.getvalue()).decode()


CSS = """
@font-face{font-family:V;font-weight:500 600;src:url(data:font/woff2;base64,%s)}
:root{color-scheme:light dark;--b:#f2f3f1;--p:#fff;--l:#d5dbd8;--t:#16201c;--m:#5b6862;--a:#0f766e;--h:#0f766e14;--k:#12201e;--c:#f2f3f1;--o:#fff}
@media(prefers-color-scheme:dark){:root{--b:#111513;--p:#1c2220;--l:#36403b;--t:#ecf1ee;--m:#9aa7a1;--a:#3fb8a8;--h:#3fb8a81f;--k:#ecf1ee;--c:#12201e;--o:#06201c}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;background:var(--b);color:var(--t);font:500 15px/24px V,"Segoe UI",sans-serif}
main{width:min(840px,100%%);margin:auto;padding:32px 32px 8vh}
h1{display:flex;align-items:center;gap:16px;margin:0 0 32px;font-size:40px;line-height:48px;letter-spacing:-.02em;font-weight:500}
h1 svg{width:48px;height:48px;flex:none}
form{display:flex;height:52px;margin:0 0 40px;border:1px solid var(--l);background:var(--p)}
form:focus-within{border-color:var(--a);outline:1px solid var(--a)}
input{flex:1;min-width:0;border:0;outline:0;background:none;color:inherit;padding:0 16px;font:400 16px "Segoe UI",sans-serif}
input::placeholder{color:var(--m);opacity:1}
button{width:52px;border:0;border-radius:0;background:var(--a);color:var(--o);cursor:pointer;display:grid;place-items:center}
section{display:grid;grid-template-columns:repeat(3,1fr);border:solid var(--l);border-width:1px 0}
div+div{border-left:1px solid var(--l)}
div{padding:16px 0}
h2{margin:0 0 8px;padding:0 16px;font-size:13px;line-height:20px;font-weight:500;color:var(--m)}
a{display:flex;align-items:center;gap:12px;height:40px;padding:0 16px;color:inherit;text-decoration:none;white-space:nowrap}
a svg,button svg{width:18px;height:18px;flex:none;fill:currentColor}
a svg{color:var(--m)}
a:hover{background:var(--h)}a:hover svg{color:var(--a)}
:is(a,button):focus-visible{outline:2px solid var(--a);outline-offset:-2px}button:focus-visible{outline-color:var(--o);outline-offset:-5px}
.l{fill:none;stroke:currentColor;stroke-width:2}
@media(max-width:640px){main{padding:24px 16px}section{grid-template-columns:1fr}div+div{border-left:0;border-top:1px solid var(--l)}}
"""
MARK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="var(--k)" d="M0 0h16v16H0z"/><path fill="var(--c)" d="M8 3h2.6v10H8z"/><path fill="#3fb8a8" d="M7.3 3v4.6H3.8z"/></svg>'


def build(w):
    css = (CSS % font(w)).replace("\n", "")
    syms = "".join(f'<symbol id="{k}" viewBox="0 0 24 24">{ICONS[k]}</symbol>' for k in sorted(used))
    cols = "".join(f"<div><h2>{g}</h2>" + "".join(f'<a href="{u}"><svg aria-hidden="true"><use href="#{i}"/></svg>{n}</a>' for i, n, u in ls) + "</div>"
                   for g, ls in GROUPS)
    return ('<!doctype html><!--no1td--><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>Trang chủ</title><style>{css}</style></head><body><svg width="0" height="0" style="position:absolute">{syms}</svg><main>'
            f'<h1>{MARK}no1tdBrowser</h1><form action="https://www.google.com/search"><input name="q" type="search" autocomplete="off" '
            'aria-label="Tìm trên Google" placeholder="Tìm trên Google"><button aria-label="Tìm"><svg viewBox="0 0 24 24" aria-hidden="true">'
            f'<path class="l" d="M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L21 21"/></svg></button></form><section>{cols}</section></main></body></html>')


html = build("Medium").encode("utf-8")
assert len(html) <= ROOM, f"trang dài {len(html)} byte, chỉ có chỗ cho {ROOM}"
(ROOT / "dytool" / "browser_home.html").write_bytes(html)
print(f"dytool/browser_home.html: {len(html)} / {ROOM} byte")
