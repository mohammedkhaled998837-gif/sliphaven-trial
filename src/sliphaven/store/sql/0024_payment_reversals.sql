-- A payment could be recorded and never taken back: a cheque that bounced, a card chargeback, a
-- figure keyed twice all left the invoice reading settled and the cash book reading money the
-- marina does not have. A reversal keeps the payment row and says when and why it was taken back,
-- so the invoice owes the money again and the trail shows both halves.

ALTER TABLE payments ADD COLUMN reversed_on TEXT;

ALTER TABLE payments ADD COLUMN reverse_reason TEXT;
