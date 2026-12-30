"""The marina record and its billing settings."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.store.repositories.marinas import MarinaRepository
from sliphaven.store.repositories.settings import SettingsRepository


@click.group()
def marina() -> None:
    """Set up the marina and read its settings."""


def register(root: click.Group) -> None:
    from sliphaven.cli import cmd_backup  # noqa: F401  (registers the backup command)

    root.add_command(marina)


@marina.command("setup")
@click.option("--name", required=True, help="The marina's name.")
@click.option("--currency", default="USD", show_default=True, help="Three letter currency code.")
@click.pass_obj
def setup(context: AppContext, name: str, currency: str) -> None:
    """Create the marina record. Only one is allowed per database."""
    repository = MarinaRepository(context.connection, context.clock)
    record = repository.create(name=name, currency=currency, actor=context.require_actor())
    context.emit(
        {"id": record.id, "name": record.name, "currency": record.currency},
        f"marina {record.name} created ({record.id}) in {record.currency}",
    )


@marina.command("show")
@click.pass_obj
def show(context: AppContext) -> None:
    """Show the marina and its settings."""
    record = MarinaRepository(context.connection, context.clock).require_first()
    settings = SettingsRepository(context.connection, context.clock).effective(record.id)
    body = table(
        ["setting", "value"],
        [["name", record.name], ["currency", record.currency]]
        + [[key, value] for key, value in settings.items()],
    )
    context.emit(
        {"id": record.id, "name": record.name, "currency": record.currency, "settings": settings},
        body,
    )


@marina.command("set")
@click.argument("key")
@click.argument("value", type=int)
@click.pass_obj
def set_setting(context: AppContext, key: str, value: int) -> None:
    """Set an integer setting such as grace_days."""
    record = MarinaRepository(context.connection, context.clock).require_first()
    SettingsRepository(context.connection, context.clock).set_int(
        record.id, key, value, actor=context.require_actor()
    )
    context.emit({"key": key, "value": value}, f"{key} set to {value}")
