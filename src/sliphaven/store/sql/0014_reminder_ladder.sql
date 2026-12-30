-- Chasing an unpaid invoice has an order: a first note, a second, then a final
-- notice that says what happens next. The level is stored with the reminder rather
-- than counted later, because a reminder deleted by hand would otherwise renumber
-- the ones after it and the office would lose track of where it stands.
--
-- Defaulting to 1 makes every reminder written before this migration read as a
-- first notice, which is what the office had sent.

ALTER TABLE invoice_reminders ADD COLUMN level INTEGER NOT NULL DEFAULT 1;
