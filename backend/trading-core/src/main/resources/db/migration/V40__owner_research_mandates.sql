CREATE TABLE portfolio_research_mandates (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
  active boolean NOT NULL,
  mandate jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  last_planned_at timestamptz
);
CREATE TABLE portfolio_capital_plans (
  id bigserial PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES portfolio_research_mandates(user_id) ON DELETE CASCADE,
  mandate_revision bigint NOT NULL,
  holdings_revision text NOT NULL,
  input_hash text NOT NULL,
  generated_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  inputs jsonb NOT NULL,
  plan jsonb NOT NULL,
  UNIQUE (user_id, mandate_revision, input_hash)
);
CREATE INDEX portfolio_capital_plans_owner_latest ON portfolio_capital_plans(user_id, mandate_revision, generated_at DESC, id DESC);
