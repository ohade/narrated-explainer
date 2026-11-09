"""Prompt exclusion must include names from common report metadata."""
import json
from pathlib import Path
import tempfile
import unittest

from narrated_explainer.report_video.facts import collect


class NameFixtures(unittest.TestCase):
    def test_camel_case_and_markdown_names_are_collected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data.json").write_text(json.dumps({"partnerName": "ExampleCo", "site_name": "ExampleSite"}))
            (root / "brief.md").write_text("Partner: AnotherCompany\n")
            self.assertEqual(collect(root)["names"], ["AnotherCompany", "ExampleCo", "ExampleSite"])


if __name__ == "__main__":
    unittest.main()
