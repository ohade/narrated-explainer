"""Source-bound numeric evidence and generic illustration prompt checks."""
import json
from pathlib import Path
import re

# Dates and ticket-like identifiers are single values, not loose digit runs.
VALUE = re.compile(r"[A-Z][A-Z0-9]*-\d+|\d{4}-\d{2}-\d{2}|(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.])\d+(?:\.\d+)?")


def numbers(text):
    return VALUE.findall(text)


def contains_value(text, value):
    # Use the collector's tokens: units may touch a number, dates and ids stay whole.
    return str(value) in numbers(text)


def collect(report):
    report = Path(report).resolve()
    rows, names, sources = [], set(), []
    for path in sorted(report.rglob("*")):
        if not path.is_file() or path.suffix not in {".md", ".json"}:
            continue
        if any((parent / "engine.json").is_file() for parent in path.parents
               if parent != report and parent.is_relative_to(report)):
            continue
        if path.name in {"facts.json", "check.json", "run.json", "video.json", "engine.json", "factcheck.json", "qa.json",
                         "lint.json", "build.json", "render.json", "timings.json"} or path.name.endswith(
                             (".error.json", ".cues.json", ".image.json", ".paths.json", ".review.json")):
            continue
        text = path.read_text(encoding="utf-8")
        sources.append(str(path.relative_to(report)))
        for line, content in enumerate(text.splitlines(), 1):
            for value in numbers(content):
                rows.append({"value": value, "file": str(path.relative_to(report)), "line": line,
                             "sentence": content.strip()})
        if path.suffix == ".json":
            def find_names(obj):
                if isinstance(obj, dict):
                    for key, value in obj.items():
                        if re.search(r"name$", key, re.I) and isinstance(value, str) and value.strip():
                            names.add(value.strip())
                        find_names(value)
                elif isinstance(obj, list):
                    for value in obj:
                        find_names(value)
            find_names(json.loads(text))
        for match in re.finditer(r"\b(?:Partner|Publisher|Advertiser|Account|Site)\s*(?:name)?\s*[:=]\s*([^\n|]+)", text):
            names.add(match.group(1).strip())
    result = {"report": str(report), "facts": rows, "names": sorted(names), "sources": sources}
    (report / "facts.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def source_path(report, relative):
    root = Path(report).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("fact source must be a file inside the report: " + str(relative))
    return path


def validate_prompt(prompt, names):
    """Reject generic hazards and the caller's names or sensitive terms."""
    issues = []
    if not isinstance(prompt, str) or not prompt.strip():
        return ["illustration prompt is empty"]
    if re.search(r"\d|\b[A-Z]+-\d+", prompt):
        issues.append("illustration prompt contains digits or a ticket")
    if re.search(r"(?:https?://|/Users/|\blocalhost\b)", prompt, re.I):
        issues.append("illustration prompt contains an internal identifier or path")
    for name in names:
        if name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", prompt, re.I):
            issues.append("illustration prompt contains a name from facts.json")
    return issues
