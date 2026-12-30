-- When the shelf runs out of 30cm fenders, the yard hands out 40cm ones and says so on the bill. What
-- nobody writes down is which line stands in for which, so the person at the counter either knows it
-- or rings somebody who does.
--
-- A substitute is one line standing in for another: not a replacement, because both stay on the
-- shelf, and not an equivalence, because the bigger fender costs more. The note is where the yard says
-- which way round it is safe to hand over.

CREATE TABLE IF NOT EXISTS store_substitutes (
    item_id TEXT NOT NULL REFERENCES store_items (id) ON DELETE CASCADE,
    substitute_id TEXT NOT NULL REFERENCES store_items (id) ON DELETE CASCADE,
    note TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (item_id, substitute_id),
    CHECK (item_id <> substitute_id)
);

CREATE INDEX IF NOT EXISTS store_substitutes_by_item ON store_substitutes (item_id);
