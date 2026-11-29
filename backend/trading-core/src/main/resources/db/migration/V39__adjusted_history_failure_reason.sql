-- Allowlisted, non-sensitive failure class for the latest adjusted history claim.
ALTER TABLE discovery_history_attempts ADD COLUMN adjusted_failure_code VARCHAR(64);
