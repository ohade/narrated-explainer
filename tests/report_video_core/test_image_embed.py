"""Raster embedding declares its actual format, independent of the filename."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from narrated_explainer.report_video.illustration import scene_parts


class ImageEmbedFixtures(unittest.TestCase):
    def parts(self, folder, data):
        image, paths = Path(folder) / "image.png", Path(folder) / "paths.json"
        image.write_bytes(data)
        paths.write_text(json.dumps({"width":100,"height":100,"paths":["M0,0 L100,100"],
            "proof":"FIXTURE","text_gate":{"pass":True,"image_sha":hashlib.sha256(data).hexdigest()}}))
        return scene_parts("s01", image, paths, {"sentence":0,"word":"picture"})

    def test_jpeg_bytes_are_embedded_as_jpeg_even_with_png_filename(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIn("data:image/jpeg;base64,", self.parts(folder, b"\xff\xd8\xfffixture")["svg"]())

    def test_unsupported_image_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "PNG or JPEG"):
                self.parts(folder, b"not-an-image")


if __name__ == "__main__":
    unittest.main()
