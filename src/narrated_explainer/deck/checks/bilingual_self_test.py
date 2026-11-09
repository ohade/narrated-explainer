"""Negative fixtures for the bilingual verifier."""
import http.server
import pathlib
import tempfile
import threading

from importlib.resources import files, as_file
from .bilingual import check
from .browser import HarnessError, PROBE, instrument_report
from .static import external_asset_issues

def self_test(chrome):
    resource = files(__package__).joinpath("bilingual-report-template.html")
    with as_file(resource) as template:
        source = template.read_text(encoding="utf-8")
        baseline = check(template, chrome)
    baseline_failures = [message for status, message in baseline if status == "FAIL"]
    if baseline_failures:
        raise HarnessError(f"canonical template failed: {baseline_failures}")
    bad_asset_samples = (
        '<script src="app.js"></script>',
        '<link href="styles.css" rel="stylesheet">',
        '<img src="image.png">',
        '<source srcset="one.png 1x, two.png 2x">',
        '<style>@font-face{src:url(font.woff2)}</style>',
        '<iframe src="frame.html"></iframe>',
        '<object data="payload.svg"></object>',
        '<video poster="poster.jpg"></video>',
        '<meta http-equiv="refresh" content="0;url=next.html">',
    )
    if any(not external_asset_issues(sample) for sample in bad_asset_samples):
        raise HarnessError("a relative or reordered external-asset fixture was accepted")
    if external_asset_issues('<img src="data:image/png;base64,AA==">'):
        raise HarnessError("an embedded data asset was rejected")
    quoted_body = source.replace(
        "</body>", '<script>window.__quoted = "</body>";</script>\n</body>', 1
    )
    if instrument_report(quoted_body).count(PROBE) != 1:
        raise HarnessError("probe injection did not target only the final body close")
    pinned = "  .langbar {\n    direction: ltr;\n"
    if pinned not in source:
        raise HarnessError("canonical template no longer contains the physical-side pin")
    with tempfile.TemporaryDirectory(prefix="bilingual-negative-self-test-") as temporary:
        temporary_path = pathlib.Path(temporary)
        mutated = temporary_path / "without-direction-pin.html"
        mutated.write_text(source.replace(pinned, "  .langbar {\n", 1), encoding="utf-8")
        negative = check(mutated, chrome)
        centered = temporary_path / "centered-control.html"
        centered.write_text(
            source.replace("justify-content: flex-end", "justify-content: center", 1),
            encoding="utf-8",
        )
        centered_negative = check(centered, chrome)
        mismatched = temporary_path / "mismatched-translation.html"
        mismatched.write_text(
            source.replace(
                '<h1 data-lang="he">כותרת הדוח</h1>',
                '<p data-lang="he">כותרת הדוח</p>',
                1,
            ),
            encoding="utf-8",
        )
        translation_negative = check(mismatched, chrome)
        nested_sibling = temporary_path / "nested-sibling-mismatch.html"
        nested_sibling.write_text(
            source.replace(
                '<p data-lang="he">יש להפריד בין מה שאומת לבין מה שהוסק.</p>',
                '<p data-lang="he"><span>יש להפריד בין מה שאומת לבין מה שהוסק.</span></p>',
                1,
            ),
            encoding="utf-8",
        )
        nested_sibling_negative = check(nested_sibling, chrome)
        unmarked_prose = temporary_path / "unmarked-prose.html"
        unmarked_prose.write_text(
            source.replace("</body>", "<p>English-only omission</p></body>", 1),
            encoding="utf-8",
        )
        unmarked_prose_negative = check(unmarked_prose, chrome)
        panel_source = source.replace(
            "</style>",
            ':root[data-lang="en"] .lang-panel[lang="he"], '
            ':root[data-lang="he"] .lang-panel[lang="en"] { display:none !important; }\n'
            "</style>",
            1,
        ).replace(
            "</div>\n\n<script>",
            '<main class="lang-panel" lang="en"><section><article><h4>Panel</h4>'
            '<blockquote>English</blockquote></article></section></main>'
            '<main class="lang-panel" lang="he"><section><article><h4>לוח</h4>'
            '<blockquote>עברית</blockquote></article></section></main>\n'
            "</div>\n\n<script>",
            1,
        )
        panel_fixture = temporary_path / "panel-fixture.html"
        panel_fixture.write_text(panel_source, encoding="utf-8")
        panel_baseline = check(panel_fixture, chrome)
        panel_hierarchy = temporary_path / "panel-hierarchy.html"
        panel_hierarchy.write_text(
            panel_source.replace(
                '<main class="lang-panel" lang="he"><section><article><h4>לוח</h4>'
                '<blockquote>עברית</blockquote></article></section></main>',
                '<main class="lang-panel" lang="he"><section><div><h4>לוח</h4>'
                '<blockquote>עברית</blockquote></div></section></main>',
                1,
            ),
            encoding="utf-8",
        )
        panel_negative = check(panel_hierarchy, chrome)
        translated_tech = temporary_path / "translated-tech.html"
        translated_tech.write_text(
            source.replace(
                'מונחים טכניים כמו <bdi class="tech">API Gateway</bdi>',
                'מונחים טכניים כמו <bdi class="tech">שער טכני</bdi>',
                1,
            ),
            encoding="utf-8",
        )
        tech_negative = check(translated_tech, chrome)
        numeric_rtl = temporary_path / "numeric-rtl.html"
        numeric_rtl.write_text(
            source.replace(
                "</style>",
                ".num { direction: rtl !important; }\n</style>",
                1,
            ),
            encoding="utf-8",
        )
        numeric_negative = check(numeric_rtl, chrome)
        shared_rtl = temporary_path / "shared-evidence-rtl.html"
        shared_rtl.write_text(
            source.replace(
                "</style>",
                "[data-bilingual-shared] { direction: rtl !important; }\n</style>",
                1,
            ),
            encoding="utf-8",
        )
        shared_negative = check(shared_rtl, chrome)
        invalid_utf8 = temporary_path / "invalid-utf8.html"
        invalid_utf8.write_bytes(source.encode("utf-8") + b"\xff")
        utf8_negative = check(invalid_utf8, chrome)

        loopback_hit = threading.Event()

        class LoopbackHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                loopback_hit.set()
                self.send_response(204)
                self.end_headers()

            def log_message(self, _format, *_args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), LoopbackHandler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            port = server.server_address[1]
            network_fixture = temporary_path / "loopback-fetch.html"
            network_fixture.write_text(
                source.replace(
                    "</body>",
                    f"<script>fetch('http://127.0.0.1:{port}/probe')</script></body>",
                    1,
                ),
                encoding="utf-8",
            )
            network_negative = check(network_fixture, chrome)
            loopback_hit.wait(0.5)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(timeout=2)
    geometry_failures = [
        message for status, message in negative
        if status == "FAIL" and ("physical" in message or "button order" in message)
    ]
    if not geometry_failures:
        raise HarnessError("removing the direction pin did not fail the geometry contract")
    if not any(
        status == "FAIL" and "physical right" in message
        for status, message in centered_negative
    ):
        raise HarnessError("a stable centered language control was accepted as right-anchored")
    if not any(
        status == "FAIL" and "translation siblings" in message
        for status, message in translation_negative
    ):
        raise HarnessError("a mismatched translation element type was accepted")
    if not any(
        status == "FAIL" and "translation siblings" in message
        for status, message in nested_sibling_negative
    ):
        raise HarnessError("a mismatched nested sibling hierarchy was accepted")
    if not any(
        status == "FAIL" and "translation siblings" in message
        for status, message in unmarked_prose_negative
    ):
        raise HarnessError("unmarked translatable prose was accepted")
    if any(status == "FAIL" for status, _message in panel_baseline):
        raise HarnessError("the valid panel-mode fixture failed")
    if not any(
        status == "FAIL" and "translation panels" in message
        for status, message in panel_negative
    ):
        raise HarnessError("a mismatched panel hierarchy was accepted")
    if not any(
        status == "FAIL" and "technical terms" in message
        for status, message in tech_negative
    ):
        raise HarnessError("a translated technical term was accepted")
    if not any(
        status == "FAIL" and "numeric columns" in message
        for status, message in numeric_negative
    ):
        raise HarnessError("an RTL numeric column was accepted")
    if not any(
        status == "FAIL" and "shared evidence" in message
        for status, message in shared_negative
    ):
        raise HarnessError("an RTL shared-evidence container was accepted")
    if not any(status == "FAIL" and "invalid UTF-8" in message for status, message in utf8_negative):
        raise HarnessError("invalid UTF-8 report bytes were accepted")
    if loopback_hit.is_set():
        raise HarnessError("report JavaScript reached a loopback HTTP service")
    if not any(
        status == "FAIL" and "runtime network attempts" in message
        for status, message in network_negative
    ):
        raise HarnessError("a report with runtime network access was accepted")
    return geometry_failures
