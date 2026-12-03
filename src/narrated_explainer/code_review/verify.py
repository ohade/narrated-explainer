#!/usr/bin/env python3
"""Generic checks for a code-review deck. Every git read uses a SHA pinned in review.json.

Library (each returns a list of problem strings; [] means the check holds):
  check_panel(repo, ref, path, rows, ranges=None, indent=None)  a displayed code panel against `git show ref:path`
  check_cue_anchors(narration, cues)   every cue word is in its slide's narration, in order, at its occurrence
  check_order(slides)                  by-commit mode: high-level slides before the commit's code, commits ascending
  check_tree(rows, pr_files, commit_files)  changed-files tree against the pinned range and one commit
  check_clips(clips, root)             audio clips against their declared hash and, when reused, their source bytes
CLI: verify.py <pr-dir>   runs all of them on <pr-dir>/deck.html; exit 1 on any failure.
Playback (pause, seek, replay, navigation, reduced motion) is checked in a browser by cue-check.mjs.
"""
import base64
import binascii
import hashlib
import html
import json
import os
import re
import subprocess
import sys

from . import cues as cue_lib
from . import hl_slides, loader, source


def _git_lines(repo, ref, path):
    proc = subprocess.run(['git', '-C', repo, 'show', '%s:%s' % (ref, path)], capture_output=True)
    if proc.returncode:
        return None
    rows = proc.stdout.decode('utf-8').split('\n')
    if rows and rows[-1] == '':
        rows.pop()
    return rows


def check_panel(repo, ref, path, rows, ranges=None, indent=None):
    """rows: [(line number, displayed text)]. The text must be the git line with only the display dedent removed:
    the common leading-space count of the shown non-blank lines (or `indent` when the panel shares it with another)."""
    git_rows = _git_lines(repo, ref, path)
    if git_rows is None:
        return ['%s: %s does not exist at %s' % (path, path, ref[:8])]
    git_rows = [row.expandtabs(4) for row in git_rows]  # the renderer shows tabs as 4 spaces (render.dedent)
    problems = []
    nos = [n for n, _ in rows]
    if ranges is not None:
        want = [n for a, b in ranges for n in range(a, b + 1)]
        if nos != want:
            problems.append('%s at %s: shown lines %s differ from declared ranges %s' % (path, ref[:8], _spans(nos), _spans(want)))
    bad = [n for n in nos if not 1 <= n <= len(git_rows)]
    if bad:
        return problems + ['%s at %s: lines %s are outside the file (%d lines)' % (path, ref[:8], bad[:5], len(git_rows))]
    k = indent
    if k is None:
        shown = [git_rows[n - 1] for n in nos if git_rows[n - 1].strip()]
        k = min((len(s) - len(s.lstrip(' ')) for s in shown), default=0)
    for n, text in rows:
        line = git_rows[n - 1]
        want = line[k:] if line.strip() else ''
        if text != want:
            problems.append('%s at %s line %d: shown %r, git has %r' % (path, ref[:8], n, text[:60], want[:60]))
            if len(problems) >= 5:
                break
    return problems


def _spans(nos):
    spans, start, prev = [], None, None
    for n in nos:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            spans.append((start, prev))
            start = prev = n
    if start is not None:
        spans.append((start, prev))
    return spans


def check_cue_anchors(narration, cues):
    problems = []
    for slide, spec in cues.items():
        if slide not in narration:
            problems.append('slide %s has cues but no narration' % slide)
            continue
        try:
            cue_lib.locate(narration[slide], spec)
        except cue_lib.CueError as e:
            problems.append('slide %s: %s' % (slide, e))
    return problems


def check_order(slides):
    """slides: [{'num', 'kind': 'hl'|'legend'|'code', 'commit': 0 for opening/closing slides}] in deck order."""
    problems = []
    idx = [i for i, s in enumerate(slides) if s['commit']]
    if idx:
        for i in range(idx[0], idx[-1] + 1):
            if not slides[i]['commit']:
                problems.append('slide %s (no commit) sits between commit slides' % slides[i]['num'])
    prev, code_seen = 0, set()
    for s in slides:
        c = s['commit']
        if not c:
            continue
        if c < prev:
            problems.append('slide %s (commit %d) comes after a slide of commit %d' % (s['num'], c, prev))
        if s['kind'] == 'code':
            code_seen.add(c)
        elif c in code_seen:
            problems.append('slide %s: a high-level slide of commit %d comes after that commit\'s code stop' % (s['num'], c))
        prev = max(prev, c)
    return problems


def check_tree(rows, pr_files, commit_files):
    """rows: [{'path', 'bold', 'badge'}] (optional 'badge_class', 'label'); pr_files / commit_files: {path: status}."""
    problems = []
    paths = {r['path'] for r in rows}
    if len(rows) != len(paths) or paths != set(pr_files):
        problems.append('tree files differ from the pinned range: %s' % sorted(paths ^ set(pr_files))[:4])
    bold = {r['path'] for r in rows if r['bold']}
    if bold != set(commit_files):
        problems.append('bold files %s differ from the commit\'s files %s' % (sorted(bold), sorted(commit_files)))
    words = {'M': 'modified', 'A': 'added', 'D': 'deleted'}
    for r in rows:
        want = commit_files.get(r['path']) if r['bold'] else pr_files.get(r['path'])
        if want is not None and r['badge'] != want:
            problems.append('badge of %s is %s, want %s' % (r['path'].rsplit('/', 1)[-1], r['badge'], want))
        if want is not None and r.get('badge_class') is not None and r['badge_class'] != want.lower():
            problems.append('badge class of %s is %s, want %s' % (r['path'].rsplit('/', 1)[-1], r['badge_class'], want.lower()))
        if want is not None and r.get('label') is not None:
            ok = r['label'].startswith(words[want]) if r['bold'] else r['label'].startswith('not in this commit')
            if not ok:
                problems.append('badge label of %s: %r' % (r['path'].rsplit('/', 1)[-1], r['label']))
    return problems


def check_pr_tree(rows, pr_files):
    """A whole-PR tree has one net badge per path and no commit emphasis."""
    problems = []
    if len(rows) != len(pr_files) or {row['path'] for row in rows} != set(pr_files):
        problems.append('whole-pr tree paths differ from the pinned comparison')
    words = {'M':'modified','A':'added','D':'deleted'}
    for row in rows:
        status = pr_files.get(row['path'])
        if row['row_class'] != 'ft-pr':
            problems.append('whole-pr tree contains commit emphasis')
        if status and (row['badge'] != status or row['badge_class'] != status.lower()
                       or row['label'] != words[status]+' in the PR'):
            problems.append('whole-pr net badge differs for '+row['path'])
    return problems


def check_whole_pr_order(slides, sequence, order):
    problems = []
    if sequence != order.items:
        problems.append('whole-pr slide sequence differs from the authored flow')
    if [slide['num'] for slide in slides] != list(range(1,order.total+1)):
        problems.append('whole-pr slide numbers differ from the authored flow')
    if any(slide['commit'] for slide in slides):
        problems.append('whole-pr order must not carry commit emphasis')
    return problems


def check_whole_pr_stop(attrs, body, stop, order, number):
    problems = []
    identity = re.search(r'data-stop="([^"]+)"',attrs)
    if not identity or html.unescape(identity.group(1)) != stop['id'] or number != order.stop_num(stop['id']):
        problems.append('stable stop identity differs from authored flow')
    if stop.get('historical') and stop['historical_label'] not in _text(body):
        problems.append('historical source label is missing')
    for link in stop.get('links',[]):
        target = 'data-stop-link="%s" data-goto="%d"' % (html.escape(link),order.stop_num(link))
        if target not in body:
            problems.append('stable flow link differs from its numbered target')
    return problems


def check_whole_pr_tree(body, rows, pr_files, pin, stop, panel):
    problems = check_pr_tree(rows,pr_files)
    if '<p class="ft-sub">PR <code>%s..%s</code></p>' % (pin.base[:8],pin.head[:8]) not in body:
        problems.append('whole-pr tree comparison differs from pinned range')
    if panel not in pr_files:
        label = 'Historical context' if stop.get('historical') else 'Final-head context'
        context = 'class="ft-row ft-file ft-context" data-path="%s" data-context-ref="%s">%s' % (
            html.escape(panel),html.escape(stop['sha']),label)
        if context not in body or (not stop.get('historical') and pin.full(stop['sha']) != pin.head):
            problems.append('panel outside net PR files lacks its pinned source context')
    return problems


def _sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def check_clips(clips, root):
    """clips: [{'slide','file','sha256','status': 'reused'|'rerecorded','source','source_sha256'}]; file is relative to root."""
    problems = []
    for c in clips:
        f = os.path.join(root, c['file'])
        if not os.path.exists(f):
            problems.append('slide %s: clip %s is missing' % (c['slide'], c['file']))
            continue
        if _sha(f) != c['sha256']:
            problems.append('slide %s: clip hash differs from the declared one' % c['slide'])
        src = c.get('source')
        if not src:
            continue
        if not os.path.exists(src):
            problems.append('slide %s: source clip %s is missing' % (c['slide'], src))
            continue
        same = open(f, 'rb').read() == open(src, 'rb').read()
        if c.get('status', 'reused') == 'reused' and not same:
            problems.append('slide %s: reused clip differs from its source' % c['slide'])
        if c.get('status') == 'rerecorded' and same:
            problems.append('slide %s: re-recorded clip is identical to the old one' % c['slide'])
        if c.get('source_sha256') and _sha(src) != c['source_sha256']:
            problems.append('slide %s: source clip changed since it was declared' % c['slide'])
    return problems


def check_embedded_clips(sections, clips):
    """Every rendered slide must contain its one declared numbered MP3."""
    problems = []
    for _,number,_,_,body in sections:
        clip = clips.get(int(number))
        sources = hl_slides.audio_sources(body)
        prefix = 'data:audio/mpeg;base64,'
        if not clip or len(sources) != 1 or not isinstance(sources[0],str) or not sources[0].startswith(prefix):
            problems.append('slide %s: expected one embedded audio clip and its declaration' % number)
            continue
        try:
            encoded = base64.b64decode(sources[0][len(prefix):],validate=True)
        except (ValueError,binascii.Error):
            problems.append('slide %s: embedded audio is invalid base64' % number)
            continue
        if hashlib.sha256(encoded).hexdigest() != clip['sha256']:
            problems.append('slide %s: embedded audio differs from its declared numbered clip' % number)
    return problems


# ---------------------------------------------------------------- deck.html reading and the CLI
SECTION = re.compile(r'<section class="slide ([a-z ]+?)(?: on)?" id="slide-(\d+)" data-slide="\d+" data-chapter="(\d)"([^>]*)>(.*?)</section>', re.S)
ROW = re.compile(r'<div class="ln[^"]*" data-line="(\d+)"><span class="gut">(\d+)</span><span class="src"[^>]*>(.*?)</span></div>', re.S)
TREE_ROW = re.compile(r'<li class="ft-row ft-file (ft-on|ft-dim|ft-pr)[^"]*" style="--lv:\d+" data-path="([^"]+)" data-badge="(\w)" title="[^"]+"><span class="ft-b b-(\w)">.*?<span class="sr">([^<]+)</span>', re.S)


def _text(markup):
    return html.unescape(re.sub(r'<[^>]+>', '', markup))


def _rows(markup):
    out = []
    for no, gut, src in ROW.findall(markup):
        if no != gut:
            out.append((-1, 'gutter %s != data-line %s' % (gut, no)))
        else:
            out.append((int(no), _text(src)))
    return out


def run(pr_dir):
    pr_dir = os.path.abspath(pr_dir)
    review, content, order = loader.load_all(pr_dir)
    pin = source.Pinned(review)
    raw = open(os.path.join(pr_dir, 'deck.html'), encoding='utf-8').read()
    results = []

    def report(name, problems, detail=''):
        results.append((name, problems, detail))

    # review.json: the pinned range
    probs = []
    try:
        pin.git('merge-base', '--is-ancestor', pin.base, pin.head)
    except subprocess.CalledProcessError:
        probs.append('base is not an ancestor of head')
    in_range = pin.git('rev-list', '--reverse', '--no-merges', '%s..%s' % (pin.base, pin.head)).split()
    known = pin.commits + pin.other
    probs += ['commit %s of the range is not listed in review.json' % c[:8] for c in in_range if c not in known]
    listed = [c for c in in_range if c in pin.commits]
    if listed != pin.commits:
        probs.append('review.json commits are not in git order')
    if [pin.full(c[1]) for c in content.COMMITS] != pin.commits:
        probs.append('content COMMITS differ from review.json commits')
    report('refs', probs, '%d commits, base %s, head %s' % (len(pin.commits), pin.base[:8], pin.head[:8]))

    secs = SECTION.findall(raw)
    by_stop = {st['slide']: st for st in content.STOPS}
    slides, seq = [], []
    for cls, num, ch, attrs, body in secs:
        c = cls.split()
        if 'hl' in c:
            n = int(re.search(r'data-hl="(\d+)"', attrs).group(1))
            w = content.HL[n]['where']
            slides.append(dict(num=int(num), kind='hl', commit=w if isinstance(w, int) else 0))
            seq.append(('hl', n))
        elif 'lgs' in c:
            slides.append(dict(num=int(num), kind='legend', commit=0))
            seq.append(('ov', 1))
        else:
            n = int(re.search(r'data-code="(\d+)"', attrs).group(1))
            slides.append(dict(num=int(num), kind='code', commit=int(re.search(r'data-commit="(\d+)"', attrs).group(1))))
            seq.append(('cs', n))
    probs = check_whole_pr_order(slides,seq,order) if order.mode == 'whole-pr' else check_order(slides)
    if seq != order.items:
        probs.append('slide sequence differs from the by-commit order of content.py')
    report('order', probs, '%d slides' % len(slides))

    # panels: shown text against git by ref, path and lines
    probs, panels = [], 0
    for cls, num, ch, attrs, body in secs:
        if 'cs' not in cls.split() or 'lgs' in cls.split():
            continue
        st = by_stop[int(re.search(r'data-code="(\d+)"', attrs).group(1))]
        if order.mode == 'whole-pr':
            probs += ['slide %s: %s' % (num,problem) for problem in check_whole_pr_stop(attrs,body,st,order,int(num))]
        path = html.unescape(re.search(r'<div class="codewrap" data-path="([^"]+)"', body).group(1))
        ref = re.search(r'aria-label="Source code, [^"]* at ([0-9a-f]{8})"', body).group(1)
        if path != st['path'] or ref != st['sha']:
            probs.append('slide %s: panel names %s at %s, content says %s at %s' % (num, path, ref, st['path'], st['sha']))
        panel_html = body[body.index('<div class="codepanel"'):body.index('<svg class="ov"')]
        rows = _rows(panel_html)
        if any(n < 0 for n, _ in rows):
            probs.append('slide %s: %s' % (num, [t for n, t in rows if n < 0][0]))
            continue
        probs += ['slide %s: %s' % (num, p) for p in check_panel(pin.repo, pin.full(st['sha']), st['path'], rows, st['ranges'])]
        panels += 1
        for item in st.get('side', []):
            if item['kind'] != 'ba':
                continue
            m = re.search(r'<div class="sd-item sd-ba" data-at="%s".*?(?=<div class="sd-item|</aside>)' % re.escape(' '.join(item['at'])), body, re.S)
            codes = m.group(0).split('<p class="ba-l ba-after">') if m else []
            if len(codes) != 2:
                probs.append('slide %s: before/after card not found' % num)
                continue
            bsha, bpath, branges = item['before']
            before, after = _rows(codes[0]), _rows(codes[1])
            want_after = [n for a, b in item['after'] for n in range(a, b + 1)]
            lines_b = pin.lines_at(bsha, bpath)
            lines_a = pin.lines_at(st['sha'], st['path'])
            shown = [s.expandtabs(4) for s in [lines_b[n - 1] for n, _ in before] + [lines_a[n - 1] for n, _ in after]]
            k = min((len(s) - len(s.lstrip(' ')) for s in shown if s.strip()), default=0)
            probs += ['slide %s before: %s' % (num, p) for p in check_panel(pin.repo, pin.full(bsha), bpath, before, branges, indent=k)]
            probs += ['slide %s after: %s' % (num, p) for p in check_panel(pin.repo, pin.full(st['sha']), st['path'], after, item['after'], indent=k)]
            if [n for n, _ in after] != want_after:
                probs.append('slide %s: after rows differ from the declared lines' % num)
            panels += 1
    report('panels', probs, '%d panels read against git at their refs' % panels)

    # tree
    probs, trees = [], 0
    pr_files = {p: s for s, p in pin.range_name_status()}
    for cls, num, ch, attrs, body in secs:
        if 'cs' not in cls.split() or 'lgs' in cls.split():
            continue
        count = int(re.search(r'<p class="ft-h">Changed files <b>(\d+)</b></p>', body).group(1))
        rows = [dict(path=html.unescape(p), bold=(c == 'ft-on'), row_class=c, badge=b, badge_class=bc, label=lab) for c, p, b, bc, lab in TREE_ROW.findall(body)]
        panel = html.unescape(re.search(r'<div class="codewrap" data-path="([^"]+)"', body).group(1))
        if order.mode == 'whole-pr':
            st = by_stop[int(re.search(r'data-code="(\d+)"',attrs).group(1))]
            problems = check_whole_pr_tree(body,rows,pr_files,pin,st,panel)
        else:
            sha = re.search(r'<p class="ft-sub">bold: in <code>([0-9a-f]{8})</code></p>', body).group(1)
            commit_files = {p: s for s, p in pin.commit_name_status(sha)}
            problems = check_tree(rows, pr_files, commit_files)
            if panel not in {r['path'] for r in rows if r['bold']}:
                problems.append('panel file %s is not a bold row' % panel)
        if count != len(pr_files):
            problems.append('header says %d files, the pinned range has %d' % (count, len(pr_files)))
        probs += ['slide %s: %s' % (num, p) for p in problems]
        trees += 1
    report('tree', probs, '%d trees against %s..%s (%d files)' % (trees, pin.base[:8], pin.head[:8], len(pr_files)))

    # narration and cues
    narration = json.load(open(os.path.join(pr_dir, 'narration.json'), encoding='utf-8'))
    probs = []
    for i, (kind, n) in enumerate(order.items):
        want = content.HL[n]['narr'] if kind == 'hl' else content.OVERVIEW['narr'] if kind == 'ov' else by_stop[n]['narr']
        if narration.get(str(i + 1)) != want:
            probs.append('slide %d: narration.json differs from content.py' % (i + 1))
    spec = cue_lib.cue_spec(content, order)
    probs += check_cue_anchors(narration, spec)
    resolved = json.load(open(os.path.join(pr_dir, 'cues.json'), encoding='utf-8'))
    if sorted(resolved, key=int) != sorted(spec, key=int):
        probs.append('cues.json slides %s differ from content cue slides %s' % (sorted(resolved, key=int), sorted(spec, key=int)))
    for slide, rows in resolved.items():
        want = [(c, cue_lib.norm(w)) for c, w, _ in spec.get(slide, [])]
        if [(r['id'], r['word']) for r in rows] != want:
            probs.append('slide %s: cues.json ids/words are stale against content.py' % slide)
        if [r['t'] for r in rows] != sorted(r['t'] for r in rows):
            probs.append('slide %s: cue times are not ascending' % slide)
    report('cues', probs, '%d slides with cues, anchors found in the narration' % len(spec))

    # clips
    clips = [dict(c, slide=str(m)) for m, c in sorted(content.CLIPS.items())]
    probs = check_clips(clips, pr_dir)
    probs += check_embedded_clips(secs,content.CLIPS)
    if len(clips) != order.total:
        probs.append('%d clips declared for %d slides' % (len(clips), order.total))
    report('clips', probs, '%d clips (%d reused, %d re-recorded)' % (
        len(clips), sum(c['status'] == 'reused' for c in clips), sum(c['status'] == 'rerecorded' for c in clips)))

    probs = ['external reference: %s' % m for m in re.findall(r'(?:src|href)="(https?:[^"]*)"', raw)[:3]]
    report('offline', probs, 'no src/href to http')

    failed = 0
    for name, probs, detail in results:
        print('%s %-7s %s' % ('FAIL' if probs else 'ok  ', name, detail))
        for p in probs[:8]:
            print('       -', p)
        failed += bool(probs)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(run(sys.argv[1]))
