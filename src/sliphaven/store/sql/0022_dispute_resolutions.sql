-- Lifting a dispute used to erase the fact that there had been one: the invoice went back to
-- being an ordinary debt and the query, its reason and the day it was answered disappeared.
-- The office needs that history, because "we looked at this for six weeks and found nothing"
-- is the answer an owner remembers when the same bill is queried again.
--
-- The resolution keeps the day the dispute was lifted and the words used to answer it.

ALTER TABLE invoices ADD COLUMN dispute_lifted_on TEXT;
ALTER TABLE invoices ADD COLUMN dispute_resolution TEXT;
