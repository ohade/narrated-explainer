"""Authored high-level targets reuse exact word-cue resolution and preserve picture content."""
from types import SimpleNamespace

import pytest

from narrated_explainer.code_review import cues, hl_slides


def test_high_level_words_join_the_shared_resolver():
    content = SimpleNamespace(HL={1:{'cues':[('enter','First',1),('leave','last',1)]}},
                              OVERVIEW={'slide':3,'cues':[('code','code',1)]}, STOPS=[])
    order = SimpleNamespace(num={('hl',1):1}, code_num=lambda n:n)
    spec = cues.cue_spec(content, order)
    assert spec.get('1') == [('enter','First',1),('leave','last',1)], 'high-level stages need authored word cues'
    assert spec['3'] == [('code','code',1)]
    resolved = cues.resolve({'1':'First then last.', '3':'The code.'}, spec,
                            lambda text: [('First',.2),('then',.7),('last.',1.4)] if text.startswith('First')
                            else [('The',0),('code.',.3)])
    assert [(row['id'],row['t']) for row in resolved['1']] == [('enter',.2),('leave',1.4)]


@pytest.fixture
def bind():
    assert hasattr(hl_slides, 'bind_cues'), 'high-level pictures need exact authored target bindings'
    return hl_slides.bind_cues


def test_only_declared_svg_attributes_change(bind):
    page = '<p>First then last.</p><svg viewBox="0 0 300 80"><rect id="a"/><g id="b"><text>Label</text></g></svg><audio src="data:audio/mpeg;base64,YQ=="></audio>'
    result = bind(page, [('enter','First',1),('leave','last',1)],
                  {'enter':'<rect id="a"/>', 'leave':'<g id="b">'})
    assert 'id="a" data-cue="enter"/>' in result and 'id="b" data-cue="leave">' in result
    assert result.replace(' data-cue="enter"','').replace(' data-cue="leave"','') == page
    assert hl_slides.audio_uris(result) == hl_slides.audio_uris(page)


@pytest.mark.parametrize('page,spec,targets', [
    ('<svg viewBox="0 0 1 1"><rect/></svg>', [('a','word',1)], {'a':'<circle/>'}),
    ('<svg viewBox="0 0 1 1"><rect/><rect/></svg>', [('a','word',1)], {'a':'<rect/>'}),
    ('<rect/><svg viewBox="0 0 1 1"></svg>', [('a','word',1)], {'a':'<rect/>'}),
    ('<svg viewBox="0 0 1 1"><rect/></svg>', [('a','word',1),('a','next',1)], {'a':'<rect/>'}),
    ('<svg viewBox="0 0 1 1"><rect/></svg>', [('a','word',1)], {'other':'<rect/>'}),
])
def test_unbound_ambiguous_and_non_picture_targets_fail(bind, page, spec, targets):
    with pytest.raises(AssertionError):
        bind(page, spec, targets)


def test_cue_controls_are_opt_in_for_reused_slides():
    assert 'has_cues' in hl_slides.slide.__code__.co_varnames, 'authored high-level stages need paused cue controls'
    source = '<section class="slide" id="slide-1" data-slide="1" data-chapter="1"><svg viewBox="0 0 1 1"><rect/></svg><div class="btnrow"><button class="replay">Replay</button></div></section>'
    assert 'cuenext' not in hl_slides.slide(1, source, 1, 1)
    assert 'cuenext' in hl_slides.slide(1, source, 1, 1, has_cues=True)
