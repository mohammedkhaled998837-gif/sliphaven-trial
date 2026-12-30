"""Cutting a release: the tool refuses more than it agrees to."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sliphaven.release import (
    RECORD_MINUTES,
    Problem,
    bundle_path,
    changelog_problems,
    gate_commands,
    gate_problems,
    head_tag,
    plan,
    record_gate,
    record_path,
    record_problems,
    release,
    run_fresh_env,
    tag_problems,
    tree_problems,
    version_problems,
    write_record,
)

VERSION = "1.2.3"
CHANGELOG = """# Changelog

## [Unreleased]

Nothing yet.

## [1.2.3] - 2026-12-27

### Added

- something.
"""


def green(_: object, __: Path) -> int:
    return 0


def red(_: object, __: Path) -> int:
    return 1


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A committed repository whose version, changelog and gates all agree."""
    (tmp_path / "src" / "sliphaven").mkdir(parents=True)
    (tmp_path / "src" / "sliphaven" / "version.py").write_text(
        f'__version__ = "{VERSION}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    subprocess.run(("git", "init", "-q"), cwd=tmp_path, check=True)
    # An annotated tag needs a tagger, and a build machine has no identity of its own.
    subprocess.run(("git", "config", "user.name", "T"), cwd=tmp_path, check=True)
    subprocess.run(("git", "config", "user.email", "t@example.com"), cwd=tmp_path, check=True)
    subprocess.run(("git", "add", "-A"), cwd=tmp_path, check=True)
    subprocess.run(
        ("git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "start"),
        cwd=tmp_path,
        check=True,
    )
    return tmp_path


def test_a_clean_tree_with_matching_numbers_has_nothing_against_it(repo: Path) -> None:
    assert plan(repo, VERSION, green) == []


def test_an_uncommitted_change_stops_the_release(repo: Path) -> None:
    (repo / "notes.txt").write_text("scratch", encoding="utf-8")
    assert [problem.code for problem in tree_problems(repo)] == ["tree.dirty"]


def test_a_change_the_stat_cache_cannot_see_stops_the_release(repo: Path) -> None:
    """A same-length edit with the timestamp put back is invisible to git status.

    The index records size and timestamps, so a file that changed without either
    of them changing reads as clean until the index is refreshed. A tag cut on
    that tree names a commit that does not hold the work.
    """
    target = repo / "notes.txt"
    target.write_text("scratch\n", encoding="utf-8")
    subprocess.run(("git", "add", "notes.txt"), cwd=repo, check=True)
    subprocess.run(
        ("git", "-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-qm", "notes"),
        cwd=repo,
        check=True,
    )
    stamp = target.stat()
    target.write_text("scrubbe\n", encoding="utf-8")
    os.utime(target, (stamp.st_atime, stamp.st_mtime))
    assert target.stat().st_size == stamp.st_size, (
        "the edit has to keep the size the cache recorded"
    )
    assert [problem.code for problem in tree_problems(repo)] == ["tree.dirty"]


def test_a_package_version_that_disagrees_is_refused(repo: Path) -> None:
    (repo / "src" / "sliphaven" / "version.py").write_text('__version__ = "1.2.2"\n')
    problems = version_problems(repo, VERSION)
    assert [problem.code for problem in problems] == ["version.mismatch"]


def test_a_changelog_whose_newest_entry_is_another_number_is_refused(repo: Path) -> None:
    (repo / "CHANGELOG.md").write_text(CHANGELOG.replace("## [1.2.3]", "## [1.2.2]"))
    problems = changelog_problems(repo, VERSION)
    assert [problem.code for problem in problems] == ["changelog.mismatch"]


def test_a_tag_that_already_exists_is_never_re_made(repo: Path) -> None:
    subprocess.run(("git", "tag", "-a", f"v{VERSION}", "-m", "old"), cwd=repo, check=True)
    problems = tag_problems(repo, VERSION)
    assert [problem.code for problem in problems] == ["tag.exists"]


def test_every_red_gate_is_named(repo: Path) -> None:
    problems = gate_problems(repo, red)
    assert [problem.code for problem in problems] == [
        "gate.lint",
        "gate.format",
        "gate.types",
        "gate.security",
        "gate.tests-1",
        "gate.tests-2",
        "gate.tests-3",
        "gate.tests-4",
        "gate.coverage",
        "gate.healthcheck",
    ]


def test_a_dry_run_checks_everything_and_tags_nothing(repo: Path) -> None:
    assert release(repo, VERSION, dry_run=True, runner=green) == 0
    tags = subprocess.run(("git", "tag", "--list"), cwd=repo, capture_output=True, text=True).stdout
    assert tags.strip() == ""


def test_a_refused_release_returns_one_and_says_why(repo: Path, capsys) -> None:
    assert release(repo, VERSION, runner=red) == 1
    assert "release refused" in capsys.readouterr().err


def test_a_green_release_creates_the_tag(repo: Path) -> None:
    assert release(repo, VERSION, runner=green) == 0
    tags = subprocess.run(("git", "tag", "--list"), cwd=repo, capture_output=True, text=True).stdout
    assert tags.strip() == f"v{VERSION}"


def test_the_tool_is_reachable_as_a_script() -> None:
    root = Path(__file__).resolve().parent.parent
    completed = subprocess.run(
        (sys.executable, "scripts/release.py", "--dry-run"),
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 2
    assert "usage" in completed.stderr


def test_the_problem_reads_as_a_line() -> None:
    assert str(Problem("tag.exists", "v1")) == "tag.exists: v1"


def test_head_carries_the_tag_after_a_release(repo: Path) -> None:
    """A measurement reads the tag on HEAD, so the release has to leave one there."""
    assert head_tag(repo) is None
    assert release(repo, VERSION, runner=green) == 0
    assert head_tag(repo) == f"v{VERSION}"
    assert (
        subprocess.run(
            ("git", "describe", "--tags", "--exact-match", "HEAD"),
            cwd=repo,
            check=False,
            capture_output=True,
        ).returncode
        == 0
    )


def test_a_stale_bundle_from_an_interrupted_release_is_replaced(repo: Path) -> None:
    """A release that was killed mid-bundle must not block the next one."""
    bundle = bundle_path(repo)
    bundle.write_text("half written by a release that was killed")
    bundle.with_name(bundle.name + ".lock").write_text("")
    assert release(repo, VERSION, runner=green) == 0
    assert head_tag(repo) == f"v{VERSION}"
    assert bundle.stat().st_size > 100
    assert not bundle.with_name(bundle.name + ".lock").exists()


def green_record(repo: Path) -> Path:
    """A record that says every gate passed on the commit HEAD points at."""
    results = [
        {"name": name, "command": " ".join(command), "returncode": 0, "seconds": 0.1}
        for name, command in gate_commands(repo)
    ]
    results.append({"name": "fresh-env", "command": "fresh", "returncode": 0, "seconds": 0.1})
    return write_record(repo, results)


def test_a_fresh_green_record_lets_the_tag_be_cut(repo: Path) -> None:
    green_record(repo)
    assert record_problems(repo) == []
    assert release(repo, VERSION, runner=red, reuse_gates=True) == 0
    assert head_tag(repo) == f"v{VERSION}"


def test_a_record_for_another_commit_is_refused(repo: Path) -> None:
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["head"] = "0" * 40
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.other-commit"]


def test_a_record_older_than_the_limit_is_refused(repo: Path) -> None:
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["finished_at"] = (
        datetime.now(tz=timezone.utc) - timedelta(minutes=RECORD_MINUTES + 1)
    ).isoformat()
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.stale"]


def test_a_record_without_one_of_the_gates_is_refused(repo: Path) -> None:
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["gates"] = record["gates"][1:]
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.incomplete"]


def test_a_record_with_a_red_gate_is_refused(repo: Path) -> None:
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["gates"][0]["returncode"] = 1
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.red"]


def test_a_record_from_a_different_gate_list_is_refused(repo: Path) -> None:
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["gates_hash"] = "not-the-list"
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.list-changed"]


def test_tagging_without_a_record_is_refused(repo: Path) -> None:
    assert [problem.code for problem in record_problems(repo)] == ["gates.missing"]
    assert release(repo, VERSION, runner=green, reuse_gates=True) == 1
    assert head_tag(repo) is None


def test_a_record_without_the_fresh_environment_gate_is_refused(repo: Path) -> None:
    """A tag needs the suite to have passed in an environment built from nothing."""
    path = green_record(repo)
    record = json.loads(path.read_text())
    record["gates"] = [entry for entry in record["gates"] if entry["name"] != "fresh-env"]
    path.write_text(json.dumps(record))
    assert [problem.code for problem in record_problems(repo)] == ["gates.incomplete"]
    record_gate(repo, "fresh-env", 0)
    assert record_problems(repo) == []


def test_a_fresh_environment_that_failed_blocks_the_tag(repo: Path) -> None:
    green_record(repo)
    record_gate(repo, "fresh-env", 1)
    assert [problem.code for problem in record_problems(repo)] == ["gates.red"]
    assert release(repo, VERSION, runner=green, reuse_gates=True) == 1


def test_the_fresh_environment_phase_records_what_it_ran(repo: Path) -> None:
    green_record(repo)
    assert run_fresh_env(repo, green) == 0
    record = json.loads(record_path(repo).read_text())
    assert any(entry["name"] == "fresh-env" for entry in record["gates"])
    assert record_problems(repo) == []
