"""Net line highlights follow rename hunks; narration needs a real src attribute."""
from pathlib import Path

import pytest

from narrated_explainer.code_review import build, source, verify
from test_deck_portability import git
from test_whole_pr import project


@pytest.mark.parametrize('edit',[False,True])
def test_renamed_destination_marks_only_actual_net_added_lines(tmp_path,edit):
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo,'init','-q')
    lines = ['class Original {']+['  int value%d = %d;' % (n,n) for n in range(1,13)]+['}']
    (repo / 'Original.java').write_text('\n'.join(lines)+'\n')
    git(repo,'add','.')
    git(repo,'commit','-qm','base')
    base = git(repo,'rev-parse','HEAD')
    git(repo,'mv','Original.java','Renamed.java')
    if edit:
        lines[7] = '  int value7 = 99;'
        (repo / 'Renamed.java').write_text('\n'.join(lines)+'\n')
    git(repo,'add','.')
    git(repo,'commit','-qm','rename and optional edit')
    head = git(repo,'rev-parse','HEAD')
    pin = source.Pinned(dict(repository=str(repo),base=base,head=head,commits=[dict(sha=head)]))
    assert pin.range_name_status() == [['M','Renamed.java']]
    assert pin.range_added_lines('Renamed.java') == ([8] if edit else []), 'green strips must follow net rename hunks, not a path-filtered add'


def test_high_level_data_src_cannot_substitute_for_audio_src(project):
    root,_,_ = project
    page = root / 'previous/deck.html'
    page.write_text(page.read_text().replace('<audio src=','<audio data-src=',1))
    with pytest.raises(AssertionError,match='audio|clip'):
        build.build(root)


def test_verification_rejects_audio_with_only_data_src(project):
    root,_,_ = project
    build.build(root)
    page = root / 'deck.html'
    page.write_text(page.read_text().replace('<audio src=','<audio data-src=',1))
    assert verify.run(root) == 1, 'data-src is not a playable embedded audio source'
