"""The code panel keeps fitting the window and keeps the line the voice names in view."""
import base64
import hashlib
import json
import subprocess

import pytest
from playwright.sync_api import sync_playwright

from narrated_explainer.browsers import find_headless_chromium
from narrated_explainer.code_review import build
from test_deck_portability import git
from test_whole_pr import write_content

LINES = 80
CODE_SLIDE = 3  # order: intro picture, legend, the one code stop, outro
OVERFLOW_JS = '() => document.documentElement.scrollHeight - innerHeight'
ROWS_IN_PANEL_JS = '''([n, first, last]) => {
  const s = document.getElementById('slide-' + n);
  const panel = s.querySelector('.codepanel').getBoundingClientRect();
  const out = [];
  for (let line = first; line <= last; line++) {
    const row = s.querySelector('.codebody .ln[data-line="' + line + '"]').getBoundingClientRect();
    if (row.top < panel.top - 1 || row.bottom > panel.bottom + 1) out.push(line);
  }
  return out;
}'''
FRAME_IN_PANEL_JS = '''n => {
  const s = document.getElementById('slide-' + n);
  const panel = s.querySelector('.codepanel').getBoundingClientRect();
  const row = s.querySelector('.codebody [data-a$="-end"]').closest('.ln').getBoundingClientRect();
  return { rowTop: row.top, rowBottom: row.bottom, panelTop: panel.top, panelBottom: panel.bottom };
}'''


@pytest.fixture(scope='module')
def deck(tmp_path_factory):
    """A whole-PR deck whose one code stop lights lines 5-70 and frames line 70."""
    return make_deck(tmp_path_factory.mktemp('fit'))


def make_deck(tmp, side_for=lambda base: []):
    """Build the fit deck in tmp; side_for(base_sha) returns the code stop's side cards."""
    repo = tmp / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    (repo / 'Long.java').write_text('class Long {\n}\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'base')
    base = git(repo, 'rev-parse', 'HEAD')
    body = ''.join('  int value%02d = %d;\n' % (n, n) for n in range(2, 76))
    # the last lines wrap, as real code does: whole-row scroll stops then fall short of the panel's end
    body += ''.join('  String text%02d = "%s";\n' % (n, 'wrapped words ' * 12) for n in range(76, LINES))
    (repo / 'Long.java').write_text('class Long {\n' + body + '}\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'long body')
    head = git(repo, 'rev-parse', 'HEAD')
    root = tmp / 'walk'
    (root / 'audio').mkdir(parents=True)
    clip = root / 'audio' / 'slide-1.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=8000:cl=mono',
                    '-t', '6', '-y', str(clip)], check=True)
    for number in range(2, 5):
        (root / 'audio' / ('slide-%d.mp3' % number)).write_bytes(clip.read_bytes())
    digest = hashlib.sha256(clip.read_bytes()).hexdigest()
    audio = '<audio src="data:audio/mpeg;base64,%s"></audio>' % base64.b64encode(clip.read_bytes()).decode()
    (root / 'previous').mkdir()
    (root / 'previous/deck.html').write_text(
        '<section class="slide on" id="slide-1" data-slide="1" data-chapter="1"><p>Model</p>'
        '<svg viewBox="0 0 100 50"><rect width="40" height="40"/></svg>'
        '<div class="btnrow"><button>Replay</button></div>' + audio + '</section>'
        '<section class="slide" id="slide-2" data-slide="2" data-chapter="3"><p>Check</p>'
        '<div class="btnrow"><button>Replay</button></div>' + audio + '</section>')
    (root / 'review.json').write_text(json.dumps(dict(repository=str(repo), base=base, head=head,
                                                      mode='whole-pr', commits=[dict(sha=head)])))
    stop = dict(slide=2, id='long', slug='long', section='Main path', chapter=2, role='entry', links=[], commit=1,
                sha=head[:8], path='Long.java', ranges=[(1, LINES)],
                a={'end': (70, 'value70', 1), 'mid': (40, 'value40', 1)},
                cues=[('lit', 'value', 1, {'spot': [(5, 70)], 'frame': 'end'}),
                      ('mid', 'middle', 1, {'spot': [(5, 70)], 'frame': 'mid'}),
                      ('tail', 'tail', 1, {'spot': [(76, LINES)]})],
                crumbs=[(1, 'Long')], brief='long', head='A long stop', text='Short lead text.',
                side=side_for(base), part=(1, 1), narr='The value, the middle and the tail')
    values = dict(META=dict(narration_note='FIXTURE', head_comment='synthetic', title='Fit',
                            sources=['synthetic pinned source'], legend_chap='Legend', pr='synthetic'),
                  WRAP=dict(terms='nevermatch', ids='', plain=[]),
                  COMMITS=[(1, head[:8], 'today', 'long body', '', 1)], COMMIT_CH={1: 2},
                  CHAPTERS=['Model', 'Main path', 'Check'],
                  HL={1: dict(where='intro', chapter=1, narr='Model'),
                      2: dict(where='outro', chapter=3, narr='Check', static=True)},
                  HL_DECK=str(root / 'previous'), HL_OVERRIDE={},
                  OVERVIEW=dict(slide=1, narr='Overview here', cues=[('range', 'overview', 1)],
                                head='Code marks', text='Legend'),
                  LEGEND_SAMPLE=[], STOPS=[stop], FLOW=['long'],
                  CLIPS={n: dict(file='audio/slide-%d.mp3' % n, sha256=digest, status='reused')
                         for n in range(1, 5)})
    write_content(root, values)
    (root / 'cues.json').write_text(json.dumps({'2': [dict(id='range', word='overview', t=0.5)],
                                                '3': [dict(id='lit', word='value', t=1.0),
                                                      dict(id='mid', word='middle', t=2.0),
                                                      dict(id='tail', word='tail', t=3.0)]}))
    build.build(root)
    return root / 'deck.html'


@pytest.fixture
def page(deck):
    chromium = find_headless_chromium()
    assert chromium, 'cached headless Chromium required'
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=str(chromium), headless=True,
                                        args=['--disable-background-networking'])
        try:
            view = browser.new_page(viewport={'width': 1440, 'height': 900})
            view.goto(deck.as_uri() + '#slide-%d' % CODE_SLIDE)
            view.wait_for_function('n => document.getElementById("slide-" + n).classList.contains("on")',
                                   arg=CODE_SLIDE)
            view.wait_for_timeout(200)
            yield view
        finally:
            browser.close()


def test_code_stop_fits_the_window_with_the_default_page_styles(page):
    overflow = page.evaluate(OVERFLOW_JS)
    assert overflow <= 1, 'the code stop must fit the window; page overflows by %spx' % overflow


def test_code_panel_refits_when_the_text_above_it_wraps_to_more_lines(page):
    page.evaluate('''n => { const p = document.querySelector('#slide-' + n + ' .leadtxt p');
                     p.textContent = Array(12).fill('A lead sentence that wraps onto more lines.').join(' '); }''',
                  CODE_SLIDE)
    page.wait_for_timeout(300)
    overflow = page.evaluate(OVERFLOW_JS)
    assert overflow <= 1, 'the code panel must shrink when the lead text grows; page overflows by %spx' % overflow


def test_cue_whose_lit_range_outgrows_the_panel_keeps_its_framed_line_in_view(page):
    page.locator('#slide-%d .cuenext' % CODE_SLIDE).click()
    page.wait_for_timeout(300)
    box = page.evaluate(FRAME_IN_PANEL_JS, CODE_SLIDE)
    assert box['rowTop'] >= box['panelTop'] - 1 and box['rowBottom'] <= box['panelBottom'] + 1, (
        'the framed line must be inside the visible code panel: %r' % box)


def step(page, cues):
    for _ in range(cues):
        page.locator('#slide-%d .cuenext' % CODE_SLIDE).click()
        page.wait_for_timeout(250)


def test_framed_line_in_the_middle_of_a_tall_range_keeps_the_lines_after_it_in_view(page):
    step(page, 2)
    hidden = page.evaluate(ROWS_IN_PANEL_JS, [CODE_SLIDE, 40, 46])
    assert hidden == [], 'the framed line 40 and the six lines after it must show; hidden: %r' % hidden


def test_range_at_the_end_of_the_panel_shows_its_last_line_whole_at_every_panel_height(page):
    step(page, 3)
    cut = {}
    for height in range(900, 924):  # one full 24 px row: every way the panel can end against the rows
        page.set_viewport_size({'width': 1440, 'height': height})
        page.wait_for_timeout(150)
        hidden = page.evaluate(ROWS_IN_PANEL_JS, [CODE_SLIDE, 76, LINES])
        if hidden:
            cut[height] = hidden
    assert cut == {}, 'the lit lines at the end of the code must show whole; window height: hidden lines %r' % cut


def test_lit_range_taller_than_the_panel_fills_the_panel_when_its_frame_is_its_last_line(page):
    step(page, 1)
    seen = page.evaluate('''n => {
      const s = document.getElementById('slide-' + n), panel = s.querySelector('.codepanel').getBoundingClientRect();
      const inside = [...s.querySelectorAll('.codebody .ln[data-line]')].filter(r => {
        const b = r.getBoundingClientRect(); return b.top >= panel.top - 1 && b.bottom <= panel.bottom + 1; });
      return { rows: Math.floor(panel.height / 24), lit: inside.filter(r => +r.dataset.line >= 5 && +r.dataset.line <= 70).length };
    }''', CODE_SLIDE)
    assert seen['lit'] >= seen['rows'] - 2, 'the panel must show lit lines, not code past the range: %r' % seen
