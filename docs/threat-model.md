# Threat model

Sliphaven runs on one machine in one marina office. There is no server, no
account system and no network listener, so most of what a web application has to
worry about cannot happen here. What can happen is that a file arrives from
somewhere else, or that somebody with the database in their hands changes it.

## What is worth taking

| asset | where it lives | what goes wrong if it leaks or changes |
| --- | --- | --- |
| Owner billing data (names, emails, tax ids, addresses) | `owners` | a customer's details end up in another customer's export |
| Money owed and collected | `invoices`, `payments`, `credit_notes`, `write_offs`, `ledger_entries` | the marina bills the wrong amount or cannot prove what it billed |
| The audit trail | `audit_events` | nobody can say who changed what, so a dispute is unwinnable |
| Berth occupancy and vessel measurements | `berths`, `vessels`, `stays`, `contracts` | a boat is put in a berth it does not fit, or a berth is sold twice |

## Who can reach it

- **The operator.** Runs the command line on the office machine with the
  database file readable by their user. Everything in the tool assumes this
  person is trusted; the audit trail records what they did, not whether they were
  allowed to.
- **A file.** CSV files for owners, vessels, a bank statement and meter readings,
  written by a bank, a clipboard round or an accountant's spreadsheet. This is
  the only content the tool ingests from outside.
- **Nobody else.** There is no login, no API and no daemon. If the machine is
  reachable from a network, that is the operating system's problem, not this
  tool's.

## Trust boundaries

1. **Command line to domain.** Every value is parsed by a strict type before it
   reaches the domain: money, dates, lengths and enums. A malformed value is a
   refusal, never a stored guess.
2. **CSV to repository.** A file is read with its header checked, each row
   validated on its own, and a bad row is reported with its line number and left
   out. The whole file runs in one transaction, so a partial import leaves
   nothing half-written.
3. **Domain to SQLite.** Every query binds its values. A query interpolates a
   name fixed in this codebase (a table, a column list, a clause shape), never a
   value; that is why the security scan's string-built-query warning is switched
   off, and why the rule is written down in `architecture.md`.
4. **The database file.** Anyone who can write the file can change the books.
   The tool's answer is `db verify`, which checks the rules the schema cannot
   express (every ledger group balances, an invoice total is the sum of its
   lines, payments never exceed a total, receivables match the invoices owed),
   and the audit trail, which is append-only by convention and by no update path
   in the code.

## What each input can be abused for

| path | abuse | what stops it |
| --- | --- | --- |
| `import owners/vessels` | a row with a 10 MB name, or a name that looks like SQL | lengths and text are stored as bound parameters; nothing is interpolated |
| `import payments` | a reference pointing at another owner's invoice | the invoice has to be open and the amount cannot exceed what it still owes |
| `import meters` | a reading against a berth that is not let, or a negative reading | the berth, the day and the agreement have to agree, and a negative or unreadable number is refused by line |
| `export statement` | one owner's statement carrying another's invoices | the report reads only the invoices raised against that owner's contracts and stays |
| any write | a second person using the same database | `--actor` is recorded on every audit row; there is no privilege model, by design |
| a crash | the traceback leaving the machine | reporting is off unless a DSN is configured, and the local error log stays on the disk the operator controls |

## What is deliberately out of scope

- Multi-user authentication and roles. The tool is single-operator, and the
  documentation says so rather than pretending otherwise.
- Encryption at rest. The database is a file the operator already protects with
  file permissions and disk encryption.
- Rate limiting and denial of service. There is no listener to flood.
- Payment card data. The tool records that money arrived and by which method; it
  never stores a card number, and `SECURITY.md` says so.

## Residual risks worth knowing

- A CSV written by someone hostile can still be *wrong* in ways no validation
  catches: the right berth, the right date, the wrong number. The import reports
  what it did, line by line, and the audit trail keeps the file's effect.
- The audit trail is append-only in the code, not in the schema: somebody with
  `sqlite3` and the file can rewrite history.
- `db verify` catches the mistakes the schema cannot express, but it only runs
  when somebody runs it. It is in the runbook, not in a scheduler.
