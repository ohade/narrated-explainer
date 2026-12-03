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
    s = sub1(s, '.slide[data-chapter] { --c: var(--sb-sky); }', '.slide.cs[data-chapter] { --c: var(--sb-sky); }')
    s = sub1(s, '.slide h2 {', '.slide.cs h2 {')
    return sub1(s, '.slide .chap {', '.slide.cs .chap {')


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


ICONS = {  # 24 px line icons, drawn in currentColor
    'play': '<path class="solid" d="M8 5v14l11-7z"/>',
    'pause': '<path class="solid" d="M7 5h3.5v14H7zM13.5 5H17v14h-3.5z"/>',
    'replay': '<path d="M4 4v6h6"/><path d="M5.6 15a7 7 0 1 0 1.6-7.3L4 10"/>',
    'cueprev': '<path d="M18 6l-8 6 8 6z"/><path d="M6 6v12"/>',
    'cuenext': '<path d="M6 6l8 6-8 6z"/><path d="M18 6v12"/>',
    'prev': '<path d="M15 5l-7 7 7 7"/>',
    'next': '<path d="M9 5l7 7-7 7"/>',
    'sound': '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7"/><path d="M19.5 5.5a9 9 0 0 1 0 13"/>',
    'mute': '<path d="M4 9h4l5-4v14l-5-4H4z"/><path d="M17 9.5l5 5M22 9.5l-5 5"/>',
    'all': '<rect x="4" y="4" width="16" height="4" rx="1"/><rect x="4" y="10" width="16" height="4" rx="1"/><rect x="4" y="16" width="16" height="4" rx="1"/>',
    'list': '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16M17.5 8.5h1M17.5 12h1M17.5 15.5h1"/>',
    'close': '<path d="M6 6l12 12M18 6L6 18"/>',
}


def key(cls, label, *icons, pressed=None, attrs=''):
    """A tactile icon button: the label is its accessible name and its tooltip."""
    state = '' if pressed is None else ' aria-pressed="%s"' % ('true' if pressed else 'false')
    svgs = ''.join('<svg class="ic ic-%s" viewBox="0 0 24 24" aria-hidden="true" focusable="false">%s</svg>' % (name, ICONS[name])
                   for name in icons)
    return '<button type="button" class="key %s"%s aria-label="%s"%s>%s</button>' % (cls, attrs, label, state, svgs)


def ctl_row(has_cues=True, replay=True):
    """One slide's keys; deck.js and the stylesheet pin the shown slide's row into the left rail."""
    step = (key('cueprev', 'Previous cue', 'cueprev') + '<span class="cuecount" aria-live="polite">start</span>'
            + key('cuenext', 'Next cue', 'cuenext')) if has_cues else ''
    repeat = key('replay', 'Replay', 'replay') if replay else ''
    return '<div class="btnrow">%s%s%s</div>' % (key('pp', 'Play narration', 'play', 'pause', pressed=False), repeat, step)


def page(title, sections, styles, scripts, *, head_comment='', chapters=(), sources=(), cues=None, cue_map=None):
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
  <div class="progress" role="progressbar" aria-label="Slide" aria-valuemin="1" aria-valuemax="%d" aria-valuenow="1"><i></i></div>
  <main id="slides">
''' % total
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
    <div class="grp">
      %s
      %s
      %s
    </div>
    <div class="grp">
      %s
      <span class="count"><span id="cur">1</span> / %d</span>
      %s
    </div>
  </nav>

  <aside class="slidelist" id="slidelist" aria-label="Slides" hidden>
    <div class="sl-head"><p class="sl-h">Slides</p>%s</div>
    <nav class="sl-body" aria-label="Every slide, by chapter"></nav>
  </aside>

</div>
''' % (lis, key('listbtn', 'Slide list', 'list', pressed=False, attrs=' id="listbtn" aria-controls="slidelist"'),
       key('allbtn', 'All slides', 'all', pressed=False, attrs=' id="allbtn"'),
       key('narrbtn', 'Narration', 'sound', 'mute', pressed=True, attrs=' id="narrbtn"'),
       key('slideprev', 'Previous slide', 'prev', attrs=' id="prev"'), total,
       key('slidenext primary', 'Next slide', 'next', attrs=' id="next"'),
       key('sl-close', 'Close the slide list', 'close'))
    return '\n'.join([head, styles, top, '\n'.join(sections), bottom,
                      '<script type="application/json" id="cues">%s</script>' % json.dumps(cues if cues is not None else {}),
                      '<script type="application/json" id="cuemap">%s</script>' % json.dumps(cue_map if cue_map is not None else {}),
                      '<script type="application/json" id="chapters">%s</script>' % json.dumps(list(chapters)), scripts])
