-- "Ring him back in March" is written in a note and lost by April. A note that carries a day to come
-- back to it is the difference between a promise the office keeps and one it merely wrote down.
--
-- So a note may carry the day somebody has to act on it, and the day that was done. A note with no
-- follow-up day is an observation; a note with one is work, and the work is finished when the done
-- day is written, not when somebody says they rang.

ALTER TABLE owner_notes ADD COLUMN due_on TEXT;
ALTER TABLE owner_notes ADD COLUMN done_on TEXT;

CREATE INDEX IF NOT EXISTS owner_notes_due ON owner_notes (done_on, due_on);
