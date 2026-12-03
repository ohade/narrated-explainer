"""Deck narration sends the respelled text to the voice, and cue timing aligns it back to the words."""
from types import SimpleNamespace

import pytest

from narrated_explainer.code_review import cues
from narrated_explainer.deck import narration


def test_deck_voice_gets_the_respelled_text(monkeypatch):
    sent = []
    monkeypatch.setattr(narration, "synthesize",
                        lambda text, *settings: sent.append(text) or SimpleNamespace(words=[], wav_path=None))
    narration.speak("Let an A/B test run.", "af_heart", "http://127.0.0.1:8880", 1.0)
    assert sent == ["Let an A-B test run."], "the deck voice must get the same respellings as every other narration"


def test_cues_after_a_number_spoken_as_several_words_keep_their_times():
    resolved = cues.resolve({"1": "It holds 1,024 characters, then stops."},
                            {"1": [("limit", "characters", 1), ("stop", "stops", 1)]},
                            lambda text: [("It", 0.0), ("holds", .2), ("one", .5), ("thousand", .7), ("and", .9),
                                          ("twenty-four", 1.0), ("characters", 1.5), (",", 1.9), ("then", 2.0),
                                          ("stops", 2.3), (".", 2.6)])
    assert [(row["id"], row["t"]) for row in resolved["1"]] == [("limit", 1.5), ("stop", 2.3)]


def test_a_cue_on_a_number_takes_the_time_its_spoken_form_starts():
    resolved = cues.resolve({"1": "It holds 1,024 characters."}, {"1": [("size", "1,024", 1)]},
                            lambda text: [("It", 0.0), ("holds", .2), ("one", .5), ("thousand", .7), ("and", .9),
                                          ("twenty-four", 1.0), ("characters", 1.5), (".", 1.9)])
    assert resolved["1"][0]["t"] == .5


def test_a_cue_after_a_respelled_acronym_keeps_its_time():
    resolved = cues.resolve({"1": "Let an A/B test change one value."}, {"1": [("change", "change", 1)]},
                            lambda text: [("Let", 0.0), ("an", .2), ("A-B", .3), ("test", .6), ("change", .9),
                                          ("one", 1.2), ("value", 1.4), (".", 1.7)])
    assert resolved["1"][0]["t"] == .9


def test_a_plain_cue_word_the_voice_did_not_say_is_still_an_error():
    with pytest.raises(cues.CueError):
        cues.resolve({"1": "The guard blocks it."}, {"1": [("guard", "guard", 1)]},
                     lambda text: [("The", 0.0), ("gate", .2), ("blocks", .5), ("it", .8)])
