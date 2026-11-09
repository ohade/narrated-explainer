"""Paused cue buttons must cross encoded-media timestamp rounding boundaries."""
import base64
from pathlib import Path
import subprocess

from playwright.sync_api import sync_playwright

from narrated_explainer.deck import shell


def test_paused_buttons_reach_decimal_cues_without_skipping_close_next_cue(tmp_path):
    clip = tmp_path / 'clip.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'anullsrc=r=8000:cl=mono', '-t', '18', '-y', str(clip)], check=True)
    encoded = base64.b64encode(clip.read_bytes()).decode('ascii')
    spec = [{'id':'first','t':.5}, {'id':'decimal','t':16.08},
            {'id':'close','t':16.0805}]
    picture = ''.join('<rect data-cue="%s" x="%s" width="40" height="40" />' %
                      (cue['id'], index * 60) for index, cue in enumerate(spec))
    section = ('<section class="slide hl" data-chapter="1"><h2>Decimal word cues</h2>'
               '<svg viewBox="0 0 180 50">%s</svg><audio preload="auto" '
               'src="data:audio/mpeg;base64,%s"></audio>%s</section>') % (
                   picture, encoded, shell.ctl_row())
    page_path = tmp_path / 'deck.html'
    page_path.write_text(shell.page('Cue steps', [section], shell.build_css(),
                                    shell.build_js(), cues={'1':spec}))
    browsers = sorted((Path.home() / 'Library/Caches/ms-playwright').glob(
        'chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell'))
    assert browsers, 'cached headless Chromium required'
    with sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=str(browsers[-1]), headless=True,
                                        args=['--disable-background-networking'])
        try:
            page = browser.new_page()
            page.goto(page_path.as_uri())
            page.wait_for_function('()=>document.querySelector("audio").readyState>=1')
            for button, index in (('cuenext',0), ('cuenext',1), ('cuenext',2),
                                  ('cueprev',1), ('cueprev',0), ('cuenext',1)):
                page.locator('.'+button).click()
                page.wait_for_timeout(100)
                state = page.locator('.slide').evaluate('''s=>({id:s.dataset.cueNow,
                    time:s.querySelector('audio').currentTime, paused:s.querySelector('audio').paused})''')
                assert state['id'] == spec[index]['id'], 'paused cue button must reach its named word stage: %r' % state
                assert state['paused'] and state['time'] >= spec[index]['t'], state
                if index+1 < len(spec):
                    assert state['time'] < spec[index+1]['t'], 'step skipped the next word boundary'
        finally:
            browser.close()
