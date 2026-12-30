"""The command reference and the command line say the same thing.

A command that is documented but not wired reads as a feature and answers
"invalid choice"; a command that is wired but undocumented is a feature nobody
can find. Both are caught here rather than by a user.
"""

from __future__ import annotations

import re
from pathlib import Path

import click

from sliphaven.cli.main import _register, cli

DOCS = Path(__file__).resolve().parent.parent / "docs" / "commands.md"
INDEX = re.compile(
    r"<!-- commands:start -->\s*```text\n(?P<index>.*?)```\s*<!-- commands:end -->", re.S
)


def command_paths() -> set[str]:
    """Every path the parser accepts, as ``group subcommand``.

    A nested group such as ``vessel document`` is a real path an operator types,
    so it counts as wired even though it is not a leaf.
    """
    _register()
    found: set[str] = set()

    def walk(group: click.Group, prefix: tuple[str, ...]) -> None:
        for name, command in group.commands.items():
            path = (*prefix, name)
            if isinstance(command, click.Group):
                if len(path) > 1:
                    found.add(" ".join(path))
                walk(command, path)
            else:
                found.add(" ".join(path))

    walk(cli, ())
    return found


def documented_paths(text: str) -> set[str]:
    """Every path in the reference's command index."""
    match = INDEX.search(text)
    assert match is not None, "docs/commands.md has no command index"
    return {line.strip() for line in match.group("index").splitlines() if line.strip()}


def test_every_indexed_command_exists_and_every_command_is_indexed() -> None:
    documented = documented_paths(DOCS.read_text(encoding="utf-8"))
    wired = command_paths()
    assert documented - wired == set(), "indexed but not wired"
    assert wired - documented == set(), "wired but not indexed"


def test_every_indexed_command_is_also_described() -> None:
    """An indexed command is described in the reference, not only listed."""
    text = DOCS.read_text(encoding="utf-8")
    prose = INDEX.sub("", text)
    for path in sorted(documented_paths(text)):
        assert path.split()[-1] in prose, f"{path} is listed but never described"


def test_the_newest_command_reaches_the_parser(tmp_path: Path) -> None:
    """The surface a changelog names is reached the way an operator reaches it."""
    from tests.cli_runner import invoke_json, ok
    from tests.cli_yard import build_yard

    ids = build_yard(tmp_path / "marina.db")
    db = ids["db"]
    ok(
        [
            "vessel",
            "document",
            "record",
            str(ids["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-01-01",
        ],
        db=db,
    )
    ok(["vessel", "document", "remove", str(ids["vessel"]), "--kind", "insurance"], db=db)
    report = invoke_json(["report", "compliance", "--on", "2026-12-27"], db=db)[1]
    assert report["count"] >= 1
    written = invoke_json(
        ["invoice", "write-off", "inv_missing", "--amount", "10", "--reason", "x"], db=db
    )
    assert written[0] == 2


def test_the_write_off_report_reaches_the_parser(tmp_path: Path) -> None:
    from tests.cli_runner import invoke_ok
    from tests.cli_yard import build_yard

    db = build_yard(tmp_path / "marina.db")["db"]
    payload = invoke_ok(["report", "write-offs", "--month", "2026-06"], db=db)
    assert payload["count"] == 0
    assert payload["total_cents"] == 0
    assert payload["by_owner"] == {}


def test_the_audit_export_writes_the_trail_it_promises(tmp_path: Path) -> None:
    from tests.cli_runner import ok
    from tests.cli_yard import build_yard, live_contract

    ids = build_yard(tmp_path / "marina.db")
    db = ids["db"]
    live_contract(db, ids)
    target = tmp_path / "audit.csv"
    ok(
        [
            "export",
            "audit",
            "--from",
            "2020-01-01",
            "--to",
            "2099-01-01",
            "--out",
            str(target),
        ],
        db=db,
    )
    body = target.read_text(encoding="utf-8")
    header, *rows = body.splitlines()
    assert header == "at,actor,action,entity,entity_id,detail"
    assert any("contract.create" in row for row in rows)
    assert all(row.split(",")[1] == "ops" for row in rows)


def test_the_audit_export_refuses_a_window_that_runs_backwards(tmp_path: Path) -> None:
    from tests.cli_runner import invoke
    from tests.cli_yard import build_yard

    db = build_yard(tmp_path / "marina.db")["db"]
    target = tmp_path / "audit.csv"
    status, _ = invoke(
        [
            "export",
            "audit",
            "--from",
            "2026-06-01",
            "--to",
            "2026-05-01",
            "--out",
            str(target),
        ],
        db=db,
    )
    assert status == 2
    assert not target.exists()
