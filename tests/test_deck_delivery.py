"""Synthetic, local checks for the public deck delivery contract."""
import base64
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECKS = ROOT / "src/narrated_explainer/deck/checks"


@pytest.fixture
def deck(tmp_path):
    (tmp_path / "audio").mkdir()
    for number in (1, 2):
        (tmp_path / "audio" / f"slide-{number}.mp3").write_bytes(f"clip-{number}".encode())
    (tmp_path / "narration.json").write_text(json.dumps({"1": "Hello", "2": "Hello"}))
    (tmp_path / "outline.md").write_text("Text en: `Hello`\n")
    return tmp_path


def slide(number, clip=None):
    clip = clip if clip is not None else f"clip-{number}".encode()
    encoded = base64.b64encode(clip).decode()
    return f'<section data-slide="{number}">Hello<audio src="data:audio/mpeg;base64,{encoded}"></audio></section>'


def invoke(deck, *args):
    return subprocess.run([sys.executable, "-c", "from narrated_explainer.cli import main; import sys; sys.exit(main())", "deck", "check",
                           str(deck), *args], cwd=ROOT, text=True, capture_output=True, timeout=120)


def put_html(deck, content):
    (deck / "deck.html").write_text(f"<html><head></head><body>{content}</body></html>")


def test_valid_intermediate_and_json_schema(deck):
    put_html(deck, slide(1) + slide(2))
    result = invoke(deck, "--profile", "intermediate", "--json")
    assert result.returncode == 0, result.stderr + result.stdout
    data = json.loads(result.stdout)
    assert data["schema"] == 1 and data["ok"] is True
    assert data["profile"] == "intermediate" and data["checks"] and data["harness"]
    assert "clip-1" not in result.stdout


@pytest.mark.parametrize("content", [
    slide(1) + slide(1) + '<span data-slide="2"></span>',
    slide(1),
    slide(1) + slide(2) + slide(3),
    slide(1) + slide(2, b"wrong bytes"),
])
def test_slide_and_clip_identity_rejects_bad_coverage(deck, content):
    # Observed 2026-11-09: duplicate slide/clip 1 and a non-slide marker 2 passed.
    put_html(deck, content)
    result = invoke(deck, "--profile", "intermediate", "--json")
    assert result.returncode == 1, result.stderr + result.stdout
    data = json.loads(result.stdout)
    assert data["ok"] is False and data["profile"] == "intermediate"


def test_delivery_is_default_and_does_not_downgrade(deck):
    put_html(deck, slide(1) + slide(2))
    intermediate = invoke(deck, "--profile", "intermediate", "--json")
    result = invoke(deck, "--json")
    assert intermediate.returncode == 0, intermediate.stderr + intermediate.stdout
    assert result.returncode != 0, result.stderr + result.stdout
    assert json.loads(result.stdout)["profile"] == "delivery"


def test_independent_checker_self_tests_use_packaged_fixture():
    assert (CHECKS / "bilingual.py").is_file(), "public bilingual checker must be packaged"
    assert (CHECKS / "design.py").is_file(), "public design checker must be packaged"
    chrome_candidates = sorted((Path.home() / "Library/Caches/ms-playwright").glob(
        "chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell"))
    assert chrome_candidates, "existing cached headless Chromium is required"
    for module, arguments in (("design", []), ("bilingual", ["--chrome", str(chrome_candidates[-1])])):
        command = [sys.executable, "-m", f"narrated_explainer.deck.checks.{module}",
                   "--self-test", *arguments]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=240)
        assert result.returncode == 0, result.stdout + result.stderr
