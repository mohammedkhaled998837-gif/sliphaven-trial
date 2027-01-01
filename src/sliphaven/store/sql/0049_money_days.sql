-- Preserve the service interval independently of today's agreement status.
CREATE VIEW billable_contracts AS
SELECT *, CASE WHEN status='terminated' THEN min(end_date,bill_until)
               ELSE end_date END AS service_end
FROM contracts WHERE status IN ('active','suspended','terminated')
AND (status <> 'terminated' OR bill_until IS NOT NULL);

CREATE VIEW occupied_stays AS
 SELECT *,coalesce(checked_out_on,departure_date) AS service_end
 FROM stays WHERE status IN ('planned','checked_in','checked_out');

CREATE VIEW ownership_changes AS
 SELECT entity_id AS contract_id,substr(at,1,10) AS day,rowid AS seq,
 json_extract(detail,'$.from') AS seller,json_extract(detail,'$.to') AS buyer
 FROM audit_events WHERE action='contract.transfer';
CREATE VIEW owner_deposits AS
 SELECT d.*,coalesce((SELECT seller FROM ownership_changes t WHERE t.contract_id=d.contract_id
 AND t.day>d.moved_on ORDER BY t.seq LIMIT 1),c.owner_id) AS owner_id
 FROM deposits d JOIN contracts c ON c.id=d.contract_id;

CREATE TABLE fee_waivers (
 fee_id TEXT NOT NULL REFERENCES invoice_late_fees(id),
 waived_on TEXT, amount_cents INTEGER NOT NULL CHECK(amount_cents>0), reason TEXT
);
INSERT INTO fee_waivers SELECT id,waived_on,waived_cents,waive_reason FROM invoice_late_fees
 WHERE waived_cents>0;
CREATE TRIGGER remember_waiver AFTER UPDATE OF waived_cents ON invoice_late_fees
 WHEN new.waived_cents>old.waived_cents BEGIN
 INSERT INTO fee_waivers VALUES(new.id,new.waived_on,new.waived_cents-old.waived_cents,new.waive_reason);
END;

ALTER TABLE write_offs ADD COLUMN origin_id TEXT;
UPDATE write_offs AS w SET origin_id=(SELECT first.id FROM write_offs first
 WHERE first.invoice_id=w.invoice_id AND first.created_at=w.created_at
 AND first.written_on=w.written_on AND first.reason=w.reason ORDER BY first.rowid LIMIT 1);
ALTER TABLE refunds ADD COLUMN payment_id TEXT REFERENCES payments(id);
ALTER TABLE invoices ADD COLUMN voided_on TEXT;
ALTER TABLE invoices ADD COLUMN terms TEXT;
ALTER TABLE invoice_lines ADD COLUMN posted_on TEXT;
ALTER TABLE invoice_lines ADD COLUMN source TEXT;
ALTER TABLE credit_notes ADD COLUMN revenue_kind TEXT;
ALTER TABLE credit_notes ADD COLUMN charge_reversal INTEGER NOT NULL DEFAULT 0;
UPDATE credit_notes SET charge_reversal=1 WHERE reason LIKE 'charge reversed: %';
ALTER TABLE credit_notes ADD COLUMN quantity_milli INTEGER NOT NULL DEFAULT 0;
ALTER TABLE ledger_entries ADD COLUMN posted_on TEXT;

-- Capture the complete ladder, including blocks the initial reading never reached.
CREATE VIEW agreement_terms AS
SELECT a.subject_kind, a.id, json_object(
    'plan',p.id,'included',p.power_included_kwh_milli,'water',p.water_cents_per_m3,
    'night',CASE WHEN b.has_water THEN p.water_cents_per_night ELSE 0 END,
    'tiers',json((SELECT json_group_array(json_array(ordinal,up_to_kwh_milli,cents_per_kwh))
             FROM power_tiers WHERE plan_id=p.id)),
    'owner',a.owner_id,'berth',a.berth_id) AS terms
FROM (SELECT 'contract' AS subject_kind,id,rate_plan_id,owner_id,berth_id FROM contracts
      UNION ALL SELECT 'stay',id,rate_plan_id,owner_id,berth_id FROM stays) a
JOIN rate_plans p ON p.id=a.rate_plan_id JOIN berths b ON b.id=a.berth_id;

UPDATE invoices SET terms=(SELECT terms FROM agreement_terms a
 WHERE a.id=invoices.subject_id AND a.subject_kind=invoices.subject_kind),
 voided_on=(SELECT substr(at,1,10) FROM audit_events
 WHERE action='invoice.void' AND entity_id=invoices.id ORDER BY rowid LIMIT 1);

-- The first subsequent transfer records who held the contract when it was billed.
WITH previous AS (
 SELECT i.id, json_extract(t.detail,'$.from') owner,
 row_number() OVER (PARTITION BY i.id ORDER BY t.rowid) AS seq
 FROM invoices i JOIN audit_events e ON e.action='invoice.create' AND e.entity_id=i.id
 JOIN audit_events t ON t.action='contract.transfer' AND t.entity_id=i.subject_id
 WHERE i.subject_kind='contract' AND t.rowid>e.rowid
)
UPDATE invoices SET terms=json_set(terms,'$.owner',previous.owner)
 FROM previous WHERE previous.id=invoices.id AND previous.seq=1;
CREATE TRIGGER save_terms AFTER INSERT ON invoices BEGIN
 UPDATE invoices SET terms=(SELECT terms FROM agreement_terms a
 WHERE a.id=new.subject_id AND a.subject_kind=new.subject_kind) WHERE id=new.id;
END;

-- Legacy additions have no line id in the audit. Match by invoice and insertion order.
WITH additions AS (
 SELECT entity_id,substr(at,1,10) AS day,
        row_number() OVER (PARTITION BY entity_id ORDER BY rowid) AS seq
 FROM audit_events WHERE action='invoice.charge'
), extra AS (
 SELECT l.id,a.day FROM invoice_lines l JOIN audit_events e
 ON e.action='invoice.create' AND e.entity_id=l.invoice_id
 JOIN additions a ON a.entity_id=l.invoice_id
 AND a.seq=l.ordinal-json_extract(e.detail,'$.lines')
)
UPDATE invoice_lines SET source='charge',posted_on=(SELECT day FROM extra WHERE id=invoice_lines.id)
 WHERE id IN (SELECT id FROM extra);

UPDATE invoice_lines SET source='bill' WHERE ordinal <= (
 SELECT json_extract(detail,'$.lines') FROM audit_events
 WHERE entity_id=invoice_lines.invoice_id AND action='invoice.create');

-- Each original monthly bill belongs to its service month. Replacements post when issued.
CREATE VIEW invoice_days AS
SELECT i.*, CASE WHEN subject_kind='contract' AND NOT EXISTS (
 SELECT 1 FROM invoices old WHERE old.subject_kind=i.subject_kind AND old.subject_id=i.subject_id
 AND old.period_start=i.period_start AND old.rowid<i.rowid AND nullif(old.issued_on,'') IS NOT NULL)
 AND (issued_on<period_start OR issued_on>=period_end)
 THEN period_start ELSE issued_on END AS billed_on
FROM invoices i WHERE nullif(issued_on,'') IS NOT NULL;

-- Voiding an invoice restores any debt that was written off in the meantime.
UPDATE write_offs SET reversed_on=(SELECT voided_on FROM invoices WHERE id=invoice_id),
 reverse_reason='Invoice voided' WHERE reversed_on IS NULL AND invoice_id IN
 (SELECT id FROM invoices WHERE status='void' AND voided_on IS NOT NULL);

-- Original fees have their own day even when the audit entry was posted later.
WITH fees AS (
 SELECT invoice_id,charged_on,row_number() OVER (PARTITION BY invoice_id ORDER BY rowid) seq
 FROM invoice_late_fees
), lines AS (
 SELECT id,invoice_id,row_number() OVER (PARTITION BY invoice_id ORDER BY ordinal) seq
 FROM invoice_lines WHERE kind='late_fee' AND source='charge'
)
UPDATE invoice_lines SET posted_on=coalesce((
 SELECT charged_on FROM fees JOIN lines USING(invoice_id,seq) WHERE lines.id=invoice_lines.id
),posted_on) WHERE kind='late_fee';

UPDATE invoice_lines SET source='meter'
 WHERE source='charge' AND ((kind='power' AND description LIKE 'corrected meter reading of %')
 OR (kind='water' AND description LIKE 'corrected water reading of %'));
UPDATE credit_notes SET revenue_kind=CASE
 WHEN reason LIKE 'corrected meter reading of %' THEN 'power'
 WHEN reason LIKE 'corrected water reading of %' THEN 'water'
 WHEN reason LIKE 'late fee waived: %' THEN 'late_fee' END;


-- Freeze the only correction the old schema allowed before the reading changes again.
CREATE TABLE previous_corrections AS
SELECT id,corrected_on,rebill_cents FROM meter_readings WHERE corrected_on IS NOT NULL
UNION ALL
SELECT id,corrected_on,rebill_cents FROM water_readings WHERE corrected_on IS NOT NULL;

CREATE VIEW reading_changes AS
SELECT a.rowid AS seq,a.entity_id AS id,a.actor,a.action,
 coalesce(json_extract(detail,'$.on'),p.corrected_on,substr(a.at,1,10)) AS corrected_on,
 coalesce(json_extract(detail,'$.was_kwh_milli'),json_extract(detail,'$.was_litres')) AS was,
 coalesce(json_extract(detail,'$.now_kwh_milli'),json_extract(detail,'$.now_litres')) AS now,
 json_extract(detail,'$.reason') AS reason,
 coalesce(json_extract(detail,'$.rebill_cents'),p.rebill_cents) AS rebill_cents
FROM audit_events a LEFT JOIN previous_corrections p ON p.id=a.entity_id
WHERE a.action IN ('meter.correct','water.correct');

-- The older correction command allowed an explicit day distinct from its audit stamp.
UPDATE invoice_lines AS l SET posted_on=coalesce((
 SELECT h.corrected_on FROM reading_changes h
 JOIN invoices i ON i.id=l.invoice_id
 LEFT JOIN meter_readings m ON m.id=h.id
 LEFT JOIN water_readings w ON w.id=h.id
 WHERE coalesce(m.contract_id,m.stay_id,w.contract_id,w.stay_id)=i.subject_id
 AND instr(l.description,coalesce(m.read_on,w.read_on))>0
 AND ((m.id IS NOT NULL AND l.kind='power') OR (w.id IS NOT NULL AND l.kind='water'))
),posted_on) WHERE source='meter';
CREATE VIEW invoice_postings AS
SELECT l.invoice_id,l.id,l.kind,l.description,l.amount_cents,l.quantity_milli,
 CASE WHEN l.source='bill' THEN i.billed_on ELSE l.posted_on END AS day,l.source AS event
FROM invoice_lines l JOIN invoice_days i ON i.id=l.invoice_id;

-- Signed charges and settlements. A reversal has its own row and never hides its source.
CREATE INDEX ledger_memo ON ledger_entries(memo);
-- A general credit reverses revenue in the same proportions as its ledger group.
-- A meter credit has a specific kind even if an older release spread its ledger entry.
CREATE VIEW credit_postings AS
SELECT n.invoice_id,n.id,n.issued_on,n.reason,n.quantity_milli,
 coalesce(n.revenue_kind,CASE l.account WHEN 'berth_revenue' THEN 'berth'
     WHEN 'power_revenue' THEN 'power' WHEN 'water_revenue' THEN 'water'
     WHEN 'late_fee_revenue' THEN 'late_fee' ELSE 'adjustment' END) AS kind,
 coalesce(l.debit_cents,n.amount_cents) AS cents
FROM credit_notes n JOIN invoices i ON i.id=n.invoice_id
LEFT JOIN ledger_entries l ON n.revenue_kind IS NULL AND l.debit_cents>0
 AND l.memo='Credit note '||n.number||' against invoice '||i.number;

CREATE VIEW money_movements AS
SELECT invoice_id,id,day,event,kind,description,amount_cents,quantity_milli,
 0 AS paid,0 AS credited,0 AS written FROM invoice_postings
UNION ALL
SELECT l.invoice_id,l.id,i.voided_on,'void',l.kind,l.description,-l.amount_cents,
 -l.quantity_milli,0,0,0 FROM invoice_postings l JOIN invoices i ON i.id=l.invoice_id
 WHERE i.status='void'
UNION ALL
SELECT invoice_id,id,issued_on,'credit',kind,reason,
 0,-quantity_milli,0,cents,0 FROM credit_postings
UNION ALL
SELECT invoice_id,id,received_on,'payment',NULL,method,0,0,amount_cents,0,0 FROM payments
UNION ALL
SELECT invoice_id,id,reversed_on,'reversal',NULL,reverse_reason,0,0,-amount_cents,0,0
 FROM payments WHERE reversed_on IS NOT NULL
UNION ALL
SELECT invoice_id,id,refunded_on,'refund',NULL,reason,0,0,-amount_cents,0,0 FROM refunds
UNION ALL
SELECT invoice_id,coalesce(origin_id,id),written_on,'write_off',NULL,reason,0,0,0,0,amount_cents FROM write_offs
UNION ALL
SELECT invoice_id,id,reversed_on,'recovery',NULL,reverse_reason,0,0,0,0,-amount_cents
 FROM write_offs WHERE reversed_on IS NOT NULL
UNION ALL
SELECT i.id,d.id,d.moved_on,'deposit',NULL,d.reason,0,0,
 CASE WHEN d.kind='applied' THEN d.amount_cents ELSE -d.amount_cents END,0,0
 FROM deposits d JOIN invoices i ON i.subject_id=d.contract_id AND i.subject_kind='contract'
 WHERE (d.kind='applied' AND d.reason='applied to invoice '||i.number)
 OR (d.kind='restored' AND instr(d.reason,'application to '||i.number||' undone: ')=1);

CREATE VIEW meter_usage AS
SELECT id,berth_id,contract_id,stay_id,read_on,
 coalesce((SELECT was FROM reading_changes h WHERE h.id=m.id ORDER BY seq LIMIT 1),
          m.kwh_milli) AS kwh_milli,0 AS correction
 FROM meter_readings m
UNION ALL
SELECT m.id,m.berth_id,m.contract_id,m.stay_id,h.corrected_on,h.now-h.was,h.now-h.was
 FROM meter_readings m JOIN reading_changes h ON h.id=m.id;

CREATE VIEW water_usage AS
SELECT id,berth_id,contract_id,stay_id,read_on,
 coalesce((SELECT was FROM reading_changes h WHERE h.id=m.id ORDER BY seq LIMIT 1),
          m.litres) AS litres,0 AS correction
 FROM water_readings m
UNION ALL
SELECT m.id,m.berth_id,m.contract_id,m.stay_id,h.corrected_on,h.now-h.was,h.now-h.was
 FROM water_readings m JOIN reading_changes h ON h.id=m.id;

-- Original postings were immutable groups with a shared memo but no business date.
-- Match repeated memos by insertion order, not by their (possibly backdated) day.
CREATE TEMP TABLE posting_days AS
WITH events(memo,day,seq) AS (
 SELECT 'Invoice '||number||' issued',billed_on,0 FROM invoice_days
 UNION ALL SELECT 'Invoice '||number||' voided',voided_on,0 FROM invoices WHERE status='void'
 UNION ALL SELECT 'Payment for invoice '||i.number,p.received_on,p.rowid
 FROM payments p JOIN invoices i ON i.id=p.invoice_id
 UNION ALL SELECT 'Payment reversed on invoice '||i.number||': '||p.reverse_reason,
 p.reversed_on,p.rowid FROM payments p JOIN invoices i ON i.id=p.invoice_id
 WHERE p.reversed_on IS NOT NULL
 UNION ALL SELECT 'Refund on invoice '||i.number||': '||r.reason,r.refunded_on,r.rowid
 FROM refunds r JOIN invoices i ON i.id=r.invoice_id
 UNION ALL SELECT 'Credit note '||n.number||' against invoice '||i.number,n.issued_on,n.rowid
 FROM credit_notes n JOIN invoices i ON i.id=n.invoice_id
 UNION ALL SELECT 'Invoice '||i.number||' written off: '||w.reason,w.written_on,w.rowid
 FROM write_offs w JOIN invoices i ON i.id=w.invoice_id
 UNION ALL SELECT 'write-off reversed on invoice '||i.number||': '||w.reverse_reason,
 w.reversed_on,w.rowid FROM write_offs w JOIN invoices i ON i.id=w.invoice_id
 WHERE w.reversed_on IS NOT NULL
 UNION ALL SELECT 'Late fee on invoice '||i.number,f.charged_on,f.rowid
 FROM invoice_late_fees f JOIN invoices i ON i.id=f.invoice_id
 UNION ALL SELECT l.kind||' charge on invoice '||i.number||': '||l.description,l.posted_on,l.ordinal
 FROM invoice_lines l JOIN invoices i ON i.id=l.invoice_id
 WHERE l.source IN ('charge','meter') AND l.kind<>'late_fee'
 UNION ALL SELECT CASE
 WHEN reason LIKE 'transferred to %' THEN 'Deposit moved from '||contract_id||' to '||substr(reason,16)
 WHEN kind IN ('received','refunded') THEN 'deposit '||kind||' on '||contract_id
 WHEN kind='forfeited' THEN 'deposit forfeited on '||contract_id||': '||reason
 WHEN kind='applied' THEN 'deposit '||reason
 WHEN reason LIKE 'application to % undone: %' THEN
 'deposit application undone on invoice '||replace(substr(reason,16),' undone:',':')
 WHEN kind='restored' THEN 'deposit forfeit restored on '||contract_id||': '||reason
 END,moved_on,rowid FROM deposits
), groups AS (
 SELECT group_id,memo,row_number() OVER (PARTITION BY memo ORDER BY min(rowid)) AS n
 FROM ledger_entries GROUP BY group_id,memo
), numbered AS (
 SELECT memo,day,row_number() OVER (PARTITION BY memo ORDER BY seq) AS n FROM events
)
SELECT group_id,day FROM groups JOIN numbered USING(memo,n);

CREATE INDEX posting_group ON posting_days(group_id);
UPDATE ledger_entries SET posted_on=(SELECT day FROM posting_days p
 WHERE p.group_id=ledger_entries.group_id);
DROP TABLE posting_days;

-- Keep the audit intact. A missing historic date is never assigned to the upgrade day.
CREATE VIEW undated_money AS
 SELECT invoice_id AS reference,coalesce(event,'invoice line') AS event
 FROM money_movements WHERE day IS NULL
 UNION ALL SELECT DISTINCT group_id,'ledger group' FROM ledger_entries WHERE posted_on IS NULL;
