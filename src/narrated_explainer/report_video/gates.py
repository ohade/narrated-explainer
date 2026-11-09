"""Pure video gates. Browser audits are executed separately by audit.mjs."""
from collections import Counter
from html import unescape
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re

from .facts import contains_value, numbers, source_path


def timeline(page):
    match = re.search(r'<script[^>]*id="tl"[^>]*>(.*?)</script>', page, re.S)
    if not match:
        raise ValueError("page has no timeline")
    return json.loads(match.group(1).replace("<\\/", "</"))


class Surface(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.scene_ids, self.texts = [], {}, {}
        self.scene = None
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        previous = self.scene
        if tag == "div" and "scene" in attrs.get("class", "").split():
            self.scene = int(attrs["data-scene"])
        if tag not in {"br", "hr", "img", "input", "meta", "link", "source"}:
            self.stack.append((tag, previous, attrs))
        if "id" in attrs:
            self.ids.append(attrs["id"])
            if self.scene is not None:
                self.scene_ids.setdefault(self.scene, set()).add(attrs["id"])
        if self.scene is not None and "data-tip" in attrs:
            self.texts.setdefault(self.scene, []).append(("", attrs["data-tip"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self.scene = self.stack[i][1]
                self.stack = self.stack[:i]
                break

    def handle_data(self, text):
        if self.scene is None or not any(tag in {"text", "tspan"} for tag, _, _ in self.stack):
            return
        eid = next((attrs["id"] for _, _, attrs in reversed(self.stack) if "id" in attrs), "")
        self.texts.setdefault(self.scene, []).append((eid, text))


def moving_intervals(tracks, begin, end):
    intervals = []
    for track in tracks:
        for left, right in zip(track["k"], track["k"][1:]):
            if left[1] != right[1] and right[0] > left[0] and right[0] > begin and left[0] < end:
                # Hold segments jump at the final key, not throughout the segment.
                if len(right) > 2 and right[2] == "h":
                    continue
                intervals.append((max(begin, left[0]), min(end, right[0])))
    merged = []
    for left, right in sorted(intervals):
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], right)
        else:
            merged.append([left, right])
    moving, still, previous = 0, 0, begin
    for left, right in merged:
        moving += right - left
        still = max(still, left - previous)
        previous = right
    return moving / (end - begin), max(still, end - previous)


def check_static(report, ns, page, cues, hearing):
    issues = []
    def fail(gate, code, message, scene=None):
        issues.append({"gate": gate, "code": code, "message": message, "scene": scene})
    tl = timeline(page)
    surface = Surface()
    surface.feed(page)
    for eid, count in Counter(surface.ids).items():
        if count > 1:
            fail("ids", "duplicate_id", eid)
    tracks = tl["motion"]["tracks"]
    for track in tracks:
        if track["el"] not in surface.ids:
            fail("ids", "unknown_id", track["el"])
    if not isinstance(hearing, (int, float)) or not math.isfinite(hearing) or hearing < 0.90:
        fail("hearing", "hearing_match", "Whisper match must be at least 0.90")
    evidence = json.loads((Path(report) / "facts.json").read_text())
    registered = {(str(row["value"]), row["file"]) for row in evidence["facts"]}
    for index, scene in enumerate(ns["SCENES"]):
        meta = tl["scenes"][index]
        begin = tl["t"][meta["first"]][0]
        end = tl["t"][tl["scenes"][index + 1]["first"]][0] if index + 1 < len(tl["scenes"]) else tl["duration"]
        own = [track for track in tracks if track["el"] in surface.scene_ids.get(index, set())]
        share, still = moving_intervals(own, begin, end)
        if share < 0.50:
            fail("motion", "motion_share", f"moving {share:.3f}; requires >=0.50 (camera excluded)", scene["id"])
        if still > 4:
            fail("motion", "still_stretch", f"longest still {still:.3f}s; requires <=4s", scene["id"])
        timing_tracks = own + [{"el":scene["id"] + " camera", "k":tl["motion"]["scenes"][index].get("cam", [])}]
        for track in timing_tracks:
            for left, right in zip(track["k"], track["k"][1:]):
                starts = right[0] if len(right) > 2 and right[2] == "h" else left[0]
                if left[1] != right[1] and starts < begin:
                    fail("timing", "early_change", track["el"], scene["id"])
        declared = set()
        for value, file in scene.get("facts", []):
            value = str(value)
            declared.add(value)
            try:
                text = source_path(report, file).read_text()
            except (OSError, ValueError) as error:
                fail("facts", "missing_source_value", str(error), scene["id"])
                continue
            if not contains_value(text, value):
                fail("facts", "missing_source_value", value + " in " + file, scene["id"])
            if (value, file) not in registered:
                fail("facts", "unregistered_fact", value + " in " + file, scene["id"])
        # Check terminal count values; intermediate display values are not new facts.
        counted = {track["el"] for track in own if track["p"] == "count"}
        shown = list(surface.texts.get(index, []))
        for sentence in scene["sentences"]:
            shown.append(("", sentence if isinstance(sentence, str) else sentence[0]))
        for track in own:
            if track["p"] == "count":
                shown.append(("", str(track["k"][-1][1])))
        for eid, text in shown:
            if eid in counted:
                continue
            for value in numbers(unescape(text)):
                if value not in declared:
                    fail("facts", "undeclared_number", value, scene["id"])
        for local, sentence in enumerate(scene["sentences"]):
            text = sentence if isinstance(sentence, str) else sentence[0]
            tokens = re.sub(r"[^a-z0-9]", "", text.lower())
            row = tl["t"][meta["first"] + local]
            beats = [beat for beat in cues.get("beats", []) if beat.get("scene") == scene["id"]
                     and beat.get("sentence") == local and row[0] <= beat.get("time", -1) <= row[1]
                     and re.sub(r"[^a-z0-9]", "", beat.get("word", "").lower()) in tokens
                     and bool(beat.get("word", "").strip())]
            if not beats:
                fail("hearing", "missing_sentence_beat", f"sentence {local}", scene["id"])
    if any("NOT HEARD" in row for row in cues.get("report", [])):
        fail("hearing", "estimated_cue", "all word cues must be heard, not estimated")
    return issues
