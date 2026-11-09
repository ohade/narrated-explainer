"""Red/green tests for scripts/code_review/verify.py (code-review profile, by-commit mode).

Each negative test builds a small git repository and feeds verify.py the data of one displayed
panel, cue list, slide order, tree or audio clip that is wrong in exactly one way. verify.py must
return at least one problem; each positive control must return none.
Run: python3 skills/explain/tests/test_code_review_verify.py
"""
import hashlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import importlib.util
import pytest

if importlib.util.find_spec('narrated_explainer.code_review'):
    from narrated_explainer.code_review import verify
else:
    pytest.skip('public code review package not yet available', allow_module_level=True)

PATH = 'src/main/Foo.java'
V1 = ['package demo;', '', 'class Foo {', '    int a = 1;', '    int b = 2;', '    int c = 3;', '}']
V2 = ['package demo;', '', 'class Foo {', '    int a = 10;', '    int b = 20;', '    int c = 3;', '    int d = 4;', '}']


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')
    return subprocess.run(['git', '-C', repo, '-c', 'commit.gpgsign=false'] + list(args), check=True, capture_output=True, env=env).stdout.decode().strip()


def commit(repo, lines):
    p = Path(repo, PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('\n'.join(lines) + '\n')
    git(repo, 'add', '-A')
    git(repo, 'commit', '-m', 'c')
    return git(repo, 'rev-parse', 'HEAD')


def shown(lines, first, last, drop=4):
    """Rows as a deck displays them: line number plus the git line with `drop` leading spaces removed."""
    return [(n, lines[n - 1][drop:] if lines[n - 1].startswith(' ' * drop) else lines[n - 1]) for n in range(first, last + 1)]


class Repo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = cls.tmp.name
        git(cls.repo, 'init', '-q')
        cls.a = commit(cls.repo, V1)
        cls.b = commit(cls.repo, V2)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class PanelTests(Repo):
    def test_correct_panel_is_accepted(self):
        self.assertEqual(verify.check_panel(self.repo, self.b, PATH, shown(V2, 4, 6), [(4, 6)]), [])

    def test_panel_from_the_wrong_ref_is_rejected(self):
        problems = verify.check_panel(self.repo, self.b, PATH, shown(V1, 4, 6), [(4, 6)])
        self.assertTrue(problems, 'text of the first commit shown as the second commit must be rejected')

    def test_shifted_line_range_is_rejected(self):
        shifted = [(n + 1, text) for n, text in shown(V2, 4, 6)]
        problems = verify.check_panel(self.repo, self.b, PATH, shifted, [(5, 7)])
        self.assertTrue(problems, 'right text under the wrong line numbers must be rejected')

    def test_rows_outside_the_declared_ranges_are_rejected(self):
        problems = verify.check_panel(self.repo, self.b, PATH, shown(V2, 4, 7), [(4, 6)])
        self.assertTrue(problems, 'a displayed line outside the declared ranges must be rejected')

    def test_undeclared_dedent_is_rejected(self):
        wrong = [(n, t.strip()) for n, t in shown(V2, 3, 6, drop=0)]
        self.assertTrue(verify.check_panel(self.repo, self.b, PATH, wrong, [(3, 6)]), 'stripping all indentation is not the declared dedent')


class CueTests(unittest.TestCase):
    NARR = {'1': 'Commit one adds tests only. The test name says it. This is a fake, a fake.'}

    def test_present_anchors_are_accepted(self):
        cues = {'1': [('c1', 'tests', 1), ('c2', 'name', 1), ('c3', 'fake', 2)]}
        self.assertEqual(verify.check_cue_anchors(self.NARR, cues), [])

    def test_anchor_missing_from_narration_is_rejected(self):
        cues = {'1': [('c1', 'tests', 1), ('c2', 'unicorn', 1)]}
        self.assertTrue(verify.check_cue_anchors(self.NARR, cues))

    def test_occurrence_beyond_the_text_is_rejected(self):
        cues = {'1': [('c1', 'tests', 1), ('c2', 'fake', 3)]}
        self.assertTrue(verify.check_cue_anchors(self.NARR, cues))

    def test_anchor_before_the_previous_cue_is_rejected(self):
        cues = {'1': [('c1', 'fake', 1), ('c2', 'tests', 1)]}
        self.assertTrue(verify.check_cue_anchors(self.NARR, cues), 'cues must follow the narration order')

    def test_slide_without_narration_is_rejected(self):
        self.assertTrue(verify.check_cue_anchors(self.NARR, {'2': [('c1', 'tests', 1)]}))


class OrderTests(unittest.TestCase):
    GOOD = [dict(num=1, kind='hl', commit=0), dict(num=2, kind='legend', commit=0),
            dict(num=3, kind='hl', commit=1), dict(num=4, kind='code', commit=1),
            dict(num=5, kind='hl', commit=2), dict(num=6, kind='hl', commit=2), dict(num=7, kind='code', commit=2),
            dict(num=8, kind='hl', commit=0)]

    def test_by_commit_order_is_accepted(self):
        self.assertEqual(verify.check_order(self.GOOD), [])

    def test_code_stop_before_its_commits_high_level_slides_is_rejected(self):
        bad = [dict(s) for s in self.GOOD]
        bad[2], bad[3] = bad[3], bad[2]
        self.assertTrue(verify.check_order(bad))

    def test_commits_out_of_order_are_rejected(self):
        g = self.GOOD
        bad = [dict(s) for s in g[:2] + g[4:7] + g[2:4] + g[7:]]
        self.assertTrue(verify.check_order(bad))

    def test_general_slide_between_commits_is_rejected(self):
        bad = [dict(s) for s in self.GOOD]
        bad.insert(5, dict(num=99, kind='hl', commit=0))
        self.assertTrue(verify.check_order(bad))


class TreeTests(unittest.TestCase):
    PR = {'a/One.java': 'M', 'a/Two.java': 'A', 'b/Three.java': 'M'}
    COMMIT = {'a/Two.java': 'A'}

    def rows(self, **over):
        rows = [dict(path='a/One.java', bold=False, badge='M'), dict(path='a/Two.java', bold=True, badge='A'),
                dict(path='b/Three.java', bold=False, badge='M')]
        for r in rows:
            r.update(over.get(r['path'], {}))
        return rows

    def test_matching_tree_is_accepted(self):
        self.assertEqual(verify.check_tree(self.rows(), self.PR, self.COMMIT), [])

    def test_missing_file_is_rejected(self):
        self.assertTrue(verify.check_tree(self.rows()[:2], self.PR, self.COMMIT))

    def test_wrong_bold_set_is_rejected(self):
        self.assertTrue(verify.check_tree(self.rows(**{'a/One.java': {'bold': True}}), self.PR, self.COMMIT))

    def test_wrong_badge_is_rejected(self):
        self.assertTrue(verify.check_tree(self.rows(**{'b/Three.java': {'badge': 'A'}}), self.PR, self.COMMIT))


class ClipTests(unittest.TestCase):
    def test_clip_identity(self):
        with tempfile.TemporaryDirectory() as d:
            clip, src, other = Path(d, 'slide-1.mp3'), Path(d, 'src.mp3'), Path(d, 'other.mp3')
            clip.write_bytes(b'same'); src.write_bytes(b'same'); other.write_bytes(b'different')
            sha = hashlib.sha256(b'same').hexdigest()
            ok = [dict(slide='1', file='slide-1.mp3', sha256=sha, source=str(src))]
            self.assertEqual(verify.check_clips(ok, d), [])
            self.assertTrue(verify.check_clips([dict(ok[0], source=str(other))], d), 'reused clip must equal its source')
            self.assertTrue(verify.check_clips([dict(ok[0], sha256='0' * 64)], d), 'declared hash must match the file')
            self.assertTrue(verify.check_clips([dict(ok[0], file='missing.mp3')], d), 'missing clip must be rejected')


if __name__ == '__main__':
    unittest.main(verbosity=2)
