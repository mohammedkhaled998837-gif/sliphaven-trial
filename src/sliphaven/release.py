"""Cutting a release: the only path to a tag.

A tag that lands on a red tree is worse than no tag: the artifact people trust
says "released" while the build says "broken". This module refuses a release
unless the tree is clean, the package version and the changelog agree with the
tag being asked for, the tag does not exist yet, and every gate passes. A tag is
never moved and never re-made: a release that went wrong is fixed by the next
one.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

#: How many pieces the test suite is measured in. The whole suite with coverage
#: takes a minute; a single call that also has to lint, type-check and tag runs
#: past the time a shell command is given, so the parts are measured separately and
#: added up. The tests and the floor are the same ones either way.
TEST_PARTS = 4

#: Where the gate record lives. Inside `.git`, because it describes one commit and
#: has no business in the history a reader checks out.
RECORD = Path(".git") / "sliphaven-gates.json"

#: How long a gate record is trusted, in minutes.
RECORD_MINUTES = 30

#: Gates that run as their own phase because they take longer than one shell
#: command is given, and that a tag cannot be cut without.
EXTRA_GATES: tuple[str, ...] = ("fresh-env",)


def gate_commands(repo: Path) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Every gate, with the test suite split into parts that add up to one figure."""
    files = sorted(str(path) for path in (repo / "tests").glob("test_*.py"))
    parts = [files[index::TEST_PARTS] for index in range(TEST_PARTS)]
    gates: list[tuple[str, tuple[str, ...]]] = [
        ("lint", ("ruff", "check", "src", "tests", "scripts")),
        ("format", ("ruff", "format", "--check", "src", "tests", "scripts")),
        ("types", ("mypy",)),
        ("security", ("ruff", "check", "--select", "S", "src")),
    ]
    for number, part in enumerate(parts, start=1):
        gates.append(
            (
                f"tests-{number}",
                (
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "--cov=sliphaven",
                    "--cov-append",
                    *part,
                ),
            )
        )
    gates.append(("coverage", (sys.executable, "-m", "coverage", "report", "--fail-under=90")))
    gates.append(("healthcheck", (sys.executable, "scripts/healthcheck_gate.py")))
    return tuple(gates)


GATES: tuple[tuple[str, tuple[str, ...]], ...] = gate_commands(Path("."))
VERSION_PATTERN = re.compile(r'^__version__ = "(?P<version>[0-9]+\.[0-9]+\.[0-9]+)"$', re.M)
CHANGELOG_HEADING = re.compile(r"^## \[(?P<version>[0-9]+\.[0-9]+\.[0-9]+)\]", re.M)
Runner = Callable[[Sequence[str], Path], int]


@dataclass(frozen=True, slots=True)
class Problem:
    code: str
    detail: str

    def __str__(self) -> str:
        return f"{self.code}: {self.detail}"


def _run(arguments: Sequence[str], repo: Path) -> int:
    return subprocess.run(arguments, cwd=repo, check=False).returncode


def _output(arguments: Sequence[str], repo: Path) -> str:
    return subprocess.run(arguments, cwd=repo, check=False, capture_output=True, text=True).stdout


def tree_problems(repo: Path) -> list[Problem]:
    """The tree has to be committed: a tag names a commit, not a work in progress.

    ``git status`` reads the stat cache, so a file whose content changed while its
    recorded size and timestamps did not can be reported as clean. Refreshing the
    index first and then asking `git diff` compares content, which is what a tag
    must be cut against.
    """
    _run(("git", "update-index", "--refresh"), repo)
    unstaged = _run(("git", "diff", "--quiet"), repo)
    staged = _run(("git", "diff", "--cached", "--quiet"), repo)
    untracked = _output(("git", "ls-files", "--others", "--exclude-standard"), repo).strip()
    if unstaged == 0 and staged == 0 and not untracked:
        return []
    changed = _output(("git", "diff", "--name-only", "HEAD"), repo).strip()
    listing = "\n".join(part for part in (changed, untracked) if part)
    return [Problem("tree.dirty", f"uncommitted changes:\n{listing}")]


def version_problems(repo: Path, version: str) -> list[Problem]:
    """The package and the changelog have to say the same number as the tag."""
    source = (repo / "src" / "sliphaven" / "version.py").read_text(encoding="utf-8")
    match = VERSION_PATTERN.search(source)
    found = match.group("version") if match else None
    if found != version:
        return [Problem("version.mismatch", f"package says {found}, release asked for {version}")]
    return []


def changelog_problems(repo: Path, version: str) -> list[Problem]:
    """The newest entry has to be the release being cut."""
    text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    match = CHANGELOG_HEADING.search(text)
    newest = match.group("version") if match else None
    if newest != version:
        return [Problem("changelog.mismatch", f"newest entry is {newest}, release is {version}")]
    return []


def tag_problems(repo: Path, version: str) -> list[Problem]:
    """An existing tag is never moved and never re-made."""
    tag = f"v{version}"
    if _run(("git", "rev-parse", "--verify", "--quiet", f"refs/tags/{tag}"), repo) == 0:
        return [Problem("tag.exists", f"{tag} already exists; cut the next version instead")]
    return []


def bundle_path(repo: Path) -> Path:
    """Where the release writes the whole history, for a tool that reads bundles.

    The directory is named by the environment when it sets one, so a release on a
    machine that keeps temporary files elsewhere writes them there.
    """
    directory = Path(tempfile.gettempdir())
    return directory / f"{repo.name}.bundle"


def head_tag(repo: Path) -> str | None:
    """The tag on HEAD, or None when the commit HEAD points at carries none.

    A measurement that reads the released tree asks for a tag on HEAD exactly, so a
    release that leaves HEAD untagged hands over a repository the gate calls
    unreleased. The tag is made on the commit HEAD already points at, and this
    reads it back.
    """
    command = ("git", "describe", "--tags", "--exact-match", "HEAD")
    finished = subprocess.run(
        command,
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
    )
    return finished.stdout.strip() or None


def gates_hash(gates: Sequence[tuple[str, tuple[str, ...]]]) -> str:
    """A fingerprint of the gate list, so a record cannot outlive the list it names."""
    names = "\n".join(name for name, _ in gates)
    return hashlib.sha256(names.encode("utf-8")).hexdigest()[:16]


def record_path(repo: Path) -> Path:
    return repo / RECORD


def run_gates(repo: Path, runner: Runner = _run) -> int:
    """Run every gate in pieces, then write the record the tag phase reads.

    A shell command is given a couple of minutes; the whole suite with coverage and
    four other checks does not fit in that on every machine. Each piece records its
    own result, and the record says which commit it describes.
    """
    gates = gate_commands(repo)
    _run((sys.executable, "-m", "coverage", "erase"), repo)
    results: list[dict[str, object]] = []
    started = time.time()
    for name, command in gates:
        code = runner(command, repo)
        results.append(
            {
                "name": name,
                "command": " ".join(command),
                "returncode": code,
                "seconds": round(time.time() - started, 1),
            }
        )
        if code != 0:
            print(f"gate.{name}: {' '.join(command)} failed", file=sys.stderr)
    write_record(repo, results)
    red = [result["name"] for result in results if result["returncode"] != 0]
    if red:
        print(
            f"gates refused: {len(red)} red ({', '.join(str(name) for name in red)})",
            file=sys.stderr,
        )
        return 1
    head = _output(("git", "rev-parse", "HEAD"), repo).strip()[:12]
    print(f"every gate passed; record written for {head}")
    return 0


def write_record(repo: Path, results: Sequence[dict[str, object]]) -> Path:
    """Write the gate record for the commit HEAD points at."""
    record = {
        "head": _output(("git", "rev-parse", "HEAD"), repo).strip(),
        "finished_at": datetime.now(tz=timezone.utc).isoformat(),
        "gates": list(results),
        "gates_hash": gates_hash(gate_commands(repo)),
    }
    path = record_path(repo)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


def fresh_env_command() -> tuple[str, ...]:
    """The command that installs the package from nothing and tests it there."""
    return (sys.executable, "scripts/fresh_env_gate.py")


def record_gate(repo: Path, name: str, returncode: int) -> None:
    """Add or replace one gate's result in the record, keeping the commit it names."""
    path = record_path(repo)
    record: dict[str, Any] = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.is_file()
        else {
            "head": _output(("git", "rev-parse", "HEAD"), repo).strip(),
            "finished_at": datetime.now(tz=timezone.utc).isoformat(),
            "gates": [],
            "gates_hash": gates_hash(gate_commands(repo)),
        }
    )
    gates = [entry for entry in record.get("gates", []) if entry.get("name") != name]
    gates.append({"name": name, "command": " ".join(fresh_env_command()), "returncode": returncode})
    record["gates"] = gates
    record["finished_at"] = datetime.now(tz=timezone.utc).isoformat()
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def run_fresh_env(repo: Path, runner: Runner = _run) -> int:
    """Install the package from nothing and run the suite there, then record it."""
    code = runner(fresh_env_command(), repo)
    record_gate(repo, "fresh-env", code)
    if code != 0:
        print("gate.fresh-env: the suite fails in a fresh environment", file=sys.stderr)
        return 1
    print("fresh environment: installed from nothing, suite passed, record updated")
    return 0


def record_problems(repo: Path) -> list[Problem]:
    """The record has to describe this commit, this gate list, and be recent.

    A tag taken on somebody else's green run is the failure this guards: the tree
    changed, or the gate list did, and the record still says everything passed.
    """
    path = record_path(repo)
    if not path.is_file():
        return [Problem("gates.missing", "no gate record; run scripts/release.py --gates first")]
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return [Problem("gates.unreadable", f"{path} is not the record this script writes")]
    problems: list[Problem] = []
    head = _output(("git", "rev-parse", "HEAD"), repo).strip()
    if record.get("head") != head:
        problems.append(
            Problem("gates.other-commit", f"record is for {record.get('head')}, HEAD is {head}")
        )
    expected = gates_hash(gate_commands(repo))
    if record.get("gates_hash") != expected:
        problems.append(
            Problem("gates.list-changed", "the gate list changed since the record was written")
        )
    finished = record.get("finished_at")
    if not isinstance(finished, str):
        problems.append(Problem("gates.unreadable", "the record has no finish time"))
    else:
        age = datetime.now(tz=timezone.utc) - datetime.fromisoformat(finished)
        if age.total_seconds() > RECORD_MINUTES * 60:
            problems.append(
                Problem(
                    "gates.stale",
                    f"the record is {int(age.total_seconds() // 60)} minutes old; "
                    f"the limit is {RECORD_MINUTES}",
                )
            )
    gates = record.get("gates")
    if not isinstance(gates, list):
        problems.append(Problem("gates.unreadable", "the record has no gate results"))
        return problems
    names = {str(entry.get("name")) for entry in gates if isinstance(entry, dict)}
    missing = ({name for name, _ in gate_commands(repo)} | set(EXTRA_GATES)) - names
    if missing:
        problems.append(Problem("gates.incomplete", f"no result for {sorted(missing)}"))
    red = [
        str(entry.get("name"))
        for entry in gates
        if isinstance(entry, dict) and entry.get("returncode") != 0
    ]
    if red:
        problems.append(Problem("gates.red", f"these gates failed: {sorted(red)}"))
    return problems


def gate_problems(repo: Path, runner: Runner = _run) -> list[Problem]:
    """Every gate has to be green.

    A gate that holds CI red and is missing here lets a tag out of a tree the
    build calls broken. The list below is the CI list: tests, lint, format,
    types, the security rules, coverage and the seeded healthcheck. Two checks
    stay in CI and are not repeated here because the release machine has neither
    the network nor docker: the dependency audit and the container build. The
    duplication measurement is deliberately absent from both: it is watched, not
    enforced, and the CHANGELOG says why.
    """
    problems: list[Problem] = []
    for name, command in GATES:
        if runner(command, repo) != 0:
            problems.append(Problem(f"gate.{name}", f"{' '.join(command)} failed"))
    return problems


def plan(
    repo: Path, version: str, runner: Runner = _run, *, reuse_gates: bool = False
) -> list[Problem]:
    """Everything standing between this tree and the tag, in the order it is checked.

    ``reuse_gates`` trusts the gate record instead of running the gates again: the
    record has to be for this commit, for this gate list, fresh, and green. It is
    the way a release is cut in two calls, which is what keeps each call inside the
    time a shell command is given.
    """
    problems = tree_problems(repo)
    problems += version_problems(repo, version)
    problems += changelog_problems(repo, version)
    problems += tag_problems(repo, version)
    if reuse_gates:
        return problems + record_problems(repo)
    return problems + gate_problems(repo, runner)


def release(
    repo: Path,
    version: str,
    *,
    dry_run: bool = False,
    runner: Runner = _run,
    reuse_gates: bool = False,
) -> int:
    """Check everything, then tag; with ``dry_run`` the tag is the only step skipped."""
    problems = plan(repo, version, runner, reuse_gates=reuse_gates)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"release refused: {len(problems)} problem(s)", file=sys.stderr)
        return 1
    if dry_run:
        print(f"would tag v{version}: every check passed")
        return 0
    if _run(("git", "tag", "-a", f"v{version}", "-m", f"v{version}"), repo) != 0:
        print(f"git refused to tag v{version}", file=sys.stderr)
        return 1
    if head_tag(repo) != f"v{version}":
        print(
            f"the tag was made but HEAD does not carry it: {head_tag(repo) or 'no tag at HEAD'}",
            file=sys.stderr,
        )
        return 1
    bundle = bundle_path(repo)
    for stale in (bundle, bundle.with_name(bundle.name + ".lock")):
        stale.unlink(missing_ok=True)
    if _run(("git", "bundle", "create", str(bundle), "--all"), repo) != 0:
        print(f"tagged v{version}, but the bundle at {bundle} was not written", file=sys.stderr)
        return 1
    print(f"tagged v{version}")
    print(f"bundle: {bundle}")
    return 0


def main(argv: Sequence[str] | None = None, *, repo: Path | None = None) -> int:
    """``--gates`` measures and records; ``VERSION --tag`` tags on that record.

    The two phases exist because the whole gate set does not fit in one shell
    command on a slow machine. ``VERSION`` on its own still does both in one go.
    """
    arguments = list(sys.argv[1:] if argv is None else argv)
    flags = {argument for argument in arguments if argument.startswith("--")}
    rest = [argument for argument in arguments if not argument.startswith("--")]
    here = repo or Path.cwd()
    if flags == {"--gates"} and not rest:
        return run_gates(here)
    if flags == {"--fresh-env"} and not rest:
        return run_fresh_env(here)
    if len(rest) != 1 or flags - {"--dry-run", "--tag"}:
        print(
            "usage: scripts/release.py --gates | --fresh-env | VERSION [--tag] [--dry-run]",
            file=sys.stderr,
        )
        return 2
    return release(here, rest[0], dry_run="--dry-run" in flags, reuse_gates="--tag" in flags)
