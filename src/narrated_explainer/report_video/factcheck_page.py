#!/usr/bin/env python3
"""Fact check: every number in the video's narration, SVG text and tooltips must appear in a
context file. A number matches only as a whole token (1.16 does not match inside 11.16 or 1.165).
Exit 0 when none is missing; exit 1 lists the missing ones."""
import argparse
import html
import json
import re
import sys
from pathlib import Path

NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def numbers(text):
    return NUM.findall(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('page', type=Path)
    parser.add_argument('context', type=Path, nargs='+')
    args = parser.parse_args(argv)
    page = args.page.read_text(encoding="utf-8")
    sources = []
    for p in args.context:
        if not p.is_file():
            print(f"missing context file: {p}", file=sys.stderr)
            return 2
        sources.append(p.read_text(encoding="utf-8"))
    corpus = "\n".join(sources)

    tl = json.loads(re.search(r'<script id="tl" type="application/json">(.*?)</script>', page, re.S)
                    .group(1).replace("<\\/", "</"))
    items = []  # (where, text)
    for i, s in enumerate(tl["sentences"]):
        items.append((f"narration {i + 1}", html.unescape(re.sub(r"<[^>]+>", "", s["html"]))))
    stage = re.search(r'<div class="stage" id="stage">(.*?)</div>\s*<button', page, re.S).group(1)
    for m in re.finditer(r"<text\b[^>]*>(.*?)</text>", stage, re.S):
        items.append(("svg text", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))))
    for m in re.finditer(r'data-tip="([^"]*)"', stage):
        items.append(("tooltip", html.unescape(m.group(1))))
    for m in re.finditer(r'data-count="([^"]*)"[^>]*data-suf="([^"]*)"', stage):
        items.append(("count-up", m.group(1)))

    checked, missing, seen = 0, [], {}
    for where, text in items:
        for tok in numbers(text):
            checked += 1
            if tok not in seen:
                pat = r"(?<![\d.,])" + re.escape(tok) + r"(?![\d]|[.,]\d)"
                seen[tok] = re.search(pat, corpus) is not None
            if not seen[tok]:
                missing.append((tok, where, text.strip()[:90]))
    print(f"checked {checked} number tokens ({len(seen)} distinct) from {len(items)} text items "
          f"against {len(args.context)} context files")
    if missing:
        print(f"MISSING {len(missing)}:")
        for tok, where, text in missing:
            print(f"  {tok!r} in {where}: {text}")
        return 1
    print("missing: none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
