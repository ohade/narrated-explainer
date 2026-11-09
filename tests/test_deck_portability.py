"""Synthetic portability checks for the review engine and shared deck frame."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_review_cli_has_public_backend(tmp_path):
    result = subprocess.run([sys.executable, '-c',
                             'from narrated_explainer.cli import main; raise SystemExit(main(["review", "build", ' + repr(str(tmp_path)) + ']))'],
                            text=True, capture_output=True)
    assert 'No module named' not in result.stderr, 'review CLI must have a public backend'


@pytest.fixture
def available():
    if importlib.util.find_spec('narrated_explainer.code_review') is None:
        pytest.skip('public backend not yet present')


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME='test', GIT_AUTHOR_EMAIL='test@example.invalid',
               GIT_COMMITTER_NAME='test', GIT_COMMITTER_EMAIL='test@example.invalid')
    return subprocess.run(['git', '-C', str(repo), '-c', 'commit.gpgsign=false', *args],
                          check=True, capture_output=True, text=True, env=env).stdout.strip()


@pytest.fixture
def project(tmp_path, available):
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    (repo / 'Demo.java').write_text('class Demo {\n  int value = 1;\n}\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'base')
    base = git(repo, 'rev-parse', 'HEAD')
    (repo / 'Demo.java').write_text('class Demo {\n  int value = 2;\n}\n')
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'change')
    head = git(repo, 'rev-parse', 'HEAD')
    deck = tmp_path / 'review'
    deck.mkdir()
    (deck / 'audio').mkdir()
    clip = b'synthetic audio'
    digest = hashlib.sha256(clip).hexdigest()
    for n in range(1, 4):
        (deck / 'audio' / f'slide-{n}.mp3').write_bytes(clip)
    (deck / 'review.json').write_text(json.dumps(dict(repository=str(repo), base=base, head=head,
                                                      commits=[dict(sha=head)])))
    (deck / 'content.py').write_text(f'''META = {{'narration_note':'test', 'head_comment':'fixture', 'title':'Synthetic review', 'sources':['source'], 'legend_chap':'Legend', 'pr':'synthetic'}}
WRAP = {{'terms': 'nevermatch', 'ids': '', 'plain': []}}
COMMITS = [(1, {head[:8]!r}, 'today', 'change', '', 1)]
COMMIT_CH = {{1: 1}}
CHAPTERS = ['Change']
HL = {{1: {{'where': 1, 'chapter': 1, 'narr': 'Animation first'}}}}
HL_DECK = {str(deck / 'previous')!r}
HL_OVERRIDE = {{}}
OVERVIEW = {{'slide': 1, 'narr': 'Overview here', 'cues': [('c1', 'Overview', 1)], 'head': 'Overview', 'text': 'Legend'}}
LEGEND_SAMPLE = []
STOPS = [{{'slide': 2, 'commit': 1, 'sha': {head[:8]!r}, 'path': 'Demo.java', 'ranges': [(1, 3)], 'a': {{}}, 'cues': [('c1', 'value', 1, {{'spot': [(2, 2)]}})], 'crumbs': [(1, 'Demo')], 'brief': 'Change', 'head': 'Code', 'text': 'Value', 'side': [], 'part': (1, 1), 'narr': 'The value changed'}}]
CLIPS = {{n: {{'file': f'audio/slide-{{n}}.mp3', 'sha256': {digest!r}, 'status': 'reused'}} for n in range(1, 4)}}
''')
    (deck / 'previous').mkdir()
    (deck / 'previous' / 'deck.html').write_text('<section class="slide on" id="slide-1" data-slide="1" data-chapter="1"><p>Animation</p><div class="btnrow"><button>Replay</button></div><audio src="data:audio/mpeg;base64,c3ludGhldGljIGF1ZGlv"></audio></section>')
    (deck / 'cues.json').write_text(json.dumps({'1': [{'id': 'c1', 'word': 'overview', 't': 0}],
                                               '3': [{'id': 'c1', 'word': 'value', 't': 0}]}))
    return deck


def test_build_and_check_pinned_synthetic_review(project):
    from narrated_explainer.code_review.build import build
    from narrated_explainer.code_review.verify import run
    build(str(project))
    assert run(str(project)) == 0
    page = (project / 'deck.html').read_text()
    assert page.index('data-hl="1"') < page.index('data-code="2"')
    assert 'data-line="2"' in page and 'value' in page


def test_whole_pr_rejected_and_old_manifest_defaults(project):
    from narrated_explainer.code_review.loader import load_all
    assert load_all(project)[2].total == 3
    manifest = json.loads((project / 'review.json').read_text())
    manifest['mode'] = 'whole-pr'
    (project / 'review.json').write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='whole-pr'):
        load_all(project)


def test_shell_uses_packaged_resources_and_explicit_override(tmp_path, monkeypatch, available):
    from narrated_explainer.deck import shell
    from narrated_explainer.code_review import render
    page = shell.page('Material', ['<section>Story</section>'], shell.build_css(), shell.build_js())
    assert '<title>Material</title>' in page and 'Slide controls' in page
    assert 'id="next"' in page and 'id="narrbtn"' in page and 'id="cues"' in page
    assert 'function' in page and 'Story' in page
    for name in ('report-tokens.css', 'report-base.css', 'storyboard-kit.css'):
        assert shell.resource(name)
        (tmp_path / name).write_text(shell.resource(name))
    monkeypatch.setenv('EXPLAIN_REFERENCES', str(tmp_path))
    assert render.build_css() == shell.build_css()
    (tmp_path / 'report-base.css').unlink()
    with pytest.raises(FileNotFoundError):
        shell.build_css()


def test_wheel_isolated_core_and_cli(tmp_path, project):
    wheel_dir = tmp_path / 'wheel'
    built = subprocess.run(['uv', 'build', '--wheel', '--out-dir', str(wheel_dir)], cwd=ROOT,
                           text=True, capture_output=True)
    assert built.returncode == 0, built.stderr
    envdir = tmp_path / 'venv'
    made = subprocess.run(['uv', 'venv', str(envdir)], text=True, capture_output=True)
    assert made.returncode == 0, made.stderr
    python = envdir / 'bin' / 'python'
    installed = subprocess.run(['uv', 'pip', 'install', '--python', str(python), '--no-deps', str(next(wheel_dir.glob('*.whl')))],
                               text=True, capture_output=True)
    assert installed.returncode == 0, installed.stderr
    home = tmp_path / 'home'
    home.mkdir()
    env = dict(os.environ, HOME=str(home), PYTHONPATH='')
    env.pop('EXPLAIN_REFERENCES', None)
    for action in ('build', 'check'):
        command = [str(python), '-I', '-c', 'from narrated_explainer.cli import main; import sys; sys.exit(main(sys.argv[1:]))',
                   'review', action, str(project)]
        result = subprocess.run(command, cwd=home, env=env, text=True, capture_output=True)
        assert result.returncode == 0, (result.stdout, result.stderr)
    script = 'from narrated_explainer.deck import shell; assert shell.page("Installed", ["<section>ok</section>"], shell.build_css(), shell.build_js()); assert shell.asset("deck.js"); print("installed shell ok")'
    result = subprocess.run([str(python), '-I', '-c', script], cwd=home, env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert 'installed shell ok' in result.stdout


@pytest.fixture
def named_override(tmp_path):
    picture = '<svg viewBox="0 0 100 50" aria-label="ready"><rect width="20"/><text>ready</text></svg>'
    html = '<p>Sentence before.</p>' + picture + '<audio src="data:audio/mpeg;base64,YmVmb3Jl"></audio>'
    clip = tmp_path / 'replacement.mp3'
    clip.write_bytes(b'after')
    change = dict(html_old='Sentence before.', html_new='Sentence after.', svg_swaps=[
        ('aria-label="ready"', 'aria-label="ready when checked"'),
        ('width="20"', 'width="60"'),
        ('<text>ready</text>', '<text>ready when checked</text>')])
    return html, picture, clip, change


def test_named_override_changes_only_declared_svg_and_clip(named_override):
    from narrated_explainer.code_review import hl_slides
    html, picture, clip, change = named_override
    expected = picture
    for old, new in change['svg_swaps']:
        expected = expected.replace(old, new)
    result = hl_slides.override(html, change, clip)
    assert hl_slides.svgs(result) == [expected], 'named SVG fragments must be applied'
    assert '<p>Sentence after.</p>' in result
    assert hl_slides.audio_uris(result) == ['data:audio/mpeg;base64,YWZ0ZXI=']


@pytest.mark.parametrize('old', ['absent', 'ready', '<p>'])
def test_named_override_requires_exact_svg_fragment_once(named_override, old):
    from narrated_explainer.code_review import hl_slides
    html, _picture, clip, change = named_override
    change['svg_swaps'] = [(old, 'replacement')]
    with pytest.raises(AssertionError):
        hl_slides.override(html, change, clip)


def test_named_override_outline_replacements_are_explicit():
    from narrated_explainer.code_review import hl_slides
    apply = getattr(hl_slides, 'override_outline', None)
    assert callable(apply), 'named outline replacements must be supported'
    assert apply('Picture: before. Other.', {42: dict(outline_old='before', outline_new='after')}) == 'Picture: after. Other.'
    assert apply('Unchanged.', {7: dict(html_old='old', html_new='new')}) == 'Unchanged.'
    for text in ['absent', 'before before']:
        with pytest.raises(AssertionError):
            apply(text, {42: dict(outline_old='before', outline_new='after')})
