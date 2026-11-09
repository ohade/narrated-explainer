"""Optional adapter: reuse built high-level slides from an earlier deck, English only.

Used only when a content file lists high-level slides (content.HL) and names their source deck
(content.HL_DECK, a path in the per-PR data, never in this library). Each <section> is taken from
that deck's deck.html as it is, then:
  - every element with data-lang="he" is removed and data-lang="en" attributes are dropped;
  - its button row becomes the shared control row (one set of controls for the whole deck);
  - id / data-slide get the deck number, class "hl" scopes its own look, data-hl keeps its source number.
Pictures (inline SVG), text, motion markup and the audio data URI stay byte for byte (asserted).
Named overrides (content.HL_OVERRIDE) replace exactly one sentence and one clip of one slide; the
pictures stay asserted unchanged, so a picture that must change needs its own named scene instead.
"""
import base64
import os
import re

from ..deck import shell

HE_EL = re.compile(r'<(p|h1|h2|h3|span|ul|li|div|summary)\b[^>]*\bdata-lang="he"[^>]*>.*?</\1>\n?', re.S)
BTNROW = re.compile(r'<div class="btnrow">.*?</div>', re.S)


def ctl_row(replay):
    return shell.ctl_row(has_cues=False, replay=replay)


def source_sections(hl_deck, numbers):
    raw = open(os.path.join(hl_deck, 'deck.html'), encoding='utf-8').read()
    out = {}
    for m in re.finditer(r'<section class="slide[^"]*" id="slide-(\d+)".*?</section>', raw, re.S):
        out[int(m.group(1))] = m.group(0)
    assert sorted(out) == sorted(numbers), sorted(out)
    return out


def english(sec):
    sec = HE_EL.sub('', sec)
    assert 'data-lang="he"' not in sec and not re.search('[֐-׿]', sec), 'Hebrew left'
    return sec.replace(' data-lang="en"', '')


def slide(n, sec, num, chapter):
    head = re.match(r'<section class="slide( on)?" id="slide-%d" data-slide="%d" data-chapter="(\d)">' % (n, n), sec)
    assert head and int(head.group(2)) == chapter, n
    body = english(sec[head.end():])
    rows = BTNROW.findall(body)
    assert len(rows) == 1, (n, len(rows))
    body = body.replace(rows[0], ctl_row('replay' in rows[0]))
    return ('<!-- ===================== Slide %d: high-level slide %d ===================== -->\n'
            '<section class="slide hl%s" id="slide-%d" data-slide="%d" data-chapter="%s" data-hl="%d">%s\n') % (
        num, n, head.group(1) or '', num, num, head.group(2), n, body)


def svgs(html):
    return re.findall(r'<svg viewBox=.*?</svg>', html, re.S)


def audio_uris(html):
    return re.findall(r'data:audio/mpeg;base64,[A-Za-z0-9+/=]+', html)


def override(html, o, mp3_path):
    """One named override: swap the one sentence and the clip of that slide only."""
    assert html.count(o['html_old']) == 1, 'override sentence not found once'
    html = html.replace(o['html_old'], o['html_new'])
    uris = audio_uris(html)
    assert len(uris) == 1, uris
    return html.replace(uris[0], 'data:audio/mpeg;base64,' + base64.b64encode(open(mp3_path, 'rb').read()).decode())


def all_slides(pr_dir, content, order):
    src = source_sections(content.HL_DECK, list(content.HL))
    out = {}
    for n, sec in src.items():
        num = order.num[('hl', n)]
        html = slide(n, sec, num, content.HL[n]['chapter'])
        assert svgs(html) == svgs(sec), 'picture changed on HL slide %d' % n
        assert audio_uris(html) == audio_uris(sec), 'audio changed on HL slide %d' % n
        if n in content.HL_OVERRIDE:  # only the named slides; the checks above ran first on the unchanged body
            html = override(html, content.HL_OVERRIDE[n], os.path.join(pr_dir, 'audio', 'slide-%d.mp3' % num))
            assert svgs(html) == svgs(sec), 'picture changed on overridden HL slide %d' % n
        out[n] = html
    return out
