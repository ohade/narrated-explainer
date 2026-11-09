"""Synthetic fixtures for the portable parity CLI."""

import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


TOOL = Path(__file__).parents[1] / "tools/migration/parity.py"
SPEC = importlib.util.spec_from_file_location("migration_parity", TOOL)
parity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(parity)


def fixture(tmp_path, count=35):
    source = tmp_path / "source"
    reference = tmp_path / "reference"
    (source / "audio").mkdir(parents=True)
    (source / "code").mkdir()
    (source / "build").mkdir()
    deck = "<html>" + "".join(
        f'<section class="slide" id="slide-{i}">slide {i}</section>'
        for i in range(1, count + 1)
    ) + "</html>"
    (source / "deck.html").write_text(deck)
    for i in range(1, count + 1):
        (source / "audio" / f"slide-{i}.mp3").write_bytes(f"clip {i}".encode())
    for name in ("narration.json", "cues.json", "outline.md", "build/tree-data.json", "build/added.json", "code/one.txt"):
        (source / name).write_text(name)
    (source / "builder.py").write_text(
        "from pathlib import Path\nPath('built.txt').write_text('built')\n"
    )
    shutil.copytree(source, reference)
    manifest = {"schema": 1, "projects": [{"id": "example", "source": str(source),
                "reference": str(reference), "commands": [[sys.executable, "builder.py"]]}]}
    manifest_path = tmp_path / "fixtures.json"
    manifest_path.write_text(json.dumps(manifest))
    return source, reference, manifest, manifest_path


def digest_tree(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def invoke(manifest, out, stage="baseline", *extra):
    return subprocess.run([sys.executable, str(TOOL), stage, "--fixtures", str(manifest),
                           "--out", str(out), *extra], capture_output=True, text=True)


def test_original_size_equal_and_copied_builder(tmp_path):
    source, reference, _, manifest = fixture(tmp_path)
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest, tmp_path / "out")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["equal"] and payload["originals_unchanged"]
    assert json.loads((tmp_path / "out/parity-baseline.json").read_text()) == payload
    assert (tmp_path / "out/copies/example/built.txt").read_text() == "built"
    assert (digest_tree(source), digest_tree(reference)) == original


def test_two_slides_and_clips_compare_equal(tmp_path):
    source, reference, _, manifest = fixture(tmp_path, count=2)
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest, tmp_path / "out")
    assert result.returncode == 0, "A matching two-slide, two-clip deck must pass parity"
    assert json.loads(result.stdout)["equal"]
    assert (digest_tree(source), digest_tree(reference)) == original


@pytest.mark.parametrize("change", ["clip", "extra_code", "section"])
def test_mismatches_fail(tmp_path, change):
    source, reference, _, manifest = fixture(tmp_path)
    if change == "clip":
        (source / "audio/slide-1.mp3").write_bytes(b"changed")
    elif change == "extra_code":
        (source / "code/extra.txt").write_text("extra")
    else:
        deck = source / "deck.html"
        deck.write_text(deck.read_text().replace("slide 1</section>", "different</section>"))
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest, tmp_path / "out")
    assert result.returncode == 1
    assert not json.loads(result.stdout)["equal"]
    assert (digest_tree(source), digest_tree(reference)) == original


@pytest.mark.parametrize("output", ["source/child", "reference/child"])
def test_output_in_input_rejected_before_copy(tmp_path, output):
    source, reference, _, manifest = fixture(tmp_path)
    original = digest_tree(source), digest_tree(reference)
    out = tmp_path / output
    result = invoke(manifest, out)
    assert result.returncode == 1
    assert not out.exists()
    assert (digest_tree(source), digest_tree(reference)) == original


def test_output_symlink_and_existing_copy_rejected(tmp_path):
    source, reference, _, manifest = fixture(tmp_path)
    original = digest_tree(source), digest_tree(reference)
    (tmp_path / "linked").symlink_to(tmp_path, target_is_directory=True)
    assert invoke(manifest, tmp_path / "linked/out").returncode == 1
    existing = tmp_path / "existing/copies/example"
    existing.mkdir(parents=True)
    (existing / "keep").write_text("keep")
    assert invoke(manifest, tmp_path / "existing").returncode == 1
    assert (existing / "keep").read_text() == "keep"
    assert (digest_tree(source), digest_tree(reference)) == original


def test_stage_override_and_rewrite_in_copy(tmp_path):
    source, reference, manifest, manifest_path = fixture(tmp_path)
    (source / "builder.py").write_text("from pathlib import Path\nPath('built.txt').write_text('REPLACE')\n")
    manifest["projects"][0]["stages"] = {"later": {"rewrites": [
        {"path": "builder.py", "old": "REPLACE", "new": "{public}"}]}}
    manifest_path.write_text(json.dumps(manifest))
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest_path, tmp_path / "out", "later", "--public", "public-candidate")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "out/copies/example/built.txt").read_text() == "public-candidate"
    assert (digest_tree(source), digest_tree(reference)) == original


def test_compare_path_escape_rejected_before_copy(tmp_path):
    source, reference, manifest, manifest_path = fixture(tmp_path)
    manifest["projects"][0]["compare"] = ["../outside"]
    manifest_path.write_text(json.dumps(manifest))
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest_path, tmp_path / "out")
    assert result.returncode == 1
    assert not (tmp_path / "out").exists()
    assert (digest_tree(source), digest_tree(reference)) == original


def test_help_and_errors_are_bounded_and_nonmutating(tmp_path):
    before = list(tmp_path.iterdir())
    help_result = subprocess.run([sys.executable, str(TOOL), "--help"], capture_output=True, text=True, cwd=tmp_path)
    no_args = subprocess.run([sys.executable, str(TOOL)], capture_output=True, text=True, cwd=tmp_path)
    malformed = tmp_path / "manifest.json"
    malformed.write_text('{"canary-secret": ')
    error = invoke(malformed, tmp_path / "out")
    assert help_result.returncode == 0 and no_args.returncode == 2
    assert error.returncode == 1 and "canary-secret" not in error.stderr
    assert "Traceback" not in error.stderr
    assert not (tmp_path / "out").exists()
    assert before == []


def test_custom_compare_still_checks_whole_deck_with_duplicate_section_id(tmp_path):
    source, reference, manifest, manifest_path = fixture(tmp_path)
    deck = source / "deck.html"
    duplicate = '<section class="slide" id="slide-1">extra</section>'
    deck.write_text(deck.read_text().replace('<section class="slide" id="slide-1">', duplicate + '<section class="slide" id="slide-1">', 1))
    manifest["projects"][0]["compare"] = ["narration.json"]
    manifest_path.write_text(json.dumps(manifest))
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest_path, tmp_path / "out")
    assert result.returncode == 1, "Whole deck bytes must be compared for custom paths"
    assert (digest_tree(source), digest_tree(reference)) == original


def test_expansion_is_single_pass():
    assert parity.expand("{project}", {"project": "/copy/{out}", "out": "/output"}) == "/copy/{out}"


def test_unknown_argument_does_not_echo_value(tmp_path):
    result = subprocess.run([sys.executable, str(TOOL), "baseline", "--fixtures", "x", "--out", "y",
                             "--canary-secret=value"], capture_output=True, text=True, cwd=tmp_path)
    assert result.returncode == 2
    assert "canary-secret" not in result.stderr


def test_failed_builder_returns_sanitized_json_and_receipt(tmp_path):
    source, reference, manifest, manifest_path = fixture(tmp_path)
    (source / "builder.py").write_text("raise SystemExit('canary-secret')\n")
    original = digest_tree(source), digest_tree(reference)
    result = invoke(manifest_path, tmp_path / "out")
    assert result.returncode == 1
    assert "canary-secret" not in result.stdout + result.stderr
    assert result.stdout, "A failed builder must still return JSON"
    assert json.loads(result.stdout)["equal"] is False
    assert json.loads((tmp_path / "out/parity-baseline.json").read_text()) == json.loads(result.stdout)
    assert (digest_tree(source), digest_tree(reference)) == original


def test_copy_is_verified_before_builder(tmp_path, monkeypatch):
    source, reference, _, manifest_path = fixture(tmp_path)
    original = digest_tree(source), digest_tree(reference)
    copytree = parity.shutil.copytree

    def corrupt_copy(src, dst, *args, **kwargs):
        copytree(src, dst, *args, **kwargs)
        if Path(dst) == tmp_path / "out/copies/example":
            (Path(dst) / "deck.html").write_text("corrupt copy")

    monkeypatch.setattr(parity.shutil, "copytree", corrupt_copy)
    result = parity.run(manifest_path, tmp_path / "out", "baseline")
    assert not result["equal"]
    assert not (tmp_path / "out/copies/example/built.txt").exists(), "Builder must not run on a damaged copy"
    assert (digest_tree(source), digest_tree(reference)) == original


def test_reusable_run_rejects_stage_path_escape(tmp_path):
    source, reference, _, manifest_path = fixture(tmp_path)
    original = digest_tree(source), digest_tree(reference)
    try:
        parity.run(manifest_path, tmp_path / "out", "../outside")
    except (parity.ParityError, OSError):
        pass
    assert not (tmp_path / "out").exists(), "Invalid stage must fail before output creation"
    assert (digest_tree(source), digest_tree(reference)) == original


@pytest.mark.parametrize("exit_code", [0, 7])
def test_builder_command_receipt_contains_full_output_without_console_leak(tmp_path, exit_code):
    source, _, manifest, manifest_path = fixture(tmp_path, count=2)
    (source / "builder.py").write_text(
        "import sys\nprint('stdout-canary')\nprint('stderr-canary', file=sys.stderr)\n"
        f"sys.exit({exit_code})\n"
    )
    result = invoke(manifest_path, tmp_path / "out")
    assert result.returncode == (1 if exit_code else 0)
    assert "stdout-canary" not in result.stdout + result.stderr
    assert "stderr-canary" not in result.stdout + result.stderr
    payload = json.loads(result.stdout)
    receipts = payload.get("command_receipts", [])
    assert len(receipts) == 1, "Each executed builder needs a command receipt"
    receipt_path = tmp_path / "out" / receipts[0]
    receipt = json.loads(receipt_path.read_text())
    assert receipt["project"] == "example"
    assert receipt["argv"] == manifest["projects"][0]["commands"][0]
    assert receipt["cwd"] == str(tmp_path / "out/copies/example")
    assert receipt["exit_code"] == exit_code
    assert receipt["stdout"] == "stdout-canary\n"
    assert receipt["stderr"] == "stderr-canary\n"
    assert json.loads((tmp_path / "out/parity-baseline.json").read_text()) == payload


def test_undeclared_stage_is_rejected_before_output(tmp_path):
    _, _, _, manifest = fixture(tmp_path)
    result = invoke(manifest, tmp_path / "out", "typo")
    assert result.returncode == 1, "Undeclared stage must fail rather than use baseline"
    assert not (tmp_path / "out").exists()


def test_missing_commands_are_rejected_but_empty_commands_are_valid(tmp_path):
    _, _, manifest, manifest_path = fixture(tmp_path)
    del manifest["projects"][0]["commands"]
    manifest_path.write_text(json.dumps(manifest))
    result = invoke(manifest_path, tmp_path / "missing")
    assert result.returncode == 1, "Absent commands must fail before copying"
    assert not (tmp_path / "missing").exists()
    manifest["projects"][0]["commands"] = []
    manifest_path.write_text(json.dumps(manifest))
    assert invoke(manifest_path, tmp_path / "empty").returncode == 0


def test_builder_uses_declared_cwd_inside_copy(tmp_path):
    source, _, manifest, manifest_path = fixture(tmp_path)
    (source / "build/worker.py").write_text("from pathlib import Path\nPath('worked').write_text('yes')\n")
    project = manifest["projects"][0]
    project["stages"] = {"later": {"cwd": "build", "commands": [[sys.executable, "worker.py"]]}}
    manifest_path.write_text(json.dumps(manifest))
    result = invoke(manifest_path, tmp_path / "out", "later")
    assert result.returncode == 0, "Builder must run from its stage's copied working directory"
    assert (tmp_path / "out/copies/example/build/worked").read_text() == "yes"


@pytest.mark.parametrize("cwd", ["../outside", "missing", "escape"])
def test_builder_cwd_must_be_inside_copied_tree(tmp_path, cwd):
    source, _, manifest, manifest_path = fixture(tmp_path)
    (tmp_path / "outside").mkdir()
    (source / "escape").symlink_to(tmp_path / "outside", target_is_directory=True)
    manifest["projects"][0]["cwd"] = cwd
    manifest_path.write_text(json.dumps(manifest))
    result = invoke(manifest_path, tmp_path / "out")
    assert result.returncode == 1, "Invalid builder cwd must fail"
    assert not (tmp_path / "out/copies/example/built.txt").exists()


@pytest.mark.parametrize("input_kind", ["source", "reference"])
@pytest.mark.parametrize("generated_kind", ["copy", "command_receipt"])
def test_generated_paths_do_not_overlap_inputs(tmp_path, monkeypatch, input_kind, generated_kind):
    source, reference, manifest, manifest_path = fixture(tmp_path, count=2)
    marker = tmp_path / "builder-ran"
    (source / "builder.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n")
    out = tmp_path / "out"
    input_path = out / ("copies" if generated_kind == "copy" else "command-receipts/example")
    input_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source if input_kind == "source" else reference), str(input_path))
    manifest["projects"][0][input_kind] = str(input_path)
    manifest_path.write_text(json.dumps(manifest))
    before = digest_tree(tmp_path)
    copy_attempts = []
    if generated_kind == "copy":
        def stop_copy(*args, **kwargs):
            copy_attempts.append(args)
            raise parity.ParityError("copy attempted")
        monkeypatch.setattr(parity.shutil, "copytree", stop_copy)
    rejected = False
    try:
        parity.run(manifest_path, out, "baseline")
    except parity.ParityError:
        rejected = True
    assert not copy_attempts, "Overlap must be rejected before copying"
    assert not marker.exists(), "Overlap must be rejected before the builder runs"
    assert digest_tree(tmp_path) == before, "Overlap must not change inputs or create receipts"
    assert rejected, "Overlap must be rejected during preflight"


def test_cross_project_overlap_rejected_before_any_builder(tmp_path):
    source, reference, manifest, manifest_path = fixture(tmp_path, count=2)
    marker = tmp_path / "builder-ran"
    (source / "builder.py").write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()\n")
    out = tmp_path / "out"
    second_source = out / "command-receipts/example"
    second_source.parent.mkdir(parents=True)
    shutil.copytree(source, second_source)
    manifest["projects"].append({"id": "other", "source": str(second_source),
                                 "reference": str(reference), "commands": []})
    manifest_path.write_text(json.dumps(manifest))
    before = digest_tree(tmp_path)
    result = invoke(manifest_path, out)
    assert result.returncode == 1
    assert not marker.exists(), "All projects must be checked before the first builder"
    assert not (out / "copies/example").exists(), "All projects must be checked before the first copy"
    assert digest_tree(tmp_path) == before


def test_shared_output_parent_is_allowed_when_destinations_are_disjoint(tmp_path):
    _, _, _, manifest = fixture(tmp_path, count=2)
    result = invoke(manifest, tmp_path)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["originals_unchanged"]
