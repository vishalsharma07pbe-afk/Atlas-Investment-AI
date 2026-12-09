-- Official end-of-day sources remain independently opt-in at runtime.
INSERT INTO data_sources(source_code,display_name,source_class,access_mode,enabled,provider_url,license_scope,notes)
VALUES
 ('NSE_BHAVCOPY','NSE UDiFF cash-market archive','EXCHANGE_FILE','AUTHORIZED_FETCH',true,
  'https://nsearchives.nseindia.com','SOURCE_SPECIFIC_PERMISSION_REQUIRED','Raw daily observations only; separate expiring operator declaration required.'),
 ('BSE_BHAVCOPY','BSE UDiFF cash-market archive','EXCHANGE_FILE','AUTHORIZED_FETCH',true,
  'https://www.bseindia.com','SOURCE_SPECIFIC_PERMISSION_REQUIRED','Raw daily observations only; separate expiring operator declaration required.')
ON CONFLICT(source_code) DO NOTHING;

CREATE TABLE exchange_archive_attempts (
 exchange_code VARCHAR(3) NOT NULL CHECK(exchange_code IN ('NSE','BSE')),
 session_date DATE NOT NULL,
 claim_token UUID NOT NULL,
 status VARCHAR(12) NOT NULL CHECK(status IN ('RUNNING','SUCCESS','FAILED')),
 attempted_at TIMESTAMPTZ NOT NULL,
 next_attempt_at TIMESTAMPTZ NOT NULL,
 venue_blocked BOOLEAN NOT NULL DEFAULT false,
 error_code VARCHAR(60),
 artifact_sha256 CHAR(64),
 rows_seen INTEGER NOT NULL DEFAULT 0,
 rows_matched INTEGER NOT NULL DEFAULT 0,
 rows_written INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(exchange_code,session_date),
 CHECK(artifact_sha256 IS NULL OR artifact_sha256 ~ '^[0-9a-f]{64}$'),
 CHECK(rows_written>=0 AND rows_matched>=rows_written AND rows_seen>=rows_matched)
);
CREATE INDEX exchange_archive_attempts_due ON exchange_archive_attempts(exchange_code,next_attempt_at);
