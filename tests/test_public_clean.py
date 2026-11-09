"""FIXTURE checks for the public/private release gate; real scans run separately."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest


TOOL = Path(__file__).parents[1] / "tools/migration/public_clean.py"
REAL_GITLEAKS = shutil.which("gitleaks")
PRIVATE_TERM = "stellar-otter-private"
SECRET = "SYNTHETIC_SECRET_CANARY"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def fixture(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Example")
    git(repo, "config", "user.email", "example@example.invalid")
    (repo / "README.md").write_text("A public example.\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    deny = tmp_path / "private-terms.txt"
    deny.write_text(PRIVATE_TERM + "\n")
    binary = tmp_path / "bin"
    binary.mkdir()
    scanner = binary / "gitleaks"
    scanner.write_text(
        f"#!{sys.executable}\n"
        "import json, pathlib, sys\n"
        "assert sys.argv[1] == 'dir' and '--redact' in sys.argv\n"
        "pathlib.Path(__file__).with_suffix('.args.json').write_text(json.dumps(sys.argv[1:]))\n"
        "rows=[]\n"
        "for path in pathlib.Path(sys.argv[2]).rglob('*'):\n"
        " if path.is_file() and b'SYNTHETIC_SECRET_CANARY' in path.read_bytes():\n"
        "  rows.append({'File':str(path),'StartLine':1,'Secret':'SYNTHETIC_SECRET_CANARY','RuleID':'fixture'})\n"
        "out=pathlib.Path(sys.argv[sys.argv.index('--report-path')+1])\n"
        "out.write_text(json.dumps(rows))\n"
        "if rows: print('SYNTHETIC_SECRET_CANARY',file=sys.stderr)\n"
        "sys.exit(1 if rows else 0)\n"
    )
    scanner.chmod(0o755)
    environment = dict(os.environ, PATH=str(binary) + os.pathsep + os.environ["PATH"])
    return repo, base, deny, environment, scanner


def commit(repo, message="example change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


def invoke(repo, base, deny, out, environment, *extra):
    if not TOOL.exists():
        # Pre-implementation RED: an actual secret-only scanner misses private prose.
        assert REAL_GITLEAKS, "Real gitleaks is required for the pre-implementation baseline"
        return subprocess.run(
            [REAL_GITLEAKS, "git", "--redact", "--no-banner", "--log-opts", f"{base}..HEAD", str(repo)],
            capture_output=True, text=True,
        )
    return subprocess.run(
        [sys.executable, str(TOOL), "--repo", str(repo), "--deny-file", str(deny),
         "--base", base, "--out", str(out), *extra],
        env=environment, capture_output=True, text=True,
    )


@pytest.mark.parametrize("deleted", [False, True])
def test_private_text_is_rejected_in_every_outgoing_tree(tmp_path, deleted):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    private = repo / "notes.txt"
    private.write_text("Unreleased tenant: " + PRIVATE_TERM.upper() + "\n")
    commit(repo)
    if deleted:
        private.unlink()
        commit(repo, "remove example note")
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 1, "Private prose must fail even when a secret-only scan is clean"
    report = json.loads(result.stdout)
    assert not report["clean"]
    assert any(row["file"].endswith("notes.txt") and row["kind"] == "private-term"
               for row in report["findings"])
    assert PRIVATE_TERM not in (result.stdout + result.stderr).lower()


def test_clean_release_includes_distribution_and_asset_inventory(tmp_path):
    repo, base, deny, environment, scanner = fixture(tmp_path)
    (repo / "scene.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>A circle</text></svg>')
    commit(repo)
    (repo / "dist").mkdir()
    with zipfile.ZipFile(repo / "dist/example.whl", "w") as wheel:
        wheel.writestr("package/readme.txt", "A public package.")
    before = hashlib.sha256((repo / "scene.svg").read_bytes()).hexdigest()
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["clean"] and report["distributions"] == ["dist/example.whl"]
    assert any(row["file"].endswith("scene.svg") for row in report["manual_assets"])
    assert report["gitleaks"]["exit_code"] == 0
    assert "--redact" in json.loads(scanner.with_suffix(".args.json").read_text())
    assert hashlib.sha256((repo / "scene.svg").read_bytes()).hexdigest() == before
    assert json.loads((tmp_path / "report.json").read_text()) == report


def test_private_distribution_member_is_rejected(tmp_path):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    (repo / "public.txt").write_text("Public.\n")
    commit(repo)
    (repo / "dist").mkdir()
    with zipfile.ZipFile(repo / "dist/example.whl", "w") as wheel:
        wheel.writestr("package/asset.bin", b"\0\xff" + PRIVATE_TERM.encode() + b"\0")
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert any("example.whl!package/asset.bin" in row["file"] for row in report["findings"])
    assert PRIVATE_TERM not in result.stdout + result.stderr


def test_secret_finding_and_tool_output_do_not_echo_the_secret(tmp_path):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    (repo / "credential.txt").write_text(SECRET)
    commit(repo)
    result = invoke(repo, base, deny, tmp_path / "report.json", environment)
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert not report["clean"] and report["gitleaks"]["exit_code"] == 1
    assert any(row["kind"] == "secret" and row["file"].endswith("credential.txt")
               for row in report["findings"])
    assert SECRET not in result.stdout + result.stderr + (tmp_path / "report.json").read_text()


def test_output_cannot_overwrite_an_input_and_errors_hide_values(tmp_path):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    (repo / "public.txt").write_text("Public.\n")
    commit(repo)
    before = deny.read_bytes()
    result = invoke(repo, base, deny, deny, environment)
    assert result.returncode == 1 and deny.read_bytes() == before
    unknown = invoke(repo, base, deny, tmp_path / "report.json", environment, "--canary-secret=value")
    assert unknown.returncode == 2 and "canary-secret" not in unknown.stdout + unknown.stderr
    assert "Traceback" not in result.stderr + unknown.stderr
