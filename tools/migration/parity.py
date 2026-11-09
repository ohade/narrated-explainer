#!/usr/bin/env python3
"""Rebuild copied fixture trees and compare their output byte for byte.

Commands are trusted inputs: they execute outside any operating-system sandbox.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys


SECTION = re.compile(rb'<section class="slide[^"]*" id="slide-(\d+)".*?</section>', re.S)
DEFAULT_COMPARE = ("deck.html", "audio", "narration.json", "cues.json", "outline.md",
                   "build/tree-data.json", "build/added.json", "code")
IGNORED = {"__pycache__", ".DS_Store"}


class ParityError(Exception):
    """A fixture or execution failure safe to describe without input values."""


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "parity: invalid arguments; see --help\n")


def inventory(root):
    """Return relative file hashes, excluding transient files."""
    result = {}
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in IGNORED)
        for name in sorted(files):
            if name not in IGNORED:
                path = Path(directory) / name
                result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def split_sections(raw):
    sections = {int(match.group(1)): match.group(0) for match in SECTION.finditer(raw)}
    return sections, SECTION.sub(b'<!--section-->', raw)


def compare_trees(actual, reference, paths=None):
    """Compare all selected bytes and membership, including slide boundaries."""
    actual, reference = Path(actual), Path(reference)
    selected = DEFAULT_COMPARE if paths is None else paths
    differences = []
    for name in selected:
        rel = relative_path(name)
        left, right = actual / rel, reference / rel
        if not left.exists() and not right.exists() and paths is None and name != "deck.html":
            continue
        if left.is_dir() and right.is_dir():
            if inventory(left) != inventory(right):
                differences.append(name)
        elif not left.is_file() or not right.is_file() or left.read_bytes() != right.read_bytes():
            differences.append(name)
    left_deck, right_deck = actual / "deck.html", reference / "deck.html"
    if left_deck.is_file() and right_deck.is_file():
        left_bytes, right_bytes = left_deck.read_bytes(), right_deck.read_bytes()
        left_sections, left_outside = split_sections(left_bytes)
        right_sections, right_outside = split_sections(right_bytes)
        sections_match = left_sections == right_sections
        outside_match = left_outside == right_outside
        whole_match = left_bytes == right_bytes
    else:
        sections_match = outside_match = whole_match = False
    return {"equal": not differences and sections_match and outside_match and whole_match,
            "differences": differences, "sections_equal": sections_match,
            "outside_equal": outside_match, "whole_equal": whole_match}


def relative_path(value):
    if not isinstance(value, str) or not value:
        raise ParityError("Invalid relative path")
    path = Path(value)
    if path.is_absolute() or any(part in ("..", ".") for part in path.parts):
        raise ParityError("Invalid relative path")
    return path


def no_symlink_path(path):
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ParityError("Output paths must not contain symlinks")
    return path


def contains(parent, child):
    return child == parent or parent in child.parents


def expand(value, tokens):
    if not isinstance(value, str):
        raise ParityError("Expected a string")
    return re.sub(r"\{(project|source|reference|public|manifest_dir|out)\}",
                  lambda match: str(tokens[match.group(1)]), value)


def prepare(manifest, manifest_dir, out, stage, public):
    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        raise ParityError("Unsupported manifest schema")
    projects = manifest.get("projects")
    if not isinstance(projects, list) or not projects:
        raise ParityError("Manifest requires projects")
    if stage != "baseline" and not any(
        isinstance(project, dict) and isinstance(project.get("stages"), dict)
        and stage in project["stages"] for project in projects
    ):
        raise ParityError("Undeclared stage")
    prepared, ids = [], set()
    for project in projects:
        if not isinstance(project, dict):
            raise ParityError("Invalid project")
        name = project.get("id")
        if not isinstance(name, str) or not name or name in (".", "..") or Path(name).name != name:
            raise ParityError("Invalid project id")
        if name in ids:
            raise ParityError("Duplicate project id")
        ids.add(name)
        stages = project.get("stages", {})
        if not isinstance(stages, dict) or not isinstance(stages.get(stage, {}), dict):
            raise ParityError("Invalid stage")
        settings = {**project, **stages.get(stage, {})}
        try:
            source = (manifest_dir / project["source"]).resolve(strict=True)
            reference = (manifest_dir / settings["reference"]).resolve(strict=True)
        except (KeyError, TypeError, OSError) as exc:
            raise ParityError("Invalid input tree") from exc
        if not source.is_dir() or not reference.is_dir():
            raise ParityError("Input trees must be directories")
        destination = no_symlink_path(out / "copies" / name)
        if destination.exists() or contains(source, out) or contains(reference, out):
            raise ParityError("Output overlaps an input or already exists")
        tokens = {"project": destination, "source": source, "reference": reference,
                  "public": public or "", "manifest_dir": manifest_dir, "out": out}
        commands = settings.get("commands")
        rewrites = settings.get("rewrites", [])
        compare = settings.get("compare")
        if not isinstance(commands, list) or not all(isinstance(command, list) and command and all(isinstance(x, str) for x in command) for command in commands):
            raise ParityError("Commands must be nonempty argv arrays")
        if not isinstance(rewrites, list) or not all(isinstance(item, dict) and set(item) == {"path", "old", "new"} and all(isinstance(x, str) for x in item.values()) for item in rewrites):
            raise ParityError("Invalid rewrites")
        if compare is not None and (not isinstance(compare, list) or not all(isinstance(x, str) for x in compare)):
            raise ParityError("Invalid compare list")
        for entry in compare or []:
            relative_path(entry)
        for rewrite in rewrites:
            relative_path(expand(rewrite["path"], tokens))
        cwd = settings.get("cwd", ".")
        cwd_path = Path(".") if cwd == "." else relative_path(cwd)
        source_cwd = (source / cwd_path).resolve(strict=True)
        if not contains(source, source_cwd) or not source_cwd.is_dir():
            raise ParityError("Invalid builder working directory")
        for index in range(len(commands)):
            command_receipt = no_symlink_path(out / "command-receipts" / name / f"{index}.json")
            if command_receipt.exists():
                raise ParityError("Command receipt already exists")
        prepared.append((source, reference, destination, tokens, commands, rewrites, compare, cwd_path, name))
    return prepared


def execute_project(project, receipts):
    source, reference, destination, tokens, commands, rewrites, compare, cwd_path, name = project
    shutil.copytree(source, destination, ignore=shutil.ignore_patterns(*IGNORED))
    if inventory(source) != inventory(destination):
        raise ParityError("Copied project does not match source")
    for rewrite in rewrites:
        target = destination / relative_path(expand(rewrite["path"], tokens))
        if not contains(destination, target.resolve()) or target.is_symlink():
            raise ParityError("Rewrite target escapes copied project")
        old, new = expand(rewrite["old"], tokens), expand(rewrite["new"], tokens)
        data = target.read_bytes()
        old_bytes = old.encode("utf-8")
        if not old_bytes or data.count(old_bytes) != 1:
            raise ParityError("Rewrite must match exactly once")
        target.write_bytes(data.replace(old_bytes, new.encode("utf-8"), 1))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    cwd = (destination / cwd_path).resolve(strict=True)
    if not contains(destination, cwd) or not cwd.is_dir():
        raise ParityError("Invalid builder working directory")
    for index, command in enumerate(commands):
        argv = [expand(value, tokens) for value in command]
        result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, check=False)
        relative_receipt = Path("command-receipts") / name / f"{index}.json"
        receipt = no_symlink_path(tokens["out"] / relative_receipt)
        receipt.parent.mkdir(parents=True, exist_ok=True)
        with receipt.open("x", encoding="utf-8") as stream:
            json.dump({"project": name, "argv": argv, "cwd": str(cwd),
                       "exit_code": result.returncode,
                       "stdout": result.stdout.decode("utf-8", errors="surrogateescape"),
                       "stderr": result.stderr.decode("utf-8", errors="surrogateescape")}, stream)
        receipts.append(relative_receipt.as_posix())
        if result.returncode:
            raise ParityError("Builder command failed")
    return compare_trees(destination, reference, compare)


def run(manifest_path, out_path, stage, public=None):
    if not isinstance(stage, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", stage):
        raise ParityError("Invalid stage")
    manifest_path = Path(manifest_path).resolve(strict=True)
    manifest_dir = manifest_path.parent
    out = no_symlink_path(out_path)
    with manifest_path.open(encoding="utf-8") as stream:
        manifest = json.load(stream)
    projects = prepare(manifest, manifest_dir, out, stage, public)
    receipt = no_symlink_path(out / ("parity-" + stage + ".json"))
    if receipt.exists():
        raise ParityError("Receipt already exists")
    generated = [receipt]
    for _, _, destination, _, commands, _, _, _, name in projects:
        generated.append(destination)
        generated.extend(out / "command-receipts" / name / f"{index}.json"
                         for index in range(len(commands)))
    inputs_to_protect = [path for project in projects for path in project[:2]]
    if any(contains(input_path, output_path) or contains(output_path, input_path)
           for input_path in inputs_to_protect for output_path in generated):
        raise ParityError("Output overlaps an input or already exists")
    inputs = {path: inventory(path) for item in projects for path in item[:2]}
    result = {"schema": 1, "stage": stage, "projects": [], "command_receipts": []}
    failure = None
    try:
        for project in projects:
            result["projects"].append(execute_project(project, result["command_receipts"]))
    except (ParityError, OSError, ValueError) as exc:
        failure = exc
    originals_unchanged = all(inventory(path) == before for path, before in inputs.items())
    result["originals_unchanged"] = originals_unchanged
    result["equal"] = failure is None and originals_unchanged and all(p["equal"] for p in result["projects"])
    if failure:
        result["error"] = "fixture execution failed"
    out.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(result, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument("stage", help="manifest stage name")
    parser.add_argument("--fixtures", required=True, help="manifest JSON file")
    parser.add_argument("--out", required=True, help="output directory")
    parser.add_argument("--public", help="public candidate directory")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.stage):
        parser.error("invalid stage name")
    try:
        result = run(args.fixtures, args.out, args.stage, args.public)
    except (ParityError, OSError, ValueError, json.JSONDecodeError):
        print("parity: unable to process fixture; check input and output paths", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, sort_keys=True))
    return 0 if result["equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
