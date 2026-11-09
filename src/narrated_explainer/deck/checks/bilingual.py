"""Bilingual structure, direction and accessibility verifier."""
import argparse
import pathlib
import sys
import tempfile


from .static import external_asset_issues, content_security_policy_issues
from .browser import HarnessError, MAX_REPORT_BYTES, run, instrument_report, find_chrome

def check(path, chrome):
    src = pathlib.Path(path).resolve()
    try:
        report_size = src.stat().st_size
    except OSError as exc:
        return [("FAIL", f"{src.name}: cannot stat report — {exc}")]
    if report_size > MAX_REPORT_BYTES:
        return [("FAIL", f"{src.name}: report exceeds {MAX_REPORT_BYTES} bytes")]
    try:
        html = src.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        return [("FAIL", f"{src.name}: invalid UTF-8 — {exc}")]
    if "</body>" not in html:
        return [("FAIL", f"{src.name}: no </body>; not a complete HTML document")]

    results = []

    def add(ok, name, detail=""):
        results.append(("PASS" if ok else "FAIL", f"{name}{' — ' + detail if detail else ''}"))

    external_assets = external_asset_issues(html)
    add(not external_assets, "no external runtime assets", ", ".join(external_assets))
    csp_issues = content_security_policy_issues(html)
    add(not csp_issues, "restrictive offline Content-Security-Policy", ", ".join(csp_issues))

    with tempfile.TemporaryDirectory(prefix="bilingual-check-") as temporary:
        tmp = pathlib.Path(temporary)
        probe_file = tmp / "probe.html"
        probe_file.write_text(instrument_report(html), encoding="utf-8")
        base = probe_file.as_uri()
        fresh = run(chrome, base, tmp / "profile-fresh")
        en = run(chrome, base + "#en", tmp / "profile-en")
        he = run(chrome, base + "#he", tmp / "profile-he")

        persistence_profile = tmp / "profile-persistence"
        run(chrome, base + "?probe_leave=he#he", persistence_profile)
        persisted = run(chrome, base + "?probe_leave=he", persistence_profile)
        precedence = run(chrome, base + "?probe_leave=he#en", persistence_profile)

    network_attempts = sorted(
        {
            attempt
            for probe in (fresh, en, he, persisted, precedence)
            for attempt in probe.get("networkAttempts", [])
        }
    )
    add(
        not network_attempts,
        "report JavaScript makes no runtime network attempts",
        ", ".join(network_attempts[:5]),
    )

    add(fresh["initial"]["heCount"] > 0 and fresh["initial"]["enCount"] > 0,
        "both languages present",
        f"en nodes={fresh['initial']['enCount']} he nodes={fresh['initial']['heCount']}")

    pairing = fresh["initial"]["pairing"]
    if pairing["mode"] == "siblings":
        add(pairing["pairedGroups"] > 0 and pairing["badGroups"] == 0
            and pairing["unmarkedText"] == 0,
            "translation siblings are paired",
            f"groups={pairing['pairedGroups']} mismatches={pairing['badGroups']} "
            f"unmarked={pairing['unmarkedText']}"
            + (f" samples={pairing['unmarkedSamples']}" if pairing["unmarkedText"] else ""))
    else:
        structure_matches = pairing["structureMatches"]
        add(
            pairing["enPanels"] == pairing["hePanels"] == 1
            and pairing["enText"] > 0
            and pairing["heText"] > 0
            and pairing["enEmpty"] == 0
            and pairing["heEmpty"] == 0
            and structure_matches,
            "translation panels are complete and structurally paired",
            f"panels={pairing['enPanels']}/{pairing['hePanels']} "
            f"text={pairing['enText']}/{pairing['heText']} "
            f"empty={pairing['enEmpty']}/{pairing['heEmpty']} "
            f"leaves={pairing['enLeaves']}/{pairing['heLeaves']} "
            f"structure_match={structure_matches}",
        )
    add(fresh["initial"]["lang"] == "en" and fresh["initial"]["dir"] == "ltr",
        "English is the default",
        f"lang={fresh['initial']['lang']} dir={fresh['initial']['dir']}")
    add(fresh["initial"]["visibleEn"] > 0 and fresh["initial"]["visibleHe"] == 0,
        "English content alone is initially visible",
        f"visible en/he={fresh['initial']['visibleEn']}/{fresh['initial']['visibleHe']}")
    add(fresh["initial"]["activePressed"] == "en",
        "English control is initially selected",
        f"aria-pressed={fresh['initial']['activePressed']}")
    add(fresh["initial"]["bodyBg"] == "rgb(255, 255, 255)",
        "English report surface is white",
        f"background={fresh['initial']['bodyBg']}")

    def add_overflow(state, label):
        """The page body must not scroll sideways. A wide table or figure gets
        its own scroller; the document does not. Checked per language because
        RTL is where inline-axis mistakes surface."""
        info = state.get("overflow")
        if info is None:
            add(False, f"{label} page does not scroll sideways",
                "probe returned no overflow measurement")
            return
        add(info["px"] <= 1, f"{label} page does not scroll sideways",
            f"{info['px']}px of horizontal overflow"
            + (f" from {', '.join(info['culprits'])}" if info.get("culprits") else ""))

    add_overflow(fresh["initial"], "English")

    tog = fresh.get("afterToggle")
    if not tog:
        add(False, "language control found", "no [data-set-lang] or #en/#he control")
        return results

    add(tog["dir"] == "rtl", "Hebrew sets RTL", f"dir={tog['dir']}")
    add(tog["visibleHe"] > 0 and tog["visibleEn"] == 0,
        "Hebrew content alone is visible after toggle",
        f"visible en/he={tog['visibleEn']}/{tog['visibleHe']}")
    add(tog["activePressed"] == "he", "Hebrew control is selected",
        f"aria-pressed={tog['activePressed']}")
    add(tog["bodyBg"] == "rgb(255, 255, 255)",
        "Hebrew report surface is white", f"background={tog['bodyBg']}")
    add_overflow(tog, "Hebrew")
    add(fresh["storedAfterToggle"]["value"] == "he"
        and fresh["storedAfterToggle"]["error"] is None,
        "Hebrew preference is stored",
        f"stored={fresh['storedAfterToggle']}")

    returned = fresh.get("afterReturn")
    if not returned:
        add(False, "English language control found")
        return results
    add(returned["dir"] == "ltr" and returned["lang"] == "en",
        "switching back restores English LTR",
        f"lang={returned['lang']} dir={returned['dir']}")
    add(returned["visibleEn"] > 0 and returned["visibleHe"] == 0,
        "English content alone is visible after switch-back",
        f"visible en/he={returned['visibleEn']}/{returned['visibleHe']}")
    add(fresh["storedAfterReturn"]["value"] == "en"
        and fresh["storedAfterReturn"]["error"] is None,
        "English preference is stored after switch-back",
        f"stored={fresh['storedAfterReturn']}")

    # Absent constructs are SKIP, never PASS — a check with nothing to check proves nothing.
    if tog["preDir"] is None:
        results.append(("SKIP", "preformatted blocks stay LTR — no <pre> in this report"))
    else:
        add(tog["preDir"] == "ltr", "preformatted blocks stay LTR", f"direction={tog['preDir']}")

    ta = tog["tech"]
    if ta["total"] == 0:
        results.append(("SKIP", "technical terms stay LTR — no code/tech spans found"))
    else:
        add(ta["notLtr"] == 0 and ta["notEnglish"] == 0,
            "technical terms stay English and LTR in Hebrew mode",
            f"ltr={ta['total'] - ta['notLtr']}/{ta['total']} "
            f"english={ta['total'] - ta['notEnglish']}/{ta['total']}"
            + (f"; first offenders: {ta['sample']}" if ta["notLtr"] or ta["notEnglish"] else ""))

    numeric = tog["numeric"]
    if numeric["total"] == 0:
        results.append(("SKIP", "numeric columns stay LTR — no numeric cells found"))
    else:
        add(
            numeric["notLtr"] == 0,
            "numeric columns stay LTR",
            f"{numeric['total'] - numeric['notLtr']}/{numeric['total']} isolated",
        )

    shared = tog["sharedEvidence"]
    if shared["total"] == 0:
        results.append(("SKIP", "shared evidence stays unchanged and LTR — no explicit shared containers found"))
    else:
        add(
            shared["notLtr"] == 0 and shared["pairedDescendants"] == 0,
            "shared evidence stays unchanged and LTR",
            f"ltr={shared['total'] - shared['notLtr']}/{shared['total']} "
            f"paired descendants={shared['pairedDescendants']}",
        )

    # --- Contract 4: chrome must not move ---------------------------------
    g0, g1 = fresh["initial"]["geom"], tog["geom"]
    if g0 and g1:
        dl, dr = abs(g0["groupLeft"] - g1["groupLeft"]), abs(g0["groupRight"] - g1["groupRight"])
        right_anchored = lambda geometry: (
            geometry["viewport"] - geometry["groupRight"]
            <= max(96, geometry["viewport"] * 0.15)
        )
        add(right_anchored(g0) and right_anchored(g1),
            "toggle: control stays on the physical right",
            f"right gaps={g0['viewport'] - g0['groupRight']}/{g1['viewport'] - g1['groupRight']}px "
            f"viewport={g0['viewport']}")
        add(dl <= 1 and dr <= 1,
            "toggle: control stays on the same physical side",
            f"left moved {dl}px, right moved {dr}px")
        add(g0["order"] == g1["order"],
            "toggle: button order stable",
            f"before=[{g0['order']}] after=[{g1['order']}]")
    else:
        add(False, "control geometry measurable")

    if en and he and en["initial"]["geom"] and he["initial"]["geom"]:
        a, b = en["initial"]["geom"], he["initial"]["geom"]
        dl, dr = abs(a["groupLeft"] - b["groupLeft"]), abs(a["groupRight"] - b["groupRight"])
        right_anchored = lambda geometry: (
            geometry["viewport"] - geometry["groupRight"]
            <= max(96, geometry["viewport"] * 0.15)
        )
        add(right_anchored(a) and right_anchored(b),
            "deep link: #en and #he keep the control on the physical right",
            f"right gaps={a['viewport'] - a['groupRight']}/{b['viewport'] - b['groupRight']}px "
            f"viewport={a['viewport']}")
        add(dl <= 1 and dr <= 1,
            "deep link: #en and #he render the control at the same x",
            f"left differs {dl}px, right differs {dr}px")
        add(a["order"] == b["order"],
            "deep link: button order identical",
            f"#en=[{a['order']}] #he=[{b['order']}]")
        add(he["initial"]["dir"] == "rtl" and en["initial"]["dir"] == "ltr",
            "deep link: hash selects the language",
            f"#en dir={en['initial']['dir']} #he dir={he['initial']['dir']}")
        add(en["initial"]["bodyBg"] == "rgb(255, 255, 255)"
            and he["initial"]["bodyBg"] == "rgb(255, 255, 255)",
            "deep link: both report surfaces are white",
            f"#en={en['initial']['bodyBg']} #he={he['initial']['bodyBg']}")
    else:
        add(False, "deep-link probes ran", "#en/#he did not produce measurable output")

    add(persisted["initial"]["lang"] == "he" and persisted["initial"]["dir"] == "rtl",
        "stored Hebrew preference survives a new page load",
        f"lang={persisted['initial']['lang']} dir={persisted['initial']['dir']}")
    add(precedence["initial"]["lang"] == "en" and precedence["initial"]["dir"] == "ltr",
        "#en overrides a stored Hebrew preference",
        f"lang={precedence['initial']['lang']} dir={precedence['initial']['dir']}")
    add(precedence["initialStored"]["value"] == "he",
        "deep links do not overwrite the stored preference",
        f"stored={precedence['initialStored']}")

    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--chrome")
    args = parser.parse_args(argv)
    if not args.self_test and not args.paths:
        parser.error("provide a report or --self-test")
    chrome = args.chrome or find_chrome()
    if not chrome:
        print("harness error: no Chrome/Chromium binary found", file=sys.stderr)
        return 2
    try:
        if args.self_test:
            from .bilingual_self_test import self_test
            self_test(chrome)
            print("PASS | canonical template and negative fixtures")
            return 0
        failed = False
        for path in args.paths:
            for status, message in check(path, chrome):
                print(f"{status} | {message}")
                failed |= status == "FAIL"
        return 1 if failed else 0
    except (HarnessError, OSError, UnicodeError) as exc:
        print(f"harness error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
