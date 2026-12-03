"""The headless Chromium lookup finds every Playwright cache layout on macOS."""
from pathlib import Path

from narrated_explainer.browsers import find_headless_chromium


def install(cache: Path, relative: str) -> Path:
    binary = cache / relative
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"")
    return binary


def test_finds_current_layout(tmp_path):
    binary = install(tmp_path, "chromium_headless_shell-1187/chrome-headless-shell-mac-arm64/chrome-headless-shell")
    assert find_headless_chromium(tmp_path) == binary


def test_finds_older_chrome_mac_layout(tmp_path):
    binary = install(tmp_path, "chromium_headless_shell-1187/chrome-mac/headless_shell")
    assert find_headless_chromium(tmp_path) == binary


def test_picks_the_highest_revision_number(tmp_path):
    install(tmp_path, "chromium_headless_shell-999/chrome-headless-shell-mac-arm64/chrome-headless-shell")
    newest = install(tmp_path, "chromium_headless_shell-1187/chrome-mac/headless_shell")
    assert find_headless_chromium(tmp_path) == newest


def test_returns_none_without_a_cached_browser(tmp_path):
    assert find_headless_chromium(tmp_path) is None
