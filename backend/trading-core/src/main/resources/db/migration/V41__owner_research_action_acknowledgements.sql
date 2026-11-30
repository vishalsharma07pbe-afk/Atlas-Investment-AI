CREATE TABLE portfolio_research_action_acknowledgements (
  plan_id bigint NOT NULL REFERENCES portfolio_capital_plans(id) ON DELETE CASCADE,
  identity varchar(24) NOT NULL CHECK (identity ~ '^(S:INE[A-Z0-9]{9}|F:[1-9][0-9]{5,8})$'),
  acknowledged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  journal_transaction_id uuid UNIQUE REFERENCES portfolio_transactions(id) ON DELETE SET NULL,
  journal_linked_at timestamptz,
  PRIMARY KEY (plan_id, identity)
);
