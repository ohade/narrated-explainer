"""Named bad fixtures for the approved video gates; no local service calls."""
import copy
import json
from pathlib import Path
import tempfile
import unittest


class GateFixtures(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "source.md").write_text("The count is 12. Partner ExampleCo. Date 2026-10-07.\n")
        (self.root / "facts.json").write_text(json.dumps({
            "facts": [{"value": "12", "file": "source.md", "line": 1,
                       "sentence": "The count is 12."}], "names": ["ExampleCo"]}))
        self.ns = {"SCENES": [{"id": "s01", "title": "Count", "sentences": ["The count is 12."],
                              "facts": [("12", "source.md")]}]}
        self.tl = {"duration": 10, "t": [[0, 10]],
                   "scenes": [{"first": 0, "last": 0}],
                   "motion": {"scenes": [{"cam": [], "rest": [0, 0, 1280, 720]}],
                              "tracks": [{"el": "s01-bar", "p": "sx", "k": [[0, 0], [10, 1]]}]}}
        self.stage = '<div class="scene" data-scene="0"><svg><rect id="s01-bar"/><text>12</text></svg></div>'
        self.cues = {"beats": [{"scene": "s01", "sentence": 0, "time": 0, "word": "count"}],
                     "report": ["s01 s0 count: heard count at 0"]}

    def check(self, hearing=1):
        from narrated_explainer.report_video.gates import check_static
        page = self.stage + '<script id="tl" type="application/json">' + json.dumps(self.tl) + '</script>'
        return check_static(self.root, self.ns, page, self.cues, hearing)

    def codes(self):
        return {issue["code"] for issue in self.check()}

    def test_valid_scene_and_constant_setup_are_allowed(self):
        self.assertEqual(self.check(), [])

    def test_unknown_id(self):
        self.tl["motion"]["tracks"][0]["el"] = "missing"
        self.assertIn("unknown_id", self.codes())

    def test_duplicate_id(self):
        self.stage += '<svg><rect id="s01-bar"/></svg>'
        self.assertIn("duplicate_id", self.codes())

    def test_undeclared_number(self):
        self.stage = self.stage.replace('>12<', '>13<')
        self.assertIn("undeclared_number", self.codes())

    def test_source_must_match_whole_value(self):
        self.ns["SCENES"][0]["facts"] = [("2", "source.md")]
        self.assertIn("missing_source_value", self.codes())

    def test_six_seconds_still(self):
        self.tl["motion"]["tracks"][0]["k"] = [[6, 0], [10, 1]]
        self.assertIn("still_stretch", self.codes())

    def test_camera_only_does_not_count_as_motion(self):
        self.tl["motion"]["tracks"] = []
        self.tl["motion"]["scenes"][0]["cam"] = [[0, [0, 0, 1280, 720]], [10, [0, 0, 640, 360]]]
        self.assertIn("motion_share", self.codes())

    def test_actual_change_before_scene_is_rejected(self):
        self.tl["t"] = [[2, 10]]
        self.tl["motion"]["tracks"][0]["k"] = [[0, 0], [10, 1]]
        self.assertIn("early_change", self.codes())

    def test_constant_setup_before_scene_is_allowed(self):
        self.tl["t"] = [[2, 10]]
        self.tl["motion"]["tracks"][0]["k"] = [[0, 0], [2, 0], [10, 1]]
        self.cues["beats"][0]["time"] = 2
        self.assertEqual(self.check(), [])

    def test_low_hearing_match(self):
        self.assertIn("hearing_match", {i["code"] for i in self.check(0.89)})

    def test_each_sentence_needs_its_own_heard_beat(self):
        self.cues["beats"][0]["word"] = "unrelated"
        self.assertIn("missing_sentence_beat", self.codes())

    def test_count_intermediates_and_declared_date_are_not_new_facts(self):
        facts = json.loads((self.root / "facts.json").read_text())
        facts["facts"].append({"value": "2026-10-07", "file": "source.md", "line": 1})
        (self.root / "facts.json").write_text(json.dumps(facts))
        self.ns["SCENES"][0]["facts"].append(("2026-10-07", "source.md"))
        self.stage = self.stage.replace('<text>12</text>', '<text id="s01-count">6</text><text>2026-10-07</text>')
        self.tl["motion"]["tracks"].append({"el": "s01-count", "p": "count", "k": [[0, 0], [10, 12]]})
        self.assertEqual(self.check(), [])

    def test_illustration_prompt_cannot_name_partner(self):
        from narrated_explainer.report_video.facts import validate_prompt
        self.assertTrue(validate_prompt("A locked door for ExampleCo", ["ExampleCo"]))
        self.assertTrue(validate_prompt("A door for CASE-654321", []))
        self.assertEqual(validate_prompt("A watercolor detective desk and locked doors", ["ExampleCo"]), [])


if __name__ == "__main__":
    unittest.main()
