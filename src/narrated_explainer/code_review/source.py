"""Pinned git reads for the code-review profile.

Every read names a full SHA taken from review.json (base, head, ordered commits, other commits).
A ref that is not pinned there is refused: nothing here reads HEAD, a branch or origin/*.
Writes, from the content file's stops, under the per-PR folder:
  code/<sha8>-<Class>-<ranges>.txt   `<line>\t<source>` rows, byte for byte from `git show <sha>:<path>`
  code/MANIFEST.tsv, code/COMMITS.txt
  build/added.json                   lines each commit added to each shown file (`git show -U0`)
  build/tree-data.json               net changed files of base..head and each commit's name-status
"""
import json
import os
import re
import subprocess


class Pinned:
    def __init__(self, review):
        self.repo = review['repository']
        self.base = review['base']
        self.head = review['head']
        self.commits = [c['sha'] for c in review['commits']]
        self.other = [c['sha'] for c in review.get('other_commits', [])]
        self.shas = [self.base, self.head] + self.commits + self.other

    def full(self, ref):
        hits = {s for s in self.shas if len(ref) >= 7 and s.startswith(ref)}
        if len(hits) != 1:
            raise SystemExit('ref %r is not one of the SHAs pinned in review.json' % ref)
        return hits.pop()

    def git(self, *args):
        return subprocess.run(['git', '-C', self.repo] + list(args), check=True, capture_output=True).stdout.decode('utf-8')

    def lines_at(self, ref, path):
        rows = self.git('show', '%s:%s' % (self.full(ref), path)).split('\n')
        if rows and rows[-1] == '':
            rows.pop()
        return rows

    def added_lines(self, ref, path):
        diff = self.git('show', '-U0', '--format=', self.full(ref), '--', path)
        return added_line_numbers(diff)

    def range_added_lines(self, path):
        paths = [path]
        for row in self.git('diff', '--name-status', '--find-renames', self.base, self.head).splitlines():
            fields = row.split('\t')
            if fields[0].startswith('R') and fields[-1] == path:
                paths = fields[1:]
                break
        # Both old and new paths keep Git's net rename identity and its hunks.
        return added_line_numbers(self.git('diff', '-U0', '--find-renames', self.base, self.head, '--', *paths))

    def commit_name_status(self, ref):
        return name_status(self.git('show', '--name-status', '--format=', self.full(ref)))

    def range_name_status(self):
        return name_status(self.git('diff', '--name-status', self.base, self.head))


def load_review(pr_dir):
    return json.load(open(os.path.join(pr_dir, 'review.json'), encoding='utf-8'))


def added_line_numbers(diff):
    added, new = [], None
    for ln in diff.split('\n'):
        m = re.match(r'@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@', ln)
        if m:
            new = int(m.group(1))
            continue
        if new is None or ln.startswith('+++') or ln.startswith('---'):
            continue
        if ln.startswith('+'):
            added.append(new)
            new += 1
    return added


def validate_whole_pr_stops(pin, stops):
    """Final behavior uses the pinned head; historical exceptions are explicit."""
    for stop in stops:
        sha = pin.full(stop['sha'])
        if stop.get('historical'):
            if not stop.get('historical_label'):
                raise ValueError('historical stop needs an explicit visible historical label')
        elif sha != pin.head:
            raise ValueError('whole-pr stop must use the pinned head')


def name_status(text):
    rows = []
    for ln in text.split('\n'):
        if not ln.strip():
            continue
        parts = ln.split('\t')
        # The tree has M/A/D badges: a rename modifies the destination path;
        # a copy adds it. Keep the same categories for commit and net views.
        status = {'R':'M','C':'A'}.get(parts[0][0], parts[0][0])
        rows.append([status, parts[-1]])
    return rows


def name_for(sha, path, ranges):
    cls = os.path.basename(path).rsplit('.', 1)[0]
    rs = '-'.join(str(a) if a == b else '%d-%d' % (a, b) for a, b in ranges)
    return '%s-%s-%s.txt' % (sha, cls, rs)


def excerpt_rows(pin, ref, path, ranges):
    rows = pin.lines_at(ref, path)
    return [(no, rows[no - 1]) for a, b in ranges for no in range(a, b + 1)]


def write_excerpt(pin, sha, path, ranges, out_dir, manifest):
    out = ['%d\t%s' % (no, text) for no, text in excerpt_rows(pin, sha, path, ranges)]
    name = name_for(sha, path, ranges)
    with open(os.path.join(out_dir, name), 'w', encoding='utf-8') as f:
        f.write('\n'.join(out) + '\n')
    manifest.append((name, sha, path, ';'.join('%d-%d' % r for r in ranges)))


def extract(pin, stops, pr_dir, *, whole_pr=False):
    code_dir, build_dir = os.path.join(pr_dir, 'code'), os.path.join(pr_dir, 'build')
    os.makedirs(code_dir, exist_ok=True)
    os.makedirs(build_dir, exist_ok=True)
    manifest, added, shas = [], {}, set()
    for st in stops:
        write_excerpt(pin, st['sha'], st['path'], st['ranges'], code_dir, manifest)
        if whole_pr:
            marked = [] if st.get('historical') else pin.range_added_lines(st['path'])
        else:
            marked = pin.added_lines(st['sha'], st['path'])
        added['%s:%s' % (st['sha'], st['path'])] = marked
        shas.add(st['sha'])
        for item in st.get('side', []):
            if item['kind'] == 'ba':
                bsha, bpath, branges = item['before']
                write_excerpt(pin, bsha, bpath, branges, code_dir, manifest)
                shas.add(bsha)
    seen, uniq = set(), []
    for row in manifest:
        if row[0] not in seen:
            seen.add(row[0])
            uniq.append(row)
    with open(os.path.join(code_dir, 'MANIFEST.tsv'), 'w') as f:
        f.write('file\tsha\tpath\tranges\n' + ''.join('\t'.join(r) + '\n' for r in uniq))
    with open(os.path.join(code_dir, 'COMMITS.txt'), 'w') as f:
        f.write(''.join(pin.full(s) + '\n' for s in sorted(shas)))
    json.dump(added, open(os.path.join(build_dir, 'added.json'), 'w'), indent=1)
    return [r[0] for r in uniq]


def tree_data(pin, commit_shas):
    """The pinned range's net changed files, and each commit's own name-status (keys: the short SHAs used in the content)."""
    return {'base': pin.base, 'head': pin.head, 'pr': pin.range_name_status(),
            'commits': {s: pin.commit_name_status(s) for s in commit_shas}}


def write_tree_data(pin, commit_shas, pr_dir):
    data = tree_data(pin, commit_shas)
    os.makedirs(os.path.join(pr_dir, 'build'), exist_ok=True)
    json.dump(data, open(os.path.join(pr_dir, 'build', 'tree-data.json'), 'w'), indent=1)
    return data
