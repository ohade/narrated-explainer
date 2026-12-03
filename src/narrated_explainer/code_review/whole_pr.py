"""Whole-PR presentation: final source, explicit runtime sections and net badges."""
import html

from .render import Deck, FOLDER, GLYPH, WORD, esc, tree_nodes, tree_rows
from ..deck import shell


def pr_badge(status):
    return ('<span class="ft-b b-%s"><svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">%s</svg>'
            '<span class="sr">%s in the PR</span></span>') % (status.lower(), GLYPH[status], WORD[status])


class WholePRDeck(Deck):
    rail_label = 'Runtime sections and final-head code stops'

    def stop_metadata(self, st):
        return dict(chapter=st['chapter'],
                    attrs='data-commit="0" data-code="%d" data-stop="%s"' % (st['slide'], html.escape(st['id'])),
                    added='historical context' if st.get('historical') else 'added in the PR')

    def chap(self, st):
        position = self.c.FLOW.index(st['id']) + 1
        subject = st['historical_label'] if st.get('historical') else 'Final head '+self.tree['head'][:8]
        return '%s · Stop %d of %d · %s · %s' % (st['section'], position, len(self.c.FLOW), st['role'], subject)

    def side(self, st):
        body = super().side(st)
        links = ''.join('<button type="button" class="btn golink" data-stop-link="%s" data-goto="%d">Stop %d · %s</button>' % (
            html.escape(identity), self.o.stop_num(identity), self.c.FLOW.index(identity)+1, esc(identity))
            for identity in st.get('links', []))
        return body.replace('</aside>', '<div class="stoplinks">'+links+'</div></aside>')

    def chapter_of(self, kind, n):
        return self.by_slide[n]['chapter'] if kind == 'cs' else super().chapter_of(kind, n)

    def tree_html(self, sha, path=None):
        pr = self.tree['pr']
        out = ['<nav class="ftree" aria-label="Net changed files in the PR">',
               '<p class="ft-h">Changed files <b>%d</b></p>' % len(pr),
               '<p class="ft-sub">PR <code>%s..%s</code></p>' % (self.tree['base'][:8], self.tree['head'][:8]),
               '<div class="ft-scroll"><ul class="ft-list">']
        for row in tree_rows(tree_nodes(pr)):
            if row[0] == 'd':
                _, level, name, full, _ = row
                out.append('<li class="ft-row ft-dir" style="--lv:%d" title="%s/">%s<span class="ft-nm">%s</span></li>' % (
                    level, html.escape(full), FOLDER, esc(name)))
            else:
                _, level, name, status, filename = row
                out.append('<li class="ft-row ft-file ft-pr" style="--lv:%d" data-path="%s" data-badge="%s" title="%s">%s<span class="ft-nm">%s</span></li>' % (
                    level, html.escape(filename), status, html.escape(filename), pr_badge(status), esc(name)))
        if path not in {filename for _,filename in pr}:
            label = 'Final-head context' if self.tree['head'].startswith(sha) else 'Historical context'
            out.append('<li class="ft-row ft-file ft-context" data-path="%s" data-context-ref="%s">%s · %s at %s</li>' % (
                html.escape(path), html.escape(sha), label, esc(path), esc(sha)))
        out.append('</ul></div></nav>')
        return '\n'.join(out)

    def rail(self):
        first = {}
        for index,(kind,number) in enumerate(self.o.items):
            first.setdefault(self.chapter_of(kind,number), index+1)
        by_id = {stop['id']:stop for stop in self.c.STOPS}
        out = []
        for chapter,name in enumerate(self.c.CHAPTERS,1):
            if chapter not in first:
                continue
            chips = []
            for position,identity in enumerate(self.c.FLOW,1):
                stop = by_id[identity]
                if stop['chapter'] == chapter:
                    chips.append('<button type="button" class="rcs" data-goto="%d" title="%s · %s">%d</button>' % (
                        self.o.stop_num(identity), html.escape(stop['section']), html.escape(identity), position))
            out.append('<li><button type="button" class="rch" data-goto="%d" data-ch="%d">%s</button><span class="rstops">%s</span></li>' % (
                first[chapter],chapter,esc(name),''.join(chips)))
        return '\n'.join(out)

    def legend_slide(self):
        overview = self.c.OVERVIEW
        number = self.o.num[('ov',1)]
        # the legend opens the code review: the rail underlines the chapter of the first stop, not the deck's first chapter
        chapter = next(stop['chapter'] for stop in self.c.STOPS if stop['id'] == self.c.FLOW[0])
        return '\n'.join([
            '<section class="slide cs lgs" id="slide-%d" data-slide="%d" data-chapter="%d" data-code="1">' % (number,number,chapter),
            '<audio preload="auto" src="data:audio/mpeg;base64,%s"></audio>' % self.b64(number),
            self.el('p',self.c.META['legend_chap'],'chap'), self.el('h2',overview['head']),
            '<div class="leadrow"><div class="leadtxt">%s</div>%s</div>' % (self.el('p',overview['text']),shell.ctl_row()),
            '<div class="ovgrid"><div class="ovmain">',
            '<ul class="legend legend-text"><li data-cue="add">Green strip: lines added in the PR.</li>'
            '<li data-cue="arrow">Red arrow or frame: the code the voice names now.</li>'
            '<li data-cue="spot">Cyan bar: the statement being explained.</li>'
            '<li data-cue="card">Side card: why, example or result.</li>'
            '<li data-cue="step">Previous cue and Next cue: step with narration paused.</li>%s</ul>' % ''.join(
                '<li data-cue="%s">%s</li>' % (html.escape(cue), html.escape(text))
                for cue,text in overview.get('legend_extra',[])),
            '<p>The tree shows the net PR comparison. Badges mean modified, added or deleted in the PR. '
            'The purple row follows the current source file.</p></div>',
            '<div class="ovside commits" data-cue="range"><p class="commits-h">Commits, oldest first</p><ol>%s</ol></div></div>' % ''.join(
                '<li><code>%s</code> %s</li>' % (html.escape(sha), html.escape(what))
                for _,sha,_,what,_,_ in self.c.COMMITS),
            '</section>\n'])
