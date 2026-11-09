"""Validate outline text and the identity of embedded slide audio."""
import base64
import binascii
from collections import Counter
import html
from html.parser import HTMLParser
import json
import re


def norm(text):
    for source, target in (("“", '"'), ("”", '"'), ("’", "'"), ("‘", "'"), (" ", " ")):
        text = text.replace(source, target)
    return re.sub(r"\s+", " ", text).strip()


def page_text(raw):
    raw = re.sub(r"<script.*?</script>|<style.*?</style>|<audio.*?</audio>", " ", raw, flags=re.S)
    raw = re.sub(r"</?(bdi|code|strong|b|em|i|span|a|tspan|kbd|samp)\b[^>]*>", "", raw)
    return norm(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


class Slides(HTMLParser):
    def __init__(self):
        super().__init__()
        self.slides = []
        self.sections = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "section":
            slide = None
            if "data-slide" in attributes:
                slide = {"id": attributes["data-slide"], "audio": []}
                self.slides.append(slide)
            self.sections.append(slide)
        elif tag == "audio" and self.sections:
            slide = next((item for item in reversed(self.sections) if item is not None), None)
            if slide is not None:
                slide["audio"].append(attributes.get("src", ""))

    def handle_endtag(self, tag):
        if tag == "section" and self.sections:
            self.sections.pop()


def check_deck(directory, raw):
    outline = (directory / "outline.md").read_text(encoding="utf-8")
    narration = json.loads((directory / "narration.json").read_text(encoding="utf-8"))
    expected = [key for key in narration if not key.startswith("_")]
    strings = re.findall(r"(?:Text en|Headline en|Subtitle en|h3 en)\s*:\s*`([^`]+)`", outline)
    strings += [s for pair in re.findall(r"\d\. Q `([^`]+)` A `([^`]+)`", outline) for s in pair]
    text = page_text(raw)
    present = all(norm(value) in text for value in strings)
    slides = Slides()
    slides.feed(raw)
    # Observed 2026-11-09: a duplicate slide and a non-slide marker hid missing coverage.
    ids_match = Counter(slide["id"] for slide in slides.slides) == Counter(expected)
    clips_match = ids_match
    for slide in slides.slides:
        if len(slide["audio"]) != 1:
            clips_match = False
            continue
        uri = slide["audio"][0]
        prefix = "data:audio/mpeg;base64,"
        try:
            if not uri.startswith(prefix):
                clips_match = False
                continue
            embedded = base64.b64decode(uri[len(prefix):], validate=True)
            clip = directory / "audio" / f"slide-{slide['id']}.mp3"
            if not clip.is_file() or embedded != clip.read_bytes():
                clips_match = False
        except (ValueError, binascii.Error, OSError):
            clips_match = False
    return [
        ("outline strings", present),
        ("slide identity", ids_match),
        ("embedded clip identity", clips_match),
        ('"you asked" absent', not re.search("you asked", raw, re.I)),
    ]
