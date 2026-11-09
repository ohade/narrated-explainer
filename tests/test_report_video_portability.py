"""Installed FIXTURE/REPLAYED input and real local speech/browser acceptance."""
import importlib.util
import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    assert importlib.util.find_spec("narrated_explainer.report_video.nvideo") is not None, "installed report-video CLI is unavailable"
    work = tmp_path_factory.mktemp("report-installed")
    wheel_dir, venv = work / "wheels", work / "venv"
    for argv in (["uv", "build", "--wheel", "--out-dir", str(wheel_dir)],
                 ["uv", "venv", "--python", sys.executable, str(venv)]):
        result = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True)
        assert result.returncode == 0, result.stderr
    wheel, = wheel_dir.glob("*.whl")
    python = venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    result = subprocess.run(["uv", "pip", "install", "--python", str(python), "--no-deps", str(wheel)],
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return python, work


def invoke(installed, command, project, *flags):
    python, work = installed
    return subprocess.run([str(python), "-I", "-c",
                           "from narrated_explainer.cli import main; import sys; sys.exit(main())",
                           "report-video", command, str(project), *flags],
                          cwd=work, text=True, capture_output=True, timeout=240)


def succeeds(result):
    assert result.returncode == 0, result.stdout + result.stderr


def scenes(project, words):
    sentences = [f"The {word} circle moves slowly." for word in words]
    source = '''from narrated_explainer.report_video.kit import C, MG, T, INK, SKY, tr
TITLE = "A source-bound example"
SUBTITLE = "Two spoken scenes"
META = "Synthetic acceptance input"
SCENES = []
'''
    for i, sentence in enumerate(sentences):
        source += f'''SCENES.append(dict(id="s{i}", title="A moving circle", color="sky",
    sentences=[{sentence!r}], facts=[],
    svg=lambda i={i}: MG("circle-"+str(i), C(360, 340, 70, SKY)) + T(80, 140, "A moving circle", 36, INK, 700),
    motion=lambda c, i={i}: ([tr("circle-"+str(i), "tx", (c.w(0,"circle"),0), (c.e(0),320,"l"))], [], (0,0,1280,720))))
'''
    (project / "storyboard.py").write_text(source)
    return sentences


def test_installed_offline_build_sheet_and_stale_rejection(installed):
    project = installed[1] / "offline"
    succeeds(invoke(installed, "new", project))
    pin = json.loads((project / "engine.json").read_text())
    assert pin["sha_kind"] == "package-content-sha1" and len(pin["sha"]) == 40
    assert pin["version"]
    sentences = scenes(project, ["blue", "amber"])
    (project / "source.md").write_text("The measured count is 12.\n")
    succeeds(invoke(installed, "facts", project))
    (project / "timings.json").write_text(json.dumps({"duration": 5, "timeline": [[0,2],[2.5,4.5]],
        "spoken": sentences, "words": [[[word, j*.3, (j+1)*.3] for j,word in enumerate(s.split())] for s in sentences]}))
    audio = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                            "-t", "5", "-y", str(project / "audio.mp3")], capture_output=True)
    assert audio.returncode == 0, audio.stderr
    succeeds(invoke(installed, "build", project, "--offline"))
    assert (project / "video.mp3").read_bytes() == (project / "audio.mp3").read_bytes()
    assert len(json.loads((project / "video.cues.json").read_text())["beats"]) == 2
    result = invoke(installed, "check", project)
    assert result.returncode == 1
    checked = json.loads((project / "check.json").read_text())
    assert "replayed_hearing" in {row["code"] for row in checked["issues"]}
    assert checked["browser"]["proof"] == "LIVE" and checked["browser"]["browser_session"]["pid"] > 0
    succeeds(invoke(installed, "sheet", project))
    for name in ("sheet.png", "transitions.png"):
        assert (project / name).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert invoke(installed, "render", project).returncode == 1
    assert not (project / "video.mp4").exists()
    (project / "source.md").write_text("The measured count is 13.\n")
    assert invoke(installed, "check", project).returncode == 1
    assert "stale_build" in {row["code"] for row in json.loads((project / "check.json").read_text())["issues"]}
    source = (project / "storyboard.py").read_text()
    (project / "storyboard.py").write_text(source + '\nSCENES[0]["facts"] = [("99", "source.md")]\n')
    assert invoke(installed, "lint", project).returncode == 1
    assert "fact_reference" in {row["code"] for row in json.loads((project / "lint.json").read_text())["issues"]}


def test_installed_live_two_scene_check_sheet_and_render(installed):
    project = installed[1] / "live"
    succeeds(invoke(installed, "new", project))
    # Runtime-selected synthetic input differs from the fixed offline fixture.
    colors = random.SystemRandom().sample(["silver", "violet", "golden", "green", "purple", "orange"], 2)
    scenes(project, colors)
    succeeds(invoke(installed, "facts", project))
    succeeds(invoke(installed, "build", project))
    succeeds(invoke(installed, "check", project))
    checked = json.loads((project / "check.json").read_text())
    assert checked["pass"] and checked["proof"] == "LIVE"
    assert checked["browser"]["proof"] == "LIVE" and checked["browser"]["subject"]["sha256"] == checked["page_sha"]
    succeeds(invoke(installed, "sheet", project))
    succeeds(invoke(installed, "render", project))
    rendered = json.loads((project / "render.json").read_text())
    assert rendered["proof"] == "LIVE"
    assert {row["codec_type"]: row["codec_name"] for row in rendered["probe"]["streams"]} == {"video":"h264", "audio":"aac"}
    assert rendered["duration_delta"] <= 1/15 + 1024/24000
    assert (project / "video.mp4").stat().st_size > 1000
