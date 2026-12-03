"""Locate the headless Chromium that Playwright caches on macOS."""
from pathlib import Path

PLAYWRIGHT_CACHE = Path.home() / "Library/Caches/ms-playwright"
# Newer Playwright releases ship the first layout; older ones (still installed on some Macs) the second.
BINARY_LAYOUTS = ("chrome-headless-shell-mac-arm64/chrome-headless-shell", "chrome-mac/headless_shell")


def find_headless_chromium(cache: Path = PLAYWRIGHT_CACHE) -> Path | None:
    """Return the cached headless Chromium with the highest revision, or None when none is installed."""
    revisions = sorted(cache.glob("chromium_headless_shell-*"), key=_revision, reverse=True)
    for revision in revisions:
        for layout in BINARY_LAYOUTS:
            binary = revision / layout
            if binary.is_file():
                return binary
    return None


def _revision(directory: Path) -> int:
    suffix = directory.name.rpartition("-")[2]
    return int(suffix) if suffix.isdigit() else -1
