"""The added-line key appears only on a code panel that shows added lines."""
from narrated_explainer.code_review.render import added_key

ADDED = '<div class="ln add" data-line="7"><span class="gut">7</span><span class="src">x();</span></div>'
PLAIN = '<div class="ln" data-line="7"><span class="gut">7</span><span class="src">x();</span></div>'


def test_a_panel_with_added_lines_keeps_the_key():
    assert "added in the PR" in added_key(ADDED, "added in the PR")


def test_a_panel_without_added_lines_has_no_key():
    assert added_key(PLAIN, "added in the PR") == "", "a planned-call stop must not claim its lines were added"
