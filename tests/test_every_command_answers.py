"""Every documented command, run once, has to answer.

A command whose callback has a bug the tests never reach sits in the help text
looking usable. This walks the parser, builds the smallest legal argument list for
each leaf command, runs it against a seeded marina and requires an answer: an exit
code and a message, never a traceback. A new command is covered the moment it is
registered, and a broken one fails here by name.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from pathlib import Path

import click
import pytest

import sliphaven.errors as errors_module
from sliphaven.cli.main import _register, cli
from tests.cli_runner import invoke_streams
from tests.cli_yard import build_yard

_register()  # the tree is attached when the program runs, so attach it here too

#: A value for a required option, by the type of the value it wants.
SAMPLE: dict[str, str] = {
    "money": "10.00",
    "integer": "1",
    "int": "1",
    "float": "4.0",
    "dimension": "4.0",
    "decimal": "4.0",
}

#: The first date the builder offers; each later date option is a week further
#: on, so a command that wants a window is given one that runs forwards.
FIRST_DATE = date(2026, 6, 1)

#: Words in a parsing error that mean the argument list the builder made was
#: wrong, so the command's own code never ran and the test proves nothing.
BUILDER_MISTAKES = (
    "No such option",
    "unexpected extra argument",
    "Missing argument",
    "Missing option",
    "Got unexpected",
)


#: What a deliberate refusal ends with: the error's own code, in brackets.
CODE = re.compile(r"\[([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)\]$")


def deliberate_codes() -> frozenset[str]:
    """Every code the tool can refuse with, read off the error classes."""
    found: set[str] = set()
    pending = [errors_module.SliphavenError]
    while pending:
        current = pending.pop()
        found.add(current.code)
        pending.extend(current.__subclasses__())
    return frozenset(found)


CODES = deliberate_codes()


def refusal_code(errors: str) -> str | None:
    """The code on the last line the command wrote, when it ends with one."""
    lines = [line for line in errors.splitlines() if line.strip()]
    if not lines:
        return None
    match = CODE.search(lines[-1].strip())
    return match.group(1) if match else None


def leaves(
    group: click.Group, prefix: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], click.Command]]:
    """Every command under ``group``, with the words that reach it."""
    found: list[tuple[tuple[str, ...], click.Command]] = []
    for name, command in sorted(group.commands.items()):
        words = (*prefix, name)
        if isinstance(command, click.Group):
            found.extend(leaves(command, words))
        else:
            found.append((words, command))
    return found


def sample_for(param: click.Parameter, directory: Path, dates: list[int]) -> str:
    """A value the parameter will accept, chosen from what it asks for."""
    kind = getattr(param.type, "name", "").lower()
    if isinstance(param.type, click.Choice):
        return str(param.type.choices[0])
    if kind == "path":
        return str(directory / "sample.csv")
    if kind == "date":
        offset = dates[0]
        dates[0] += 1
        return (FIRST_DATE + timedelta(days=7 * offset)).isoformat()
    if kind in SAMPLE:
        return SAMPLE[kind]
    if param.name and "id" in param.name:
        return "unknown-id"
    return "sample"


def argv_for(words: tuple[str, ...], command: click.Command, directory: Path) -> list[str]:
    """The command words plus a value for every required parameter."""
    arguments = list(words)
    dates = [0]
    for param in command.params:
        if not param.required:
            continue
        value = sample_for(param, directory, dates)
        if isinstance(param, click.Argument):
            arguments.append(value)
        else:
            # The name the command actually accepts, not the parameter's own
            # name: an option declared as ``--owner`` has the parameter name
            # ``owner_id``, and a misspelt option never reaches the callback.
            arguments.extend([param.opts[0], value])
    return arguments


def assert_answers(arguments: list[str], database: Path) -> None:
    """Require an answer from one command: a status, and a named refusal."""
    name = " ".join(arguments)
    try:
        status, output, errors = invoke_streams(arguments, db=database)
    except Exception as raised:
        raise AssertionError(f"{name} crashed with {type(raised).__name__}: {raised}") from raised
    said = output + errors
    assert status in (0, 1, 2), f"{name} exited {status}: {said[-400:]}"
    assert "Traceback" not in said, said[-400:]
    assert said.strip(), f"{name} said nothing at all"
    if status != 0:
        # A non-zero status has to be a refusal the tool chose, named by its own
        # code. A bare exception, or a message with no code, is a bug that the
        # exit status alone would hide.
        code = refusal_code(errors)
        if code in CODES:
            return
        last = errors.strip().splitlines()[-1] if errors.strip() else ""
        assert not any(mistake in last for mistake in BUILDER_MISTAKES), (
            f"{name} never reached its own code, so the smoke test proved nothing: {last}"
        )
        assert last.startswith("Error: "), f"{name} exited {status} without a code: {said[-400:]}"


def test_the_parser_offers_commands_to_check() -> None:
    commands = leaves(cli)
    assert len(commands) > 40, "the command tree should not shrink without somebody noticing"


@pytest.mark.parametrize(
    ("words", "command"),
    leaves(cli),
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else "",
)
def test_every_command_answers(
    words: tuple[str, ...], command: click.Command, tmp_path: Path
) -> None:
    """Run one command against a seeded marina and require an answer, not a crash."""
    database = tmp_path / "marina.db"
    build_yard(database)
    arguments = argv_for(words, command, tmp_path)
    assert_answers(arguments, database)
    # Then again on the marina the first run left behind: a command that only
    # works on an untouched database, or that leaves one it cannot work on
    # again, is as broken as one that crashes the first time.
    assert_answers(arguments, database)


def test_the_runner_still_reports_a_refusal_for_an_unknown_reference(tmp_path: Path) -> None:
    """The smoke test above passes on a refusal, so a refusal is checked separately."""
    database = tmp_path / "marina.db"
    build_yard(database)
    status, _, errors = invoke_streams(["invoice", "show", "INV-9999"], db=database)
    assert status == 2
    assert "no invoice with that id or number" in errors


def test_the_smoke_check_fails_a_command_that_raises(tmp_path: Path) -> None:
    """The check above is only worth having if it fails when a command breaks."""
    database = tmp_path / "marina.db"
    build_yard(database)

    @click.command("__selftest_raises")
    def raises() -> None:
        raise RuntimeError("a bug the smoke test should catch")

    cli.add_command(raises)
    try:
        with pytest.raises(AssertionError, match="crashed with RuntimeError"):
            assert_answers([raises.name or ""], database)
    finally:
        cli.commands.pop(raises.name or "", None)
    # An argument list the command does not accept never reaches its own code,
    # so the check above would pass on nothing at all. That has to fail loudly.
    with pytest.raises(AssertionError, match="never reached its own code"):
        assert_answers(["berth", "list", "--not-an-option", "x"], database)


def test_a_refusal_is_recognised_by_the_code_it_ends_with() -> None:
    assert refusal_code("no berth with that id or number [input.not_found]\n") == "input.not_found"
    assert refusal_code("Error: a plain message\n") is None
    assert refusal_code("") is None
    assert refusal_code("Traceback (most recent call last):\nValueError: bad\n") is None
    assert "input.not_found" in CODES
    assert "rule.rejected" in CODES
