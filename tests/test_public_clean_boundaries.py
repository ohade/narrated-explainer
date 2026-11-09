"""FIXTURE regressions for release-scan disclosure and input boundaries."""

import json
import zipfile

import pytest

from test_public_clean import PRIVATE_TERM, SECRET, commit, fixture, invoke


@pytest.mark.parametrize("content_secret", [False, True])
def test_secret_filename_is_detected_and_never_reported(tmp_path, content_secret):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    (repo / (SECRET + ".svg")).write_text(SECRET if content_secret else "<svg/>")
    commit(repo)
    receipt = tmp_path / "report.json"
    result = invoke(repo, base, deny, receipt, environment)
    assert result.returncode == 1, "A filename credential must fail even with harmless file content"
    assert SECRET not in result.stdout + result.stderr + receipt.read_text(), "Filename secrets must be redacted everywhere"
    report = json.loads(result.stdout)
    assert any(row["kind"] == "secret" for row in report["findings"])
    assert report["manual_assets"], "Redaction must preserve the manual asset inventory"


@pytest.mark.parametrize("value", [PRIVATE_TERM.upper(), SECRET])
@pytest.mark.parametrize("location", ["tracked", "distribution", "member"])
def test_sensitive_names_are_redacted_from_every_inventory(tmp_path, value, location):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    if location == "tracked":
        (repo / (value + ".svg")).write_text("<svg/>")
        commit(repo)
    else:
        (repo / "dist").mkdir()
        name = value if location == "distribution" else "example"
        member = value if location == "member" else "scene"
        with zipfile.ZipFile(repo / "dist" / (name + ".whl"), "w") as wheel:
            wheel.writestr(member + ".svg", "<svg/>")
    receipt = tmp_path / "report.json"
    result = invoke(repo, base, deny, receipt, environment)
    assert result.returncode == 1, "Sensitive names in each scanned namespace must fail"
    assert value.lower() not in (result.stdout + result.stderr + receipt.read_text()).lower(), "No emitted label may disclose a matched value"
    assert not json.loads(result.stdout)["clean"]


def test_missing_scanner_report_cannot_establish_clean(tmp_path):
    repo, base, deny, environment, scanner = fixture(tmp_path)
    scanner.write_text(scanner.read_text().replace("out.write_text(json.dumps(rows))", "sys.exit(0)"))
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 1, "Scanner success without its required report must be incomplete"
    report = json.loads(result.stdout)
    assert not report["clean"] and report["error"] == "secret-scanner-report-missing"


def test_subdirectory_input_cannot_overwrite_any_repository_file(tmp_path):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    subdirectory = repo / "sub"
    subdirectory.mkdir()
    original = (repo / "README.md").read_bytes()
    result = invoke(subdirectory, base, deny, repo / "README.md", environment)
    assert result.returncode == 1, "Output containment must use the actual Git worktree root"
    assert (repo / "README.md").read_bytes() == original, "Repository files must never become receipts"
    assert json.loads(result.stdout)["error"] == "output-overlaps-input"


def test_subdirectory_input_scans_tracked_files_from_the_worktree_root(tmp_path):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    subdirectory = repo / "sub"
    subdirectory.mkdir()
    # The private value exists only in the current root file, outside outgoing history.
    (repo / "README.md").write_text(PRIVATE_TERM)
    result = invoke(subdirectory, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 1, "A Git subdirectory must not narrow the tracked-file scan"
    assert any(row["kind"] == "private-term" for row in json.loads(result.stdout)["findings"])
