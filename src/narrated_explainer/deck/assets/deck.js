(function () {
  'use strict';
  /* ---------- deck ---------- */
  var slides = [].slice.call(document.querySelectorAll('.slide'));
  var total = slides.length, idx = 0, allMode = false;
  var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var curEl = document.getElementById('cur');
  var bar = document.querySelector('.progress'), barFill = bar.querySelector('i');
  var prevBtn = document.getElementById('prev'), nextBtn = document.getElementById('next');
  var allBtn = document.getElementById('allbtn'), narrBtn = document.getElementById('narrbtn');
  var slideListBtn = document.getElementById('listbtn'), slideList = document.getElementById('slidelist');
  var audios = slides.map(function (s) { return s.querySelector('audio'); });
  var CUES = {}, MAP = {};
  try { CUES = JSON.parse(document.getElementById('cues').textContent); } catch (ignored) { /* no cues: plain slides */ }
  try { MAP = JSON.parse(document.getElementById('cuemap').textContent); } catch (ignored) { /* no targets */ }
  var EASE = 'cubic-bezier(0.23,1,0.32,1)', FIN = 160, FOUT = 120, LOW = 0.3, LANE = 26;
  var NS = 'http://www.w3.org/2000/svg';
  var shownK = slides.map(function () { return -2; });
  var fadesBy = slides.map(function () { return null; });

  /* ---------- high-level slides: keep legacy SVG animation still ---------- */
/*@JS_MOTION@*/

  /* ---------- code stops: tree and code panel end at the window's bottom edge (measured, never a smaller font) ---------- */
  function fitCode(i) {
    var s = slides[i], cols = s.querySelector('.codecols'), panel = s.querySelector('.codepanel');
    if (!cols || !panel) return;
    if (allMode || !s.getClientRects().length) { s.style.removeProperty('--codeh'); s.style.removeProperty('--treeh'); return; }
    var top = cols.getBoundingClientRect().top + window.scrollY;
    var avail = Math.max(288, Math.floor(window.innerHeight - top - 16));
    var lead = panel.getBoundingClientRect().top - cols.getBoundingClientRect().top;
    setCodeRoom(s, avail, lead);
    /* margins and padding below the code (the page's) differ per deck: give back what still overflows */
    var over = document.documentElement.scrollHeight - window.innerHeight;
    if (over > 0) setCodeRoom(s, Math.max(288, avail - over), lead);
  }
  function setCodeRoom(s, avail, lead) {
    s.style.setProperty('--treeh', avail + 'px');
    s.style.setProperty('--codeh', Math.max(288, Math.floor(avail - lead)) + 'px');
  }

  /* ---------- changed-files tree: the lit row is always the file of the code panel the cue shows ---------- */
  function markFile(s, targets) {
    var tree = s.querySelector('.ftree:not(.ft-sample) .ft-scroll');
    if (!tree) return;
    var wrap = targets.length ? targets[0].closest('.codewrap') : s.querySelector('.codewrap');
    var path = wrap ? wrap.getAttribute('data-path') : '';
    var cur = null;
    [].forEach.call(tree.querySelectorAll('.ft-file'), function (r) {
      var on = r.getAttribute('data-path') === path;
      r.classList.toggle('ft-cur', on);
      if (on) { r.setAttribute('aria-current', 'true'); cur = r; } else r.removeAttribute('aria-current');
    });
    s.setAttribute('data-file-now', path);
    if (cur && tree.getClientRects().length) {
      var tr = tree.getBoundingClientRect(), rr = cur.getBoundingClientRect();
      if (rr.top < tr.top + 4 || rr.bottom > tr.bottom - 4) tree.scrollTop += (rr.top - tr.top) - (tree.clientHeight - rr.height) / 2;
    }
  }

  function cueList(i) { return CUES[String(i + 1)] || null; }
  function cueMap(i) { return MAP[String(i + 1)] || {}; }
  function playing(a) { return !!a && !a.paused && !a.ended; }
  function update(i, force) {
    var list = cueList(i), a = audios[i];
    if (!list || !a) return;
    var k = DeckAudioClock.indexAt(list, a.currentTime || 0);
    if (force || k !== shownK[i]) { shownK[i] = k; render(i, k); }
    syncFades(i);
  }
  function refreshAll() { slides.forEach(function (s, i) { update(i, true); }); }

  function targetLines(t) {
    var out = [];
    (t.spot || []).forEach(function (r) { for (var n = r[0]; n <= r[1]; n++) out.push(n); });
    return out;
  }
  function anchorEl(s, id) { return id ? s.querySelector('[data-a="' + id + '"]') : null; }
  function anchorLine(s, id) {
    var e = anchorEl(s, id), r = e && e.closest('.ln');
    return r ? parseInt(r.getAttribute('data-line'), 10) : null;
  }

  /* ---------- one cue: classes, side items, breadcrumb, scroll, overlay ---------- */
  function render(i, k) {
    var s = slides[i], list = cueList(i), m = cueMap(i);
    var id = k >= 0 ? list[k].id : '';
    s.setAttribute('data-cue-now', id);
    var pos = {};
    list.forEach(function (c, j) { pos[c.id] = j; });
    [].forEach.call(s.querySelectorAll('[data-cue]'), function (el) {
      var act = false, vis = false;
      el.getAttribute('data-cue').split(' ').forEach(function (c) {
        if (pos[c] === k) act = true;
        if (pos[c] < k) vis = true;
      });
      el.classList.toggle('cue-on', act);
      el.classList.toggle('cue-vis', vis && !act);
    });
    [].forEach.call(s.querySelectorAll('[data-from]'), function (el) {
      el.classList.toggle('cue-from', k >= 0 && pos[el.getAttribute('data-from')] <= k);
    });
    var shown = [];
    [].forEach.call(s.querySelectorAll('[data-at]'), function (el) {
      var wasHidden = el.hidden;
      el.hidden = !(k >= 0 && el.getAttribute('data-at').split(' ').indexOf(id) >= 0);
      if (wasHidden && !el.hidden) shown.push(el);
      var af = el.getAttribute('data-after-from');
      if (af) el.classList.toggle('after-on', k >= 0 && pos[af] <= k);
    });
    var rows = {};
    [].forEach.call(s.querySelectorAll('.codebody .ln[data-line]'), function (r) {
      rows[r.getAttribute('data-line')] = r;
      r.classList.remove('spot', 'focus', 'vis');
    });
    var t = k >= 0 ? (m[id] || {}) : {};
    var spot = targetLines(t), focus = [];
    ['frame', 'arrow'].forEach(function (kk) { var n = anchorLine(s, t[kk]); if (n) focus.push(n); });
    for (var j = 0; j < k; j++) {
      var tj = m[list[j].id] || {};
      targetLines(tj).concat([anchorLine(s, tj.frame), anchorLine(s, tj.arrow)]).forEach(function (n) {
        if (n && rows[n]) rows[n].classList.add('vis');
      });
    }
    spot.forEach(function (n) { if (rows[n]) { rows[n].classList.add('spot'); rows[n].classList.remove('vis'); } });
    focus.forEach(function (n) { if (rows[n]) { rows[n].classList.add('focus'); rows[n].classList.remove('vis'); } });
    var targets = spot.concat(focus).map(function (n) { return rows[n]; }).filter(Boolean);
    var crumb = s.querySelector('.crumbtxt');
    if (crumb) {
      var fn = targets.length ? targets[0].closest('.fn') : s.querySelector('.codebody .fn');
      if (fn) crumb.textContent = fn.getAttribute('data-crumb');
    }
    fitCode(i);  /* the breadcrumb may wrap to another line: re-measure before scrolling to the cue */
    /* the side column scrolls inside the code column's height, now final: bring each newly shown card into view */
    shown.forEach(function (el) { if (el.scrollIntoView) el.scrollIntoView({ block: 'nearest' }); });
    markFile(s, targets);
    var cc = s.querySelector('.cuecount');
    /* two short lines, so the narrow rail never breaks a phrase */
    if (cc) cc.textContent = k < 0 ? 'start\n' + list.length + ' cues' : 'cue ' + (k + 1) + '\nof ' + list.length;
    scrollToCue(s, targets, focus.map(function (n) { return rows[n]; }).filter(Boolean), !!t.arrow, k < 0);
    resetFades(i, k);
    draw(i);
  }

  /* vertical only: stop on a whole row, with the whole target range (and its arrow lane) in view */
  function scrollToCue(s, rowEls, focusEls, lane, home) {
    var panel = s.querySelector('.codepanel');
    if (!panel || !s.getClientRects().length) return;
    panel.scrollLeft = 0;
    if (home) { panel.scrollTop = 0; return; }
    if (!rowEls.length) return;
    var body = panel.querySelector('.codebody'), br = body.getBoundingClientRect();
    var all = rowSpan(rowEls, br, lane);
    var H = panel.clientHeight, max = panel.scrollHeight - H;
    if (max <= 1) { panel.scrollTop = 0; return; }
    var want = all.top - Math.max(24, (H - (all.bot - all.top)) / 2), cands = [0];
    [].forEach.call(body.querySelectorAll('.ln, .lane'), function (l) { cands.push(l.getBoundingClientRect().top - br.top); });
    cands.push(max);  /* the very end: a wrapped last row rarely starts on a whole-row stop */
    var best = nearestFit(cands, max, all, H, want);
    if (best === null && focusEls.length) {
      /* a lit range taller than the panel: keep the framed or arrowed line in view, centred, but never past the range's end */
      var f = rowSpan(focusEls, br, lane);
      var centred = Math.min(f.top - Math.max(24, (H - (f.bot - f.top)) / 2), all.bot + 24 - H);
      best = nearestFit(cands, max, f, H, Math.max(want, centred));
    }
    if (best === null) best = cands.reduce(function (f, c) { return c <= max + 0.5 && c <= all.top + 0.5 ? Math.max(f, c) : f; }, 0);
    panel.scrollTop = best;
  }
  function rowSpan(els, br, lane) {
    var top = 1e9, bot = -1e9;
    els.forEach(function (r) {
      var q = r.getBoundingClientRect();
      top = Math.min(top, q.top - br.top); bot = Math.max(bot, q.bottom - br.top);
    });
    return { top: lane ? top - LANE : top, bot: bot };
  }
  /* the row top nearest `want` that shows the whole span, or null when no row top does */
  function nearestFit(cands, max, span, H, want) {
    var best = null;
    cands.forEach(function (c) {
      if (c > max + 0.5 || c > span.top + 0.5 || c + H < span.bot - 0.5) return;
      if (best === null || Math.abs(c - want) < Math.abs(best - want)) best = c;
    });
    return best;
  }

  /* ---------- overlay: measured after layout, drawn in SVG user space ---------- */
  function add(g, tag, attrs) {
    var e = document.createElementNS(NS, tag);
    for (var key in attrs) e.setAttribute(key, attrs[key]);
    g.appendChild(e);
    return e;
  }
  function r1(v) { return Math.round(v * 10) / 10; }
  /* one rectangle per visual line of an anchor: Chrome reports a culled inline as its children's boxes */
  function lineRects(el) {
    var out = [];
    [].forEach.call(el.getClientRects(), function (q) {
      if (q.width < 1) return;
      var hit = null;
      for (var j = 0; j < out.length; j++) if (q.top < out[j].bottom - 4 && q.bottom > out[j].top + 4) { hit = out[j]; break; }
      if (hit) { hit.left = Math.min(hit.left, q.left); hit.right = Math.max(hit.right, q.right); hit.top = Math.min(hit.top, q.top); hit.bottom = Math.max(hit.bottom, q.bottom); }
      else out.push({ left: q.left, right: q.right, top: q.top, bottom: q.bottom });
    });
    out.forEach(function (r) { r.width = r.right - r.left; });
    return out;
  }
  function draw(i) {
    var s = slides[i];
    var svg = s.querySelector('svg.ov');
    if (!svg || !s.getClientRects().length) return;
    var g = svg.querySelector('g.mk');
    while (g.firstChild) g.removeChild(g.firstChild);
    var k = shownK[i], list = cueList(i);
    var info = { cue: k >= 0 ? list[k].id : '', frames: [], arrow: null, suppressed: null, rects: 0, outside: 0 };
    var ctm = svg.getScreenCTM();
    if (k >= 0 && ctm) {
      var t = cueMap(i)[list[k].id] || {};
      var inv = ctm.inverse(), box = svg.getBoundingClientRect();
      var P = function (x, y) { var p = svg.createSVGPoint(); p.x = x; p.y = y; return p.matrixTransform(inv); };
      var frames = t.frame ? [t.frame] : [];
      if (t.arrow) {
        var ae = anchorEl(s, t.arrow), ar = ae ? lineRects(ae) : [], row = ae && ae.closest('.ln');
        var q = null;
        for (var n = 0; n < ar.length; n++) if (ar[n].width >= 1) { q = ar[n]; break; }
        if (q && row) {
          if (q.top - row.getBoundingClientRect().top > 8) {
            /* the token is on a wrapped row: no clear lane above it, so keep only its frame */
            info.suppressed = t.arrow;
            if (frames.indexOf(t.arrow) < 0) frames.push(t.arrow);
          } else {
            var tipX = q.left + Math.min(14, q.width / 2), tipY = q.top - 4;
            var dx = (tipX + 44 > box.right) ? -30 : 30;
            var tip = P(tipX, tipY), tail = P(tipX + dx, tipY - 20);
            var vx = tip.x - tail.x, vy = tip.y - tail.y, len = Math.sqrt(vx * vx + vy * vy);
            vx /= len; vy /= len;
            var bx = tip.x - vx * 9, by = tip.y - vy * 9;
            add(g, 'path', { 'class': 'ar', d: 'M' + r1(tail.x) + ' ' + r1(tail.y) + ' L' + r1(bx) + ' ' + r1(by), fill: 'none', 'data-a': t.arrow, 'data-k': 'arrow' });
            add(g, 'path', { 'class': 'ah', d: 'M' + r1(tip.x) + ' ' + r1(tip.y) + ' L' + r1(bx - vy * 3.5) + ' ' + r1(by + vx * 3.5) + ' L' + r1(bx + vy * 3.5) + ' ' + r1(by - vx * 3.5) + ' Z', fill: 'currentColor', 'data-a': t.arrow, 'data-k': 'head' });
            info.arrow = t.arrow;
            info.tip = [Math.round(tipX - q.left), Math.round(q.top - tipY)];
            if (tipY - 20 < box.top || tipY > box.bottom) info.outside++;
          }
        }
      }
      frames.forEach(function (fid) {
        var fe = anchorEl(s, fid);
        if (!fe) return;
        lineRects(fe).forEach(function (rc) {
          if (rc.width < 1) return;
          var a = P(rc.left - 3, rc.top - 3), b = P(rc.right + 3, rc.bottom + 3);
          add(g, 'rect', { 'class': 'fr', x: r1(a.x), y: r1(a.y), width: r1(b.x - a.x), height: r1(b.y - a.y), rx: 3, fill: 'none', 'data-a': fid, 'data-k': 'frame' });
          info.rects++;
          if (rc.top < box.top || rc.bottom > box.bottom) info.outside++;
        });
        info.frames.push(fid);
      });
    }
    svg.setAttribute('data-drawn', JSON.stringify(info));
  }
  var pending = false;
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(function () {
      pending = false;
      if (allMode) slides.forEach(function (s, i) { draw(i); }); else draw(idx);
    });
  }
  var ro = window.ResizeObserver ? new ResizeObserver(schedule) : null;
  [].forEach.call(document.querySelectorAll('.codepanel'), function (p) {
    p.addEventListener('scroll', schedule, { passive: true });  /* follow the user's scroll; never recenter */
    if (ro) { ro.observe(p); ro.observe(p.querySelector('.codebody')); }
  });
  window.addEventListener('resize', function () { if (!allMode) { fitCode(idx); update(idx, true); } schedule(); });
  /* the heading and lead text above the code can wrap to more lines (late fonts, a narrower page): refit */
  var aboveRo = window.ResizeObserver ? new ResizeObserver(function () { if (!allMode) { fitCode(idx); update(idx, true); } }) : null;
  if (aboveRo) {
    slides.forEach(function (s) {
      var cols = s.querySelector('.codecols');
      if (!cols) return;
      [].forEach.call(s.children, function (el) {
        if (!el.contains(cols) && (el.compareDocumentPosition(cols) & Node.DOCUMENT_POSITION_FOLLOWING)) aboveRo.observe(el);
      });
    });
  }
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(schedule);

  /* ---------- decorative fades: paused Web Animations driven by media time ---------- */
  function fadeTargets(s) {
    var out = [s.querySelector('svg.ov g.mk')];
    [].forEach.call(s.querySelectorAll('[data-at]'), function (e) { if (!e.hidden) out.push(e); });
    return out.filter(Boolean);
  }
  function resetFades(i, k) {
    var f = fadesBy[i];
    if (f) f.anims.forEach(function (an) { an.cancel(); });
    fadesBy[i] = null;
    var list = cueList(i), a = audios[i];
    if (reduce || k < 0 || !a || !Element.prototype.animate) return;
    var start = list[k].t * 1000, last = k + 1 >= list.length;
    var end = last ? (isFinite(a.duration) ? a.duration * 1000 : start + 3600000) : list[k + 1].t * 1000;
    var D = Math.max(end - start, FIN + FOUT + 1);
    var kf = last ? [{ opacity: LOW, easing: EASE }, { opacity: 1, offset: FIN / D }, { opacity: 1 }]
                  : [{ opacity: LOW, easing: EASE }, { opacity: 1, offset: FIN / D }, { opacity: 1, offset: (D - FOUT) / D, easing: EASE }, { opacity: LOW }];
    var anims = fadeTargets(slides[i]).map(function (el) { var an = el.animate(kf, { duration: D, fill: 'both' }); an.pause(); return an; });
    fadesBy[i] = { anims: anims, start: start, D: D, settle: !playing(a) };
    syncFades(i);
  }
  function syncFades(i) {
    var f = fadesBy[i], a = audios[i], local;
    if (!f) return;
    if (playing(a)) { local = a.currentTime * 1000 - f.start; f.settle = false; }
    else if (f.settle) local = FIN + 1;  /* reached while paused (seek, step): the settled state */
    else return;                          /* paused mid-fade: freeze the exact appearance */
    local = Math.max(0, Math.min(f.D, local));
    f.anims.forEach(function (an) { an.currentTime = local; });
  }

  /* ---------- narration ---------- */
  var narrOn = true, loaded = false, looping = false;
  try { narrOn = localStorage.getItem('deck-narration') !== 'off'; } catch (ignored) { /* storage may be off */ }
  function syncNarrBtn() { narrBtn.setAttribute('aria-pressed', String(narrOn)); }
  function syncPP() {
    slides.forEach(function (s, i) {
      var b = s.querySelector('.pp'), p = playing(audios[i]);
      if (!b) return;
      b.setAttribute('aria-pressed', String(p));
      b.setAttribute('aria-label', p ? 'Pause narration' : 'Play narration');
    });
  }
  function playFrom(n, t) {
    var a = audios[n];
    if (!a) return;
    audios.forEach(function (o, i) {
      if (!o || i === n) return;
      o.pause();
      try { o.currentTime = 0; } catch (ignored) { /* not seekable yet */ }
      update(i, false);
    });
    if (t !== null) { try { a.currentTime = t; } catch (ignored) { /* not seekable yet */ } }
    var p = a.play();
    if (p && p.catch) p.catch(function () { /* blocked until the reader clicks; the buttons stay available */ update(n, true); syncPP(); });
  }
  function tick() {
    var any = false;
    audios.forEach(function (a, i) { if (playing(a)) { any = true; update(i, false); } });
    if (any) requestAnimationFrame(tick); else looping = false;
  }
  audios.forEach(function (a, i) {
    if (!a) return;
    ['play', 'pause', 'ended'].forEach(function (ev) { a.addEventListener(ev, syncPP); });
    a.addEventListener('play', function () {
      update(i, false);
      if (!looping) { looping = true; requestAnimationFrame(tick); }
    });
    ['timeupdate', 'seeked', 'pause', 'ended', 'loadedmetadata'].forEach(function (ev) {
      a.addEventListener(ev, function () { update(i, false); });
    });
  });
  function step(i, d) {
    var list = cueList(i), a = audios[i];
    if (!list || !a) return;
    a.pause();
    var k = Math.max(-1, Math.min(list.length - 1, shownK[i] + d));
    var time = 0;
    if (k >= 0) {
      /* Encoded-media seeks can round just below a word boundary. Land inside
         this cue, never across the next one; update still reads the audio clock. */
      var gap = k + 1 < list.length ? list[k + 1].t - list[k].t : 0.002;
      time = list[k].t + Math.min(0.001, gap / 2);
    }
    try { a.currentTime = time; } catch (ignored) { /* not seekable yet */ }
    update(i, true);
  }
  narrBtn.addEventListener('click', function () {
    narrOn = !narrOn;
    try { localStorage.setItem('deck-narration', narrOn ? 'on' : 'off'); } catch (ignored) { /* storage may be off */ }
    var a = audios[idx];
    if (!narrOn) { if (a) a.pause(); }  /* pause and keep the position */
    else if (a && !allMode) playFrom(idx, a.ended ? 0 : null);
    syncNarrBtn();
  });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.pp, .replay, .cueprev, .cuenext, .golink');
    if (!b) return;
    if (b.classList.contains('golink')) { show(parseInt(b.getAttribute('data-goto'), 10) - 1); return; }
    var i = slides.indexOf(b.closest('.slide')), a = audios[i];
    if (!a) return;
    if (b.classList.contains('pp')) {
      if (playing(a)) a.pause(); else playFrom(i, a.ended ? 0 : null);
    } else if (b.classList.contains('replay')) {
      DeckAudioClock.freezeSVG(slides[i]);
      playFrom(i, 0);
      update(i, true);
    } else {
      step(i, b.classList.contains('cuenext') ? 1 : -1);
    }
  });
  syncNarrBtn();
  /* title slide: Start with narration (high-level deck) */
  var startBtn = document.getElementById('startnar');
  var startNote = [].slice.call(document.querySelectorAll('.slide .note'));
  function hideStart() { if (startBtn) startBtn.hidden = true; startNote.forEach(function (x) { x.hidden = true; }); }
  audios.forEach(function (a) { if (a) a.addEventListener('play', hideStart); });
  if (startBtn) startBtn.addEventListener('click', function () {
    narrOn = true;
    try { localStorage.setItem('deck-narration', 'on'); } catch (ignored) { /* storage may be off */ }
    syncNarrBtn();
    playFrom(idx, 0);
    hideStart();
  });

  /* ---------- key clicks: a soft keycap tick and thock, synthesized; nothing sounds before the reader presses a key ---------- */
  var clickCtx = null, clickNoise = null;
  function keyClick() {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!clickCtx) {
      clickCtx = new AC();
      clickNoise = clickCtx.createBuffer(1, Math.round(clickCtx.sampleRate * 0.03), clickCtx.sampleRate);
      var d = clickNoise.getChannelData(0);
      for (var j = 0; j < d.length; j++) d[j] = (Math.random() * 2 - 1) * Math.pow(1 - j / d.length, 3);
    }
    if (clickCtx.state === 'suspended') clickCtx.resume().catch(function () { /* the next press tries again */ });
    var t = clickCtx.currentTime;
    /* the tick: a 30 ms burst of noise through a band around 3 kHz */
    var tick = clickCtx.createBufferSource(), band = clickCtx.createBiquadFilter(), tickGain = clickCtx.createGain();
    tick.buffer = clickNoise;
    band.type = 'bandpass'; band.frequency.value = 3000; band.Q.value = 1.1;
    tickGain.gain.setValueAtTime(0.0001, t);
    tickGain.gain.exponentialRampToValueAtTime(0.16, t + 0.002);
    tickGain.gain.exponentialRampToValueAtTime(0.0001, t + 0.03);
    tick.connect(band); band.connect(tickGain); tickGain.connect(clickCtx.destination);
    tick.start(t); tick.stop(t + 0.035);
    /* the thock: a low sine that drops in pitch as it fades */
    var thock = clickCtx.createOscillator(), thockGain = clickCtx.createGain();
    thock.type = 'sine';
    thock.frequency.setValueAtTime(190, t);
    thock.frequency.exponentialRampToValueAtTime(120, t + 0.045);
    thockGain.gain.setValueAtTime(0.0001, t);
    thockGain.gain.exponentialRampToValueAtTime(0.07, t + 0.003);
    thockGain.gain.exponentialRampToValueAtTime(0.0001, t + 0.05);
    thock.connect(thockGain); thockGain.connect(clickCtx.destination);
    thock.start(t); thock.stop(t + 0.06);
  }
  function pressedKey(e) {
    var k = e.target && e.target.closest && e.target.closest('.key');
    return k && !k.disabled ? k : null;
  }
  /* the sound lands with the key's 2px press: on pointer down, or on a click that came from Enter or Space */
  document.addEventListener('pointerdown', function (e) { if (e.button === 0 && pressedKey(e)) keyClick(); });
  document.addEventListener('click', function (e) { if (e.detail === 0 && pressedKey(e)) keyClick(); });

  /* ---------- slide list: every slide under its chapter's name ---------- */
  var CHAPTERS = [];
  try { CHAPTERS = JSON.parse(document.getElementById('chapters').textContent); } catch (ignored) { /* unnamed chapters */ }
  var listItems = [], lastCh = null, group = null;
  slides.forEach(function (s, i) {
    var ch = s.getAttribute('data-chapter') || '';
    if (!group || ch !== lastCh) {
      lastCh = ch;
      group = document.createElement('section');
      group.className = 'sl-group';
      var name = document.createElement('p');
      name.className = 'sl-ch';
      name.textContent = CHAPTERS[parseInt(ch, 10) - 1] || (ch ? 'Chapter ' + ch : 'Slides');
      group.appendChild(name);
      group.appendChild(document.createElement('ol'));
      slideList.querySelector('.sl-body').appendChild(group);
    }
    var head = s.querySelector('h1, h2'), item = document.createElement('li'), b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('data-goto', String(i + 1));
    b.innerHTML = '<span class="sl-n"></span><span class="sl-t"></span>';
    b.firstChild.textContent = String(i + 1);
    b.lastChild.textContent = head ? head.textContent.replace(/\s+/g, ' ').trim() : 'Slide ' + (i + 1);
    b.addEventListener('click', function () { if (allMode) slides[i].scrollIntoView(); else show(i); });
    item.appendChild(b);
    group.lastChild.appendChild(item);
    listItems.push(b);
  });
  function markList(n) {
    listItems.forEach(function (b, i) { if (i === n) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); });
    var body = slideList.querySelector('.sl-body'), b = listItems[n];
    if (slideList.hidden || !b) return;
    var top = b.offsetTop - body.offsetTop;  /* scroll the list only, never the page */
    if (top < body.scrollTop || top + b.offsetHeight > body.scrollTop + body.clientHeight) body.scrollTop = top - body.clientHeight / 2;
  }
  function setList(open, remember) {
    slideList.hidden = !open;
    document.body.classList.toggle('list-open', open);
    slideListBtn.setAttribute('aria-pressed', String(open));
    if (remember) { try { localStorage.setItem('deck-slidelist', open ? 'open' : 'closed'); } catch (ignored) { /* storage may be off */ } }
    markList(idx);
    if (!allMode) { fitCode(idx); update(idx, true); }  /* the page got narrower or wider */
    schedule();
  }
  var listPref = null;
  try { listPref = localStorage.getItem('deck-slidelist'); } catch (ignored) { /* storage may be off */ }
  slideListBtn.addEventListener('click', function () { setList(slideList.hidden, true); });
  slideList.querySelector('.sl-close').addEventListener('click', function () { setList(false, true); slideListBtn.focus(); });

  /* ---------- navigation ---------- */
  var RAIL_KEYS = ['pp', 'replay', 'cueprev', 'cuenext'];
  /* the class of the shown slide's rail key that has focus, or null */
  function heldRailKey() {
    var a = document.activeElement;
    if (allMode || !a || !a.closest || !a.closest('.slide.on .btnrow')) return null;
    return RAIL_KEYS.filter(function (c) { return a.classList.contains(c); })[0] || 'pp';
  }
  function show(n, fromHash, silent) {
    n = Math.max(0, Math.min(total - 1, n));
    var held = n !== idx ? heldRailKey() : null;
    idx = n;
    audios.forEach(function (a, i) {
      if (a && i !== n) { a.pause(); try { a.currentTime = 0; } catch (ignored) { /* not seekable yet */ } }
    });
    slides.forEach(function (s, i) { s.classList.toggle('on', i === n); if (i !== n) s.classList.remove('play'); });
    if (held) {  /* the new slide's key sits in the same rail spot: keep the keyboard there */
      var row = slides[n].querySelector('.btnrow'), key = row && (row.querySelector('.' + held) || row.querySelector('.pp'));
      if (key) key.focus({ preventScroll: true });
    }
    fitCode(n);
    markList(n);
    curEl.textContent = String(n + 1);
    barFill.style.width = ((n + 1) / total * 100) + '%';
    bar.setAttribute('aria-valuenow', String(n + 1));
    prevBtn.disabled = n === 0;
    nextBtn.disabled = n === total - 1;
    refreshAll();
    if (!allMode) {
      if (history.replaceState) history.replaceState(null, '', '#slide-' + (n + 1));
      if (!fromHash) window.scrollTo(0, 0);
      DeckAudioClock.freezeSVG(slides[n]);
      if (loaded && !silent && narrOn) playFrom(n, 0);
    }
  }
  function next() { if (!allMode) show(idx + 1); }
  function prev() { if (!allMode) show(idx - 1); }
  prevBtn.addEventListener('click', prev);
  nextBtn.addEventListener('click', next);
  allBtn.addEventListener('click', function () {
    allMode = !allMode;
    document.body.classList.toggle('all', allMode);
    allBtn.setAttribute('aria-pressed', String(allMode));
    if (allMode) { audios.forEach(function (a) { if (a) a.pause(); }); slides.forEach(function (s, i) { s.classList.remove('play'); fitCode(i); }); }
    else show(idx, false, true);
    refreshAll();
  });
  document.addEventListener('keydown', function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey || allMode) return;
    var tag = e.target && e.target.tagName;
    if (e.key === ' ' || e.key === 'Spacebar') {
      if (tag === 'BUTTON' || tag === 'SUMMARY' || tag === 'INPUT') return;
      e.preventDefault(); next();
    } else if (e.key === 'ArrowRight') {
      next();
    } else if (e.key === 'ArrowLeft') {
      prev();
    }
  });
  window.addEventListener('hashchange', function () {
    var m = /^slide-(\d+)$/.exec((location.hash || '').replace('#', ''));
    if (m && !allMode) show(parseInt(m[1], 10) - 1, true);
  });
  var start = /^slide-(\d+)$/.exec((location.hash || '').replace('#', ''));
  idx = start ? Math.max(0, Math.min(total - 1, parseInt(start[1], 10) - 1)) : 0;
  setList(listPref ? listPref === 'open' : window.innerWidth >= 1600, false);
  show(idx, true);
  loaded = true;
})();
