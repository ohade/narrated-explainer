#!/usr/bin/env python3
"""Build a narrated, interactive explainer video as one self-contained HTML file.

The scenes file is a Python file that defines:
  TITLE, SUBTITLE, META            page header strings
  SAY                              dict: exact display phrase -> spoken phrase (applied first)
  KEEP_CAPS                        set of all-caps words that must not be spelled out
  SCENES                           list of dicts: id, title, color, svg (callable -> str),
                                   sentences: list of (text, [parts]) or (text, [parts], spoken)
The SVG helpers below are injected into the scenes file's namespace.

Narration: Kokoro (OpenAI speech API) per sentence, cached under ~/.cache/narrated-explainer.
Check:     --check-whisper URL transcribes the final audio and prints a word-match score.
Frames:    OUT.html#frame=N (1-based) shows scene N at rest, without the play button, for a
           headless screenshot.

Usage:
  build_video.py SCENES.py OUT.html [--voice af_heart] [--kokoro http://127.0.0.1:8880]
                 [--check-whisper http://127.0.0.1:2022]
"""
import argparse
import base64
import difflib
import hashlib
import html
import json
import math
import re
import runpy
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path
from ..deck.shell import resource

CACHE = Path.home() / ".cache" / "narrated-explainer"
RATE = 24000
GAP_SENTENCE = 0.32
GAP_SCENE = 0.8
LEAD_IN = 0.35

# ---------------------------------------------------------------------------
# Palette: report tokens plus the storyboard kit colours (explicit SVG fills).
INK, INK2, INK3 = "#16191d", "#565e6a", "#666f7b"
WHITE, SUNKEN, HAIR, EDGE, RAIL = "#ffffff", "#f4f4f2", "#e2e2df", "#8b8b87", "#9aa5b1"
OK_FG, OK_BG = "#1c6b45", "#e8f4ee"
WARN_FG, WARN_BG = "#845400", "#fdf2de"
STOP_FG, STOP_BG = "#a3282a", "#fdeaea"
INFO_FG, INFO_BG = "#37477a", "#edf0f9"
SKY, SKY_SOFT = "#1c6ea4", "#dcecf7"
SUN, SUN_SOFT, SUN_INK = "#e8a317", "#fdf1d3", "#8a5a00"
CORAL, CORAL_SOFT = "#d9480f", "#fde5d8"
TEAL, TEAL_SOFT = "#0f766e", "#d8f1ee"
PLUM, PLUM_SOFT = "#7b2d6b", "#f3e1ef"
COLORS = {"sky": (SKY, SKY_SOFT), "sun": (SUN, SUN_SOFT), "coral": (CORAL, CORAL_SOFT),
          "teal": (TEAL, TEAL_SOFT), "plum": (PLUM, PLUM_SOFT)}

MONO = "ui-monospace, SFMono-Regular, Menlo, monospace"


def esc(s):
    return html.escape(str(s), quote=True)


def tw(s, size, mono=False, weight=400):
    """Rough text width in user units, used for layout only; checked later in a browser."""
    if mono:
        return len(s) * size * 0.61
    k = 0.0
    for ch in s:
        if ch.isupper():
            k += 0.68
        elif ch.isdigit():
            k += 0.58
        elif ch in " .,:;'|!il":
            k += 0.28
        else:
            k += 0.53
    return k * size * (1.06 if weight >= 600 else 1.0)


def _tip(tip):
    return f' data-tip="{esc(tip)}" tabindex="0"' if tip else ""


def T(x, y, s, size=26, fill=INK, w=400, anchor="start", on=None, mono=False, cls="",
      tip=None, count=None, lh=1.22):
    """Text. Multi-line with '\\n'. count=(value, decimals, prefix, suffix) animates a number."""
    lines = str(s).split("\n")
    attrs = [f'x="{x}"', f'y="{y}"', f'font-size="{size}"', f'fill="{fill}"',
             f'font-weight="{w}"', f'text-anchor="{anchor}"']
    if mono:
        attrs.append(f'font-family="{MONO}"')
        cls = f"mono {cls}".strip()
    if on:
        attrs.append(f'data-on="{on}"')
    if cls:
        attrs.append(f'class="{cls}"')
    if count is not None:
        v, d, pre, suf = count
        attrs.append(f'data-count="{v}" data-dec="{d}" data-pre="{esc(pre)}" data-suf="{esc(suf)}"')
    if len(lines) == 1:
        return f'<text {" ".join(attrs)}{_tip(tip)}>{esc(lines[0])}</text>'
    spans = "".join(
        f'<tspan x="{x}" dy="{0 if i == 0 else round(size * lh, 1)}">{esc(t)}</tspan>'
        for i, t in enumerate(lines))
    return f'<text {" ".join(attrs)}{_tip(tip)}>{spans}</text>'


def R(x, y, w, h, fill, stroke="none", sw=0, r=12, cls="", tip=None, dash=None, op=None):
    a = f'x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'
    if dash:
        a += f' stroke-dasharray="{dash}"'
    if cls:
        a += f' class="{cls}"'
    if op is not None:
        a += f' opacity="{op}"'
    return f"<rect {a}{_tip(tip)}/>"


def C(cx, cy, r, fill, stroke="none", sw=0, cls="", tip=None):
    a = f'cx="{cx}" cy="{cy}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"'
    if cls:
        a += f' class="{cls}"'
    return f"<circle {a}{_tip(tip)}/>"


def head(x, y, ang, color, size=16):
    """Arrow head with its tip at (x, y), pointing along angle ang (radians)."""
    p1 = (x - size * math.cos(ang) + size * 0.55 * math.sin(ang),
          y - size * math.sin(ang) - size * 0.55 * math.cos(ang))
    p2 = (x - size * math.cos(ang) - size * 0.55 * math.sin(ang),
          y - size * math.sin(ang) + size * 0.55 * math.cos(ang))
    return (f'<polygon points="{x:.1f},{y:.1f} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}" '
            f'fill="{color}"/>')


def L(x1, y1, x2, y2, stroke, sw=5, dash=None, arrow=False, draw=True, cls=""):
    ang = math.atan2(y2 - y1, x2 - x1)
    ex, ey = (x2 - 10 * math.cos(ang), y2 - 10 * math.sin(ang)) if arrow else (x2, y2)
    c = ("draw " if draw and not dash else "") + cls
    a = (f'd="M{x1},{y1} L{ex:.1f},{ey:.1f}" stroke="{stroke}" stroke-width="{sw}" fill="none" '
         f'stroke-linecap="round" pathLength="1"')
    if dash:
        a += f' stroke-dasharray="{dash}"'
    out = f'<path {a} class="{c.strip()}"/>'
    if arrow:
        out += head(x2, y2, ang, stroke, size=max(14, sw * 3))
    return out


def P(d, stroke, sw=5, fill="none", dash=None, draw=True, cls=""):
    c = ("draw " if draw and not dash else "") + cls
    a = f'd="{d}" stroke="{stroke}" stroke-width="{sw}" fill="{fill}" stroke-linecap="round" pathLength="1"'
    if dash:
        a += f' stroke-dasharray="{dash}"'
    return f'<path {a} class="{c.strip()}"/>'


def G(part, *children, anim="pop", tip=None):
    return (f'<g class="part" data-part="{part}" data-anim="{anim}"{_tip(tip)}>'
            + "".join(children) + "</g>")


def HB(x, y, w, h, fill, tip=None, r=6):
    """Horizontal bar that grows from its start when its part appears."""
    return R(x, y, max(w, 0.001), h, fill, r=r, cls="bar-h", tip=tip)


def VB(x, y, w, h, fill, tip=None, r=6):
    """Vertical bar that grows from the bottom when its part appears."""
    return R(x, y, w, max(h, 0.001), fill, r=r, cls="bar-v", tip=tip)


def card(x, y, w, h, fill, lines, stroke="none", sw=0, r=16, anchor="middle", tip=None, pad=24):
    """A filled card with stacked text lines: (text, size, weight, color, mono)."""
    out = [R(x, y, w, h, fill, stroke, sw, r, tip=tip)]
    total = sum(round(l[1] * 1.3) for l in lines)
    cy = y + (h - total) / 2
    tx = x + w / 2 if anchor == "middle" else x + pad
    for text, size, weight, color, *rest in lines:
        mono = rest[0] if rest else False
        cy += round(size * 1.3)
        out.append(T(tx, round(cy - size * 0.28, 1), text, size, color, weight, anchor, on=fill, mono=mono))
    return "".join(out)


def pill(x, y, text, fill, color, size=22, w=600, pad=16, h=None, mono=False, anchor="start", tip=None):
    h = h or round(size * 1.7)
    width = tw(text, size, mono, w) + 2 * pad
    x0 = x if anchor == "start" else (x - width / 2 if anchor == "middle" else x - width)
    return (R(round(x0, 1), y, round(width, 1), h, fill, r=h / 2, tip=tip)
            + T(round(x0 + width / 2, 1), round(y + h / 2 + size * 0.36, 1), text, size, color, w,
                "middle", on=fill, mono=mono))


def waffle(x, y, n_on, total=100, cols=10, cell=22, gap=6, on_fill=SKY, off_fill=HAIR, tip=None):
    out = []
    for i in range(total):
        cx = x + (i % cols) * (cell + gap) + cell / 2
        cy = y + (i // cols) * (cell + gap) + cell / 2
        out.append(C(cx, cy, cell / 2, on_fill if i < n_on else off_fill))
    g = "".join(out)
    return f'<g class="waffle"{_tip(tip)}>{g}</g>'


def phone(x, y, w=150, h=260, label="", fill=WHITE, stroke=INK):
    out = [R(x, y, w, h, fill, stroke, 5, 28),
           R(x + 14, y + 30, w - 28, h - 70, SKY_SOFT, r=8),
           R(x + w / 2 - 22, y + 12, 44, 8, stroke, r=4),
           C(x + w / 2, y + h - 22, 10, "none", stroke, 3)]
    if label:
        out.append(T(x + w / 2, y + h / 2 - 4, label, 24, INK, 700, "middle", on=SKY_SOFT))
    return "".join(out)


def check(x, y, color=OK_FG, s=1.0):
    return P(f"M{x - 14 * s},{y} L{x - 4 * s},{y + 11 * s} L{x + 16 * s},{y - 12 * s}", color, 6 * s)


def cross(x, y, color=STOP_FG, s=1.0):
    return (P(f"M{x - 12 * s},{y - 12 * s} L{x + 12 * s},{y + 12 * s}", color, 6 * s)
            + P(f"M{x + 12 * s},{y - 12 * s} L{x - 12 * s},{y + 12 * s}", color, 6 * s))


HELPERS = {k: v for k, v in dict(globals()).items()
           if k.isupper() or k in ("esc", "tw", "T", "R", "C", "L", "P", "G", "HB", "VB", "card",
                                   "pill", "waffle", "phone", "check", "cross", "head", "math")}


# ---------------------------------------------------------------------------
# Speech

def speakable(text, say, keep_caps):
    s = text.replace("`", "")
    for k in sorted(say, key=len, reverse=True):
        s = s.replace(k, say[k])

    def spell(m):
        w = m.group(0)
        return w if w in keep_caps else " ".join(w)
    s = re.sub(r"\b[A-Z]{2,5}\b", spell, s)
    return re.sub(r"\s+", " ", s).strip()


def kokoro_wav(text, voice, base, speed):
    from ..engines.captioned import synthesize
    return synthesize(text, voice, base, speed).wav_path


def read_pcm(path):
    with wave.open(str(path), "rb") as w:
        if w.getframerate() != RATE or w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise SystemExit(f"{path}: expected 24 kHz mono 16-bit, got "
                             f"{w.getframerate()} Hz x{w.getnchannels()} {8 * w.getsampwidth()}-bit")
        return w.readframes(w.getnframes())


def silence(sec):
    return b"\x00\x00" * int(round(sec * RATE))


def build_audio(scenes, voice, base, speed, say, keep_caps, workdir):
    pcm = bytearray(silence(LEAD_IN))
    timeline, spoken_all = [], []
    for si, sc in enumerate(scenes):
        for j, sent in enumerate(sc["sentences"]):
            text = sent[0]
            spoken = sent[2] if len(sent) > 2 else speakable(text, say, keep_caps)
            spoken_all.append(spoken)
            data = read_pcm(kokoro_wav(spoken, voice, base, speed))
            start = len(pcm) / 2 / RATE
            pcm += data
            end = len(pcm) / 2 / RATE
            timeline.append((round(start, 3), round(end, 3)))
            last = j == len(sc["sentences"]) - 1
            pcm += silence(GAP_SCENE if last else GAP_SENTENCE)
        print(f"  scene {si + 1:2d} {sc['id']}: {len(sc['sentences'])} sentences, ends {timeline[-1][1]:.1f}s",
              file=sys.stderr)
    wav_path = workdir / "narration.wav"
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(pcm))
    mp3_path = workdir / "narration.mp3"
    subprocess.run(["lame", "--quiet", "-m", "m", "-b", "56", str(wav_path), str(mp3_path)], check=True)
    duration = len(pcm) / 2 / RATE
    return mp3_path, wav_path, timeline, duration, spoken_all


NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty".split())}


def whisper_check(url, wav_path, spoken_all):
    """Transcribe the narration and score it word by word against the spoken script.

    Both sides are normalised the same way: case, "%" as "percent", thousands commas,
    spelled-out letters joined ("i f v" -> "ifv"), number words up to twenty as digits,
    and a trailing sentence period dropped from a word.
    """
    out = subprocess.run(
        ["curl", "-s", "-m", "900", f"{url}/v1/audio/transcriptions", "-F", f"file=@{wav_path}",
         "-F", "model=whisper-1", "-F", "response_format=json"],
        capture_output=True, text=True, check=True).stdout
    heard = json.loads(out)["text"]

    def norm(s):
        s = s.lower().replace("%", " percent")
        s = re.sub(r"(?<=\d),(?=\d)", "", s)
        s = re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", s)  # "i f v" -> "ifv"
        words = re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)*", s)
        return [NUMBER_WORDS.get(w, w) for w in words]
    want, got = norm(" ".join(spoken_all)), norm(heard)
    sm = difflib.SequenceMatcher(a=want, b=got, autojunk=False)
    ratio = sm.ratio()
    diffs = [(" ".join(want[i1:i2]), " ".join(got[j1:j2]))
             for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]
    return ratio, heard, diffs


# ---------------------------------------------------------------------------
# Page

def inline(text):
    """Display text: `code` spans and **bold**."""
    s = esc(text)
    s = re.sub(r"`([^`]+)`", r'<code>\1</code>', s)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)


def fmt(t):
    t = int(round(t))
    return f"{t // 60}:{t % 60:02d}"


def build_css():
    tokens = resource("report-tokens.css")
    kit_vars = ("  --sb-teal: #0f766e;  --sb-teal-soft: #d8f1ee;\n"
                "  --sb-coral: #d9480f; --sb-coral-soft: #fde5d8;\n"
                "  --sb-sun: #e8a317;   --sb-sun-soft: #fdf1d3;  --sb-sun-ink: #8a5a00;\n"
                "  --sb-sky: #1c6ea4;   --sb-sky-soft: #dcecf7;\n"
                "  --sb-plum: #7b2d6b;  --sb-plum-soft: #f3e1ef;\n"
                "  --sb-rail: #9aa5b1;\n")
    idx = tokens.rfind("}")
    tokens = tokens[:idx] + kit_vars + tokens[idx:]
    base = resource("report-base.css")
    return tokens + "\n" + base + "\n" + PLAYER_CSS


def build_html(ns, svgs, timeline, duration, mp3_b64):
    scenes = ns["SCENES"]
    sent_meta, idx = [], 0
    chapters_html = []
    for si, sc in enumerate(scenes):
        first = idx
        spans = []
        for sent in sc["sentences"]:
            spans.append(f'<span class="s" data-i="{idx}" tabindex="0" role="button">{inline(sent[0])}</span>')
            sent_meta.append({"scene": si, "parts": list(sent[1]), "html": inline(sent[0])})
            idx += 1
        start = timeline[first][0]
        color = sc.get("color", "sky")
        chapters_html.append(
            f'<li class="chap" data-scene="{si}" style="--c: var(--sb-{color}); --cs: var(--sb-{color}-soft)">'
            f'<button type="button" class="jump" data-scene="{si}"><span class="n">{si + 1}</span>'
            f'<span class="t">{esc(sc["title"])}</span><span class="d">{fmt(start)}</span></button>'
            f'<p class="script">{" ".join(spans)}</p></li>')
    scene_meta = []
    i = 0
    for si, sc in enumerate(scenes):
        n = len(sc["sentences"])
        scene_meta.append({"first": i, "last": i + n - 1, "title": sc["title"],
                           "color": sc.get("color", "sky")})
        i += n
    tl = {"duration": round(duration, 3), "t": timeline, "sentences": sent_meta, "scenes": scene_meta}
    stage = "\n".join(
        f'<svg class="scene{" cur" if si == 0 else ""}" data-scene="{si}" viewBox="0 0 1280 720" '
        f'role="img" aria-label="{esc(sc["title"])}" style="--c: var(--sb-{sc.get("color", "sky")})">'
        f'{svgs[si]}</svg>'
        for si, sc in enumerate(scenes))
    return PAGE.format(
        title=esc(ns["TITLE"]), subtitle=inline(ns["SUBTITLE"]), meta=inline(ns["META"]),
        css=build_css(), stage=stage, chapters="\n".join(chapters_html),
        about="".join(f"<p>{inline(p)}</p>" for p in ns.get("ABOUT", [])),
        dur=fmt(duration), n=len(scenes), first_cap=sent_meta[0]["html"],
        audio=mp3_b64, tl=json.dumps(tl, ensure_ascii=False).replace("</", "<\\/"), js=PLAYER_JS)


PLAYER_CSS = r"""
.vpage { max-width: calc(var(--measure-wide) * 1.3); }
.vpage header h1 { font-size: calc(var(--t-title) * 1.25); margin-block-end: var(--s-2); }
.vpage header .meta { font-size: var(--t-body); }
.player { margin-block: var(--s-5) var(--s-7); }
.screen { position: relative; border: 1px solid var(--hairline); border-radius: var(--r-lg);
  overflow: hidden; background: var(--surface-page); }
.stage svg.scene { display: none; width: 100%; height: auto; }
.stage svg.scene.cur { display: block; }
.stage text { font-family: var(--font-ui); }
.stage text.mono { font-family: var(--font-num); }
.part { transform-box: fill-box; transform-origin: center; }
.bar-h { transform-box: fill-box; transform-origin: left center; }
.bar-v { transform-box: fill-box; transform-origin: center bottom; }
[data-tip] { cursor: help; outline: none; }
[data-tip]:focus-visible { outline: 3px solid var(--info-fg); }
.player.live .scene.cur .part { opacity: 0; }
.player.live .scene.cur .part.seen { opacity: 1; }
.player.live .scene.cur .part.seen[data-anim="pop"] { animation: nx-pop .55s cubic-bezier(.3, 1.5, .5, 1) both; }
.player.live .scene.cur .part.seen[data-anim="fade"] { animation: nx-fade .6s ease-out both; }
.player.live .scene.cur .part.seen[data-anim="up"] { animation: nx-up .6s ease-out both; }
.player.live .scene.cur .part.seen[data-anim="left"] { animation: nx-left .6s ease-out both; }
.player.live .scene.cur .part.seen .bar-h { animation: nx-growx 1s cubic-bezier(.2, .8, .2, 1) both; }
.player.live .scene.cur .part.seen .bar-v { animation: nx-growy 1s cubic-bezier(.2, .8, .2, 1) both; }
.player.live .scene.cur .part.seen .draw { stroke-dasharray: 1; animation: nx-draw 1.1s ease-out both; }
.player.live .scene.cur .part.now { filter: drop-shadow(0 6px 14px color-mix(in srgb, var(--c) 45%, transparent)); }
.player.live .scene.cur .part.seen .pulse { animation: nx-pulse 1.6s ease-in-out 2; }
@keyframes nx-pop { from { opacity: 0; transform: scale(.7); } to { opacity: 1; transform: none; } }
@keyframes nx-fade { from { opacity: 0; } to { opacity: 1; } }
@keyframes nx-up { from { opacity: 0; transform: translateY(28px); } to { opacity: 1; transform: none; } }
@keyframes nx-left { from { opacity: 0; transform: translateX(-36px); } to { opacity: 1; transform: none; } }
@keyframes nx-growx { from { transform: scaleX(0); } to { transform: scaleX(1); } }
@keyframes nx-growy { from { transform: scaleY(0); } to { transform: scaleY(1); } }
@keyframes nx-draw { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }
@keyframes nx-pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.12); } }
.pulse { transform-box: fill-box; transform-origin: center; }
@media (prefers-reduced-motion: reduce) {
  .player.live .scene.cur .part.seen, .player.live .scene.cur .part.seen * { animation: none !important; }
}
.cap { min-height: calc(var(--t-body) * 1.2 * 1.45 * 2 + 2 * var(--s-3)); margin-block-start: var(--s-3);
  font-size: calc(var(--t-body) * 1.2); line-height: 1.45; color: var(--ink);
  background: var(--surface-sunken); border-radius: var(--r-md); padding: var(--s-3) var(--s-4); }
.player.nocap .cap { display: none; }
.bigplay { position: absolute; inset: 0; margin: auto; width: max-content; height: max-content;
  display: flex; align-items: center; gap: var(--s-3); cursor: pointer;
  font: inherit; font-size: calc(var(--t-head) * 1.15); font-weight: 700; color: var(--surface-page);
  background: var(--sb-sky); border: 0; border-radius: 999px; padding: var(--s-4) var(--s-6);
  box-shadow: 0 10px 30px color-mix(in srgb, var(--ink) 30%, transparent); }
.bigplay svg { width: 30px; height: 30px; }
.bigplay .d { font-weight: 500; opacity: .9; }
.player.started .bigplay { display: none; }
.tip { position: absolute; z-index: 5; max-width: 22rem; pointer-events: none;
  background: var(--ink); color: var(--surface-page); font-size: var(--t-meta); line-height: 1.45;
  padding: var(--s-2) var(--s-3); border-radius: var(--r-md); }
.badge { font-size: var(--t-meta); font-weight: 600; color: var(--ink-2);
  border: 1px solid var(--hairline); border-radius: 999px; padding: 2px var(--s-3); }
.track { position: relative; height: 16px; margin-block: var(--s-3) var(--s-2); cursor: pointer;
  border-radius: 999px; background: var(--surface-sunken); border: 1px solid var(--edge); }
.track .seg { position: absolute; inset-block: 0; opacity: .28; }
.track .fill { position: absolute; inset-block: 0; inset-inline-start: 0; width: 0;
  background: var(--sb-sky); border-radius: 999px; }
.track .tick { position: absolute; inset-block: -3px; width: 2px; background: var(--ink-2); }
.track .knob { position: absolute; inset-block-start: 50%; width: 22px; height: 22px; margin: -11px 0 0 -11px;
  border-radius: 50%; background: var(--surface-page); border: 3px solid var(--sb-sky); }
.track:focus-visible { outline: 3px solid var(--info-fg); outline-offset: 3px; }
.controls { display: flex; flex-wrap: wrap; align-items: center; gap: var(--s-2); }
.controls button { font: inherit; font-size: var(--t-body); font-weight: 600; min-width: 46px; height: 42px;
  display: inline-flex; align-items: center; justify-content: center; gap: var(--s-1);
  padding: 0 var(--s-3); cursor: pointer; color: var(--ink); background: var(--surface-page);
  border: 1px solid var(--edge); border-radius: var(--r-md); }
.controls button svg { width: 20px; height: 20px; }
.controls button:hover { background: var(--surface-sunken); }
.controls button:focus-visible, .chap .jump:focus-visible, .s:focus-visible { outline: 3px solid var(--info-fg); outline-offset: 2px; }
.controls .time { font-family: var(--font-num); font-size: var(--t-body); color: var(--ink-2); margin-inline: var(--s-2); }
.controls .now-title { font-weight: 700; color: var(--ink); flex: 1; min-width: 12rem; }
.controls button[aria-pressed="true"] { background: var(--info-bg); color: var(--info-fg); }
.keys { font-size: var(--t-meta); color: var(--ink-2); margin-block-start: var(--s-2); }
.keys kbd { font-size: var(--t-micro); }
.chapters ol { list-style: none; padding: 0; margin: 0; display: grid; gap: var(--s-3); }
.chap { border-inline-start: 6px solid var(--c); border-radius: var(--r-md); padding: var(--s-3) var(--s-4);
  background: var(--surface-page); max-width: none; }
.chap.cur { background: var(--cs); }
.chap .jump { all: unset; cursor: pointer; display: flex; gap: var(--s-3); align-items: baseline; width: 100%;
  font-size: calc(var(--t-head) * 1.05); font-weight: 700; }
.chap .jump .n { color: var(--c); min-width: 1.6em; }
.chap .jump .t { flex: 1; }
.chap .jump .d { font-family: var(--font-num); font-size: var(--t-meta); color: var(--ink-2); font-weight: 500; }
.chap .script { margin: var(--s-2) 0 0; font-size: calc(var(--t-body) * 1.1); color: var(--ink-2); max-width: none; }
.s { cursor: pointer; border-radius: 4px; }
.s:hover { background: var(--surface-sunken); color: var(--ink); }
.s.now { background: var(--mark-bg); color: var(--ink); }
.about p { max-width: var(--measure); }
html.frame .vpage header, html.frame .chapters, html.frame .about, html.frame .keys { display: none; }
html.frame .player { margin-block-start: 0; }
"""

PLAYER_JS = r"""
(function () {
  var TL = JSON.parse(document.getElementById('tl').textContent);
  var A = document.getElementById('audio');
  var P = document.getElementById('player');
  var scenes = Array.prototype.slice.call(document.querySelectorAll('svg.scene'));
  var chaps = Array.prototype.slice.call(document.querySelectorAll('.chap'));
  var spans = Array.prototype.slice.call(document.querySelectorAll('.s'));
  var cap = document.getElementById('cap'), badge = document.getElementById('badge');
  var fill = document.getElementById('fill'), knob = document.getElementById('knob');
  var track = document.getElementById('track'), timeEl = document.getElementById('time');
  var nowTitle = document.getElementById('nowtitle'), playBtn = document.getElementById('play');
  var tip = document.getElementById('tip'), screen = document.getElementById('screen');
  var curScene = -1, curS = -1, speeds = [1, 1.25, 1.5, 0.75], sp = 0;
  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var D = TL.duration;
  var named = TL.scenes.map(function (sc) {
    var o = {}; for (var i = sc.first; i <= sc.last; i++) TL.sentences[i].parts.forEach(function (p) { o[p] = 1; }); return o;
  });

  function fmt(t) { t = Math.max(0, Math.round(t)); return Math.floor(t / 60) + ':' + ('0' + t % 60).slice(-2); }
  function sentenceAt(t) {
    var a = TL.t, i = 0;
    for (var k = 0; k < a.length; k++) { if (a[k][0] <= t + 0.02) i = k; else break; }
    return i;
  }
  /* Ticks and coloured chapter segments on the track. */
  TL.scenes.forEach(function (s, i) {
    var a = TL.t[s.first][0] / D * 100;
    var b = (i + 1 < TL.scenes.length ? TL.t[TL.scenes[i + 1].first][0] : D) / D * 100;
    var seg = document.createElement('div');
    seg.className = 'seg'; seg.style.left = a + '%'; seg.style.width = (b - a) + '%';
    seg.style.background = 'var(--sb-' + s.color + ')';
    track.insertBefore(seg, fill);
    if (i > 0) { var t = document.createElement('div'); t.className = 'tick'; t.style.left = a + '%'; track.appendChild(t); }
  });

  function countUp(el) {
    var v = parseFloat(el.dataset.count), d = +el.dataset.dec || 0, pre = el.dataset.pre || '', suf = el.dataset.suf || '';
    var fmtN = function (x) { return pre + x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d }) + suf; };
    if (reduce || !P.classList.contains('live')) { el.textContent = fmtN(v); return; }
    var t0 = performance.now(), dur = 1100;
    (function step(now) {
      var k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = fmtN(v * e);
      if (k < 1) requestAnimationFrame(step);
    })(t0);
  }
  function showScene(si) {
    if (si === curScene) return;
    curScene = si;
    scenes.forEach(function (s, i) { s.classList.toggle('cur', i === si); });
    chaps.forEach(function (c, i) { c.classList.toggle('cur', i === si); });
    scenes[si].querySelectorAll('.part').forEach(function (p) { p.classList.remove('seen', 'now'); });
    badge.textContent = (si + 1) + ' / ' + TL.scenes.length;
    nowTitle.textContent = TL.scenes[si].title;
    P.style.setProperty('--c', 'var(--sb-' + TL.scenes[si].color + ')');
  }
  function setSentence(i) {
    if (i === curS) return;
    curS = i;
    var m = TL.sentences[i], sc = TL.scenes[m.scene];
    showScene(m.scene);
    var seen = {}, now = {};
    for (var j = sc.first; j <= i; j++) TL.sentences[j].parts.forEach(function (p) { seen[p] = 1; });
    m.parts.forEach(function (p) { now[p] = 1; });
    var all = false;
    scenes[m.scene].querySelectorAll('.part').forEach(function (p) {
      var name = p.dataset.part, was = p.classList.contains('seen');
      var on = !!seen[name] || all || !named[m.scene][name];
      p.classList.toggle('seen', on);
      p.classList.toggle('now', !!now[name]);
      if (on && !was) p.querySelectorAll('[data-count]').forEach(countUp);
    });
    spans.forEach(function (s) { s.classList.toggle('now', +s.dataset.i === i); });
    cap.innerHTML = m.html;
  }
  function render() {
    var t = A.currentTime;
    setSentence(sentenceAt(t));
    var pct = Math.min(100, t / D * 100);
    fill.style.width = pct + '%'; knob.style.left = pct + '%';
    track.setAttribute('aria-valuenow', Math.round(t));
    track.setAttribute('aria-valuetext', fmt(t) + ' of ' + fmt(D));
    timeEl.textContent = fmt(t) + ' / ' + fmt(D);
  }
  function loop() { render(); if (!A.paused) requestAnimationFrame(loop); }
  function start() { P.classList.add('started', 'live'); }
  function play() { start(); A.play(); }
  function toggle() { if (A.paused) play(); else A.pause(); }
  function seek(t, keepPaused) {
    A.currentTime = Math.max(0, Math.min(D - 0.05, t));
    curS = -1; curScene = -1; start(); render();
    if (!keepPaused) A.play();
  }
  function seekSentence(i) { seek(TL.t[i][0] + 0.01); }
  function seekScene(si) { seekSentence(TL.scenes[si].first); }

  A.addEventListener('play', function () { playBtn.setAttribute('aria-label', 'Pause'); playBtn.dataset.state = 'pause'; requestAnimationFrame(loop); });
  A.addEventListener('pause', function () { playBtn.setAttribute('aria-label', 'Play'); playBtn.dataset.state = 'play'; render(); });
  A.addEventListener('timeupdate', render);
  A.addEventListener('ended', function () { P.classList.remove('live'); P.classList.remove('started'); });

  document.getElementById('bigplay').addEventListener('click', play);
  playBtn.addEventListener('click', toggle);
  document.getElementById('back').addEventListener('click', function () { seek(A.currentTime - 10, A.paused); });
  document.getElementById('fwd').addEventListener('click', function () { seek(A.currentTime + 10, A.paused); });
  document.getElementById('prev').addEventListener('click', function () {
    var si = TL.sentences[sentenceAt(A.currentTime)].scene;
    var st = TL.t[TL.scenes[si].first][0];
    seekScene(A.currentTime - st > 2 || si === 0 ? si : si - 1);
  });
  document.getElementById('next').addEventListener('click', function () {
    var si = TL.sentences[sentenceAt(A.currentTime)].scene;
    if (si + 1 < TL.scenes.length) seekScene(si + 1);
  });
  var speedBtn = document.getElementById('speed');
  speedBtn.addEventListener('click', function () {
    sp = (sp + 1) % speeds.length; A.playbackRate = speeds[sp]; speedBtn.textContent = speeds[sp] + '×';
  });
  var ccBtn = document.getElementById('cc');
  ccBtn.addEventListener('click', function () {
    var off = P.classList.toggle('nocap'); ccBtn.setAttribute('aria-pressed', String(!off));
  });
  function trackSeek(e) {
    var r = track.getBoundingClientRect();
    seek((e.clientX - r.left) / r.width * D, A.paused && P.classList.contains('started'));
  }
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
  /* Click a picture part to hear the sentence that explains it. */
  scenes.forEach(function (svg, si) {
    svg.addEventListener('click', function (e) {
      var p = e.target.closest('.part'); if (!p) return;
      var sc = TL.scenes[si];
      for (var i = sc.first; i <= sc.last; i++) {
        if (TL.sentences[i].parts.indexOf(p.dataset.part) >= 0) { seekSentence(i); return; }
      }
    });
  });
  /* Tooltips with exact values and sources. */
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
  screen.addEventListener('focusin', function (e) {
    var el = e.target.closest('[data-tip]'); if (!el) return;
    var b = el.getBoundingClientRect(); showTip(el, b.left + b.width / 2, b.top);
  });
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
  /* Static frame mode: #frame=N shows scene N at rest, without the big play button,
     so a headless screenshot captures it. Playing leaves frame mode. */
  function frameMode() {
    var m = /(?:^#|&)frame=(\d+)/.exec(location.hash);
    document.documentElement.classList.toggle('frame', !!m);
    if (!m) return;
    var si = Math.max(1, Math.min(TL.scenes.length, +m[1])) - 1;
    A.pause();
    P.classList.remove('live');
    P.classList.add('started');
    curS = -1;
    showScene(si);
    scenes[si].querySelectorAll('[data-count]').forEach(countUp);
    cap.innerHTML = TL.sentences[TL.scenes[si].first].html;
  }
  A.addEventListener('play', function () { document.documentElement.classList.remove('frame'); });
  window.addEventListener('hashchange', frameMode);
  render();
  P.classList.remove('live');
  scenes[0].querySelectorAll('[data-count]').forEach(countUp);
  frameMode();
})();
"""

ICON_PLAY = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l13-7.5z" fill="currentColor"/></svg>'
PAGE = """<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:">
<title>{title}</title>
<style>
{css}
</style>
</head>
<body>
<div class="page vpage">
<header>
<h1>{title}</h1>
<p class="meta">{subtitle}</p>
</header>
<section class="player" id="player" aria-label="Video player">
<div class="screen" id="screen">
<div class="stage" id="stage">
{stage}
</div>
<button type="button" class="bigplay" id="bigplay">""" + ICON_PLAY + """<span>Play the video</span><span class="d">{dur}</span></button>
<div class="tip" id="tip" role="tooltip" hidden></div>
</div>
<div class="cap" id="cap">{first_cap}</div>
<div class="track" id="track" role="slider" tabindex="0" aria-label="Seek" aria-valuemin="0" aria-valuemax="{dur}" aria-valuenow="0"><div class="fill" id="fill"></div><div class="knob" id="knob"></div></div>
<div class="controls">
<button type="button" id="prev" aria-label="Previous chapter"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h2v14H6zM20 5v14L9 12z" fill="currentColor"/></svg></button>
<button type="button" id="back" aria-label="Back 10 seconds">&minus;10</button>
<button type="button" id="play" aria-label="Play" data-state="play">""" + ICON_PLAY + """</button>
<button type="button" id="fwd" aria-label="Forward 10 seconds">+10</button>
<button type="button" id="next" aria-label="Next chapter"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16 5h2v14h-2zM4 5v14l11-7z" fill="currentColor"/></svg></button>
<span class="time" id="time">0:00 / {dur}</span>
<span class="badge" id="badge">1 / {n}</span>
<span class="now-title" id="nowtitle"></span>
<button type="button" id="cc" aria-pressed="true" aria-label="Captions">CC</button>
<button type="button" id="speed" aria-label="Playback speed">1&times;</button>
</div>
<p class="keys">Keys: <kbd>Space</kbd> play or pause · <kbd>J</kbd>/<kbd>L</kbd> 10 seconds · <kbd>N</kbd>/<kbd>P</kbd> next or previous chapter · <kbd>1</kbd>–<kbd>9</kbd> jump to a chapter · <kbd>C</kbd> captions. Hover or tab to any chart for exact numbers. Click a picture or a sentence to hear that part.</p>
</section>
<section class="chapters">
<h2>Chapters and full script</h2>
<ol>
{chapters}
</ol>
</section>
<section class="about">
<h2>About this video</h2>
<p>{meta}</p>
{about}
</section>
</div>
<audio id="audio" preload="auto" src="data:audio/mpeg;base64,{audio}"></audio>
<script id="tl" type="application/json">{tl}</script>
<script>{js}</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes")
    ap.add_argument("out")
    ap.add_argument("--voice", default="af_heart")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--kokoro", default="http://127.0.0.1:8880")
    ap.add_argument("--check-whisper", metavar="URL")
    args = ap.parse_args()

    ns = runpy.run_path(args.scenes, init_globals=HELPERS)
    scenes = ns["SCENES"]
    svgs = [sc["svg"]() for sc in scenes]
    for sc, svg in zip(scenes, svgs):
        parts = set(re.findall(r'data-part="([^"]+)"', svg))
        used = {p for s in sc["sentences"] for p in s[1]}
        missing = used - parts
        if missing:
            raise SystemExit(f"scene {sc['id']}: sentences name parts not in the picture: {sorted(missing)}")
        orphan = parts - used - {"base"}
        if orphan:
            print(f"  note: scene {sc['id']}: parts never named, shown with the last sentence: {sorted(orphan)}",
                  file=sys.stderr)
    with tempfile.TemporaryDirectory() as td:
        mp3, wav, timeline, duration, spoken = build_audio(
            scenes, args.voice, args.kokoro, args.speed, ns.get("SAY", {}), set(ns.get("KEEP_CAPS", ())),
            Path(td))
        b64 = base64.b64encode(mp3.read_bytes()).decode()
        page = build_html(ns, svgs, timeline, duration, b64)
        Path(args.out).write_text(page, encoding="utf-8")
        print(f"wrote {args.out}: {len(page) / 1e6:.2f} MB, {len(scenes)} scenes, "
              f"{len(timeline)} sentences, {duration:.1f}s", file=sys.stderr)
        Path(args.out).with_suffix(".spoken.txt").write_text("\n".join(spoken) + "\n")
        if args.check_whisper:
            ratio, heard, diffs = whisper_check(args.check_whisper, wav, spoken)
            report = Path(args.out).with_suffix(".whisper.txt")
            report.write_text(f"match {ratio:.3f}\n\nheard:\n{heard}\n\ndiffs (script -> heard):\n"
                              + "\n".join(f"- {a!r} -> {b!r}" for a, b in diffs) + "\n")
            print(f"whisper word match: {ratio:.3f} ({len(diffs)} differing spans) -> {report}", file=sys.stderr)


if __name__ == "__main__":
    main()
