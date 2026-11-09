"""Fixture paths exercise a pure SVG reveal; no generated image is claimed."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest


class IllustrationFixtures(unittest.TestCase):
    def test_embedded_mask_paths_follow_word_cue(self):
        from narrated_explainer.report_video.illustration import scene_parts
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "fixture.png"
            # A valid tiny PNG; the separate browser test exercises visible motion.
            image.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg=="))
            paths = root / "paths.json"
            paths.write_text(json.dumps({"width": 100, "height": 100, "paths": ["M10,10 L90,90"],
                                        "text_gate": {"pass": True, "image_sha": hashlib.sha256(image.read_bytes()).hexdigest()},
                                        "proof": "FIXTURE"}))
            parts = scene_parts("s01", image, paths, {"sentence": 0, "word": "picture"})
            class Cue:
                def w(self, sentence, word):
                    return 2
                def e(self, sentence):
                    return 6
            tracks, _, _ = parts["motion"](Cue())
            self.assertTrue(any(t["p"] == "draw" and t["k"][0][0] == 2 for t in tracks))
            self.assertIn('<mask', parts["svg"]())
            self.assertIn('data:image/png;base64,', parts["svg"]())
            self.assertEqual(parts["svg"](), parts["svg"]())

    def test_failed_text_gate_never_embeds_image(self):
        from narrated_explainer.report_video.illustration import scene_parts
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "image.png").write_bytes(b"fixture")
            (root / "paths.json").write_text(json.dumps({"text_gate": {"pass": False}, "paths": []}))
            with self.assertRaisesRegex(ValueError, "text gate"):
                scene_parts("s01", root / "image.png", root / "paths.json", {"sentence": 0, "word": "picture"})


if __name__ == "__main__":
    unittest.main()
