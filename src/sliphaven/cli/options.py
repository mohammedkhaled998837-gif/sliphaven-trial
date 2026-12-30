"""Output and identity options that work on every command.

``--json`` and ``--actor`` are declared once here and attached to every leaf
command, so an operator can write either ``sliphaven --json invoice list`` or
``sliphaven invoice list --json``. Without this a script that appends its flags
to the end of a command line would be rejected by click as an unknown option.
"""

from __future__ import annotations

import functools
from collections.abc import Callable

import click

JSON_OPTION = click.Option(
    ["--json", "json_output"],
    is_flag=True,
    default=False,
    expose_value=True,
    help="Print machine readable JSON.",
)

ACTOR_OPTION = click.Option(
    ["--actor", "actor_override"],
    default=None,
    expose_value=True,
    help="Who is running this command, recorded in the audit log.",
)


def attach(command: click.Command) -> None:
    """Give one leaf command the shared options, and route them to the context."""
    if isinstance(command, click.Group):
        for child in command.commands.values():
            attach(child)
        return
    if any(param.name == "json_output" for param in command.params):
        return
    command.params.extend([JSON_OPTION, ACTOR_OPTION])
    command.callback = _wrap(command.callback)


def _wrap(callback: Callable[..., object] | None) -> Callable[..., object]:
    if callback is None:  # pragma: no cover - every leaf command has one
        raise TypeError("a command without a callback cannot take output options")

    @functools.wraps(callback)
    def wrapper(*args: object, **kwargs: object) -> object:
        from sliphaven.cli.context import AppContext

        json_output = kwargs.pop("json_output", False)
        actor_override = kwargs.pop("actor_override", None)
        context = click.get_current_context().find_object(AppContext)
        if context is not None:
            if json_output:
                context.json_output = True
            if isinstance(actor_override, str) and actor_override:
                context.actor = actor_override
        return callback(*args, **kwargs)

    return wrapper
