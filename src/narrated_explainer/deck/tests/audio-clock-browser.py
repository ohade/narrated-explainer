"""Exercise a synthetic deck with real local media in cached Chromium."""
import base64
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import wave

from playwright.sync_api import sync_playwright

from narrated_explainer.deck import shell


def silent_wav():
    out = BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(bytes(8000 * 2 * 5))
    return base64.b64encode(out.getvalue()).decode("ascii")


def fixture(with_cues=True):
    clip = silent_wav()
    sections = []
    for number in (1, 2):
        sections.append(f'''<section class="slide hl" data-chapter="{number}">
          <h2>Fixture {number}</h2>
          <svg viewBox="0 0 300 80" width="300" height="80">
            <g class="pulse1" data-cue="first"><rect width="40" height="40" />
              <animateMotion begin="indefinite" dur="1s" path="M0 0 L100 0" />
            </g>
            <g class="flow" data-cue="second"><rect x="100" width="40" height="40" /></g>
            <g data-cue="third"><rect x="200" width="40" height="40" /></g>
          </svg><audio preload="auto" src="data:audio/wav;base64,{clip}"></audio>
          {shell.ctl_row()}</section>''')
    cues = {str(n): [{"id": name, "t": t} for name, t in
                      (("first", 0.5), ("second", 1.5), ("third", 2.5))]
            for n in (1, 2)}
    return shell.page("Clock fixture", sections, shell.build_css(), shell.build_js(),
                      cues=cues if with_cues else {})


def state(page, slide):
    return page.locator(f'.slide:nth-of-type({slide})').evaluate('''s => ({
      active: [...s.querySelectorAll('[data-cue].cue-on')].map(e => e.dataset.cue),
      cue: s.dataset.cueNow || '',
      opacities: [...s.querySelectorAll('[data-cue]')].map(e => getComputedStyle(e).opacity),
      filters: [...s.querySelectorAll('[data-cue]')].map(e => getComputedStyle(e).filter),
      transform: (() => { const m = s.querySelector('[data-cue]').getCTM();
        return [m.a, m.b, m.c, m.d, m.e, m.f]; })(),
      animation: getComputedStyle(s.querySelector('.pulse1')).animationName,
      smilPaused: s.querySelector('svg').animationsPaused(),
      playClass: s.classList.contains('play'),
      paused: s.querySelector('audio').paused
    })''')


def expect_cue(page, slide, expected):
    selector = f'.slide:nth-of-type({slide})'
    page.wait_for_function('''([selector, expected]) => {
      const s = document.querySelector(selector);
      return (s.dataset.cueNow || '') === expected &&
        [...s.querySelectorAll('[data-cue].cue-on')].map(e => e.dataset.cue).join(',') === expected;
    }''', arg=[selector, expected])
    actual = state(page, slide)
    assert actual["active"] == ([expected] if expected else []), actual
    if expected:
        for index, opacity in enumerate(actual["opacities"]):
            value = float(opacity)
            assert value == 1, 'cue emphasis must preserve original picture/label opacity'
            assert (actual['filters'][index] != 'none') == (index == ("first", "second", "third").index(expected)), actual
    else:
        assert all(float(opacity) == 1 for opacity in actual["opacities"]), actual


def seek(page, slide, time, expected):
    audio = page.locator(f'.slide:nth-of-type({slide}) audio')
    audio.evaluate('(a, t) => { a.currentTime = t; }', time)
    page.wait_for_function('''([selector, time]) => {
      const a = document.querySelector(selector); return !a.seeking && Math.abs(a.currentTime - time) < 0.02;
    }''', arg=[f'.slide:nth-of-type({slide}) audio', time])
    expect_cue(page, slide, expected)


def exercise(browser, path, width, height, reduced):
    context = browser.new_context(viewport={"width": width, "height": height},
                                  reduced_motion="reduce" if reduced else "no-preference")
    page = context.new_page()
    page.goto(path.as_uri(), wait_until="load")
    page.wait_for_function("() => Array.from(document.querySelectorAll('audio')).every(a => a.readyState >= 1)")
    initial = state(page, 1)
    assert page.locator('audio').evaluate_all('(aa) => aa.every(a => a.paused)'), "audio autoplayed on load"
    assert not initial["playClass"] and initial["animation"] == "none", f"arrival started CSS motion: {initial}"
    assert initial["smilPaused"], f"arrival left SVG motion running: {initial}"
    expect_cue(page, 1, "")
    for time, cue in ((0, ""), (0.5, "first"), (1.5, "second"), (2.5, "third"), (4, "third"),
                      (2.5, "third"), (1.5, "second"), (0.5, "first"), (0, "")):
        seek(page, 1, time, cue)
    seek(page, 1, 1.5, "second")
    before = state(page, 1)
    page.wait_for_timeout(400)
    after = state(page, 1)
    assert before == after, f"paused slide changed with wall time: {before} -> {after}"
    page.locator('.slide.on audio').evaluate('(a) => { a.playbackRate = 2; }')
    page.wait_for_timeout(400)
    assert state(page, 1) == after, "paused rate change moved cue or painting"
    page.locator('.slide.on .pp').click()
    page.locator('.slide.on audio').evaluate('(a) => { a.playbackRate = 1.5; }')
    page.wait_for_function("() => document.querySelector('.slide.on audio').currentTime >= 2.5")
    expect_cue(page, 1, "third")
    page.locator('.slide.on .pp').click()
    page.locator('.slide.on .replay').click()
    page.wait_for_function("() => document.querySelector('.slide.on audio').currentTime < 0.5")
    expect_cue(page, 1, "")
    page.locator('.slide.on .pp').click()
    assert state(page, 1)["paused"], "replay pause failed"
    page.locator('.slide.on .cuenext').click()
    expect_cue(page, 1, "first")
    page.locator('.slide.on .cuenext').click()
    expect_cue(page, 1, "second")
    page.locator('.slide.on .cueprev').click()
    expect_cue(page, 1, "first")
    assert state(page, 1)["paused"], "cue controls started audio"
    page.locator('#narrbtn').click()
    page.locator('#next').click()
    expect_cue(page, 2, "")
    assert not state(page, 2)["playClass"] and state(page, 2)["smilPaused"], "navigation started motion"
    seek(page, 2, 2.5, "third")
    page.locator('#prev').click()
    expect_cue(page, 1, "")
    assert state(page, 1)["paused"], "navigation started narration when switched off"
    context.close()


def main():
    candidates = sorted((Path.home() / "Library/Caches/ms-playwright").glob(
        "chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell"))
    assert candidates, "cached headless Chromium required"
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        path = Path(directory) / "fixture.html"
        path.write_text(fixture(), encoding="utf-8")
        browser = playwright.chromium.launch(executable_path=str(candidates[-1]), headless=True,
                                             args=["--disable-background-networking"])
        try:
            for width, height in ((1600, 1000), (1440, 900)):
                for reduced in (False, True):
                    exercise(browser, path, width, height, reduced)
            path.write_text(fixture(with_cues=False), encoding="utf-8")
            context = browser.new_context()
            page = context.new_page()
            page.goto(path.as_uri(), wait_until="load")
            initial = state(page, 1)
            assert initial["active"] == [] and all(float(x) == 1 for x in initial["opacities"]), initial
            assert not initial["playClass"] and initial["smilPaused"], initial
            context.close()
        finally:
            browser.close()
    print("synthetic browser media-clock states passed")


if __name__ == "__main__":
    main()
