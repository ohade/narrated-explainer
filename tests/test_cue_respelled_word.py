"""A cue placed on a respelled word takes the time its spoken form starts."""
from narrated_explainer.code_review import cues


def test_a_cue_on_a_respelled_acronym_takes_its_spoken_time():
    resolved = cues.resolve({"1": "Let an A/B test run."}, {"1": [("ab", "A/B", 1)]},
                            lambda text: [("Let", 0.0), ("an", .2), ("A-B", .3), ("test", .6), ("run", .9), (".", 1.1)])
    assert resolved["1"][0]["t"] == .3
