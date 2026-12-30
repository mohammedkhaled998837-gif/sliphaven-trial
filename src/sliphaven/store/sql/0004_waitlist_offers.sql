-- An offer of a berth has to lapse. Without a date the office cannot tell a
-- candidate who was offered a berth this morning from one who never answered
-- in March, and the berth sits empty behind an offer nobody accepted.

ALTER TABLE waitlist_entries ADD COLUMN offered_on TEXT;

CREATE INDEX waitlist_open_offers ON waitlist_entries (status, offered_on);
