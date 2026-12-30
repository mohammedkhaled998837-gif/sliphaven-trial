-- The same owner was typed twice: once when the contract was written and again when the boat was
-- added. The two records have to become one, and the one that is folded away has to stay on file
-- pointing at the survivor, because invoices and the audit trail already name it.

ALTER TABLE owners ADD COLUMN merged_into TEXT;

ALTER TABLE owners ADD COLUMN merged_on TEXT;
