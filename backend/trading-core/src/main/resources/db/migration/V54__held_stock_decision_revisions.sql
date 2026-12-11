-- Prospective owner-local decision history. Revalidating an unchanged plan
-- advances checked_at without changing its original inputs or published plan.
CREATE TABLE held_stock_decision_revisions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES atlas_users(id) ON DELETE CASCADE,
  methodology text NOT NULL,
  owner_inputs text NOT NULL,
  evidence_fingerprint text NOT NULL,
  generated_at timestamptz NOT NULL,
  checked_at timestamptz NOT NULL,
  plan jsonb NOT NULL,
  CHECK (checked_at >= generated_at)
);
CREATE INDEX held_stock_decision_owner_latest
  ON held_stock_decision_revisions(user_id, id DESC);
