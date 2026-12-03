"""Tab-indented source dedents and hangs like space-indented source."""
from narrated_explainer.code_review.render import dedent


def test_tab_indented_rows_lose_their_common_indent_and_keep_relative_indent_as_spaces():
    rows = [(1, '\t\tif (ready) {'), (2, '\t\t\tServiceLocator.get().lifecycleManager().beginRequest();'),
            (3, ''), (4, '\t\t}')]
    assert dedent(rows) == [(1, 'if (ready) {'),
                            (2, '    ServiceLocator.get().lifecycleManager().beginRequest();'),
                            (3, ''), (4, '}')]


def test_panel_check_accepts_tab_indented_code_shown_with_tabs_as_spaces(tmp_path):
    from narrated_explainer.code_review import verify
    from test_deck_portability import git
    source = 'class Service {\n\tvoid handle() {\n\t\tif (ready) {\n\t\t\tstart();\n\t\t}\n\t}\n}\n'
    (tmp_path / 'Service.java').write_text(source)
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'tabs')
    head = git(tmp_path, 'rev-parse', 'HEAD')
    shown = dedent([(n, line) for n, line in enumerate(source.split('\n')[2:5], 3)])
    assert verify.check_panel(str(tmp_path), head, 'Service.java', shown, [(3, 5)]) == []

    wrong = [(3, 'if (ready) {'), (4, '    begin();'), (5, '}')]
    assert verify.check_panel(str(tmp_path), head, 'Service.java', wrong, [(3, 5)]) != [], 'a changed token must still fail'


def test_long_call_chain_offers_a_line_break_after_each_dot_and_keeps_its_text():
    import re
    from narrated_explainer.code_review.render import Deck
    src = 'ServiceLocator.get().lifecycleManager().endRequest();'
    shown = Deck.__new__(Deck).render_src(src, 'java', [])  # render_src reads no deck state
    assert shown.count('.<wbr>') == 3, 'each dot in the chain must allow a wrap after it: %s' % shown
    assert re.sub(r'<[^>]+>', '', shown) == src
