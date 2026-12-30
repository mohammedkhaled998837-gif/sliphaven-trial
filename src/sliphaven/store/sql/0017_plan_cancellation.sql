-- A plan can be ended as well as agreed: the owner stops paying, or the marina finds
-- a better arrangement. The schedule stays in the table with the day it was called
-- off and why, because a plan that vanishes leaves the office unable to say what was
-- agreed when the debt is questioned later.
--
-- A cancelled plan is no longer the arrangement in force, so it stops holding the
-- late fee back and drops off the book report.

ALTER TABLE payment_plans ADD COLUMN cancelled_on TEXT;
ALTER TABLE payment_plans ADD COLUMN cancel_reason TEXT;

-- One plan in force per invoice, and any number of cancelled ones behind it: the old
-- index refused a second plan even after the first had been called off.
DROP INDEX IF EXISTS payment_plans_by_invoice;
CREATE UNIQUE INDEX payment_plans_in_force ON payment_plans (invoice_id)
    WHERE cancelled_on IS NULL;
