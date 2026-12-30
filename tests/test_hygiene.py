"""Guards that fail when something private or generated lands in the tree."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    "JOURNAL.md",
    ".env",
    "coverage.xml",
}
FORBIDDEN_SUFFIXES = {".log", ".pyc", ".sqlite", ".sqlite3", ".db", ".orig", ".rej"}


def tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    return [REPO_ROOT / line for line in result.stdout.splitlines() if line]


@pytest.mark.skipif(not (REPO_ROOT / ".git").exists(), reason="not a checkout")
def test_no_internal_notes_or_artefacts_are_tracked() -> None:
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for path in tracked_files()
        if path.name in FORBIDDEN_NAMES or path.suffix in FORBIDDEN_SUFFIXES
    ]
    assert offenders == []


def test_gitignore_covers_the_usual_noise() -> None:
    ignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        "*.log",
        "__pycache__/",
        ".pytest_cache/",
        ".ruff_cache/",
        ".mypy_cache/",
        ".coverage",
        "htmlcov/",
        "dist/",
        "build/",
        "*.egg-info/",
        ".venv/",
        "node_modules/",
        ".DS_Store",
        "*.swp",
        "STATE.md",
        "TODO.md",
        "PLAN.md",
        "NOTES.md",
        "SCRATCH.md",
    ):
        assert pattern in ignore, f"{pattern} is missing from .gitignore"


def test_no_secret_looking_strings_in_source() -> None:
    suspects = []
    for path in tracked_files():
        if path.suffix not in {".py", ".toml", ".cfg", ".yml", ".yaml", ".md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        # Built from pieces so this guard does not match itself.
        markers = ("sk" + "-or-", "AK" + "IA", "gh" + "p_", "BEGIN RSA " + "PRIVATE KEY")
        for marker in markers:
            if marker in text:
                suspects.append(f"{path.relative_to(REPO_ROOT)}: {marker}")
    assert suspects == []
