# Data, logging and egress

## What is stored

One SQLite file, created 0600 in a directory created 0700. It holds the marina,
its docks and berths, owners and vessels, contracts and suspensions, stays,
closures, the waiting list, meter readings, rate plans and their power blocks,
invoices and lines, payments, the ledger and the audit trail.

There is no telemetry, no analytics and no remote database. The tool never makes
a network call.

## Backups

`sliphaven db backup PATH` writes a consistent copy through SQLite's own backup
API, sets the file to 0600, then runs an integrity check and reports it.
`sliphaven db restore PATH --yes` checks the copy before replacing the live
database, and refuses to run without `--yes`.

Backups are ordinary files: move them wherever the marina keeps its records.

## Logging

Logging is off unless `SLIPHAVEN_LOG_LEVEL` says otherwise. When it is on,
structlog writes one JSON object per line to standard output. Logs carry the
command and the record identifiers; they never carry credentials, because the
tool has none.

## Secrets

Sliphaven has no credentials to hold. Configuration comes from four environment
variables, all optional:

| variable | meaning |
| --- | --- |
| `SLIPHAVEN_DB` | database path |
| `SLIPHAVEN_ACTOR` | who is running commands |
| `SLIPHAVEN_LOG_LEVEL` | DEBUG, INFO, WARNING, ERROR, CRITICAL |
| `SLIPHAVEN_TIDE_MM` | default tide for fit checks |

Clearance tolerances can be set with `SLIPHAVEN_OVERHANG_MM`,
`SLIPHAVEN_FENDER_MM` and `SLIPHAVEN_UNDER_KEEL_MM`.

## Personal data

Owners carry a name and, optionally, an email address, a phone number, a tax
identifier and a billing address. That is the minimum a marina needs to invoice.
Nothing else about a person is stored, and nothing leaves the machine unless
the operator turns on crash reporting. With `SLIPHAVEN_SENTRY_DSN` set, an
unexpected exception is sent to that project with the command line and the actor
attached: no owner records, no invoice contents. Leave the variable unset and
nothing is sent.
