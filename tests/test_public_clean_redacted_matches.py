"""FIXTURE data checked with real Gitleaks for content-dependent filename secrets."""

import json
import os
from pathlib import Path
import secrets

import pytest

from test_public_clean import REAL_GITLEAKS, commit, fixture, invoke


@pytest.mark.parametrize("prefix", ["", "picture-"])
def test_content_detected_key_is_redacted_from_all_labels(tmp_path, prefix):
    assert REAL_GITLEAKS, "The release gate requires installed Gitleaks"
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    key = secrets.token_hex(32)
    (repo / (key + ".txt")).write_text("api_key = '" + key + "'\n")
    # The second file has harmless content; its name still carries the detected value.
    (repo / (prefix + key + ".svg")).write_text("<svg/>")
    configuration = Path(__file__).parents[1] / ".gitleaks.toml"
    (repo / ".gitleaks.toml").write_bytes(configuration.read_bytes())
    commit(repo)
    environment["PATH"] = os.environ["PATH"]
    receipt = tmp_path / "report.json"
    result = invoke(repo, base, deny, receipt, environment)
    assert result.returncode == 1, "Real Gitleaks must reject the fresh generic API key"
    assert key not in result.stdout + result.stderr + receipt.read_text(), "Content-detected secrets must never escape through any filename"
    report = json.loads(result.stdout)
    assert any(row["kind"] == "secret" for row in report["findings"])
    assert report["manual_assets"][0]["file"].startswith("redacted-path:")
