-- Only a season ended in use leaves days for a later billing run. A cancelled
-- draft or an account closed and settled has no remaining billing window.
ALTER TABLE contracts ADD COLUMN bill_until TEXT;
