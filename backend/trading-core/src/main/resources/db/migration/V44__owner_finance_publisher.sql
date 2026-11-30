-- Only a hash of a short-lived, inbox-only publishing credential is retained.
CREATE TABLE owner_finance_publishers (
 user_id uuid PRIMARY KEY REFERENCES owner_financial_inboxes(user_id) ON DELETE CASCADE,
 token_hash varchar(64) NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
 recipient_hash varchar(64) NOT NULL CHECK (recipient_hash ~ '^[0-9a-f]{64}$'),
 expires_at timestamptz NOT NULL
);
