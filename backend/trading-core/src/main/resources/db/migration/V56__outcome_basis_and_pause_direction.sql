-- Batch 5: outcomes name their return basis, and pausing additions is not reducing a holding. Additive; no rows are rewritten.
ALTER TABLE held_stock_decision_outcomes DROP CONSTRAINT IF EXISTS held_stock_decision_outcomes_direction_check;
ALTER TABLE held_stock_decision_outcomes ADD CONSTRAINT held_stock_decision_outcomes_direction_check
  CHECK (direction IN ('ADD','REDUCE','PAUSE_ADD','NEUTRAL'));
ALTER TABLE held_stock_decision_outcomes ADD COLUMN IF NOT EXISTS return_basis varchar(12) NOT NULL DEFAULT 'PRICE_ONLY'
  CHECK (return_basis='PRICE_ONLY');

-- Correction of derived rows only (decision revisions are untouched): an unhashed evidence record whose lookup date merely advanced
-- was recorded as a material change. Such events that nobody has been told about are expired.
UPDATE held_stock_change_events SET state='EXPIRED'
WHERE state='OPEN' AND notified_at IS NULL AND kind IN ('CORPORATE_ACTION','FINANCIAL_STATEMENTS','COMPANY_ANNOUNCEMENT','GOVERNANCE','VALUATION','SECTOR_CONTEXT')
  AND jsonb_array_length(summary->'evidence_references')=1
  AND (summary->'evidence_references'->0->>'source_sha256') IS NULL
  AND (summary->'evidence_references'->0->>'previous_source_sha256') IS NULL;
