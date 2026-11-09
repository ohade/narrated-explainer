"""FIXTURE regression: compressed private members survive outgoing Git history."""

import io
import json
import tarfile
import zipfile

import pytest

from test_public_clean import PRIVATE_TERM, commit, fixture, invoke


@pytest.mark.parametrize("extension", [".zip", ".whl", ".tar.gz"])
@pytest.mark.parametrize("deleted", [False, True])
def test_tracked_archives_are_expanded_in_every_outgoing_tree(tmp_path, extension, deleted):
    repo, base, deny, environment, _scanner = fixture(tmp_path)
    archive = repo / ("example" + extension)
    payload = ("Private tenant " + PRIVATE_TERM + "\n").encode()
    if extension == ".tar.gz":
        with tarfile.open(archive, "w:gz") as package:
            member = tarfile.TarInfo("package/notes.txt")
            member.size = len(payload)
            package.addfile(member, io.BytesIO(payload))
    else:
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
            package.writestr("package/notes.txt", payload)
    commit(repo)
    if deleted:
        archive.unlink()
        commit(repo, "remove packaged example")
    receipt = tmp_path / "report.json"
    result = invoke(repo, base, deny, receipt, environment)
    assert result.returncode == 1, "Tracked archive contents must reject even after the archive is deleted"
    report = json.loads(result.stdout)
    assert any(row["kind"] == "private-term" and "package/notes.txt" in row["file"] for row in report["findings"])
    assert PRIVATE_TERM not in result.stdout + result.stderr + receipt.read_text()
