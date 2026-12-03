"""Render a code-review deck from a per-PR folder: one page shell, one set of controls, English only.

Deck = report tokens + report base + storyboard kit + deck chrome (assets/) + Dracula code panels
     + the changed-files tree (Bitbucket layout, Dracula colours) + the rail with the code stops.
Code text comes byte for byte from <pr>/code/*.txt (written by source.py from `git show <sha>:<path>`).
No PR-specific constant lives here: titles, sources, vocabulary and legend text come from content.py.
"""
import base64
import copy
import html as _h
import json
import os
import re

from . import hl
from .source import name_for
from ..deck import shell
from ..deck.shell import asset, sub1, code_css, motion_css, build_css, build_js, ctl_row

esc = lambda s: _h.escape(s, quote=False)
SLIDE_REF = re.compile(r'\b([Ss]lide )(\d+)\b')
SYM = {'ok': '✓', 'no': '✕', 'na': '–', 'info': '→'}

GLYPH = {'M': '<path d="M10.6 2.4a1.2 1.2 0 0 1 1.7 0l1.3 1.3a1.2 1.2 0 0 1 0 1.7L6.1 12.9l-3.4.8.8-3.4z"/>',
         'A': '<path d="M7 3h2v4h4v2H9v4H7V9H3V7h4z"/>',
         'D': '<path d="M3 7h10v2H3z"/>'}
WORD = {'M': 'modified', 'A': 'added', 'D': 'deleted'}


def added_key(panel, label):
    """The key that explains the green added-line strips in a code panel."""
    if 'class="ln add' not in panel:
        return ''
    return '<span class="addkey"><i aria-hidden="true">+</i> %s</span>' % label
FOLDER = '<svg class="ft-ic" viewBox="0 0 16 16" aria-hidden="true" focusable="false"><path d="M1.5 3h4.6l1.6 1.7h6.8V13h-13z"/></svg>'


# ---------------------------------------------------------------- text wrapping: technical terms in <bdi class="tech">
def make_wrap(vocab):
    """vocab: {'terms': regex of words, 'ids': regex of extra identifiers or '', 'plain': set of identifier-looking terms shown as plain terms}."""
    ids = (vocab.get('ids') or '')
    token_re = re.compile(
        r"\{\{(?P<raw>.+?)\}\}|\[\[(?P<man>.+?)\]\]"
        r"|(?P<id>" + (ids + '|' if ids else '') +
        r"\b(?=[A-Za-z0-9]*[A-Z0-9])(?=[A-Za-z]*[a-z][A-Za-z0-9]*[A-Z0-9]|[A-Za-z]+[0-9])[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*"
        r"|\b(?=[0-9]*[a-f])[0-9a-f]{8}\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7}\b|\b\d{6,}\b|\b[45]\d\d\b)"
        r"|\b(?P<term>" + vocab['terms'] + r")\b")
    plain = set(vocab.get('plain', ()))

    def wrap(s):
        s = _h.escape(s, quote=False)

        def rep(m):
            if m.group('raw') is not None:
                return m.group('raw')
            if m.group('man') is not None:
                return '<bdi class="tech">%s</bdi>' % m.group('man')
            if m.group('id') is not None:
                t = m.group('id')
                if t in plain:
                    return '<bdi class="tech">%s</bdi>' % t
                return '<bdi class="tech id">%s</bdi>' % t
            return '<bdi class="tech">%s</bdi>' % m.group('term')
        return token_re.sub(rep, s)
    return wrap


class Deck:
    rail_label = 'Chapters, with the code stops of each commit'

    def __init__(self, pr_dir, content, order, tree):
        self.dir = os.path.abspath(pr_dir) + '/'
        self.c = content
        self.o = order
        self.tree = tree
        self.wrap = make_wrap(content.WRAP)
        self.added = json.load(open(self.dir + 'build/added.json'))
        self.by_slide = {st['slide']: st for st in content.STOPS}
        self.n_commits = len(content.COMMITS)

    # ------------------------------------------------------------ small helpers
    def el(self, tag, text, cls=''):
        return '<%s%s>%s</%s>' % (tag, (' class="%s"' % cls) if cls else '', self.wrap(text), tag)

    def b64(self, n):
        return base64.b64encode(open(self.dir + 'audio/slide-%d.mp3' % n, 'rb').read()).decode()

    def read_code(self, sha, path, ranges):
        rows = []
        for ln in open(self.dir + 'code/' + name_for(sha, path, ranges), encoding='utf-8').read().split('\n'):
            if ln == '':
                continue
            no, src = ln.split('\t', 1)
            rows.append((int(no), src))
        return rows

    def remap_text(self, s):
        """Code-deck slide numbers in side cards point at deck slide numbers."""
        return SLIDE_REF.sub(lambda m: m.group(1) + str(self.o.code_num(int(m.group(2)))), s)

    def remapped(self, st):
        st = copy.deepcopy(st)
        for k in ('brief', 'head', 'text'):
            st[k] = self.remap_text(st[k])
        if st.get('label'):
            st['label'] = (st['label'][0], self.remap_text(st['label'][1]))
        for item in st['side']:
            for k in ('text', 'title'):
                if k in item:
                    item[k] = self.remap_text(item[k])
        return st

    # ------------------------------------------------------------ code panel
    def render_src(self, src, lang, anchors):
        """anchors: [(start, end, open_tag)], properly nested. Syntax spans never cross an anchor edge."""
        segs = hl.segments(src, lang)
        bounds = sorted(set([0, len(src)] + [b for s, e, _ in segs for b in (s, e)] + [b for s, e, _ in anchors for b in (s, e)]))
        cls_at = {}
        for s, e, c in segs:
            for b in bounds:
                if s <= b < e:
                    cls_at[b] = c
        out, stack = [], []
        for p, q in zip(bounds, bounds[1:]):
            while stack and stack[-1] <= p:
                out.append('</i>')
                stack.pop()
            for s, e, tag in sorted([a for a in anchors if a[0] == p], key=lambda a: -(a[1] - a[0])):
                assert not stack or e <= stack[-1], 'anchors not nested: %r' % src
                out.append(tag)
                stack.append(e)
            c = cls_at.get(p, 'p')
            t = esc(src[p:q])
            if c == 'p':  # a long call chain wraps after a dot, never inside a name
                t = t.replace('.', '.<wbr>')
            out.append(t if c in ('ws', 'id', 'p') else '<span class="t-%s">%s</span>' % (c, t))
        while stack:
            out.append('</i>')
            stack.pop()
        return ''.join(out)

    def code_rows(self, rows, lang, added, anchors_by_line, lanes, named, cls_extra=''):
        out = []
        for no, src in rows:
            if no in lanes:
                out.append('<div class="lane" aria-hidden="true"></div>')
            anchors = [(s, e, tag) for s, e, tag in anchors_by_line.get(no, [])]
            hang = len(src) - len(src.lstrip(' ')) + 4
            cls = 'ln' + (' add' if no in added else '') + (' named' if no in named else '') + cls_extra
            out.append('<div class="%s" data-line="%d"><span class="gut">%d</span><span class="src" style="--hang:%d">%s</span></div>' % (
                cls, no, no, hang, self.render_src(src, lang, anchors)))
        return out

    def panel(self, st):
        lang = st.get('lang', 'java')
        rows = dedent(self.read_code(st['sha'], st['path'], st['ranges']))
        srcs = dict(rows)
        added = set(self.added['%s:%s' % (st['sha'], st['path'])])
        fname = os.path.basename(st['path'])
        anchors_by_line = {}
        for name, (line, text, occ) in st['a'].items():
            s, e = find(srcs[line], text, occ)
            anchors_by_line.setdefault(line, []).append((s, e, '<i class="ax" id="%s" data-a="%s">' % (aid(st, name), aid(st, name))))
        for line, text in st.get('addtok', {}).items():
            s, e = find(srcs[line], text, 1)
            anchors_by_line.setdefault(line, []).append((s, e, '<i class="addtok">'))
        named, lanes = set(), set()
        for _, _, _, t in st['cues']:
            named |= cue_lines(st, t)
            if t.get('arrow'):
                lanes.add(st['a'][t['arrow']][0])
        starts = sorted(st['crumbs'])
        out = ['<div class="codewrap" data-path="%s">' % _h.escape(st['path']),
               '<div class="codepanel" tabindex="0" role="region" aria-label="Source code, %s at %s">' % (fname, st['sha']),
               '<div class="codebody">']
        cur, prev_no = None, None
        range_starts = {a for a, _ in st['ranges']}
        for no, src in rows:
            if prev_no is not None and no in range_starts:
                if cur is not None:
                    out.append('</div>')
                    cur = None
                out.append('<div class="ln gapline" aria-hidden="true"><span class="gut"></span><span class="src">⋯</span></div>')
            crumb = '%s › %s' % (fname, [c for a, c in starts if a <= no][-1] if any(a <= no for a, _ in starts) else starts[0][1])
            if crumb != cur:
                if cur is not None:
                    out.append('</div>')
                out.append('<div class="fn" data-crumb="%s">' % _h.escape(crumb))
                cur = crumb
            out.extend(self.code_rows([(no, src)], lang, added, anchors_by_line, lanes, named))
            prev_no = no
        if cur is not None:
            out.append('</div>')
        out.append('</div>\n</div>')
        out.append('<svg class="ov" aria-hidden="true" focusable="false"><g class="mk"></g></svg>')
        out.append('</div>')
        first_crumb = '%s › %s' % (fname, starts[0][1])
        return '\n'.join(out), first_crumb

    def ba_card(self, st, item):
        lang = st.get('lang', 'java')
        bsha, bpath, branges = item['before']
        before = self.read_code(bsha, bpath, branges)
        main = dict(self.read_code(st['sha'], st['path'], st['ranges']))
        after = [(no, main[no]) for a, b in item['after'] for no in range(a, b + 1)]
        both = dedent(before + after)
        bd, ad = both[:len(before)], both[len(before):]
        brow = self.code_rows(bd, lang, set(), {}, set(), {n for n, _ in bd}, ' del')
        arow = self.code_rows(ad, lang, {n for n, _ in ad}, {}, set(), {n for n, _ in ad})
        return ('<div class="sd-item sd-ba" data-at="%s" data-after-from="%s" hidden>'
                '<p class="ba-l">BEFORE · %s</p><div class="ba-code">%s</div>'
                '<p class="ba-l ba-after">AFTER · %s</p><div class="ba-code ba-a">%s</div></div>') % (
            ' '.join(item['at']), item['focus_after'], bsha, ''.join(brow), st['sha'], ''.join(arow))

    def side(self, st):
        out = ['<aside class="side" aria-label="Review notes">', self.el('p', st['brief'], 'sd-brief')]
        if st.get('label'):
            out.append('<p class="sd-label"><b>%s</b> %s</p>' % (esc(st['label'][0]), self.wrap(st['label'][1])))
        for item in st['side']:
            at = ' '.join(item['at'])
            k = item['kind']
            if k == 'note':
                out.append('<div class="sd-item sd-note" data-at="%s" hidden>%s</div>' % (at, self.wrap(item['text'])))
            elif k == 'route':
                out.append('<div class="sd-item sd-route" data-at="%s" hidden><span class="rt-k">call</span> %s</div>' % (at, esc(item['text'])))
            elif k == 'res':
                out.append('<div class="sd-item sd-res" data-at="%s" hidden><span class="sym %s">%s</span><span>%s</span></div>' % (
                    at, item['sym'], SYM[item['sym']], self.wrap(item['text'])))
            elif k == 'vals':
                lis = ''.join('<li><span class="sym %s">%s</span><span class="k">%s</span><span class="v %s">%s</span></li>' % (
                    s, SYM[s], esc(a), s, esc(b)) for a, b, s in item['rows'])
                out.append('<div class="sd-item sd-vals" data-at="%s" hidden><p class="sd-vt">%s</p><ul>%s</ul></div>' % (at, esc(item['title']), lis))
            elif k == 'rule':
                lis = ''.join('<li data-from="%s"><span class="k">%s</span></li>' % (c, esc(t)) for c, t in item['rows'])
                out.append('<div class="sd-item sd-rule" data-at="%s" hidden><p class="sd-vt">%s</p><ol>%s</ol></div>' % (at, esc(item['title']), lis))
            elif k == 'ba':
                out.append(self.ba_card(st, item))
        out.append('</aside>')
        return '\n'.join(out)

    def chap(self, st):
        n, sha, tm, what, _, parts = self.c.COMMITS[st['commit'] - 1]
        part = (' · part %d of %d' % st['part']) if st['part'][1] > 1 else ''
        return 'Commit %d of %d · %s · %s%s' % (n, self.n_commits, sha, tm, part)

    # ------------------------------------------------------------ changed-files tree (Bitbucket layout)
    def tree_html(self, sha, path=None):
        pr = self.tree['pr']
        mine = {p: s for s, p in self.tree['commits'][sha]}
        out = ['<nav class="ftree" aria-label="Changed files in PR %s. Bold: files commit %s touched.">' % (self.c.META['pr'], sha),
               '<p class="ft-h">Changed files <b>%d</b></p>' % len(pr),
               '<p class="ft-sub">bold: in <code>%s</code></p>' % sha,
               '<div class="ft-scroll"><ul class="ft-list">']
        for row in tree_rows(tree_nodes(pr)):
            if row[0] == 'd':
                _, lv, name, full, sub = row
                live = any(p in mine for p in files_under(sub))
                out.append('<li class="ft-row ft-dir%s" style="--lv:%d" title="%s/">%s<span class="ft-nm">%s</span></li>' % (
                    '' if live else ' ft-dim', lv, _h.escape(full), FOLDER, esc(name)))
            else:
                _, lv, name, status, path = row
                on = path in mine
                out.append('<li class="ft-row ft-file %s" style="--lv:%d" data-path="%s" data-badge="%s" title="%s">%s<span class="ft-nm">%s</span></li>' % (
                    'ft-on' if on else 'ft-dim', lv, _h.escape(path), mine[path] if on else status, _h.escape(path),
                    badge(mine[path] if on else status, on), esc(name)))
        out.append('</ul></div></nav>')
        return '\n'.join(out)

    # ------------------------------------------------------------ slides
    def stop_metadata(self, st):
        return dict(chapter=self.c.COMMIT_CH[st['commit']],
                    attrs='data-commit="%d" data-code="%d"' % (st['commit'], st['slide']),
                    added='added in '+st['sha'])

    def code_slide(self, st0):
        st = self.remapped(st0)
        n = self.o.num[('cs', st['slide'])]
        p, crumb0 = self.panel(st)
        meta = self.stop_metadata(st)
        return '\n'.join([
            '<!-- ===================== Slide %d: code stop %d, %s ===================== -->' % (n, st['slide'], st['sha']),
            '<section class="slide cs" id="slide-%d" data-slide="%d" data-chapter="%d" %s>' % (
                n, n, meta['chapter'], meta['attrs']),
            '<audio preload="auto" src="data:audio/mpeg;base64,%s"></audio>' % self.b64(n),
            self.el('p', self.chap(st), 'chap'),
            self.el('h2', st['head']),
            '<div class="leadrow">\n<div class="leadtxt">%s</div>\n%s\n</div>' % (self.el('p', st['text']), ctl_row()),
            '<div class="codecols">',
            self.tree_html(st['sha'], st['path']),
            '<div class="codemain">',
            '<div class="crumbrow"><span class="crumbtxt">%s</span><span class="chip">%s</span>%s</div>' % (
                esc(crumb0), st['sha'], added_key(p, meta['added'])),
            p,
            '</div>',
            self.side(st),
            '</div>\n</section>\n'])

    def legend_slide(self):
        """The code deck's overview, kept only for its legend of the code marks and of the tree."""
        o = self.c.OVERVIEW
        n = self.o.num[('ov', 1)]
        legend = ('<ul class="legend">'
                  '<li data-cue="c2"><span class="lg lg-add"><i>+</i>line</span><span>Green strip and tint: a line this commit added.</span></li>'
                  '<li data-cue="c3"><span class="lg lg-mark"><svg viewBox="0 0 46 26" aria-hidden="true"><path class="lg-ar" d="M40 3 L19 15" fill="none"/>'
                  '<path class="lg-ah" d="M14.6 18.2 L20.8 11.9 L23.4 16.4 Z"/></svg><b>token</b></span>'
                  '<span>Red arrow or red frame: the code the voice names now.</span></li>'
                  '<li data-cue="c3"><span class="lg lg-spot">statement</span><span>Lit line with a cyan bar: the statement being explained.</span></li>'
                  '<li data-cue="c4"><span class="lg lg-card">why</span><span>Dark card on the right: why it matters, an example, or a result.</span></li>'
                  '<li data-cue="c5"><span class="lg lg-step">‹ cue ›</span><span>Previous cue and Next cue: step through a slide without the voice.</span></li>'
                  '</ul>')
        rows = []
        for item in self.c.LEGEND_SAMPLE:
            if item[0] == 'dir':
                rows.append('<li class="ft-row ft-dir" style="--lv:0">%s<span class="ft-nm">%s</span></li>' % (FOLDER, item[1]))
            else:
                _, name, status, mine, cur = item
                rows.append('<li class="ft-row ft-file %s%s" style="--lv:1">%s<span class="ft-nm">%s</span></li>' % (
                    'ft-on' if mine else 'ft-dim', ' ft-cur' if cur else '', badge(status, mine), name))
        sample = ('<div class="ftree ft-sample" aria-hidden="true"><div class="ft-scroll"><ul class="ft-list">' + ''.join(rows) +
                  '</ul></div></div>')
        keys = ('<ul class="legend ft-legend">'
                '<li><span class="lg lg-tree">%s</span><span>Changed files, on the left of every code stop: all %d files of the PR, laid out like Bitbucket.</span></li>'
                '<li><span class="lg lg-tree"><b>bold</b></span><span>Bold, full colour: a file the commit of this stop touched. Its badge shows that commit\'s change.</span></li>'
                '<li><span class="lg lg-tree ft-dimkey">grey</span><span>Grey: another file of the PR. Its badge shows the change for the whole PR.</span></li>'
                '<li><span class="lg lg-tree lg-badges">%s%s%s</span><span>Badges: pencil = modified, plus = added, minus = deleted.</span></li>'
                '<li><span class="lg lg-tree lg-cur">file</span><span>Lit row with a purple bar: the file in the code panel now.</span></li>'
                '</ul>') % (FOLDER, len(self.tree['pr']), badge('M', True), badge('A', True), badge('D', True))
        return '\n'.join([
            '<!-- ===================== Slide %d: code-deck overview, legend only ===================== -->' % n,
            '<section class="slide cs lgs" id="slide-%d" data-slide="%d" data-chapter="1" data-code="1">' % (n, n),
            '<audio preload="auto" src="data:audio/mpeg;base64,%s"></audio>' % self.b64(n),
            self.el('p', self.c.META['legend_chap'], 'chap'),
            self.el('h2', o['head']),
            '<div class="leadrow">\n<div class="leadtxt">%s</div>\n%s\n</div>' % (self.el('p', o['text']), ctl_row()),
            '<div class="ovgrid">\n<div class="ovmain">%s</div>\n<div class="ovside">%s%s</div>\n</div>' % (legend, sample, keys),
            '</section>\n'])

    def chapter_of(self, kind, n):
        if kind == 'hl':
            return self.c.HL[n]['chapter']
        if kind == 'ov':
            return 1
        return self.c.COMMIT_CH[self.by_slide[n]['commit']]

    def rail(self):
        first = {}
        for i, (kind, n) in enumerate(self.o.items):
            ch = self.chapter_of(kind, n)
            if ch and ch not in first:
                first[ch] = i + 1
        items = []
        for ch, name in enumerate(self.c.CHAPTERS, 1):
            groups = []
            for c in self.c.COMMITS:
                num, sha = c[0], c[1]
                if self.c.COMMIT_CH.get(num) != ch:
                    continue
                stops = [st for st in self.c.STOPS if st['commit'] == num]
                chips = ''.join('<button type="button" class="rcs" data-goto="%d" title="commit %d · %s · %s · slide %d" aria-label="Code stop: commit %d, %s, part %d of %d, %s, slide %d">%s</button>' % (
                    self.o.num[('cs', st['slide'])], num, sha, os.path.basename(st['path']), self.o.num[('cs', st['slide'])], num, sha, k + 1, len(stops),
                    os.path.basename(st['path']), self.o.num[('cs', st['slide'])], ('%d·%d' % (num, k + 1)) if len(stops) > 1 else str(num)) for k, st in enumerate(stops))
                groups.append('<span class="rc" title="commit %d · %s">%s</span>' % (num, sha, chips))
            stops_html = ('<span class="rstops"><span class="rlab">code</span>%s</span>' % ''.join(groups)) if groups else ''
            items.append('<li><button type="button" class="rch" data-goto="%d" data-ch="%d">%s</button>%s</li>' % (first[ch], ch, esc(name), stops_html))
        return '\n'.join('      ' + i for i in items)

    def cuemap(self):
        m = {}
        for st in self.c.STOPS:
            d = {}
            for cid, word, occ, t in st['cues']:
                d[cid] = {'spot': t.get('spot', []), 'frame': aid(st, t['frame']) if t.get('frame') else None,
                          'arrow': aid(st, t['arrow']) if t.get('arrow') else None}
            m[str(self.o.num[('cs', st['slide'])])] = d
        return m

    # ------------------------------------------------------------ page
    def page(self, hl_slides):
        cues = json.load(open(self.dir + 'cues.json'))
        body = []
        for kind, n in self.o.items:
            body.append(hl_slides[n] if kind == 'hl' else self.legend_slide() if kind == 'ov' else self.code_slide(self.by_slide[n]))
        return shell.page(self.c.META['title'], body, build_css(), build_js(),
                          head_comment=self.c.META['head_comment'], rail=self.rail(),
                          rail_label=self.rail_label,
                          sources=self.c.META['sources'], cues=cues, cue_map=self.cuemap())


# ---------------------------------------------------------------- module-level helpers
def dedent(rows):
    # tabs become 4 spaces first: the common indent and the hanging indent both count spaces
    rows = [(no, s.expandtabs(4)) for no, s in rows]
    ind = min(len(s) - len(s.lstrip(' ')) for _, s in rows if s.strip())
    return [(no, s[ind:] if s.strip() else '') for no, s in rows]


def find(src, text, occ):
    i = -1
    for _ in range(occ):
        i = src.index(text, i + 1)
    return i, i + len(text)


def aid(st, name):
    return '%s-%s-L%d-%s' % (st['sha'], st['slug'], st['a'][name][0], name)


def cue_lines(st, t):
    lines = set()
    for a, b in t.get('spot', []):
        lines.update(range(a, b + 1))
    for k in ('frame', 'arrow'):
        if t.get(k):
            lines.add(st['a'][t[k]][0])
    return lines


def badge(status, mine):
    s = status if status in GLYPH else 'M'
    label = ('%s in this commit' % WORD[s]) if mine else ('not in this commit; %s in the PR' % WORD[s])
    return ('<span class="ft-b b-%s"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">%s</svg>'
            '<span class="sr">%s</span></span>') % (s.lower(), GLYPH[s], label)


def tree_nodes(pr):
    root = {}
    for status, path in pr:
        node = root
        parts = path.split('/')
        for d in parts[:-1]:
            node = node.setdefault(d, {})
        node[parts[-1]] = (status, path)
    return root


def tree_rows(node, lv=0, prefix=''):
    rows = []
    for d in sorted([k for k, v in node.items() if isinstance(v, dict)], key=str.lower):
        name, sub, full = d, node[d], prefix + d
        while len(sub) == 1 and isinstance(next(iter(sub.values())), dict):  # join single-child folder chains
            k = next(iter(sub))
            name, full, sub = name + '/' + k, full + '/' + k, sub[k]
        rows.append(('d', lv, name, full, sub))
        rows += tree_rows(sub, lv + 1, full + '/')
    for f in sorted([k for k, v in node.items() if not isinstance(v, dict)], key=str.lower):
        rows.append(('f', lv, f) + node[f])
    return rows


def files_under(sub):
    out = []
    for v in sub.values():
        out += files_under(v) if isinstance(v, dict) else [v[1]]
    return out
