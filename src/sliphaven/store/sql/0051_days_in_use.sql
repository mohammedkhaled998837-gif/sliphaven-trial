-- A contract that was closed keeps the days it used, as a terminated one does.
-- Before this, closing it took its berth out of every month that had passed.
-- A draft that was cancelled never used a day and keeps none.
UPDATE contracts SET bill_until=(
  SELECT min(contracts.end_date, date(substr(e.at,1,10),'+1 day')) FROM audit_events e
  WHERE e.entity_id=contracts.id AND e.action='contract.status'
  AND json_extract(e.detail,'$.to')='terminated'
  AND json_extract(e.detail,'$.from')<>'draft'
  ORDER BY e.rowid DESC LIMIT 1
) WHERE status='terminated' AND bill_until IS NULL;

-- The booking ends on its planned day. The boat is here until somebody checks it out.
DROP VIEW occupied_stays;
CREATE VIEW occupied_stays AS
 SELECT *,coalesce(checked_out_on,departure_date) AS service_end,
 coalesce(checked_out_on,CASE WHEN status='checked_in' THEN '9999-12-31'
  ELSE departure_date END) AS here_until
 FROM stays WHERE status IN ('planned','checked_in','checked_out');
