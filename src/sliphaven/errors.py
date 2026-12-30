"""Typed errors with stable codes and the process status each one maps to.

Every failure path in Sliphaven raises a subclass of :class:`SliphavenError`.
The CLI converts one into a JSON or text message and exits with the error's
``exit_code``, so scripts can branch on the status without parsing prose.

The contract is deliberately small:

* ``0`` the command answered.
* ``1`` the command answered negatively, or answered only partially.
* ``2`` the input or the environment was unusable.
"""

from __future__ import annotations

from typing import Final

EXIT_OK: Final = 0
EXIT_NEGATIVE: Final = 1
EXIT_UNUSABLE: Final = 2


class SliphavenError(Exception):
    """Base class for every error the tool reports deliberately."""

    code: str = "sliphaven.error"
    exit_code: int = EXIT_UNUSABLE
    # Set when the command has already printed its own answer and only the
    # status is left to report, so the error is not printed twice.
    reported: bool = False

    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = details

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {"error": self.code, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return payload

    def __str__(self) -> str:
        return f"{self.message} [{self.code}]"


class ValidationError(SliphavenError):
    """A value the caller supplied cannot be used as given."""

    code = "input.invalid"


class NotFoundError(SliphavenError):
    """A referenced record does not exist."""

    code = "input.not_found"


class ConflictError(SliphavenError):
    """A write would break an invariant that protects existing data."""

    code = "state.conflict"
    exit_code = EXIT_NEGATIVE


class RuleViolation(SliphavenError):
    """A domain rule rejects the request; the request itself was well formed."""

    code = "rule.rejected"
    exit_code = EXIT_NEGATIVE


class StateTransitionError(SliphavenError):
    """A lifecycle transition is not allowed from the record's current state."""

    code = "state.transition"


class PartialResult(SliphavenError):
    """The command answered, but not completely; the answer is already printed."""

    code = "result.partial"
    exit_code = EXIT_NEGATIVE
    reported = True


class StorageError(SliphavenError):
    """The database or a file on disk could not be read or written."""

    code = "storage.failure"


class ExternalFailure(SliphavenError):
    """A process, file or service Sliphaven depends on failed."""

    code = "external.failure"
