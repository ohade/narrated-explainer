"""By-commit or authored whole-PR slide order for the code-review profile.

Rule: shared opening slides, then for every commit in the frozen commit list its high-level slides
and then its code stops, then the shared closing slides. Data in, order out; no deck imports.
  hl      {high-level slide number: {'where': 'intro' | 'outro' | commit number, 'chapter': int}}
  stops   [{'slide': code-stop number, 'commit': commit number}, ...] in authoring order
  commits number of commits in the frozen list
  legend  True when the code-deck legend slide (overview, number 1) opens the walk, after the intro
  mode/flow whole-pr uses authored stable stop IDs after all intro scenes, before static outros
"""


class Order:
    def __init__(self, hl, stops, commits, legend=True, *, mode='by-commit', flow=None):
        self.mode = mode
        self.stop_ids = {st['id']: st['slide'] for st in stops if st.get('id')}
        if mode == 'whole-pr':
            self.items = self.whole_pr_items(hl, stops, flow, legend)
            self.num = {src: i + 1 for i, src in enumerate(self.items)}
            self.total = len(self.items)
            return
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

    def stop_num(self, identity):
        """Number an authored stable stop ID in this walk."""
        return self.code_num(self.stop_ids[identity])

    def whole_pr_items(self, hl, stops, flow, legend):
        ids = [st.get('id') for st in stops]
        if not all(isinstance(identity, str) and identity for identity in ids) or len(set(ids)) != len(ids):
            raise ValueError('whole-pr stops need unique nonempty stop IDs')
        if not flow or len(flow) != len(set(flow)) or set(flow) != set(ids):
            raise ValueError('whole-pr flow must name every stop ID exactly once')
        if len({st['slide'] for st in stops}) != len(stops) or any(st['slide'] == 1 for st in stops):
            raise ValueError('whole-pr stop slide numbers must be unique and exclude the legend')
        for st in stops:
            if not st.get('section') or not st.get('role'):
                raise ValueError('whole-pr stop needs an authored section and role')
            if any(link not in self.stop_ids for link in st.get('links', [])):
                raise ValueError('whole-pr stop has a dangling flow link')
        for scene in hl.values():
            if scene['where'] not in ('intro', 'outro'):
                raise ValueError('whole-pr animation position must precede the code flow')
            if scene['where'] == 'outro' and not scene.get('static'):
                raise ValueError('whole-pr animation cannot follow code; outro must be static')
        if not any(scene['where'] == 'intro' for scene in hl.values()):
            raise ValueError('whole-pr flow needs its final-behavior animation before code')
        items = [('hl', n) for n in hl if hl[n]['where'] == 'intro']
        if legend:
            items.append(('ov', 1))
        items += [('cs', self.stop_ids[identity]) for identity in flow]
        return items + [('hl', n) for n in hl if hl[n]['where'] == 'outro']
