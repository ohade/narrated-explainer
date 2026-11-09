#!/usr/bin/env python3
"""Build a narrated explainer with a timeline motion layer, as one self-contained HTML file.

It extends the shared narration, captions, chapters and page shell. Every animated
element is a pure function of playback time, so playing, seeking, the reduced-motion version
and a frame capture all show the same thing at the same second.

The scenes file defines TITLE, SUBTITLE, META, ABOUT, SAY, KEEP_CAPS and SCENES. Each scene is a
dict with: id, title, color, sentences (as in build_video.py, without parts), and
  canvas  (w, h) of the drawing; the camera looks at part of it (default 1280 x 720)
  svg     callable -> SVG for the canvas
  hud     callable -> SVG drawn over the camera in a fixed 1280 x 720 frame (title, callouts)
  motion  callable(cue) -> (tracks, camera, rest)
            tracks: list of dict(el=id, p=prop, k=[(time, value, ease), ...], fmt=(dec, pre, suf))
            camera: list of (time, (x, y, w, h), ease); rest: (x, y, w, h) for the at-rest frame
Props: tx ty (user units), s sx sy (scale), rot (degrees), o (opacity), draw (0-1 of a path with
pathLength=1), count (number; fmt formats it), type (0-1 of the text shown), fill, stroke.
Tracks on the same element and property are merged, so a later motion continues an earlier one.
Eases name the segment that ends at that key: o strong ease-out, io strong ease-in-out,
l linear, b back-out (a stamp), g gravity (a fall), h hold.
cue: cue.s(i, off) start of sentence i of the scene, cue.e(i, off) its end, cue.at(i, frac),
     cue.w(i, "word", n=1, off=0) start of the n-th heard word matching "word" (whisper word
     timing per sentence, cached), cue.we(...) its end.

Usage:
  build_motion.py SCENES.py OUT.html [--voice af_heart] [--kokoro URL] [--whisper URL]
                  [--check-whisper]
OUT.html#frame=N shows scene N at rest; OUT.html#t=SECONDS shows the picture at that second;
window.__render(t) renders any second (used by capture.mjs).
"""
import argparse
import base64
import json
import re
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path

from . import narrated_core as nc

WORDS_CACHE = Path.home() / ".cache" / "narrated-explainer-motion"


# ---------------------------------------------------------------------------
# Helpers injected into the scenes file

def MG(eid, *children, origin=None, cls=""):
    """An animated group. origin sets transform-origin within the group's own box."""
    style = f' style="transform-origin: {origin}"' if origin else ""
    c = f' class="m {cls}"'.rstrip() if cls else ' class="m"'
    return f'<g id="{eid}"{c}{style}>' + "".join(children) + "</g>"


def guide(pid, d):
    """An invisible path that a track can follow."""
    return f'<path id="{pid}" d="{d}" fill="none" stroke="none"/>'


def stroke_path(pid, d, color, sw=5, dash=None, cap="round"):
    """A visible path that can be drawn with a 'draw' track (pathLength=1)."""
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<path id="{pid}" d="{d}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'stroke-linecap="{cap}" stroke-linejoin="round" pathLength="1"{extra}/>')


MOTION_HELPERS = dict(nc.HELPERS, MG=MG, guide=guide, stroke_path=stroke_path)


# ---------------------------------------------------------------------------
# Word timing

def _norm(w):
    w = w.lower().replace("’", "'")
    w = re.sub(r"[$,]", "", w)
    return re.sub(r"^[^a-z0-9]+|[^a-z0-9%]+$", "", w)


def words_for(spoken, voice, base, speed, whisper):
    from ..engines.captioned import synthesize
    return synthesize(spoken, voice, base, speed).words


class Cue:
    def __init__(self, scene_id, first, timeline, sentences, words, spoken, say=None, keep_caps=()):
        self.sid, self.first, self.tl = scene_id, first, timeline
        self.sentences, self.words, self.spoken = sentences, words, spoken
        self.report = []
        self.say, self.keep_caps = say or {}, set(keep_caps)
        self.beats = []

    def s(self, i, off=0.0):
        return round(self.tl[self.first + i][0] + off, 3)

    def e(self, i, off=0.0):
        return round(self.tl[self.first + i][1] + off, 3)

    def at(self, i, frac, off=0.0):
        a, b = self.tl[self.first + i]
        return round(a + (b - a) * frac + off, 3)

    def _find(self, i, word, n):
        """The n-th run of consecutive heard tokens that spells the word. Whisper splits
        numbers and some words into pieces ("$", "1", ",", "99", "1", ".", "29"), so runs of up
        to eight tokens are joined before comparing; an exact spelling wins over a prefix."""
        target, toks = _norm(word), self.words[self.first + i]
        target = re.sub(r"[^a-z0-9%]", "", target)
        spoken_target = nc.speakable(word, self.say, self.keep_caps)
        candidates = [target, re.sub(r"[^a-z0-9%]", "", spoken_target.lower())]
        for exact in (True, False):
            hits, j = [], 0
            while j < len(toks):
                found = None
                for k in range(j, min(len(toks), j + 24)):
                    joined = _norm("".join(x[0] for x in toks[j:k + 1]))
                    joined = re.sub(r"[^a-z0-9%]", "", joined)
                    if joined in candidates or (not exact and any(len(c) > 1 and joined.startswith(c) for c in candidates)):
                        found = (joined, toks[j][1], toks[k][2], k)
                        break
                    if len(joined) > max(map(len, candidates)) + 3:
                        break
                if found:
                    hits.append(found[:3])
                    j = found[3] + 1
                else:
                    j += 1
            if len(hits) >= n:
                return hits[n - 1]
        return None

    def w(self, i, word, n=1, off=0.0, end=False):
        hit = self._find(i, word, n)
        a, b = self.tl[self.first + i]
        if hit:
            t = a + (hit[2] if end else hit[1])
            self.report.append(f"{self.sid} s{i} {word!r}#{n}: heard {hit[0]!r} at {t:.2f}s")
            self.beats.append({"scene": self.sid, "sentence": i, "time": round(t + off, 3), "word": word})
        else:
            sp = self.spoken[self.first + i].lower()
            pos = sp.find(word.lower())
            frac = (pos / max(1, len(sp))) if pos >= 0 else 0.5
            t = a + (b - a) * frac
            self.report.append(f"{self.sid} s{i} {word!r}#{n}: NOT HEARD, estimated {t:.2f}s")
        return round(t + off, 3)

    def we(self, i, word, n=1, off=0.0):
        return self.w(i, word, n, off, end=True)


# ---------------------------------------------------------------------------
# Page

MOTION_CSS = r"""
.stage { position: relative; aspect-ratio: 16 / 9; }
.stage .scene { position: absolute; inset: 0; visibility: hidden; opacity: 0; }
.stage .scene.vis { visibility: visible; }
.stage .scene > svg { position: absolute; inset: 0; width: 100%; height: 100%; display: block; }
.stage .scene .hud { pointer-events: none; }
.stage .scene .hud [data-tip] { pointer-events: auto; }
.stage .m { transform-box: fill-box; }
"""


def build_page(ns, svgs, huds, timeline, duration, mp3_b64, motion):
    scenes = ns["SCENES"]
    sent_meta, chapters_html, idx = [], [], 0
    for si, sc in enumerate(scenes):
        first = idx
        spans = []
        for sent in sc["sentences"]:
            spans.append(f'<span class="s" data-i="{idx}" tabindex="0" role="button">{nc.inline(sent[0])}</span>')
            sent_meta.append({"scene": si, "html": nc.inline(sent[0])})
            idx += 1
        color = sc.get("color", "sky")
        chapters_html.append(
            f'<li class="chap" data-scene="{si}" style="--c: var(--sb-{color}); --cs: var(--sb-{color}-soft)">'
            f'<button type="button" class="jump" data-scene="{si}"><span class="n">{si + 1}</span>'
            f'<span class="t">{nc.esc(sc["title"])}</span><span class="d">{nc.fmt(timeline[first][0])}</span></button>'
            f'<p class="script">{" ".join(spans)}</p></li>')
    scene_meta, i = [], 0
    for si, sc in enumerate(scenes):
        n = len(sc["sentences"])
        scene_meta.append({"first": i, "last": i + n - 1, "title": sc["title"], "color": sc.get("color", "sky")})
        i += n
    tl = {"duration": round(duration, 3), "t": timeline, "sentences": sent_meta, "scenes": scene_meta,
          "motion": motion}
    stage = []
    for si, sc in enumerate(scenes):
        cw, ch = sc.get("canvas", (1280, 720))
        stage.append(
            f'<div class="scene" data-scene="{si}" style="--c: var(--sb-{sc.get("color", "sky")})">'
            f'<svg class="cam" viewBox="0 0 {cw} {ch}" preserveAspectRatio="xMidYMid meet" role="img" '
            f'aria-label="{nc.esc(sc["title"])}">{svgs[si]}</svg>'
            f'<svg class="hud" viewBox="0 0 1280 720" aria-hidden="true">{huds[si]}</svg></div>')
    page = nc.PAGE.format(
        title=nc.esc(ns["TITLE"]), subtitle=nc.inline(ns["SUBTITLE"]), meta=nc.inline(ns["META"]),
        css=nc.build_css() + MOTION_CSS, stage="\n".join(stage), chapters="\n".join(chapters_html),
        about="".join(f"<p>{nc.inline(p)}</p>" for p in ns.get("ABOUT", [])),
        dur=nc.fmt(duration), n=len(scenes), first_cap=sent_meta[0]["html"],
        audio=mp3_b64, tl=json.dumps(tl, ensure_ascii=False).replace("</", "<\\/"), js=PLAYER_JS)
    return page.replace("Click a picture or a sentence to hear that part.",
                        "Click a sentence to hear that part.")


PLAYER_JS = r"""
(function () {
  var TL = JSON.parse(document.getElementById('tl').textContent);
  var MO = TL.motion;
  var A = document.getElementById('audio');
  var P = document.getElementById('player');
  var scenes = Array.prototype.slice.call(document.querySelectorAll('.stage .scene'));
  var cams = scenes.map(function (s) { return s.querySelector('svg.cam'); });
  var chaps = Array.prototype.slice.call(document.querySelectorAll('.chap'));
  var spans = Array.prototype.slice.call(document.querySelectorAll('.s'));
  var cap = document.getElementById('cap'), badge = document.getElementById('badge');
  var fill = document.getElementById('fill'), knob = document.getElementById('knob');
  var track = document.getElementById('track'), timeEl = document.getElementById('time');
  var nowTitle = document.getElementById('nowtitle'), playBtn = document.getElementById('play');
  var tip = document.getElementById('tip'), screen = document.getElementById('screen');
  var curS = -1, speeds = [1, 1.25, 1.5, 0.75], sp = 0, D = TL.duration;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var XF = 0.6;  /* crossfade between scenes, seconds */

  function bez(p1x, p1y, p2x, p2y) {
    var cx = 3 * p1x, bx = 3 * (p2x - p1x) - cx, ax = 1 - cx - bx;
    var cy = 3 * p1y, by = 3 * (p2y - p1y) - cy, ay = 1 - cy - by;
    function sx(t) { return ((ax * t + bx) * t + cx) * t; }
    function sy(t) { return ((ay * t + by) * t + cy) * t; }
    function dx(t) { return (3 * ax * t + 2 * bx) * t + cx; }
    return function (x) {
      if (x <= 0) return 0; if (x >= 1) return 1;
      var t = x, i;
      for (i = 0; i < 8; i++) { var e = sx(t) - x, d = dx(t); if (Math.abs(e) < 1e-5 || Math.abs(d) < 1e-6) break; t -= e / d; }
      if (Math.abs(sx(t) - x) > 1e-4) { var lo = 0, hi = 1; t = x; for (i = 0; i < 40; i++) { if (sx(t) < x) lo = t; else hi = t; t = (lo + hi) / 2; } }
      return sy(t);
    };
  }
  var EASE = {
    o: bez(0.23, 1, 0.32, 1), io: bez(0.77, 0, 0.175, 1), l: function (x) { return x; },
    b: function (x) { var c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2); },
    g: function (x) { return x * x; }, h: function (x) { return x < 1 ? 0 : 1; }
  };
  var KEEP_IN_REDUCE = { o: 1, fill: 1, stroke: 1, count: 1, type: 1 };
  function hex(c) { c = c.replace('#', ''); if (c.length === 3) c = c.replace(/./g, '$&$&'); return [0, 2, 4].map(function (i) { return parseInt(c.substr(i, 2), 16); }); }
  function mix(a, b, k) { var x = hex(a), y = hex(b); return 'rgb(' + x.map(function (v, i) { return Math.round(v + (y[i] - v) * k); }).join(',') + ')'; }
  function keyval(k, t, prop) {
    if (t <= k[0][0]) return k[0][1];
    for (var i = 1; i < k.length; i++) {
      if (t < k[i][0]) {
        var a = k[i - 1], b = k[i], span = b[0] - a[0];
        var e = b[2] || 'o';
        if (reduce && !KEEP_IN_REDUCE[prop]) e = 'h';
        var x = span > 0 ? EASE[e]((t - a[0]) / span) : 1;
        if (typeof a[1] === 'string') return x >= 1 ? b[1] : mix(a[1], b[1], Math.max(0, Math.min(1, x)));
        if (Array.isArray(a[1])) return a[1].map(function (v, j) { return v + (b[1][j] - v) * x; });
        return a[1] + (b[1] - a[1]) * x;
      }
    }
    return k[k.length - 1][1];
  }

  /* Group tracks by element. */
  var EL = [];
  (function () {
    var by = {};
    MO.tracks.forEach(function (tr) {
      var el = document.getElementById(tr.el);
      if (!el) { console.warn('motion: no element', tr.el); return; }
      if (!by[tr.el]) {
        by[tr.el] = { el: el, tracks: [], full: el.textContent };
        if (el.getAttribute('data-full')) by[tr.el].full = el.getAttribute('data-full');
        EL.push(by[tr.el]);
      }
      by[tr.el].tracks.push(tr);
      /* Scale and rotate an element around its own box, never around the canvas origin. */
      if ({ tx: 1, ty: 1, s: 1, sx: 1, sy: 1, rot: 1 }[tr.p]) {
        el.style.transformBox = 'fill-box';
        if (!el.style.transformOrigin) el.style.transformOrigin = '50% 50%';
      }
    });
  })();
  function fmtCount(v, f) {
    var d = f ? f[0] : 0;
    return (f ? f[1] : '') + v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + (f ? f[2] : '');
  }
  function applyAll(t) {
    EL.forEach(function (it) {
      var st = { tx: 0, ty: 0, s: 1, sx: 1, sy: 1, rot: 0 }, moved = false;
      it.tracks.forEach(function (tr) {
        var v = keyval(tr.k, t, tr.p), el = it.el;
        switch (tr.p) {
          case 'o': el.style.opacity = Math.max(0, Math.min(1, v)); break;
          case 'draw': el.style.strokeDasharray = '1 1'; el.style.strokeDashoffset = String(1 - Math.max(0, Math.min(1, v))); break;
          case 'count': el.textContent = fmtCount(v, tr.fmt); break;
          case 'type': el.textContent = it.full.slice(0, Math.round(Math.max(0, Math.min(1, v)) * it.full.length)); break;
          case 'fill': el.setAttribute('fill', v); break;
          case 'stroke': el.setAttribute('stroke', v); break;
          default: st[tr.p] = v; moved = true;
        }
      });
      if (moved) {
        it.el.style.transform = 'translate(' + st.tx + 'px,' + st.ty + 'px) rotate(' + st.rot + 'deg) scale(' + (st.s * st.sx) + ',' + (st.s * st.sy) + ')';
      }
    });
  }
  function sceneStart(si) { return TL.t[TL.scenes[si].first][0]; }
  function sceneEnd(si) { return si + 1 < TL.scenes.length ? sceneStart(si + 1) : D; }
  function sceneAt(t) { var si = 0; for (var i = 0; i < TL.scenes.length; i++) if (sceneStart(i) - XF <= t) si = i; return si; }
  function sentenceAt(t) { var a = TL.t, i = 0; for (var k = 0; k < a.length; k++) { if (a[k][0] <= t + 0.02) i = k; else break; } return i; }
  function camAt(si, t, rest) {
    var m = MO.scenes[si];
    if (rest) return m.rest;
    if (!m.cam.length) return m.rest;
    return keyval(m.cam.map(function (c) { return [c[0], c[1], c[2]]; }), t, 'cam');
  }
  function paint(t, rest) {
    applyAll(t);
    var cur = sceneAt(t);
    scenes.forEach(function (s, si) {
      var a = sceneStart(si), b = sceneEnd(si), o = 0;
      if (rest) o = si === cur ? 1 : 0;
      else if (t >= a - XF && t < b) o = si === 0 ? 1 : Math.min(1, (t - (a - XF)) / XF);
      if (!rest && si < scenes.length - 1 && t >= b - XF) o = Math.min(o, Math.max(0, (b - t) / XF));
      if (!rest && si === cur && o === 0) o = 1;
      s.style.opacity = o;
      s.classList.toggle('vis', o > 0);
      if (o > 0) cams[si].setAttribute('viewBox', camAt(si, t, rest).map(function (v) { return Math.round(v * 100) / 100; }).join(' '));
    });
    chaps.forEach(function (c, i) { c.classList.toggle('cur', i === cur); });
    badge.textContent = (cur + 1) + ' / ' + TL.scenes.length;
    nowTitle.textContent = TL.scenes[cur].title;
    P.style.setProperty('--c', 'var(--sb-' + TL.scenes[cur].color + ')');
  }
  function fmt(t) { t = Math.max(0, Math.round(t)); return Math.floor(t / 60) + ':' + ('0' + t % 60).slice(-2); }
  function setCaption(t) {
    var i = sentenceAt(t);
    if (i === curS) return;
    curS = i;
    spans.forEach(function (s) { s.classList.toggle('now', +s.dataset.i === i); });
    cap.innerHTML = TL.sentences[i].html;
  }
  function render(t) {
    if (t === undefined) t = A.currentTime;
    paint(t, false);
    setCaption(t);
    var pct = Math.min(100, t / D * 100);
    fill.style.width = pct + '%'; knob.style.left = pct + '%';
    track.setAttribute('aria-valuenow', Math.round(t));
    track.setAttribute('aria-valuetext', fmt(t) + ' of ' + fmt(D));
    timeEl.textContent = fmt(t) + ' / ' + fmt(D);
  }
  function restFrame(si) {
    var t = sceneEnd(si) - (si + 1 < TL.scenes.length ? XF + 0.05 : 0.05);
    paint(t, true);
    curS = -1; setCaption(TL.t[TL.scenes[si].first][0]);
  }
  TL.scenes.forEach(function (s, i) {
    var a = sceneStart(i) / D * 100, b = sceneEnd(i) / D * 100;
    var seg = document.createElement('div');
    seg.className = 'seg'; seg.style.left = a + '%'; seg.style.width = (b - a) + '%';
    seg.style.background = 'var(--sb-' + s.color + ')';
    track.insertBefore(seg, fill);
    if (i > 0) { var tk = document.createElement('div'); tk.className = 'tick'; tk.style.left = a + '%'; track.appendChild(tk); }
  });
  function loop() { render(); if (!A.paused) requestAnimationFrame(loop); }
  function start() { P.classList.add('started', 'live'); document.documentElement.classList.remove('frame'); }
  function play() { start(); A.play(); }
  function toggle() { if (A.paused) play(); else A.pause(); }
  function seek(t, keepPaused) {
    A.currentTime = Math.max(0, Math.min(D - 0.05, t));
    curS = -1; start(); render(A.currentTime);
    if (!keepPaused) A.play();
  }
  function seekSentence(i) { seek(TL.t[i][0] + 0.01); }
  function seekScene(si) { seek(Math.max(0, sceneStart(si) - XF)); }

  A.addEventListener('play', function () { playBtn.setAttribute('aria-label', 'Pause'); playBtn.dataset.state = 'pause'; requestAnimationFrame(loop); });
  A.addEventListener('pause', function () { playBtn.setAttribute('aria-label', 'Play'); playBtn.dataset.state = 'play'; render(); });
  A.addEventListener('seeked', function () { if (A.paused) render(); });
  A.addEventListener('ended', function () { P.classList.remove('live'); });

  document.getElementById('bigplay').addEventListener('click', play);
  playBtn.addEventListener('click', toggle);
  document.getElementById('back').addEventListener('click', function () { seek(A.currentTime - 10, A.paused); });
  document.getElementById('fwd').addEventListener('click', function () { seek(A.currentTime + 10, A.paused); });
  document.getElementById('prev').addEventListener('click', function () {
    var si = sceneAt(A.currentTime);
    seekScene(A.currentTime - sceneStart(si) > 2 || si === 0 ? si : si - 1);
  });
  document.getElementById('next').addEventListener('click', function () {
    var si = sceneAt(A.currentTime); if (si + 1 < TL.scenes.length) seekScene(si + 1);
  });
  var speedBtn = document.getElementById('speed');
  speedBtn.addEventListener('click', function () { sp = (sp + 1) % speeds.length; A.playbackRate = speeds[sp]; speedBtn.textContent = speeds[sp] + '×'; });
  var ccBtn = document.getElementById('cc');
  ccBtn.addEventListener('click', function () { var off = P.classList.toggle('nocap'); ccBtn.setAttribute('aria-pressed', String(!off)); });
  function trackSeek(e) { var r = track.getBoundingClientRect(); seek((e.clientX - r.left) / r.width * D, A.paused && P.classList.contains('started')); }
  var dragging = false;
  track.addEventListener('pointerdown', function (e) { dragging = true; track.setPointerCapture(e.pointerId); trackSeek(e); });
  track.addEventListener('pointermove', function (e) { if (dragging) trackSeek(e); });
  track.addEventListener('pointerup', function () { dragging = false; });
  track.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowRight') { seek(A.currentTime + 5, A.paused); e.preventDefault(); }
    if (e.key === 'ArrowLeft') { seek(A.currentTime - 5, A.paused); e.preventDefault(); }
  });
  document.querySelectorAll('.jump').forEach(function (b) {
    b.addEventListener('click', function () { seekScene(+b.dataset.scene); P.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
  });
  spans.forEach(function (s) {
    var go = function () { seekSentence(+s.dataset.i); };
    s.addEventListener('click', go);
    s.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
  });
  function showTip(el, x, y) {
    tip.textContent = el.dataset.tip; tip.hidden = false;
    var r = screen.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    var left = Math.min(r.width - w - 8, Math.max(8, x - r.left + 14));
    var top = y - r.top - h - 14; if (top < 8) top = y - r.top + 18;
    tip.style.left = left + 'px'; tip.style.top = top + 'px';
  }
  screen.addEventListener('pointermove', function (e) {
    var el = e.target.closest('[data-tip]');
    if (el && screen.contains(el)) showTip(el, e.clientX, e.clientY); else tip.hidden = true;
  });
  screen.addEventListener('pointerleave', function () { tip.hidden = true; });
  screen.addEventListener('focusin', function (e) { var el = e.target.closest('[data-tip]'); if (!el) return; var b = el.getBoundingClientRect(); showTip(el, b.left + b.width / 2, b.top); });
  screen.addEventListener('focusout', function () { tip.hidden = true; });
  document.addEventListener('keydown', function (e) {
    if (e.target.closest('input, textarea') || e.metaKey || e.ctrlKey || e.altKey) return;
    var k = e.key;
    if (k === ' ' || k === 'k') { if (e.target.closest('button, .s')) return; e.preventDefault(); toggle(); }
    else if (k === 'j') seek(A.currentTime - 10, A.paused);
    else if (k === 'l') seek(A.currentTime + 10, A.paused);
    else if (k === 'n') document.getElementById('next').click();
    else if (k === 'p') document.getElementById('prev').click();
    else if (k === 'c') ccBtn.click();
    else if (/^[1-9]$/.test(k) && +k <= TL.scenes.length) seekScene(+k - 1);
  });
  /* #frame=N: scene N at rest. #t=SECONDS: the picture at that second. Both pause. */
  function hashMode() {
    var f = /(?:^#|&)frame=(\d+)/.exec(location.hash), tm = /(?:^#|&)t=([\d.]+)/.exec(location.hash);
    document.documentElement.classList.toggle('frame', !!(f || tm));
    if (!f && !tm) return false;
    A.pause(); P.classList.remove('live'); P.classList.add('started');
    if (f) restFrame(Math.max(1, Math.min(TL.scenes.length, +f[1])) - 1);
    else { curS = -1; render(+tm[1]); }
    return true;
  }
  window.__render = function (t) { A.pause(); P.classList.add('started'); P.classList.remove('live'); curS = -1; render(t); return t; };
  window.addEventListener('hashchange', hashMode);
  if (!hashMode()) restFrame(0);
})();
"""


def resolve_motion(ns, timeline, words, spoken):
    scenes = ns["SCENES"]
    out_scenes, tracks, report, first = [], [], [], 0
    ns["_cue_events"] = []
    for sc in scenes:
        cue = Cue(sc["id"], first, timeline, sc["sentences"], words, spoken, ns.get("SAY"), ns.get("KEEP_CAPS", ()))
        tr, cam, rest = sc["motion"](cue) if "motion" in sc else ([], [], None)
        cw, ch = sc.get("canvas", (1280, 720))
        for t in tr:
            t["k"] = sorted(([round(k[0], 3), k[1]] + ([k[2]] if len(k) > 2 else []) for k in t["k"]),
                            key=lambda k: k[0])
        merged = {}
        for t in tr:  # one track per element and property, so successive motions chain
            key = (t["el"], t["p"])
            if key in merged:
                merged[key]["k"] = sorted(merged[key]["k"] + t["k"], key=lambda k: k[0])
            else:
                merged[key] = t
        tracks += list(merged.values())
        out_scenes.append({"cam": sorted(([round(c[0], 3), list(c[1])] + ([c[2]] if len(c) > 2 else [])
                                          for c in cam), key=lambda c: c[0]),
                           "rest": list(rest or (0, 0, cw, ch))})
        report += cue.report
        ns["_cue_events"] += cue.beats
        first += len(sc["sentences"])
    return {"scenes": out_scenes, "tracks": tracks}, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes")
    ap.add_argument("out")
    ap.add_argument("--voice", default="af_heart")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--kokoro", default="http://127.0.0.1:8880")
    ap.add_argument("--whisper", default="http://127.0.0.1:2022")
    ap.add_argument("--check-whisper", action="store_true")
    ap.add_argument("--offline", action="store_true", help="Replay recorded audio and word timings; no service calls")
    ap.add_argument("--timings", type=Path, help="Recorded timings JSON (audio.mp3 beside it)")
    args = ap.parse_args(argv)

    ns = runpy.run_path(args.scenes, init_globals=MOTION_HELPERS)
    scenes = ns["SCENES"]
    svgs = [sc["svg"]() for sc in scenes]
    huds = [sc["hud"]() if "hud" in sc else "" for sc in scenes]
    say, keep = ns.get("SAY", {}), set(ns.get("KEEP_CAPS", ()))
    for sc in scenes:  # build_audio reads (text, parts[, spoken]); a bare string is (text, [])
        sc["sentences"] = [(x, []) if isinstance(x, str) else x for x in sc["sentences"]]
    with tempfile.TemporaryDirectory() as td:
        if args.offline:
            if not args.timings or args.check_whisper:
                ap.error("--offline requires --timings and cannot run --check-whisper")
            fixture = json.loads(args.timings.read_text())
            timeline, duration = fixture["timeline"], fixture["duration"]
            spoken, words = fixture["spoken"], fixture["words"]
            expected = [sent[2] if len(sent) > 2 else nc.speakable(sent[0], say, keep)
                        for sc in scenes for sent in sc["sentences"]]
            if spoken != expected or not (len(spoken) == len(words) == len(timeline)):
                raise ValueError("offline recording does not match the storyboard sentences")
            mp3 = args.timings.parent / "audio.mp3"
            wav = None
        else:
            mp3, wav, timeline, duration, spoken = nc.build_audio(scenes, args.voice, args.kokoro, args.speed,
                                                                  say, keep, Path(td))
            words = [words_for(sp, args.voice, args.kokoro, args.speed, args.whisper) for sp in spoken]
        motion, report = resolve_motion(ns, timeline, words, spoken)
        ids = set(re.findall(r'\bid="([^"]+)"', "".join(svgs) + "".join(huds)))
        missing = sorted({t["el"] for t in motion["tracks"]} - ids)
        if missing:
            raise SystemExit(f"tracks name elements not in any picture: {missing}")
        b64 = base64.b64encode(mp3.read_bytes()).decode()
        page = build_page(ns, svgs, huds, timeline, duration, b64, motion)
        out = Path(args.out)
        out.write_text(page, encoding="utf-8")
        out.with_suffix(".mp3").write_bytes(mp3.read_bytes())
        out.with_suffix(".spoken.txt").write_text("\n".join(spoken) + "\n")
        out.with_suffix(".cues.txt").write_text("\n".join(report) + "\n")
        out.with_suffix(".cues.json").write_text(json.dumps({"beats": ns["_cue_events"], "report": report}, indent=2))
        print(f"wrote {out}: {len(page) / 1e6:.2f} MB, {len(scenes)} scenes, {len(timeline)} sentences, "
              f"{duration:.1f}s, {len(motion['tracks'])} tracks", file=sys.stderr)
        unheard = [r for r in report if "NOT HEARD" in r]
        print(f"cues: {len(report)} word cues, {len(unheard)} estimated", file=sys.stderr)
        for r in unheard:
            print("  " + r, file=sys.stderr)
        if args.check_whisper:
            ratio, heard, diffs = nc.whisper_check(args.whisper, wav, spoken)
            out.with_suffix(".whisper.txt").write_text(
                f"match {ratio:.3f}\n\nheard:\n{heard}\n\ndiffs (script -> heard):\n"
                + "\n".join(f"- {a!r} -> {b!r}" for a, b in diffs) + "\n")
            print(f"whisper word match: {ratio:.3f} ({len(diffs)} differing spans)", file=sys.stderr)


if __name__ == "__main__":
    main()
