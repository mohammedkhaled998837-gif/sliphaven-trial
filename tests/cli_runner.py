"""Running the real entry point the way a shell would.

Behaviour tests go through :func:`run`, so they exercise argument parsing, the
error handling and the formatter together, and can assert on the exit code a
script would actually see.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from click.testing import CliRunner

from sliphaven.cli.main import run

Database = Path | Mapping[str, object]


def database_path(db: Database) -> Path:
    """The database file behind a yard fixture or a path the test built itself.

    Anything else is a mistake worth stopping on: a fixture handed over without
    being requested resolves to the fixture function, and opening that as a file
    writes a database named after it into the working directory.
    """
    if isinstance(db, Mapping):
        return Path(str(db["db"]))
    if isinstance(db, Path):
        return db
    raise TypeError(f"pass the yard fixture or a Path, not {db!r}")


def invoke(argv: Sequence[str], *, db: Database, actor: str = "ops") -> tuple[int, str]:
    """Run one command against ``db``; return its status and stdout."""
    runner = CliRunner()
    path = database_path(db)
    with runner.isolation() as streams:
        status = run(["--db", str(path), "--actor", actor, *argv])
    stdout = streams[0] if isinstance(streams, tuple) else streams
    captured = stdout.getvalue()
    text = captured.decode("utf-8") if isinstance(captured, bytes) else str(captured)
    return status, text


def invoke_streams(
    argv: Sequence[str], *, db: Database, actor: str = "ops"
) -> tuple[int, str, str]:
    """Run one command and return its status, standard output and error."""
    runner = CliRunner()
    path = database_path(db)
    with runner.isolation() as streams:
        status = run(["--db", str(path), "--actor", actor, *argv])
    return status, _text(streams[0]), _text(streams[1])


def _text(stream: object) -> str:
    raw = stream.getvalue()  # type: ignore[attr-defined]
    return raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)


def invoke_json(argv: Sequence[str], *, db: Database, actor: str = "ops") -> tuple[int, dict]:
    status, output = invoke([*argv, "--json"], db=db, actor=actor)
    payload = json.loads(output) if output.strip().startswith("{") else {}
    return status, payload


def status_of(argv: Sequence[str], *, db: Database, actor: str = "ops") -> int:
    status, _ = invoke(argv, db=db, actor=actor)
    return status


def ok(argv: Sequence[str], *, db: Database, actor: str = "ops") -> str:
    status, output = invoke(argv, db=db, actor=actor)
    assert status == 0, f"{argv} failed with {status}: {output}"
    return output


def invoke_ok(argv: Sequence[str], *, db: Database, actor: str = "ops") -> dict:
    """Run a command that must succeed and hand back its JSON body.

    A command that exits non-zero is a failure in the test, not a value to
    compare, so the status check lives here instead of in every test.
    """
    status, payload = invoke_json(argv, db=db, actor=actor)
    assert status == 0, f"{argv} failed with {status}: {payload}"
    return payload


def flags(command: str, *arguments: object, **options: object) -> list[str]:
    """Build one command line from a command and its options.

    ``flags("contract create", owner=oid, start="2026-05-01")`` reads as the
    command it runs, and a test that spells out twenty ``"--flag", value`` pairs
    becomes one call. A ``None`` or ``False`` option is left out, ``True`` adds
    the bare flag, a list repeats it, and a trailing underscore drops away so a
    reserved word can be used as a name. Positional arguments come after the
    command words: ``flags("contract suspend", contract_id, start=...)``.
    """
    argv = command.split()
    argv.extend(str(argument) for argument in arguments)
    for name, value in options.items():
        # A trailing underscore lets a keyword be a Python reserved word:
        # class_="medium" becomes --class medium, from_="2026-05-01" --from.
        clean = name[:-1] if name.endswith("_") else name
        flag = "--" + clean.replace("_", "-")
        if value is None or value is False:
            continue
        if value is True:
            argv.append(flag)
            continue
        if isinstance(value, (list, tuple)):
            for item in value:
                argv.extend([flag, str(item)])
            continue
        argv.extend([flag, str(value)])
    return argv
