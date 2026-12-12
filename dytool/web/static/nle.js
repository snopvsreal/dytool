// Trình edit kiểu CapCut của 1 video (studio.html, nle.py, editproj.py).
// Thư viện (trái) · trình phát ghép lớp bằng DOM (giữa) · thuộc tính (phải) · dòng thời gian nhiều track (dưới).
// Dữ liệu: /studio/nle (dòng thời gian, tự lưu 0,6 s sau mỗi thao tác) + /studio/state (câu lồng tiếng, phụ đề, vùng che
// chữ, intro / outro của luồng tự động — hàng tham chiếu dưới track chính) + /nle/catalogs (danh mục dùng chung với nle.py).
// Trình phát là bản xem nhanh (CSS); "Dựng thử" / "Xuất" dựng bằng FFmpeg đúng từng điểm ảnh.
// Công thức clipDur / srcAt / animMod / loopMod / kfValue / layoutMain GIỮ GIỐNG HỆT nle.py.
(() => {
  'use strict';
  const B = document.body, PID = B.dataset.pid, VID = B.dataset.vid, BASE = `/videos/${PID}/${VID}/studio`;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const r4 = (x) => Math.round(x * 1e4) / 1e4;
  const uid = (p) => p + Math.random().toString(16).slice(2, 10).padEnd(8, '0');
  const FPS = 30;
  const fmt = (t) => {
    t = Math.max(0, t || 0);
    const m = Math.floor(t / 60), s = Math.floor(t % 60), f = Math.floor((t % 1) * FPS + 1e-6);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}:${String(f).padStart(2, '0')}`;
  };
  const fmtS = (t) => (t < 10 ? t.toFixed(1) : Math.round(t)) + 's';
  const toast = (msg, err) => {
    const t = $('nl-toast'); t.textContent = msg; t.className = 'st-toast nl-toast' + (err ? ' err' : ''); t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, err ? 6000 : 3000);
  };
  const svg = (d, s = 16) => `<svg viewBox="0 0 24 24" width="${s}" height="${s}" aria-hidden="true">${d}</svg>`;
  const ICO = {
    eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    eyeoff: '<path d="M3 3l18 18M10.6 5.1A9.8 9.8 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3.2 3.9M6.6 6.6C3.8 8.3 2 12 2 12s4 7 10 7a9.6 9.6 0 0 0 5.4-1.6"/>',
    vol: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16 9a4 4 0 0 1 0 6M19 6a8 8 0 0 1 0 12"/>',
    mute: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="m16 9 6 6M22 9l-6 6"/>',
    lock: '<rect x="5" y="11" width="14" height="10"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    unlock: '<rect x="5" y="11" width="14" height="10"/><path d="M8 11V7a4 4 0 0 1 7.5-2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    warn: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17v.5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    kf: '<path d="M12 3l9 9-9 9-9-9z"/>',
    play: '<path d="M8 5v14l11-7z"/>', pause: '<path d="M7 5h4v14H7zM13 5h4v14h-4z"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>', trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    upload: '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>', reset: '<path d="M4 12a8 8 0 1 0 3-6.2"/><path d="M4 4v4h4"/>',
    trk: { video: '<rect x="3" y="5" width="18" height="14"/><path d="m10 9 5 3-5 3z"/>',
      image: '<rect x="3" y="5" width="18" height="14"/><circle cx="9" cy="10" r="2"/><path d="m21 17-6-6-9 8"/>',
      text: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>', sticker: '<path d="M4 4h12l4 4v12H4z"/><path d="M16 4v4h4"/><path d="M9 14a3 3 0 0 0 6 0"/>',
      audio: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
      effect: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
      adjust: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
      filter: '<circle cx="9" cy="9" r="6"/><circle cx="15" cy="15" r="6"/>' },
  };

  // ---------------- trạng thái ----------------
  let CAT = null;              // danh mục (nle.catalogs)
  let P = null;                // luồng tự động: /studio/state ({none: true} khi video chưa có dự án edit)
  let N = null;                // dòng thời gian: {tl, rev, dirty, noop, srcs, preview, why_locked}
  let TL = null;               // dòng thời gian đang sửa (N.tl sau khi người dùng đổi)
  let SRCS = {};               // thông tin nguồn: {kind, dur, w, h, url, strip, n, wave, audio}
  let ASSETS = [], LUTS = [];  // thư viện file dùng chung
  let sel = [];                // id các đoạn đang chọn
  let selX = null;             // thứ khác đang chọn: {k: 'tr', id} · {k: 'line'|'sub'|'box', i} · {k: 'band'|'intro'|'outro'}
  let T = 0, playing = false, pps = 60, userZoom = false, snapOn = true, libTab = 'media', inspTab = {};
  let clipboard = null;
  const undoS = [], redoS = [];
  let lastKey = '', lastKeyT = 0, editVer = 0;

  const locked = () => !!(N && N.why_locked);
  const K = () => (CAT ? CAT.kpieces : 12);

  // ---------------- mô hình (giống nle.py) ----------------
  function curveSpeed(pts, p) {
    if (p <= pts[0][0]) return pts[0][1];
    for (let i = 0; i < pts.length - 1; i++) {
      const [a, va] = pts[i], [b, vb] = pts[i + 1];
      if (p <= b) return va + (vb - va) * (p - a) / Math.max(1e-9, b - a);
    }
    return pts[pts.length - 1][1];
  }
  const isMedia = (c) => c.type === 'video' || c.type === 'audio';
  function clipDur(c) {
    if (isMedia(c)) {
      if (c.curve) {
        const L = c.len / K(); let s = 0;
        for (let k = 0; k < K(); k++) s += L / curveSpeed(c.curve, (k + 0.5) / K());
        return r4(s);
      }
      return r4(c.len / (c.speed || 1));
    }
    return c.dur;
  }
  // giây trong nguồn ứng với tau giây kể từ đầu đoạn
  function srcAt(c, tau) {
    if (!isMedia(c)) return 0;
    let off;
    if (c.curve) {
      const L = c.len / K(); let acc = 0; off = c.len;
      for (let k = 0; k < K(); k++) {
        const sp = curveSpeed(c.curve, (k + 0.5) / K()), d = L / sp;
        if (tau <= acc + d) { off = k * L + (tau - acc) * sp; break; }
        acc += d;
      }
    } else off = tau * (c.speed || 1);
    off = clamp(off, 0, c.len);
    if (c.reverse) off = c.len - off;
    return c.in + off;
  }
  function speedAt(c, tau) {
    if (!c.curve) return c.speed || 1;
    const L = c.len / K(); let acc = 0;
    for (let k = 0; k < K(); k++) {
      const sp = curveSpeed(c.curve, (k + 0.5) / K()); acc += L / sp;
      if (tau <= acc) return sp;
    }
    return curveSpeed(c.curve, 1);
  }
  // ngược của srcAt (lấy mẫu): giây trong đoạn ứng với giây s của nguồn — null nếu s ngoài phần đoạn dùng
  function tauOf(c, s) {
    if (s < c.in - 1e-3 || s > c.in + c.len + 1e-3) return null;
    if (!c.curve && !c.reverse) return (s - c.in) / (c.speed || 1);
    const D = clipDur(c); let best = 0, bd = 1e9;
    for (let i = 0; i <= 200; i++) { const tau = D * i / 200, d = Math.abs(srcAt(c, tau) - s); if (d < bd) { bd = d; best = tau; } }
    return best;
  }
  const mainTrack = () => TL.tracks.find((t) => t.main);
  const trackOf = (c) => TL.tracks.find((t) => t.id === c.track);
  const clipById = (id) => TL.clips.find((c) => c.id === id);
  const mainClips = () => TL.clips.filter((c) => c.track === mainTrack().id).sort((a, b) => a.start - b.start);
  function transDur(a, b) { return a.tr ? r4(Math.min(a.tr.d, clipDur(a) / 2, clipDur(b) / 2)) : 0; }
  function layoutMain() {
    const mc = mainClips(); let t = 0;
    mc.forEach((c, k) => {
      c.start = r4(t);
      const nx = mc[k + 1];
      if (!nx) delete c.tr;
      t += clipDur(c) - (nx ? transDur(c, nx) : 0);
    });
  }
  const clipEnd = (c) => c.start + clipDur(c);
  const totalDur = () => Math.max(0.5, ...TL.clips.map(clipEnd));
  const ACCEPT = { video: ['video', 'image'], sticker: ['sticker'], text: ['text'], audio: ['audio'], effect: ['effect'], adjust: ['filter', 'adjust'] };
  const trackTypeFor = (ctype) => Object.keys(ACCEPT).find((k) => ACCEPT[k].includes(ctype));
  function kfValue(pts, t, def) {
    if (!pts || !pts.length) return def;
    if (t <= pts[0][0]) return pts[0][1];
    for (let i = 0; i < pts.length - 1; i++) {
      const [a, va] = pts[i], [b, vb] = pts[i + 1];
      if (t <= b) return va + (vb - va) * (t - a) / Math.max(1e-9, b - a);
    }
    return pts[pts.length - 1][1];
  }
  const ease = (p) => { p = clamp(p, 0, 1); return p * p * (3 - 2 * p); };
  function animMod(kind, p) {
    const e = ease(p), q = 1 - ease(p);
    switch (kind) {
      case 'fade': return { a: e };
      case 'zoom_in': return { s: 0.6 + 0.4 * e, a: e };
      case 'zoom_out': return { s: 1.6 - 0.6 * e, a: e };
      case 'slide_left': return { dx: -0.6 * q, a: Math.min(1, e * 2) };
      case 'slide_right': return { dx: 0.6 * q, a: Math.min(1, e * 2) };
      case 'slide_up': return { dy: 0.3 * q, a: Math.min(1, e * 2) };
      case 'slide_down': return { dy: -0.3 * q, a: Math.min(1, e * 2) };
      case 'spin': return { r: -180 * q, s: 0.3 + 0.7 * e, a: e };
      case 'pop': { const s = p < 0.7 ? 1.18 * p / 0.7 : 1.18 - 0.18 * (p - 0.7) / 0.3; return { s: Math.max(0.01, s), a: Math.min(1, p * 3) }; }
      case 'bounce': return { dy: -0.12 * Math.abs(Math.cos(p * Math.PI * 2.5)) * (1 - p), a: Math.min(1, p * 4) };
      case 'blur': return { blur: 14 * q, a: e };
      case 'type': return { chars: p };
      default: return {};
    }
  }
  function loopMod(kind, sp, t) {
    const w = 2 * Math.PI * sp;
    switch (kind) {
      case 'pulse': return { s: 1 + 0.06 * Math.sin(w * 1.2 * t) };
      case 'shake': return { dx: 0.008 * Math.sin(w * 9 * t), dy: 0.006 * Math.sin(w * 11 * t + 1) };
      case 'swing': return { r: 6 * Math.sin(w * 0.8 * t) };
      case 'float': return { dy: 0.012 * Math.sin(w * 0.6 * t) };
      case 'spinloop': return { r: 90 * sp * t };
      case 'blink': return { a: 0.55 + 0.45 * Math.cos(w * 2 * t) };
      case 'rainbow': return { hue: (t * 0.5 * sp) % 1 };
      default: return {};
    }
  }
  // trạng thái hình của 1 đoạn ở giây tau (kể từ đầu đoạn)
  function vstate(c, tau) {
    const kf = c.kf || {}, D = clipDur(c);
    const o = { x: kfValue(kf.x, tau, c.x), y: kfValue(kf.y, tau, c.y), s: kfValue(kf.scale, tau, c.scale),
      r: kfValue(kf.rot, tau, c.rot), a: kfValue(kf.opacity, tau, c.opacity), blur: 0, chars: 1, hue: null };
    const mods = [];
    if (c.anim_in && tau < c.anim_in.d) mods.push(animMod(c.anim_in.k, tau / c.anim_in.d));
    if (c.anim_out && D - tau < c.anim_out.d) mods.push(animMod(c.anim_out.k, Math.max(0, (D - tau) / c.anim_out.d)));
    if (c.loop) mods.push(loopMod(c.loop.k, c.loop.sp, tau));
    for (const m of mods) {
      o.x += m.dx || 0; o.y += m.dy || 0; o.s *= m.s ?? 1; o.r += m.r || 0; o.a *= m.a ?? 1;
      o.blur += m.blur || 0; o.chars = Math.min(o.chars, m.chars ?? 1); if (m.hue != null) o.hue = m.hue;
    }
    return o;
  }

  // ---------------- tạo đoạn ----------------
  function baseClip(type, extra) {
    const c = { id: uid('c'), type, start: 0, name: '', x: 0.5, y: 0.5, scale: 1, rot: 0, opacity: 1, flip_h: false, flip_v: false,
      blend: 'normal', ...extra };
    if (type === 'video' || type === 'audio') Object.assign(c, { speed: 1, volume: 1, mute: false, reverse: false, fade_in: 0, fade_out: 0, voice: 'none', denoise: false, normalize: false });
    return c;
  }
  function newClipFrom(item) {
    const s = item.src ? SRCS[item.src] : null;
    switch (item.k) {
      case 'media': {
        if (!s) return null;
        if (s.kind === 'image') return baseClip('image', { src: item.src, dur: 3, name: item.name || 'Ảnh' });
        if (s.kind === 'audio') return baseClip('audio', { src: item.src, in: 0, len: r4(s.dur), name: item.name || 'Âm thanh' });
        return baseClip('video', { src: item.src, in: 0, len: r4(s.dur), name: item.name || 'Video', stab: false });
      }
      case 'sfx': return s ? baseClip('audio', { src: item.src, in: 0, len: r4(s.dur), name: item.name }) : null;
      case 'sticker': return baseClip('sticker', { src: item.src, dur: 3, scale: 0.35, name: item.name });
      case 'text': {
        const p = item.preset || {};
        const c = baseClip('text', { dur: 3, text: item.text || 'Nhập chữ', font: 'bvp8', size: 0.05, color: '#ffffff', stroke: '#000000',
          stroke_w: 0, shadow: false, shadow_color: '#000000', bg: false, bg_color: '#000000', bg_alpha: 0.7, align: 'center',
          bold: false, italic: false, underline: false, spacing: 0, name: p.n || 'Chữ' });
        for (const k of Object.keys(p)) if (k !== 'n') c[k] = JSON.parse(JSON.stringify(p[k]));
        return c;
      }
      case 'effect': return { id: uid('c'), type: 'effect', start: 0, dur: 3, k: item.key, amt: 0.5, name: CAT.effects[item.key] };
      case 'filter': return { id: uid('c'), type: 'filter', start: 0, dur: 3, k: item.key, amt: 1, name: CAT.filters[item.key].n };
      case 'adjust': return { id: uid('c'), type: 'adjust', start: 0, dur: 3, adj: {}, name: 'Chỉnh màu' };
      default: return null;
    }
  }
  function newTrack(type, where) {
    const t = { id: uid('t'), type, main: false, hide: false, mute: false, lock: false };
    const mi = TL.tracks.indexOf(mainTrack());
    if (type === 'audio') TL.tracks.push(t);
    else if (where != null) TL.tracks.splice(where, 0, t);
    else TL.tracks.splice(0, 0, t);           // track hình mới nằm trên cùng
    void mi;
    return t;
  }
  const overlaps = (tr, a, b, skipId) => TL.clips.some((c) => c.track === tr.id && c.id !== skipId && c.start < b - 1e-3 && clipEnd(c) > a + 1e-3);
  // đặt đoạn vào track: track cho trước nhận được loại này và chỗ trống -> dùng; không thì track mới cùng loại
  function place(c, t, trackId) {
    const want = trackTypeFor(c.type);
    let tr = trackId ? TL.tracks.find((x) => x.id === trackId) : null;
    if (tr && tr.main) {
      if (c.type !== 'video' && c.type !== 'image') tr = null;
      else { insertMain(c, t); return c; }
    }
    c.start = r4(Math.max(0, t));
    // lớp mới (chữ, sticker, ảnh, hiệu ứng… — độ dài mặc định 3 s) đặt gần cuối: co cho vừa phần còn lại của video
    // chính, không thì video xuất dài thêm 1 đoạn đen (QA 2026-12-05). Còn < 0,5 s thì giữ 3 s như cũ.
    const mc = mainClips();
    if (c.dur != null && mc.length) {
      const room = Math.max(...mc.map(clipEnd)) - c.start;
      if (room >= 0.5 && room < c.dur) c.dur = r4(room);
    }
    const D = clipDur(c);
    if (!tr || tr.type !== want || tr.lock || overlaps(tr, c.start, c.start + D, c.id)) {
      tr = TL.tracks.find((x) => !x.main && x.type === want && !x.lock && !overlaps(x, c.start, c.start + D, c.id));
      if (!tr || trackId) tr = newTrack(want, trackId ? Math.max(0, TL.tracks.findIndex((x) => x.id === trackId)) : null);
    }
    c.track = tr.id;
    TL.clips.push(c);
    return c;
  }
  // chèn vào track chính tại thời điểm t (trước đoạn có điểm giữa sau t)
  function insertMain(c, t) {
    // tính chỗ chèn trên danh sách ĐÃ bỏ chính đoạn đang kéo (A B C, kéo A vào giữa B và C -> B A C)
    const order = mainClips().filter((x) => x.id !== c.id);
    let idx = order.findIndex((x) => t < x.start + clipDur(x) / 2);
    if (idx < 0) idx = order.length;
    c.track = mainTrack().id;
    if (!TL.clips.includes(c)) TL.clips.push(c);
    order.splice(idx, 0, c);
    order.forEach((x, k) => { x.start = k; });
    layoutMain();
  }

  // ---------------- sửa + hoàn tác + tự lưu ----------------
  function snapshot() { return JSON.stringify(TL); }
  function change(fn, key, opts) {
    if (locked()) { toast(N.why_locked, true); return; }
    const now = Date.now();
    if (!(key && key === lastKey && now - lastKeyT < 900)) {
      undoS.push(snapshot()); if (undoS.length > 120) undoS.shift();
      redoS.length = 0;
    }
    lastKey = key || ''; lastKeyT = now;
    fn();
    tidy();
    editVer++;
    scheduleSave();
    redraw(opts);
  }
  function tidy() {
    const ids = new Set(TL.tracks.map((t) => t.id));
    TL.clips = TL.clips.filter((c) => ids.has(c.track));
    layoutMain();
    // track trống (trừ track chính) tự bỏ — như CapCut
    TL.tracks = TL.tracks.filter((t) => t.main || TL.clips.some((c) => c.track === t.id));
    sel = sel.filter((id) => clipById(id));
    if (selX && selX.k === 'tr') {        // chỗ nối đang chọn (chưa có chuyển cảnh cũng giữ) — bỏ khi không còn chỗ nối
      const a = clipById(selX.id), mc = a && trackOf(a).main ? mainClips() : [];
      if (!a || mc.indexOf(a) === mc.length - 1) selX = null;
    }
  }
  function undo() {
    if (!undoS.length || locked()) return;
    redoS.push(snapshot()); TL = JSON.parse(undoS.pop()); lastKey = '';
    tidy(); editVer++; scheduleSave(); redraw();
  }
  function redo() {
    if (!redoS.length || locked()) return;
    undoS.push(snapshot()); TL = JSON.parse(redoS.pop()); lastKey = '';
    tidy(); editVer++; scheduleSave(); redraw();
  }
  // savedVer = bản sửa (editVer) mới nhất máy chủ đã nhận — khác editVer = còn thay đổi chưa lưu
  let saveT = null, saving = false, savedVer = 0;
  function setSave(state, text) { const s = $('nl-save'); s.className = 'ed-save' + (state ? ' ' + state : ''); s.textContent = text; }
  function scheduleSave() {
    setSave('wait', 'Đang lưu…'); clearTimeout(saveT);
    saveT = setTimeout(() => { saveT = null; save(); }, 600);
  }
  async function save() {           // -> true khi máy chủ đã nhận bản đang có
    if (saving) { scheduleSave(); return false; }
    saving = true;
    const ver = editVer;        // id đoạn / track lúc gửi (TL còn bị sửa tiếp trong lúc chờ)
    const sentC = new Set(TL.clips.map((c) => c.id)), sentT = new Set(TL.tracks.map((t) => t.id));
    let r;
    try {
      r = await fetch(BASE + '/nle', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ tl: TL, rev: N.rev }) });
    } catch (e) { saving = false; setSave('err', 'Chưa lưu được — mất kết nối'); return false; }
    saving = false;
    if (r.status === 409) {
      // máy chủ có bản mới hơn (việc nền vừa thêm đoạn, vd. đọc chữ thành giọng). Chưa sửa gì thêm -> lấy bản máy
      // chủ; đã sửa thêm -> GIỮ sửa của người dùng, chỉ nhận thêm các đoạn / track máy chủ mới thêm rồi lưu lại
      const j = await r.json();
      if (ver === editVer) { N = j; TL = j.tl; SRCS = j.srcs; tidy(); redraw(); savedVer = editVer; setSave('', 'Đã lưu'); return true; }
      const haveC = new Set(TL.clips.map((c) => c.id)), haveT = new Set(TL.tracks.map((t) => t.id));
      j.tl.tracks.forEach((t) => { if (!sentT.has(t.id) && !haveT.has(t.id)) TL.tracks.push(t); });
      j.tl.clips.forEach((c) => { if (!sentC.has(c.id) && !haveC.has(c.id)) TL.clips.push(c); });
      N = { ...j, tl: TL }; Object.assign(SRCS, j.srcs); tidy(); redraw();
      editVer++; scheduleSave();
      return false;
    }
    if (!r.ok) { setSave('err', 'Chưa lưu được'); toast(await r.text(), true); return false; }
    const j = await r.json();
    N = j; Object.assign(SRCS, j.srcs);
    savedVer = Math.max(savedVer, ver);
    if (ver === editVer) {            // không sửa gì thêm trong lúc gửi: lấy bản đã chuẩn hoá của máy chủ
      const keep = JSON.stringify(TL) === JSON.stringify(j.tl);
      TL = j.tl; tidy();
      if (!keep) redraw(); else drawTop();
      setSave('', 'Đã lưu');
    }
    return true;
  }
  // ======================================================================================================================
  // Hàng tham chiếu của luồng tự động: mốc trong video chính (t) -> giây của nguồn "main" (s = t + Di) -> dòng thời gian
  // ======================================================================================================================
  const hasP = () => P && !P.none;
  const Di = () => (hasP() && P.io && P.io.intro ? P.io.intro.dur : 0);
  const Do = () => (hasP() && P.io && P.io.outro ? P.io.outro.dur : 0);
  const M = () => (hasP() ? P.total || 0 : 0);
  function mapSrc(s) {
    for (const c of mainClips()) {
      if (c.src !== 'main') continue;
      const tau = tauOf(c, s);
      if (tau != null) return c.start + tau;
    }
    return null;
  }
  function mapRange(a, b) {
    let ta = mapSrc(a), tb = mapSrc(b);
    if (ta == null || tb == null) {
      for (const c of mainClips()) {
        if (c.src !== 'main') continue;
        const i0 = c.in, i1 = c.in + c.len;
        if (b <= i0 || a >= i1) continue;
        if (ta == null) ta = c.reverse ? clipEnd(c) : c.start;
        if (tb == null) tb = c.reverse ? c.start : clipEnd(c);
        break;
      }
    }
    if (ta == null || tb == null) return null;
    return [Math.min(ta, tb), Math.max(ta, tb)];
  }
  const tMain = (t) => mapSrc(t + Di());             // mốc video chính -> dòng thời gian

  // ======================================================================================================================
  // Dòng thời gian
  // ======================================================================================================================
  const HD = 172;
  const ROWH = { main: 64, video: 50, audio: 46, text: 30, sticker: 30, effect: 30, adjust: 30, pipe: 26 };
  const TNAME = { video: 'Lớp phủ', sticker: 'Sticker', text: 'Chữ', audio: 'Âm thanh', effect: 'Hiệu ứng', adjust: 'Chỉnh màu' };
  const X = (t) => HD + t * pps;
  const tAt = (clientX) => { const r = $('nl-tl').getBoundingClientRect(); return Math.max(0, (clientX - r.left - HD) / pps); };
  const zoomToSlider = (p) => Math.round(Math.log(p / 4) / Math.log(150) * 100);
  const sliderToZoom = (v) => 4 * Math.pow(150, v / 100);
  function fitZoom() {
    let w = $('nl-scroll').clientWidth; if (w < 300) w = window.innerWidth;
    pps = clamp((w - HD - 60) / Math.max(1, totalDur()), 4, 600);
    $('nl-zoom').value = zoomToSlider(pps);
  }
  function setZoom(p, anchorT) {
    const sc = $('nl-scroll');
    const at = anchorT ?? (sc.scrollLeft + sc.clientWidth / 2 - HD) / pps;
    const px = X(at) - sc.scrollLeft;
    pps = clamp(p, 4, 600); userZoom = true;
    $('nl-zoom').value = zoomToSlider(pps);
    drawTimeline();
    sc.scrollLeft = Math.max(0, X(at) - px);
  }

  function clipLabel(c) {
    if (c.type === 'text') return c.text.replace(/\n/g, ' ');
    if (c.type === 'effect') return CAT.effects[c.k] || c.k;
    if (c.type === 'filter') return (CAT.filters[c.k] || {}).n || c.k;
    if (c.type === 'adjust') return c.name || 'Chỉnh màu';
    return c.name || (c.src === 'main' ? 'Video đã edit' : c.src === 'orig' ? 'Video gốc' : 'Đoạn');
  }
  function clipHtml(c, tr) {
    const D = clipDur(c), w = Math.max(3, D * pps), s = SRCS[c.src] || {};
    const cls = ['cl', 'k-' + c.type];
    if (sel.includes(c.id)) cls.push('sel');
    if (tr.lock) cls.push('lk');
    if (c.mute || (c.type === 'video' && c.volume === 0)) cls.push('muted');
    let inner = '';
    if ((c.type === 'video' || c.type === 'image' || c.type === 'sticker') && s.strip) {
      if (c.type === 'video' && s.dur) {
        const bgW = w * s.dur / Math.max(0.05, c.len), pos = -(c.in / s.dur) * bgW;
        inner += `<div class="cl-strip" style="background-image:url('${s.strip}');background-size:${bgW}px 100%;background-position:${pos}px 0"></div>`;
      } else inner += `<div class="cl-strip rep" style="background-image:url('${s.strip}')"></div>`;
    }
    if (s.wave && (c.type === 'audio' || (c.type === 'video' && tr.main))) {
      const bgW = w * s.dur / Math.max(0.05, c.len), pos = -(c.in / s.dur) * bgW;
      inner += `<div class="cl-wave${c.type === 'video' ? ' low' : ''}" style="background-image:url('${s.wave}');background-size:${bgW}px 100%;background-position:${pos}px 0"></div>`;
    }
    const tags = [];
    if (isMedia(c) && (c.curve || (c.speed || 1) !== 1)) tags.push(c.curve ? 'Đường cong' : `${+(c.speed).toFixed(2)}×`);
    if (c.reverse) tags.push('Đảo');
    if (c.filter) tags.push((CAT.filters[c.filter.k] || {}).n || '');
    if (c.anim_in || c.anim_out || c.loop) tags.push('Hoạt ảnh');
    if (c.mask) tags.push('Mặt nạ');
    if (c.voice && c.voice !== 'none') tags.push(CAT.voices[c.voice]);
    inner += `<span class="cl-name">${svg(ICO.trk[c.type] || ICO.trk.video, 12)}<b>${esc(clipLabel(c))}</b>` +
      (tags.length ? `<em>${esc(tags.join(' · '))}</em>` : '') + `<i>${fmtS(D)}</i></span>`;
    if (sel.includes(c.id) && sel.length === 1 && c.kf) {
      const ts = new Set();
      Object.values(c.kf).forEach((pts) => pts.forEach((p) => ts.add(p[0])));
      ts.forEach((t) => { if (t <= D) inner += `<i class="cl-kf" data-kt="${t}" style="left:${t * pps}px" title="Khung hình chính ${fmt(c.start + t)}"></i>`; });
    }
    if (isMedia(c) && (c.fade_in || c.fade_out)) {
      if (c.fade_in) inner += `<i class="cl-fade l" style="width:${c.fade_in * pps}px"></i>`;
      if (c.fade_out) inner += `<i class="cl-fade r" style="width:${c.fade_out * pps}px"></i>`;
    }
    inner += '<i class="cl-h l" data-h="l"></i><i class="cl-h r" data-h="r"></i>';
    return `<div class="${cls.join(' ')}" data-id="${c.id}" style="left:${c.start * pps}px;width:${w}px" title="${esc(clipLabel(c))}">${inner}</div>`;
  }
  function headHtml(tr) {
    const label = tr.main ? 'Chính' : TNAME[tr.type];
    const b = (k, on, ico, ico2, tt) => `<button type="button" class="hd-b${on ? ' on' : ''}" data-th="${k}" title="${tt}" aria-label="${tt}" aria-pressed="${on}">${svg(on ? ico2 : ico, 14)}</button>`;
    let btns = b('lock', tr.lock, ICO.unlock, ICO.lock, tr.lock ? 'Mở khoá track' : 'Khoá track');
    if (tr.type !== 'audio') btns += b('hide', tr.hide, ICO.eye, ICO.eyeoff, tr.hide ? 'Hiện track' : 'Ẩn track');
    if (tr.type === 'video' || tr.type === 'audio') btns += b('mute', tr.mute, ICO.vol, ICO.mute, tr.mute ? 'Bật tiếng track' : 'Tắt tiếng track');
    return `<div class="tr-hd${tr.main ? ' main' : ''}">${svg(ICO.trk[tr.type], 14)}<span>${label}</span><span class="ed-grow"></span>${btns}</div>`;
  }
  function pipeRows() {
    if (!hasP()) return '';
    let out = '';
    const blk = (k, i, rg, cls, text, title) => {
      if (!rg) return '';
      const [a, b] = rg, on = selX && selX.k === k && String(selX.i ?? '') === String(i ?? '');
      return `<div class="pb ${cls}${on ? ' sel' : ''}" data-pk="${k}" data-pi="${i ?? ''}" style="left:${a * pps}px;width:${Math.max(4, (b - a) * pps)}px" title="${esc(title || text)}"><span>${esc(text)}</span></div>`;
    };
    const row = (name, html, title) => `<div class="tr-row pipe" style="height:${ROWH.pipe}px"><div class="tr-hd pipe" title="${esc(title)}">${svg(ICO.info, 13)}<span>${name}</span></div><div class="tr-lane">${html}</div></div>`;
    if (P.io && (P.io.intro || P.io.outro)) {
      let h = '';
      if (P.io.intro) h += blk('intro', '', mapRange(0, Di()), 'io', 'Intro' + (P.io.intro.title ? ' · ' + P.io.intro.title.replace(/\n/g, ' ') : ''), 'Intro tự động — bấm để sửa chữ');
      if (P.io.outro) h += blk('outro', '', mapRange(Di() + M(), Di() + M() + Do()), 'io', 'Outro · ' + (P.io.outro.name || ''), 'Outro tự động — bấm để sửa chữ');
      out += row('Intro · outro', h, 'Intro / outro tự động');
    }
    let look = '';
    if (P.band && P.blur_band) look += blk('band', '', mapRange(Di(), Di() + M()), 'band', 'Dải che phụ đề Trung');
    let nOther = 0;
    (P.boxes || []).forEach((b, k) => {
      look += blk('box', k, mapRange(b.t0 + Di(), b.t1 + Di()), 'box' + (b.off ? ' off' : ''), b.sub ? 'Xoá phụ đề Trung' : `Chữ Trung ${++nOther}`);
    });
    if (look) out += row('Che chữ', look, 'Vùng che / xoá chữ Trung của luồng tự động');
    if (P.mode === 'dub') {
      let ls = '';
      P.lines.forEach((l, n) => {
        const vk = l.vkey || l.gender || 'male', sn = /\d$/.test(vk) ? ' s' + vk.slice(-1) : '';
        const cls = (l.muted ? 'mute' : l.warn ? 'warn' : vk.startsWith('female') ? 'f' + sn : 'm' + sn) + (l.edited ? ' ed' : '');
        ls += blk('line', l.i, mapRange(l.start + Di(), l.end + Di()), 'line ' + cls, `${n + 1}. ${l.muted ? '(giọng gốc) ' : ''}${l.vi}`);
      });
      out += row('Lồng tiếng', ls, 'Câu lồng tiếng của luồng tự động');
    }
    let ss = '';
    (P.subs || []).forEach((c, n) => {
      const k = P.mode === 'dub' ? 'line' : 'sub', i = P.mode === 'dub' ? c.line : n;
      ss += blk(k, i, mapRange(c.start + Di(), c.end + Di()), 'sub' + (c.edited ? ' ed' : ''), c.text);
    });
    if (ss) out += row('Phụ đề', ss, 'Phụ đề Việt của luồng tự động');
    return out;
  }
  function drawTimeline() {
    if (!TL) return;
    const tot = totalDur(), W = Math.ceil(X(tot + Math.max(5, tot * 0.3)));
    const inner = $('nl-tl');
    inner.style.width = W + 'px';
    const step = [1 / FPS * 5, 0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => s * pps >= 70) || 120;
    let ticks = '';
    const end = W / pps;
    for (let t = 0; t <= end; t += step) ticks += `<span style="left:${t * pps}px">${fmt(t)}</span>`;
    for (let t = 0; t <= end; t += step / 5) ticks += `<i style="left:${t * pps}px"></i>`;
    let marks = '';
    (TL.markers || []).forEach((m, k) => { marks += `<b class="mk" data-mk="${k}" style="left:${m.t * pps}px;--mc:${m.c}" title="Điểm đánh dấu ${fmt(m.t)} — bấm đúp để bỏ"></b>`; });
    let rows = `<div class="tr-row ruler"><div class="tr-hd ruler"><span class="nl-rtime" id="nl-rtime">${fmt(T)}</span></div><div class="tr-lane" id="nl-ruler">${ticks}${marks}</div></div>`;
    rows += '<div class="tr-row tr-new" data-new="top"><div class="tr-hd"></div><div class="tr-lane"></div></div>';
    const vis = TL.tracks.filter((t) => !t.main && t.type !== 'audio');
    const aud = TL.tracks.filter((t) => t.type === 'audio');
    const rowOf = (tr) => {
      const h = tr.main ? ROWH.main : ROWH[tr.type];
      let cl = TL.clips.filter((c) => c.track === tr.id).map((c) => clipHtml(c, tr)).join('');
      if (tr.main) {
        const mc = mainClips();
        mc.forEach((c, k) => {
          const nx = mc[k + 1]; if (!nx) return;
          const td = transDur(c, nx), on = selX && selX.k === 'tr' && selX.id === c.id;
          cl += `<button type="button" class="trb${c.tr ? ' has' : ''}${on ? ' sel' : ''}" data-tr="${c.id}" style="left:${(nx.start + td / 2) * pps - 10}px" title="${c.tr ? 'Chuyển cảnh: ' + esc(CAT.transitions[c.tr.k]) : 'Thêm chuyển cảnh'}" aria-label="Chuyển cảnh">${svg(c.tr ? '<path d="M4 6l8 6-8 6zM20 6l-8 6 8 6z"/>' : ICO.plus, 12)}</button>`;
        });
      }
      return `<div class="tr-row k-${tr.type}${tr.main ? ' main' : ''}${tr.hide ? ' hidden' : ''}${tr.lock ? ' locked' : ''}" data-tr="${tr.id}" style="height:${h}px">${headHtml(tr)}<div class="tr-lane">${cl}</div></div>`;
    };
    rows += vis.map(rowOf).join('');
    rows += rowOf(mainTrack());
    rows += pipeRows();
    rows += aud.map(rowOf).join('');
    rows += '<div class="tr-row tr-new" data-new="bottom"><div class="tr-hd"></div><div class="tr-lane"></div></div>';
    rows += `<div class="nl-ph" id="nl-ph" style="left:${X(T)}px"><b></b></div>`;
    inner.innerHTML = rows;
  }
  function movePlayhead(follow) {
    const ph = $('nl-ph'); if (!ph) return;
    ph.style.left = X(T) + 'px';
    const rt = $('nl-rtime'); if (rt) rt.textContent = fmt(T);
    $('nl-tcur').textContent = fmt(T);
    if (follow) {
      const sc = $('nl-scroll'), x = X(T), vw = sc.clientWidth;
      if (x > sc.scrollLeft + vw - 40 || x < sc.scrollLeft + HD) sc.scrollLeft = Math.max(0, x - HD - 40);
    }
  }

  // ---------------- tương tác dòng thời gian ----------------
  function snapCands(skip) {
    const out = [0, T];
    TL.clips.forEach((c) => { if (!skip.has(c.id)) out.push(c.start, clipEnd(c)); });
    (TL.markers || []).forEach((m) => out.push(m.t));
    return out;
  }
  function snapT(t, cands) {
    if (!snapOn) return { t, hit: null };
    let best = null, bd = 9 / pps;
    for (const c of cands) { const d = Math.abs(c - t); if (d < bd) { bd = d; best = c; } }
    return best == null ? { t, hit: null } : { t: best, hit: best };
  }
  function showSnap(t) {
    let g = $('nl-snapline');
    if (t == null) { if (g) g.hidden = true; return; }
    if (!g) { g = document.createElement('div'); g.id = 'nl-snapline'; g.className = 'nl-snapline'; $('nl-tl').appendChild(g); }
    g.hidden = false; g.style.left = X(t) + 'px';
  }
  function rowAt(clientY) {
    const rows = [...document.querySelectorAll('#nl-tl .tr-row')];
    return rows.find((r) => { const b = r.getBoundingClientRect(); return clientY >= b.top && clientY < b.bottom; }) || null;
  }
  let drag = null;
  $('nl-tl').addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0) return;
    hideMenu();
    const el = ev.target;
    if (el.closest('.tr-hd')) return;
    const kf = el.closest('.cl-kf');
    if (kf) { const c = clipById(kf.closest('.cl').dataset.id); seek(c.start + Number(kf.dataset.kt)); return; }
    const trb = el.closest('.trb');
    if (trb) { sel = []; selX = { k: 'tr', id: trb.dataset.tr }; inspTab.tr = 'tr'; redraw(); return; }
    const mk = el.closest('.mk');
    if (mk) { seek(TL.markers[Number(mk.dataset.mk)].t); return; }
    const pb = el.closest('.pb');
    if (pb) { selectPipe(pb.dataset.pk, pb.dataset.pi); return; }
    const cl = el.closest('.cl');
    if (cl) {
      const c = clipById(cl.dataset.id), tr = trackOf(c);
      if (ev.ctrlKey || ev.metaKey || ev.shiftKey) {
        sel = sel.includes(c.id) ? sel.filter((x) => x !== c.id) : [...sel, c.id];
        selX = null; redraw(); return;
      }
      if (!sel.includes(c.id)) { sel = [c.id]; selX = null; redraw(); }
      if (tr.lock || locked()) return;
      const h = el.closest('.cl-h');
      drag = { kind: h ? 'trim' + h.dataset.h : 'move', id: c.id, x0: ev.clientX, y0: ev.clientY, moved: false,
        snap: snapshot(), orig: JSON.parse(JSON.stringify(c)), origs: sel.map((id) => JSON.parse(JSON.stringify(clipById(id)))),
        cands: snapCands(new Set(sel)), main: tr.main, grab: tAt(ev.clientX) - c.start };
      $('nl-tl').setPointerCapture(ev.pointerId);
      return;
    }
    // vùng trống / thước: tua; vùng trống của track: bỏ chọn
    if (!el.closest('.ruler')) { sel = []; selX = null; redraw(); }
    drag = { kind: 'scrub' };
    pause();
    seek(tAt(ev.clientX));
    $('nl-tl').setPointerCapture(ev.pointerId);
  });
  $('nl-tl').addEventListener('pointermove', (ev) => {
    if (!drag) return;
    if (drag.kind === 'scrub') { seek(tAt(ev.clientX)); return; }
    const dx = ev.clientX - drag.x0;
    if (!drag.moved && Math.abs(dx) < 4 && Math.abs(ev.clientY - drag.y0) < 6) return;
    drag.moved = true;
    const dt = dx / pps, c = clipById(drag.id), o = drag.orig;
    if (!c) return;
    if (drag.kind === 'move') {
      const row = rowAt(ev.clientY), rtr = row && row.dataset.tr ? TL.tracks.find((t) => t.id === row.dataset.tr) : null;
      const single = drag.origs.length === 1, tp = tAt(ev.clientX);
      if (single && (c.type === 'video' || c.type === 'image') && rtr && rtr.main && !rtr.lock) {
        insertMain(c, tp);                                   // trong track chính = đổi thứ tự; lớp phủ thả vào = chèn
        showSnap(null);
      } else {
        if (single && rtr && !rtr.main && !rtr.lock && ACCEPT[rtr.type].includes(c.type)) c.track = rtr.id;
        if (trackOf(c).main) insertMain(c, tp);
        else {
          let ns = Math.max(0, tp - drag.grab);
          const D = clipDur(c);
          const s1 = snapT(ns, drag.cands), s2 = snapT(ns + D, drag.cands);
          if (s1.hit != null && (s2.hit == null || Math.abs(s1.t - ns) <= Math.abs(s2.t - ns - D))) { ns = s1.t; showSnap(s1.hit); }
          else if (s2.hit != null) { ns = s2.t - D; showSnap(s2.hit); } else showSnap(null);
          const shift = ns - o.start;
          c.start = r4(ns);
          drag.origs.forEach((oo) => { const x = clipById(oo.id); if (x && x !== c && !trackOf(x).main) x.start = r4(Math.max(0, oo.start + shift)); });
        }
        layoutMain();
      }
    } else {
      const left = drag.kind === 'triml', D0 = clipDur(o);
      if (isMedia(c) && c.reverse) {
        // đoạn phát ngược: mép trái dòng thời gian = CUỐI nguồn, mép phải = ĐẦU nguồn
        const avg = o.len / D0, sd = (SRCS[c.src] || {}).dur || (o.in + o.len);
        if (left) {
          const nl = clamp(o.len - dt * avg, 0.1, sd - o.in);
          c.len = r4(nl);
          if (!drag.main) c.start = r4(o.start + D0 - clipDur(c));
        } else {
          const nl = clamp(o.len + dt * avg, 0.1, o.in + o.len);
          c.in = r4(o.in + o.len - nl); c.len = r4(nl);
        }
        showSnap(null);
      } else if (isMedia(c)) {
        const avg = o.len / D0, sd = (SRCS[c.src] || {}).dur || (o.in + o.len);
        if (left) {
          let nIn = clamp(o.in + dt * avg, 0, o.in + o.len - 0.1);
          if (!drag.main) { const st = snapT(o.start + (nIn - o.in) / avg, drag.cands); if (st.hit != null) { nIn = clamp(o.in + (st.t - o.start) * avg, 0, o.in + o.len - 0.1); } showSnap(st.hit); }
          c.in = r4(nIn); c.len = r4(o.in + o.len - nIn);
          if (!drag.main) c.start = r4(o.start + D0 - clipDur(c));
        } else {
          let nl = clamp(o.len + dt * avg, 0.1, sd - o.in);
          const st = snapT(o.start + nl / avg, drag.cands);
          if (st.hit != null && !drag.main) nl = clamp((st.t - o.start) * avg, 0.1, sd - o.in);
          showSnap(drag.main ? null : st.hit);
          c.len = r4(nl);
        }
      } else if (left) {
        let ns = drag.main ? o.start + dt : snapT(o.start + dt, drag.cands).t;
        ns = Math.min(ns, o.start + o.dur - 0.1);
        if (!drag.main) ns = Math.max(0, ns);
        c.dur = r4(o.start + o.dur - ns);
        if (!drag.main) c.start = r4(ns);
        showSnap(null);
      } else {
        const st = drag.main ? { t: o.start + o.dur + dt, hit: null } : snapT(o.start + o.dur + dt, drag.cands);
        c.dur = r4(Math.max(0.1, st.t - o.start)); showSnap(st.hit);
      }
      layoutMain();
    }
    drawTimeline();
    if (drag.kind !== 'move') renderFrame();
  });
  $('nl-tl').addEventListener('pointerup', () => {
    if (!drag) return;
    const d = drag; drag = null; showSnap(null);
    if (d.kind === 'scrub' || !d.moved) return;
    undoS.push(d.snap); redoS.length = 0; lastKey = '';
    // thả lên chỗ đã có đoạn khác: đưa sang track mới (như CapCut)
    const c = clipById(d.id);
    if (c && d.kind === 'move') {
      const tr = trackOf(c);
      if (!tr.main) {
        for (const oo of d.origs) {
          const x = clipById(oo.id); if (!x) continue;
          const t2 = trackOf(x);
          if (!t2.main && overlaps(t2, x.start, clipEnd(x), x.id)) {
            const idx = TL.tracks.indexOf(t2);
            x.track = newTrack(t2.type, t2.type === 'audio' ? null : idx).id;
            if (t2.type === 'audio') { const nt = TL.tracks.pop(); TL.tracks.splice(idx + 1, 0, nt); }
          }
        }
      }
    }
    tidy(); editVer++; scheduleSave(); redraw();
  });
  $('nl-tl').addEventListener('dblclick', (ev) => {
    const mk = ev.target.closest('.mk');
    if (mk) { change(() => TL.markers.splice(Number(mk.dataset.mk), 1)); return; }
    const cl = ev.target.closest('.cl');
    if (cl) { const c = clipById(cl.dataset.id); if (c.type === 'text') { inspTab.text = 'text'; drawInspector(); const ta = $('in-text'); if (ta) { ta.focus(); ta.select(); } } }
  });
  $('nl-tl').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-th]');
    if (!b) return;
    const tr = TL.tracks.find((t) => t.id === b.closest('.tr-row').dataset.tr);
    if (tr) change(() => { tr[b.dataset.th] = !tr[b.dataset.th]; });
  });
  $('nl-tl').addEventListener('contextmenu', (ev) => {
    ev.preventDefault();
    const cl = ev.target.closest('.cl');
    if (cl) { if (!sel.includes(cl.dataset.id)) { sel = [cl.dataset.id]; selX = null; redraw(); } clipMenu(ev.clientX, ev.clientY); }
    else showMenu(ev.clientX, ev.clientY, [['paste', 'Dán', 'Ctrl+V', !clipboard], ['marker', 'Thêm điểm đánh dấu', 'M']]);
  });
  $('nl-scroll').addEventListener('wheel', (ev) => {
    if (ev.ctrlKey || ev.metaKey) { ev.preventDefault(); setZoom(pps * (ev.deltaY < 0 ? 1.15 : 1 / 1.15), tAt(ev.clientX)); }
    else if (ev.shiftKey) { ev.preventDefault(); $('nl-scroll').scrollLeft += ev.deltaY; }
  }, { passive: false });
  $('nl-zoom').addEventListener('input', () => setZoom(sliderToZoom(Number($('nl-zoom').value)), T));
  $('nl-zin').addEventListener('click', () => setZoom(pps * 1.3, T));
  $('nl-zout').addEventListener('click', () => setZoom(pps / 1.3, T));
  $('nl-zfit').addEventListener('click', () => { userZoom = false; fitZoom(); drawTimeline(); $('nl-scroll').scrollLeft = 0; });
  $('nl-snap').addEventListener('click', () => { snapOn = !snapOn; $('nl-snap').setAttribute('aria-pressed', String(snapOn)); });
  window.addEventListener('resize', () => { if (TL && !userZoom) { fitZoom(); drawTimeline(); } layoutStage(); });

  // ---------------- kéo từ thư viện / máy tính thả vào dòng thời gian ----------------
  let dragItem = null;
  function dropTarget(ev) {
    const row = rowAt(ev.clientY);
    return { t: tAt(ev.clientX), row };
  }
  $('nl-tl').addEventListener('dragover', (ev) => {
    if (!dragItem && !(ev.dataTransfer && [...ev.dataTransfer.types].includes('Files'))) return;
    ev.preventDefault();
    document.querySelectorAll('#nl-tl .drop-on').forEach((x) => x.classList.remove('drop-on'));
    const { row } = dropTarget(ev);
    if (row && !row.classList.contains('ruler') && !row.classList.contains('pipe')) row.classList.add('drop-on');
    if (dragItem && dragItem.k === 'trans') {
      const cl = ev.target.closest('.cl'); document.querySelectorAll('.cl.drop-on').forEach((x) => x.classList.remove('drop-on'));
      if (cl) cl.classList.add('drop-on');
    }
  });
  $('nl-tl').addEventListener('dragleave', (ev) => { if (!ev.relatedTarget || !$('nl-tl').contains(ev.relatedTarget)) document.querySelectorAll('#nl-tl .drop-on').forEach((x) => x.classList.remove('drop-on')); });
  $('nl-tl').addEventListener('drop', async (ev) => {
    ev.preventDefault();
    document.querySelectorAll('#nl-tl .drop-on').forEach((x) => x.classList.remove('drop-on'));
    const { t, row } = dropTarget(ev);
    if (ev.dataTransfer.files && ev.dataTransfer.files.length && !dragItem) {
      const items = await uploadFiles(ev.dataTransfer.files);
      let at = t;
      for (const it of items) { const c = addItem(it, at, row); if (c) at = clipEnd(c); }
      return;
    }
    const it = dragItem; dragItem = null;
    if (!it) return;
    if (it.k === 'trans') {
      const cl = ev.target.closest('.cl'), c = cl && clipById(cl.dataset.id);
      if (c && trackOf(c).main) applyTransition(it.key, c, t);
      else toast('Thả chuyển cảnh vào chỗ nối 2 đoạn trên track chính', true);
      return;
    }
    if (it.k === 'filter' && ev.target.closest('.cl')) {
      const c = clipById(ev.target.closest('.cl').dataset.id);
      if (c && (c.type === 'video' || c.type === 'image')) { change(() => { c.filter = { k: it.key, amt: 1 }; }); sel = [c.id]; redraw(); return; }
    }
    if (it.src && !SRCS[it.src]) await ensureSrc(it.src);
    addItem(it, t, row);
  });
  function addItem(it, t, row) {
    if (locked()) { toast(N.why_locked, true); return null; }
    const c = newClipFrom(it);
    if (!c) { toast('Nguồn này chưa sẵn sàng', true); return null; }
    let trackId = null;
    if (row) {
      if (row.dataset.tr) trackId = row.dataset.tr;
      else if (row.dataset.new === 'top' && c.type !== 'audio') trackId = '__top';
    }
    change(() => {
      if (trackId === '__top') { const tr = newTrack(trackTypeFor(c.type), 0); place(c, t, tr.id); }
      else if (!trackId && (c.type === 'video' || c.type === 'image') && !mainClips().length) insertMain(c, t);
      else place(c, t, trackId);
    });
    sel = [c.id]; selX = null; redraw();
    return c;
  }
  function applyTransition(key, c, t) {
    const mc = mainClips(), k = mc.indexOf(c);
    // gần mép trái thì là chỗ nối với đoạn trước
    let a = c;
    if (t != null && t < c.start + clipDur(c) / 2 && k > 0) a = mc[k - 1];
    if (mc.indexOf(a) === mc.length - 1) { toast('Chuyển cảnh cần 2 đoạn liền nhau', true); return; }
    change(() => { a.tr = { k: key, d: (a.tr && a.tr.d) || 0.5 }; });
    sel = []; selX = { k: 'tr', id: a.id }; redraw();
  }

  // ======================================================================================================================
  // Trình phát: ghép lớp bằng DOM theo đúng thứ tự track (track chính dưới cùng)
  // ======================================================================================================================
  let SW = 360, SH = 640;                 // cỡ khung xem (px)
  const pool = new Map();                 // id đoạn -> {wrap, media, kind, key}
  const DR = $('nl-draft');
  function canvasAspect() {
    const m = SRCS.main || { w: 1080, h: 1920 };
    const r = TL ? TL.canvas.ratio : 'keep';
    if (r === 'keep') return [m.w || 1080, m.h || 1920];
    const [a, b] = r.split(':').map(Number); return [a, b];
  }
  function layoutStage() {
    if (!TL) return;
    const f = $('nl-frame'), [a, b] = canvasAspect();
    const fw = f.clientWidth - 24, fh = f.clientHeight - 24;
    const k = Math.min(fw / a, fh / b);
    SW = Math.max(40, Math.floor(a * k)); SH = Math.max(40, Math.floor(b * k));
    const cv = $('nl-canvas');
    cv.style.width = SW + 'px'; cv.style.height = SH + 'px';
    const bg = $('nl-bg'); bg.width = 64; bg.height = Math.max(16, Math.round(64 * b / a));
    renderFrame();
  }
  new ResizeObserver(() => layoutStage()).observe($('nl-frame'));

  function cssAdj(adj, amt = 1) {
    if (!adj) return '';
    const g = (k) => (adj[k] || 0) * amt;
    const f = [];
    const br = 1 + g('bright') * 0.6 + g('expo') * 0.7 + g('hl') * 0.15 + g('sh') * 0.15;
    if (Math.abs(br - 1) > 1e-3) f.push(`brightness(${br.toFixed(3)})`);
    const ct = 1 + g('contrast') - g('fade') * 0.35;
    if (Math.abs(ct - 1) > 1e-3) f.push(`contrast(${ct.toFixed(3)})`);
    const st = 1 + g('sat');
    if (Math.abs(st - 1) > 1e-3) f.push(`saturate(${Math.max(0, st).toFixed(3)})`);
    if (g('hue')) f.push(`hue-rotate(${g('hue').toFixed(1)}deg)`);
    if (g('temp') > 0) f.push(`sepia(${(g('temp') * 0.35).toFixed(3)})`);
    if (g('temp') < 0) f.push(`hue-rotate(${(g('temp') * -12).toFixed(1)}deg)`);
    if (g('tint')) f.push(`hue-rotate(${(g('tint') * -18).toFixed(1)}deg)`);
    return f.join(' ');
  }
  function clipCss(c) {
    let f = cssAdj(c.adj);
    if (c.filter && CAT.filters[c.filter.k]) f += ' ' + cssAdj(CAT.filters[c.filter.k].adj, c.filter.amt);
    return f.trim();
  }
  const FX_CSS = {
    blur: (k) => `blur(${(1 + 5 * k).toFixed(1)}px)`, bw: () => 'grayscale(1) contrast(1.15)', sepia: () => 'sepia(.85)',
    invert: () => 'invert(1)', warm: (k) => `sepia(${(0.15 + 0.3 * k).toFixed(2)}) saturate(1.15)`,
    cool: (k) => `hue-rotate(${(8 + 14 * k).toFixed(0)}deg) saturate(.9)`, dream: (k) => `brightness(${(1.08 + 0.1 * k).toFixed(2)}) contrast(.9)`,
    vhs: () => 'saturate(1.3) contrast(1.1)', sketch: () => 'grayscale(1) contrast(2) invert(1)', rgb: () => 'saturate(1.2)',
    glitch: () => 'saturate(1.3)', vignette: () => '', grain: () => 'contrast(1.05)',
  };
  function maskCss(c, w, h) {
    const m = c.mask; if (!m) return '';
    const cx = m.x * w, cy = m.y * h, mw = m.w * w / 2, mh = m.h * h / 2;
    let shape;
    switch (m.k) {
      case 'rect': shape = `<rect x="${cx - mw}" y="${cy - mh}" width="${2 * mw}" height="${2 * mh}"/>`; break;
      case 'circle': shape = `<ellipse cx="${cx}" cy="${cy}" rx="${mw}" ry="${mh}"/>`; break;
      case 'linear': shape = `<rect x="${-w}" y="${cy}" width="${3 * w}" height="${3 * h}"/>`; break;
      case 'mirror': shape = `<rect x="${-w}" y="${cy - mh}" width="${3 * w}" height="${2 * mh}"/>`; break;
      case 'heart': { const r = mw / 2; shape = `<ellipse cx="${cx - mw / 2}" cy="${cy - mh + r}" rx="${mw / 2}" ry="${r}"/><ellipse cx="${cx + mw / 2}" cy="${cy - mh + r}" rx="${mw / 2}" ry="${r}"/><polygon points="${cx - mw},${cy - mh + r * 1.2} ${cx + mw},${cy - mh + r * 1.2} ${cx},${cy + mh}"/>`; break; }
      case 'star': { const pts = []; for (let i = 0; i < 10; i++) { const r = i % 2 ? 0.42 : 1, a = -Math.PI / 2 + i * Math.PI / 5; pts.push(`${cx + mw * r * Math.cos(a)},${cy + mh * r * Math.sin(a)}`); } shape = `<polygon points="${pts.join(' ')}"/>`; break; }
      default: return '';
    }
    const blur = m.feather ? Math.max(1, m.feather * Math.min(w, h) * 0.15) : 0;
    const svgm = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">` +
      (blur ? `<filter id="f" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="${blur}"/></filter>` : '') +
      (m.inv ? `<rect width="${w}" height="${h}" fill="#fff"/>` : '') +
      `<g fill="${m.inv ? '#000' : '#fff'}" transform="rotate(${m.rot} ${cx} ${cy})"${blur ? ' filter="url(#f)"' : ''}>${shape}</g></svg>`;
    return `url("data:image/svg+xml,${encodeURIComponent(svgm)}")`;
  }
  function textHtml(c, chars) {
    const t = c.text;
    if (chars >= 1) return esc(t);
    const n = Math.round(t.length * chars);
    return esc(t.slice(0, n)) + `<span style="opacity:0">${esc(t.slice(n))}</span>`;
  }
  function hueShift(hex, h) {
    const r = parseInt(hex.slice(1, 3), 16) / 255, g = parseInt(hex.slice(3, 5), 16) / 255, b = parseInt(hex.slice(5, 7), 16) / 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2; let hh = 0, s = 0;
    if (mx !== mn) {
      const d = mx - mn; s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
      hh = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; hh /= 6;
    }
    return `hsl(${(((hh + h) % 1) * 360).toFixed(0)} ${(Math.max(0.6, s) * 100).toFixed(0)}% ${(l * 100).toFixed(0)}%)`;
  }
  function ensureEl(c) {
    const s = SRCS[c.src] || {};
    const key = c.type + '|' + (c.src || '') + '|' + (s.url || '');
    let p = pool.get(c.id);
    if (p && p.key === key) return p;
    if (p) dropEl(c.id);
    const wrap = document.createElement('div');
    wrap.className = 'ly k-' + c.type; wrap.dataset.id = c.id;
    let media = null;
    if (c.type === 'video') {
      media = document.createElement('video'); media.playsInline = true; media.preload = 'auto'; media.src = s.url;
      // chưa phát / tua lần nào thì WebView chưa giải mã khung đầu -> khung xem đen lúc mới mở: tua khẽ để có hình
      const m = media; m.addEventListener('loadedmetadata', () => { if (m.paused && m.currentTime === 0) m.currentTime = 0.001; }, { once: true });
    }
    else if (c.type === 'image' || c.type === 'sticker') { media = document.createElement('img'); media.src = s.url; media.draggable = false; }
    else if (c.type === 'audio') { media = document.createElement('audio'); media.preload = 'auto'; media.src = s.url; }
    else if (c.type === 'text') { media = document.createElement('div'); media.className = 'ly-text'; }
    if (media && c.type !== 'audio') wrap.appendChild(media);
    p = { wrap, media, key, kind: c.type };
    pool.set(c.id, p);
    if (c.type !== 'audio') $('nl-layers').appendChild(wrap);
    return p;
  }
  function dropEl(id) {
    const p = pool.get(id); if (!p) return;
    if (p.media && p.media.pause) { try { p.media.pause(); p.media.removeAttribute('src'); p.media.load && p.media.load(); } catch (e) { /* bỏ */ } }
    p.wrap.remove(); pool.delete(id);
  }
  // thứ tự vẽ: track chính dưới cùng, track hình theo thứ tự từ dưới lên
  function zOrder() {
    const vis = TL.tracks.filter((t) => t.type !== 'audio');
    return [...vis].reverse();
  }
  function transFor(c) {
    // đoạn c của track chính đang trong vùng chuyển cảnh với đoạn trước -> {k, p}
    const mc = mainClips(), k = mc.indexOf(c);
    if (k <= 0) return null;
    const a = mc[k - 1], td = transDur(a, c);
    if (!td || T >= c.start + td) return null;
    return { k: a.tr.k, p: clamp((T - c.start) / td, 0, 1) };
  }
  function renderFrame() {
    if (!TL || !CAT) return;
    const W = SW, H = SH;
    const live = new Set();
    let z = 1, fx = [], ov = '', mainEl = null;
    for (const tr of zOrder()) {
      if (tr.type === 'effect' || tr.type === 'adjust') {
        if (tr.hide) continue;
        TL.clips.filter((c) => c.track === tr.id && T >= c.start && T < clipEnd(c)).forEach((c) => {
          if (c.type === 'effect') { const f = FX_CSS[c.k]; if (f) fx.push(f(c.amt)); if (c.k === 'vignette' || c.k === 'letterbox') ov += c.k + ' '; }
          else if (c.type === 'filter') fx.push(cssAdj((CAT.filters[c.k] || {}).adj, c.amt));
          else fx.push(cssAdj(c.adj));
        });
        continue;
      }
      for (const c of TL.clips) {
        if (c.track !== tr.id || tr.hide) continue;
        const D = clipDur(c);
        if (!(T >= c.start - 1e-4 && T < c.start + D)) continue;
        const p = ensureEl(c); live.add(c.id);
        const tau = T - c.start, vs = vstate(c, tau), w = p.wrap, s = SRCS[c.src] || {};
        w.style.display = ''; w.style.zIndex = z++;
        let op = vs.a, extraT = '', clip = '';
        if (tr.main) {
          const tf = transFor(c);
          if (tf) {
            const q = tf.p, k = tf.k;
            if (/^(slide|smooth|cover)/.test(k)) {
              const d = /left$/.test(k) ? [1, 0] : /right$/.test(k) ? [-1, 0] : /up$/.test(k) ? [0, 1] : [0, -1];
              extraT = `translate(${(d[0] * (1 - q) * W).toFixed(1)}px,${(d[1] * (1 - q) * H).toFixed(1)}px) `;
            } else if (/^wipe/.test(k)) {
              const r = (1 - q) * 100;
              clip = k === 'wipeleft' ? `inset(0 0 0 ${r}%)` : k === 'wiperight' ? `inset(0 ${r}% 0 0)` : k === 'wipeup' ? `inset(${r}% 0 0 0)` : `inset(0 0 ${r}% 0)`;
            } else if (/circle|radial|zoomin/.test(k)) clip = `circle(${(q * 75).toFixed(1)}% at 50% 50%)`;
            else if (/open|close/.test(k)) clip = /^horz/.test(k) ? `inset(${((1 - q) * 50).toFixed(1)}% 0)` : `inset(0 ${((1 - q) * 50).toFixed(1)}%)`;
            else op *= q;
          }
          if (!mainEl && (c.type === 'video' || c.type === 'image')) mainEl = p.media;
        }
        w.style.opacity = clamp(op, 0, 1).toFixed(3);
        w.style.mixBlendMode = BLEND_CSS[c.blend] || '';
        w.style.clipPath = clip;
        const fl = `scale(${(vs.s * (c.flip_h ? -1 : 1)).toFixed(4)},${(vs.s * (c.flip_v ? -1 : 1)).toFixed(4)})`;
        if (c.type === 'text') {
          const fr = (CAT.fonts[c.font] || {}).ratio || 0.8, fs = c.size * H;
          const m = p.media, html = textHtml(c, vs.chars);
          if (m.dataset.h !== html) { m.innerHTML = html; m.dataset.h = html; }
          Object.assign(m.style, {
            fontFamily: `nlf-${c.font}`, fontSize: (fs * fr).toFixed(2) + 'px', lineHeight: fs.toFixed(2) + 'px',
            color: vs.hue != null ? hueShift(c.color, vs.hue) : c.color, textAlign: c.align,
            fontWeight: c.bold || (c.font === 'bvp7' || c.font === 'chakra') ? '700' : '400', fontStyle: c.italic ? 'italic' : 'normal',
            textDecoration: c.underline ? 'underline' : 'none', letterSpacing: (c.spacing * fs).toFixed(2) + 'px',
            webkitTextStroke: c.stroke_w ? `${(c.stroke_w * fs * 2).toFixed(2)}px ${c.stroke}` : '0',
            textShadow: c.shadow ? `${(fs * 0.06).toFixed(1)}px ${(fs * 0.06).toFixed(1)}px 0 ${c.shadow_color}` : 'none',
            background: c.bg ? hexA(c.bg_color, c.bg_alpha) : 'transparent', padding: c.bg ? `${(fs * 0.12).toFixed(1)}px ${(fs * 0.25).toFixed(1)}px` : '0',
            filter: vs.blur > 0.3 ? `blur(${(vs.blur * H / 1920).toFixed(1)}px)` : '',
          });
          w.style.transform = `translate(${(vs.x * W).toFixed(1)}px,${(vs.y * H).toFixed(1)}px) translate(-50%,-50%) rotate(${vs.r.toFixed(2)}deg) ${fl}`;
          w.style.width = ''; w.style.height = '';
          w.style.webkitMaskImage = '';
        } else {
          const cr = c.crop || {}, w0 = s.w || 100, h0 = s.h || 100;
          const cw = w0 * (1 - (cr.l || 0) - (cr.r || 0)), ch = h0 * (1 - (cr.t || 0) - (cr.b || 0));
          const base = Math.min(W / cw, H / ch), ww = cw * base, hh = ch * base;
          w.style.width = ww.toFixed(1) + 'px'; w.style.height = hh.toFixed(1) + 'px';
          Object.assign(p.media.style, { width: (w0 * base).toFixed(1) + 'px', height: (h0 * base).toFixed(1) + 'px',
            left: (-(cr.l || 0) * w0 * base).toFixed(1) + 'px', top: (-(cr.t || 0) * h0 * base).toFixed(1) + 'px', filter: clipCss(c) });
          w.style.transform = `${extraT}translate(${(vs.x * W - ww / 2).toFixed(1)}px,${(vs.y * H - hh / 2).toFixed(1)}px) rotate(${vs.r.toFixed(2)}deg) ${fl}`;
          const mk = c.mask ? maskCss(c, Math.round(ww), Math.round(hh)) : '';
          if (w.dataset.mk !== mk) { w.style.webkitMaskImage = mk; w.style.webkitMaskSize = '100% 100%'; w.dataset.mk = mk; }
        }
      }
    }
    // track tiếng: chỉ cần phần tử để phát
    TL.clips.forEach((c) => {
      if (c.type === 'audio' && T >= c.start - 2 && T < clipEnd(c)) { ensureEl(c); live.add(c.id); }
      if (c.type === 'video' && !live.has(c.id) && T >= c.start - 2 && T < c.start) { const p = ensureEl(c); p.wrap.style.display = 'none'; live.add(c.id); }
    });
    for (const [id, p] of pool) {
      if (!live.has(id)) {
        if (!clipById(id) || pool.size > 24) dropEl(id);
        else { p.wrap.style.display = 'none'; if (p.media && p.media.pause && !p.media.paused) p.media.pause(); }
      }
    }
    // hiệu ứng / bộ lọc / lớp chỉnh màu: áp lên ảnh đã ghép (xem nhanh)
    const flt = fx.filter(Boolean).join(' ');
    $('nl-layers').style.filter = flt;
    $('nl-canvas').classList.toggle('fx-vig', ov.includes('vignette'));
    $('nl-canvas').classList.toggle('fx-lb', ov.includes('letterbox'));
    drawBg(mainEl);
    syncMedia();
    drawGizmo();
    drawDraftSub();
  }
  const BLEND_CSS = { multiply: 'multiply', screen: 'screen', overlay: 'overlay', darken: 'darken', lighten: 'lighten', softlight: 'soft-light', hardlight: 'hard-light', difference: 'difference', addition: 'plus-lighter' };
  const hexA = (hex, a) => `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${a})`;
  let bgT = 0;
  function drawBg(el) {
    const cv = TL.canvas, bg = $('nl-bg'), box = $('nl-canvas');
    box.style.background = cv.bg === 'color' ? cv.bg_color : '#000';
    box.style.backgroundImage = cv.bg === 'image' && cv.bg_image ? `url('/tpl/asset/${cv.bg_image}')` : '';
    bg.hidden = cv.bg !== 'blur';
    if (cv.bg !== 'blur' || !el) return;
    const now = performance.now();
    if (playing && now - bgT < 66) return;
    bgT = now;
    bg.style.filter = `blur(${(2 + 10 * cv.bg_blur).toFixed(1)}px) brightness(.94)`;
    try {
      const ctx = bg.getContext('2d'), iw = el.videoWidth || el.naturalWidth, ih = el.videoHeight || el.naturalHeight;
      if (!iw || !ih) return;
      const k = Math.max(bg.width / iw, bg.height / ih);
      ctx.drawImage(el, (bg.width - iw * k) / 2, (bg.height - ih * k) / 2, iw * k, ih * k);
    } catch (e) { /* khung chưa sẵn */ }
  }

  // ---------------- đồng bộ video / tiếng theo vạch phát ----------------
  function clipVolume(c, tau) {
    const tr = trackOf(c);
    if (c.mute || (tr && tr.mute)) return 0;
    let v = kfValue((c.kf || {}).volume, tau, c.volume ?? 1);
    const D = clipDur(c);
    if (c.fade_in && tau < c.fade_in) v *= tau / c.fade_in;
    if (c.fade_out && D - tau < c.fade_out) v *= Math.max(0, (D - tau) / c.fade_out);
    return v;
  }
  let draftOn = false;
  function syncMedia() {
    let draftClip = null, draftVol = 1;
    for (const [id, p] of pool) {
      const c = clipById(id), m = p.media;
      if (!c || !m || !(m instanceof HTMLMediaElement)) continue;
      const D = clipDur(c), active = T >= c.start && T < c.start + D, tr = trackOf(c);
      if (!active) {
        if (!m.paused) m.pause();
        const want = srcAt(c, 0);
        if (m.readyState >= 1 && Math.abs(m.currentTime - want) > 0.1 && T < c.start) m.currentTime = want;
        continue;
      }
      const tau = T - c.start, want = srcAt(c, tau);
      let vol = clipVolume(c, tau);
      if (tr && tr.main && c.src === 'main' && hasP() && P.draft && want >= Di() && want < Di() + M()) { draftClip = c; draftVol = vol; vol = 0; }
      m.muted = vol <= 0.001; m.volume = clamp(vol, 0, 1);
      if (playing && !c.reverse) {
        const rate = clamp(speedAt(c, tau), 0.0625, 16);
        if (Math.abs(m.playbackRate - rate) > 0.01) m.playbackRate = rate;
        if (m.readyState >= 1 && Math.abs(m.currentTime - want) > 0.3) m.currentTime = want;
        if (m.paused) m.play().catch(() => {});
      } else {
        if (!m.paused) m.pause();
        if (m.readyState >= 1 && Math.abs(m.currentTime - want) > (playing ? 0.08 : 0.03)) m.currentTime = want;
      }
    }
    // bản nháp lồng tiếng (đã sửa câu, chưa xuất): tiếng trộn lại thay tiếng của video chính
    if (draftClip && DR.src) {
      const want = srcAt(draftClip, T - draftClip.start) - Di();
      // bản nháp theo đúng âm lượng / tắt tiếng / fade của đoạn chính (như tiếng video nó thay)
      DR.muted = draftVol <= 0.001; DR.volume = clamp(draftVol, 0, 1);
      if (playing && !draftClip.reverse) {
        DR.playbackRate = clamp(speedAt(draftClip, T - draftClip.start), 0.0625, 16);
        if (Math.abs(DR.currentTime - want) > 0.2) DR.currentTime = want;
        if (DR.paused) DR.play().catch(() => {});
      } else { if (!DR.paused) DR.pause(); if (Math.abs(DR.currentTime - want) > 0.05) { try { DR.currentTime = want; } catch (e) { /* chưa nạp */ } } }
      draftOn = true;
    } else if (draftOn || !DR.paused) { DR.pause(); draftOn = false; }
  }
  // phụ đề mới của câu đã sửa (bản nháp): hiện đè lên dải phụ đề
  function drawDraftSub() {
    let o = $('nl-dsub');
    const show = hasP() && P.draft;
    if (!show) { if (o) o.hidden = true; return; }
    if (!o) { o = document.createElement('div'); o.id = 'nl-dsub'; o.className = 'nl-dsub'; $('nl-canvas').appendChild(o); }
    const mc = mainClips().find((c) => c.src === 'main' && T >= c.start && T < clipEnd(c));
    const t = mc ? srcAt(mc, T - mc.start) - Di() : -1;
    const cue = (P.subs || []).find((c) => t >= c.start && t < c.end && (P.mode === 'dub' ? (P.lines.find((l) => l.i === c.line) || {}).edited : c.edited));
    if (!cue) { o.hidden = true; return; }
    o.style.top = ((P.band ? (P.band[0] + P.band[1]) / 2 : 0.8) * 100) + '%';
    o.textContent = cue.text; o.hidden = false;
  }

  // ---------------- phát ----------------
  let clockT0 = 0, clockP0 = 0;
  function play() {
    if (!TL) return;
    if (T >= totalDur() - 0.02) T = 0;
    playing = true; clockT0 = T; clockP0 = performance.now(); stopAt = null;
    hidePreview();
    setPlayIcon();
  }
  function pause() { stopAt = null; if (!playing) return; playing = false; setPlayIcon(); renderFrame(); }
  const togglePlay = () => (playing ? pause() : play());
  function seek(t) {
    T = clamp(t, 0, totalDur());
    if (playing) { clockT0 = T; clockP0 = performance.now(); }
    movePlayhead(false); renderFrame();
    if (!playing) drawInspectorLive();
  }
  function setPlayIcon() { $('nl-play').innerHTML = svg(playing ? ICO.pause : ICO.play, 22); $('nl-play').setAttribute('aria-label', playing ? 'Dừng' : 'Phát'); }
  function tick() {
    if (playing && TL) {
      T = clockT0 + (performance.now() - clockP0) / 1000;
      const tot = totalDur();
      if (T >= tot) { T = tot; playing = false; setPlayIcon(); }
      if (stopAt != null && T >= stopAt) { stopAt = null; playing = false; setPlayIcon(); }
      movePlayhead(true); renderFrame();
    }
    requestAnimationFrame(tick);
  }
  let stopAt = null;
  function playRange(a, b) { seek(a); play(); stopAt = b; }      // play() xoá stopAt cũ -> đặt sau
  $('nl-play').addEventListener('click', togglePlay);
  $('nl-home').addEventListener('click', () => { pause(); seek(0); $('nl-scroll').scrollLeft = 0; });
  $('nl-end').addEventListener('click', () => { pause(); seek(totalDur()); movePlayhead(true); });
  $('nl-full').addEventListener('click', () => { const f = $('nl-frame'); if (document.fullscreenElement) document.exitFullscreen(); else f.requestFullscreen().catch(() => {}); });

  // ---------------- khung chỉnh trên video (di chuyển / thu phóng / xoay) ----------------
  function gizmoClip() {
    if (sel.length !== 1) return null;
    const c = clipById(sel[0]);
    if (!c || !['video', 'image', 'sticker', 'text'].includes(c.type)) return null;
    if (!(T >= c.start && T < clipEnd(c)) || trackOf(c).hide) return null;
    return c;
  }
  function boxOf(c) {
    const p = pool.get(c.id); if (!p) return null;
    const vs = vstate(c, T - c.start);
    let w = p.wrap.offsetWidth, h = p.wrap.offsetHeight;
    return { cx: vs.x * SW, cy: vs.y * SH, w: w * vs.s, h: h * vs.s, r: vs.r, vs };
  }
  function drawGizmo() {
    const g = $('nl-gizmo'), c = gizmoClip();
    if (!c || locked()) { g.hidden = true; return; }
    const b = boxOf(c); if (!b) { g.hidden = true; return; }
    g.hidden = false;
    Object.assign(g.style, { width: Math.abs(b.w) + 'px', height: Math.abs(b.h) + 'px',
      transform: `translate(${b.cx - Math.abs(b.w) / 2}px,${b.cy - Math.abs(b.h) / 2}px) rotate(${b.r}deg)` });
  }
  let gz = null;
  $('nl-canvas').addEventListener('pointerdown', (ev) => {
    if (ev.button !== 0 || !TL) return;
    const h = ev.target.closest('[data-gz]');
    const rect = $('nl-canvas').getBoundingClientRect();
    const px = ev.clientX - rect.left, py = ev.clientY - rect.top;
    let c = gizmoClip();
    if (!h) {
      // chọn lớp trên cùng dưới con trỏ
      const hits = document.elementsFromPoint(ev.clientX, ev.clientY).map((e) => e.closest && e.closest('.ly')).filter(Boolean);
      const top = hits.find((x) => { const cc = clipById(x.dataset.id); return cc && !trackOf(cc).lock; });
      if (!top && !(c && ev.target.closest('#nl-gizmo'))) { if (sel.length) { sel = []; selX = null; redraw(); } return; }
      if (top && (!c || (top.dataset.id !== c.id && !ev.target.closest('#nl-gizmo')))) { sel = [top.dataset.id]; selX = null; redraw(); c = gizmoClip(); }
    }
    if (!c || locked() || trackOf(c).lock) return;
    const b = boxOf(c); if (!b) return;
    const tau = T - c.start;
    gz = { kind: h ? h.dataset.gz : 'm', id: c.id, px, py, cx: b.cx, cy: b.cy, snap: snapshot(), moved: false,
      x0: kfValue((c.kf || {}).x, tau, c.x), y0: kfValue((c.kf || {}).y, tau, c.y), s0: kfValue((c.kf || {}).scale, tau, c.scale),
      r0: kfValue((c.kf || {}).rot, tau, c.rot), d0: Math.hypot(px - b.cx, py - b.cy), a0: Math.atan2(py - b.cy, px - b.cx) };
    $('nl-canvas').setPointerCapture(ev.pointerId);
    ev.preventDefault();
  });
  $('nl-canvas').addEventListener('pointermove', (ev) => {
    if (!gz) return;
    const c = clipById(gz.id); if (!c) return;
    const rect = $('nl-canvas').getBoundingClientRect();
    const px = ev.clientX - rect.left, py = ev.clientY - rect.top;
    if (!gz.moved && Math.hypot(px - gz.px, py - gz.py) < 3) return;
    gz.moved = true;
    const gv = $('nl-gv'), gh = $('nl-gh');
    if (gz.kind === 'm') {
      let x = gz.x0 + (px - gz.px) / SW, y = gz.y0 + (py - gz.py) / SH;
      const sx = Math.abs(x - 0.5) * SW < 6, sy = Math.abs(y - 0.5) * SH < 6;
      if (sx) x = 0.5; if (sy) y = 0.5;
      gv.hidden = !sx; gh.hidden = !sy;
      setProp(c, 'x', r4(clamp(x, -2, 3))); setProp(c, 'y', r4(clamp(y, -2, 3)));
    } else if (gz.kind === 's') {
      const d = Math.hypot(px - gz.cx, py - gz.cy);
      setProp(c, 'scale', r4(clamp(gz.s0 * d / Math.max(4, gz.d0), 0.02, 10)));
    } else {
      let r = gz.r0 + (Math.atan2(py - gz.cy, px - gz.cx) - gz.a0) * 180 / Math.PI;
      const near = Math.round(r / 90) * 90; if (Math.abs(r - near) < 4) r = near;
      setProp(c, 'rot', Math.round(r * 10) / 10);
    }
    renderFrame(); drawInspectorLive();
  });
  $('nl-canvas').addEventListener('pointerup', () => {
    if (!gz) return;
    const d = gz; gz = null; $('nl-gv').hidden = true; $('nl-gh').hidden = true;
    if (!d.moved) return;
    undoS.push(d.snap); redoS.length = 0; lastKey = '';
    tidy(); editVer++; scheduleSave(); redraw();
  });
  // thả từ thư viện lên khung xem = thêm ở vạch phát
  $('nl-canvas').addEventListener('dragover', (ev) => { if (dragItem) ev.preventDefault(); });
  $('nl-canvas').addEventListener('drop', async (ev) => {
    ev.preventDefault();
    const it = dragItem; dragItem = null; if (!it) return;
    if (it.k === 'trans') { const c = mainClips().find((x) => T >= x.start && T < clipEnd(x)); if (c) applyTransition(it.key, c, T); return; }
    if (it.src && !SRCS[it.src]) await ensureSrc(it.src);
    addItem(it, T, null);
  });
  // giá trị thuộc tính (có khung hình chính thì đặt / sửa khung hình chính ở vạch phát)
  const KFP = ['x', 'y', 'scale', 'rot', 'opacity', 'volume'];
  function propVal(c, p) { return KFP.includes(p) ? kfValue((c.kf || {})[p], clamp(T - c.start, 0, clipDur(c)), c[p]) : c[p]; }
  function setProp(c, p, v) {
    const pts = c.kf && c.kf[p];
    if (pts && pts.length) {
      const tau = r4(clamp(T - c.start, 0, clipDur(c)));
      const i = pts.findIndex((q) => Math.abs(q[0] - tau) < 1 / 60);
      if (i >= 0) pts[i][1] = v; else { pts.push([tau, v]); pts.sort((a, b) => a[0] - b[0]); }
    } else c[p] = v;
  }
  function hasKfAt(c, p) {
    const pts = c.kf && c.kf[p]; if (!pts) return false;
    const tau = T - c.start; return pts.some((q) => Math.abs(q[0] - tau) < 1 / 60);
  }
  function toggleKf(c, p) {
    change(() => {
      c.kf = c.kf || {};
      const tau = r4(clamp(T - c.start, 0, clipDur(c)));
      const pts = c.kf[p] || [];
      const i = pts.findIndex((q) => Math.abs(q[0] - tau) < 1 / 60);
      if (i >= 0) { const cur = propVal(c, p); pts.splice(i, 1); if (!pts.length) { c[p] = cur; delete c.kf[p]; } }
      else {
        const v = propVal(c, p);
        if (!pts.length) c[p] = v;
        pts.push([tau, v]); pts.sort((a, b) => a[0] - b[0]); c.kf[p] = pts;
      }
      if (!Object.keys(c.kf).length) delete c.kf;
    });
  }

  // ======================================================================================================================
  // Thư viện (trái)
  // ======================================================================================================================
  const TABS = [
    ['media', 'Tư liệu', '<rect x="3" y="5" width="18" height="14"/><path d="m10 9 5 3-5 3z"/>'],
    ['audio', 'Âm thanh', ICO.trk.audio],
    ['text', 'Chữ', ICO.trk.text],
    ['sticker', 'Sticker', ICO.trk.sticker],
    ['effect', 'Hiệu ứng', ICO.trk.effect],
    ['trans', 'Chuyển cảnh', '<path d="M4 6l8 6-8 6zM20 6l-8 6 8 6z"/>'],
    ['filter', 'Bộ lọc', ICO.trk.filter],
    ['adjust', 'Chỉnh màu', ICO.trk.adjust],
    ['dub', 'Lồng tiếng', '<path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'],
    ['subs', 'Phụ đề', '<rect x="3" y="5" width="18" height="14"/><path d="M7 15h4M13 15h4M7 11h10"/>'],
  ];
  const VKEYS = [['male', 'Nam'], ['male2', 'Nam 2'], ['male3', 'Nam 3'], ['female', 'Nữ'], ['female2', 'Nữ 2'], ['female3', 'Nữ 3']];
  function drawTabs() {
    $('nl-tabs').innerHTML = TABS.filter(([k]) => (k !== 'dub' || (hasP() && P.mode === 'dub')) && (k !== 'subs' || (hasP() && (P.subs || []).length)))
      .map(([k, n, ic]) => `<button type="button" role="tab" data-tab="${k}" aria-selected="${libTab === k}">${svg(ic, 18)}<span>${n}</span></button>`).join('');
  }
  $('nl-tabs').addEventListener('click', (ev) => { const b = ev.target.closest('[data-tab]'); if (b) { libTab = b.dataset.tab; drawTabs(); drawLibrary(); } });
  const itemAttr = (it) => `draggable="true" data-item="${esc(JSON.stringify(it))}"`;
  function stripThumb(s) { return s && s.strip ? `style="background-image:url('${s.strip}');background-size:${(s.n || 1) * 100}% 100%"` : ''; }
  async function ensureSrc(key) {
    if (SRCS[key]) return SRCS[key];
    try {
      const r = await fetch(`${BASE}/srcinfo?k=${encodeURIComponent(key)}`);
      if (r.ok) SRCS[key] = await r.json();
    } catch (e) { /* bỏ */ }
    return SRCS[key];
  }
  async function loadAssets() {
    try { ASSETS = await (await fetch('/tpl/assets', { cache: 'no-store' })).json(); } catch (e) { ASSETS = []; }
    try { LUTS = await (await fetch('/nle/luts', { cache: 'no-store' })).json(); } catch (e) { LUTS = []; }
  }
  function drawLibrary() {
    const L = $('nl-libbody');
    if (!CAT || !TL) return;
    const up = `<button type="button" class="nl-up" data-upload>${svg(ICO.upload, 18)}<span>Nhập file</span></button>`;
    let h = '';
    if (libTab === 'media') {
      h += up + '<div class="lib-h">Video này</div><div class="lib-grid">';
      for (const [k, n] of [['main', 'Video đã edit'], ['orig', 'Video gốc Douyin']]) {
        const s = SRCS[k]; if (!s) continue;
        h += `<div class="li" ${itemAttr({ k: 'media', src: k, name: n })} title="${n}"><div class="li-th" ${stripThumb(s)}><i>${fmtS(s.dur)}</i></div><span>${n}</span><button type="button" class="li-add" data-add title="Thêm vào vạch phát" aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
      }
      h += '</div>';
      const vis = ASSETS.filter((a) => a.kind !== 'audio');
      if (vis.length) {
        h += '<div class="lib-h">Đã nhập</div><div class="lib-grid">';
        for (const a of vis) {
          h += `<div class="li" ${itemAttr({ k: 'media', src: 'a:' + a.name, name: a.label })} title="${esc(a.label)}"><div class="li-th" style="background-image:url('/tpl/thumb/${a.name}')">${a.kind === 'video' ? `<i>${fmtS(a.dur || 0)}</i>` : ''}</div><span>${esc(a.label)}</span><button type="button" class="li-add" data-add aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
        }
        h += '</div>';
      }
    } else if (libTab === 'audio') {
      h += up;
      const aud = ASSETS.filter((a) => a.kind === 'audio');
      if (aud.length) {
        h += '<div class="lib-h">Nhạc đã nhập</div><div class="lib-list">';
        for (const a of aud) h += `<div class="lr" ${itemAttr({ k: 'media', src: 'a:' + a.name, name: a.label })}><button type="button" class="ed-ib" data-listen="a:${a.name}" aria-label="Nghe thử">${svg(ICO.play, 14)}</button><span>${esc(a.label)}</span><i>${fmtS(a.dur || 0)}</i><button type="button" class="li-add" data-add aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
        h += '</div>';
      }
      h += '<div class="lib-h">Hiệu ứng âm thanh</div><div class="lib-list">';
      for (const [k, n] of Object.entries(CAT.sfx)) h += `<div class="lr" ${itemAttr({ k: 'sfx', src: 'sfx:' + k, name: n })}><button type="button" class="ed-ib" data-listen="sfx:${k}" aria-label="Nghe thử">${svg(ICO.play, 14)}</button><span>${n}</span><button type="button" class="li-add" data-add aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
      h += '</div>';
    } else if (libTab === 'text') {
      h += `<button type="button" class="nl-up" ${itemAttr({ k: 'text' })} data-add>${svg(ICO.plus, 18)}<span>Thêm chữ</span></button>`;
      h += '<div class="lib-h">Mẫu chữ</div><div class="lib-grid g3">';
      CAT.text_presets.forEach((p) => {
        const st = `font-family:nlf-${p.font};color:${p.color};` + (p.stroke_w ? `-webkit-text-stroke:${Math.min(3, p.stroke_w * 18)}px ${p.stroke || '#000'};paint-order:stroke fill;` : '') +
          (p.bg ? `background:${hexA(p.bg_color || '#000', p.bg_alpha ?? 0.7)};padding:0 6px;` : '') + (p.shadow ? `text-shadow:2px 2px 0 ${p.shadow_color || '#000'};` : '');
        h += `<div class="li tp" ${itemAttr({ k: 'text', preset: p, text: p.n })} title="${esc(p.n)}"><div class="li-th tx"><b style="${st}">Aa</b></div><span>${esc(p.n)}</span><button type="button" class="li-add" data-add aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
      });
      h += '</div><div class="lib-h">Đọc chữ thành giọng</div><div class="lib-tts">' +
        '<textarea id="lib-tts" rows="3" maxlength="400" placeholder="Chữ cần đọc — đọc xong thêm vào track âm thanh ở vạch phát"></textarea>' +
        `<div class="row"><select id="lib-tts-v" aria-label="Giọng">${VKEYS.map(([k, n]) => `<option value="${k}"${k === 'female' ? ' selected' : ''}>${n}</option>`).join('')}</select>` +
        `<button type="button" class="ed-b pri" data-tts>Đọc</button></div></div>`;
    } else if (libTab === 'sticker') {
      h += '<div class="lib-grid g4">';
      for (const [k, n] of Object.entries(CAT.stickers)) h += `<div class="li st" ${itemAttr({ k: 'sticker', src: 'st:' + k, name: n })} data-add title="${n}" role="button" tabindex="0"><div class="li-th"><img src="${BASE}/src?k=st:${k}" alt="" loading="lazy"></div></div>`;
      h += '</div>';
    } else if (libTab === 'effect') {
      h += '<div class="lib-grid g3">';
      for (const [k, n] of Object.entries(CAT.effects)) h += `<div class="li fx" ${itemAttr({ k: 'effect', key: k })} title="${n}"><div class="li-th fx-${k}" ${stripThumb(SRCS.main)}></div><span>${n}</span><button type="button" class="li-add" data-add aria-label="Thêm">${svg(ICO.plus, 14)}</button></div>`;
      h += '</div>';
    } else if (libTab === 'trans') {
      h += '<div class="lib-grid g3">';
      for (const [k, n] of Object.entries(CAT.transitions)) h += `<div class="li tr" ${itemAttr({ k: 'trans', key: k })} title="${n}"><div class="li-th trn"><i class="trn-${k.replace(/[^a-z]/g, '')}"></i></div><span>${n}</span><button type="button" class="li-add" data-add aria-label="Dùng">${svg(ICO.plus, 14)}</button></div>`;
      h += '</div>';
    } else if (libTab === 'filter') {
      h += '<div class="lib-grid g3">';
      for (const [k, f] of Object.entries(CAT.filters)) h += `<div class="li" ${itemAttr({ k: 'filter', key: k })} title="${f.n}"><div class="li-th" ${stripThumb(SRCS.main)}><div class="li-fl" style="filter:${cssAdj(f.adj)}" ${stripThumb(SRCS.main)}></div></div><span>${f.n}</span><button type="button" class="li-add" data-add aria-label="Dùng">${svg(ICO.plus, 14)}</button></div>`;
      h += '</div>';
    } else if (libTab === 'adjust') {
      h += `<button type="button" class="nl-up" ${itemAttr({ k: 'adjust' })} data-add>${svg(ICO.plus, 18)}<span>Thêm lớp chỉnh màu</span></button>`;
      h += `<div class="lib-h">LUT <button type="button" class="ed-b sm" data-lutup>${svg(ICO.upload, 13)}Nhập .cube</button></div><div class="lib-list">`;
      LUTS.forEach((n, k) => { h += `<div class="lr"><span>LUT ${k + 1} · ${n.slice(0, 8)}</span><button type="button" class="ed-b sm" data-lut="${n}">Dùng</button></div>`; });
      h += '</div>';
    } else if (libTab === 'dub' && hasP()) {
      h += '<div class="lib-list dub">';
      P.lines.forEach((l, n) => {
        const t = tMain(l.start);
        h += `<button type="button" class="lr ln${l.warn ? ' warn' : ''}${l.muted ? ' mute' : ''}${selX && selX.k === 'line' && String(selX.i) === String(l.i) ? ' sel' : ''}" data-pipe="line" data-pi="${l.i}"><b>${n + 1}</b><span>${esc(l.vi)}</span><i>${t == null ? 'đã cắt' : fmt(t)}</i></button>`;
      });
      h += '</div>';
    } else if (libTab === 'subs' && hasP()) {
      h += '<div class="lib-list dub">';
      (P.subs || []).forEach((c, n) => {
        const k = P.mode === 'dub' ? 'line' : 'sub', i = P.mode === 'dub' ? c.line : n, t = tMain(c.start);
        h += `<button type="button" class="lr ln${c.edited ? ' ed' : ''}" data-pipe="${k}" data-pi="${i}"><b>${n + 1}</b><span>${esc(c.text)}</span><i>${t == null ? 'đã cắt' : fmt(t)}</i></button>`;
      });
      h += '</div>';
    }
    L.innerHTML = h;
  }
  const libLock = () => { if (locked()) { toast(N.why_locked, true); return true; } return false; };
  async function addFromLib(it) {
    if (libLock()) return;
    if (it.src) await ensureSrc(it.src);
    if (it.k === 'trans') {
      const c = mainClips().find((x) => T >= x.start && T < clipEnd(x)) || mainClips()[0];
      if (c) applyTransition(it.key, c, T);
      return;
    }
    if (it.k === 'filter' && sel.length === 1) {
      const c = clipById(sel[0]);
      if (c && (c.type === 'video' || c.type === 'image')) { change(() => { c.filter = { k: it.key, amt: 1 }; }); inspTab[c.type] = 'color'; drawInspector(); return; }
    }
    addItem(it, T, null);
  }
  $('nl-libbody').addEventListener('click', async (ev) => {
    if (ev.target.closest('[data-upload]')) { $('nl-file').click(); return; }
    if (ev.target.closest('[data-lutup]')) { $('nl-lutfile').click(); return; }
    const lut = ev.target.closest('[data-lut]');
    if (lut) {
      const c = sel.length === 1 ? clipById(sel[0]) : null;
      if (c && ['video', 'image', 'adjust'].includes(c.type)) change(() => { c.lut = lut.dataset.lut; });
      else { const a = newClipFrom({ k: 'adjust' }); a.lut = lut.dataset.lut; change(() => place(a, T, null)); sel = [a.id]; redraw(); }
      return;
    }
    const ls = ev.target.closest('[data-listen]');
    if (ls) { const s = await ensureSrc(ls.dataset.listen); if (s) { const A = $('nl-aux'); A.src = s.url; A.currentTime = 0; A.play().catch(() => {}); } return; }
    if (ev.target.closest('[data-tts]')) { tts(); return; }
    const pp = ev.target.closest('[data-pipe]');
    if (pp) { selectPipe(pp.dataset.pipe, pp.dataset.pi); return; }
    const li = ev.target.closest('[data-item]');
    if (li && (ev.target.closest('[data-add]') || li.matches('[data-add]'))) addFromLib(JSON.parse(li.dataset.item));
  });
  $('nl-libbody').addEventListener('dblclick', (ev) => { const li = ev.target.closest('.li[data-item],.lr[data-item]'); if (li && !ev.target.closest('button') && !li.matches('[data-add]')) addFromLib(JSON.parse(li.dataset.item)); });
  $('nl-libbody').addEventListener('dragstart', (ev) => {
    const li = ev.target.closest('[data-item]'); if (!li) return;
    dragItem = JSON.parse(li.dataset.item);
    if (dragItem.src) ensureSrc(dragItem.src);
    ev.dataTransfer.setData('text/plain', 'dytool'); ev.dataTransfer.effectAllowed = 'copy';
  });
  $('nl-libbody').addEventListener('dragend', () => { setTimeout(() => { dragItem = null; }, 50); });
  // thả file từ máy vào thư viện
  $('nl-libbody').addEventListener('dragover', (ev) => { if ([...ev.dataTransfer.types].includes('Files')) { ev.preventDefault(); $('nl-libbody').classList.add('drop-on'); } });
  $('nl-libbody').addEventListener('dragleave', () => $('nl-libbody').classList.remove('drop-on'));
  $('nl-libbody').addEventListener('drop', async (ev) => {
    $('nl-libbody').classList.remove('drop-on');
    if (!ev.dataTransfer.files.length) return;
    ev.preventDefault(); await uploadFiles(ev.dataTransfer.files);
  });
  $('nl-file').addEventListener('change', async () => { await uploadFiles($('nl-file').files); $('nl-file').value = ''; });
  $('nl-lutfile').addEventListener('change', async () => {
    const f = $('nl-lutfile').files[0]; $('nl-lutfile').value = '';
    if (!f) return;
    const fd = new FormData(); fd.append('file', f);
    const r = await fetch('/nle/lut', { method: 'POST', body: fd });
    if (!r.ok) { toast(await r.text(), true); return; }
    await loadAssets(); drawLibrary(); toast('Đã nhập LUT');
  });
  async function uploadFiles(files) {
    const out = [];
    for (const f of files) {
      if (f.size > 200 * 1024 * 1024) { toast(`${f.name}: lớn hơn 200 MB`, true); continue; }
      setSave('wait', `Đang nhập ${f.name}…`);
      const fd = new FormData(); fd.append('file', f);
      let r;
      try { r = await fetch('/tpl/asset', { method: 'POST', body: fd }); } catch (e) { toast('Mất kết nối', true); break; }
      if (!r.ok) { toast(`${f.name}: ${await r.text()}`, true); continue; }
      const j = await r.json(), key = 'a:' + j.name;
      await ensureSrc(key);
      out.push({ k: 'media', src: key, name: j.label || f.name });
    }
    setSave('', 'Đã lưu');
    await loadAssets();
    if (out.length) { libTab = out.every((x) => (SRCS[x.src] || {}).kind === 'audio') ? 'audio' : 'media'; drawTabs(); }
    drawLibrary();
    return out;
  }
  async function tts() {
    if (libLock()) return;
    const text = ($('lib-tts').value || '').trim();
    if (!text) { toast('Nhập chữ cần đọc', true); return; }
    const r = await post(BASE + '/tts', { text, voice: $('lib-tts-v').value, start: T.toFixed(3) });
    if (r && r.job) { toast('Đang đọc — xong sẽ tự thêm vào track âm thanh'); $('lib-tts').value = ''; pollState(); }
  }
  async function post(url, body) {
    const fd = new FormData(); Object.entries(body || {}).forEach(([k, v]) => fd.append(k, v));
    let r;
    try { r = await fetch(url, { method: 'POST', body: fd }); } catch (e) { toast('Không kết nối được dytool', true); return null; }
    if (!r.ok) { toast(await r.text(), true); return null; }
    return r.json().catch(() => ({}));
  }

  // ======================================================================================================================
  // Bảng thuộc tính (phải)
  // ======================================================================================================================
  const getPath = (o, path) => path.split('.').reduce((x, k) => (x == null ? undefined : x[k]), o);
  function setPath(o, path, v) {
    const ks = path.split('.'); let x = o;
    for (let i = 0; i < ks.length - 1; i++) {
      const k = ks[i], nk = ks[i + 1];
      if (x[k] == null) x[k] = /^\d+$/.test(nk) ? [0, 0, 0] : {};
      x = x[k];
    }
    x[ks[ks.length - 1]] = v;
  }
  function valOf(c, path) { return KFP.includes(path) ? propVal(c, path) : getPath(c, path); }
  const num = (v, d = 0) => (v == null || Number.isNaN(v) ? d : v);
  function rng(c, label, path, min, max, step, o = {}) {
    const mul = o.mul || 1, v = num(valOf(c, path), o.def ?? 0) * mul, kf = KFP.includes(path) && o.kf !== false;
    const kb = kf ? `<button type="button" class="kfb${hasKfAt(c, path) ? ' on' : ''}${c.kf && c.kf[path] ? ' has' : ''}" data-kfp="${path}" title="Khung hình chính ở vạch phát" aria-label="Khung hình chính">${svg(ICO.kf, 12)}</button>` : '';
    return `<div class="ip-r"><label>${label}</label><input type="range" min="${min * mul}" max="${max * mul}" step="${step * mul}" value="${v}" data-p="${path}" data-mul="${mul}" aria-label="${label}">` +
      `<input type="number" min="${min * mul}" max="${max * mul}" step="${step * mul}" value="${+v.toFixed(o.dp ?? 1)}" data-p="${path}" data-mul="${mul}" aria-label="${label}">${o.unit ? `<em>${o.unit}</em>` : '<em></em>'}${kb}</div>`;
  }
  function tog(c, label, path, inv) {
    const on = !!getPath(c, path);
    return `<div class="ip-r tg"><label>${label}</label><button type="button" class="sw${on !== !!inv ? ' on' : ''}" data-tg="${path}"${inv ? ' data-inv="1"' : ''} role="switch" aria-checked="${on !== !!inv}" aria-label="${label}"><i></i></button></div>`;
  }
  function selr(c, label, path, opts, def) {
    const v = getPath(c, path) ?? def;
    return `<div class="ip-r"><label>${label}</label><select data-p="${path}" aria-label="${label}">${Object.entries(opts).map(([k, n]) => `<option value="${k}"${String(k) === String(v) ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select></div>`;
  }
  function colr(c, label, path, def) {
    return `<div class="ip-r"><label>${label}</label><input type="color" value="${getPath(c, path) || def}" data-p="${path}" aria-label="${label}"></div>`;
  }
  const sect = (title, body, extra = '') => `<section class="ip-s"><h3>${title}${extra}</h3>${body}</section>`;
  function tabsHtml(type, list) {
    if (!inspTab[type] || !list.some(([k]) => k === inspTab[type])) inspTab[type] = list[0][0];
    return `<nav class="ip-tabs">${list.map(([k, n]) => `<button type="button" data-itab="${k}" aria-selected="${inspTab[type] === k}">${n}</button>`).join('')}</nav>`;
  }
  const tiles = (opts, cur, attr, none = true) => '<div class="ip-tiles">' + (none ? `<button type="button" ${attr}="" class="${!cur ? 'on' : ''}">Không</button>` : '') +
    Object.entries(opts).map(([k, n]) => `<button type="button" ${attr}="${k}" class="${cur === k ? 'on' : ''}">${esc(typeof n === 'string' ? n : n.n)}</button>`).join('') + '</div>';

  function drawInspector() {
    const P2 = $('nl-insp');
    if (!TL || !CAT) { P2.innerHTML = ''; return; }
    const st = P2.scrollTop;
    if (selX && ['line', 'sub', 'box', 'band', 'intro', 'outro'].includes(selX.k)) { P2.innerHTML = pipeInsp(); P2.scrollTop = 0; return; }
    if (selX && selX.k === 'tr') { P2.innerHTML = transInsp(); return; }
    if (sel.length > 1) {
      P2.innerHTML = `<div class="ip-head"><b>${sel.length} đoạn đã chọn</b></div><div class="ip-body"><div class="row">` +
        `<button type="button" class="ed-b" data-do="dup">Nhân bản</button><button type="button" class="ed-b" data-do="copy">Sao chép</button><button type="button" class="ed-b danger" data-do="del">Xoá</button></div></div>`;
      return;
    }
    const c = sel.length === 1 ? clipById(sel[0]) : null;
    if (!c) { P2.innerHTML = projectInsp(); return; }
    const D = clipDur(c), tr = trackOf(c);
    const tl = { video: [['basic', 'Cơ bản'], ['audio', 'Âm thanh'], ['speed', 'Tốc độ'], ['anim', 'Hoạt ảnh'], ['color', 'Chỉnh màu'], ['mask', 'Mặt nạ']],
      image: [['basic', 'Cơ bản'], ['anim', 'Hoạt ảnh'], ['color', 'Chỉnh màu'], ['mask', 'Mặt nạ']],
      sticker: [['basic', 'Cơ bản'], ['anim', 'Hoạt ảnh']], text: [['text', 'Chữ'], ['basic', 'Vị trí'], ['anim', 'Hoạt ảnh']],
      audio: [['audio', 'Âm thanh'], ['speed', 'Tốc độ']], effect: [['fx', 'Hiệu ứng']], filter: [['flt', 'Bộ lọc']], adjust: [['color', 'Chỉnh màu']] }[c.type];
    let h = `<div class="ip-head">${svg(ICO.trk[c.type] || ICO.trk.video, 15)}<b title="${esc(clipLabel(c))}">${esc(clipLabel(c))}</b>` +
      `<span>${fmt(c.start)} · ${fmtS(D)}</span>` +
      `<button type="button" class="ed-ib" data-do="del" title="Xoá (Delete)" aria-label="Xoá">${svg(ICO.trash, 15)}</button></div>`;
    h += tabsHtml(c.type, tl) + '<div class="ip-body">';
    const tab = inspTab[c.type];
    if (tab === 'basic') h += basicTab(c);
    else if (tab === 'audio') h += audioTab(c);
    else if (tab === 'speed') h += speedTab(c);
    else if (tab === 'anim') h += animTab(c);
    else if (tab === 'color') h += colorTab(c);
    else if (tab === 'mask') h += maskTab(c);
    else if (tab === 'text') h += textTab(c);
    else if (tab === 'fx') h += sect('Hiệu ứng', selr(c, 'Loại', 'k', CAT.effects) + rng(c, 'Cường độ', 'amt', 0, 1, 0.01, { mul: 100, dp: 0, unit: '%' }) + durRow(c));
    else if (tab === 'flt') h += sect('Bộ lọc', selr(c, 'Bộ lọc', 'k', Object.fromEntries(Object.entries(CAT.filters).map(([k, f]) => [k, f.n]))) + rng(c, 'Mức', 'amt', 0, 1, 0.01, { mul: 100, dp: 0, unit: '%' }) + durRow(c));
    h += '</div>';
    P2.innerHTML = h;
    P2.scrollTop = st;
    const at = P2.querySelector('.ip-tabs [aria-selected="true"]'); if (at) at.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }
  function durRow(c) {
    if (isMedia(c)) return '';
    return `<div class="ip-r"><label>Độ dài</label><input type="number" min="0.1" max="3600" step="0.1" value="${c.dur}" data-dur aria-label="Độ dài (giây)"><em>giây</em></div>`;
  }
  function basicTab(c) {
    let h = sect('Biến đổi', rng(c, 'Vị trí X', 'x', -0.5, 1.5, 0.001, { mul: 100, unit: '%' }) + rng(c, 'Vị trí Y', 'y', -0.5, 1.5, 0.001, { mul: 100, unit: '%' }) +
      rng(c, 'Thu phóng', 'scale', 0.02, 5, 0.01, { mul: 100, dp: 0, unit: '%' }) + rng(c, 'Xoay', 'rot', -180, 180, 0.5, { unit: '°' }) +
      rng(c, 'Độ mờ đục', 'opacity', 0, 1, 0.01, { mul: 100, dp: 0, unit: '%' }) +
      `<div class="ip-r"><label>Lật</label><div class="ip-seg"><button type="button" data-tg="flip_h" aria-pressed="${!!c.flip_h}">Ngang</button><button type="button" data-tg="flip_v" aria-pressed="${!!c.flip_v}">Dọc</button></div></div>` +
      `<div class="ip-r"><label></label><button type="button" class="ed-b sm" data-do="resetT">${svg(ICO.reset, 13)}Đặt lại</button>` +
      (trackOf(c).main ? '' : '<button type="button" class="ed-b sm" data-do="fill">Phủ kín khung</button>') + '</div>', '');
    if (c.type !== 'text') h += sect('Hoà trộn', selr(c, 'Chế độ', 'blend', CAT.blends, 'normal'));
    if (c.type === 'video' || c.type === 'image') {
      h += sect('Cắt khung', rng(c, 'Trái', 'crop.l', 0, 0.45, 0.005, { mul: 100, unit: '%', kf: false }) + rng(c, 'Phải', 'crop.r', 0, 0.45, 0.005, { mul: 100, unit: '%', kf: false }) +
        rng(c, 'Trên', 'crop.t', 0, 0.45, 0.005, { mul: 100, unit: '%', kf: false }) + rng(c, 'Dưới', 'crop.b', 0, 0.45, 0.005, { mul: 100, unit: '%', kf: false }));
      const ck = c.chroma || {};
      h += sect('Tách nền màu', tog(c, 'Bật', 'chroma.on') + (ck.on ? colr(c, 'Màu nền', 'chroma.color', '#00ff00') +
        rng(c, 'Độ rộng màu', 'chroma.sim', 0.01, 1, 0.01, { mul: 100, dp: 0, kf: false }) + rng(c, 'Mép mềm', 'chroma.blend', 0, 1, 0.01, { mul: 100, dp: 0, kf: false }) : ''));
      if (c.type === 'video') h += sect('Ổn định', tog(c, 'Chống rung', 'stab'));
    }
    h += durRow(c) ? sect('Thời lượng', durRow(c)) : '';
    return h;
  }
  function audioTab(c) {
    let h = sect('Âm lượng', rng(c, 'Âm lượng', 'volume', 0, 4, 0.01, { mul: 100, dp: 0, unit: '%' }) + tog(c, 'Tắt tiếng', 'mute') +
      rng(c, 'Mờ vào', 'fade_in', 0, Math.min(10, clipDur(c)), 0.05, { unit: 's', kf: false, dp: 2 }) + rng(c, 'Mờ ra', 'fade_out', 0, Math.min(10, clipDur(c)), 0.05, { unit: 's', kf: false, dp: 2 }));
    h += sect('Đổi giọng', '<div class="ip-tiles">' + Object.entries(CAT.voices).map(([k, n]) => `<button type="button" data-set="voice" data-v="${k}" class="${(c.voice || 'none') === k ? 'on' : ''}">${n}</button>`).join('') + '</div>');
    h += sect('Xử lý', tog(c, 'Khử tiếng ồn', 'denoise') + tog(c, 'Chuẩn hoá âm lượng', 'normalize'));
    h += sect('Công cụ', '<div class="row">' + (c.type === 'video' ? '<button type="button" class="ed-b sm" data-do="detach">Tách tiếng ra track riêng</button>' : '') +
      '<button type="button" class="ed-b sm" data-do="beats">Dò nhịp → điểm đánh dấu</button></div>');
    return h;
  }
  function speedTab(c) {
    const mode = inspTab.speedMode || (c.curve ? 'curve' : 'normal');
    let h = `<div class="ip-seg wide"><button type="button" data-smode="normal" aria-pressed="${mode === 'normal'}">Thường</button><button type="button" data-smode="curve" aria-pressed="${mode === 'curve'}">Đường cong</button></div>`;
    if (mode === 'normal') {
      h += sect('Tốc độ', rng(c, 'Tốc độ', 'speed', 0.1, 10, 0.05, { unit: '×', kf: false, dp: 2 }) +
        `<div class="ip-r"><label>Độ dài</label><span class="ip-v">${fmtS(clipDur(c))} (gốc ${fmtS(c.len)})</span></div>` +
        '<div class="ip-tiles">' + [0.25, 0.5, 1, 1.5, 2, 3, 5].map((v) => `<button type="button" data-speed="${v}" class="${!c.curve && c.speed === v ? 'on' : ''}">${v}×</button>`).join('') + '</div>');
    } else {
      h += sect('Đường cong tốc độ', '<div class="ip-tiles">' + `<button type="button" data-curve="" class="${!c.curve ? 'on' : ''}">Không</button>` +
        Object.entries(CAT.curves).map(([k, v]) => `<button type="button" data-curve="${k}" class="${c.curve && JSON.stringify(c.curve) === JSON.stringify(v.pts) ? 'on' : ''}">${curveSvg(v.pts)}<span>${v.n}</span></button>`).join('') + '</div>' +
        (c.curve ? `<div class="ip-curve">${curveSvg(c.curve, 260, 70)}</div>` : ''));
    }
    h += sect('Phát ngược', tog(c, 'Đảo ngược', 'reverse'));
    return h;
  }
  function curveSvg(pts, w = 56, hh = 22) {
    const mx = 5, y = (v) => hh - 2 - (Math.log(v) / Math.log(10) + 1) / 2 * (hh - 4);
    const d = pts.map(([p, v], i) => `${i ? 'L' : 'M'}${(p * (w - 4) + 2).toFixed(1)} ${y(Math.min(10, v)).toFixed(1)}`).join(' ');
    void mx;
    return `<svg viewBox="0 0 ${w} ${hh}" width="${w}" height="${hh}" class="cv"><path d="M2 ${y(1)}H${w - 2}" class="cv-1"/><path d="${d}"/></svg>`;
  }
  function animTab(c) {
    const which = inspTab.animW || 'in';
    const opts = c.type === 'text' ? CAT.text_anims : CAT.anims;
    let h = `<div class="ip-seg wide"><button type="button" data-aw="in" aria-pressed="${which === 'in'}">Vào${c.anim_in ? ' ●' : ''}</button><button type="button" data-aw="out" aria-pressed="${which === 'out'}">Ra${c.anim_out ? ' ●' : ''}</button><button type="button" data-aw="loop" aria-pressed="${which === 'loop'}">Lặp${c.loop ? ' ●' : ''}</button></div>`;
    if (which === 'loop') {
      h += tiles(c.type === 'text' ? CAT.text_loops : CAT.loops, c.loop && c.loop.k, 'data-anim');
      if (c.loop) h += sect('', rng(c, 'Tốc độ', 'loop.sp', 0.1, 5, 0.05, { unit: '×', kf: false, dp: 2 }));
    } else {
      const k = which === 'in' ? 'anim_in' : 'anim_out';
      h += tiles(opts, c[k] && c[k].k, 'data-anim');
      if (c[k]) h += sect('', rng(c, 'Thời lượng', k + '.d', 0.1, Math.max(0.2, Math.min(10, clipDur(c))), 0.05, { unit: 's', kf: false, dp: 2 }));
    }
    return h;
  }
  function colorTab(c) {
    let h = '';
    if (c.type !== 'adjust') {
      h += sect('Bộ lọc', tiles(Object.fromEntries(Object.entries(CAT.filters).map(([k, f]) => [k, f.n])), c.filter && c.filter.k, 'data-filt') +
        (c.filter ? rng(c, 'Mức', 'filter.amt', 0, 1, 0.01, { mul: 100, dp: 0, unit: '%', kf: false }) : ''));
    }
    const A = (l, k, mn, mx) => rng(c, l, 'adj.' + k, mn, mx, mx > 2 ? 1 : 0.01, { mul: mx > 2 ? 1 : 100, dp: 0, kf: false });
    h += sect('Chỉnh', A('Độ sáng', 'bright', -1, 1) + A('Tương phản', 'contrast', -1, 1) + A('Bão hoà', 'sat', -1, 1) + A('Phơi sáng', 'expo', -1, 1) +
      A('Nhiệt độ', 'temp', -1, 1) + A('Sắc', 'tint', -1, 1) + A('Màu sắc', 'hue', -180, 180) + A('Vùng sáng', 'hl', -1, 1) + A('Vùng tối', 'sh', -1, 1) +
      A('Làm nét', 'sharp', 0, 1) + A('Bạc màu', 'fade', 0, 1) + A('Tối góc', 'vig', 0, 1) + A('Hạt', 'grain', 0, 1),
    `<button type="button" class="ed-b sm" data-do="resetC">${svg(ICO.reset, 13)}Đặt lại</button>`);
    const hc = inspTab.hsl || 'r';
    const HSLN = { r: 'Đỏ', y: 'Vàng', g: 'Lục', c: 'Lơ', b: 'Lam', m: 'Tím' };
    const HSLC = { r: '#ef4444', y: '#eab308', g: '#22c55e', c: '#06b6d4', b: '#3b82f6', m: '#a855f7' };
    h += sect('HSL', `<div class="ip-hsl">${Object.keys(HSLN).map((k) => `<button type="button" data-hsl="${k}" style="--hc:${HSLC[k]}" aria-pressed="${hc === k}" title="${HSLN[k]}" aria-label="${HSLN[k]}"></button>`).join('')}</div>` +
      rng(c, 'Màu', `adj.hsl.${hc}.0`, -1, 1, 0.01, { mul: 100, dp: 0, kf: false }) + rng(c, 'Bão hoà', `adj.hsl.${hc}.1`, -1, 1, 0.01, { mul: 100, dp: 0, kf: false }) +
      rng(c, 'Độ sáng', `adj.hsl.${hc}.2`, -1, 1, 0.01, { mul: 100, dp: 0, kf: false }));
    h += sect('LUT', `<div class="ip-r"><label>LUT</label><select data-p="lut" aria-label="LUT"><option value="">Không</option>${LUTS.map((n, k) => `<option value="${n}"${c.lut === n ? ' selected' : ''}>LUT ${k + 1} · ${n.slice(0, 8)}</option>`).join('')}</select></div>` +
      `<div class="ip-r"><label></label><button type="button" class="ed-b sm" data-lutup>${svg(ICO.upload, 13)}Nhập .cube</button></div>`);
    if (c.type === 'adjust') h += sect('Thời lượng', durRow(c));
    return h;
  }
  function maskTab(c) {
    let h = tiles(Object.fromEntries(Object.entries(CAT.masks).filter(([k]) => k !== 'none')), c.mask && c.mask.k, 'data-mask');
    if (c.mask) {
      h += sect('Mặt nạ', rng(c, 'Tâm X', 'mask.x', 0, 1, 0.005, { mul: 100, unit: '%', kf: false }) + rng(c, 'Tâm Y', 'mask.y', 0, 1, 0.005, { mul: 100, unit: '%', kf: false }) +
        rng(c, 'Rộng', 'mask.w', 0.02, 2, 0.01, { mul: 100, dp: 0, unit: '%', kf: false }) + rng(c, 'Cao', 'mask.h', 0.02, 2, 0.01, { mul: 100, dp: 0, unit: '%', kf: false }) +
        rng(c, 'Xoay', 'mask.rot', -180, 180, 1, { unit: '°', kf: false }) + rng(c, 'Mép mềm', 'mask.feather', 0, 1, 0.01, { mul: 100, dp: 0, kf: false }) + tog(c, 'Đảo ngược', 'mask.inv'));
    }
    return h;
  }
  function textTab(c) {
    const fonts = Object.fromEntries(Object.entries(CAT.fonts).map(([k, f]) => [k, f.n]));
    let h = `<textarea id="in-text" rows="3" maxlength="500" spellcheck="false" aria-label="Nội dung chữ">${esc(c.text)}</textarea>`;
    h += sect('Kiểu chữ', `<div class="ip-r"><label>Phông</label><select data-p="font" aria-label="Phông chữ">${Object.entries(fonts).map(([k, n]) => `<option value="${k}"${c.font === k ? ' selected' : ''} style="font-family:nlf-${k}">${n}</option>`).join('')}</select></div>` +
      rng(c, 'Cỡ chữ', 'size', 0.01, 0.4, 0.001, { mul: 1000, dp: 0, kf: false }) + colr(c, 'Màu', 'color', '#ffffff') +
      `<div class="ip-r"><label>Kiểu</label><div class="ip-seg"><button type="button" data-tg="bold" aria-pressed="${!!c.bold}"><b>B</b></button><button type="button" data-tg="italic" aria-pressed="${!!c.italic}"><i>I</i></button><button type="button" data-tg="underline" aria-pressed="${!!c.underline}"><u>U</u></button></div></div>` +
      `<div class="ip-r"><label>Căn</label><div class="ip-seg">${[['left', 'Trái'], ['center', 'Giữa'], ['right', 'Phải']].map(([k, n]) => `<button type="button" data-set="align" data-v="${k}" aria-pressed="${c.align === k}">${n}</button>`).join('')}</div></div>` +
      rng(c, 'Giãn chữ', 'spacing', -0.2, 1, 0.01, { mul: 100, dp: 0, kf: false }));
    h += sect('Viền', colr(c, 'Màu viền', 'stroke', '#000000') + rng(c, 'Độ dày', 'stroke_w', 0, 0.4, 0.005, { mul: 100, dp: 0, kf: false }));
    h += sect('Bóng', tog(c, 'Bóng đổ', 'shadow') + (c.shadow ? colr(c, 'Màu bóng', 'shadow_color', '#000000') : ''));
    h += sect('Nền chữ', tog(c, 'Nền', 'bg') + (c.bg ? colr(c, 'Màu nền', 'bg_color', '#000000') + rng(c, 'Độ đục', 'bg_alpha', 0, 1, 0.01, { mul: 100, dp: 0, kf: false }) : ''));
    h += sect('Mẫu chữ', '<div class="ip-tiles">' + CAT.text_presets.map((p, k) => `<button type="button" data-tpreset="${k}" style="font-family:nlf-${p.font};color:${p.color}">${esc(p.n)}</button>`).join('') + '</div>');
    h += sect('Đọc chữ này', `<div class="row"><select id="in-tts-v" aria-label="Giọng">${VKEYS.map(([k, n]) => `<option value="${k}"${k === 'female' ? ' selected' : ''}>${n}</option>`).join('')}</select><button type="button" class="ed-b sm" data-do="ttsText">Đọc thành giọng</button></div>`);
    h += sect('Thời lượng', durRow(c));
    return h;
  }
  function transInsp() {
    const c = clipById(selX.id); if (!c) return projectInsp();
    const mc = mainClips(), nx = mc[mc.indexOf(c) + 1];
    let h = `<div class="ip-head">${svg('<path d="M4 6l8 6-8 6zM20 6l-8 6 8 6z"/>', 15)}<b>Chuyển cảnh</b><span>${nx ? fmt(nx.start) : ''}</span>` +
      (c.tr ? `<button type="button" class="ed-ib" data-do="trdel" title="Bỏ chuyển cảnh" aria-label="Bỏ">${svg(ICO.trash, 15)}</button>` : '') + '</div><div class="ip-body">';
    h += tiles(CAT.transitions, c.tr && c.tr.k, 'data-trk');
    if (c.tr) {
      h += sect('', `<div class="ip-r"><label>Thời lượng</label><input type="range" min="0.1" max="3" step="0.05" value="${c.tr.d}" data-trd aria-label="Thời lượng"><input type="number" min="0.1" max="3" step="0.05" value="${c.tr.d}" data-trd aria-label="Thời lượng"><em>s</em></div>` +
        '<div class="row"><button type="button" class="ed-b sm" data-do="trall">Dùng cho mọi chỗ nối</button></div>');
    }
    return h + '</div>';
  }
  function projectInsp() {
    const cv = TL.canvas;
    const imgs = ASSETS.filter((a) => a.kind === 'image');
    let h = `<div class="ip-head">${svg('<rect x="3" y="4" width="18" height="16"/>', 15)}<b>Dự án</b><span>${fmtS(totalDur())} · ${TL.clips.length} đoạn</span></div><div class="ip-body">`;
    h += sect('Khung hình', `<div class="ip-r"><label>Tỉ lệ</label><select data-cv="ratio" aria-label="Tỉ lệ">${Object.entries(CAT.ratios).map(([k, n]) => `<option value="${k}"${cv.ratio === k ? ' selected' : ''}>${n}</option>`).join('')}</select></div>`);
    h += sect('Nền', `<div class="ip-seg wide">${[['blur', 'Làm mờ'], ['color', 'Màu'], ['image', 'Ảnh']].map(([k, n]) => `<button type="button" data-cv="bg" data-v="${k}" aria-pressed="${cv.bg === k}"${k === 'image' && !imgs.length ? ' disabled title="Nhập ảnh ở tab Tư liệu trước"' : ''}>${n}</button>`).join('')}</div>` +
      (cv.bg === 'blur' ? `<div class="ip-r"><label>Độ mờ</label><input type="range" min="0" max="1" step="0.05" value="${cv.bg_blur}" data-cv="bg_blur" aria-label="Độ mờ nền"></div>` : '') +
      (cv.bg === 'color' ? `<div class="ip-r"><label>Màu</label><input type="color" value="${cv.bg_color}" data-cv="bg_color" aria-label="Màu nền"></div>` : '') +
      (cv.bg === 'image' ? `<div class="ip-tiles img">${imgs.map((a) => `<button type="button" data-cv="bg_image" data-v="${a.name}" class="${cv.bg_image === a.name ? 'on' : ''}" style="background-image:url('/tpl/thumb/${a.name}')" title="${esc(a.label)}" aria-label="${esc(a.label)}"></button>`).join('')}</div>` : ''));
    if (hasP()) h += pipeSummary();
    h += `<details class="ip-keys"><summary>Phím tắt</summary><dl>
      <dt>Space</dt><dd>Phát / dừng</dd><dt>Ctrl+B</dt><dd>Tách ở vạch phát</dd><dt>Q · W</dt><dd>Xoá bên trái · phải vạch phát</dd>
      <dt>Delete</dt><dd>Xoá đoạn</dd><dt>Ctrl+C · V · D</dt><dd>Sao chép · dán · nhân bản</dd><dt>Ctrl+Z · Y</dt><dd>Hoàn tác · làm lại</dd>
      <dt>← →</dt><dd>Lùi / tiến 1 khung (Shift: 1 giây)</dd><dt>↑ ↓</dt><dd>Về mép đoạn trước / sau</dd><dt>Home · End</dt><dd>Về đầu · cuối</dd>
      <dt>M</dt><dd>Điểm đánh dấu</dd><dt>N</dt><dd>Bật / tắt hút</dd><dt>Ctrl+lăn chuột</dt><dd>Thu phóng dòng thời gian</dd><dt>Shift+Z</dt><dd>Vừa khung</dd></dl></details>`;
    return h + '</div>';
  }
  function pipeSummary() {
    const warn = (P.lines || []).filter((l) => l.warn);
    let h = '<section class="ip-s"><h3>Luồng tự động đã làm</h3><div class="st-sum">' +
      `<div><b>${P.mode === 'dub' ? P.lines.length : (P.subs || []).length}</b><span>${P.mode === 'dub' ? 'câu lồng tiếng' : 'câu phụ đề'}</span></div>` +
      `<div><b>${warn.length}</b><span>câu cần xem</span></div><div><b>${(P.boxes || []).length + (P.band ? 1 : 0)}</b><span>vùng che chữ</span></div></div>`;
    if ((P.dropped || []).length) h += `<div class="st-flag warn">${svg(ICO.warn, 14)}<div>${P.dropped.length} câu cuối bị bỏ vì hết thời lượng video: ${esc(P.dropped.map((d) => d.vi).join(' · '))}</div></div>`;
    if (warn.length) h += '<div class="st-list">' + warn.map((l) => `<button type="button" data-pipe="line" data-pi="${l.i}"><span class="t">${fmt(tMain(l.start) ?? 0)}</span><span class="w">${esc(l.flags.find((f) => f.warn).text.split(' (')[0])}</span><span>${esc(l.vi)}</span></button>`).join('') + '</div>';
    return h + '</section>';
  }
  // cập nhật số liệu thuộc tính có khung hình chính khi vạch phát đổi (không vẽ lại cả bảng)
  function drawInspectorLive() {
    if (sel.length !== 1) return;
    const c = clipById(sel[0]); if (!c) return;
    document.querySelectorAll('#nl-insp [data-p]').forEach((el) => {
      const p = el.dataset.p; if (!KFP.includes(p) || el === document.activeElement) return;
      const mul = Number(el.dataset.mul || 1), v = propVal(c, p) * mul;
      el.value = el.type === 'number' ? +v.toFixed(1) : v;
    });
    document.querySelectorAll('#nl-insp [data-kfp]').forEach((b) => b.classList.toggle('on', hasKfAt(c, b.dataset.kfp)));
  }

  // ---------------- thao tác trong bảng thuộc tính ----------------
  const insp = $('nl-insp');
  // đoạn nằm trên track đang khoá: bảng thuộc tính chỉ xem, không sửa (như kéo trên dòng thời gian)
  const selLocked = () => { const c = sel.length === 1 ? clipById(sel[0]) : null, tr = c && trackOf(c); return !!(tr && tr.lock); };
  const lockMsg = () => { toast('Track đang khoá — mở khoá track để sửa đoạn này', true); drawInspector(); };
  insp.addEventListener('input', (ev) => {
    const el = ev.target;
    if (!el.dataset.cv && selLocked()) { lockMsg(); return; }
    if (el.id === 'in-text') { const c = clipById(sel[0]); if (c) change(() => { c.text = el.value || ' '; }, 'txt' + c.id, { noInsp: true }); return; }
    if (el.dataset.trd != null) {
      const c = clipById(selX.id), v = clamp(Number(el.value) || 0.5, 0.1, 3);
      insp.querySelectorAll('[data-trd]').forEach((x) => { if (x !== el) x.value = v; });
      change(() => { c.tr.d = v; }, 'trd' + c.id, { noInsp: true }); return;
    }
    if (el.dataset.cv === 'bg_blur') { change(() => { TL.canvas.bg_blur = Number(el.value); }, 'cvb', { noInsp: true }); return; }
    const p = el.dataset.p;
    if (!p || el.tagName === 'SELECT' || el.type === 'color') return;
    if (el.type !== 'range' && el.type !== 'number') return;
    const c = clipById(sel[0]); if (!c) return;
    const mul = Number(el.dataset.mul || 1);
    let v = Number(el.value) / mul;
    if (Number.isNaN(v)) return;
    v = r4(clamp(v, Number(el.min) / mul, Number(el.max) / mul));
    el.closest('.ip-r').querySelectorAll(`[data-p="${p}"]`).forEach((x) => { if (x !== el) x.value = x.type === 'number' ? +(v * mul).toFixed(2) : v * mul; });
    change(() => { if (KFP.includes(p)) setProp(c, p, v); else setPath(c, p, v); }, 'p' + c.id + p, { noInsp: true });
  });
  insp.addEventListener('change', (ev) => {
    const el = ev.target;
    if (!el.dataset.cv && selLocked()) { lockMsg(); return; }
    if (el.dataset.cv && el.dataset.cv !== 'bg_blur') { const k = el.dataset.cv; change(() => { TL.canvas[k] = el.value; }); if (k === 'ratio') { layoutStage(); } return; }
    if (el.dataset.dur != null) {
      const c = clipById(sel[0]); if (c) change(() => { c.dur = r4(clamp(Number(el.value) || c.dur, 0.1, 3600)); });
      return;
    }
    const p = el.dataset.p, c = clipById(sel[0]);
    if (!p || !c) return;
    if (el.tagName === 'SELECT' || el.type === 'color') {
      change(() => {
        if (p === 'lut' && !el.value) delete c.lut;
        else setPath(c, p, el.value);
        if (p === 'k' && c.type === 'effect') c.name = CAT.effects[el.value];
        if (p === 'k' && c.type === 'filter') c.name = CAT.filters[el.value].n;
      });
      if (p === 'font') ensureFont(el.value);
    } else if (el.type === 'range' || el.type === 'number') drawInspector();
  });
  insp.addEventListener('click', async (ev) => {
    const b = ev.target.closest('button'); if (!b || b.disabled) return;
    const c = sel.length === 1 ? clipById(sel[0]) : null;
    if (b.dataset.itab) { inspTab[c.type] = b.dataset.itab; drawInspector(); return; }
    if (b.dataset.pipe) { selectPipe(b.dataset.pipe, b.dataset.pi); return; }
    if (c && selLocked()) { lockMsg(); return; }
    if (b.dataset.do) { doAction(b.dataset.do, c); return; }
    if (b.hasAttribute('data-lutup')) { $('nl-lutfile').click(); return; }
    if (b.dataset.cv) { const k = b.dataset.cv; change(() => { TL.canvas[k] = b.dataset.v; }); return; }
    if (b.dataset.trk != null && selX && selX.k === 'tr') {
      const a = clipById(selX.id);
      change(() => { if (!b.dataset.trk) delete a.tr; else a.tr = { k: b.dataset.trk, d: (a.tr && a.tr.d) || 0.5 }; });
      if (!b.dataset.trk) selX = { k: 'tr', id: a.id };
      drawInspector(); playAround(a); return;
    }
    if (b.dataset.pa) return;
    if (!c) { if (b.dataset.aw) { inspTab.animW = b.dataset.aw; drawInspector(); } return; }
    if (b.dataset.kfp) { toggleKf(c, b.dataset.kfp); return; }
    if (b.dataset.tg) {
      const p = b.dataset.tg;
      change(() => {
        const v = !getPath(c, p);
        if (p === 'chroma.on' && v && !c.chroma) c.chroma = { on: true, color: '#00ff00', sim: 0.3, blend: 0.1 };
        else if (p === 'chroma.on' && !v) delete c.chroma;
        else if (p === 'mask.inv') c.mask.inv = v;
        else setPath(c, p, v);
      });
      return;
    }
    if (b.dataset.set) { const k = b.dataset.set; change(() => { c[k] = b.dataset.v; }); return; }
    if (b.dataset.smode) { inspTab.speedMode = b.dataset.smode; drawInspector(); return; }
    if (b.dataset.speed) { change(() => { delete c.curve; c.speed = Number(b.dataset.speed); }); return; }
    if (b.dataset.curve != null) { change(() => { if (b.dataset.curve) c.curve = JSON.parse(JSON.stringify(CAT.curves[b.dataset.curve].pts)); else delete c.curve; }); return; }
    if (b.dataset.aw) { inspTab.animW = b.dataset.aw; drawInspector(); return; }
    if (b.dataset.anim != null) {
      const w = inspTab.animW || 'in', key = w === 'in' ? 'anim_in' : w === 'out' ? 'anim_out' : 'loop';
      change(() => {
        if (!b.dataset.anim) delete c[key];
        else if (key === 'loop') c.loop = { k: b.dataset.anim, sp: (c.loop && c.loop.sp) || 1 };
        else c[key] = { k: b.dataset.anim, d: (c[key] && c[key].d) || Math.min(0.6, clipDur(c) / 2) };
      });
      if (b.dataset.anim) { const D = clipDur(c); playRange(w === 'out' ? Math.max(c.start, c.start + D - 1.2) : c.start, w === 'in' ? Math.min(c.start + D, c.start + 1.2) : c.start + D); }
      return;
    }
    if (b.dataset.filt != null) { change(() => { if (b.dataset.filt) c.filter = { k: b.dataset.filt, amt: (c.filter && c.filter.amt) || 1 }; else delete c.filter; }); return; }
    if (b.dataset.hsl) { inspTab.hsl = b.dataset.hsl; drawInspector(); return; }
    if (b.dataset.mask != null) { change(() => { if (b.dataset.mask) c.mask = { k: b.dataset.mask, x: 0.5, y: 0.5, w: 0.6, h: 0.6, rot: 0, feather: 0.1, inv: false, ...(c.mask || {}), ...{ k: b.dataset.mask } }; else delete c.mask; }); return; }
    if (b.dataset.tpreset != null) {
      const p = CAT.text_presets[Number(b.dataset.tpreset)];
      change(() => {
        Object.assign(c, { stroke_w: 0, shadow: false, bg: false, bold: false });
        for (const k of Object.keys(p)) if (k !== 'n') c[k] = JSON.parse(JSON.stringify(p[k]));
      });
      ensureFont(p.font);
    }
  });
  function playAround(a) {
    const mc = mainClips(), nx = mc[mc.indexOf(a) + 1]; if (!nx) return;
    playRange(Math.max(0, nx.start - 0.8), nx.start + transDur(a, nx) + 0.8);
  }

  // ---------------- bảng sửa của luồng tự động (câu lồng tiếng, phụ đề, vùng che, intro / outro) ----------------
  function selectPipe(k, i) {
    sel = []; selX = { k, i: i === '' ? undefined : i };
    let t = null;
    if (k === 'line') { const l = lineOf(i); if (l) t = tMain(l.start); }
    else if (k === 'sub') { const s = P.subs[i]; if (s) t = tMain(s.start); }
    else if (k === 'box') { const b = P.boxes[i]; if (b) t = tMain(b.t0); }
    else if (k === 'intro') { const r = mapRange(0, Di()); if (r) t = r[0]; }
    else if (k === 'outro') { const r = mapRange(Di() + M(), Di() + M() + Do()); if (r) t = r[0]; }
    pause();
    if (t != null) { seek(t); movePlayhead(true); }
    redraw();
  }
  const lineOf = (i) => (P.lines || []).find((l) => String(l.i) === String(i));
  function pipeInsp() {
    const lockd = P.why_locked, running = ['running', 'waiting'].includes((P.job || {}).state);
    const dis = lockd || running ? 'disabled' : '';
    const k = selX.k;
    const rangeText = (a, b) => { const r = mapRange(a + Di(), b + Di()); return r ? `${fmt(r[0])} – ${fmt(r[1])}` : 'đã bị cắt khỏi dòng thời gian'; };
    if (k === 'intro' || k === 'outro') {
      const it = P.io && P.io[k]; if (!it) { selX = null; return projectInsp(); }
      const head = `<div class="ip-head"><b>${k === 'intro' ? 'Intro' : 'Outro'} tự động</b><span>${fmtS(it.dur)}</span></div><div class="ip-body">`;
      const foot = `<div class="row"><button type="button" class="ed-b pri" data-pa="iosave" ${dis}>Lưu &amp; dựng lại ${k}</button><button type="button" class="ed-b" data-listen="io">Phát ${k}</button></div>${lockd ? `<p class="st-hint">${esc(lockd)}</p>` : ''}</div>`;
      if (k === 'intro') {
        const pos = it.pos || 'auto';
        return head + `<div class="ip-s"><div class="lbl"><span>Chữ trên intro</span><span>${it.own ? 'chữ riêng' : 'theo tiêu đề cover'}</span></div>
          <textarea id="st-io-title" rows="3" maxlength="130" ${dis} placeholder="Để trống = không chữ · Enter = xuống dòng">${esc(it.title)}</textarea></div>
          <div class="ip-s"><div class="lbl">Vị trí chữ</div><div class="ip-seg wide">${[['auto', 'Tự chọn'], ['top', 'Trên'], ['mid', 'Giữa'], ['bottom', 'Dưới']].map(([x, n]) => `<button type="button" data-pos="${x}" aria-pressed="${pos === x}" ${dis}>${n}</button>`).join('')}</div></div>
          ${it.own ? `<div class="row"><button type="button" class="ed-b" data-pa="iofollow" ${dis}>Dùng lại tiêu đề cover</button></div>` : ''}` + foot;
      }
      return head + `<div class="ip-s"><div class="lbl">Tên kênh</div><textarea id="st-io-name" rows="1" maxlength="60" ${dis}>${esc(it.name)}</textarea></div>
        <div class="ip-s"><div class="lbl"><span>Lời mời</span><span>${it.voice ? 'giọng kênh đọc' : 'không đọc'}</span></div><textarea id="st-io-cta" rows="2" maxlength="120" ${dis}>${esc(it.cta)}</textarea></div>` + foot;
    }
    if (k === 'line') {
      const l = lineOf(selX.i); if (!l) { selX = null; return projectInsp(); }
      const n = P.lines.indexOf(l) + 1, vk = l.vkey || l.gender || 'male';
      const flags = l.flags.map((f) => `<div class="st-flag ${f.warn ? 'warn' : ''}">${svg(f.warn ? ICO.warn : ICO.info, 14)}<div>${esc(f.text)}` +
        (f.k === 'heard' && l.heard ? `<br>Máy nghe được: <q>${esc(l.heard)}</q>` : '') + '</div></div>').join('');
      return `<div class="ip-head"><b>Câu ${n}</b><span>${rangeText(l.start, l.end)}${l.edited ? ' · đã sửa' : ''}</span></div><div class="ip-body">${flags}
        <div class="ip-s"><div class="lbl">Câu gốc</div><div class="zh" lang="zh">${esc(l.zh)}</div>${l.asr && l.asr !== l.zh ? `<div class="asr" lang="zh">Nghe được: ${esc(l.asr)}</div>` : ''}</div>
        <div class="ip-s"><div class="lbl"><span>Tiếng Việt (máy đọc câu này)</span><span>${l.rate ? l.rate.toFixed(1) + ' âm tiết / giây' : ''}</span></div>
          <textarea id="st-text" ${dis} spellcheck="false">${esc(l.vi)}</textarea></div>
        <div class="row"><button type="button" class="ed-b pri" data-pa="read" ${dis}>Đọc lại câu này</button>
          <button type="button" class="ed-b" data-listen="clip">Nghe câu</button>
          <button type="button" class="ed-b" data-listen="orig" ${P.vocals ? '' : 'disabled'}>Nghe gốc</button>
          <button type="button" class="ed-b" data-listen="scene">Phát đoạn</button></div>
        <div class="ip-s"><div class="lbl">Dịch lại bằng AI</div><div class="ip-tiles">
          ${[['natural', 'Tự nhiên hơn'], ['short', 'Ngắn hơn'], ['close', 'Sát nghĩa hơn'], ['funny', 'Hài hơn'], ['other', 'Cách khác']].map(([x, t]) => `<button type="button" data-pa="redo" data-hint="${x}" ${dis}>${t}</button>`).join('')}</div></div>
        <div class="ip-s"><div class="lbl">Giọng đọc</div><div class="ip-tiles">
          ${VKEYS.map(([x, t]) => `<button type="button" data-pa="gender" data-g="${x}" class="${vk === x ? 'on' : ''}" ${dis}>${t}</button>`).join('')}</div>
          <div class="row"><button type="button" class="ed-b" data-pa="voice" ${dis}>Đọc kiểu khác</button>
          <button type="button" class="ed-b" data-pa="${l.muted ? 'unmute' : 'mute'}" ${dis}>${l.muted ? 'Dùng lại lồng tiếng' : 'Bỏ lồng tiếng câu này'}</button></div></div>
        ${lockd ? `<p class="st-hint">${esc(lockd)}</p>` : ''}</div>`;
    }
    if (k === 'sub') {
      const c = P.subs[selX.i]; if (!c) { selX = null; return projectInsp(); }
      return `<div class="ip-head"><b>Phụ đề ${Number(selX.i) + 1}</b><span>${rangeText(c.start, c.end)}${c.edited ? ' · đã sửa' : ''}</span></div><div class="ip-body">
        ${c.zh ? `<div class="ip-s"><div class="lbl">Câu gốc</div><div class="zh" lang="zh">${esc(c.zh)}</div></div>` : ''}
        <div class="ip-s"><div class="lbl">Tiếng Việt</div><textarea id="st-text" ${dis}>${esc(c.text)}</textarea></div>
        <div class="row"><button type="button" class="ed-b pri" data-pa="subsave" ${dis}>Lưu chữ</button><button type="button" class="ed-b" data-listen="scene">Phát đoạn</button></div></div>`;
    }
    if (k === 'box') {
      const b = P.boxes[selX.i]; if (!b) { selX = null; return projectInsp(); }
      return `<div class="ip-head"><b>${b.sub ? 'Xoá phụ đề Trung' : 'Vùng che chữ Trung'}</b><span>${rangeText(b.t0, b.t1)}</span></div><div class="ip-body">
        <div class="row"><button type="button" class="ed-b ${b.off ? 'pri' : ''}" data-pa="boxoff" data-off="${b.off ? 0 : 1}" ${dis}>${b.off ? 'Che lại vùng này' : 'Không che vùng này'}</button>
        <button type="button" class="ed-b" data-listen="scene">Phát đoạn</button></div></div>`;
    }
    if (k === 'band') {
      const b = P.band || [0.8, 0.88];
      return `<div class="ip-head"><b>Dải che phụ đề Trung</b></div><div class="ip-body">
        <div class="ip-r"><label>Mép trên</label><input type="number" id="st-b0" step="0.5" min="0" max="99" value="${(b[0] * 100).toFixed(1)}" ${dis} aria-label="Mép trên (%)"><em>%</em></div>
        <div class="ip-r"><label>Mép dưới</label><input type="number" id="st-b1" step="0.5" min="1" max="100" value="${(b[1] * 100).toFixed(1)}" ${dis} aria-label="Mép dưới (%)"><em>%</em></div>
        <div class="row"><button type="button" class="ed-b pri" data-pa="band" ${dis}>Dùng vị trí này</button>
        ${P.band0 ? `<button type="button" class="ed-b" data-pa="band0" ${dis}>Về vị trí máy dò</button>` : ''}</div></div>`;
    }
    return projectInsp();
  }
  insp.addEventListener('click', async (ev) => {
    const ps = ev.target.closest('[data-pos]');
    if (ps && !ps.disabled) { ps.parentElement.querySelectorAll('[data-pos]').forEach((x) => x.setAttribute('aria-pressed', String(x === ps))); return; }
    const ls = ev.target.closest('[data-listen]');
    if (ls && selX) { listen(ls.dataset.listen); return; }
    const b = ev.target.closest('[data-pa]'); if (!b || b.disabled) return;
    const a = b.dataset.pa;
    b.disabled = true;
    try {
      if (['read', 'redo', 'voice', 'gender', 'mute', 'unmute'].includes(a)) {
        const body = { act: a };
        if (a === 'read') body.text = ($('st-text') || {}).value || '';
        if (a === 'redo') body.hint = b.dataset.hint;
        if (a === 'gender') body.gender = b.dataset.g;
        const r = await post(`${BASE}/line/${selX.i}`, body);
        if (r && r.job) toast('Đang làm — xem tiến độ ở thanh trên');
      } else if (a === 'iosave' || a === 'iofollow') {
        const body = { act: a === 'iosave' ? 'save' : 'follow' };
        if (selX.k === 'intro') {
          if (a === 'iosave') body.intro_title = ($('st-io-title') || {}).value || '';
          const p = insp.querySelector('[data-pos][aria-pressed="true"]'); if (p) body.pos = p.dataset.pos;
        } else { body.outro_name = ($('st-io-name') || {}).value || ''; body.outro_cta = ($('st-io-cta') || {}).value || ''; }
        const r = await post(`${BASE}/io`, body);
        if (r && r.held) toast('Video đã duyệt được đưa về Chờ duyệt — dựng xong duyệt lại nhé');
        else if (r && r.job) toast(`Đang dựng lại ${selX.k} — xem tiến độ ở thanh trên`);
      } else if (a === 'subsave') await post(`${BASE}/sub/${selX.i}`, { text: ($('st-text') || {}).value || '' });
      else if (a === 'boxoff') await post(`${BASE}/look`, { box: selX.i, off: b.dataset.off });
      else if (a === 'band' || a === 'band0') {
        const v = a === 'band0' ? P.band0 : [Number($('st-b0').value) / 100, Number($('st-b1').value) / 100];
        await post(`${BASE}/look`, { band: v.join(',') });
      }
    } finally { await loadState(); }
  });
  function listen(kind) {
    const A = $('nl-aux');
    if (kind === 'io') { const r = selX.k === 'intro' ? mapRange(0, Di() + 0.6) : mapRange(Di() + M(), Di() + M() + Do()); if (r) playRange(r[0], r[1]); return; }
    if (selX.k === 'line') {
      const l = lineOf(selX.i);
      if (kind === 'clip') { pause(); A.src = l.clip; A.play().catch(() => {}); return; }
      if (kind === 'orig') {
        pause(); A.src = P.vocals;
        const a0 = (l.src || [l.start])[0] - 0.1, b0 = (l.src || [0, l.end])[1] + 0.3;
        A.addEventListener('loadedmetadata', () => { A.currentTime = Math.max(0, a0); A.play().catch(() => {}); const iv = setInterval(() => { if (A.currentTime >= b0 || A.paused) { A.pause(); clearInterval(iv); } }, 50); }, { once: true });
        A.load(); return;
      }
      const r = mapRange(l.start + Di(), l.end + Di()); if (r) playRange(Math.max(0, r[0] - 0.6), r[1] + 0.5);
      return;
    }
    const it = selX.k === 'sub' ? P.subs[selX.i] : selX.k === 'box' ? P.boxes[selX.i] : null;
    if (!it) return;
    const r = selX.k === 'sub' ? mapRange(it.start + Di(), it.end + Di()) : mapRange(it.t0 + Di(), it.t1 + Di());
    if (r) playRange(Math.max(0, r[0] - 0.5), r[1] + 0.5);
  }

  // ======================================================================================================================
  // Vẽ lại, thanh trên
  // ======================================================================================================================
  function redraw(opts = {}) {
    if (!TL) return;
    drawTimeline();
    if (!opts.noInsp) drawInspector();
    renderFrame();
    drawTop();
    if (libTab === 'dub' || libTab === 'subs') drawLibrary();
  }
  const jobRunning = () => ['running', 'waiting'].includes(((P && P.job) || {}).state);
  function drawTop() {
    const lk = locked(), run = jobRunning();
    $('nl-undo').disabled = !undoS.length || lk;
    $('nl-redo').disabled = !redoS.length || lk;
    const job = (P && P.job) || {}, age = (P && P.now ? P.now : Date.now() / 1000) - (job.at || 0);
    const j = $('nl-job');
    if (run) { j.className = 'nl-job run'; j.innerHTML = `<i class="nl-spin"></i><span>${esc(job.msg || 'Đang làm…')}</span>`; }
    else if (job.state === 'error' && age < 900) { j.className = 'nl-job err'; j.innerHTML = `<span title="${esc(job.msg)}">${esc(job.msg || 'Lỗi')}</span>`; }
    else if (job.state === 'done' && age < 30) { j.className = 'nl-job ok'; j.innerHTML = `<span>${esc(job.msg || 'Xong')}</span>`; }
    else { j.className = 'nl-job'; j.textContent = ''; }
    const nw = hasP() ? (P.lines || []).filter((l) => l.warn).length : 0;
    $('nl-warn').hidden = !nw; $('nl-warn-n').textContent = nw;
    $('nl-export').disabled = lk || run || !TL;
    $('nl-preview').disabled = lk || run || !TL;
    const pd = hasP() && P.dirty;
    $('nl-export-l').textContent = pd ? 'Xuất lại' : 'Xuất';
    $('nl-export').title = lk ? N.why_locked : pd ? 'Đọc lại câu đã sửa, dựng lại video rồi áp dòng thời gian' : 'Xuất video theo dòng thời gian';
    if (TL) { $('nl-ratio').value = TL.canvas.ratio; $('nl-ttot').textContent = ' / ' + fmt(totalDur()); }
    $('nl-vtitle').textContent = (P && P.title) || '';
    if (lk) setSave('lock', 'Chỉ xem');
  }
  $('nl-warn').addEventListener('click', () => {
    const w = (P.lines || []).filter((l) => l.warn); if (!w.length) return;
    const cur = selX && selX.k === 'line' ? w.findIndex((l) => String(l.i) === String(selX.i)) : -1;
    selectPipe('line', w[(cur + 1) % w.length].i);
  });
  $('nl-ratio').addEventListener('change', () => { change(() => { TL.canvas.ratio = $('nl-ratio').value; }); layoutStage(); });

  // ======================================================================================================================
  // Công cụ: tách, xoá trái / phải, dừng hình, đảo ngược, lật, xoay, tách tiếng, đánh dấu, sao chép / dán
  // ======================================================================================================================
  function subCurve(pts, a, b) {
    const out = [[0, r4(curveSpeed(pts, a))]];
    for (const [p, v] of pts) if (p > a + 1e-4 && p < b - 1e-4) out.push([r4((p - a) / (b - a)), v]);
    out.push([1, r4(curveSpeed(pts, b))]);
    return out;
  }
  // tách đoạn c ở thời điểm t: c giữ phần trái, trả về phần phải (đã thêm vào dòng thời gian)
  function splitClip(c, t) {
    const tau = t - c.start, D = clipDur(c);
    if (tau < 1 / FPS || tau > D - 1 / FPS) return null;
    const b = JSON.parse(JSON.stringify(c)); b.id = uid('c');
    if (isMedia(c)) {
      const s = srcAt(c, tau), end = c.in + c.len;
      if (c.curve) { const p0 = clamp((c.reverse ? end - s : s - c.in) / c.len, 0.01, 0.99); b.curve = subCurve(c.curve, p0, 1); c.curve = subCurve(c.curve, 0, p0); }
      if (!c.reverse) { c.len = r4(s - c.in); b.in = r4(s); b.len = r4(end - s); }
      else { b.in = c.in; b.len = r4(s - c.in); c.in = r4(s); c.len = r4(end - s); }
      c.fade_out = 0; b.fade_in = 0;
    } else { c.dur = r4(tau); b.dur = r4(D - tau); }
    if (c.kf) {
      b.kf = {};
      for (const p of Object.keys(c.kf)) {
        const pts = c.kf[p], v = kfValue(pts, tau, c[p]);
        c.kf[p] = [...pts.filter((q) => q[0] < tau - 1e-3), [r4(tau), v]];
        b.kf[p] = [[0, v], ...pts.filter((q) => q[0] > tau + 1e-3).map((q) => [r4(q[0] - tau), q[1]])];
      }
    }
    delete c.anim_out; delete b.anim_in; delete c.tr;
    b.start = r4(t);
    TL.clips.push(b);
    return b;
  }
  // đoạn công cụ tác động: đoạn đang chọn nằm ở vạch phát, không có thì đoạn track chính ở vạch phát
  function targetsAt(t) {
    const live = (c) => c && !trackOf(c).lock && t > c.start + 1e-3 && t < clipEnd(c) - 1e-3;
    const s = sel.map(clipById).filter(live);
    if (s.length) return s;
    const m = mainClips().find(live);
    return m ? [m] : [];
  }
  function toolSplit() {
    const ts = targetsAt(T); if (!ts.length) { toast('Đặt vạch phát lên đoạn cần tách', true); return; }
    let nb = null;
    change(() => { ts.forEach((c) => { const b = splitClip(c, T); if (b && sel.includes(c.id)) nb = b; }); });
    if (nb) { sel = [nb.id]; redraw(); }
  }
  function toolDelSide(left) {
    const ts = targetsAt(T); if (!ts.length) { toast('Đặt vạch phát lên đoạn cần cắt', true); return; }
    let seekTo = T;
    change(() => {
      ts.forEach((c) => {
        const main = trackOf(c).main, st = c.start, b = splitClip(c, T);
        if (!b) return;
        if (left) { TL.clips = TL.clips.filter((x) => x !== c); if (main) seekTo = st; }
        else TL.clips = TL.clips.filter((x) => x !== b);
      });
      sel = [];
    });
    seek(seekTo); movePlayhead(true);
  }
  function toolDelete() {
    if (selX && selX.k === 'tr') { const a = clipById(selX.id); if (a) change(() => { delete a.tr; }); selX = null; redraw(); return; }
    const ids = sel.filter((id) => { const c = clipById(id); return c && !trackOf(c).lock; });
    if (!ids.length) return;
    if (TL.clips.filter((c) => trackOf(c).main).every((c) => ids.includes(c.id))) { toast('Track chính cần ít nhất 1 đoạn', true); return; }
    change(() => { TL.clips = TL.clips.filter((c) => !ids.includes(c.id)); sel = []; });
  }
  async function toolFreeze() {
    if (libLock()) return;
    const c = targetsAt(T).find((x) => x.type === 'video');
    if (!c) { toast('Đặt vạch phát lên 1 đoạn video', true); return; }
    const tau = T - c.start, T0 = T;
    if (toolFreeze.on) return;
    toolFreeze.on = true; toast('Đang chụp khung hình…');
    let r;
    try { r = await post(BASE + '/freeze', { t: srcAt(c, tau).toFixed(3), k: c.src }); } finally { toolFreeze.on = false; }
    if (!r || !r.key) return;
    if (!clipById(c.id)) { toast('Đoạn video vừa bị xoá — chưa chèn khung dừng', true); return; }
    $('nl-toast').hidden = true;
    SRCS[r.key] = r.src;
    const img = baseClip('image', { src: r.key, dur: 3, name: 'Dừng hình' });
    for (const k of ['x', 'y', 'scale', 'rot', 'opacity', 'flip_h', 'flip_v', 'blend', 'crop', 'filter', 'adj', 'lut', 'mask'])
      if (c[k] !== undefined) img[k] = JSON.parse(JSON.stringify(k === 'scale' || k === 'x' || k === 'y' || k === 'rot' || k === 'opacity' ? propVal(c, k) : c[k]));
    change(() => {
      const b = splitClip(c, T0);
      if (trackOf(c).main) insertMain(img, T0);
      else {
        if (b) b.start = r4(b.start + 3);
        img.start = r4(T0); img.track = c.track; TL.clips.push(img);
        TL.clips.filter((x) => x.track === c.track && x !== img && x !== b && x.start >= T0 - 1e-3 && x !== c).forEach((x) => { x.start = r4(x.start + 3); });
      }
    });
    sel = [img.id]; redraw();
  }
  function forSel(types, fn, msg) {
    const cs = sel.map(clipById).filter((c) => c && types.includes(c.type) && !trackOf(c).lock);
    if (!cs.length) { const m = targetsAt(T).filter((c) => types.includes(c.type)); if (m.length) cs.push(...m); }
    if (!cs.length) { toast(msg, true); return; }
    change(() => cs.forEach(fn));
  }
  function toolDetach(c0) {
    const c = c0 || sel.map(clipById).find((x) => x && x.type === 'video');
    if (!c || c.type !== 'video') { toast('Chọn 1 đoạn video', true); return; }
    if (!(SRCS[c.src] || {}).wave) { toast('Đoạn này không có tiếng', true); return; }
    const a = baseClip('audio', { src: c.src, name: 'Tiếng · ' + clipLabel(c) });
    for (const k of ['in', 'len', 'speed', 'curve', 'reverse', 'volume', 'fade_in', 'fade_out', 'voice', 'denoise', 'normalize'])
      if (c[k] !== undefined) a[k] = JSON.parse(JSON.stringify(c[k]));
    if (c.kf && c.kf.volume) a.kf = { volume: JSON.parse(JSON.stringify(c.kf.volume)) };
    change(() => { place(a, c.start, null); c.mute = true; if (c.kf) { delete c.kf.volume; if (!Object.keys(c.kf).length) delete c.kf; } });
    sel = [a.id]; redraw();
  }
  const MCOL = ['#f59e0b', '#22c55e', '#3b82f6', '#ef4444', '#a855f7'];
  function toolMarker() {
    TL.markers = TL.markers || [];
    const i = TL.markers.findIndex((m) => Math.abs(m.t - T) < 3 / pps);
    change(() => {
      if (i >= 0) TL.markers.splice(i, 1);
      else { TL.markers.push({ t: r4(T), c: MCOL[TL.markers.length % MCOL.length] }); TL.markers.sort((a, b) => a.t - b.t); }
    });
  }
  async function beats(c) {
    if (!c || !isMedia(c)) { toast('Chọn 1 đoạn nhạc / video', true); return; }
    toast('Đang dò nhịp…');
    let r;
    try { r = await fetch(`${BASE}/beats?k=${encodeURIComponent(c.src)}`); } catch (e) { toast('Mất kết nối', true); return; }
    if (!r.ok) { toast(await r.text(), true); return; }
    const bs = (await r.json()).beats || [];
    const ts = bs.map((b) => tauOf(c, b)).filter((x) => x != null).map((x) => r4(c.start + x)).slice(0, 300);
    if (!ts.length) { toast('Không dò được nhịp trong đoạn này', true); return; }
    change(() => {
      TL.markers = (TL.markers || []).filter((m) => m.c !== '#facc15');
      ts.forEach((t) => TL.markers.push({ t, c: '#facc15' }));
      TL.markers.sort((a, b) => a.t - b.t);
    });
    toast(`Đã đánh dấu ${ts.length} nhịp — đoạn kéo tới sẽ hút vào nhịp`);
  }
  function copySel() {
    const cs = sel.map(clipById).filter(Boolean); if (!cs.length) return false;
    const t0 = Math.min(...cs.map((c) => c.start));
    clipboard = cs.map((c) => ({ rel: c.start - t0, c: JSON.parse(JSON.stringify(c)), main: trackOf(c).main }));
    return true;
  }
  function paste(at) {
    if (!clipboard || libLock()) return;
    const ns = [];
    change(() => {
      for (const it of clipboard) {
        const c = JSON.parse(JSON.stringify(it.c)); c.id = uid('c'); delete c.tr;
        if (it.main && clipboard.length === 1 && (c.type === 'video' || c.type === 'image')) insertMain(c, at + 1e-3);
        else place(c, at + it.rel, null);
        ns.push(c.id);
      }
    });
    sel = ns; redraw();
  }
  function duplicate() {
    if (!copySel()) return;
    const cs = sel.map(clipById);
    const allMain = cs.every((c) => trackOf(c).main);
    paste(allMain ? clipEnd(cs[cs.length - 1]) - 0.002 : Math.max(...cs.map(clipEnd)));
  }
  function doAction(a, c) {
    switch (a) {
      case 'del': toolDelete(); break;
      case 'dup': duplicate(); break;
      case 'copy': if (copySel()) toast('Đã sao chép'); break;
      case 'cut': if (copySel()) toolDelete(); break;
      case 'paste': paste(T); break;
      case 'split': toolSplit(); break;
      case 'dleft': toolDelSide(true); break;
      case 'dright': toolDelSide(false); break;
      case 'freeze': toolFreeze(); break;
      case 'reverse': forSel(['video', 'audio'], (x) => { x.reverse = !x.reverse; }, 'Chọn 1 đoạn video / âm thanh'); break;
      case 'mirror': forSel(['video', 'image', 'sticker', 'text'], (x) => { x.flip_h = !x.flip_h; }, 'Chọn 1 đoạn hình'); break;
      case 'rotate': forSel(['video', 'image', 'sticker', 'text'], (x) => { let r = Math.round(((x.rot || 0) + 90) / 90) * 90; if (r > 180) r -= 360; x.rot = r; if (x.kf) delete x.kf.rot; }, 'Chọn 1 đoạn hình'); break;
      case 'crop': {
        const cc = c || sel.map(clipById).find((x) => x && (x.type === 'video' || x.type === 'image')) || targetsAt(T).find((x) => x.type === 'video' || x.type === 'image');
        if (!cc) { toast('Chọn 1 đoạn video / ảnh', true); break; }
        sel = [cc.id]; selX = null; inspTab[cc.type] = 'basic'; redraw();
        const h = [...document.querySelectorAll('#nl-insp .ip-s h3')].find((x) => x.textContent.startsWith('Cắt khung'));
        if (h) h.scrollIntoView({ block: 'start' });
        break;
      }
      case 'detach': toolDetach(c); break;
      case 'marker': toolMarker(); break;
      case 'beats': beats(c); break;
      case 'trdel': { const x = clipById(selX.id); if (x) change(() => { delete x.tr; }); selX = null; redraw(); break; }
      case 'trall': {
        const x = clipById(selX.id); if (!x || !x.tr) break;
        const tr = { ...x.tr }, mc = mainClips();
        change(() => mc.slice(0, -1).forEach((m) => { m.tr = { ...tr }; }));
        toast(`Đã dùng cho ${mc.length - 1} chỗ nối`); break;
      }
      case 'resetT': if (c) change(() => { Object.assign(c, { x: 0.5, y: 0.5, scale: c.type === 'sticker' ? 0.35 : 1, rot: 0, opacity: 1, flip_h: false, flip_v: false }); if (c.kf) { for (const k of ['x', 'y', 'scale', 'rot', 'opacity']) delete c.kf[k]; if (!Object.keys(c.kf).length) delete c.kf; } }); break;
      case 'resetC': if (c) change(() => { if (c.type === 'adjust') c.adj = {}; else delete c.adj; delete c.filter; delete c.lut; }); break;
      case 'fill': {
        const p = c && pool.get(c.id); if (!p) break;
        const w = p.wrap.offsetWidth, h = p.wrap.offsetHeight; if (!w || !h) break;
        change(() => { c.x = 0.5; c.y = 0.5; c.scale = r4(Math.max(SW / w, SH / h)); if (c.kf) { delete c.kf.scale; delete c.kf.x; delete c.kf.y; } });
        break;
      }
      case 'ttsText': {
        if (!c || c.type !== 'text' || libLock()) break;
        post(BASE + '/tts', { text: c.text, voice: ($('in-tts-v') || {}).value || 'female', start: c.start.toFixed(3) })
          .then((r) => { if (r && r.job) { toast('Đang đọc — xong sẽ tự thêm vào track âm thanh'); pollState(); } });
        break;
      }
      default: break;
    }
  }
  $('nl-tools').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-tool]'); if (!b) return;
    if (libLock()) return;
    doAction(b.dataset.tool === 'del' ? 'del' : b.dataset.tool, sel.length === 1 ? clipById(sel[0]) : null);
  });

  // ---------------- menu chuột phải ----------------
  const menu = $('nl-menu');
  function showMenu(x, y, items) {
    menu.innerHTML = items.map((it) => it === '-' ? '<hr>' :
      `<button type="button" role="menuitem" data-m="${it[0]}"${it[3] ? ' disabled' : ''}><span>${it[1]}</span>${it[2] ? `<kbd>${it[2]}</kbd>` : ''}</button>`).join('');
    menu.hidden = false;
    const r = menu.getBoundingClientRect();
    menu.style.left = Math.min(x, innerWidth - r.width - 6) + 'px';
    menu.style.top = Math.min(y, innerHeight - r.height - 6) + 'px';
    menu.dataset.at = String(T);
  }
  function hideMenu() { menu.hidden = true; }
  function clipMenu(x, y) {
    const c = sel.length === 1 ? clipById(sel[0]) : null, at = c && T > c.start && T < clipEnd(c);
    const vis = c && ['video', 'image', 'sticker', 'text'].includes(c.type);
    showMenu(x, y, [
      ['split', 'Tách ở vạch phát', 'Ctrl+B', !at && !targetsAt(T).length],
      ['dleft', 'Xoá bên trái vạch phát', 'Q', !at], ['dright', 'Xoá bên phải vạch phát', 'W', !at], '-',
      ['copy', 'Sao chép', 'Ctrl+C'], ['cut', 'Cắt', 'Ctrl+X'], ['paste', 'Dán', 'Ctrl+V', !clipboard], ['dup', 'Nhân bản', 'Ctrl+D'], '-',
      ...(c && c.type === 'video' ? [['freeze', 'Dừng hình'], ['detach', 'Tách tiếng'], ['reverse', c.reverse ? 'Bỏ đảo ngược' : 'Đảo ngược']] : []),
      ...(vis ? [['mirror', 'Lật ngang'], ['rotate', 'Xoay 90°']] : []),
      ...(c && isMedia(c) ? [['beats', 'Dò nhịp']] : []),
      '-', ['del', 'Xoá', 'Delete'],
    ].filter((x, i, a) => !(x === '-' && (i === 0 || a[i - 1] === '-'))));
  }
  menu.addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-m]'); if (!b || b.disabled) return;
    hideMenu();
    const a = b.dataset.m;
    if (a === 'paste') { paste(Number(menu.dataset.at) || T); return; }
    if (locked() && a !== 'copy') { toast(N.why_locked, true); return; }
    doAction(a, sel.length === 1 ? clipById(sel[0]) : null);
  });
  document.addEventListener('pointerdown', (ev) => { if (!menu.hidden && !menu.contains(ev.target)) hideMenu(); }, true);
  window.addEventListener('blur', hideMenu);

  // ---------------- phím tắt ----------------
  const typing = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) && !(el.type === 'range' || el.type === 'checkbox' || el.type === 'button');
  document.addEventListener('keydown', (ev) => {
    if (!TL || $('nl-expdlg').open) return;
    if (ev.key === 'Escape') { if (!menu.hidden) { hideMenu(); return; } if (!$('nl-pvvideo').hidden) { hidePreview(); return; } sel = []; selX = null; redraw(); return; }
    if (typing(ev.target)) return;
    const k = ev.key, ctrl = ev.ctrlKey || ev.metaKey, lk = locked();
    const one = sel.length === 1 ? clipById(sel[0]) : null;
    let done = true;
    if (k === ' ') togglePlay();
    else if (ctrl && (k === 'z' || k === 'Z') && !ev.shiftKey) undo();
    else if (ctrl && (k === 'y' || k === 'Y' || ((k === 'z' || k === 'Z') && ev.shiftKey))) redo();
    else if (ctrl && (k === 'b' || k === 'B')) { if (!lk) toolSplit(); }
    else if (ctrl && (k === 'c' || k === 'C')) { if (copySel()) toast('Đã sao chép'); }
    else if (ctrl && (k === 'x' || k === 'X')) { if (!lk && copySel()) toolDelete(); }
    else if (ctrl && (k === 'v' || k === 'V')) paste(T);
    else if (ctrl && (k === 'd' || k === 'D')) { if (!lk) duplicate(); }
    else if (ctrl && (k === 'a' || k === 'A')) { sel = TL.clips.map((c) => c.id); selX = null; redraw(); }
    else if (ctrl && (k === '=' || k === '+')) setZoom(pps * 1.3, T);
    else if (ctrl && k === '-') setZoom(pps / 1.3, T);
    else if (ctrl) done = false;
    else if (k === 'Delete' || k === 'Backspace') { if (!lk) toolDelete(); }
    else if (k === 'q' || k === 'Q') { if (!lk) toolDelSide(true); }
    else if (k === 'w' || k === 'W') { if (!lk) toolDelSide(false); }
    else if (k === 'm' || k === 'M') { if (!lk) toolMarker(); }
    else if (k === 'n' || k === 'N') $('nl-snap').click();
    else if ((k === 'z' || k === 'Z') && ev.shiftKey) $('nl-zfit').click();
    else if (k === 'ArrowLeft' || k === 'ArrowRight') {
      pause(); const d = (ev.shiftKey ? 1 : 1 / FPS) * (k === 'ArrowLeft' ? -1 : 1);
      seek(Math.round((T + d) * FPS) / FPS); movePlayhead(true);
    } else if (k === 'ArrowUp' || k === 'ArrowDown') {
      const edges = [...new Set([0, totalDur(), ...TL.clips.flatMap((c) => [c.start, clipEnd(c)]), ...(TL.markers || []).map((m) => m.t)])].sort((a, b) => a - b);
      const nx = k === 'ArrowDown' ? edges.find((e) => e > T + 1e-3) : [...edges].reverse().find((e) => e < T - 1e-3);
      if (nx != null) { pause(); seek(nx); movePlayhead(true); }
    } else if (k === 'Home') { pause(); seek(0); movePlayhead(true); }
    else if (k === 'End') { pause(); seek(totalDur()); movePlayhead(true); }
    else if (k === 'i' || k === 'I') { if (one && !lk && one.type === 'text') { inspTab.text = 'text'; drawInspector(); const ta = $('in-text'); if (ta) ta.focus(); } else done = false; }
    else done = false;
    if (done) ev.preventDefault();
  });

  // ======================================================================================================================
  // Xuất, dựng thử
  // ======================================================================================================================
  async function flushSave() {     // -> true khi bản đang thấy đã lưu xong (xuất / dựng thử phải dùng đúng bản này)
    for (let i = 0; i < 300; i++) {
      if (saving) { await new Promise((r) => setTimeout(r, 100)); continue; }
      if (saveT) { clearTimeout(saveT); saveT = null; }
      if (savedVer === editVer) return true;
      if (!(await save()) && !saveT) return false;      // lỗi mạng / máy chủ: dừng, không xuất bản cũ
    }
    return savedVer === editVer;
  }
  function expOpts(name, opts, cur) {
    return `<div class="ip-seg wide">${Object.entries(opts).map(([k, n]) => `<button type="button" data-ex="${name}" data-v="${k}" aria-pressed="${String(k) === String(cur)}">${esc(n)}</button>`).join('')}</div>`;
  }
  function drawExport() {
    const e = TL.export, [a, b] = canvasAspect();
    const s0 = Math.min(SRCS.main ? SRCS.main.w : 1080, SRCS.main ? SRCS.main.h : 1920), res = Number(e.res) || s0;
    const w = a <= b ? res : Math.round(res * a / b / 2) * 2, h = a <= b ? Math.round(res * b / a / 2) * 2 : res;
    const pd = hasP() && P.dirty;
    $('nl-expbody').innerHTML =
      `<div class="ex-r"><label>Độ phân giải</label>${expOpts('res', CAT.export_res, e.res)}</div>` +
      `<div class="ex-r"><label>Tốc độ khung hình</label>${expOpts('fps', CAT.export_fps, e.fps)}</div>` +
      `<div class="ex-r"><label>Chất lượng</label>${expOpts('quality', CAT.quality, e.quality)}</div>` +
      `<div class="ex-r"><label>Mã hoá</label>${expOpts('codec', CAT.codecs, e.codec)}</div>` +
      `<div class="ex-sum"><span>${w} × ${h}</span><span>${fmtS(totalDur())}</span><span>${CAT.ratios[TL.canvas.ratio] || ''}</span></div>` +
      (pd ? `<div class="st-flag warn">${svg(ICO.warn, 14)}<div>Có câu lồng tiếng / phụ đề đã sửa: dytool đọc lại, dựng lại bản edit rồi mới áp dòng thời gian — lâu hơn.</div></div>` : '') +
      (P && ['approved', 'publish_now', 'schedule_pending'].includes(P.status) ? `<div class="st-flag warn">${svg(ICO.warn, 14)}<div>Video đã duyệt sẽ về Chờ duyệt sau khi xuất.</div></div>` : '');
  }
  $('nl-export').addEventListener('click', () => {
    if (libLock() || !TL) return;
    drawExport(); $('nl-expdlg').showModal();
  });
  $('nl-expbody').addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-ex]'); if (!b) return;
    const k = b.dataset.ex, v = k === 'res' || k === 'fps' ? Number(b.dataset.v) : b.dataset.v;
    change(() => { TL.export[k] = v; }, 'ex' + k, { noInsp: true });
    drawExport();
  });
  $('nl-expcancel').addEventListener('click', () => $('nl-expdlg').close());
  $('nl-expform').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    $('nl-expok').disabled = true;
    try {
      if (!(await flushSave())) { toast('Chưa lưu được dòng thời gian — chưa xuất (thử lại)', true); return; }
      const r = await post(BASE + '/export', {});
      if (r && r.job) {
        $('nl-expdlg').close();
        toast(r.held ? 'Đang xuất — video đã duyệt được đưa về Chờ duyệt' : 'Đang xuất — xem tiến độ ở thanh trên');
        pollState();
      }
    } finally { $('nl-expok').disabled = false; }
  });
  $('nl-expdlg').addEventListener('click', (ev) => { if (ev.target === $('nl-expdlg')) $('nl-expdlg').close(); });

  let wantPreview = false;
  $('nl-preview').addEventListener('click', async () => {
    if (libLock() || !TL) return;
    if (N.preview && !N.dirty_since_preview && previewFresh()) { showPreview(); return; }
    if (!(await flushSave())) { toast('Chưa lưu được dòng thời gian — chưa dựng thử (thử lại)', true); return; }
    const r = await post(BASE + '/preview', {});
    if (r && r.job) { wantPreview = true; toast('Đang dựng bản xem thử…'); pollState(); }
  });
  let previewSig = '';
  const previewFresh = () => previewSig && previewSig === JSON.stringify(TL);
  function showPreview() {
    if (!N.preview) return;
    pause();
    const v = $('nl-pvvideo');
    if (v.dataset.src !== N.preview) { v.src = N.preview; v.dataset.src = N.preview; }
    v.hidden = false; $('nl-canvas').hidden = true; $('nl-pvtag').hidden = false;
    $('nl-frame').classList.add('pv');
    v.currentTime = Math.min(T, (v.duration || 1e9) - 0.05);
    v.play().catch(() => {});
    $('nl-preview').setAttribute('aria-pressed', 'true');
  }
  function hidePreview() {
    const v = $('nl-pvvideo');
    if (v.hidden) return;
    v.pause(); v.hidden = true; $('nl-pvtag').hidden = true; $('nl-canvas').hidden = false; $('nl-frame').classList.remove('pv');
    $('nl-preview').setAttribute('aria-pressed', 'false');
  }
  $('nl-pvvideo').addEventListener('timeupdate', () => { const v = $('nl-pvvideo'); if (!v.hidden) { T = clamp(v.currentTime, 0, totalDur()); movePlayhead(true); } });
  $('nl-pvvideo').addEventListener('click', () => { const v = $('nl-pvvideo'); if (v.paused) v.play(); else v.pause(); });

  // ======================================================================================================================
  // Nạp dữ liệu, theo dõi việc nền
  // ======================================================================================================================
  async function getJSON(url) {
    const r = await fetch(url, { cache: 'no-store' });
    if (!r.ok) throw new Error(await r.text());
    return r.json();
  }
  async function loadState() {
    const was = P && P.job ? P.job.state : '';
    try { P = await getJSON(BASE + '/state'); } catch (e) { return; }
    const now = P.job ? P.job.state : '';
    if (P.draft) { const u = P.draft; if (DR.dataset.src !== u) { DR.src = u; DR.dataset.src = u; } } else if (DR.dataset.src) { DR.removeAttribute('src'); DR.dataset.src = ''; DR.load(); }
    if (['running', 'waiting'].includes(was) && !['running', 'waiting'].includes(now)) await onJobEnd(now);
    if (selX && ['line', 'sub', 'box', 'band', 'intro', 'outro'].includes(selX.k)) drawInspector();
    drawTop();
    if (TL) { drawTimeline(); renderFrame(); drawTabs(); if (libTab === 'dub' || libTab === 'subs') drawLibrary(); }
  }
  async function loadNle() {
    let j;
    try { j = await getJSON(BASE + '/nle'); } catch (e) { toast(String(e.message || e), true); return; }
    if (j.none) { N = j; TL = null; showEmpty('Video chưa có bản edit trên máy — bấm Edit ngay / Edit lại ở hộp xem video trước.'); return; }
    N = j; Object.assign(SRCS, j.srcs);
    if (!saveT && !saving && savedVer === editVer) { TL = j.tl; tidy(); }
    $('nl-empty').hidden = true; $('nl-canvas').hidden = false;
    if (!userZoom) fitZoom();
    layoutStage(); redraw();
  }
  async function onJobEnd(state) {
    const keep = sel.slice();
    await loadNle();
    sel = keep.filter((id) => clipById(id));
    if (state === 'done' && wantPreview && N.preview) { wantPreview = false; previewSig = JSON.stringify(TL); showPreview(); }
    else if (state === 'error') { wantPreview = false; toast((P.job && P.job.msg) || 'Lỗi', true); }
    else if (state === 'done') toast((P.job && P.job.msg) || 'Xong');
    redraw();
  }
  let pollT = null;
  function pollState() { clearTimeout(pollT); pollT = setTimeout(tickState, 600); }
  async function tickState() {
    if (!document.hidden) await loadState();
    pollT = setTimeout(tickState, jobRunning() ? 1500 : 6000);
  }
  function showEmpty(msg) {
    const e = $('nl-empty'); e.textContent = msg; e.hidden = false; $('nl-canvas').hidden = true;
    ['nl-export', 'nl-preview'].forEach((id) => { $(id).disabled = true; });
    $('nl-tl').innerHTML = ''; $('nl-insp').innerHTML = ''; $('nl-libbody').innerHTML = '';
  }
  function ensureFont(k) {
    if (!k || !document.fonts) return;
    document.fonts.load(`32px nlf-${k}`).then(() => renderFrame()).catch(() => {});
  }
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { loadAssets().then(drawLibrary); pollState(); } });
  window.addEventListener('beforeunload', (ev) => { if (saveT || saving || savedVer !== editVer) { save(); ev.preventDefault(); ev.returnValue = ''; } });

  async function init() {
    try { CAT = await getJSON('/nle/catalogs'); } catch (e) { showEmpty('Không tải được trình edit — thử mở lại cửa sổ.'); return; }
    const st = document.createElement('style');
    st.textContent = Object.keys(CAT.fonts).map((k) => `@font-face{font-family:nlf-${k};src:url(/nle/font/${k});font-display:swap}`).join('\n');
    document.head.appendChild(st);
    $('nl-ratio').innerHTML = Object.entries(CAT.ratios).map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join('');
    await Promise.all([loadState(), loadAssets()]);
    await loadNle();
    if (!TL) { drawTop(); return; }
    drawTabs(); drawLibrary();
    setPlayIcon(); setSave('', locked() ? 'Chỉ xem' : 'Đã lưu');
    if (locked()) setSave('lock', 'Chỉ xem');
    requestAnimationFrame(tick);
    pollState();
    document.fonts && document.fonts.ready.then(() => renderFrame());
  }
  init();
})();
