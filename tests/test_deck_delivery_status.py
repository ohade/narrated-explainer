"""Delivery status distinguishes skipped checks from content failures."""
import base64
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from narrated_explainer.deck.checks import bilingual, design, slides


ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "src/narrated_explainer/deck"


@pytest.fixture
def chrome():
    candidates = sorted((Path.home() / "Library/Caches/ms-playwright").glob(
        "chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell"
    ))
    assert candidates, "cached headless Chromium is required"
    return candidates[-1]


@pytest.fixture
def deck(tmp_path):
    template = (DECK / "checks/bilingual-report-template.html").read_text()
    tokens = (DECK / "resources/report-tokens.css").read_text()
    doc = re.sub(r":root \{.*?\n  \}", lambda _: tokens, template, count=1, flags=re.S)
    doc = doc.replace("border: 1px solid var(--border);", "border: 1px solid var(--edge);", 1)
    clip = b"synthetic clip"
    audio = base64.b64encode(clip).decode()
    slide = f'<section data-slide="1" data-bilingual-shared="code"><audio src="data:audio/mpeg;base64,{audio}"></audio></section>'
    doc = doc.replace("</header>", "</header>" + slide, 1).replace('class="num"', "")
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio/slide-1.mp3").write_bytes(clip)
    (tmp_path / "outline.md").write_text("Text en: `Report Title`\n")
    (tmp_path / "narration.json").write_text(json.dumps({"1": "synthetic"}))
    (tmp_path / "deck.html").write_text(doc)
    return tmp_path


def invoke(deck, chrome):
    return subprocess.run(
        [sys.executable, "-c", "from narrated_explainer.cli import main; import sys; sys.exit(main())", "deck", "check",
         str(deck), "--chrome", str(chrome), "--json"],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )


def test_delivery_accepts_numeric_skip(deck, chrome):
    page = deck / "deck.html"
    results = bilingual.check(page, str(chrome))
    assert all(status != "FAIL" for status, _ in results), results
    assert any(status == "SKIP" and "numeric" in detail for status, detail in results), results
    assert not design.check_report(page)[1]
    assert all(ok for _, ok in slides.check_deck(deck, page.read_text()))
    result = invoke(deck, chrome)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["profile"] == "delivery" and report["ok"] is True
    assert report["harness"]["browser"] == "explicit"


def test_delivery_rejects_missing_translation(deck, chrome):
    page = deck / "deck.html"
    doc, replacements = re.subn(r'<h1 data-lang="he">.*?</h1>', "", page.read_text(), count=1)
    assert replacements == 1
    page.write_text(doc)
    assert any(status == "FAIL" for status, _ in bilingual.check(page, str(chrome)))
    result = invoke(deck, chrome)
    assert result.returncode == 1, result.stdout + result.stderr
    assert json.loads(result.stdout)["profile"] == "delivery"


def test_delivery_reports_unavailable_browser_as_harness_error(deck):
    result = invoke(deck, deck / "missing-browser")
    assert result.returncode == 2, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["errors"] and report["ok"] is False
