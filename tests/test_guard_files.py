"""The documents a new maintainer relies on cannot rot silently.

A runbook that loses a step, a command reference that drops a section, a threat
model that loses its boundaries: none of these break a build, and nothing else
reads them. Each guard file is listed below with the markers it must still
carry, and `docs/guard-files.md` has to name it too, so removing the file, the
guard, or the record of the guard all fail here by name.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).parent.parent
TRACKING = ROOT / "docs/guard-files.md"

GUARDS: dict[str, tuple[str, ...]] = {
    "README.md": ("# Sliphaven", "## Install", "## Quick start", "## Exit codes"),
    "CHANGELOG.md": ("# Changelog", "## [Unreleased]"),
    "docs/commands.md": ("# Command reference", "<!-- commands:start -->", "<!-- commands:end -->"),
    "docs/runbook.md": (
        "# Runbook",
        "## Setting up a marina",
        "## The month",
        "## Backups",
    ),
    "docs/threat-model.md": (
        "# Threat model",
        "## Trust boundaries",
        "## Residual risks worth knowing",
    ),
    "docs/architecture.md": ("# Architecture", "## Testing"),
    "CONTRIBUTING.md": ("# Contributing", "## Proving a fix was needed"),
    "docs/duplication-baseline.md": (
        "# Duplication measurements",
        "## The gated number",
    ),
    "docs/guard-files.md": ("# Guard files", "## Adding a guard"),
}


def test_every_guard_file_exists_and_is_not_empty() -> None:
    empty = [
        name
        for name in GUARDS
        if not (ROOT / name).is_file() or not (ROOT / name).read_text().strip()
    ]
    assert empty == [], f"guard files missing or empty: {empty}"


def test_every_guard_file_keeps_its_markers() -> None:
    lost: dict[str, list[str]] = {}
    for name, markers in GUARDS.items():
        path = ROOT / name
        if not path.is_file():
            lost[name] = list(markers)
            continue
        text = path.read_text(encoding="utf-8")
        absent = [marker for marker in markers if marker not in text]
        if absent:
            lost[name] = absent
    assert lost == {}, f"guard files that lost a marker: {lost}"


def test_the_tracking_file_names_every_guard() -> None:
    text = TRACKING.read_text(encoding="utf-8")
    unlisted = [name for name in GUARDS if name not in text]
    assert unlisted == [], f"guard files absent from docs/guard-files.md: {unlisted}"


def test_the_tracking_file_names_no_guard_that_is_gone() -> None:
    text = TRACKING.read_text(encoding="utf-8")
    stale = [name for name in GUARDS if name in text and not (ROOT / name).is_file()]
    assert stale == [], f"tracking file names guards that no longer exist: {stale}"


ROOT_ENTRIES = {
    ".coverage",
    ".devcontainer",
    ".dockerignore",
    ".editorconfig",
    ".env.example",
    ".git",
    ".github",
    ".gitignore",
    ".hypothesis",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "Dockerfile",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "docker-compose.yml",
    "docs",
    "pyproject.toml",
    "requirements-dev.lock",
    "requirements.lock",
    "scripts",
    "src",
    "tests",
    "uv.lock",
}


def test_the_repository_root_holds_nothing_stray() -> None:
    """A database, a log or a scratch file in the root is one `git add` from a commit.

    Three SQLite files named after a test fixture were committed once. This is the
    check that would have caught them: the root lists only what the project owns.
    """
    stray = sorted(
        name for name in (entry.name for entry in ROOT.iterdir()) if name not in ROOT_ENTRIES
    )
    assert stray == [], f"unexpected files in the repository root: {stray}"
