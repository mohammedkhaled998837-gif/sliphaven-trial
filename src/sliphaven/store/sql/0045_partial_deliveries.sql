-- A supplier delivers two of the three lines and says the rest is on Thursday. The order is not in,
-- and it is not still entirely out either, and an order that can only be all-in or all-out makes the
-- office lie to itself in one direction or the other: either the shelf says it has stock it has not
-- got, or the order sits open for a week after the fenders arrived.
--
-- So each line counts what has actually turned up against what was ordered, and the order closes when
-- every line is in. A line received twice is two deliveries against one order, which is what the
-- supplier's invoice will say as well.

ALTER TABLE purchase_order_lines ADD COLUMN received_milli INTEGER NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS purchase_order_lines_outstanding
    ON purchase_order_lines (order_id, received_milli);
