CREATE TABLE portfolio_broker_execution_sync (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  enabled boolean NOT NULL DEFAULT false,
  status varchar(28) NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING','RUNNING','SUCCESS','RETRY','REAUTH_REQUIRED','ACCESS_REJECTED','REVIEW_REQUIRED')),
  next_attempt_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  publisher_retry_at timestamptz,
  claim_id uuid,
  claim_date date,
  lease_until timestamptz,
  credential_updated_at timestamptz,
  last_attempt_at timestamptz,
  last_success_at timestamptz,
  failures integer NOT NULL DEFAULT 0 CHECK (failures BETWEEN 0 AND 100),
  error_code varchar(80),
  CHECK ((status='RUNNING')=(claim_id IS NOT NULL AND claim_date IS NOT NULL AND lease_until IS NOT NULL))
);

CREATE INDEX portfolio_broker_execution_sync_due_idx
 ON portfolio_broker_execution_sync(next_attempt_at,user_id) WHERE enabled;
