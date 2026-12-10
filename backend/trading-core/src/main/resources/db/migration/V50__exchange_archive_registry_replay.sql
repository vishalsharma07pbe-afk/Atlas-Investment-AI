-- A previously processed date is eligible for paced replay after the exact registry changes.
-- Null legacy fingerprints intentionally trigger one reconciliation; evidence and hashes remain intact.
ALTER TABLE exchange_archive_attempts ADD COLUMN registry_fingerprint VARCHAR(32)
 CHECK (registry_fingerprint IS NULL OR registry_fingerprint ~ '^[0-9a-f]{32}$');
