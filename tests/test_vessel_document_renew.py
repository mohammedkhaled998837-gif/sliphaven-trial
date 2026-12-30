"""Putting a new date on a paper the boat already has.

A renewal is not a new paper: the same cover continues from the day the old one ran out, and the
policy number stays unless the insurer sent a new one.
"""

from __future__ import annotations

from tests.cli_runner import invoke_json, invoke_streams, ok


def _record(
    db: object, vessel: object, kind: str, expires: str, reference: str | None = None
) -> None:
    """Put one paper on file."""
    argv = ["vessel", "document", "record", str(vessel), "--kind", kind, "--expires", expires]
    if reference is not None:
        argv += ["--reference", reference]
    ok(argv, db=db)  # type: ignore[arg-type]


def test_a_renewal_moves_the_date_and_keeps_the_policy_number(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "insurance", "2026-12-31", "POL-9")
    payload = invoke_json(
        [
            "vessel",
            "document",
            "renew",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-12-31",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["expires_on"] == "2027-12-31"
    assert payload["reference"] == "POL-9"


def test_a_renewal_can_carry_the_new_certificate_number(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "survey", "2026-12-31", "SUR-1")
    payload = invoke_json(
        [
            "vessel",
            "document",
            "renew",
            str(cli_yard["vessel"]),
            "--kind",
            "survey",
            "--expires",
            "2028-01-31",
            "--reference",
            "SUR-2",
        ],
        db=db,  # type: ignore[arg-type]
    )[1]
    assert payload["reference"] == "SUR-2"
    assert payload["expires_on"] == "2028-01-31"


def test_a_renewal_that_would_shorten_the_cover_is_refused(cli_yard: dict[str, object]) -> None:
    db = cli_yard["db"]
    _record(db, cli_yard["vessel"], "insurance", "2027-06-30")
    code, out, err = invoke_streams(
        [
            "vessel",
            "document",
            "renew",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-01-01",
        ],
        db=db,  # type: ignore[arg-type]
    )
    assert code != 0
    assert "run past the paper it replaces" in out + err


def test_a_paper_that_was_never_recorded_cannot_be_renewed(cli_yard: dict[str, object]) -> None:
    code, out, err = invoke_streams(
        [
            "vessel",
            "document",
            "renew",
            str(cli_yard["vessel"]),
            "--kind",
            "insurance",
            "--expires",
            "2027-06-30",
        ],
        db=cli_yard["db"],  # type: ignore[arg-type]
    )
    assert code != 0
    assert "no such paper to renew" in out + err
