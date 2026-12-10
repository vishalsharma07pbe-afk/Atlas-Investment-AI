-- Preserve the exact published cash-market identity, not today's registry symbol.
ALTER TABLE exchange_archive_observations ADD COLUMN observed_symbol VARCHAR(50);
ALTER TABLE exchange_archive_observations ADD COLUMN observed_isin VARCHAR(12);
ALTER TABLE exchange_archive_observations ADD CONSTRAINT exchange_archive_observed_identity_check
 CHECK ((observed_symbol IS NULL AND observed_isin IS NULL) OR
        (observed_symbol IS NOT NULL AND observed_isin IS NOT NULL
         AND observed_symbol ~ '^[A-Za-z0-9._&-]{1,50}$'
         AND observed_isin ~ '^INE[A-Z0-9]{8}[0-9]$'));
CREATE INDEX exchange_archive_observed_identity_idx
 ON exchange_archive_observations(source_id,observed_isin,session_date)
 WHERE observed_isin IS NOT NULL;
CREATE INDEX exchange_archive_observed_symbol_idx
 ON exchange_archive_observations(source_id,observed_symbol,session_date)
 WHERE observed_symbol IS NOT NULL;
UPDATE exchange_archive_attempts SET registry_fingerprint=NULL
 WHERE exchange_code='NSE' AND status='SUCCESS'
 AND session_date >= (now() AT TIME ZONE 'Asia/Kolkata')::date-120;
