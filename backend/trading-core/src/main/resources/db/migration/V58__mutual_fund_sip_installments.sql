-- Ledger of SIP installments applied to saved mutual fund holdings. ATLAS does
-- not debit any account; an installment is a recorded purchase at the official
-- AMFI NAV of the due date (or the first NAV published after it). The unique
-- key keeps a due date from being applied twice, even if a plan is recreated.
CREATE TABLE mutual_fund_sip_installments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  plan_id UUID REFERENCES mutual_fund_sip_plans(id) ON DELETE SET NULL,
  scheme_code BIGINT NOT NULL,
  due_date DATE NOT NULL,
  nav_date DATE,
  nav NUMERIC(20,6),
  amount NUMERIC(20,2) NOT NULL CHECK(amount > 0),
  units NUMERIC(20,6),
  prev_quantity NUMERIC(20,6),
  prev_average_cost NUMERIC(20,6),
  status VARCHAR(24) NOT NULL CHECK(status IN ('APPLIED','SKIPPED_ALREADY_RECORDED','REVERSED')),
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE(user_id,scheme_code,due_date)
);
CREATE INDEX idx_mf_sip_installments_user ON mutual_fund_sip_installments(user_id,due_date DESC);

-- Price refreshes also touch updated_at, so units edits need their own marker.
-- Existing holdings are stamped at migration time: installments due before it are
-- assumed to be inside the units the owner already recorded.
ALTER TABLE personal_holdings ADD COLUMN units_changed_at TIMESTAMPTZ NOT NULL DEFAULT now();
