"""Shared offline deck frame, resources, controls, and player."""
from importlib.resources import files
import json
import os
from pathlib import Path
import re


def asset(name):
    return files('narrated_explainer.deck').joinpath('assets', name).read_text(encoding='utf-8')


def resource(name):
    override = os.environ.get('EXPLAIN_REFERENCES')
    if override is not None:
        return (Path(override) / name).read_text(encoding='utf-8')
    return files('narrated_explainer.deck').joinpath('resources', name).read_text(encoding='utf-8')


def sub1(s, old, new):
    assert s.count(old) == 1, 'expected one %r' % old[:60]
    return s.replace(old, new)


def code_css():
    s = asset('code.css')
    s = sub1(s, '.rail { gap: var(--s-1) var(--s-4); }\n.rail li { --c: var(--sb-sky); }\n.rail button { font-size: 16px; }\n.rail button code { font-size: 15px; }\n', '')
    s = sub1(s, '.slide[data-chapter] { --c: var(--sb-sky); }', '.slide.cs[data-chapter] { --c: var(--sb-sky); }')
    s = sub1(s, '.slide h2 {', '.slide.cs h2 {')
    s = sub1(s, '.slide .chap {', '.slide.cs .chap {')
    s = sub1(s, '\n.btnrow {', '\n.slide.cs .btnrow {')
    s = sub1(s, '\n.btnrow .btn {', '\n.slide.cs .btnrow .btn {')
    return sub1(s, 'body:not(.all) .slide.on { min-height: 0; }', 'body:not(.all) .slide.cs.on { min-height: 0; }')


def motion_css():
    s = asset('motion.css')
    s = sub1(s, '</style>\n', '')
    s = sub1(s, '.slide bdi.tech, .slide code {', '.slide.hl bdi.tech, .slide.hl code {')
    s = sub1(s, '\nbdi.tech.id {', '\n.slide.hl bdi.tech.id {')
    s = sub1(s, '.slide .chap { margin-block', '.slide.hl .chap { margin-block')
    s = sub1(s, '  .replay { display: none !important; }\n', '')
    return '\n/* ================= high-level slides (from the high-level deck\'s MOTION_CSS) ================= */' + s


def build_css():
    tokens, base, kit = (resource(n) for n in ('report-tokens.css', 'report-base.css', 'storyboard-kit.css'))
    m = re.search(r':root\s*\{(.*?)\n\}', kit, re.S)
    sb_lines = m.group(1).strip('\n')
    kit_rest = kit.replace(m.group(0), '', 1)
    tm = re.search(r':root\s*\{.*?\n\}', tokens, re.S)
    merged = (tm.group(0)[:-1].rstrip('\n') + '\n\n  /* storyboard kit tokens */\n' + sb_lines +
              '\n\n  /* code panel: Dracula (CODEX-SPEC section 1) */\n' + asset('dracula-tokens.css') + asset('tree-tokens.css') + '\n}')
    tokens = tokens.replace(tm.group(0), merged, 1)
    chunk = asset('chrome.css')
    chrome = chunk[:chunk.index('/* ================= motion')]
    chrome = chrome.replace('.slide.play .lit { animation: lit 1s ease-in-out var(--d, 0s) 2; }', '')
    return '<style>\n' + tokens + '\n' + base + '\n' + kit_rest + '\n' + chrome + code_css() + motion_css() + asset('layout.css') + '</style>\n'


def build_js():
    clock = files('narrated_explainer.deck').joinpath('audio_clock.js').read_text(encoding='utf-8')
    return '<script>\n' + clock + asset('deck.js').replace('/*@JS_MOTION@*/\n', asset('motion.js')) + '\n</script>\n</body>\n</html>\n'


def ctl_row(has_cues=True, replay=True):
    step = ('<button type="button" class="btn cueprev">‹ Previous cue</button>'
            '<span class="cuecount" aria-live="polite">start</span>'
            '<button type="button" class="btn cuenext">Next cue ›</button>') if has_cues else ''
    repeat = '<button type="button" class="btn replay">Replay</button>' if replay else ''
    return ('<div class="btnrow"><button type="button" class="btn pp" aria-pressed="false">Play narration</button>'
            '%s%s</div>' % (repeat, step))


def page(title, sections, styles, scripts, *, head_comment='', rail='',
         rail_label='Chapters, with the code stops of each commit', sources=(), cues=None, cue_map=None):
    total = len(sections)
    head = '''<!doctype html>
<!--
%s
-->
<html lang="en" dir="ltr" data-lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:">
<title>%s</title>
''' % (head_comment, title)
    top = '''</head>
<body>
<div class="page">
  <header class="deckhead">
    <ol class="rail rail2" aria-label="%s">
%s
    </ol>
    <div class="progress" role="progressbar" aria-valuemin="1" aria-valuemax="%d" aria-valuenow="1"><i></i></div>
  </header>
  <main id="slides">
''' % (rail_label, rail, total)
    lis = '\n'.join('        <li>%s</li>' % s.replace('<', '&lt;').replace('>', '&gt;') for s in sources)
    bottom = '''
  </main>

  <details class="sources">
    <summary>Where every fact comes from</summary>
    <div>
      <ul>
%s
      </ul>
    </div>
  </details>

  <nav class="deckctl" aria-label="Slide controls">
    <button type="button" class="btn" id="prev">← Previous</button>
    <div class="grp">
      <span class="count"><span id="cur">1</span> / %d</span>
      <button type="button" class="btn" id="narrbtn" aria-pressed="true">Narration: on</button>
      <button type="button" class="btn" id="allbtn" aria-pressed="false">All slides</button>
    </div>
    <button type="button" class="btn primary" id="next">Next →</button>
  </nav>

</div>
''' % (lis, total)
    return '\n'.join([head, styles, top, '\n'.join(sections), bottom,
                      '<script type="application/json" id="cues">%s</script>' % json.dumps(cues if cues is not None else {}),
                      '<script type="application/json" id="cuemap">%s</script>' % json.dumps(cue_map if cue_map is not None else {}), scripts])
