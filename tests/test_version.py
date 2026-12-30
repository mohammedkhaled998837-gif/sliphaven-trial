"""The version the package reports is the release the changelog names.

A reviewer runs `sliphaven --version` before reading anything else. If that
number is not the release the changelog and the tags describe, every later claim
about what the code does is suspect, so the two are checked against each other.
"""

from __future__ import annotations

import re
from pathlib import Path

from sliphaven.version import __version__

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"


def released_versions() -> list[str]:
    """Every released version the changelog names, newest first."""
    text = CHANGELOG.read_text(encoding="utf-8")
    return re.findall(r"^## \[(\d+\.\d+\.\d+)\]", text, re.MULTILINE)


def test_the_package_version_is_the_newest_release_in_the_changelog():
    versions = released_versions()
    assert versions, "the changelog names no released version"
    assert __version__ == versions[0], (
        f"the package says {__version__} but the changelog's newest release is {versions[0]}"
    )


def test_the_version_looks_like_a_semantic_version():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__), __version__


def test_the_command_reports_the_package_version():
    from click.testing import CliRunner

    from sliphaven.cli.main import run

    runner = CliRunner()
    with runner.isolation() as streams:
        run(["--version"])
    output = streams[0] if isinstance(streams, tuple) else streams
    text = output.getvalue() if hasattr(output, "getvalue") else str(output)
    if isinstance(text, bytes):
        text = text.decode()
    assert __version__ in text, text
