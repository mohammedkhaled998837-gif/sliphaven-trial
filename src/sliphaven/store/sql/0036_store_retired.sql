-- A line stops being stocked: the supplier stopped making the fender, or the yard moved to a bigger
-- shackle and the old code is still on the shelf label. Deleting the line would take its movements
-- with it, and those movements are why last season's bill says what it says.
--
-- So a line is retired rather than removed: it stops appearing on the shelf and on the shopping list,
-- its movements stay readable, and the reason it went is written next to the day it went.

ALTER TABLE store_items ADD COLUMN retired_on TEXT;

ALTER TABLE store_items ADD COLUMN retire_reason TEXT;
