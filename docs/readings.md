# Meter and water readings

A reading is a number on a meter on a day. Everything the marina bills for power
and water is the difference between two of them, so the rules around readings are
about keeping that difference honest.

## What a reading belongs to

Exactly one agreement: a contract or a stay, never both and never neither. The
agreement has to be able to bill at all, which rules out a draft contract and a
cancelled stay, and the reading has to fall inside the agreement's own period. A
reading outside it can never be billed, and it breaks the chain the next reading is
compared against.

## What a reading may not do

- **Go backwards.** A meter counts up. A reading lower than the one before it on the
  same agreement is a typo, and taking it would under-bill every unit between the
  two. The refusal names both readings.
- **Repeat a day.** One reading per berth, day and agreement. Recording the same day
  twice is refused rather than silently overwriting the first.
- **Be negative.** A negative reading is not a reading.

An equal reading is allowed: a boat that used nothing reads the same number twice.

## Reading the lists

`meter list` and `water list` show each reading and what it added since the one
before it, with the total for the run, which is the figure the office bills from.
The first reading of a run adds nothing, because there is nothing to subtract from.

```console
$ sliphaven meter list --contract CONTRACT
id                    read on     kWh    used since
--------------------  ----------  -----  ------------
mtr_01KQ...           2026-06-01  51.000  -
mtr_01KQ...           2026-06-08  60.000  9.000
```

`meter list --berth A1` reads one berth across every agreement that used it, which
is the question the office asks when a boat leaves and the next one arrives.

## The reports

`report power` and `report water` put metered consumption next to billed
consumption. The gap is what the marina gave away through the tariff's included
allowance, and it is the number that decides whether next season's allowance stays
generous.
