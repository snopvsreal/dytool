"""Tìm trong trang của trình duyệt trong khung (người dùng 2026-12-15: "không bật hộp gốc lên") — dytool tự tìm, không mở thanh tìm của nhân.

Script chạy trong "thế giới riêng" của CDP (Page.createIsolatedWorld): biến của nó trang web không đọc được; CHỈ chạy khi người dùng mở tìm.
Tô vàng bằng CSS Highlight (không thêm thẻ nào vào trang), màu đặt bằng bảng kiểu của DevTools; đóng tìm là gỡ hết.
Gõ không dấu thì bỏ qua dấu ("quyen" ra "quyền"); gõ có dấu thì phải đúng dấu.
"""
from __future__ import annotations

import json
import re
import urllib.parse

CSS = ("::highlight(dy-find){background-color:#fde68a;color:#1c1917}"
       "::highlight(dy-find-on){background-color:#f59e0b;color:#1c1917}")

JS = r"""(() => {
  const F = { q: '', R: [], i: -1 }, MAX = 2000, memo = new Map();
  const fold = (c) => { let f = memo.get(c); if (f === undefined) { f = c === 'đ' || c === 'Đ' ? 'd' : /\s/.test(c) ? ' ' : (c.normalize('NFD')[0] || c).toLowerCase()[0] || c; memo.set(c, f); } return f; };
  const low = (c) => /\s/.test(c) ? ' ' : c.toLowerCase()[0] || c;
  const conv = (s, g) => { let o = ''; for (let k = 0; k < s.length; k++) o += g(s[k]); return o; };
  const inline = new Set(['inline', 'contents', 'inline-flex', 'inline-grid']);
  const block = (e) => { while (e && e.parentElement && inline.has(getComputedStyle(e).display)) e = e.parentElement; return e; };
  const collect = () => {
    const out = []; let n = 0, last = null;
    const walk = (root) => {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, { acceptNode: (x) => {
        if (x.nodeType === 3) return x.data ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
        if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|TEXTAREA|SELECT|IFRAME|svg)$/.test(x.tagName) || !x.checkVisibility({ visibilityProperty: false })) return NodeFilter.FILTER_REJECT;
        return NodeFilter.FILTER_ACCEPT; } });
      for (let x = w.nextNode(); x && n < 4e6; x = w.nextNode()) {
        if (x.nodeType === 1) { if (x.shadowRoot) walk(x.shadowRoot); if (x.tagName === 'BR') last = null; continue; }
        const b = block(x.parentElement || x.parentNode.host);
        out.push({ x, b: b !== last }); last = b; n += x.data.length;
      }
    };
    if (document.body) walk(document.body);
    return out;
  };
  const search = (q) => {
    const exact = /[^\x00-\x7f]/.test(q), g = exact ? low : fold, want = conv(q.normalize('NFC'), g), R = [];
    if (!want) return R;
    const T = collect(), at = []; let s = '';
    for (const t of T) { if (t.b) s += '\n'; at.push(s.length); s += conv(t.x.data, g); }
    const pos = (p) => { let a = 0, b = at.length - 1; while (a < b) { const m = (a + b + 1) >> 1; if (at[m] <= p) a = m; else b = m - 1; } return [T[a].x, p - at[a]]; };
    for (let p = s.indexOf(want); p >= 0 && R.length < MAX; p = s.indexOf(want, p + want.length)) {
      const r = new Range(), [x, a] = pos(p), [y, b] = pos(p + want.length - 1);
      r.setStart(x, a); r.setEnd(y, b + 1);
      if (getComputedStyle(x.parentElement || x.parentNode.host).visibility === 'visible') R.push(r);
    }
    return R;
  };
  const paint = () => {
    CSS.highlights.delete('dy-find'); CSS.highlights.delete('dy-find-on');
    if (!F.R.length) return;
    CSS.highlights.set('dy-find', new Highlight(...F.R));
    const on = new Highlight(F.R[F.i]); on.priority = 1; CSS.highlights.set('dy-find-on', on);
  };
  const show = () => {
    const r = F.R[F.i]; if (!r) return;
    const out = () => { const b = r.getBoundingClientRect(); return b.top < 60 || b.bottom > innerHeight - 20 || b.left < 0 || b.right > innerWidth; };
    if (out()) (r.startContainer.parentElement || r.startContainer.parentNode.host)?.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
    if (out()) { const b = r.getBoundingClientRect(); scrollBy({ top: b.top - innerHeight / 2, behavior: 'instant' }); }
  };
  const tell = () => JSON.stringify({ n: F.R.length, i: F.R.length ? F.i + 1 : 0, more: F.R.length >= MAX });
  F.run = (q) => {
    const keep = F.R[F.i] && F.R[F.i].startContainer.isConnected ? F.R[F.i].getBoundingClientRect().top : 0;
    F.q = q; F.R = q ? search(q) : [];
    F.i = Math.max(0, F.R.findIndex((r) => r.getBoundingClientRect().top >= keep - 2)); paint(); show(); return tell();
  };
  F.go = (d) => {
    if (F.R.some((r) => !r.startContainer.isConnected || r.collapsed)) { const j = F.i; F.R = search(F.q); F.i = Math.min(j, F.R.length - 1); }
    if (F.R.length) F.i = (F.i + d + F.R.length) % F.R.length;
    paint(); show(); return tell();
  };
  F.stop = () => { F.R = []; paint(); return '{}'; };
  globalThis.__f = F;
})()"""

# trang tự có tìm riêng bằng Ctrl+F, hoặc trang không đọc chữ được từ ngoài (PDF) -> để Ctrl+F đi thẳng vào trang
_OWN = re.compile(r"(^|\.)(docs\.google\.com|figma\.com|canva\.com|github\.dev|vscode\.dev|officeapps\.live\.com|excel\.cloud\.microsoft|word\.cloud\.microsoft)\Z")


def leave_to_page(url: str) -> bool:
    u = urllib.parse.urlparse(url or "")
    return bool(_OWN.search(u.hostname or "")) or u.path.lower().endswith(".pdf")


class Finder:
    """1 tab của khung. cdp: browser_view._CDP."""

    def __init__(self, cdp):
        self.cdp, self.at, self.ctx, self.sheet = cdp, None, 0, None

    async def _ready(self, sid: str) -> None:
        frame = (await self.cdp.send("Page.getFrameTree", sid=sid, reply=True))["frameTree"]["frame"]
        key = (sid, frame["id"], frame.get("loaderId"))
        if self.at == key:
            return
        self.ctx = (await self.cdp.send("Page.createIsolatedWorld", {"frameId": frame["id"], "worldName": "dy"}, sid=sid, reply=True))["executionContextId"]
        await self.cdp.send("DOM.enable", sid=sid, reply=True)
        await self.cdp.send("CSS.enable", sid=sid, reply=True)
        sh = (await self.cdp.send("CSS.createStyleSheet", {"frameId": frame["id"]}, sid=sid, reply=True))["styleSheetId"]
        await self.cdp.send("CSS.setStyleSheetText", {"styleSheetId": sh, "text": CSS}, sid=sid, reply=True)
        await self._eval(sid, JS)
        self.at = key

    async def _eval(self, sid: str, expr: str):
        r = await self.cdp.send("Runtime.evaluate", {"expression": expr, "contextId": self.ctx, "returnByValue": True}, sid=sid, reply=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(str((r["exceptionDetails"].get("exception") or {}).get("description") or r["exceptionDetails"])[:300])
        return (r.get("result") or {}).get("value")

    async def do(self, sid: str, act: str, q: str = "") -> dict | None:
        """act: run (tìm q) / next / prev / close -> {n, i, more}; None = không tìm được ở trang này."""
        for again in (True, False):
            try:
                if act == "close":
                    if self.at and self.at[0] == sid:
                        await self._eval(sid, "globalThis.__f && __f.stop()")
                        await self.cdp.send("CSS.disable", sid=sid)
                        await self.cdp.send("DOM.disable", sid=sid)
                    self.at = None
                    return None
                await self._ready(sid)
                expr = f"__f.run({json.dumps(q[:500])})" if act == "run" else f"__f.go({1 if act == 'next' else -1})"
                return json.loads(await self._eval(sid, expr))
            except Exception as e:      # noqa: BLE001 — trang vừa tải lại giữa chừng: dựng lại 1 lần
                self.at = None
                if not again or act == "close":
                    if act != "close":
                        print("Tìm trong trang:", e, flush=True)
                    return None
        return None
