"""Templates must scale marks from supplied values and use spoken cues."""
import re
import unittest


class Cue:
    def w(self, sentence, word):
        if sentence != 0 or word != "twelve":
            raise AssertionError("template did not use the supplied spoken cue")
        return 2

    def e(self, sentence):
        return 6


class TemplateFixtures(unittest.TestCase):
    def test_bar_variants_scale_and_only_display_supplied_text(self):
        from narrated_explainer.report_video.templates import bars
        for variant in ("single", "range", "stacked", "ranked"):
            with self.subTest(variant=variant):
                data = {"variant": variant, "max": 24, "items": [
                    {"label": "Supplied label", "value": 12, "low": 6, "high": 12, "text": "Supplied value"}]}
                parts = bars("s01", data, [{"sentence": 0, "word": "twelve"}])
                svg = parts["svg"]()
                tracks, _, _ = parts["motion"](Cue())
                self.assertIn('width="275' if variant == "range" else 'width="550', svg)
                if variant == "range":
                    self.assertIn('x="355', svg)
                text = re.findall(r'<text\b[^>]*>(.*?)</text>', svg)
                self.assertEqual(set(text), {"Supplied label", "Supplied value"})
                self.assertTrue(any(t["p"] == "sx" and t["k"][0][0] == 2 and t["k"][-1][0] == 6 for t in tracks))
                self.assertFalse(any(t["p"] == "s" for t in tracks), "generic pops are not paced reveals")

    def test_grid_shows_exact_fraction(self):
        from narrated_explainer.report_video.templates import unit_grid
        parts = unit_grid("s02", {"total": 100, "active": 12, "label": "Supplied label", "text": "Supplied value"},
                          [{"sentence": 0, "word": "twelve"}])
        svg = parts["svg"]()
        self.assertEqual(svg.count('data-unit="'), 100)
        self.assertEqual(svg.count('data-active="true"'), 12)
        tracks, _, _ = parts["motion"](Cue())
        self.assertEqual(min(t["k"][0][0] for t in tracks), 2)
        self.assertEqual(max(t["k"][-1][0] for t in tracks), 6)

    def test_timeline_and_gantt_share_the_supplied_scale(self):
        from narrated_explainer.report_video.templates import time_axis
        for variant in ("timeline", "gantt"):
            parts = time_axis("s03", {"variant": variant, "start": 0, "end": 24, "items": [
                {"start": 6, "end": 18, "label": "Supplied label", "text": "Supplied value"}]},
                [{"sentence": 0, "word": "twelve"}])
            self.assertIn('width="550', parts["svg"]())
            tracks, _, _ = parts["motion"](Cue())
            self.assertTrue(any(t["p"] == "sx" and t["k"][0][0] == 2 for t in tracks))


if __name__ == "__main__":
    unittest.main()
