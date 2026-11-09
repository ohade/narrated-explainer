#!/usr/bin/env python3
"""Verify the REPORT design profile inside a finished bilingual HTML report.

Checks, in order:
  1. TOKENS PRESENT   the :root block defines every token the profile requires.
  2. NO DRIFT         each token's value equals the value in report-tokens.css.
  3. CONTRAST         every declared text and control pair meets WCAG 2.1 AA.
  4. CONTROL EDGE     the language buttons are bounded by --edge, not --hairline.
  5. NO STRAY COLOUR  no hex literal in <style> outside the :root block.
  6. SVG INK          every <text fill="#..."> in an inline chart meets 4.5:1.

Exit 0 = every check ran and passed.
Exit 1 = a check ran and failed.
Exit 2 = harness failure: a file is missing, unparseable, or a check could not
         run. Never exits 0 for a check that did not execute.

Usage:  verify-report-design.py <report.html> [more.html ...]
        verify-report-design.py --self-test
"""
import re
import sys
import pathlib
import tempfile
from importlib.resources import files

NORMAL_AA = 4.5   # body text
LARGE_AA = 3.0    # >=18.66px bold or >=24px
NONTEXT_AA = 3.0  # control boundaries and meaningful graphics

SOURCE_CSS = files("narrated_explainer.deck").joinpath("resources", "report-tokens.css")

REQUIRED = [
    "--surface-page", "--surface-raised", "--surface-sunken",
    "--ink", "--ink-2", "--ink-3", "--hairline", "--edge",
    "--ok-fg", "--ok-bg", "--warn-fg", "--warn-bg",
    "--stop-fg", "--stop-bg", "--info-fg", "--info-bg",
]

TEXT_PAIRS = [
    ("--ink", "--surface-page"), ("--ink", "--surface-sunken"),
    ("--ink-2", "--surface-page"), ("--ink-2", "--surface-sunken"),
    ("--ink-3", "--surface-page"), ("--ink-3", "--surface-sunken"),
    ("--ok-fg", "--ok-bg"), ("--warn-fg", "--warn-bg"),
    ("--stop-fg", "--stop-bg"), ("--info-fg", "--info-bg"),
    ("--ok-fg", "--surface-page"), ("--warn-fg", "--surface-page"),
    ("--stop-fg", "--surface-page"), ("--info-fg", "--surface-page"),
    # the active language button: page-white label on the accent fill
    ("--surface-page", "--info-fg"),
]
# --edge bounds real controls, so it carries the non-text requirement.
# --hairline is decorative and deliberately absent: it must never be the only
# thing marking a control, which check 4 enforces structurally.
CONTROL_PAIRS = [("--edge", "--surface-page"), ("--edge", "--surface-sunken")]


def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_colour):
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6:
        raise ValueError(f"not a hex colour: {hex_colour}")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def ratio(fg, bg):
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


class Harness(Exception):
    """A check could not be run. Must never be reported as a pass."""


def style_blocks(html):
    blocks = re.findall(r"<style[^>]*>(.*?)</style>", html, re.S | re.I)
    if not blocks:
        raise Harness("no <style> element found")
    return blocks


def root_block(css):
    m = re.search(r":root\s*\{(.*?)\n\s*\}", css, re.S)
    if not m:
        raise Harness(":root block not found in <style>")
    return m.group(1), m.span()


def tokens_from(text):
    return {n: v.lower() for n, v in
            re.findall(r"(--[a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\s*;", text)}


def check_report(path):
    """Return (checks_run, [failure strings]). Raise Harness if a check cannot run."""
    if not path.is_file():
        raise Harness(f"no such file: {path}")
    html = path.read_text(encoding="utf-8")
    if not SOURCE_CSS.is_file():
        raise Harness(f"source of truth missing: {SOURCE_CSS}")
    source = tokens_from(SOURCE_CSS.read_text(encoding="utf-8"))
    if not source:
        raise Harness(f"source of truth defined no tokens: {SOURCE_CSS}")

    css = "\n".join(style_blocks(html))
    body, (r0, r1) = root_block(css)
    tok = tokens_from(body)
    if not tok:
        raise Harness(":root defined no colour tokens")

    run, fails = 0, []

    # 1 + 2 -- present, and equal to the source of truth
    for name in REQUIRED:
        run += 1
        if name not in tok:
            fails.append(f"token missing from :root: {name}")
        elif name not in source:
            raise Harness(f"{name} required but absent from {SOURCE_CSS.name}")
        elif tok[name] != source[name]:
            fails.append(f"drift: {name} is {tok[name]}, "
                         f"{SOURCE_CSS.name} says {source[name]}")

    # 3 -- contrast
    for fg, bg in TEXT_PAIRS:
        run += 1
        if fg not in tok or bg not in tok:
            continue  # already reported as missing above
        v = ratio(tok[fg], tok[bg])
        if v < NORMAL_AA:
            fails.append(f"contrast: {fg} on {bg} = {v:.2f}:1, needs {NORMAL_AA}")
    for fg, bg in CONTROL_PAIRS:
        run += 1
        if fg not in tok or bg not in tok:
            continue
        v = ratio(tok[fg], tok[bg])
        if v < NONTEXT_AA:
            fails.append(f"control contrast: {fg} on {bg} = {v:.2f}:1, needs {NONTEXT_AA}")

    # 4 -- the language buttons must be bounded by --edge
    run += 1
    m = re.search(r"\.langbar\s+button\s*\{(.*?)\}", css, re.S)
    if not m:
        raise Harness(".langbar button rule not found; cannot check the control edge")
    rule = m.group(1)
    bm = re.search(r"(?<!-)\bborder\s*:\s*[^;]*var\(\s*(--[a-z0-9-]+)\s*\)", rule)
    if not bm:
        fails.append(".langbar button: border does not resolve to a token")
    elif bm.group(1) != "--edge":
        fails.append(f".langbar button: bounded by {bm.group(1)}, must be --edge "
                     f"(a control boundary carries the {NONTEXT_AA}:1 rule)")

    # 5 -- no hex literal in <style> outside :root
    run += 1
    outside = css[:r0] + css[r1:]
    outside = re.sub(r"/\*.*?\*/", "", outside, flags=re.S)
    stray = sorted(set(re.findall(r"#[0-9a-fA-F]{3,8}\b", outside)))
    if stray:
        fails.append(f"hex literal in <style> outside :root: {', '.join(stray)}")

    # 6 -- inline chart text.
    # A checker cannot infer what an SVG label sits on: the backdrop is whatever
    # shape happens to be painted underneath it, which needs layout. So the page
    # background is the assumption, and a label that sits on anything else must
    # say so with data-on="#RRGGBB". Declaring it is the author's job; checking
    # the declaration is this function's job. An undeclared label that fails is
    # reported as needing a declaration, not silently skipped.
    page = tok.get("--surface-page", "#ffffff")
    labels = re.findall(
        r"<(text|g)\b([^>]*\bfill=\"#[0-9a-fA-F]{3,6}\"[^>]*)>(.*?)</\1>", html, re.S)
    for tag, attrs, inner in labels:
        if tag == "g" and "<text" not in inner:
            continue  # a <g> of shapes, not of labels
        fill = re.search(r"\bfill=\"(#[0-9a-fA-F]{3,6})\"", attrs).group(1)
        on = re.search(r"\bdata-on=\"(#[0-9a-fA-F]{3,6})\"", attrs)
        run += 1
        backdrop = on.group(1) if on else page
        v = ratio(fill, backdrop)
        if v >= NORMAL_AA:
            continue
        where = f"svg <{tag}> label fill {fill}"
        if on:
            fails.append(f"{where} on declared backdrop {backdrop} "
                         f"= {v:.2f}:1, needs {NORMAL_AA}")
        else:
            fails.append(f"{where} = {v:.2f}:1 against the page {page}, needs "
                         f"{NORMAL_AA}. If it sits on a filled shape, declare it "
                         f'with data-on="#RRGGBB" so this can be checked.')
    return run, fails


def self_test():
    """Prove the checker is non-tautological: a broken page must fail it."""
    good = """<style>:root {
      --surface-page:#ffffff; --surface-raised:#ffffff; --surface-sunken:#f4f4f2;
      --ink:#16191d; --ink-2:#565e6a; --ink-3:#666f7b;
      --hairline:#e2e2df; --edge:#8b8b87;
      --ok-fg:#1c6b45; --ok-bg:#e8f4ee; --warn-fg:#845400; --warn-bg:#fdf2de;
      --stop-fg:#a3282a; --stop-bg:#fdeaea; --info-fg:#37477a; --info-bg:#edf0f9;
    }
    .langbar button { border: 1px solid var(--edge); }
    </style>"""
    cases = [
        ("clean page", good, 0),
        ("edge swapped for hairline", good.replace(
            "border: 1px solid var(--edge)", "border: 1px solid var(--hairline)"), 1),
        ("ink-3 darkened below AA", good.replace("--ink-3:#666f7b", "--ink-3:#8b939f"), 1),
        ("stray hex outside :root", good.replace(
            ".langbar button {", "a { color:#2b5cd9; }\n    .langbar button {"), 1),
        ("token deleted", good.replace("--stop-bg:#fdeaea;", ""), 1),
        ("svg label on page, legible", good +
         '<svg><text fill="#565e6a">axis</text></svg>', 0),
        ("svg label on page, illegible", good +
         '<svg><text fill="#ffffff">axis</text></svg>', 1),
        ("svg label, backdrop declared and legible", good +
         '<svg><text fill="#ffffff" data-on="#37477a">badge</text></svg>', 0),
        ("svg label, backdrop declared but illegible", good +
         '<svg><text fill="#ffffff" data-on="#f4f4f2">badge</text></svg>', 1),
    ]
    temporary = tempfile.TemporaryDirectory(prefix="design-self-test-")
    tmp = pathlib.Path(temporary.name) / "selftest.html"
    bad = 0
    for label, doc, want in cases:
        tmp.write_text(doc, encoding="utf-8")
        try:
            _, fails = check_report(tmp)
            got = 1 if fails else 0
        except Harness as exc:
            print(f"  HARNESS during self-test '{label}': {exc}", file=sys.stderr)
            temporary.cleanup()
            return 2
        mark = "ok  " if got == want else "SELF-TEST FAILED"
        if got != want:
            bad += 1
        print(f"  {mark}  {label:32s} expected exit {want}, got {got}")
        if got != want and fails:
            for f in fails:
                print(f"           {f}")
    temporary.cleanup()
    if bad:
        print(f"\n{bad} self-test case(s) wrong. The checker cannot be trusted.")
        return 2
    print("\nSelf-test passed: the checker rejects each planted defect and accepts the clean page.")
    return 0


def main(argv):
    args = argv[1:]
    if not args:
        print(__doc__)
        return 2
    if args[0] == "--self-test":
        return self_test()

    worst, total = 0, 0
    for name in args:
        path = pathlib.Path(name)
        print(f"\n{path.name}")
        try:
            run, fails = check_report(path)
        except Harness as exc:
            print(f"  HARNESS FAILURE: {exc}", file=sys.stderr)
            return 2
        except (ValueError, re.error) as exc:
            print(f"  HARNESS FAILURE: {exc}", file=sys.stderr)
            return 2
        total += run
        if fails:
            worst = max(worst, 1)
            for f in fails:
                print(f"  FAIL  {f}")
        else:
            print(f"  ok    {run} checks")
    print(f"\n{total} checks across {len(args)} file(s).")
    print("All checks hold." if worst == 0 else "FAILED.")
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv))
