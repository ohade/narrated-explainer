"""Whole-PR walkthroughs follow an authored final-head runtime flow."""
import base64
import hashlib
import json

import pytest

from narrated_explainer.code_review import build, loader, verify
from test_deck_portability import git


@pytest.fixture(params=[('Runtime.java','Store.java','FlowTest.java'),
                        ('ZStart.java','AStorage.java','BehaviorTest.java')])
def project(tmp_path, request):
    entry, storage, checks = request.param
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo,'init','-q')
    (repo / storage).write_text('class Store {\n  int value = 1;\n}\n')
    git(repo,'add','.')
    git(repo,'commit','-qm','base')
    base = git(repo,'rev-parse','HEAD')
    (repo / storage).write_text('class Store {\n  int value = 2;\n}\n')
    git(repo,'add','.')
    git(repo,'commit','-qm','write path before entry exists')
    first = git(repo,'rev-parse','HEAD')
    (repo / entry).write_text('class Runtime {\n  void enter() { new Store(); }\n}\n')
    (repo / checks).write_text('class FlowTest {\n  void check() { assert true; }\n}\n')
    git(repo,'add','.')
    git(repo,'commit','-qm','runtime entry and tests arrive later')
    head = git(repo,'rev-parse','HEAD')
    root = tmp_path / 'walk'
    root.mkdir()
    (root / 'audio').mkdir()
    clip = b'FIXTURE synthetic encoded-audio placeholder'
    audio_uri = 'data:audio/mpeg;base64,'+base64.b64encode(clip).decode()
    for number in range(1,7):
        (root / 'audio' / ('slide-%d.mp3' % number)).write_bytes(clip)
    (root / 'previous').mkdir()
    (root / 'previous/deck.html').write_text(
        '<section class="slide on" id="slide-1" data-slide="1" data-chapter="1">'
        '<p>Final model</p><svg viewBox="0 0 100 50"><rect width="40" height="40"/></svg>'
        f'<div class="btnrow"><button>Replay</button></div><audio src="{audio_uri}"></audio></section>'
        '<section class="slide" id="slide-2" data-slide="2" data-chapter="4">'
        '<p>Check yourself</p><div class="btnrow"><button>Replay</button></div>'
        f'<audio src="{audio_uri}"></audio></section>')
    review = dict(repository=str(repo),base=base,head=head,mode='whole-pr',
                  commits=[dict(sha=first),dict(sha=head)])
    (root / 'review.json').write_text(json.dumps(review))
    stops = []
    for slide,identity,path,chapter,role,links,commit in (
        (2,'write',storage,2,'write',[],1), (3,'tests',checks,3,'test',[],2),
        (4,'entry',entry,2,'entry',['write'],2)):
        stops.append(dict(slide=slide,id=identity,section='Main path' if chapter==2 else 'Tests',
                          chapter=chapter,role=role,links=links,commit=commit,sha=head[:8],path=path,
                          ranges=[(1,3)],a={},cues=[('word','value',1,{'spot':[(2,2)]})],
                          crumbs=[(1,identity)],brief=identity,head=identity,text='Final value',side=[],
                          part=(1,1),narr='The value at '+identity))
    values = dict(META=dict(narration_note='FIXTURE',head_comment='synthetic',title='Final behavior',
                           sources=['synthetic pinned source'],legend_chap='Legend',pr='synthetic'),
                  WRAP=dict(terms='nevermatch',ids='',plain=[]),COMMITS=[(1,first[:8],'today','write','',1),
                        (2,head[:8],'today','entry','',1)],COMMIT_CH={1:2,2:3},
                  CHAPTERS=['Final behavior','Main path','Tests','Check'],
                  HL={1:dict(where='intro',chapter=1,narr='Final model'),
                      2:dict(where='outro',chapter=4,narr='Check yourself',static=True)},
                  HL_DECK=str(root/'previous'),HL_OVERRIDE={},
                  OVERVIEW=dict(slide=1,narr='Overview here',cues=[('overview','overview',1)],
                                head='Code marks',text='Legend'),LEGEND_SAMPLE=[],STOPS=stops,
                  FLOW=['entry','write','tests'],
                  CLIPS={n:dict(file='audio/slide-%d.mp3'%n,sha256=hashlib.sha256(clip).hexdigest(),status='reused')
                         for n in range(1,7)})
    write_content(root,values)
    (root / 'cues.json').write_text(json.dumps({str(n):[dict(id='overview' if n==2 else 'word',
                 word='overview' if n==2 else 'value',t=0)] for n in (2,3,4,5)}))
    return root,values,review


def write_content(root, values):
    (root / 'content.py').write_text('\n'.join(name+' = '+repr(value) for name,value in values.items())+'\n')


def test_whole_pr_build_uses_flow_instead_of_commit_or_filename_order(project):
    root,values,review = project
    try:
        _,content,order = loader.load_all(root)
    except ValueError as error:
        pytest.fail('whole-pr must support authored final-head flow: '+str(error))
    assert order.items == [('hl',1),('ov',1),('cs',4),('cs',2),('cs',3),('hl',2)]
    assert order.stop_num('entry') == 3 and order.stop_num('write') == 4
    build.build(root)
    raw = (root / 'deck.html').read_text()
    assert raw.index('data-stop="entry"') < raw.index('data-stop="write"') < raw.index('data-stop="tests"')
    assert raw.index('data-hl="1"') < raw.index('data-stop="entry"')
    assert 'data-goto="4"' in raw and 'Stop 1 of 3' in raw
    assert 'this commit' not in raw and 'bold: in' not in raw
    assert 'modified in the PR' in raw and 'added in the PR' in raw
    assert 'Main path' in raw and 'Tests' in raw and raw.count('<audio ') == 6
    assert verify.run(root) == 0


@pytest.mark.parametrize('problem', ['missing-id','duplicate-id','missing-flow','duplicate-flow',
    'dangling-flow','dangling-link','wrong-head','unlabeled-history','animation-after-code'])
def test_whole_pr_rejects_invalid_authoring_before_build(project,problem):
    root,values,review = project
    if problem=='missing-id':
        del values['STOPS'][0]['id']
    elif problem=='duplicate-id':
        values['STOPS'][1]['id'] = 'write'
    elif problem=='missing-flow':
        del values['FLOW']
    elif problem=='duplicate-flow':
        values['FLOW'].append('entry')
    elif problem=='dangling-flow':
        values['FLOW'][0] = 'absent'
    elif problem=='dangling-link':
        values['STOPS'][0]['links'] = ['absent']
    elif problem in ('wrong-head','unlabeled-history'):
        values['STOPS'][0]['sha'] = review['commits'][0]['sha'][:8]
        if problem=='unlabeled-history':
            values['STOPS'][0]['historical'] = True
    else:
        values['HL'][1]['where'] = 1
    write_content(root,values)
    with pytest.raises((ValueError,AssertionError),match='stop|flow|head|histor|animation|position'):
        build.build(root)
    assert not (root / 'deck.html').exists(), 'invalid source must not emit a successful deck'


def test_exceptional_history_requires_pinned_ref_and_visible_label(project):
    root,values,review = project
    values['STOPS'][0].update(sha=review['commits'][0]['sha'][:8],historical=True,
                              historical_label='Historical context: original write')
    write_content(root,values)
    build.build(root)
    raw = (root / 'deck.html').read_text()
    assert 'Historical context: original write' in raw
    assert verify.run(root) == 0


def test_whole_pr_legend_names_every_commit_and_gives_each_row_a_cue(project):
    root,values,review = project
    values['OVERVIEW']['legend_extra'] = [('planned','Planned call stops: unchanged code, an arrow where a call goes.')]
    write_content(root,values)
    build.build(root)
    raw = (root / 'deck.html').read_text()
    legend = raw[raw.index('class="slide cs lgs'):]
    legend = legend[:legend.index('</section>')]
    for _,sha,_,what,_,_ in values['COMMITS']:
        assert '<li><code>%s</code> %s</li>' % (sha,what) in legend, 'legend must name commit %s' % sha
    for cue in ('range','add','arrow','spot','card','step','planned'):
        assert 'data-cue="%s"' % cue in legend, 'legend row for cue %s' % cue
    assert '<li data-cue="planned">Planned call stops: unchanged code, an arrow where a call goes.</li>' in legend
    assert verify.run(root) == 0


def test_whole_pr_legend_belongs_to_the_first_code_stop_chapter(project):
    root,values,review = project
    build.build(root)
    raw = (root / 'deck.html').read_text()
    head = raw[raw.index('<section class="slide cs lgs'):]
    head = head[:head.index('>')]
    first = next(stop for stop in values['STOPS'] if stop['id'] == values['FLOW'][0])
    assert 'data-chapter="%d"' % first['chapter'] in head, 'legend chapter must be the first stop chapter: %s' % head
