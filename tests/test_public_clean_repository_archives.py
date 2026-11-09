"""FIXTURE checks for archive metadata and linked-worktree repository inputs."""

import json
from pathlib import Path
import tarfile

import pytest

from test_public_clean import PRIVATE_TERM, fixture, git, invoke


@pytest.mark.parametrize("field", ["name", "linkname", "pax_headers"])
def test_nonregular_tar_metadata_is_scanned(tmp_path, field):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    (repo / "dist").mkdir()
    member = tarfile.TarInfo(PRIVATE_TERM if field == "name" else "public-link")
    member.type = tarfile.SYMTYPE
    member.linkname = PRIVATE_TERM if field == "linkname" else "public-target"
    if field == "pax_headers":
        member.pax_headers = {"comment": PRIVATE_TERM}
    with tarfile.open(repo / "dist/example.tar.gz", "w:gz") as archive:
        archive.addfile(member)
    receipt = tmp_path / "report.json"
    result = invoke(repo, base, deny, receipt, environment)
    assert result.returncode == 1, "Compressed archive metadata must not hide denied private text"
    report = json.loads(result.stdout)
    assert any(row["kind"] == "private-term" for row in report["findings"])
    assert PRIVATE_TERM not in result.stdout + result.stderr + receipt.read_text()


@pytest.mark.parametrize("directory", ["git-dir", "git-common-dir"])
def test_output_cannot_overwrite_linked_worktree_git_metadata(tmp_path, directory):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    linked = tmp_path / "linked"
    git(repo, "worktree", "add", "-q", "-b", "parallel", str(linked))
    metadata = Path(git(linked, "rev-parse", "--path-format=absolute", "--" + directory))
    target = metadata / "HEAD"
    before = target.read_bytes()
    result = invoke(linked, base, deny, target, environment)
    assert result.returncode == 1, "Repository output containment includes external Git metadata"
    assert target.read_bytes() == before, "A scan receipt must never replace Git HEAD"
    assert json.loads(result.stdout)["error"] == "output-overlaps-input"
