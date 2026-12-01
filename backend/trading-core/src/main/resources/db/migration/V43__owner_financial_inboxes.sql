CREATE TABLE owner_financial_inboxes (
  user_id uuid PRIMARY KEY REFERENCES atlas_users(id) ON DELETE CASCADE,
  revision bigint NOT NULL CHECK (revision BETWEEN 1 AND 9007199254740991),
  public_spki text CHECK (public_spki IS NULL OR octet_length(public_spki)<=1024),
  recipient_hash varchar(64) CHECK (recipient_hash IS NULL OR recipient_hash ~ '^[0-9a-f]{64}$'),
  envelope text CHECK (envelope IS NULL OR octet_length(envelope) BETWEEN 1 AND 8000000),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((public_spki IS NULL)=(recipient_hash IS NULL)),
  CHECK (recipient_hash IS NOT NULL OR envelope IS NULL)
);
