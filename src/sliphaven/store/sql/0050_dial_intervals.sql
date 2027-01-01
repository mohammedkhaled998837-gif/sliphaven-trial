-- Preserve the quantities shown on sent bills before changing how we read dials.
CREATE TABLE legacy_dial_bills AS
SELECT id FROM invoice_days;
CREATE TABLE dial_marks (
 id TEXT PRIMARY KEY, utility TEXT NOT NULL, berth_id TEXT NOT NULL REFERENCES berths(id),
 read_on TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>=0), actor TEXT NOT NULL,
 UNIQUE(utility,berth_id,read_on)
);
CREATE TABLE water_swaps (
 id TEXT PRIMARY KEY, berth_id TEXT NOT NULL REFERENCES berths(id),swapped_on TEXT NOT NULL,
 closing INTEGER NOT NULL CHECK(closing>=0),opening INTEGER NOT NULL CHECK(opening>=0),
 old_serial TEXT NOT NULL,new_serial TEXT NOT NULL,reason TEXT NOT NULL,actor TEXT NOT NULL,
 UNIQUE(berth_id,swapped_on)
);
CREATE VIEW dial_swaps AS
 SELECT 'meter' utility,id,berth_id,swapped_on,closing_kwh_milli closing,opening_kwh_milli opening
 FROM meter_swaps
 UNION ALL SELECT 'water',id,berth_id,swapped_on,closing,opening FROM water_swaps;
CREATE VIEW dial_points AS
 SELECT 'meter' utility,id,berth_id,read_on,kwh_milli amount,contract_id,stay_id,1 phase
 FROM meter_readings
 UNION ALL SELECT 'water',id,berth_id,read_on,litres,contract_id,stay_id,1 FROM water_readings
 UNION ALL SELECT utility,id,berth_id,read_on,amount,NULL,NULL,0 FROM dial_marks
 UNION ALL SELECT s.utility,s.id,s.berth_id,s.swapped_on,s.closing,NULL,NULL,1
 FROM dial_swaps s WHERE NOT EXISTS (
 SELECT 1 FROM meter_readings r WHERE s.utility='meter' AND r.berth_id=s.berth_id AND r.read_on=s.swapped_on
 UNION ALL SELECT 1 FROM water_readings w WHERE s.utility='water' AND w.berth_id=s.berth_id AND w.read_on=s.swapped_on)
 UNION ALL SELECT utility,id||'-open',berth_id,swapped_on,opening,NULL,NULL,2
 FROM dial_swaps;
CREATE VIEW dial_intervals AS
WITH points AS (
 SELECT *,lag(amount) OVER dial previous,lead(id) OVER dial next_id,
 lead(phase) OVER dial next_phase FROM dial_points
 WINDOW dial AS (PARTITION BY utility,berth_id ORDER BY read_on,phase,id)
)
SELECT *, CASE WHEN phase=2 OR (phase=0 AND previous IS NULL) THEN 0
 ELSE max(0,amount-coalesce(previous,0)) END used FROM points;
CREATE VIEW power_intervals AS
 SELECT *,used kwh_milli FROM dial_intervals WHERE utility='meter';
CREATE VIEW water_intervals AS
 SELECT *,used litres FROM dial_intervals WHERE utility='water';

CREATE TABLE legacy_usage AS
WITH old AS (
 SELECT id,read_on,kwh_milli used,correction FROM meter_usage
 UNION ALL SELECT id,read_on,litres,correction FROM water_usage
)
SELECT o.* FROM old o JOIN dial_points p ON p.id=o.id
WHERE EXISTS (SELECT 1 FROM invoice_days i WHERE i.subject_id=coalesce(p.contract_id,p.stay_id)
 AND i.period_start<=p.read_on AND i.period_end>p.read_on);
CREATE INDEX prior_usage ON legacy_usage(id);
CREATE TABLE dial_adjustments(id TEXT NOT NULL, day TEXT NOT NULL, delta INTEGER NOT NULL,
 conversion INTEGER NOT NULL DEFAULT 0, usage_day TEXT);
-- Before first issue, price and report the corrected quantity together.
-- Keep the actual correction date for the history and the spike report.
CREATE TRIGGER usage_before_issue AFTER INSERT ON dial_adjustments WHEN new.conversion=0 BEGIN
 UPDATE dial_adjustments SET usage_day=(
   SELECT p.read_on FROM dial_points p WHERE p.id=new.id
   AND coalesce(p.contract_id,p.stay_id) IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM invoice_days i
     WHERE i.subject_id=coalesce(p.contract_id,p.stay_id)
     AND i.period_start<=p.read_on AND i.period_end>p.read_on)
 ) WHERE rowid=new.rowid;
END;
CREATE INDEX adjustment_reading ON dial_adjustments(id);
-- A correction moves both adjacent intervals on the correction day.
CREATE VIEW usage_journal AS
SELECT p.id,p.utility,p.berth_id,p.contract_id,p.stay_id,p.read_on,
 p.used-coalesce((SELECT sum(delta) FROM dial_adjustments a WHERE a.id=p.id),0) used,
 0 correction FROM dial_intervals p WHERE p.phase<>2
 AND NOT EXISTS (SELECT 1 FROM legacy_usage h WHERE h.id=p.id)
UNION ALL
SELECT p.id,p.utility,p.berth_id,p.contract_id,p.stay_id,h.read_on,h.used,h.correction
 FROM legacy_usage h JOIN dial_points p ON p.id=h.id
UNION ALL
SELECT p.id,p.utility,p.berth_id,p.contract_id,p.stay_id,coalesce(a.usage_day,a.day),a.delta,a.delta
 FROM dial_adjustments a JOIN dial_points p ON p.id=a.id;
DROP VIEW meter_usage;
DROP VIEW water_usage;
CREATE VIEW meter_usage AS SELECT *,used kwh_milli FROM usage_journal
 WHERE utility='meter' AND coalesce(contract_id,stay_id) IS NOT NULL;
CREATE VIEW water_usage AS SELECT *,used litres FROM usage_journal
 WHERE utility='water' AND coalesce(contract_id,stay_id) IS NOT NULL;

-- Each amendment records the end it replaced. A report uses the first
-- amendment strictly after its cutoff, or the current terms if none followed.
CREATE VIEW contract_terms AS
WITH changes AS (
 SELECT entity_id id,substr(at,1,10) day,rowid seq,
 CASE WHEN action='contract.extend' THEN json_extract(detail,'$.from') END old_end,
 CASE WHEN action='contract.status' THEN json_extract(detail,'$.from') END old_status
 FROM audit_events WHERE action='contract.extend'
 OR (action='contract.status' AND json_extract(detail,'$.to')='terminated')
), windows AS (
 SELECT id,coalesce(lag(day) OVER (PARTITION BY id ORDER BY day,seq),'0001-01-01') since,
 date(day,'-1 day') until_day,old_end,old_status FROM changes
)
SELECT c.*,w.since,w.until_day,coalesce(w.old_end,c.end_date) agreed_end,
 coalesce(w.old_status,c.status) agreed_status FROM billable_contracts c JOIN windows w USING(id)
UNION ALL
SELECT c.*,coalesce((SELECT max(day) FROM changes h WHERE h.id=c.id),'0001-01-01'),
 '9999-12-31',c.service_end,c.status FROM billable_contracts c;

CREATE TRIGGER meter_interval_changes AFTER UPDATE OF kwh_milli ON meter_readings
WHEN old.kwh_milli<>new.kwh_milli BEGIN
 INSERT INTO dial_adjustments(id,day,delta) VALUES(new.id,new.corrected_on,new.kwh_milli-old.kwh_milli);
 INSERT INTO dial_adjustments(id,day,delta)
 SELECT next_id,new.corrected_on,old.kwh_milli-new.kwh_milli FROM dial_intervals
 WHERE id=new.id AND next_phase<>2;
END;

CREATE TRIGGER water_interval_changes AFTER UPDATE OF litres ON water_readings
WHEN old.litres<>new.litres BEGIN
 INSERT INTO dial_adjustments(id,day,delta) VALUES(new.id,new.corrected_on,new.litres-old.litres);
 INSERT INTO dial_adjustments(id,day,delta)
 SELECT next_id,new.corrected_on,old.litres-new.litres FROM dial_intervals
 WHERE id=new.id AND next_phase<>2;
END;
