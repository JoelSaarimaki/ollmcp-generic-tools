# --- test_version.py ---
"""
Tests for the version: one place (pyproject.toml), semantic, and recorded in CHANGELOG.md.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def version() -> str:
    """Returns the version from pyproject.toml, its only place; the installed package's metadata comes from it."""
    match = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    assert match, "No version in pyproject.toml"
    return match.group(1)

def test_the_version_is_semantic():
    assert re.fullmatch(r"\d+\.\d+\.\d+", version())

def test_the_changelog_has_the_current_version():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## {re.escape(version())} \(\d{{4}}-\d{{2}}-\d{{2}}\)$", changelog, re.M)
