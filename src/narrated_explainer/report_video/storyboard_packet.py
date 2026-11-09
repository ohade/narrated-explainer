#!/usr/bin/env python3
"""Emit only source-bound claims for a blind checker, never Director reasoning."""
import hashlib
import json
from pathlib import Path
import sys

from .facts import source_path


def packet(project):
    from .nvideo import load, report_root
    project = Path(project).resolve()
    root = report_root(project)
    evidence = json.loads((root / "facts.json").read_text())
    ns = load(project)
    sources = sorted(set(evidence.get("sources", [row["file"] for row in evidence["facts"]])))
    claims, scenes = [], []
    for scene in ns["SCENES"]:
        sentences = [s if isinstance(s, str) else s[0] for s in scene["sentences"]]
        claims += [{"scene":scene["id"], "sentence":index, "text":sentence}
                   for index, sentence in enumerate(sentences)]
        scenes.append({"id":scene["id"], "title":scene["title"], "color":scene.get("color", "sky"),
                       "facts":scene.get("facts", []), "sentences":sentences})
    semantics = {"scenes":scenes, "SAY":ns.get("SAY", {}), "KEEP_CAPS":ns.get("KEEP_CAPS", []),
                 "title":ns["TITLE"], "subtitle":ns["SUBTITLE"], "meta":ns["META"],
                 "source_sha":{file:hashlib.sha256(source_path(root, file).read_bytes()).hexdigest() for file in sources}}
    return {"claims":claims, "sources":sources,
            "semantic_sha":hashlib.sha256(json.dumps(semantics, sort_keys=True).encode()).hexdigest()}


def validate_factcheck(root, claims, checked):
    issues = []
    def issue(code, message):
        issues.append({"gate":"factcheck", "code":code, "message":message})
    if checked.get("semantic_sha") != claims["semantic_sha"]:
        issue("factcheck_stale", "Narration, labels, facts or source content changed after fact checking")
    rows = checked.get("rows", [])
    expected = {(row["scene"], row["sentence"]) for row in claims["claims"]}
    actual = [(row.get("scene"), row.get("sentence")) for row in rows]
    if set(actual) != expected or len(actual) != len(expected) or not checked.get("complete"):
        issue("factcheck_coverage", "Fact checker must cover every sentence exactly once")
    if not checked.get("ok") or any(row.get("verdict") != "supported" for row in rows):
        issue("factcheck_verdict", "Every sentence must be supported")
    for row in rows:
        try:
            file, quote = row.get("source"), row.get("quote")
            if file not in claims["sources"] or not isinstance(quote, str) or not quote.strip():
                raise ValueError("Quote has no indexed source")
            if quote not in source_path(root, file).read_text():
                raise ValueError("Quote does not occur verbatim in its source")
        except (ValueError, OSError, TypeError) as error:
            issue("factcheck_quote", str(error))
    return issues


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: storyboard_packet.py VIDEO_DIR")
    print(json.dumps(packet(Path(sys.argv[1])), indent=2))
