"""Optional adapter: reuse built high-level slides from an earlier deck, English only.

Used only when a content file lists high-level slides (content.HL) and names their source deck
(content.HL_DECK, a path in the per-PR data, never in this library). Each <section> is taken from
that deck's deck.html as it is, then:
  - every element with data-lang="he" is removed and data-lang="en" attributes are dropped;
  - its button row becomes the shared control row (one set of controls for the whole deck);
  - id / data-slide get the deck number, class "hl" scopes its own look, data-hl keeps its source number.
Pictures (inline SVG), text, motion markup and the audio data URI stay byte for byte (asserted).
Named overrides (content.HL_OVERRIDE) replace exactly one sentence and one clip of one slide.
Optional svg_swaps declare exact picture changes; every other picture byte stays asserted unchanged.
Project builders can apply the matching outline_old/new entries through override_outline.
"""
import base64
from html.parser import HTMLParser
import os
import re

from ..deck import shell

HE_EL = re.compile(r'<(p|h1|h2|h3|span|ul|li|div|summary)\b[^>]*\bdata-lang="he"[^>]*>.*?</\1>\n?', re.S)
BTNROW = re.compile(r'<div class="btnrow">.*?</div>', re.S)


def ctl_row(replay, has_cues=False):
    return shell.ctl_row(has_cues=has_cues, replay=replay)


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


def slide(n, sec, num, chapter, has_cues=False):
    head = re.match(r'<section class="slide( on)?" id="slide-%d" data-slide="%d" data-chapter="(\d)">' % (n, n), sec)
    assert head and int(head.group(2)) == chapter, n
    body = english(sec[head.end():])
    rows = BTNROW.findall(body)
    assert len(rows) == 1, (n, len(rows))
    body = body.replace(rows[0], ctl_row('replay' in rows[0], has_cues))
    return ('<!-- ===================== Slide %d: high-level slide %d ===================== -->\n'
            '<section class="slide hl%s" id="slide-%d" data-slide="%d" data-chapter="%s" data-hl="%d">%s\n') % (
        num, n, head.group(1) or '', num, num, head.group(2), n, body)


def svgs(html):
    return re.findall(r'<svg viewBox=.*?</svg>', html, re.S)


class _AudioSources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag == 'audio':
            self.sources.append(next((value for name,value in attrs if name == 'src'),None))


def audio_sources(markup):
    parser = _AudioSources()
    parser.feed(markup)
    parser.close()
    return parser.sources


def audio_uris(markup):
    return [uri for uri in audio_sources(markup) if isinstance(uri,str)
            and re.fullmatch(r'data:audio/mpeg;base64,[A-Za-z0-9+/=]+',uri)]


def bind_cues(html, cues, targets):
    """Bind authored cue IDs to unique picture tags without changing content."""
    ids = [cue[0] for cue in cues]
    assert len(ids) == len(set(ids)), 'duplicate high-level cue ID'
    assert set(ids) == set(targets), 'high-level cues and targets differ'
    for cue_id in ids:
        assert re.fullmatch(r'[A-Za-z0-9_-]+', cue_id), 'invalid high-level cue ID'
        fragment = targets[cue_id]
        assert re.fullmatch(r'<(?:g|rect|circle|ellipse|path|polygon|polyline|line|text)\b[^<>]*>', fragment), 'target must be one picture tag'
        assert 'data-cue=' not in fragment, 'picture target already has a cue'
        assert html.count(fragment) == 1, 'picture target not found once'
        assert ''.join(svgs(html)).count(fragment) == 1, 'cue target is not inside the picture'
        end = '/>' if fragment.endswith('/>') else '>'
        tagged = fragment[:-len(end)] + ' data-cue="' + cue_id + '"' + end
        html = html.replace(fragment, tagged, 1)
    return html


def swap_svg(html, override):
    """Apply only explicitly named, unique fragments inside the picture."""
    for old, new in override.get('svg_swaps', []):
        assert html.count(old) == 1, 'picture fragment not found once'
        assert ''.join(svgs(html)).count(old) == 1, 'fragment is not inside the picture'
        html = html.replace(old, new)
    return html


def override_outline(text, overrides):
    """Return the authored outline with each declared exact replacement applied."""
    for override in overrides.values():
        if 'outline_old' in override:
            assert text.count(override['outline_old']) == 1, 'outline fragment not found once'
            text = text.replace(override['outline_old'], override['outline_new'])
    return text


def override(html, o, mp3_path):
    """One named override: swap the one sentence and the clip of that slide only."""
    assert html.count(o['html_old']) == 1, 'override sentence not found once'
    html = html.replace(o['html_old'], o['html_new'])
    html = swap_svg(html, o)
    uris = audio_uris(html)
    assert len(uris) == 1, uris
    return html.replace(uris[0], 'data:audio/mpeg;base64,' + base64.b64encode(open(mp3_path, 'rb').read()).decode())


def all_slides(pr_dir, content, order):
    src = source_sections(content.HL_DECK, list(content.HL))
    out = {}
    for n, sec in src.items():
        num = order.num[('hl', n)]
        mp3_path = os.path.join(pr_dir, 'audio', 'slide-%d.mp3' % num)
        data = content.HL[n]
        html = slide(n, sec, num, data['chapter'], has_cues=bool(data.get('cues')))
        assert svgs(html) == svgs(sec), 'picture changed on HL slide %d' % n
        assert audio_uris(html) == audio_uris(sec), 'audio changed on HL slide %d' % n
        if n in content.HL_OVERRIDE:  # only the named slides; the checks above ran first on the unchanged body
            html = override(html, content.HL_OVERRIDE[n], mp3_path)
            expected = svgs(swap_svg(sec, content.HL_OVERRIDE[n]))
            assert svgs(html) == expected, 'picture differs from the named swaps on HL slide %d' % n
        if data.get('cues'):
            html = bind_cues(html, data['cues'], data['targets'])
        expected_audio = 'data:audio/mpeg;base64,' + base64.b64encode(open(mp3_path, 'rb').read()).decode()
        assert audio_sources(html) == [expected_audio], 'high-level audio src must match its numbered clip'
        out[n] = html
    return out
