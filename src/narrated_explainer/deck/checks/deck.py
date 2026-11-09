"""Public deck checker; delivery is strict unless intermediate is requested."""
import argparse
import json
from pathlib import Path

from .browser import HarnessError, find_chrome
from .design import Harness
from .slides import check_deck


def main(argv=None, *, default_profile="delivery"):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--html", default="deck.html")
    parser.add_argument("--profile", choices=("intermediate", "delivery"), default=default_profile)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--chrome", help="Explicit local Chrome or Chromium executable")
    args = parser.parse_args(argv)
    checks = []
    errors = []
    browser_identity = "not-used"
    status = 0
    try:
        page = args.directory / args.html
        raw = page.read_text(encoding="utf-8")
        checks.extend({"name": name, "ok": ok} for name, ok in check_deck(args.directory, raw))
        if args.profile == "delivery":
            from . import bilingual, design
            chrome = args.chrome or find_chrome()
            browser_identity = "explicit" if args.chrome else "path"
            if not chrome:
                raise HarnessError("browser executable unavailable")
            results = bilingual.check(page, chrome)
            checks.append({"name": "bilingual and browser", "ok": all(result != "FAIL" for result, _ in results)})
            _, failures = design.check_report(page)
            checks.append({"name": "report design", "ok": not failures})
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, HarnessError, Harness) as exc:
        errors.append(type(exc).__name__)
        status = 2
    if not status and any(not check["ok"] for check in checks):
        status = 1
    report = {"schema": 1, "ok": status == 0, "profile": args.profile,
              "checks": checks, "errors": errors, "harness": {"browser": browser_identity}}
    if args.json:
        print(json.dumps(report))
    else:
        for check in checks:
            print(("PASS " if check["ok"] else "FAIL ") + check["name"])
        for error in errors:
            print("HARNESS ERROR " + error)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
