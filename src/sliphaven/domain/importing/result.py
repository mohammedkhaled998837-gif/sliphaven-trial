"""What an import did, row by row.

An import is allowed to succeed partially: a file of two hundred owners with
three bad rows should create a hundred and ninety-seven and tell the operator
exactly which three failed and why. The result carries that, and the CLI turns it
into a partial answer with status 1 rather than pretending everything worked.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RowFailure:
    line: int
    reason: str
    code: str


@dataclass(frozen=True, slots=True)
class ImportResult:
    kind: str
    created: tuple[str, ...] = ()
    failures: tuple[RowFailure, ...] = ()
    dry_run: bool = False
    skipped: int = 0

    @property
    def created_count(self) -> int:
        return len(self.created)

    @property
    def failure_count(self) -> int:
        return len(self.failures)

    @property
    def is_partial(self) -> bool:
        return bool(self.created) and bool(self.failures)

    @property
    def is_empty(self) -> bool:
        return not self.created and not self.failures

    def summary(self) -> str:
        verb = "would create" if self.dry_run else "created"
        noun = self.kind if self.created_count == 1 else f"{self.kind}s"
        parts = [f"{verb} {self.created_count} {noun}"]
        if self.failures:
            parts.append(f"{self.failure_count} row(s) failed")
        if self.skipped:
            parts.append(f"{self.skipped} already on file")
        return ", ".join(parts)

    def payload(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "dry_run": self.dry_run,
            "created": list(self.created),
            "created_count": self.created_count,
            "skipped": self.skipped,
            "failures": [
                {"line": failure.line, "code": failure.code, "reason": failure.reason}
                for failure in self.failures
            ],
        }
