"""Resolved word cues use the canonical spelling required by deck verification."""
from narrated_explainer.code_review import cues


def test_resolved_words_are_normalized_without_changing_identity_or_time():
    actual = cues.resolve({'1':'First, then Order.'},
                          {'1':[('enter','First,',1),('choose','Order',1)]},
                          lambda text:[('First,',.125),('then',.7),('Order.',1.235)])
    assert actual['1'] == [{'id':'enter','word':'first','t':.125},
                           {'id':'choose','word':'order','t':1.235}], 'resolved words must match the verifier canonical cue contract'
