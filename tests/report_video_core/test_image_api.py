"""Provider fixtures exercise one request, privacy and content-bound caching."""
import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==")


class ImageApiFixtures(unittest.TestCase):
    def test_gemini_first_and_no_provider_silent_fallback(self):
        from narrated_explainer.report_video.image_api import provider
        self.assertEqual(provider({"GEMINI_API_KEY": "fixture", "OPENAI_API_KEY": "fixture"})[0], "gemini")
        self.assertEqual(provider({"OPENAI_API_KEY": "fixture"})[0], "openai")
        with self.assertRaisesRegex(ValueError, "configured"):
            provider({})

    def test_private_prompt_makes_no_request(self):
        from narrated_explainer.report_video.image_api import generate
        with tempfile.TemporaryDirectory() as folder, patch("narrated_explainer.report_video.image_api._post") as request:
            with self.assertRaisesRegex(ValueError, "name from facts"):
                generate("A desk at ExampleCo", Path(folder) / "image.png", ["ExampleCo"],
                         env={"GEMINI_API_KEY": "fixture"}, proof="FIXTURE")
            request.assert_not_called()

    def test_one_request_cache_and_changed_image_rejected(self):
        from narrated_explainer.report_video.image_api import generate
        response = {"id": "fixture-interaction", "status": "completed", "steps": [{"type": "model_output", "content": [
            {"type": "image", "data": base64.b64encode(PNG).decode(), "mime_type": "image/png"}]}]}
        with tempfile.TemporaryDirectory() as folder, patch("narrated_explainer.report_video.image_api._post", return_value=response) as request:
            path = Path(folder) / "image.png"
            receipt = generate("A detective desk in watercolor", path, [], env={"GEMINI_API_KEY": "fixture"}, proof="FIXTURE")
            self.assertEqual(receipt["proof"], "FIXTURE")
            self.assertEqual(receipt["image_sha"], hashlib.sha256(PNG).hexdigest())
            self.assertEqual(generate("A detective desk in watercolor", path, [], env={"GEMINI_API_KEY": "fixture"}, proof="FIXTURE"), receipt)
            self.assertEqual(request.call_count, 1)
            sent = request.call_args.args[2]
            self.assertEqual(sent["input"].count("A detective desk"), 1)
            self.assertFalse(sent["store"])
            self.assertNotIn("api_key", json.dumps(receipt))
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                generate("A detective desk in watercolor", path, [], env={"GEMINI_API_KEY": "fixture"}, proof="FIXTURE")
            self.assertEqual(request.call_count, 1)

    def test_lazy_scene_does_not_read_images_during_lint(self):
        from narrated_explainer.report_video.illustration import scene_spec
        scene = scene_spec("s01", "A desk", ["The picture tells a story."], "A detective desk in watercolor",
                           "missing-image.png", "missing-paths.json", {"sentence": 0, "word": "picture"})
        self.assertEqual(scene["type"], "illustration")
        self.assertTrue(callable(scene["svg"]))


if __name__ == "__main__":
    unittest.main()
