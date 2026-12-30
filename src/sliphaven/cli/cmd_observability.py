"""Health and metrics, for the supervisor and the scrape that watch the tool."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.errors import StorageError
from sliphaven.observability.health import check_health, check_missing_database
from sliphaven.observability.metrics import collect_metrics, render_prometheus


@click.command("healthcheck")
@click.pass_obj
def healthcheck(context: AppContext) -> None:
    """Answer whether the tool can work: database, schema, disk and clock.

    The database is opened without creating it: a healthcheck that creates the
    file it was asked to check reports an empty marina as healthy.
    """
    report = _health(context)
    rows = [[check.name, "ok" if check.ok else "FAILED", check.detail] for check in report.checks]
    payload = {
        "healthy": report.is_healthy,
        "checks": [
            {"name": check.name, "ok": check.ok, "detail": check.detail} for check in report.checks
        ],
    }
    if report.is_healthy:
        context.emit(payload, table(["check", "state", "detail"], rows))
        return
    context.emit(
        payload,
        table(["check", "state", "detail"], rows) + f"\n{len(report.failures)} check(s) failed",
    )
    raise StorageError(
        "the tool is not healthy", failed=", ".join(check.name for check in report.failures)
    )


def _health(context: AppContext):  # type: ignore[no-untyped-def]
    path = context.settings.db_path
    if not path.exists():
        return check_missing_database(path, clock=context.clock, reason="no database file")
    return check_health(context.connection, path, clock=context.clock)


@click.command("metrics")
@click.option(
    "--out",
    "out",
    type=click.Path(dir_okay=False, path_type=Path),
    default=None,
    help="Write the exposition to a file instead of stdout, for a textfile collector.",
)
@click.pass_obj
def metrics(context: AppContext, out: Path | None) -> None:
    """Print the marina's numbers in the Prometheus text exposition format."""
    samples = collect_metrics(context.connection, today=context.clock.today())
    body = render_prometheus(samples)
    if out is None:
        click.echo(body, nl=False)
        return
    try:
        out.write_text(body, encoding="utf-8")
    except OSError as exc:
        raise StorageError("cannot write the metrics file", path=str(out), reason=str(exc)) from exc
    click.echo(f"wrote {len(samples)} metric(s) to {out}")


def register(root: click.Group) -> None:
    root.add_command(healthcheck)
    root.add_command(metrics)
