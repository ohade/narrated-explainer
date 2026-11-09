#!/usr/bin/env python3
"""Named gate: Narrated Explainer public/private release, step 11 (2026-11-10).

Scan outgoing Git trees/messages, tracked files and distributions for private text
and credentials. Agent-facing Tier B CLI: JSON stdout, sanitized errors, 0 clean,
1 blocked/incomplete, 2 invalid arguments, 130 interrupted. Only --out persists;
the isolated temporary inventory is removed after the scan.
"""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


MEDIA = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".mp3", ".wav", ".ogg", ".mp4"}
ARCHIVES = (".whl", ".zip", ".tar.gz", ".tgz", ".tar")


class ScanError(Exception):
    """A scan could not establish a clean release; messages contain no input data."""


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "public-clean: invalid arguments; see --help\n")


def git(repo, *arguments):
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment["GIT_OPTIONAL_LOCKS"] = "0"
    result = subprocess.run(["git", "-C", str(repo), *arguments],
                            capture_output=True, timeout=30, env=environment)
    if result.returncode:
        raise ScanError("git-read-failed")
    return result.stdout


def tree_items(repo, revision, blobs):
    items = []
    for entry in git(repo, "ls-tree", "-r", "-z", revision).split(b"\0"):
        if not entry:
            continue
        metadata, name = entry.split(b"\t", 1)
        _mode, kind, oid = metadata.split()
        if kind != b"blob":
            raise ScanError("unsupported-tracked-object")
        if oid not in blobs:
            blobs[oid] = git(repo, "cat-file", "blob", oid.decode("ascii"))
        label = f"history/{revision}/{name.decode('utf-8', errors='replace')}"
        items.append((label, blobs[oid]))
    return items


def repository_items(repo, base):
    base_oid = git(repo, "rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    git(repo, "merge-base", "--is-ancestor", base_oid, "HEAD")
    commits = git(repo, "rev-list", "--reverse", base_oid + "..HEAD").decode().splitlines()
    items, blobs = [], {}
    for revision in commits:
        items.append((f"commit/{revision}", git(repo, "cat-file", "commit", revision)))
        items.extend(tree_items(repo, revision, blobs))
    for name in git(repo, "ls-files", "-z").split(b"\0"):
        if not name:
            continue
        relative = name.decode("utf-8", errors="strict")
        path = repo / relative
        data = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
        items.append(("tracked/" + relative, data))
    return commits, items


def distribution_items(repo):
    items, distributions = [], []
    for path in sorted((repo / "dist").rglob("*")):
        if not path.is_file():
            continue
        label = path.relative_to(repo).as_posix()
        distributions.append(label)
        items.append((label, path.read_bytes()))
    return distributions, items


def archive_items(label, data):
    if label.endswith((".whl", ".zip")):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return [(label + "!" + entry.filename, archive.read(entry))
                    for entry in archive.infolist() if not entry.is_dir()]
    items = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
        for entry in archive.getmembers():
            metadata = {"name": entry.name, "linkname": entry.linkname, "pax_headers": entry.pax_headers}
            items.append((label + "!" + entry.name + "!metadata", json.dumps(metadata, ensure_ascii=False).encode()))
            if entry.isfile():
                with archive.extractfile(entry) as stream:
                    items.append((label + "!" + entry.name, stream.read()))
    return items


def expand_archives(items):
    expanded, seen = list(items), set()
    # Append members to the same queue so nested archives share the history/current path.
    for label, data in expanded:
        if not label.endswith(ARCHIVES):
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest not in seen:
            seen.add(digest)
            expanded.extend(archive_items(label, data))
    return expanded


def stage_items(items, terms, directory):
    findings, assets, labels = [], {}, {}
    content_files, sensitive_labels = {}, set()
    for label, data in items:
        digest = hashlib.sha256(data).hexdigest()
        if any(term in (label.encode() + b"\n" + data).lower() for term in terms):
            findings.append({"kind": "private-term", "file": label})
        if any(term in label.encode().lower() for term in terms):
            sensitive_labels.add(label)
        if Path(label).suffix.lower() in MEDIA:
            assets.setdefault(digest, {"file": label, "sha256": digest, "bytes": len(data)})
        # Opaque staging names protect scanner output; scan the original names as data too.
        path_name = f"path-{len(labels):06d}"
        (directory / path_name).write_bytes(label.encode())
        labels[path_name] = label
        name = content_files.get(digest)
        if name is None:
            name = f"blob-{len(content_files):06d}"
            (directory / name).write_bytes(data)
            content_files[digest] = name
            labels[name] = label
    return findings, list(assets.values()), labels, sensitive_labels, len(content_files)


def scan_secrets(directory, report_path, repo):
    executable = shutil.which("gitleaks")
    if executable is None:
        raise ScanError("missing-gitleaks")
    configuration = repo / ".gitleaks.toml"
    options, configuration_digest = [], None
    if configuration.is_file():
        options = ["--config", str(configuration)]
        configuration_digest = hashlib.sha256(configuration.read_bytes()).hexdigest()
    result = subprocess.run(
        [executable, "dir", str(directory), "--redact", "--no-banner",
         "--report-format", "json", "--report-path", str(report_path), *options],
        capture_output=True, timeout=120,
    )
    if result.returncode not in {0, 1}:
        raise ScanError("secret-scanner-failed")
    if not report_path.is_file():
        raise ScanError("secret-scanner-report-missing")
    rows = json.loads(report_path.read_text())
    if not isinstance(rows, list) or (result.returncode == 1 and not rows):
        raise ScanError("secret-scanner-report-invalid")
    return {"exit_code": result.returncode, "configuration_sha256": configuration_digest}, rows


def secret_findings(directory, labels, report_path, repo):
    information, rows = scan_secrets(directory, report_path, repo)
    findings, sensitive_labels = [], set()
    for row in rows:
        name = Path(row["File"]).name
        if name not in labels:
            raise ScanError("secret-scanner-path-unmapped")
        findings.append({"kind": "secret", "file": labels[name]})
        value = row["Secret"]
        if not isinstance(value, str) or not value:
            raise ScanError("secret-scanner-report-invalid")
        # Redacted values cannot prove any original filename safe. Use stable opaque
        # IDs for all labels in that result, including unrelated asset/archive names.
        if value == "REDACTED":
            sensitive_labels.update(labels.values())
        else:
            sensitive_labels.update(label for label in labels.values() if value in label)
        if name.startswith("path-"):
            sensitive_labels.add(labels[name])
    return information, findings, sensitive_labels


def safe_label(label, sensitive_labels):
    if label in sensitive_labels:
        return "redacted-path:" + hashlib.sha256(label.encode()).hexdigest()
    return label


def scan(repo, deny_file, base):
    terms = [line.strip().encode().lower() for line in deny_file.read_text().splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    if not terms:
        raise ScanError("private-terms-empty")
    commits, items = repository_items(repo, base)
    distributions, archived = distribution_items(repo)
    items.extend(archived)
    items = expand_archives(items)
    with tempfile.TemporaryDirectory(prefix="public-clean-") as temporary:
        root = Path(temporary)
        content = root / "content"
        content.mkdir()
        findings, assets, labels, sensitive_labels, unique_contents = stage_items(items, terms, content)
        secrets, secret_rows, secret_labels = secret_findings(content, labels, root / "secrets.json", repo)
    findings.extend(secret_rows)
    sensitive_labels.update(secret_labels)
    for row in findings + assets:
        row["file"] = safe_label(row["file"], sensitive_labels)
    return {"schema": 1, "clean": not findings and secrets["exit_code"] == 0,
            "commits": commits, "items_scanned": len(items), "unique_contents": unique_contents,
            "distributions": [safe_label(label, sensitive_labels) for label in distributions], "findings": findings,
            "manual_assets": assets, "gitleaks": secrets}


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(report, stream, sort_keys=True)
        stream.write("\n")
    temporary.replace(path)


def input_paths(args):
    try:
        repo, deny, out = (Path(value).resolve() for value in (args.repo, args.deny_file, args.out))
        root = Path(git(repo, "rev-parse", "--show-toplevel").decode().strip()).resolve()
        metadata = [Path(git(root, "rev-parse", "--path-format=absolute", flag).decode().strip()).resolve()
                    for flag in ("--git-dir", "--git-common-dir")]
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        raise ScanError("input-resolution-failed") from error
    if out == deny or any(out == protected or protected in out.parents for protected in [root, *metadata]):
        raise ScanError("output-overlaps-input")
    return root, deny, out


def main(argv=None):
    parser = SafeParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="Git worktree to scan")
    parser.add_argument("--deny-file", required=True, help="private literal terms, one per line")
    parser.add_argument("--base", required=True, help="public base commit, excluded from outgoing history")
    parser.add_argument("--out", required=True, help="private JSON report outside the worktree")
    args = parser.parse_args(argv)
    try:
        repo, deny, out = input_paths(args)
    except ScanError as error:
        print(json.dumps({"schema": 1, "clean": False, "error": str(error)}))
        return 1
    try:
        report = scan(repo, deny, args.base)
    except KeyboardInterrupt:
        return 130
    except ScanError as error:
        report = {"schema": 1, "clean": False, "error": str(error)}
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError,
            zipfile.BadZipFile, tarfile.TarError):
        report = {"schema": 1, "clean": False, "error": "scan-incomplete"}
    try:
        write_report(out, report)
    except OSError:
        print("public-clean: unable to write report", file=sys.stderr)
        return 1
    print(json.dumps(report, sort_keys=True))
    return 0 if report["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
