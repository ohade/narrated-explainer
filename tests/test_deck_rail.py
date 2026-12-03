"""Deck layout: the controls are tactile icon buttons in a left rail, a slide list sits on the right, the slide takes the rest."""
import pytest
from playwright.sync_api import sync_playwright

from narrated_explainer.browsers import find_headless_chromium
from test_code_panel_fit import CODE_SLIDE, OVERFLOW_JS, make_deck

DESKTOP, WIDE, FULL_HD = (1440, 900), (1600, 1000), (1920, 1080)
SLIDE_CONTROLS = ['.pp', '.replay', '.cueprev', '.cuecount', '.cuenext']
DECK_CONTROLS = ['#prev', '.deckctl .count', '#next', '#narrbtn', '#allbtn', '#listbtn']
NAMES = {'.pp': 'Play narration', '.replay': 'Replay', '.cueprev': 'Previous cue', '.cuenext': 'Next cue',
         '#prev': 'Previous slide', '#next': 'Next slide', '#narrbtn': 'Narration', '#allbtn': 'All slides',
         '#listbtn': 'Slide list'}
LONG = 'A review note long enough to wrap onto several lines of the narrow side column. ' * 4
BOXES_JS = '''sels => sels.map(sel => {
  const el = [...document.querySelectorAll(sel)].find(e => e.getClientRects().length);
  if (!el) return { sel, missing: true };
  const b = el.getBoundingClientRect(), hit = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
  return { sel, left: b.left, right: b.right, top: b.top, bottom: b.bottom, width: b.width, height: b.height,
           onTop: !!hit && (hit === el || el.contains(hit)) };
})'''
BUTTONS_JS = '''sels => sels.map(sel => {
  const el = [...document.querySelectorAll(sel)].find(e => e.getClientRects().length);
  const icons = [...el.querySelectorAll('svg')].filter(s => s.getBoundingClientRect().width >= 18);
  return { sel, name: el.getAttribute('aria-label'), text: el.innerText.trim(), icons: icons.length,
           width: el.getBoundingClientRect().width };
})'''
RECT_JS = 'sel => { const e = document.querySelector(sel); return e && e.getClientRects().length ? e.getBoundingClientRect().toJSON() : null; }'
LIST_JS = '''() => ({
  shown: !!document.querySelector('#slidelist') && document.querySelector('#slidelist').getClientRects().length > 0,
  pressed: document.getElementById('listbtn').getAttribute('aria-pressed'),
  groups: [...document.querySelectorAll('#slidelist .sl-group')].map(g => ({
    chapter: g.querySelector('.sl-ch').textContent.trim(),
    items: [...g.querySelectorAll('[data-goto]')].map(b => +b.dataset.goto) })),
  titles: Object.fromEntries([...document.querySelectorAll('#slidelist [data-goto]')].map(b => [b.dataset.goto, b.querySelector('.sl-t').textContent.trim()])),
  current: [...document.querySelectorAll('#slidelist [aria-current="page"]')].map(b => +b.dataset.goto) })'''
WIDTH_OVERFLOW_JS = '() => document.documentElement.scrollWidth - innerWidth'


@pytest.fixture(scope='module')
def deck(tmp_path_factory):
    """The fit deck, its code stop carrying five long notes, a before/after card at the middle cue, and a late note at the tail cue."""
    def side_for(base):
        notes = [dict(kind='note', at=['lit', 'mid', 'tail'], text=LONG) for _ in range(5)]
        before_after = dict(kind='ba', at=['mid'], before=(base, 'Long.java', [(1, 2)]), after=[(2, 6)], focus_after='mid')
        late = dict(kind='note', at=['tail'], text='The late card, shown only at the tail cue.')
        return notes + [before_after, late]
    return make_deck(tmp_path_factory.mktemp('rail'), side_for)


@pytest.fixture(scope='module')
def browser():
    chromium = find_headless_chromium()
    assert chromium, 'cached headless Chromium required'
    with sync_playwright() as driver:
        launched = driver.chromium.launch(executable_path=str(chromium), headless=True,
                                          args=['--disable-background-networking'])
        try:
            yield launched
        finally:
            launched.close()


def open_deck(browser, deck, size, slide=CODE_SLIDE, **context):
    """A page in a fresh browser context (empty storage) showing one slide."""
    view = browser.new_context(viewport={'width': size[0], 'height': size[1]}, **context).new_page()
    view.goto(deck.as_uri() + '#slide-%d' % slide)
    wait_on(view, slide)
    return view


def wait_on(view, slide):
    view.wait_for_function('n => document.getElementById("slide-" + n).classList.contains("on")', arg=slide)
    view.wait_for_timeout(250)


def step(view, cues):
    for _ in range(cues):
        view.locator('#slide-%d .cuenext' % CODE_SLIDE).click()
        view.wait_for_timeout(250)


def overlapping(boxes):
    return [(a['sel'], b['sel']) for i, a in enumerate(boxes) for b in boxes[i + 1:]
            if a['left'] < b['right'] - 1 and b['left'] < a['right'] - 1 and a['top'] < b['bottom'] - 1 and b['top'] < a['bottom'] - 1]


@pytest.mark.parametrize('size', [DESKTOP, WIDE])
def test_every_control_sits_in_the_left_rail_where_a_click_reaches_it(browser, deck, size):
    view = open_deck(browser, deck, size)
    rail = view.evaluate(RECT_JS, '.deckctl')
    boxes = view.evaluate(BOXES_JS, SLIDE_CONTROLS + DECK_CONTROLS)
    assert [box['sel'] for box in boxes if box.get('missing')] == []
    assert rail['left'] <= 0 and rail['width'] <= 96 and rail['height'] >= size[1] - 1, rail
    outside = [box['sel'] for box in boxes if box['left'] < rail['left'] - 1 or box['right'] > rail['right'] + 1
               or box['top'] < -1 or box['bottom'] > size[1] + 1]
    assert outside == [], (rail, boxes)
    assert [box['sel'] for box in boxes if not box['onTop']] == [], 'every control must be the topmost element at its centre'
    assert overlapping(boxes) == []


def test_rail_buttons_are_icons_that_name_themselves_and_play_is_the_largest(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    buttons = view.evaluate(BUTTONS_JS, list(NAMES))
    assert {b['sel']: b['name'] for b in buttons} == NAMES
    assert [b['sel'] for b in buttons if b['icons'] != 1 or b['text']] == [], buttons
    play = next(b['width'] for b in buttons if b['sel'] == '.pp')
    assert all(play > b['width'] for b in buttons if b['sel'] != '.pp'), buttons


PRESS_TARGET = '#slide-%d .cueprev' % CODE_SLIDE  # at the slide's start Previous cue changes nothing on the page
LOOK_JS = 'sel => { const s = getComputedStyle(document.querySelector(sel)); return [s.boxShadow, s.backgroundColor].join(" | "); }'


def press(view):
    """(px the button moves down while held, px after release, whether its look changes while held)."""
    box = view.locator(PRESS_TARGET).bounding_box()
    resting = view.evaluate(LOOK_JS, PRESS_TARGET)
    view.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    view.mouse.down()
    view.wait_for_timeout(200)
    held, look = view.locator(PRESS_TARGET).bounding_box()['y'] - box['y'], view.evaluate(LOOK_JS, PRESS_TARGET)
    view.mouse.up()
    view.wait_for_timeout(200)
    return round(held), round(view.locator(PRESS_TARGET).bounding_box()['y'] - box['y']), look != resting


def test_a_rail_button_sinks_2_px_while_held_and_rises_on_release(browser, deck):
    assert press(open_deck(browser, deck, DESKTOP)) == (2, 0, True)


def test_with_reduced_motion_a_held_button_stays_put_but_still_looks_pressed(browser, deck):
    assert press(open_deck(browser, deck, DESKTOP, reduced_motion='reduce')) == (0, 0, True)


def test_a_toggle_that_is_on_stays_pressed_down(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    top = lambda: view.locator('#narrbtn').bounding_box()['y']  # noqa: E731
    on = top()
    view.evaluate('() => document.getElementById("narrbtn").setAttribute("aria-pressed", "false")')
    view.wait_for_timeout(200)
    assert round(on - top()) == 2, (on, top())


def test_the_slide_starts_at_the_top_of_the_window_without_a_header_band(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    chap = view.evaluate(RECT_JS, '#slide-%d .chap' % CODE_SLIDE)
    assert chap['top'] <= 48, chap


def test_with_the_list_closed_the_slide_takes_the_whole_width_beside_the_rail(browser, deck):
    view = open_deck(browser, deck, FULL_HD)
    if view.evaluate(LIST_JS)['shown']:
        view.click('#listbtn')
        view.wait_for_timeout(250)
    rail, main = view.evaluate(RECT_JS, '.deckctl'), view.evaluate(RECT_JS, '#slides')
    assert main['left'] >= rail['right'] and main['right'] >= FULL_HD[0] - 64, (rail, main)


def test_the_open_list_sits_beside_the_slide_without_covering_it(browser, deck):
    view = open_deck(browser, deck, FULL_HD)
    main, listed = view.evaluate(RECT_JS, '#slides'), view.evaluate(RECT_JS, '#slidelist')
    assert listed and main['right'] <= listed['left'] + 1 and listed['right'] <= FULL_HD[0] + 1, (main, listed)


@pytest.mark.parametrize('size, shown', [(DESKTOP, False), (WIDE, True)])
def test_the_slide_list_opens_by_default_only_on_windows_1600_px_wide_or_more(browser, deck, size, shown):
    seen = open_deck(browser, deck, size).evaluate(LIST_JS)
    assert (seen['shown'], seen['pressed']) == (shown, str(shown).lower()), seen


def test_the_slide_list_groups_every_slide_by_chapter_and_marks_the_current_one(browser, deck):
    seen = open_deck(browser, deck, WIDE).evaluate(LIST_JS)
    assert seen['groups'] == [{'chapter': 'Model', 'items': [1]}, {'chapter': 'Main path', 'items': [2, 3]},
                              {'chapter': 'Check', 'items': [4]}], seen
    assert (seen['titles']['2'], seen['titles']['3']) == ('Code marks', 'A long stop'), seen
    assert seen['current'] == [CODE_SLIDE], seen


def test_a_click_in_the_slide_list_shows_that_slide(browser, deck):
    view = open_deck(browser, deck, WIDE)
    view.click('#slidelist [data-goto="2"]')
    wait_on(view, 2)
    assert view.evaluate(LIST_JS)['current'] == [2]


@pytest.mark.parametrize('size', [DESKTOP, WIDE])
def test_the_slide_list_remembers_the_readers_choice_after_a_reload(browser, deck, size):
    view = open_deck(browser, deck, size)
    before = view.evaluate(LIST_JS)['shown']
    view.click('#listbtn')
    view.reload()
    wait_on(view, CODE_SLIDE)
    seen = view.evaluate(LIST_JS)
    assert (seen['shown'], seen['pressed']) == (not before, str(not before).lower()), seen


@pytest.mark.parametrize('size', [DESKTOP, WIDE])
@pytest.mark.parametrize('toggle', [False, True])
def test_no_slide_overflows_the_window_with_the_list_open_or_closed(browser, deck, size, toggle):
    view = open_deck(browser, deck, size, slide=1)
    if toggle:
        view.click('#listbtn')
    over = {}
    for slide in range(1, 5):
        view.evaluate('n => { location.hash = "#slide-" + n; }', slide)
        wait_on(view, slide)
        sideways, down = view.evaluate(WIDTH_OVERFLOW_JS), view.evaluate(OVERFLOW_JS)
        if sideways > 0 or down > 1:
            over[slide] = (sideways, down)
    assert over == {}, 'slide: (sideways, downward) overflow in px %r' % over


def test_a_card_shown_at_a_later_cue_scrolls_into_view_and_the_page_does_not_grow(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    step(view, 3)
    side = view.evaluate(RECT_JS, '#slide-%d .side' % CODE_SLIDE)
    late = view.evaluate(RECT_JS, '#slide-%d .side .sd-item[data-at="tail"]' % CODE_SLIDE)
    assert late and late['top'] >= side['top'] - 1 and late['bottom'] <= side['bottom'] + 1, (side, late)
    assert view.evaluate(OVERFLOW_JS) <= 1


def test_a_before_after_card_takes_the_place_of_the_file_tree(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    step(view, 1)
    tree = view.evaluate('n => getComputedStyle(document.querySelector("#slide-" + n + " .ftree")).visibility', CODE_SLIDE)
    assert tree == 'visible'
    step(view, 1)
    tree = view.evaluate('n => getComputedStyle(document.querySelector("#slide-" + n + " .ftree")).visibility', CODE_SLIDE)
    side = view.evaluate(RECT_JS, '#slide-%d .side' % CODE_SLIDE)
    assert view.evaluate(RECT_JS, '#slide-%d .sd-ba' % CODE_SLIDE), 'the before/after card shows at the middle cue'
    assert (tree, side['width'] >= 500) == ('hidden', True), (tree, side)
    assert view.evaluate(OVERFLOW_JS) <= 1 and view.evaluate(WIDTH_OVERFLOW_JS) <= 0



COUNTER_JS = '''n => { const c = document.querySelector('#slide-' + n + ' .cuecount');
  return [c.innerText, Math.round(c.getBoundingClientRect().height / parseFloat(getComputedStyle(c).lineHeight))]; }'''


def test_the_rail_cue_counter_breaks_into_two_whole_lines(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    assert view.evaluate(COUNTER_JS, CODE_SLIDE) == ['start\n3 cues', 2]
    step(view, 1)
    assert view.evaluate(COUNTER_JS, CODE_SLIDE) == ['cue 1\nof 3', 2]


ALL_MODE_OVERFLOW_JS = '''() => {
  const widest = [...document.querySelectorAll('.btnrow .key')].reduce((a, k) =>
    !a || k.getBoundingClientRect().right > a.getBoundingClientRect().right ? k : a, null);
  const atRest = document.documentElement.scrollWidth - innerWidth;
  return { atRest, rightmost: widest && widest.getAttribute('aria-label') };
}'''


@pytest.mark.parametrize('size', [DESKTOP, WIDE])
def test_all_slides_mode_never_scrolls_sideways_even_while_a_key_shows_its_name(browser, deck, size):
    view = open_deck(browser, deck, size)
    if view.evaluate(LIST_JS)['shown']:
        view.click('#listbtn')
    view.click('#allbtn')
    view.wait_for_timeout(250)
    seen = view.evaluate(ALL_MODE_OVERFLOW_JS)
    rightmost = view.locator('.btnrow .key[aria-label="%s"]' % seen['rightmost']).last
    rightmost.scroll_into_view_if_needed()
    rightmost.hover()
    view.wait_for_timeout(250)
    assert (seen['atRest'], view.evaluate(WIDTH_OVERFLOW_JS)) == (0, 0), seen


def test_printing_uses_the_whole_page_width_with_the_list_open(browser, deck):
    view = open_deck(browser, deck, WIDE)
    assert view.evaluate(LIST_JS)['shown']
    view.emulate_media(media='print')
    page = view.evaluate('() => { const s = getComputedStyle(document.querySelector(".page")); return [s.paddingLeft, s.paddingRight]; }')
    assert page == ['0px', '0px'], page


TEXT_SIZES_JS = '''() => [...document.querySelectorAll('.deckctl *, .slide.on .btnrow *, #slidelist *')]
  .filter(e => e.getClientRects().length && [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()))
  .map(e => [e.className || e.tagName, e.textContent.trim().slice(0, 20), parseFloat(getComputedStyle(e).fontSize)])
  .filter(([, , px]) => px < 15)'''


def test_no_text_in_the_rail_or_the_slide_list_is_smaller_than_15_px(browser, deck):
    view = open_deck(browser, deck, WIDE)
    assert view.evaluate(TEXT_SIZES_JS) == []
    names = view.evaluate('''() => [...document.querySelectorAll('.key')].filter(k => k.getClientRects().length)
      .map(k => parseFloat(getComputedStyle(k, '::after').fontSize)).filter(px => px < 15)''')
    assert names == [], 'key names on hover must be at least 15 px'


FOCUS_JS = '''() => { const a = document.activeElement, s = a && a.closest('.slide');
  return [s ? +s.dataset.slide : null, a && a.closest('.btnrow') ? [...a.classList].filter(c => c !== 'key')[0] : a && a.tagName]; }'''


def test_a_slide_change_keeps_keyboard_focus_on_the_same_rail_key(browser, deck):
    view = open_deck(browser, deck, DESKTOP)
    view.focus('#slide-%d .cuenext' % CODE_SLIDE)
    view.keyboard.press('ArrowLeft')
    wait_on(view, CODE_SLIDE - 1)
    assert view.evaluate(FOCUS_JS) == [CODE_SLIDE - 1, 'cuenext']
    view.keyboard.press('ArrowRight')
    wait_on(view, CODE_SLIDE)
    view.keyboard.press('ArrowRight')
    wait_on(view, CODE_SLIDE + 1)
    assert view.evaluate(FOCUS_JS) == [CODE_SLIDE + 1, 'pp'], 'a slide without that key falls back to play or pause'


# The page's AudioContext becomes an offline recorder, so a test can measure the click it would play.
RECORDER_JS = '''window.__made = 0; window.__rec = null;
window.AudioContext = function () {
  window.__made++;
  const ctx = new OfflineAudioContext(1, 44100, 44100);
  ctx.resume = () => Promise.resolve();
  window.__rec = ctx;
  return ctx;
};'''
RENDER_JS = '''async () => {
  if (!window.__rec) return { made: window.__made, peak: 0, span: 0 };
  const d = (await window.__rec.startRendering()).getChannelData(0);
  let peak = 0, last = -1;
  for (let i = 0; i < d.length; i++) { const v = Math.abs(d[i]); if (v > peak) peak = v; if (v > 0.001) last = i; }
  return { made: window.__made, peak: Math.round(peak * 1000) / 1000, span: Math.round((last + 1) / 44.1) / 1000 };
}'''


def open_recording(browser, deck, slide=CODE_SLIDE):
    view = browser.new_context(viewport={'width': DESKTOP[0], 'height': DESKTOP[1]}).new_page()
    view.add_init_script(RECORDER_JS)
    view.goto(deck.as_uri() + '#slide-%d' % slide)
    wait_on(view, slide)
    return view


def hold_and_release(view, selector):
    box = view.locator(selector).bounding_box()
    view.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    view.mouse.down()
    view.mouse.up()
    view.wait_for_timeout(100)


def test_nothing_sounds_before_the_reader_presses_a_key(browser, deck):
    assert open_recording(browser, deck).evaluate(RENDER_JS) == {'made': 0, 'peak': 0, 'span': 0}


def test_pressing_a_key_plays_one_soft_short_click(browser, deck):
    view = open_recording(browser, deck)
    hold_and_release(view, '#slide-%d .cueprev' % CODE_SLIDE)
    heard = view.evaluate(RENDER_JS)
    assert heard['made'] == 1 and 0.02 < heard['peak'] <= 0.2 and 0 < heard['span'] <= 0.08, heard


def test_a_key_pressed_from_the_keyboard_clicks_too(browser, deck):
    view = open_recording(browser, deck)
    view.focus('#slide-%d .cueprev' % CODE_SLIDE)
    view.keyboard.press('Enter')
    view.wait_for_timeout(100)
    assert view.evaluate(RENDER_JS)['peak'] > 0.02


def test_a_disabled_key_stays_silent(browser, deck):
    view = open_recording(browser, deck, slide=1)
    assert view.evaluate('() => document.getElementById("prev").disabled')
    hold_and_release(view, '#prev')
    assert view.evaluate(RENDER_JS)['peak'] == 0
