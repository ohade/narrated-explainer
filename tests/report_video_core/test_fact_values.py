"""Collected evidence values must remain valid beside their written units."""
from pathlib import Path
import tempfile
import unittest

from narrated_explainer.report_video.facts import collect, contains_value
from . import test_gates


class FactValueFixtures(unittest.TestCase):
    def test_collected_values_with_units_are_valid_source_evidence(self):
        source = "Transit 9.5ms to 149.5ms. Budget 220ms. Reserve 25ms. Left 55ms.\n"
        expected = {"9.5", "149.5", "220", "25", "55"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "source.md").write_text(source)
            collected = {row["value"] for row in collect(root)["facts"]}
            self.assertEqual(collected, expected)
            for value in expected:
                with self.subTest(value=value):
                    self.assertTrue(contains_value(source, value),
                                    f"collected value {value} must match its source beside ms")

    def test_unit_value_passes_the_real_static_evidence_gate(self):
        fixture = test_gates.GateFixtures("test_valid_scene_and_constant_setup_are_allowed")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        (fixture.root / "source.md").write_text("The count is 55ms.\n")
        collect(fixture.root)
        fixture.ns["SCENES"][0]["sentences"] = ["The count is 55ms."]
        fixture.ns["SCENES"][0]["facts"] = [("55", "source.md")]
        fixture.stage = fixture.stage.replace(">12<", ">55ms<")
        self.assertEqual(fixture.check(), [])

    def test_number_fragments_remain_invalid(self):
        cases = [("155ms", "55"), ("149.5ms", "9.5"),
                 ("9.5ms", "5"), ("1,055ms", "55"),
                 ("CASE-432198", "432198"), ("2026-10-20", "2026")]
        for source, value in cases:
            with self.subTest(source=source, value=value):
                self.assertFalse(contains_value(source, value))

    def test_complete_dates_and_ticket_ids_remain_valid(self):
        for value in ("2026-10-20", "CASE-432198", "1,055", "9.5"):
            with self.subTest(value=value):
                self.assertTrue(contains_value(f"Value: {value}.", value))


if __name__ == "__main__":
    unittest.main()
