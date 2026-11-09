"""Embed one local illustration and ordered SVG strokes; seek remains pure."""
import base64
import hashlib
import json
from pathlib import Path

from .build_motion import MG, stroke_path
from .image_api import mime_type
from .kit import R, tr


def scene_spec(prefix, title, sentences, prompt, image_path, paths_path, reveal, *, overlay="", facts=()):
    """Keep lint independent of assets; the build prepares them before rendering."""
    def parts():
        return scene_parts(prefix, image_path, paths_path, reveal, overlay)
    return dict(id=prefix, title=title, sentences=sentences, type="illustration",
                illustration_prompt=prompt, image_path=str(image_path), paths_path=str(paths_path),
                facts=list(facts), color="sky", svg=lambda: parts()["svg"](),
                motion=lambda cue: parts()["motion"](cue))


def scene_parts(prefix, image_path, paths_path, reveal, overlay=""):
    image = Path(image_path).read_bytes()
    paths = json.loads(Path(paths_path).read_text())
    gate = paths.get("text_gate", {})
    if not gate.get("pass") or gate.get("image_sha") != hashlib.sha256(image).hexdigest():
        raise ValueError("illustration text gate failed or its image changed")
    width, height = paths["width"], paths["height"]
    if not paths["paths"] or width <= 0 or height <= 0:
        raise ValueError("illustration has no stroke paths")
    ids = [f"{prefix}-stroke{i}" for i in range(len(paths["paths"]))]
    strokes = "".join(stroke_path(eid, path, "white", paths.get("stroke_width", 12))
                      for eid, path in zip(ids, paths["paths"]))
    # Outline traces are followed by a color wipe; text overlays sit outside the mask.
    mask = (f'<defs><mask id="{prefix}-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="{width}" height="{height}">'
            + strokes + MG(prefix + "-color", R(0, 0, width, height, "white"), origin="0% 50%") + '</mask></defs>')
    encoded = base64.b64encode(image).decode()
    mime = mime_type(image)
    svg = (mask + f'<image id="{prefix}-image" width="{width}" height="{height}" '
           f'href="data:{mime};base64,{encoded}" mask="url(#{prefix}-mask)"/>' + overlay)
    def motion(c):
        start, end = c.w(reveal["sentence"], reveal["word"]), c.e(reveal["sentence"])
        if end <= start:
            raise ValueError("illustration reveal needs a spoken time range")
        outline_end = start + (end - start) * 0.65
        tracks = []
        for index, eid in enumerate(ids):
            left = start + (outline_end - start) * index / len(ids)
            right = start + (outline_end - start) * (index + 1) / len(ids)
            tracks.append(tr(eid, "draw", (left, 0), (right, 1, "l")))
        tracks.append(tr(prefix + "-color", "sx", (outline_end, 0), (end, 1, "l")))
        return tracks, [], (0, 0, width, height)
    return {"svg": lambda: svg, "motion": motion, "canvas": (width, height)}
