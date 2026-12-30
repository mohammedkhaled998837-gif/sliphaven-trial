"""Crash reports an operator can point at their own Sentry project.

The tool never requires a reporting service: with no DSN configured it does
nothing, and the CLI prints the error it always printed. With one configured, an
unexpected exception is sent with the command, the actor and the database path
attached, so the report says what the operator was doing when it broke.

The client is an optional dependency. Importing it is deferred so a plain
install stays dependency-free.
"""

from __future__ import annotations

import json
import os
import traceback
from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, cast


class _NoScope:
    """A scope that quietly drops what is attached to it, for a client without one."""

    def set_extra(self, key: str, value: object) -> None:
        """Nothing to attach to: the report still goes, without the extra context."""


DSN_VARIABLE = "SLIPHAVEN_SENTRY_DSN"
ENVIRONMENT_VARIABLE = "SLIPHAVEN_ENVIRONMENT"
LOG_VARIABLE = "SLIPHAVEN_ERROR_LOG"
DEFAULT_LOG = "~/.local/state/sliphaven/errors.jsonl"
TRACEBACK_LIMIT = 4000


#: Whether a reporting client was started for this process. A client that is
#: installed but never started has nowhere to send anything, so this is what makes
#: ``capture_exception`` answer honestly rather than on the import succeeding.
_started = False


def install_error_tracking(env: Mapping[str, str] | None = None) -> bool:
    """Start the reporter when a DSN is configured and the client is installed.

    Returns whether reports will be sent. A DSN without the client is a
    configuration the operator has to hear about, so it raises rather than
    silently dropping every report.
    """
    source = os.environ if env is None else env
    dsn = source.get(DSN_VARIABLE, "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise RuntimeError(
            f"{DSN_VARIABLE} is set but sentry-sdk is not installed; "
            "install the observability extra or unset the variable"
        ) from exc
    options: dict[str, object] = {
        "environment": source.get(ENVIRONMENT_VARIABLE, "").strip() or "production",
        "traces_sample_rate": 0.0,
        "send_default_pii": False,
    }
    global _started
    start_client(sentry_sdk, dsn, options)
    _started = True
    return True


def start_client(client: object, dsn: str, options: dict[str, object]) -> dict[str, object]:
    """Start the reporter with the options this version of the client accepts.

    The client is an optional dependency with no upper pin in the extra, and a
    major version removed an option this code passed. Rather than guess which
    options a given release still knows, the ones it rejects are dropped and the
    start is tried again: the client's own complaint is the list of what it wants,
    and an operator with a newer client still gets reports.
    """
    remaining = dict(options)
    while True:
        try:
            client.init(dsn=dsn, **remaining)  # type: ignore[attr-defined]
        except TypeError as error:
            rejected = _rejected_option(error, remaining)
            if rejected is None:
                raise
            del remaining[rejected]
            continue
        return remaining


def _rejected_option(error: TypeError, options: Mapping[str, object]) -> str | None:
    """The option a client refused, when its message names one this code sent."""
    message = str(error)
    marker = "Unknown option"
    if marker not in message:
        return None
    for name in options:
        if f"'{name}'" in message or f'"{name}"' in message:
            return name
    return None


def capture_exception(error: BaseException, context: Mapping[str, object]) -> bool:
    """Attach context to an unexpected error and send it, if reporting is on."""
    if not _started:
        return False
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - depends on the install
        return False
    with _scope(sentry_sdk) as scope:
        for key, value in context.items():
            scope.set_extra(key, value)
        sentry_sdk.capture_exception(error)
    return True


class _Scope(Protocol):
    """What this module asks of a scope: somewhere to put the context."""

    def set_extra(self, key: str, value: object) -> None: ...


def _scope(client: object) -> AbstractContextManager[_Scope]:
    """A scope to attach context to, by whichever name this client gives it.

    The client renamed its scope helper across a major version. Asking for the
    names in turn costs three lines and keeps reporting working on both, which is
    what an optional dependency with a range in the extra requires.
    """
    for name in ("push_scope", "new_scope", "isolation_scope"):
        factory = getattr(client, name, None)
        if callable(factory):
            return cast(AbstractContextManager[_Scope], factory())
    return nullcontext(_NoScope())


def error_log_path(env: Mapping[str, str] | None = None) -> Path:
    """Where crashes are written when no reporting service is configured."""
    source = os.environ if env is None else env
    raw = source.get(LOG_VARIABLE, "").strip()
    return Path(raw or DEFAULT_LOG).expanduser()


def record_locally(
    error: BaseException,
    context: Mapping[str, object],
    *,
    path: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Append one JSON line about the crash, so an unattended run leaves a trace.

    This is the default: an operator who configures nothing still gets a file
    that says which command broke, when, and with what traceback.
    """
    target = Path(path).expanduser() if path is not None else error_log_path(env)
    target.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "error": type(error).__name__,
        "message": str(error),
        "context": dict(context),
        "traceback": "".join(traceback.format_exception(type(error), error, error.__traceback__))[
            -TRACEBACK_LIMIT:
        ],
    }
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
    return target


def report_crash(error: BaseException, context: Mapping[str, object]) -> bool:
    """Write the local line always, and send the report when a DSN is set."""
    record_locally(error, context)
    return capture_exception(error, context)
