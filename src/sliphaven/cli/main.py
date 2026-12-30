"""The root command and the exit-code contract.

Every command runs inside :func:`run`, which turns a deliberate failure into the
status the error declares: 0 answered, 1 answered negatively or partially, 2
unusable input or environment. An unexpected exception is not caught: a bug
should look like a bug, not like a polite refusal.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Sequence
from importlib import import_module
from types import ModuleType

import click

from sliphaven.cli.context import AppContext
from sliphaven.cli.options import attach as attach_output_options
from sliphaven.config import Settings
from sliphaven.errors import EXIT_OK, SliphavenError
from sliphaven.logging_setup import command_logger, configure_logging
from sliphaven.observability.errors import install_error_tracking, report_crash
from sliphaven.version import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.option(
    "--db",
    "db_path",
    type=click.Path(path_type=str),
    default=None,
    help="Database file. Defaults to $SLIPHAVEN_DB or ./sliphaven.db.",
)
@click.option(
    "--actor", default=None, help="Who is running this command, recorded in the audit log."
)
@click.option("--json", "json_output", is_flag=True, help="Print machine readable JSON.")
@click.version_option(version=__version__, prog_name="sliphaven")
@click.pass_context
def cli(
    ctx: click.Context,
    db_path: str | None,
    actor: str | None,
    json_output: bool,
) -> None:
    """Berth allocation, contracts and metered billing for a small marina."""

    env = {} if db_path is None else {"SLIPHAVEN_DB": db_path}
    if actor is not None:
        env["SLIPHAVEN_ACTOR"] = actor
    settings = Settings.from_env(env) if env else Settings.from_env()
    context = AppContext(
        settings=settings,
        json_output=json_output,
        actor=actor if actor is not None else settings.default_actor,
    )
    ctx.obj = context
    ctx.call_on_close(context.close)


#: The command modules in registration order: a group before the module that adds to it.
_ORDER = (
    "cmd_db",
    "cmd_db_inventory",
    "cmd_marina",
    "cmd_dock",
    "cmd_berth",
    "cmd_berth_free",
    "cmd_berth_hold",
    "cmd_owner",
    "cmd_vessel",
    "cmd_vessel_document",
    "cmd_plan",
    "cmd_contract",
    "cmd_contract_change",
    "cmd_demo",
    "cmd_stay",
    "cmd_stay_change",
    "cmd_waitlist",
    "cmd_closure",
    "cmd_work",
    "cmd_meter",
    "cmd_water",
    "cmd_invoice",
    "cmd_invoice_adjust",
    "cmd_invoice_dispute",
    "cmd_payment",
    "cmd_payment_plan",
    "cmd_reminders",
    "cmd_remind_batch",
    "cmd_remind_plans",
    "cmd_observability",
    "cmd_report",
    "cmd_meter_swap",
    "cmd_berth_swap",
    "cmd_export",
    "cmd_export_statement",
    "cmd_import",
    "cmd_audit",
    "cmd_store",
    "cmd_store_orders",
    "cmd_berth_inspection",
    "cmd_report_condition",
    "cmd_report_walk",
    "cmd_report_store",
    "cmd_contract_sublet",
    "cmd_report_sublets",
    "cmd_fuel",
    "cmd_report_fuel",
)


def _modules() -> tuple[ModuleType, ...]:
    """Every command module, imported here because each one imports the CLI back."""
    return tuple(import_module(f"sliphaven.cli.{name}") for name in _ORDER)


def _register() -> None:
    """Attach every module to the root group, in the order they depend on each other."""
    for module in _modules():
        module.register(cli)
    attach_output_options(cli)


def run(argv: Sequence[str] | None = None) -> int:
    """Invoke the CLI and translate a deliberate error into its exit status."""
    _register()
    install_error_tracking()
    arguments = list(argv) if argv is not None else sys.argv[1:]
    configure_logging(Settings.from_env().log_level)
    log = command_logger()
    started = time.perf_counter()
    command = _command_name(arguments)
    try:
        cli.main(args=arguments, standalone_mode=False)
    except SliphavenError as error:
        log.warning(
            "command.refused",
            command=command,
            code=error.code,
            detail=error.message,
            elapsed_ms=_elapsed(started),
        )
        if error.reported:
            return error.exit_code
        if "--json" in arguments:
            click.echo(_error_json(error))
        click.echo(str(error), err=True)
        return error.exit_code
    except click.ClickException as error:
        error.show()
        return error.exit_code
    except click.exceptions.Abort:
        return EXIT_OK
    except Exception as error:  # a bug: report it, then let it surface
        log.error("command.failed", command=command, elapsed_ms=_elapsed(started))
        report_crash(error, {"command": command, "argv": arguments})
        raise
    log.info("command.done", command=command, elapsed_ms=_elapsed(started))
    return EXIT_OK


def _error_json(error: SliphavenError) -> str:
    import json

    return json.dumps(error.to_payload(), default=str, sort_keys=True)


def main() -> int:
    return run()


def _command_name(arguments: Sequence[str]) -> str:
    """The words that name the command, without the global options in front."""
    words: list[str] = []
    skip = False
    for token in arguments:
        if skip:
            skip = False
            continue
        if token in ("--db", "--actor"):
            skip = True
            continue
        if token.startswith("-"):
            continue
        words.append(token)
        if len(words) == 2:
            break
    return " ".join(words) or "sliphaven"


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
