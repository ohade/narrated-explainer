"""Final-head context, rename policy and embedded narration are real boundaries."""
import base64
import json
from pathlib import Path
import re

import pytest

from narrated_explainer.code_review import build, verify
from test_deck_portability import git
from test_whole_pr import project, write_content


def repin(root, values, review, repo):
    head = git(repo,'rev-parse','HEAD')
    review['head'] = head
    review.setdefault('other_commits',[]).append(dict(sha=head))
    for stop in values['STOPS']:
        stop['sha'] = head[:8]
    (root / 'review.json').write_text(json.dumps(review))
    write_content(root,values)


@pytest.mark.parametrize('rename',[False,True])
def test_net_context_and_rename_are_valid_final_head_sources(project,rename):
    root,values,review = project
    repo = Path(review['repository'])
    stop = values['STOPS'][0]
    original = stop['path']
    (repo / original).write_text(git(repo,'show',review['base']+':'+original)+'\n')
    if rename:
        renamed = 'Renamed'+original
        git(repo,'mv',original,renamed)
        stop['path'] = renamed
    git(repo,'add','.')
    git(repo,'commit','-qm','final context or exact rename')
    repin(root,values,review,repo)
    try:
        build.build(root)
    except KeyError as error:
        pytest.fail('a net rename must render through the canonical badge policy: '+str(error))
    raw = (root / 'deck.html').read_text()
    if not rename:
        assert 'Final-head context' in raw and 'Historical context' not in raw
    assert verify.run(root) == 0, 'valid pinned final-head context or rename must verify'


@pytest.mark.parametrize('bad_audio',['missing','different'])
def test_build_rejects_missing_or_wrong_embedded_scene_audio(project,bad_audio):
    root,values,review = project
    source = root / 'previous/deck.html'
    raw = source.read_text()
    replacement = '' if bad_audio=='missing' else '<audio src="data:audio/mpeg;base64,d3Jvbmc="></audio>'
    source.write_text(re.sub(r'<audio\b.*?</audio>',replacement,raw,count=1))
    with pytest.raises(AssertionError,match='audio|clip|narrat'):
        build.build(root)
    assert not (root / 'deck.html').exists()


def test_verifier_binds_embedded_audio_to_numbered_declared_clip(project):
    root,values,review = project
    build.build(root)
    page = root / 'deck.html'
    raw = page.read_text()
    wrong = base64.b64encode(b'wrong clip').decode()
    page.write_text(re.sub(r'data:audio/mpeg;base64,[A-Za-z0-9+/=]+',
                          'data:audio/mpeg;base64,'+wrong,raw,count=1))
    assert verify.run(root) == 1, 'embedded audio identity must be checked against its numbered clip'
