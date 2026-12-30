# Late fees

A late fee is money charged for money that arrived late. It is the one charge in
Sliphaven that an owner does not expect on the day it is raised, so the rule is
written down here in the arithmetic the code uses, and every command that can
charge one says what it is about to charge before it charges it.

## The rule

```
accrued  = principal x rate_bps x days_late / (10 000 x 365)
to_charge = accrued - already_charged
```

- `principal` is what the invoice owed before any late fee was added: its total
  less the fees already on it, less payments, credit notes and write-offs. The
  fees themselves are never part of the base, so a fee cannot be charged a fee.
- `already_charged` is every fee on that invoice so far. What a sweep charges is
  the whole fee for the days late minus that, which is what makes a daily sweep
  add one day's worth each morning instead of charging the first day again.
- `rate_bps` is an annual rate in basis points: 1200 is 12% a year. It comes from
  the marina's `late_fee_bps` setting, or from `--rate-bps` for one run. It has to
  be positive and at most 10 000, which is 100% a year; the setting refuses
  anything above that when it is set, and the charging rule refuses it again.
- `days_late` is the number of days between the invoice's due date and the day the
  fee is charged. The due date is the issue date plus the marina's `grace_days`.
- The result is rounded to the nearest cent, half up. A fee that rounds to nothing
  is refused rather than posted as a zero line.

Worked example: an invoice with 1000.00 outstanding, charged 10 days after its due
date at 1200 basis points, earns 1 200 000 000 / 3 650 000 = 328.77 cents, which
is 3.29.

A second example, because it is the mistake this rule exists to prevent: 1240.00
late by one day at 1200 basis points is 40.76 cents, rounded to 0.41. The next
morning the fee for two days is 81.53 cents, so the sweep charges 0.41 again and
the invoice stands at 1240.82. Thirty mornings of the same sweep come to 12.21,
which is one fee for thirty days, not the sum of every day counted so far.

If a payment shrinks the balance while the invoice is late, the whole fee for the
days so far is worked out again on the smaller balance. It can come to less than
what has already been charged; the difference is not refunded automatically, and
no further fee is charged on that invoice until the days run past what has been
paid for.

## Charging it

`invoice late-fee INVOICE` charges one invoice. `invoice late-fee --all-overdue`
sweeps the overdue list, charging every invoice that has not already been charged
that day, and skipping the ones that have: running the sweep twice in a morning is
an ordinary mistake and the second run costs nothing. The sweep names its two
reasons for leaving an invoice alone separately, because they mean different
things: an invoice already charged today is the sweep run twice, while an invoice
with nothing further due has had its balance paid down since the last fee, so the
fee for the days so far now comes to less than what has been charged. `--dry-run` works out the
same list and writes nothing.

A charge writes three things in one transaction: a `late_fee` line on the invoice,
which raises its total; a record in `invoice_late_fees`, which is what stops a
second charge on the same day; and one balanced ledger group, debiting receivables
and crediting `late_fee_revenue`.

## Seeing it before it is charged

- `report overdue --late-fee-bps N` adds the fee each overdue invoice has earned by
  today.
- `report arrears --late-fee-bps N` adds the total per owner.
- `report late-fees --month YYYY-MM` lists the fees already charged in a period
  with the invoice, the owner, the days late and the rate, and totals them.
- `invoice show` names the fees on one invoice with how each was worked out.
- `report summary` carries the fee income in the same place as receivables and
  deposits held.

Every one of those reads the same rule, so a quote and a charge cannot disagree.

## Where the charging stops

A marina can decide that a debt older than a certain number of days is a collection
matter rather than an interest matter. `--stop-after-days N` puts that line on a run:
past it the fee is refused on one invoice and named in the sweep's own line, so the
balance stops growing where nobody is looking. The figure is a decision the office
makes per run, not a setting, because the right line depends on the debt.

## Where a fee meets a payment plan

An invoice covered by a payment plan that the owner is keeping to does not accrue a
late fee, and the sweep names it in its own line instead of charging it. Punishing an
owner for keeping to the schedule the marina itself offered is the wrong signal, and
it is the kind of charge that ends an arrangement. A plan that slips — a day passed
with the instalment unpaid — stops being on track and the fee resumes from the days
actually late.

## Where a fee meets a closing

Closing a contract refuses while a late fee is still owed on one of its invoices,
because the fee is part of what the invoice owes. It also refuses while the
contract still has a draft invoice, which could otherwise be issued against a
closed contract, and while an invoice holds money the marina owes the owner.

## Undoing it

Voiding the invoice takes the fee back off `late_fee_revenue` and off receivables
with the rest of the invoice's postings, because the invoice should never have been
raised. The record of the fee stays in the trail: the office charged it, and the
history says so.

A fee that was charged by mistake on an invoice that stands is corrected with a
credit note for the fee amount, which is what the credit command is for.
