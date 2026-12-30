"""Structured logging configured once, at the edge.

The domain never logs. The CLI configures structlog so a failing command can be
traced with ``SLIPHAVEN_LOG_LEVEL=INFO`` without the library printing anything
by default.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from sliphaven.config import LOG_LEVELS
from sliphaven.errors import ValidationError


def configure_logging(level: str) -> None:
    if level not in LOG_LEVELS:
        raise ValidationError("unknown log level", given=level)
    logging.basicConfig(format="%(message)s", level=getattr(logging, level))
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, level)),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )


def command_logger() -> Any:
    """The logger the command line writes its own lines to, one per command.

    Logs go to standard error so a command that answers in JSON on standard
    output keeps that stream readable by a script.
    """
    return structlog.get_logger("sliphaven.command")
