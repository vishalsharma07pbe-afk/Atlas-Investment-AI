-- One owner-scoped encrypted finance record; retain revision on erase to prevent ABA.
CREATE TABLE owner_financial_snapshots (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  revision bigint NOT NULL CHECK (revision BETWEEN 1 AND 9007199254740991),
  envelope text CHECK (envelope IS NULL OR octet_length(envelope) BETWEEN 1 AND 8000000),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
