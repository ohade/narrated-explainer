"""Offline REPLAYED fixtures exercise the real continuous-video core, never LIVE proof."""
import importlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

import pytest


@pytest.fixture
def core():
    assert importlib.util.find_spec("narrated_explainer.report_video") is not None, "public report-video core is unavailable"
    return "narrated_explainer.report_video"


def test_replayed_two_scene_video_and_number_source(core, tmp_path, capsys):
    motion = importlib.import_module(core + ".build_motion")
    factcheck = importlib.import_module(core + ".factcheck_page")
    scenes = tmp_path / "scenes.py"
    scenes.write_text('''TITLE = "A sample"\nSUBTITLE = "Two scenes"\nMETA = "Fixture"\nSCENES = [\n {"id":"s1", "title":"First", "sentences":["Count 12."],\n  "svg":lambda: '<text id="one">12</text>',\n  "motion":lambda cue: ([{"el":"one","p":"o","k":[[cue.w(0,"Count"),0],[cue.e(0),1]]}],[],None)},\n {"id":"s2", "title":"Second", "sentences":["Ready now."],\n  "svg":lambda: '<text id="two">Ready</text>',\n  "motion":lambda cue: ([{"el":"two","p":"o","k":[[cue.w(0,"Ready"),0],[cue.e(0),1]]}],[],None)}]\n''')
    timing = {"timeline": [[0, 1], [1.5, 2.5]], "duration": 2.5,
              "spoken": ["Count 12.", "Ready now."],
              "words": [[["Count", 0.1, 0.4], ["12", 0.4, 0.8]],
                        [["Ready", 0.1, 0.4], ["now", 0.4, 0.8]]]}
    timing_file = tmp_path / "timings.json"
    timing_file.write_text(json.dumps(timing))
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-t", "2.5", "-y", str(tmp_path / "audio.mp3")], check=True)
    out = tmp_path / "video.html"
    motion.main([str(scenes), str(out), "--offline", "--timings", str(timing_file)])
    page = out.read_text()
    assert 'id="one"' in page and 'id="two"' in page
    assert 'data:audio/mpeg;base64,' in page
    timeline = json.loads(re.search(r'<script id="tl" type="application/json">(.*?)</script>', page, re.S).group(1))
    assert len(timeline["scenes"]) == 2
    assert [track["el"] for track in timeline["motion"]["tracks"]] == ["one", "two"]
    assert timeline["motion"]["tracks"][0]["k"][0][0] == 0.1
    cues = json.loads(out.with_suffix(".cues.json").read_text())
    assert [beat["word"] for beat in cues["beats"]] == ["Count", "Ready"]
    assert out.with_suffix(".mp3").read_bytes() == (tmp_path / "audio.mp3").read_bytes()
    source = tmp_path / "source.md"
    source.write_text("The count is 12.")
    assert factcheck.main([str(out), str(source)]) == 0
    source.write_text("The count is 112.")
    assert factcheck.main([str(out), str(source)]) == 1
    assert "MISSING" in capsys.readouterr().out
    timing["spoken"][0] = "Count 13."
    timing_file.write_text(json.dumps(timing))
    with pytest.raises(ValueError, match="does not match"):
        motion.main([str(scenes), str(out), "--offline", "--timings", str(timing_file)])


def test_generic_prompt_packet_and_characters(core, tmp_path):
    facts = importlib.import_module(core + ".facts")
    packet = importlib.import_module(core + ".storyboard_packet")
    characters = importlib.import_module(core + ".examples.characters")
    assert facts.validate_prompt("A plain watercolor desk", ["ExampleCo"]) == []
    for prompt in ("", "A desk for ExampleCo", "A desk 12", "http://example.test", "/Users/example", "localhost"):
        assert facts.validate_prompt(prompt, ["ExampleCo"])
    assert "item" in characters.token("a") and "result" in characters.token("a")
    assert "other" in characters.token("a", "first", "other")
    assert "<circle" in characters.person(1, 2, "red") and "<circle" in characters.coin("c")
    (tmp_path / "source.md").write_text("A supported claim.")
    claims = {"semantic_sha": "sha", "claims": [{"scene": "s1", "sentence": 0}], "sources": ["source.md"]}
    checked = {"semantic_sha": "sha", "complete": True, "ok": True, "rows": [
        {"scene": "s1", "sentence": 0, "verdict": "supported", "source": "source.md", "quote": "supported claim"}]}
    assert packet.validate_factcheck(tmp_path, claims, checked) == []
    checked["rows"][0]["quote"] = "invented"
    assert "factcheck_quote" in {item["code"] for item in packet.validate_factcheck(tmp_path, claims, checked)}


def test_model_path_passed_to_extraction(core, tmp_path):
    stroke = importlib.import_module(core + ".stroke_paths")
    model, image, out = (tmp_path / name for name in ("model.onnx", "image.png", "paths.json"))
    with patch.object(stroke, "extract", return_value={"proof": "FIXTURE"}) as extract:
        assert stroke.main([str(image), str(out), "--model", str(model)]) == 0
    extract.assert_called_once_with(image, model=model, proof="FIXTURE")
    assert json.loads(out.read_text())["proof"] == "FIXTURE"
