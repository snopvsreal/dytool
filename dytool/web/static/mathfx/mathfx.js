/* mathfx — bộ biến hình công thức cho video toán (dytool Create).
 *
 * Độc lập: chỉ cần katex.min.js + katex.min.css + mathfx.css (không htmx, không app.css, không gọi máy chủ).
 * Classic script (không ES module) để chạy được cả qua file:// khi Playwright chụp khung (P1.2).
 *
 *   const st = await MathFX.create(hostEl, scene, {transparent: false});
 *   st.seek(t)            // vẽ đúng khung ở giây t — TẤT ĐỊNH: cùng t luôn ra cùng hình (không CSS transition)
 *   st.duration           // giây
 *   st.moving(t)          // true nếu khung t đang có chuyển động (P1.2: khung đứng yên dùng lại ảnh cũ)
 *   st.timing             // [{id, at, dur, hold}] mốc từng trạng thái
 *
 * scene (đã biên dịch):
 *   {w: 1080, h: 1920, size: 104, pin: {prompt, tex}, states: [
 *     {id, at?, dur?, hold?, label?, lines: [{kind: "main"|"aside", tone?: "ink"|"muted"|"accent"|"bad",
 *        tokens: [{id, tex, role?: "ord"|"bin"|"rel"|"open"|"close", color?, from?: [id…], fx?: "flip"}]}],
 *      cancel?: [id…], emph?: [id…], strike?: [chỉ số dòng], stamp?: {text, line}}]}
 *
 * Quy tắc chuyển trạng thái k-1 -> k (FLIP trên CẶP nguồn -> đích):
 *   - id có ở cả 2 trạng thái: trượt (vượt xa qua dấu = thì đi vòng cung); tex đổi -> hoà hình (morph).
 *   - from: [nguồn…]: đích mọc từ vị trí nguồn. Nguồn KHÔNG còn ở trạng thái mới = bay vào đích rồi tan (merge /
 *     absorb); nguồn còn giữ lại = bản sao bay đi (clone). 1 nguồn cho nhiều đích = clone nhiều lần.
 *   - không id, không from: hiện ra (nảy nhẹ). Mảnh cũ không ai dùng: mờ đi; trong cancel: gạch chéo rồi mờ.
 * Vị trí từng mảnh đo bằng KaTeX dàn CẢ DÒNG (giữ khoảng cách toán tử: role bin / rel bọc \mathbin / \mathrel),
 * mỗi mảnh bọc \htmlId; dòng quá rộng tự thu nhỏ cho vừa khung TRƯỚC khi đo.
 */
(function (root) {
  "use strict";

  var COLORS = {ink: "#ECEDEF", muted: "#8E949C", accent: "#FFD54A", bad: "#FF6B6B", good: "#7BE3A0"};
  var DEF = {dur: 0.9, hold: 1.1, first: 0.5, tail: 1.2};

  // ------------------------------------------------------------------ tiện ích

  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function lerp(a, b, p) { return a + (b - a) * p; }
  function easeIO(p) { p = clamp(p, 0, 1); return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; }
  function easeOut(p) { p = clamp(p, 0, 1); return 1 - Math.pow(1 - p, 3); }
  function backOut(p) { p = clamp(p, 0, 1) - 1; return 1 + 2.4 * p * p * p + 1.4 * p * p; }
  function seg(t, a, b) { return b <= a ? (t >= b ? 1 : 0) : clamp((t - a) / (b - a), 0, 1); }
  function rgb(c) {
    c = COLORS[c] || c || COLORS.ink;
    c = c.replace("#", "");
    return [parseInt(c.slice(0, 2), 16), parseInt(c.slice(2, 4), 16), parseInt(c.slice(4, 6), 16)];
  }
  function mixc(a, b, p) {
    return "rgb(" + Math.round(lerp(a[0], b[0], p)) + "," + Math.round(lerp(a[1], b[1], p)) + "," +
      Math.round(lerp(a[2], b[2], p)) + ")";
  }
  function esc(s) { return String(s).replace(/[^A-Za-z0-9_-]/g, "_"); }
  // hộp thật của 1 nút KaTeX: hợp hộp của nó và mọi con có kích thước (span inline bọc phân số / mũ chỉ cao bằng
  // dòng chữ, phần thò lên / xuống nằm ngoài)
  function inkRect(n) {
    var r = n.getBoundingClientRect();
    var L = r.left, T = r.top, R = r.right, B = r.bottom;
    var all = n.querySelectorAll("*");
    for (var i = 0; i < all.length; i++) {
      var c = all[i];
      if (c.classList.contains("katex-strut") || c.classList.contains("strut") || c.classList.contains("vlist-s")) continue;
      var q = c.getBoundingClientRect();
      if (q.width < 0.5 || q.height < 0.5) continue;
      var drawn = c.classList.contains("frac-line") || c.classList.contains("hline") || c.tagName === "svg" ||
        c.tagName === "path";
      if (!drawn && c.childElementCount === 0 && !(c.textContent || "").trim()) continue;
      L = Math.min(L, q.left); T = Math.min(T, q.top); R = Math.max(R, q.right); B = Math.max(B, q.bottom);
    }
    return {left: L, top: T, right: R, bottom: B, width: R - L, height: B - T};
  }

  var KOPTS = {
    throwOnError: false, strict: "ignore", output: "html",
    trust: function (ctx) { return ctx.command === "\\htmlId" || ctx.command === "\\htmlClass"; }
  };
  var WRAP = {bin: "\\mathbin", rel: "\\mathrel", open: "\\mathopen", close: "\\mathclose", op: "\\mathop",
    punct: "\\mathpunct", ord: ""};

  function lineTex(tokens, pfx) {
    return "\\displaystyle " + tokens.map(function (k) {
      // phân thức: mảnh thô "\frac{" "}{" "}" ghép thẳng (không id, không đo); thanh phân số = mảnh "lap" (\frac rỗng
      // chồng lên phân số thật, rộng đúng bằng nó) — tử / mẫu vẫn là mảnh riêng, giữ id qua các bước
      if (k.role === "raw") return k.tex;
      var inner = "\\htmlId{" + pfx + esc(k.id) + "}{" + k.tex + "}";
      if (k.role === "lap") return "\\mathrlap{" + inner + "}";
      var w = WRAP[k.role || "ord"] || "";
      return w ? w + "{" + inner + "}" : "{" + inner + "}";
    }).join(" ");
  }

  // ------------------------------------------------------------------ dàn trang + đo

  function Stage(host, scene, opts) {
    this.host = host;
    this.sc = scene;
    this.o = opts || {};
    this.W = scene.w || 1080;
    this.H = scene.h || 1920;
    this.size = scene.size || 104;
    this.els = [];       // {node, frames, pulses, kind}
    this.bars = [];      // gạch chéo / gạch dòng
    this.texts = [];     // nhãn, dấu "SAI"
    this.motion = [];    // [a, b] khoảng có chuyển động
  }

  Stage.prototype.build = function () {
    var self = this, sc = this.sc;
    var st = document.createElement("div");
    st.className = "mfx-stage" + (this.o.transparent ? " mfx-clear" : "");
    st.style.width = this.W + "px";
    st.style.height = this.H + "px";
    st.style.fontSize = this.size + "px";
    this.host.appendChild(st);
    this.stage = st;
    this.layer = document.createElement("div");
    this.layer.className = "mfx-layer";
    st.appendChild(this.layer);

    // vùng đo: gắn thẳng vào body (không chịu transform thu phóng của trang thử)
    var meas = document.createElement("div");
    meas.className = "mfx-measure";
    meas.style.fontSize = this.size + "px";
    meas.style.width = this.W + "px";
    document.body.appendChild(meas);
    this.meas = meas;

    // bố cục cố định (tỉ lệ theo khung, đổi 16:9 sau chỉ cần đổi các số này)
    var L = this.L = Object.assign({
      pinTop: 0.105, pinBottom: 0.2, label: 0.27, main: 0.46, padX: 0.07, asideGap: 0.05, asideScale: 0.72
    }, sc.layout || {});
    this.pin();
    if (sc.watermark) {                // watermark: chữ xám nhỏ góc phải trên (như Toán tư duy), đứng yên suốt video
      var wm = document.createElement("div");
      wm.className = "mfx-wm";
      wm.textContent = String(sc.watermark).slice(0, 60);
      st.appendChild(wm);
    }
    this.timing = this.schedule();
    // cỡ chung cả cảnh: phóng dòng chính dài nhất cho gần kín bề ngang (tối đa maxScale), mọi trạng thái cùng cỡ —
    // công thức không phình / co theo từng bước; dòng nào vẫn tràn thì riêng dòng đó thu nhỏ (measureState)
    var widest = 1;
    sc.states.forEach(function (s, k) {
      s.lines.forEach(function (ln, li) {
        if (ln.kind !== "aside") widest = Math.max(widest, self.lineRows(ln, k, li).w);
      });
    });
    var avail = this.W * (1 - 2 * L.padX);
    this.fit = clamp(avail * (L.fill || 0.9) / widest, 1, sc.maxScale || 1.9);
    var prev = null;
    this.states = sc.states.map(function (s, k) {
      var lay = self.measureState(s, k);
      return lay;
    });
    // trạng thái -> phần tử + khung chuyển động
    this.tracks = {};          // id mảnh đang sống -> phần tử
    for (var k = 0; k < this.states.length; k++) {
      this.transition(k > 0 ? this.states[k - 1] : null, this.states[k], this.timing[k], k);
    }
    // nhãn
    this.cdPlan();
    this.nlPlan();
    this.labels();
    this.cdNodes();
    this.nlNodes();
    document.body.removeChild(meas);
    var last = this.timing[this.timing.length - 1];
    this.duration = last.at + last.dur + (sc.states[sc.states.length - 1].hold || DEF.tail);
  };

  Stage.prototype.schedule = function () {
    var t = this.sc.first != null ? this.sc.first : DEF.first;
    return this.sc.states.map(function (s, k) {
      var at = s.at != null ? s.at : t;
      var dur = s.dur != null ? s.dur : DEF.dur;
      var hold = s.hold != null ? s.hold : DEF.hold;
      t = at + dur + hold;
      return {id: s.id, at: at, dur: dur, hold: hold};
    });
  };

  Stage.prototype.pin = function () {
    var p = this.sc.pin;
    if (!p) return;
    var box = document.createElement("div");
    box.className = "mfx-pin";
    box.style.top = (this.L.pinTop * this.H) + "px";
    box.style.height = ((this.L.pinBottom - this.L.pinTop) * this.H) + "px";
    if (p.prompt) {
      var pr = document.createElement("div");
      pr.className = "mfx-pin-prompt";
      pr.textContent = p.prompt;
      box.appendChild(pr);
    }
    if (p.tex) {
      var tx = document.createElement("div");
      tx.className = "mfx-pin-tex";
      tx.innerHTML = katex.renderToString("\\displaystyle " + p.tex, KOPTS);
      box.appendChild(tx);
    }
    this.stage.appendChild(box);
    this.pinBox = box;
    // vừa ngang: thu nhỏ nếu tràn
    var maxW = this.W * (1 - 2 * this.L.padX);
    var tx2 = box.querySelector(".mfx-pin-tex");
    if (tx2) {
      this.meas.innerHTML = "";
      var m = tx2.cloneNode(true);
      m.style.fontSize = "0.6em";
      this.meas.appendChild(m);
      var rk = m.querySelector(".katex").getBoundingClientRect();
      var f = Math.min(1, maxW / Math.max(rk.width, 1));
      // vừa dọc: phân thức cao không được đè vạch kẻ dưới đề ghim
      var pr2 = box.querySelector(".mfx-pin-prompt");
      var availH = (this.L.pinBottom - this.L.pinTop) * this.H - (pr2 ? pr2.getBoundingClientRect().height : 0) - 14;
      f = Math.min(f, availH / Math.max(rk.height, 1));
      tx2.style.fontSize = (0.6 * f) + "em";
    }
  };

  // 1 hàng KaTeX: kích thước + hộp từng mảnh (toạ độ trong hàng, cỡ chữ gốc)
  Stage.prototype.row = function (tokens, pfx) {
    this.meas.innerHTML = "";
    var box = document.createElement("div");
    box.className = "mfx-line";
    box.innerHTML = katex.renderToString(lineTex(tokens, pfx), KOPTS);
    this.meas.appendChild(box);
    var kx = box.querySelector(".katex-html") || box;
    var b = kx.getBoundingClientRect();
    // hộp hàng = hợp của hộp KaTeX và hộp mọi mảnh (phân số thò lên / xuống ngoài hộp dòng inline)
    var lr = {left: b.left, top: b.top, right: b.right, bottom: b.bottom};
    var raw = {};
    tokens.forEach(function (tk) {
      var n = document.getElementById(pfx + esc(tk.id));
      if (!n) return;
      var r = inkRect(n);
      raw[tk.id] = r;
      lr.left = Math.min(lr.left, r.left); lr.top = Math.min(lr.top, r.top);
      lr.right = Math.max(lr.right, r.right); lr.bottom = Math.max(lr.bottom, r.bottom);
    });
    var rects = {};
    Object.keys(raw).forEach(function (id) {
      var r = raw[id];
      rects[id] = {x: r.left - lr.left, y: r.top - lr.top, w: r.width, h: r.height};
    });
    return {w: lr.right - lr.left, h: lr.bottom - lr.top, rects: rects, tokens: tokens};
  };

  // 1 dòng = 1 hàng, hoặc 2 hàng tách ở dấu quan hệ (=, <…) khi cả dòng phải thu nhỏ quá nhiều mới vừa khung
  // (phương trình dài trên khung dọc 9:16: thu nhỏ thì chữ bé tí — xuống dòng ở dấu = dễ đọc hơn).
  Stage.prototype.lineRows = function (ln, k, li) {
    var key = k + "-" + li;
    this._rows = this._rows || {};
    if (this._rows[key]) return this._rows[key];
    var pfx = "mfx-m" + k + "-" + li + "-";
    var one = this.row(ln.tokens, pfx);
    var avail = this.W * (1 - 2 * this.L.padX);
    var out = {rows: [one], w: one.w, gap: 0};
    var cut = -1;
    for (var i = 1; i < ln.tokens.length; i++) if (ln.tokens[i].role === "rel") { cut = i; break; }
    if (ln.kind !== "aside" && cut > 0 && one.w * (this.L.minScale || 0.8) > avail) {
      var r1 = this.row(ln.tokens.slice(0, cut), pfx), r2 = this.row(ln.tokens.slice(cut), pfx);
      out = {rows: [r1, r2], w: Math.max(r1.w, r2.w), gap: 0.35};
    }
    this._rows[key] = out;
    return out;
  };

  // Đo 1 trạng thái: hộp từng mảnh trên sân khấu; dòng rộng hơn khung -> hệ số thu nhỏ (trước khi tính FLIP).
  Stage.prototype.measureState = function (s, k) {
    var self = this, maxW = this.W * (1 - 2 * this.L.padX);
    var out = {lines: [], tok: {}, src: s};
    var y = this.L.main * this.H;
    var below = null;
    s.lines.forEach(function (ln, li) {
      var R = self.lineRows(ln, k, li);
      var aside = ln.kind === "aside";
      var base = self.fit * (aside ? self.L.asideScale : 1);
      var sc = Math.min(base, maxW / Math.max(R.w, 1));
      var gap = R.gap * self.size * sc;
      var h = R.rows.reduce(function (a, r) { return a + r.h * sc; }, 0) + gap * (R.rows.length - 1);
      var top = aside ? (below != null ? below : y) + self.L.asideGap * self.H : y - h / 2;
      below = top + h;
      var tone = ln.tone || (aside ? "muted" : "ink");
      var w = R.w * sc;
      var info = {left: (self.W - w) / 2, top: top, w: w, h: h, scale: sc, kind: ln.kind || "main", tone: tone, ids: []};
      var ry = top;
      R.rows.forEach(function (row) {
        var left = (self.W - row.w * sc) / 2;
        row.tokens.forEach(function (tk) {
          var r = row.rects[tk.id];
          if (!r) return;
          var rc = {x: left + r.x * sc, y: ry + r.y * sc, w: r.w * sc, h: r.h * sc, s: sc, line: li, tk: tk,
            color: tk.color || tone};
          rc.cx = rc.x + rc.w / 2;
          rc.cy = rc.y + rc.h / 2;
          if (s.emph && s.emph.indexOf(tk.id) >= 0) rc.color = "accent";
          out.tok[tk.id] = rc;
          info.ids.push(tk.id);
        });
        ry += row.h * sc + gap;
      });
      out.lines.push(info);
    });
    return out;
  };

  // Phần tử 1 mảnh: KaTeX của riêng mảnh đó, đo độ lệch của hộp mảnh trong phần tử (căn theo TÂM khi đặt).
  Stage.prototype.makeTok = function (tex) {
    var node = document.createElement("div");
    node.className = "mfx-tok";
    var id = "mfx-solo-" + (this._n = (this._n || 0) + 1);
    node.innerHTML = katex.renderToString("\\displaystyle \\htmlId{" + id + "}{" + tex + "}", KOPTS);
    this.meas.innerHTML = "";
    this.meas.appendChild(node);
    var nr = node.getBoundingClientRect();
    var ir = inkRect(document.getElementById(id));
    var el = {node: node, frames: [], pulses: [], ox: ir.left - nr.left + ir.width / 2, oy: ir.top - nr.top + ir.height / 2,
      bw: ir.width, bh: ir.height, tex: tex};
    this.meas.removeChild(node);
    node.removeAttribute("id");
    this.layer.appendChild(node);
    this.els.push(el);
    return el;
  };

  // khung: {t0, t1, a: {cx, cy, s, o, c, sy}, b: {…}, ease, arc}
  function pose(rc, o, c) { return {cx: rc.cx, cy: rc.cy, s: rc.s, o: o, c: rgb(c || rc.color), sy: 1}; }
  function sizedTo(el, rc, ref) {
    // tỉ lệ để phần tử el nằm GỌN trong hộp ref (khi mọc từ / bay vào mảnh khác cỡ): lấy tỉ lệ nhỏ hơn của bề
    // ngang / bề cao — theo bề cao thì số 25 bay vào phân số cao gấp đôi sẽ phình to gấp đôi (đã gặp)
    var r = ref || rc;
    return Math.min(r.h / Math.max(el.bh, 1), r.w / Math.max(el.bw, 1));
  }
  function addFrame(el, f) { el.frames.push(f); }

  Stage.prototype.transition = function (P, C, tm, k) {
    var self = this, t0 = tm.at, dur = tm.dur;
    var s = C.src;
    var used = {};            // nguồn đã giao phần tử của chính nó cho 1 đích
    var keepC = C.tok;
    var targets = Object.keys(keepC).map(function (id) { return keepC[id]; });
    targets.sort(function (a, b) { return a.line - b.line || a.x - b.x; });
    var n = targets.length;
    var stag = Math.min(0.035, (dur * 0.3) / Math.max(n, 1));
    var mdur = dur - stag * Math.max(n - 1, 0);
    this.motion.push([t0, t0 + dur]);
    var newTracks = {};

    targets.forEach(function (R, i) {
      var tk = R.tk, a = t0 + stag * i, b = a + mdur;
      var prevR = P && P.tok[tk.id];
      var el;
      if (prevR) {
        var old = self.tracks[tk.id];
        if (old && old.tex === tk.tex && tk.fx !== "flip") {
          el = old;
          var dx = R.cx - prevR.cx;
          var arc = (Math.abs(dx) > self.W * 0.18 && R.line === prevR.line) ? -Math.min(170, Math.abs(dx) * 0.32) : 0;
          addFrame(el, {t0: a, t1: b, a: pose(prevR, 1), b: pose(R, 1), arc: arc, scaleA: prevR.s, scaleB: R.s});
        } else {
          // cùng id, đổi chữ: hoà hình / lật (dấu đổi)
          el = self.makeTok(tk.tex);
          var g = old;
          var arc2 = Math.abs(R.cx - prevR.cx) > self.W * 0.18 ? -Math.min(170, Math.abs(R.cx - prevR.cx) * 0.32) : 0;
          if (tk.fx === "flip") {
            addFrame(el, {t0: a, t1: b, a: pose(prevR, 0), b: pose(R, 1), arc: arc2, flip: 1});
            if (g) addFrame(g, {t0: a, t1: b, a: pose(prevR, 1), b: Object.assign(pose(R, 0, prevR.color), {s: sizedTo(g, R)}),
              arc: arc2, flip: -1});
          } else {
            addFrame(el, {t0: a, t1: b, a: Object.assign(pose(prevR, 0), {s: sizedTo(el, prevR)}), b: pose(R, 1), arc: arc2,
              fadeIn: [0.25, 0.85]});
            if (g) addFrame(g, {t0: a, t1: b, a: pose(prevR, 1), b: Object.assign(pose(R, 0, prevR.color), {s: sizedTo(g, R)}),
              arc: arc2, fadeOut: [0.25, 0.85]});
          }
          if (g) g.dead = true;
          // điểm nhấn: dấu vừa đổi loé màu nhấn
          el.pulses.push([a + mdur * 0.4, a + mdur + 0.35, "accent"]);
        }
      } else if (tk.from && tk.from.length && P) {
        el = self.makeTok(tk.tex);
        var srcs = tk.from.map(function (sid) { return P.tok[sid] ? sid : null; }).filter(Boolean);
        var S0 = P.tok[srcs[0]];
        var same = srcs.length === 1 && self.tracks[srcs[0]] && self.tracks[srcs[0]].tex === tk.tex;
        var startS = sizedTo(el, S0);
        var dx3 = R.cx - S0.cx;
        var arc3 = Math.abs(dx3) > self.W * 0.18 && R.line === S0.line ? -Math.min(170, Math.abs(dx3) * 0.32) : 0;
        addFrame(el, {t0: a, t1: b, a: Object.assign(pose(S0, same ? 1 : 0), {s: startS}), b: pose(R, 1), arc: arc3,
          fadeIn: same ? [0, 0.25] : [0.25, 0.85]});
        srcs.forEach(function (sid) {
          var SR = P.tok[sid];
          var kept = !!keepC[sid];
          var src = self.tracks[sid];
          var ghost;
          if (!kept && src && !used[sid]) {          // nguồn bị "tiêu thụ": chính nó bay vào đích rồi tan
            used[sid] = true;
            ghost = src;
            ghost.dead = true;
          } else if (same && sid === srcs[0]) {
            return;                                  // bản sao y hệt: đích tự bay, không cần bóng
          } else {
            ghost = self.makeTok(SR.tk.tex);         // nguồn còn giữ (clone) / đã giao cho đích khác: bóng
            ghost.dead = true;
          }
          addFrame(ghost, {t0: a, t1: b, a: pose(SR, 1), b: Object.assign(pose(R, 0, SR.color), {s: sizedTo(ghost, R)}),
            arc: arc3, fadeOut: same && sid === srcs[0] ? null : (srcs.length > 2 ? [0.1, 0.55] : [0.3, 0.85])});
        });
      } else {
        el = self.makeTok(tk.tex);                   // mảnh mới: nảy lên tại chỗ
        var aa = k === 0 ? a : a + mdur * 0.35;
        addFrame(el, {t0: aa, t1: aa + Math.max(0.35, (b - aa)), a: Object.assign(pose(R, 0), {s: R.s * 0.55}), b: pose(R, 1),
          pop: true});
      }
      if (s.emph && s.emph.indexOf(tk.id) >= 0 && !(prevR && P.src.emph && P.src.emph.indexOf(tk.id) >= 0)) {
        el.pulses.push([a + mdur * 0.5, a + mdur + 0.45, null]);
      }
      newTracks[tk.id] = el;
    });

    // mảnh cũ không còn, không ai dùng làm nguồn: mờ đi (hoặc gạch chéo trước nếu nằm trong cancel)
    if (P) {
      Object.keys(P.tok).forEach(function (id) {
        if (keepC[id] || used[id]) return;
        var el = self.tracks[id];
        if (!el || el.dead) return;
        var R = P.tok[id];
        var cancel = s.cancel && s.cancel.indexOf(id) >= 0;
        if (cancel) {
          self.bars.push({x: R.x - R.w * 0.08, y: R.cy, w: R.w * 1.16, rot: -18, t0: t0, t1: t0 + dur * 0.4,
            gone: [t0 + dur * 0.45, t0 + dur * 0.9], color: "bad", thick: Math.max(6, R.h * 0.08)});
          addFrame(el, {t0: t0 + dur * 0.45, t1: t0 + dur * 0.9, a: pose(R, 1), b: Object.assign(pose(R, 0), {cy: R.cy}),
            fadeOut: [0, 1]});
        } else {
          addFrame(el, {t0: t0, t1: t0 + dur * 0.5, a: pose(R, 1), b: Object.assign(pose(R, 0), {cy: R.cy - 26}),
            fadeOut: [0, 1]});
        }
        el.dead = true;
      });
    }
    // gạch cả dòng + dấu SAI (bước sai cố ý); tan khi sang trạng thái sau
    var nextAt = this.timing[k + 1] ? this.timing[k + 1].at : Infinity;
    var nextDur = this.timing[k + 1] ? this.timing[k + 1].dur : 0;
    (s.strike || []).forEach(function (li) {
      var L = C.lines[li];
      if (!L) return;
      self.bars.push({x: L.left - 18, y: L.top + L.h * 0.52, w: L.w + 36, rot: -3, t0: t0 + dur * 0.75,
        t1: t0 + dur * 0.75 + 0.35, gone: [nextAt, nextAt + nextDur * 0.4], color: "bad", thick: 8});
    });
    if (s.stamp) {
      var L2 = C.lines[s.stamp.line || 0];
      if (L2) {
        self.texts.push({cls: "mfx-stamp", text: s.stamp.text || "SAI", x: Math.min(self.W - 120, L2.left + L2.w + 20),
          y: L2.top - 10, t0: t0 + dur * 0.85, t1: t0 + dur * 0.85 + 0.4, gone: [nextAt, nextAt + nextDur * 0.4],
          pop: true, rot: -10});
      }
    }
    // phần tử của trạng thái trước không còn ai giữ -> bỏ khỏi bảng theo dõi
    this.tracks = newTracks;
  };

  Stage.prototype.labels = function () {
    var self = this, prev = null, prevEnt = null;
    this.sc.states.forEach(function (s, k) {
      var tm = self.timing[k];
      var txt = s.label || "";
      if (txt === prev) return;
      // label_at: nhãn hiện lúc giọng BẮT ĐẦU giải thích bước (P1.5) — hình chuyển sau, khi đọc tới biểu thức mới
      var la = s.label_at != null ? +s.label_at : tm.at + tm.dur * 0.2;
      if (prevEnt) prevEnt.gone = [Math.min(tm.at, la - 0.05), Math.min(tm.at, la - 0.05) + tm.dur * 0.35];
      prev = txt;
      prevEnt = null;
      if (!txt) return;
      prevEnt = {cls: "mfx-label", text: txt, x: self.W / 2, y: self.L.label * self.H, center: true,
        t0: la, t1: la + 0.45, gone: null, rise: 18};
      self.texts.push(prevEnt);
    });
    this.texts.forEach(function (x) {
      var n = document.createElement("div");
      n.className = x.cls;
      n.textContent = x.text;
      self.stage.appendChild(n);
      x.node = n;
    });
    this.bars.forEach(function (b) {
      var n = document.createElement("div");
      n.className = "mfx-bar";
      n.style.background = COLORS[b.color] || b.color;
      n.style.height = b.thick + "px";
      n.style.width = b.w + "px";
      self.layer.appendChild(n);
      b.node = n;
    });
  };

  // ------------------------------------------------------------------ đếm ngược + "Hết giờ!" (P1.5)
  // scene.countdown = {at, sec, title?}: vòng cạn LIỀN suốt sec giây (không nhảy lại mỗi giây), số nảy khi đổi, giây
  // cuối màu nhấn; rồi màn "Hết giờ!" TIMEUP giây (chữ nảy + vòng loé lan ra, mờ dần) — như render.countdown của
  // Toán tư duy. Giọng đọc tiếp chỉ vào khi màn này đã tắt hẳn (mathaudio canh).
  var TIMEUP = 0.9, CD_R = 118;

  Stage.prototype.cdPlan = function () {
    var c = this.sc.countdown;
    this.cd = null;
    if (!c || !(c.sec > 0)) return;
    var y = (c.y || 0.74) * this.H;
    this.cd = {at: +c.at || 0, sec: +c.sec, y: y};
    this.texts.push({cls: "mfx-cd-title", text: c.title || "Dừng lại đoán thử!", x: this.W / 2,
      y: y - CD_R - 74, center: true, t0: this.cd.at, t1: this.cd.at + 0.45,
      gone: [this.cd.at + this.cd.sec, this.cd.at + this.cd.sec + 0.25], pop: true});
  };

  Stage.prototype.cdNodes = function () {
    var cd = this.cd;
    if (!cd) return;
    var ns = "http://www.w3.org/2000/svg", box = CD_R * 2 + 60;
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "mfx-cd");
    svg.setAttribute("width", box); svg.setAttribute("height", box);
    svg.setAttribute("viewBox", "0 0 " + box + " " + box);
    svg.style.left = (this.W / 2 - box / 2) + "px";
    svg.style.top = (cd.y - box / 2) + "px";
    function circ(cls) {
      var c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", box / 2); c.setAttribute("cy", box / 2); c.setAttribute("r", CD_R);
      c.setAttribute("class", cls);
      svg.appendChild(c);
      return c;
    }
    cd.track = circ("mfx-cd-track");
    cd.ring = circ("mfx-cd-ring");
    cd.flash = circ("mfx-cd-flash");
    cd.len = 2 * Math.PI * CD_R;
    cd.ring.setAttribute("stroke-dasharray", cd.len.toFixed(2));
    cd.ring.setAttribute("transform", "rotate(-90 " + box / 2 + " " + box / 2 + ")");
    cd.svg = svg;
    this.stage.appendChild(svg);
    cd.num = document.createElement("div");
    cd.num.className = "mfx-cd-num";
    this.stage.appendChild(cd.num);
    cd.up = document.createElement("div");
    cd.up.className = "mfx-cd-up";
    cd.up.textContent = "Hết giờ!";
    this.stage.appendChild(cd.up);
  };

  Stage.prototype.cdDraw = function (t) {
    var cd = this.cd;
    if (!cd) return;
    var T = t - cd.at, on = T >= 0 && T < cd.sec;
    var fin = T >= cd.sec && T < cd.sec + TIMEUP;
    var fadeIn = easeOut(seg(T, 0, 0.3));
    cd.svg.style.opacity = on || fin ? "1" : "0";
    cd.track.style.opacity = on ? (0.9 * fadeIn).toFixed(3) : "0";
    cd.ring.style.opacity = on ? fadeIn.toFixed(3) : "0";
    var left = on ? 1 - T / cd.sec : 0;
    cd.ring.setAttribute("stroke-dashoffset", (cd.len * (1 - left)).toFixed(2));
    var last = on && T >= cd.sec - 1;
    cd.ring.style.stroke = last ? COLORS.accent : COLORS.ink;
    if (on) {
      var n = cd.sec - Math.floor(T), fr = T - Math.floor(T);
      cd.num.textContent = String(n);
      var sc = lerp(1.35, 1, backOut(fr / 0.3));
      cd.num.style.opacity = fadeIn.toFixed(3);
      cd.num.style.color = last ? COLORS.accent : COLORS.ink;
      cd.num.style.transform = "translate(" + (this.W / 2) + "px," + cd.y + "px) translate(-50%,-50%) scale(" +
        sc.toFixed(4) + ")";
    } else {
      cd.num.style.opacity = "0";
    }
    if (fin) {
      var u = T - cd.sec, p = seg(u, 0, 0.35), out = 1 - seg(u, TIMEUP - 0.3, TIMEUP);
      cd.up.style.opacity = (easeOut(p * 1.5) * out).toFixed(3);
      cd.up.style.transform = "translate(" + (this.W / 2) + "px," + cd.y + "px) translate(-50%,-50%) scale(" +
        lerp(0.4, 1, backOut(p)).toFixed(4) + ")";
      var q = seg(u, 0, 0.6);
      cd.flash.setAttribute("r", (CD_R * lerp(0.7, 1.08, easeOut(q))).toFixed(2));
      cd.flash.style.opacity = ((1 - q) * 0.85).toFixed(3);
    } else {
      cd.up.style.opacity = "0";
      cd.flash.style.opacity = "0";
    }
  };

  // ------------------------------------------------------------------ trục số tập nghiệm (bất phương trình)
  // scene.numberline = {state: id trạng thái ra đáp án, tex: "6", rel: ">"|">="|"<"|"<=", set: "S = …" (tex), y: 0.71}
  // Cách vẽ SGK Việt: ngoặc ( / [ tại điểm, GẠCH BỎ phần không thuộc tập nghiệm, phần nghiệm tô màu nhấn.
  var NL = {x0: 110, x1: 970, cx: 540, draw: 0.5, pop: [0.35, 0.75], ray: [0.6, 1.25], hatch: [0.9, 1.35], set: [1.1, 1.5]};

  Stage.prototype.nlPlan = function () {
    var n = this.sc.numberline;
    this.nl = null;
    if (!n || !n.rel) return;
    var k = -1;
    for (var i = 0; i < this.timing.length; i++) if (this.timing[i].id === n.state) k = i;
    if (k < 0) k = this.timing.length - 1;
    var t0 = this.timing[k].at + this.timing[k].dur + 0.15;
    var right = n.rel.charAt(0) === ">";
    this.nl = {t0: t0, y: (n.y || 0.71) * this.H, right: right, closed: n.rel.length === 2, tex: String(n.tex || ""),
      set: n.set || ""};
    this.motion.push([t0, t0 + NL.set[1]]);
  };

  Stage.prototype.nlNodes = function () {
    var nl = this.nl;
    if (!nl) return;
    var ns = "http://www.w3.org/2000/svg", H = 120, y = H / 2;
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "mfx-nl");
    svg.setAttribute("width", this.W); svg.setAttribute("height", H);
    svg.setAttribute("viewBox", "0 0 " + this.W + " " + H);
    svg.style.left = "0px";
    svg.style.top = (nl.y - y) + "px";
    function el(tag, attrs) {
      var e = document.createElementNS(ns, tag);
      Object.keys(attrs).forEach(function (a) { e.setAttribute(a, attrs[a]); });
      svg.appendChild(e);
      return e;
    }
    // phần bị gạch bỏ (phía không thuộc tập nghiệm): gạch chéo ngắn dọc trục
    var hg = el("g", {"class": "mfx-nl-hatch"});
    var a = nl.right ? NL.x0 + 10 : NL.cx + 14, b = nl.right ? NL.cx - 14 : NL.x1 - 40;
    for (var x = a; x <= b; x += 26) {
      var l = document.createElementNS(ns, "line");
      l.setAttribute("x1", x); l.setAttribute("y1", y + 16); l.setAttribute("x2", x + 18); l.setAttribute("y2", y - 16);
      hg.appendChild(l);
    }
    nl.hatch = hg;
    nl.axis = el("line", {"class": "mfx-nl-axis", x1: NL.x0, y1: y, x2: NL.x1, y2: y});
    nl.arrow = el("path", {"class": "mfx-nl-arrow", d: "M" + (NL.x1 + 2) + " " + y + " l-26 -14 v28 z"});
    var r0 = nl.right ? NL.cx : NL.x0, r1 = nl.right ? NL.x1 - 30 : NL.cx;
    nl.ray = el("line", {"class": "mfx-nl-ray", x1: r0, y1: y, x2: r1, y2: y});
    nl.rayLen = r1 - r0;
    nl.ray.setAttribute("stroke-dasharray", nl.rayLen.toFixed(1));
    nl.tick = el("line", {"class": "mfx-nl-tick", x1: NL.cx, y1: y - 18, x2: NL.cx, y2: y + 18});
    // ngoặc: ( [ mở về phía tập nghiệm
    var d = nl.right ? 1 : -1, bx = NL.cx;
    nl.brk = el("path", {"class": "mfx-nl-brk", d: nl.closed
      ? "M" + (bx + 16 * d) + " " + (y - 30) + " H" + bx + " V" + (y + 30) + " H" + (bx + 16 * d)
      : "M" + (bx + 18 * d) + " " + (y - 32) + " Q" + (bx - 6 * d) + " " + y + " " + (bx + 18 * d) + " " + (y + 32)});
    nl.svg = svg;
    this.stage.appendChild(svg);
    nl.lab = document.createElement("div");
    nl.lab.className = "mfx-nl-lab";
    nl.lab.innerHTML = katex.renderToString("\\displaystyle " + nl.tex, KOPTS);
    this.stage.appendChild(nl.lab);
    if (nl.set) {
      nl.setEl = document.createElement("div");
      nl.setEl.className = "mfx-nl-set";
      nl.setEl.innerHTML = katex.renderToString("\\displaystyle " + nl.set, KOPTS);
      this.stage.appendChild(nl.setEl);
    }
  };

  Stage.prototype.nlDraw = function (t) {
    var nl = this.nl;
    if (!nl) return;
    var T = t - nl.t0;
    var pa = easeOut(seg(T, 0, NL.draw));
    nl.svg.style.opacity = T >= 0 ? "1" : "0";
    nl.axis.setAttribute("x2", (NL.x0 + (NL.x1 - NL.x0) * pa).toFixed(1));
    nl.arrow.style.opacity = seg(T, NL.draw - 0.1, NL.draw).toFixed(3);
    var pp = seg(T, NL.pop[0], NL.pop[1]);
    var s = lerp(0.3, 1, backOut(pp)).toFixed(4);
    var tr = "translate(" + NL.cx + "px," + (nl.svg.height.baseVal.value / 2) + "px) scale(" + s + ") translate(" + (-NL.cx) +
      "px," + (-nl.svg.height.baseVal.value / 2) + "px)";
    nl.brk.style.opacity = nl.tick.style.opacity = pp > 0 ? easeOut(pp * 1.6).toFixed(3) : "0";
    nl.brk.style.transform = tr;
    var pr = easeIO(seg(T, NL.ray[0], NL.ray[1]));
    nl.ray.style.opacity = pr > 0 ? "1" : "0";
    nl.ray.setAttribute("stroke-dashoffset", (nl.right ? nl.rayLen * (1 - pr) : -nl.rayLen * (1 - pr)).toFixed(1));
    nl.hatch.style.opacity = easeOut(seg(T, NL.hatch[0], NL.hatch[1])).toFixed(3);
    var pl = easeOut(seg(T, NL.pop[0], NL.pop[1]));
    nl.lab.style.opacity = pl.toFixed(3);
    nl.lab.style.transform = "translate(" + NL.cx + "px," + (nl.y + 56 + (1 - pl) * 12).toFixed(2) + "px) translate(-50%,0)";
    if (nl.setEl) {
      var ps = easeOut(seg(T, NL.set[0], NL.set[1]));
      nl.setEl.style.opacity = ps.toFixed(3);
      nl.setEl.style.transform = "translate(" + (this.W / 2) + "px," + (nl.y + 210 + (1 - ps) * 16).toFixed(2) +
        "px) translate(-50%,0)";
    }
  };

  // ------------------------------------------------------------------ vẽ khung t

  Stage.prototype.seek = function (t) {
    var self = this;
    this.els.forEach(function (el) { self.drawEl(el, t); });
    this.bars.forEach(function (b) {
      var p = easeOut(seg(t, b.t0, b.t1));
      var o = p > 0 ? 1 : 0;
      if (b.gone) o *= 1 - seg(t, b.gone[0], b.gone[1]);
      b.node.style.opacity = o.toFixed(3);
      b.node.style.transform = "translate(" + b.x + "px," + (b.y - b.thick / 2) + "px) rotate(" + b.rot + "deg) scaleX(" +
        p.toFixed(4) + ")";
    });
    this.texts.forEach(function (x) {
      var p = seg(t, x.t0, x.t1);
      var o = easeOut(p);
      if (x.gone) o *= 1 - seg(t, x.gone[0], x.gone[1]);
      var sc = x.pop ? lerp(1.8, 1, backOut(p)) : 1;
      var dy = x.rise ? (1 - easeOut(p)) * x.rise : 0;
      x.node.style.opacity = o.toFixed(3);
      x.node.style.transform = "translate(" + x.x + "px," + (x.y + dy) + "px) translate(" + (x.center ? "-50%" : "0") +
        ",-50%) rotate(" + (x.rot || 0) + "deg) scale(" + sc.toFixed(4) + ")";
    });
    this.cdDraw(t);
    this.nlDraw(t);
    var pf = 1 - seg(t, 0, 0.45);
    if (this.pinBox) {
      this.pinBox.style.opacity = (1 - pf).toFixed(3);
      this.pinBox.style.transform = "translateY(" + (pf * 16).toFixed(2) + "px)";
    }
    this.t = t;
  };

  Stage.prototype.drawEl = function (el, t) {
    var fr = el.frames, f = null;
    for (var i = 0; i < fr.length; i++) {
      if (fr[i].t0 <= t) f = fr[i]; else break;
    }
    if (!f) { el.node.style.opacity = "0"; return; }
    var raw = seg(t, f.t0, f.t1);
    var p = f.pop ? raw : easeIO(raw);
    var A = f.a, B = f.b;
    var cx = lerp(A.cx, B.cx, p);
    var cy = lerp(A.cy, B.cy, p) + (f.arc ? f.arc * Math.sin(Math.PI * p) : 0);
    var s = f.pop ? lerp(A.s, B.s, backOut(raw)) : lerp(A.s, B.s, p);
    var o;
    if (f.fadeIn) o = seg(raw, f.fadeIn[0], f.fadeIn[1]);
    else if (f.fadeOut) o = 1 - seg(raw, f.fadeOut[0], f.fadeOut[1]);
    else o = lerp(A.o, B.o, f.pop ? easeOut(raw * 1.6) : p);
    var col = mixc(A.c, B.c, p);
    var sy = 1;
    if (f.flip) {                                    // lật: nửa đầu hiện nguồn, nửa sau hiện đích
      sy = Math.abs(Math.cos(Math.PI * p));
      if (f.flip > 0) o = p >= 0.5 ? 1 : 0; else o = p < 0.5 ? 1 : 0;
      sy = Math.max(sy, 0.02);
    }
    // nhấn: phồng nhẹ + loé màu
    for (var j = 0; j < el.pulses.length; j++) {
      var pu = el.pulses[j], q = seg(t, pu[0], pu[1]);
      if (q > 0 && q < 1) {
        var w = Math.sin(Math.PI * q);
        s *= 1 + 0.16 * w;
        if (pu[2]) col = mixc(B.c, rgb(pu[2]), w);
      }
    }
    var st = el.node.style;
    st.opacity = clamp(o, 0, 1).toFixed(3);
    st.color = col;
    st.transform = "translate(" + (cx - el.ox * s).toFixed(2) + "px," + (cy - el.oy * s * sy).toFixed(2) + "px) scale(" +
      s.toFixed(4) + "," + (s * sy).toFixed(4) + ")";
  };

  Stage.prototype.moving = function (t) {
    var cd = this.cd;
    if (cd && t >= cd.at - 0.001 && t <= cd.at + cd.sec + TIMEUP + 0.05) return true;
    for (var i = 0; i < this.motion.length; i++) {
      var m = this.motion[i];
      if (t >= m[0] - 0.001 && t <= m[1] + 0.5) return true;
    }
    if (t <= 0.5) return true;
    var all = this.texts.concat(this.bars);
    for (var j = 0; j < all.length; j++) {
      var x = all[j];
      if (t >= x.t0 && t <= x.t1) return true;
      if (x.gone && t >= x.gone[0] && t <= x.gone[1]) return true;
    }
    return false;
  };

  Stage.prototype.destroy = function () {
    if (this.stage && this.stage.parentNode) this.stage.parentNode.removeChild(this.stage);
  };

  // ------------------------------------------------------------------ nạp font rồi dựng

  var fontsReady = null;
  function loadFonts() {
    if (!fontsReady) {
      var fams = ["KaTeX_Main", "italic 1em KaTeX_Math", "bold 1em KaTeX_Main", "KaTeX_Size1", "KaTeX_Size2",
        "KaTeX_AMS", "500 1em Be Vietnam Pro", "600 1em Be Vietnam Pro", "700 1em Be Vietnam Pro"];
      fontsReady = Promise.all(fams.map(function (f) {
        var spec = /^\w+ 1em /.test(f) ? f : "1em " + f;
        return document.fonts.load(spec, "0123456789xyzABCáàảãạđ=+−×").catch(function () { return null; });
      })).then(function () { return document.fonts.ready; });
    }
    return fontsReady;
  }

  root.MathFX = {
    version: "0.1.0",
    COLORS: COLORS,
    create: function (host, scene, opts) {
      // màu nhấn theo bộ nhận diện (made/brands.py); không có = vàng mặc định
      COLORS.accent = /^#[0-9a-f]{6}$/i.test(scene.accent || "") ? scene.accent : "#FFD54A";
      // chữ của cảnh (đề ghim, nhãn, dấu SAI): nạp đúng các ký tự đó TRƯỚC khi dựng — font tiếng Việt tách theo
      // unicode-range chỉ tải khi gặp chữ có dấu; chưa tải xong mà chụp thì khung đầu khác khung sau (đã gặp).
      var txt = [(scene.pin || {}).prompt || ""];
      (scene.states || []).forEach(function (s) { txt.push(s.label || "", (s.stamp || {}).text || ""); });
      if (scene.countdown) txt.push(scene.countdown.title || "Dừng lại đoán thử!", "Hết giờ! 0123456789");
      if (scene.watermark) txt.push(String(scene.watermark));
      txt = txt.join(" ") + " SAI";
      var extra = ["500", "600", "700"].map(function (w) {
        return document.fonts.load(w + ' 40px "Be Vietnam Pro"', txt).catch(function () { return null; });
      });
      return loadFonts().then(function () { return Promise.all(extra); }).then(function () {
        return document.fonts.ready;
      }).then(function () {
        var st = new Stage(host, scene, opts);
        st.build();
        st.seek(0);
        return st;
      });
    },
    lineTex: lineTex,
    fonts: loadFonts
  };
})(typeof window !== "undefined" ? window : this);
