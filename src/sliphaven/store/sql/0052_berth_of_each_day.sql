-- An agreement keeps only the berth it has now. Each row here is one berth of one
-- contract or stay, with the days it lay there, so a month that has passed keeps its berth.
CREATE INDEX audit_berth_moves ON audit_events(entity_id, at)
 WHERE action IN ('contract.move','stay.move');

CREATE VIEW berth_use AS
WITH moves AS (
 SELECT entity_id AS id, substr(at,1,10) AS day, rowid AS seq,
  json_extract(detail,'$.from') AS berth_id
 FROM audit_events WHERE action IN ('contract.move','stay.move')
), held AS (
 SELECT 'contract' AS kind, id, owner_id, vessel_id, berth_id, start_date AS began,
  service_end, service_end AS here_until, status FROM billable_contracts
 UNION ALL
 SELECT 'stay', id, owner_id, vessel_id, berth_id, arrival_date,
  service_end, here_until, status FROM occupied_stays
), legs AS (
 SELECT id, berth_id, coalesce(lag(day) OVER (PARTITION BY id ORDER BY seq),'0001-01-01') AS since,
  day AS until_day FROM moves
 UNION ALL
 SELECT id, berth_id, coalesce((SELECT max(day) FROM moves m WHERE m.id=held.id),'0001-01-01'),
  '9999-12-31' FROM held
)
SELECT held.kind, held.id, held.owner_id, held.vessel_id, legs.berth_id, held.status,
 max(held.began, legs.since) AS from_date,
 min(held.service_end, legs.until_day) AS to_date,
 min(held.here_until, legs.until_day) AS here_until,
 held.service_end AS booked_until
FROM held JOIN legs USING(id)
WHERE max(held.began, legs.since) < min(held.here_until, legs.until_day);
