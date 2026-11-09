"""By-commit slide order for the code-review profile (replaces the PR-specific combined.py).

Rule: shared opening slides, then for every commit in the frozen commit list its high-level slides
and then its code stops, then the shared closing slides. Data in, order out; no deck imports.
  hl      {high-level slide number: {'where': 'intro' | 'outro' | commit number, 'chapter': int}}
  stops   [{'slide': code-stop number, 'commit': commit number}, ...] in authoring order
  commits number of commits in the frozen list
  legend  True when the code-deck legend slide (overview, number 1) opens the walk, after the intro
"""


class Order:
    def __init__(self, hl, stops, commits, legend=True):
        for n, h in hl.items():
            w = h['where']
            if w not in ('intro', 'outro') and not (isinstance(w, int) and 1 <= w <= commits):
                raise ValueError('high-level slide %s: bad position %r' % (n, w))
        for st in stops:
            if not 1 <= st['commit'] <= commits:
                raise ValueError('code stop %s: commit %r is not in the frozen list' % (st['slide'], st['commit']))
        items = [('hl', n) for n in sorted(hl) if hl[n]['where'] == 'intro']
        if legend:
            items.append(('ov', 1))
        for c in range(1, commits + 1):
            items += [('hl', n) for n in sorted(hl) if hl[n]['where'] == c]
            items += [('cs', st['slide']) for st in stops if st['commit'] == c]
        items += [('hl', n) for n in sorted(hl) if hl[n]['where'] == 'outro']
        self.items = items
        self.num = {src: i + 1 for i, src in enumerate(items)}
        self.total = len(items)

    def code_num(self, n):
        """Deck slide number of code-deck slide n (1 = the overview kept as the legend)."""
        return self.num[('ov', 1)] if n == 1 else self.num[('cs', n)]
