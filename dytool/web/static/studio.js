// Cửa sổ Xem lại bản edit (studio.html, editproj.py). Vẽ toàn bộ từ JSON /studio/state:
// trình phát (video chính đã edit, chưa intro / outro) + dòng thời gian chạy theo video + bảng sửa thứ đang chọn.
// Bản nháp: sau khi sửa / đọc lại câu, video tắt tiếng và phát draft.m4a (tiếng đã trộn lại) đồng bộ theo video;
// phụ đề mới của câu đã sửa hiện trong khung tối trên dải phụ đề. Xuất lại = dựng video thật (việc nền, bảng tiến trình).
(() => {
  const B = document.body, PID = B.dataset.pid, VID = B.dataset.vid, BASE = `/videos/${PID}/${VID}/studio`;
  const $ = (id) => document.getElementById(id);
  const V = $('st-video'), DR = $('st-draft'), AUX = $('st-aux'), IO = $('st-io');
  // giọng nhân vật (dub.VOICE_LABELS): mỗi nhân vật 1 giọng — chính + nhân vật thứ 2, 3 mỗi giới
  const VKEYS = [['male', 'Nam'], ['male2', 'Nam 2'], ['male3', 'Nam 3'], ['female', 'Nữ'], ['female2', 'Nữ 2'], ['female3', 'Nữ 3']];
  const HD = 104;                     // bề rộng cột tên hàng (px) — khớp studio.css
  let S = null, sel = null, pps = 60, loadedMain = '', loadedDraft = '', jobWas = '', pollT = null, auxStop = null;

  // ---------------- 3 đoạn: intro · video chính · outro ----------------
  // Dòng thời gian = video cuối cùng (intro + chính + outro). Mốc của câu / phụ đề / vùng che vẫn tính theo video chính
  // (t), vạch phát theo thời gian chung g = t + Di. Video chính phát ở V, intro / outro phát ở IO (đè lên V).
  let seg = 'main';
  const Di = () => (S && S.io && S.io.intro ? S.io.intro.dur : 0);
  const Do = () => (S && S.io && S.io.outro ? S.io.outro.dur : 0);
  const M = () => (S ? S.total || 0 : 0);
  const TOT = () => Di() + M() + Do();
  const fmtM = (t, ds) => fmt(t + Di(), ds);         // mốc video chính -> giờ trên video cuối cùng
  const active = () => (seg === 'main' ? V : IO);
  const isPaused = () => active().paused;
  const G = () => (seg === 'intro' ? IO.currentTime : seg === 'outro' ? Di() + M() + IO.currentTime : Di() + V.currentTime);
  function setSeg(s) {
    if (s !== 'main' && !(S.io && S.io[s])) s = 'main';
    seg = s;
    $('st-vbox').classList.toggle('io-on', s !== 'main');
    IO.hidden = s === 'main';
    if (s === 'main') { IO.pause(); return; }
    V.pause(); DR.pause();
    const src = S.io[s].url;
    if (IO.dataset.src !== src) { IO.dataset.src = src; IO.src = src; IO.load(); }
  }
  function setTime(el, t) {
    if (el.readyState >= 1) el.currentTime = t;
    else el.addEventListener('loadedmetadata', () => { el.currentTime = t; }, { once: true });
  }
  function seekG(g, play) {
    if (!S) return;
    g = Math.max(0, Math.min(TOT(), g));
    if (g < Di()) { setSeg('intro'); setTime(IO, g); }
    else if (g < Di() + M() || !Do()) { setSeg('main'); V.currentTime = Math.min(g - Di(), M()); syncAudio(true); }
    else { setSeg('outro'); setTime(IO, Math.min(g - Di() - M(), Do() - 0.01)); }
    movePlayhead(true);
    if (play) active().play().catch(() => {});
  }
  const togglePlay = () => (isPaused() ? active().play().catch(() => {}) : active().pause());
  IO.addEventListener('ended', () => { if (seg === 'intro') seekG(Di(), true); else setPlayIcon(); });
  V.addEventListener('ended', () => { if (Do()) seekG(Di() + M(), true); });
  IO.addEventListener('play', () => { AUX.pause(); setPlayIcon(); });
  IO.addEventListener('pause', setPlayIcon);

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (t, ds = true) => {
    t = Math.max(0, t || 0);
    const m = Math.floor(t / 60), s = t - m * 60;
    return `${m}:${String(Math.floor(s)).padStart(2, '0')}` + (ds ? ',' + Math.floor((s % 1) * 10) : '');
  };
  const toast = (msg, err) => {
    const t = $('st-toast'); t.textContent = msg; t.className = 'st-toast' + (err ? ' err' : ''); t.hidden = false;
    clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, err ? 6000 : 3000);
  };
  const ICO = {
    warn: '<svg viewBox="0 0 24 24"><path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17v.5"/></svg>',
    info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg>',
  };

  // ---------------- dữ liệu ----------------
  async function load() {
    let r;
    try { r = await fetch(BASE + '/state', { cache: 'no-store' }); } catch (e) { toast('Không kết nối được dytool', true); return; }
    if (!r.ok) { toast(await r.text(), true); return; }
    const st = await r.json();
    if (st.none) { showNone(st); return; }
    const first = !S;
    S = st;
    $('st-vtitle').textContent = S.title || '';
    if (S.main !== loadedMain) {
      const t = V.currentTime || 0, playing = !V.paused;
      loadedMain = S.main;
      V.src = S.main;
      V.addEventListener('loadedmetadata', () => { if (t) V.currentTime = Math.min(t, V.duration || t); if (playing) V.play(); }, { once: true });
    }
    if (S.draft !== loadedDraft) {
      loadedDraft = S.draft;
      if (S.draft) { DR.src = S.draft; DR.load(); } else { DR.removeAttribute('src'); DR.load(); }
      syncAudio(true);
    }
    if (seg !== 'main') setSeg(seg);                // intro / outro vừa dựng lại: nạp file mới
    $('st-draft-tag').hidden = !S.draft;
    V.muted = !!S.draft;
    const ar = (S.w && S.h) ? `${S.w} / ${S.h}` : '9 / 16';
    $('st-vbox').style.aspectRatio = ar;
    if (S.band) {
      const b = $('st-band'); b.hidden = false;
      b.style.top = (S.band[0] * 100) + '%'; b.style.height = ((S.band[1] - S.band[0]) * 100) + '%';
    } else $('st-band').hidden = true;
    if (first) {
      fitZoom();
      if (Di()) seekG(0);              // có intro: mở ra đứng ở đầu video cuối cùng
      const firstWarn = S.lines.find((l) => l.warn);
      sel = firstWarn ? { k: 'line', i: firstWarn.i } : null;
    }
    drawTimeline();
    drawInspector();
    drawTop();
  }

  function showNone(st) {
    $('st-empty').hidden = false;
    $('st-empty').innerHTML = '<div><b>Video này chưa có dự án edit.</b><br>Video edit trước khi có tính năng Xem lại bản edit — ' +
      'bấm Edit lại ở hộp xem video, edit xong mở lại cửa sổ này.</div>';
    $('st-insp').innerHTML = '';
    $('st-export').disabled = true;
  }

  function drawTop() {
    const j = S.job || {}, el = $('st-job');
    const running = j.state === 'running' || j.state === 'waiting';
    el.className = 'st-job' + (j.state === 'error' ? ' err' : j.state === 'done' && Date.now() / 1000 - j.at < 20 ? ' ok' : '');
    if (running) el.innerHTML = `<span class="st-spin"></span>${esc(j.state === 'waiting' ? 'Chờ việc khác xong: ' + j.msg : j.msg)}…`;
    else if (j.state && Date.now() / 1000 - (j.at || 0) < 30) el.textContent = j.msg || '';
    else el.textContent = S.why_locked || (S.dirty ? `${S.dirty} chỗ đã sửa, chưa xuất lại` : '');
    const n = S.warn_n || 0;
    $('st-warn-n').textContent = n;
    $('st-next-warn').classList.toggle('has', n > 0);
    $('st-next-warn').disabled = !n;
    $('st-export').disabled = !S.dirty || running || !!S.why_locked;
    $('st-export-l').textContent = S.dirty ? `Xuất lại video · ${S.dirty} chỗ sửa` : 'Xuất lại video';
    $('st-legend').innerHTML = S.mode === 'dub'
      ? '<span style="color:#3fd6c5">■</span> giọng nam &nbsp;<span style="color:#e38be8">■</span> giọng nữ &nbsp;<span style="color:#f0a346">■</span> cần xem &nbsp;● đã sửa'
      : 'Bấm 1 câu phụ đề để sửa chữ';
    // việc nền đang chạy: hỏi lại thường xuyên; xong thì nạp lại dữ liệu (âm thanh / video mới)
    clearTimeout(pollT);
    if (running) pollT = setTimeout(load, 1500);
    if (jobWas && !running && jobWas !== j.state + j.at) {
      if (j.state === 'error') toast(j.msg || 'Có lỗi', true); else if (j.msg) toast(j.msg);
    }
    jobWas = running ? 'run' : (j.state + j.at);
  }

  // ---------------- dòng thời gian ----------------
  const zoomToSlider = (p) => Math.round(Math.log(p / 10) / Math.log(40) * 100);
  const sliderToZoom = (v) => 10 * Math.pow(40, v / 100);
  // vừa cả video trong khung dòng thời gian (cho tới khi người dùng tự thu phóng)
  let userZoom = false;
  function fitZoom() {
    let w = $('st-scroll').clientWidth;
    if (w < 300) w = window.innerWidth;          // cửa sổ đang ẩn lúc nạp -> bề rộng 0
    pps = Math.max(10, Math.min(400, (w - HD - 48) / Math.max(1, TOT() || 10)));
    $('st-zoom').value = zoomToSlider(pps);
  }
  window.addEventListener('resize', () => { if (S && !userZoom) { fitZoom(); drawTimeline(); } });
  const X = (t) => (t + Di()) * pps;       // mốc video chính -> px
  const XG = (g) => g * pps;               // thời gian chung -> px

  function drawTimeline() {
    const tot = M() || 1, all = TOT() || 1, W = Math.ceil(XG(all)) + HD + 40;
    const inner = $('st-tlinner');
    inner.style.width = W + 'px';
    let step = [0.5, 1, 2, 5, 10, 15, 30, 60].find((s) => s * pps >= 64) || 60;
    let ticks = '';
    for (let t = 0; t <= all + 0.001; t += step) ticks += `<span style="left:${XG(t)}px">${fmt(t, step < 1)}</span>`;
    const small = step / 5;
    for (let t = 0; t <= all; t += small) ticks += `<i style="left:${XG(t)}px"></i>`;
    const blk = (k, i, a, b, cls, text, title) =>
      `<div class="st-blk ${cls}${sel && sel.k === k && String(sel.i) === String(i) ? ' sel' : ''}" data-k="${k}" data-i="${i}" ` +
      `style="left:${X(a)}px;width:${Math.max(4, X(b) - X(a))}px" title="${esc(title || text)}"><span>${esc(text)}</span></div>`;
    let rows = `<div class="tl-ruler" id="st-ruler"><div class="tl-hd">${fmt(G())}</div><div class="st-ticks">${ticks}</div></div>`;
    const zones = (Di() ? `<div class="st-io-zone" style="left:0;width:${XG(Di())}px"></div>` : '') +
      (Do() ? `<div class="st-io-zone" style="left:${X(tot)}px;width:${XG(Do())}px"></div>` : '');
    if (S.io) {
      let io = '';
      if (S.io.intro) io += blk('intro', 0, -Di(), 0, 'io', 'Intro' + (S.io.intro.title ? ' · ' + S.io.intro.title.replace(/\n/g, ' ') : ''), 'Intro — bấm để sửa chữ');
      if (S.io.outro) io += blk('outro', 0, tot, tot + Do(), 'io', 'Outro · ' + (S.io.outro.name || ''), 'Outro — bấm để sửa chữ');
      rows += `<div class="tl-row r-sm"><div class="tl-hd">Intro · outro</div><div class="st-track">${io}</div></div>`;
    }
    rows += `<div class="tl-row r-strip"><div class="tl-hd">Hình</div><div class="st-track">${zones}<div class="st-strip" style="left:${X(0)}px;width:${X(tot) - X(0)}px;background-image:url('${S.strip}')"></div></div></div>`;
    let look = '';
    if (S.band && S.blur_band) look += blk('band', 0, 0, tot, 'band half-t', 'Dải phụ đề Trung (cả video)', 'Dải làm mờ phụ đề Trung — bấm để chỉnh');
    let nOther = 0;
    (S.boxes || []).forEach((b, k) => {
      const sub = !!b.sub;
      look += blk('box', k, b.t0, b.t1, 'box ' + (sub ? 'half-t erase' : 'half-b') + (b.off ? ' off' : ''),
        sub ? 'Xoá phụ đề Trung' : `Chữ Trung khác ${++nOther}`,
        sub ? 'Xoá chữ phụ đề Trung đúng chỗ, lúc câu hiện — bấm để xem / bỏ' : 'Vùng chữ Trung khác được che — bấm để xem / bỏ');
    });
    rows += `<div class="tl-row r-look"><div class="tl-hd">Che chữ</div><div class="st-track">${look}</div></div>`;
    if (S.mode === 'dub') {
      let ls = '';
      S.lines.forEach((l, n) => {
        const vk = l.vkey || l.gender || 'male', sn = /\d$/.test(vk) ? ' s' + vk.slice(-1) : '';
        const cls = (l.muted ? 'mute' : l.warn ? 'warn' : vk.startsWith('female') ? 'f' + sn : sn.trim()) + (l.edited ? ' ed' : '');
        ls += blk('line', l.i, l.start, l.end, cls, `${n + 1}. ${l.muted ? '(giọng gốc) ' : ''}${l.vi}`,
                  `Câu ${n + 1} · ${(VKEYS.find(([k]) => k === vk) || ['', 'Nam'])[1]}: ${l.vi}${l.warn ? '\n⚠ ' + l.flags.filter((f) => f.warn).map((f) => f.text).join(' · ') : ''}`);
      });
      rows += `<div class="tl-row"><div class="tl-hd">Lồng tiếng</div><div class="st-track">${ls}</div></div>`;
    }
    let ss = '';
    S.subs.forEach((c, n) => {
      const k = S.mode === 'dub' ? 'line' : 'sub', i = S.mode === 'dub' ? c.line : n;
      ss += blk(k, i, c.start, c.end, 'sub' + (c.edited ? ' ed' : ''), c.text);
    });
    rows += `<div class="tl-row r-sm"><div class="tl-hd">Phụ đề</div><div class="st-track">${ss}</div></div>`;
    rows += `<div class="tl-row r-wave"><div class="tl-hd">Âm thanh</div><div class="st-track"><div class="st-wave" style="left:${X(0)}px;width:${X(tot) - X(0)}px;background-image:url('${S.wave}')"></div></div></div>`;
    rows += '<div class="tl-ph" id="st-ph"></div>';
    inner.innerHTML = rows;
    movePlayhead();
  }

  function movePlayhead(follow) {
    const g = S ? G() : 0, t = V.currentTime || 0, ph = $('st-ph');
    if (!ph) return;
    ph.style.left = (HD + XG(g)) + 'px';
    const hd = document.querySelector('#st-ruler .tl-hd'); if (hd) hd.textContent = fmt(g);
    $('st-time').textContent = `${fmt(g)} / ${fmt(S ? TOT() : 0, false)}`;
    // khối đang phát sáng viền
    document.querySelectorAll('.st-blk.now').forEach((b) => b.classList.remove('now'));
    if (S && seg !== 'main') document.querySelectorAll(`.st-blk[data-k="${seg}"]`).forEach((b) => b.classList.add('now'));
    else if (S) {
      const cur = S.lines.find((l) => t >= l.start && t < l.end);
      if (cur) document.querySelectorAll(`.st-blk[data-k="line"][data-i="${cur.i}"]`).forEach((b) => b.classList.add('now'));
    }
    if (follow && $('st-follow').checked) {
      const sc = $('st-scroll'), x = HD + XG(g), vw = sc.clientWidth;
      if (x < sc.scrollLeft + HD + 20 || x > sc.scrollLeft + vw - 60) sc.scrollLeft = Math.max(0, x - HD - vw * 0.25);
    }
    drawOverlay(t);
  }

  // phụ đề mới của câu đã sửa (bản nháp): khung tối trên dải phụ đề, che chữ cũ đã in trong video
  function drawOverlay(t) {
    const o = $('st-ovl');
    if (!S || !S.draft) { o.hidden = true; return; }
    const cue = S.subs.find((c) => t >= c.start && t < c.end && (S.mode === 'dub' ? (S.lines.find((l) => l.i === c.line) || {}).edited : c.edited));
    if (!cue) { o.hidden = true; return; }
    const y = S.band ? (S.band[0] + S.band[1]) / 2 : 0.8;
    o.style.top = (y * 100) + '%'; o.textContent = cue.text; o.hidden = false;
  }

  // tua theo mốc video chính (câu, phụ đề, vùng che); số âm = trong intro
  function seek(t, play) { seekG(t + Di(), play); }

  // ---------------- bản nháp: tiếng đồng bộ theo video ----------------
  function syncAudio(force) {
    if (!S || !S.draft || !DR.src || seg !== 'main') { DR.pause(); return; }
    if (force || Math.abs(DR.currentTime - V.currentTime) > 0.15) { try { DR.currentTime = V.currentTime; } catch (e) { /* chưa nạp */ } }
    if (V.paused) DR.pause(); else DR.play().catch(() => {});
  }
  V.addEventListener('play', () => { AUX.pause(); syncAudio(true); setPlayIcon(); });
  V.addEventListener('pause', () => { syncAudio(); setPlayIcon(); });
  V.addEventListener('seeked', () => syncAudio(true));
  V.addEventListener('ratechange', () => { DR.playbackRate = V.playbackRate; });
  const tick = () => { if (S) { movePlayhead(!isPaused()); if (seg === 'main' && !V.paused) syncAudio(); } requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  function setPlayIcon() {
    const p = S ? isPaused() : V.paused;
    $('st-play').innerHTML = p
      ? '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M8 5v14l11-7z"/></svg>'
      : '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M7 5h4v14H7zM13 5h4v14h-4z"/></svg>';
    $('st-play').setAttribute('aria-label', p ? 'Phát' : 'Dừng');
  }

  // nghe 1 file riêng (clip câu / giọng gốc) từ a tới b giây
  function playAux(src, a, b) {
    V.pause(); clearInterval(auxStop);
    AUX.src = src;
    AUX.addEventListener('loadedmetadata', () => {
      AUX.currentTime = a || 0; AUX.play().catch(() => {});
      if (b) auxStop = setInterval(() => { if (AUX.currentTime >= b) { AUX.pause(); clearInterval(auxStop); } }, 50);
    }, { once: true });
    AUX.load();
  }

  // ---------------- bảng sửa ----------------
  function lineOf(i) { return S.lines.find((l) => String(l.i) === String(i)); }

  function drawInspector() {
    const P = $('st-insp');
    if (!S) return;
    const locked = S.why_locked;
    const running = ['running', 'waiting'].includes((S.job || {}).state);
    const dis = locked || running ? 'disabled' : '';
    if (sel && (sel.k === 'intro' || sel.k === 'outro')) {
      const it = S.io && S.io[sel.k]; if (!it) { sel = null; return drawInspector(); }
      const a0 = sel.k === 'intro' ? 0 : Di() + M(), a1 = a0 + it.dur;
      const head = `<h2>${sel.k === 'intro' ? 'Intro' : 'Outro'} <span class="sub">${fmt(a0)} – ${fmt(a1)}</span></h2>`;
      const foot = `<div class="row"><button type="button" class="ed-b pri" data-act="iosave" ${dis}>Lưu &amp; dựng lại ${sel.k}</button>
          <button type="button" class="ed-b" data-listen="io">Phát ${sel.k}</button></div>
        ${locked ? `<p class="st-hint">${esc(locked)}</p>` : ''}`;
      if (sel.k === 'intro') {
        const pos = it.pos || 'auto';
        P.innerHTML = head + `
          <div><div class="lbl"><span>Chữ trên intro</span><span>${it.own ? 'chữ riêng' : 'theo tiêu đề cover'}</span></div>
            <textarea id="st-io-title" rows="3" maxlength="130" ${dis} placeholder="Để trống = không chữ · Enter = xuống dòng">${esc(it.title)}</textarea></div>
          <div><div class="lbl">Vị trí chữ</div>
            <div class="st-seg" role="group" aria-label="Vị trí chữ intro">
              ${[['auto', 'Tự chọn'], ['top', 'Trên'], ['mid', 'Giữa'], ['bottom', 'Dưới']].map(([k, t]) =>
                `<button type="button" data-pos="${k}" aria-pressed="${pos === k}" ${dis}>${t}</button>`).join('')}</div></div>
          ${it.own ? `<div class="row"><button type="button" class="ed-b" data-act="iofollow" ${dis}>Dùng lại tiêu đề cover</button></div>` : ''}` + foot;
      } else {
        P.innerHTML = head + `
          <div><div class="lbl">Tên kênh</div><textarea id="st-io-name" class="st-short" rows="1" maxlength="60" ${dis}>${esc(it.name)}</textarea></div>
          <div><div class="lbl"><span>Lời mời</span><span>${it.voice ? 'giọng kênh đọc' : 'không đọc'}</span></div>
            <textarea id="st-io-cta" rows="2" maxlength="120" ${dis}>${esc(it.cta)}</textarea></div>` + foot;
      }
      return;
    }
    if (sel && sel.k === 'line' && S.mode === 'dub') {
      const l = lineOf(sel.i); if (!l) { sel = null; return drawInspector(); }
      const n = S.lines.indexOf(l) + 1;
      const flags = l.flags.map((f) => `<div class="st-flag ${f.warn ? 'warn' : ''}">${f.warn ? ICO.warn : ICO.info}<div>${esc(f.text)}` +
        (f.k === 'heard' && l.heard ? `<br>Máy nghe được: <q>${esc(l.heard)}</q>` : '') + '</div></div>').join('');
      P.innerHTML = `
        <h2>Câu ${n} <span class="sub">${fmtM(l.start)} – ${fmtM(l.end)} · giọng ${(VKEYS.find(([k]) => k === (l.vkey || l.gender)) || ['', 'nam'])[1].toLowerCase()}${l.edited ? ' · đã sửa' : ''}</span></h2>
        ${flags}
        <div><div class="lbl">Câu gốc</div><div class="zh" lang="zh">${esc(l.zh)}</div>${l.asr && l.asr !== l.zh ? `<div class="asr" lang="zh">Nghe được: ${esc(l.asr)}</div>` : ''}</div>
        <div><div class="lbl"><span>Tiếng Việt (máy đọc câu này)</span><span>${l.rate ? l.rate.toFixed(1) + ' âm tiết / giây' : ''}</span></div>
          <textarea id="st-text" ${dis} spellcheck="false">${esc(l.vi)}</textarea></div>
        <div class="row">
          <button type="button" class="ed-b pri" data-act="read" ${dis} title="Đọc lại đúng chữ trong ô">Đọc lại câu này</button>
          <button type="button" class="ed-b" data-listen="clip" title="Nghe giọng Việt của câu">Nghe câu</button>
          <button type="button" class="ed-b" data-listen="orig" ${S.vocals ? '' : 'disabled'} title="Nghe giọng gốc (đã tách khỏi nhạc nền)">Nghe gốc</button>
          <button type="button" class="ed-b" data-listen="scene" title="Phát đoạn này trên video">Phát đoạn</button>
        </div>
        <div><div class="lbl">Dịch lại bằng AI</div>
          <div class="row">
            ${[['natural', 'Tự nhiên hơn'], ['short', 'Ngắn hơn'], ['close', 'Sát nghĩa hơn'], ['funny', 'Hài hơn'], ['other', 'Cách khác']]
              .map(([k, t]) => `<button type="button" class="ed-b" data-act="redo" data-hint="${k}" ${dis}>${t}</button>`).join('')}
          </div></div>
        <div><div class="lbl">Giọng đọc</div>
          <div class="row" style="align-items:center">
            <div class="st-seg" role="group" aria-label="Giọng nhân vật">
              ${VKEYS.map(([k, t]) => `<button type="button" data-act="gender" data-g="${k}" aria-pressed="${(l.vkey || l.gender || 'male') === k}" ${dis}>${t}</button>`).join('')}</div>
            <button type="button" class="ed-b" data-act="voice" ${dis} title="Đọc lại cùng câu, cách đọc khác">Đọc kiểu khác</button>
            <button type="button" class="ed-b" data-act="${l.muted ? 'unmute' : 'mute'}" ${dis}>${l.muted ? 'Dùng lại lồng tiếng' : 'Bỏ lồng tiếng câu này'}</button>
          </div></div>
        ${locked ? `<p class="st-hint">${esc(locked)}</p>` : ''}`;
      return;
    }
    if (sel && sel.k === 'sub') {
      const c = S.subs[sel.i]; if (!c) { sel = null; return drawInspector(); }
      P.innerHTML = `
        <h2>Phụ đề ${Number(sel.i) + 1} <span class="sub">${fmtM(c.start)} – ${fmtM(c.end)}${c.edited ? ' · đã sửa' : ''}</span></h2>
        ${c.zh ? `<div><div class="lbl">Câu gốc</div><div class="zh" lang="zh">${esc(c.zh)}</div></div>` : ''}
        <div><div class="lbl">Tiếng Việt</div><textarea id="st-text" ${dis}>${esc(c.text)}</textarea></div>
        <div class="row"><button type="button" class="ed-b pri" data-act="subsave" ${dis}>Lưu chữ</button>
          <button type="button" class="ed-b" data-listen="scene">Phát đoạn</button></div>`;
      return;
    }
    if (sel && sel.k === 'box') {
      const b = S.boxes[sel.i]; if (!b) { sel = null; return drawInspector(); }
      P.innerHTML = `
        <h2>${b.sub ? 'Xoá phụ đề Trung' : 'Vùng che chữ Trung'} <span class="sub">${fmtM(b.t0)} – ${fmtM(b.t1)}</span></h2>
        <div class="st-flag">${ICO.info}<div>${b.sub ? 'Chữ phụ đề Trung ở ô này được xoá (lấp bằng hình xung quanh) đúng lúc câu hiện.' : 'Máy thấy chữ Trung ở vùng này (ngoài dải phụ đề) và che trong lúc chữ hiện.'} Che nhầm thứ cần thấy thì bỏ vùng này rồi Xuất lại.</div></div>
        <div class="row"><button type="button" class="ed-b ${b.off ? 'pri' : ''}" data-act="boxoff" data-off="${b.off ? 0 : 1}" ${dis}>${b.off ? 'Che lại vùng này' : 'Không che vùng này'}</button>
          <button type="button" class="ed-b" data-listen="scene">Phát đoạn</button></div>`;
      return;
    }
    if (sel && sel.k === 'band') {
      const b = S.band || [0.8, 0.88];
      P.innerHTML = `
        <h2>Dải che phụ đề Trung</h2>
        <div class="st-flag">${ICO.info}<div>Dải mờ đặt đúng chỗ phụ đề Trung, phụ đề Việt nằm giữa dải. Lệch thì chỉnh rồi Xuất lại (khung nét đứt trên video là vị trí hiện tại).</div></div>
        <div class="st-num"><div><div class="lbl">Mép trên (% chiều cao)</div><input type="number" id="st-b0" step="0.5" min="0" max="99" value="${(b[0] * 100).toFixed(1)}" ${dis}></div>
          <div><div class="lbl">Mép dưới (%)</div><input type="number" id="st-b1" step="0.5" min="1" max="100" value="${(b[1] * 100).toFixed(1)}" ${dis}></div></div>
        <div class="row"><button type="button" class="ed-b pri" data-act="band" ${dis}>Dùng vị trí này</button>
          ${S.band0 ? `<button type="button" class="ed-b" data-act="band0" ${dis}>Về vị trí máy dò</button>` : ''}</div>`;
      return;
    }
    // chưa chọn gì: tóm tắt + danh sách chỗ cần xem
    const warn = S.lines.filter((l) => l.warn);
    P.innerHTML = `
      <h2>Tool đã edit những gì</h2>
      <div class="st-sum">
        <div><b>${S.mode === 'dub' ? S.lines.length : S.subs.length}</b><span>${S.mode === 'dub' ? 'câu lồng tiếng' : 'câu phụ đề'}</span></div>
        <div><b>${warn.length}</b><span>câu cần xem</span></div>
        <div><b>${(S.boxes || []).length + (S.band ? 1 : 0)}</b><span>vùng che chữ</span></div></div>
      ${S.enhance ? '<div class="st-flag">' + ICO.info + '<div>Video gốc độ phân giải thấp — đã khử nhiễu, làm nét.</div></div>' : ''}
      ${(S.dropped || []).length ? `<div class="st-flag warn">${ICO.warn}<div>${S.dropped.length} câu cuối bị bỏ vì hết thời lượng video: ${esc(S.dropped.map((d) => d.vi).join(' · '))}</div></div>` : ''}
      ${warn.length ? '<div><div class="lbl">Câu máy thấy có vấn đề</div><div class="st-list">' + warn.map((l) =>
        `<button type="button" data-goto="${l.i}"><span class="t">${fmtM(l.start)}</span><span class="w">${esc(l.flags.find((f) => f.warn).text.split(' (')[0])}</span><span>${esc(l.vi)}</span></button>`).join('') + '</div></div>'
        : (S.mode === 'dub' ? '<div class="st-flag">' + ICO.info + '<div>Máy nghe lại mọi câu thấy khớp — vẫn nên nghe qua 1 lượt.</div></div>' : '')}
      <p class="st-hint">Bấm 1 khối trên dòng thời gian để xem và sửa. Space phát / dừng · ← → 1 giây · ↑ ↓ câu trước / sau · N câu cần xem.</p>`;
  }

  // ---------------- thao tác ----------------
  async function post(url, body) {
    const fd = new FormData(); Object.entries(body || {}).forEach(([k, v]) => fd.append(k, v));
    let r;
    try { r = await fetch(url, { method: 'POST', body: fd }); } catch (e) { toast('Không kết nối được dytool', true); return null; }
    if (!r.ok) { toast(await r.text(), true); return null; }
    return r.json().catch(() => ({}));
  }

  async function act(btn) {
    const a = btn.dataset.act;
    btn.disabled = true;
    try {
      if (['read', 'redo', 'voice', 'gender', 'mute', 'unmute'].includes(a)) {
        const body = { act: a };
        if (a === 'read') body.text = ($('st-text') || {}).value || '';
        if (a === 'redo') body.hint = btn.dataset.hint;
        if (a === 'gender') body.gender = btn.dataset.g;
        const r = await post(`${BASE}/line/${sel.i}`, body);
        if (r && r.job) toast('Đang làm — xem tiến độ ở thanh trên');
      } else if (a === 'iosave' || a === 'iofollow') {
        const body = { act: a === 'iosave' ? 'save' : 'follow' };
        if (sel.k === 'intro') {
          if (a === 'iosave') body.intro_title = ($('st-io-title') || {}).value || '';
          const p = document.querySelector('[data-pos][aria-pressed="true"]');
          if (p) body.pos = p.dataset.pos;
        } else {
          body.outro_name = ($('st-io-name') || {}).value || '';
          body.outro_cta = ($('st-io-cta') || {}).value || '';
        }
        const r = await post(`${BASE}/io`, body);
        if (r && r.held) toast('Video đã duyệt được đưa về Chờ duyệt — dựng xong duyệt lại nhé');
        else if (r && r.job) toast(`Đang dựng lại ${sel.k} — xem tiến độ ở thanh trên`);
      } else if (a === 'subsave') {
        await post(`${BASE}/sub/${sel.i}`, { text: ($('st-text') || {}).value || '' });
      } else if (a === 'boxoff') {
        await post(`${BASE}/look`, { box: sel.i, off: btn.dataset.off });
      } else if (a === 'band' || a === 'band0') {
        const b = a === 'band0' ? S.band0 : [Number($('st-b0').value) / 100, Number($('st-b1').value) / 100];
        await post(`${BASE}/look`, { band: b.join(',') });
      }
    } finally { await load(); }
  }

  document.addEventListener('click', (e) => {
    const b = e.target.closest('.st-blk');
    if (b) {
      sel = { k: b.dataset.k, i: b.dataset.i };
      const t = b.dataset.k === 'line' ? lineOf(b.dataset.i).start : b.dataset.k === 'sub' ? S.subs[b.dataset.i].start :
        b.dataset.k === 'box' ? S.boxes[b.dataset.i].t0 : null;
      if (b.dataset.k === 'intro') seekG(0);
      else if (b.dataset.k === 'outro') seekG(Di() + M());
      else if (t != null) seek(t);
      drawTimeline(); drawInspector(); return;
    }
    const g = e.target.closest('[data-goto]');
    if (g) { sel = { k: 'line', i: g.dataset.goto }; seek(lineOf(g.dataset.goto).start); drawTimeline(); drawInspector(); return; }
    const ps = e.target.closest('[data-pos]');
    if (ps && !ps.disabled) {          // chọn vị trí chữ intro: chỉ đánh dấu, Lưu & dựng lại mới áp
      ps.parentElement.querySelectorAll('[data-pos]').forEach((x) => x.setAttribute('aria-pressed', String(x === ps)));
      return;
    }
    const a = e.target.closest('[data-act]');
    if (a && !a.disabled) { act(a); return; }
    const l = e.target.closest('[data-listen]');
    if (l && sel) {
      const kind = l.dataset.listen;
      if (kind === 'io') {
        seekG(sel.k === 'intro' ? 0 : Di() + M(), true);
        if (sel.k === 'intro') stopAtG(Di() + 0.6);
      } else if (sel.k === 'line') {
        const ln = lineOf(sel.i);
        if (kind === 'clip') playAux(ln.clip, 0, 0);
        else if (kind === 'orig') playAux(S.vocals, (ln.src || [ln.start])[0] - 0.1, (ln.src || [0, ln.end])[1] + 0.3);
        else { seek(Math.max(0, ln.start - 0.6), true); stopAt(ln.end + 0.5); }
      } else {
        const a0 = sel.k === 'sub' ? S.subs[sel.i].start : sel.k === 'box' ? S.boxes[sel.i].t0 : 0;
        const b0 = sel.k === 'sub' ? S.subs[sel.i].end : sel.k === 'box' ? S.boxes[sel.i].t1 : 0;
        seek(Math.max(0, a0 - 0.5), true); if (b0) stopAt(b0 + 0.5);
      }
    }
  });
  // dừng khi tới thời gian chung g (phát intro rồi thêm chút video chính)
  function stopAtG(g) {
    clearInterval(stopT);
    stopT = setInterval(() => { if (G() >= g || isPaused()) { active().pause(); clearInterval(stopT); } }, 50);
  }
  let stopT = null;
  function stopAt(t) {
    clearInterval(stopT);
    stopT = setInterval(() => { if (V.currentTime >= t || V.paused) { V.pause(); clearInterval(stopT); } }, 50);
  }

  // bấm / kéo trên thước hoặc vùng trống của dòng thời gian = tua
  let dragging = false;
  const gAt = (ev) => {
    const r = $('st-tlinner').getBoundingClientRect();
    return (ev.clientX - r.left - HD) / pps;
  };
  $('st-tlinner').addEventListener('pointerdown', (ev) => {
    if (ev.target.closest('.st-blk') || ev.target.closest('.tl-hd')) return;
    dragging = true; seekG(gAt(ev));
    $('st-tlinner').setPointerCapture(ev.pointerId);
  });
  $('st-tlinner').addEventListener('pointermove', (ev) => { if (dragging) seekG(gAt(ev)); });
  $('st-tlinner').addEventListener('pointerup', () => { if (dragging) { dragging = false; syncAudio(true); } });

  $('st-zoom').addEventListener('input', () => {
    const sc = $('st-scroll'), tMid = (sc.scrollLeft + sc.clientWidth / 2 - HD) / pps;
    pps = sliderToZoom(Number($('st-zoom').value));
    userZoom = true;
    drawTimeline();
    sc.scrollLeft = Math.max(0, HD + XG(tMid) - sc.clientWidth / 2);
  });
  $('st-scroll').addEventListener('wheel', (ev) => {
    if (ev.ctrlKey) { ev.preventDefault(); const z = $('st-zoom'); z.value = Number(z.value) - Math.sign(ev.deltaY) * 6; z.dispatchEvent(new Event('input')); }
  }, { passive: false });

  $('st-play').addEventListener('click', togglePlay);
  $('st-back').addEventListener('click', () => seekG(G() - 1));
  $('st-fwd').addEventListener('click', () => seekG(G() + 1));
  const stepLine = (dir) => {
    if (!S || !S.lines.length) return;
    const t = seg === 'intro' ? -1 : seg === 'outro' ? M() + 1 : V.currentTime;
    const list = S.lines;
    let k = list.findIndex((l) => l.start > t + 0.05);
    let target = dir > 0 ? list[k < 0 ? list.length - 1 : k] : [...list].reverse().find((l) => l.start < t - 0.3) || list[0];
    sel = { k: 'line', i: target.i }; seek(target.start); drawTimeline(); drawInspector();
  };
  $('st-prev').addEventListener('click', () => stepLine(-1));
  $('st-next').addEventListener('click', () => stepLine(1));
  const nextWarn = () => {
    const w = S.lines.filter((l) => l.warn); if (!w.length) return;
    const cur = sel && sel.k === 'line' ? S.lines.findIndex((l) => String(l.i) === String(sel.i)) : -1;
    const nx = w.find((l) => S.lines.indexOf(l) > cur) || w[0];
    sel = { k: 'line', i: nx.i }; seek(nx.start); drawTimeline(); drawInspector();
  };
  $('st-next-warn').addEventListener('click', nextWarn);
  $('st-export').addEventListener('click', async () => {
    $('st-export').disabled = true;
    const r = await post(BASE + '/export', {});
    if (r && r.held) toast('Video đã duyệt được đưa về Chờ duyệt — xuất xong duyệt lại nhé');
    else if (r) toast('Đang xuất lại video — xem tiến độ ở thanh trên');
    load();
  });

  document.addEventListener('keydown', (e) => {
    if (e.target.closest('textarea, input, select')) return;
    if (e.key === ' ') { e.preventDefault(); togglePlay(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); seekG(G() - 1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); seekG(G() + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); stepLine(-1); }
    else if (e.key === 'ArrowDown') { e.preventDefault(); stepLine(1); }
    else if (e.key === 'n' || e.key === 'N') nextWarn();
    else if (e.key === 'Escape') { sel = null; drawTimeline(); drawInspector(); }
  });

  load();
  // cửa sổ quay lại (đã xuất ở chỗ khác…): nạp lại dữ liệu
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
