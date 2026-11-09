"""Watercolor applies deterministic filters to graphics, keeping text crisp."""
import unittest


class WatercolorFixtures(unittest.TestCase):
    def test_graphic_filter_and_crisp_text_are_deterministic(self):
        from narrated_explainer.report_video.watercolor import apply
        page = '<svg class="cam"><rect id="bar" width="100" height="40"/><text id="number">12</text></svg>'
        output = apply(page)
        self.assertEqual(output, apply(page))
        self.assertIn('seed="17"', output)
        self.assertIn('filter="url(#nvideo-wash0)"', output)
        self.assertIn('<text id="number">12</text>', output)
        self.assertEqual(output, apply(output), "theme must be idempotent")


if __name__ == "__main__":
    unittest.main()
