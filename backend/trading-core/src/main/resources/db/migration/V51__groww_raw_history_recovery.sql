-- Optional, independently reviewed raw provider recovery.
INSERT INTO data_sources(source_code,display_name,source_class,access_mode,enabled,provider_url,license_scope,notes)
VALUES ('GROWW','Groww authorized raw history','BROKER_API','USER_OAUTH',true,'https://api.groww.in','SOURCE_SPECIFIC_PERMISSION_REQUIRED','Explicit scoped grants and signed raw-basis review required; disabled by default.')
ON CONFLICT(source_code) DO NOTHING;
CREATE TABLE groww_history_attempts (
 instrument_id BIGINT PRIMARY KEY REFERENCES instruments(id),
 claim_token UUID NOT NULL,status VARCHAR(12) NOT NULL CHECK(status IN ('RUNNING','SUCCESS','FAILED')),
 attempted_at TIMESTAMPTZ NOT NULL,next_attempt_at TIMESTAMPTZ NOT NULL,
 rows_written INTEGER NOT NULL DEFAULT 0 CHECK(rows_written>=0),error_code VARCHAR(60)
);
CREATE INDEX groww_history_attempts_due ON groww_history_attempts(next_attempt_at);
