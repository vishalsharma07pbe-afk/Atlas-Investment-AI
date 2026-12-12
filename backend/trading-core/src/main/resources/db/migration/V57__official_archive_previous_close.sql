-- Keep the exchange-published comparison basis beside its raw closing mark.
-- Earlier receipts may lack this field and continue to expose an unknown change.
ALTER TABLE exchange_archive_observations
    ADD COLUMN previous_close NUMERIC(20,6) CHECK (previous_close > 0);

ALTER TABLE personal_holdings
    ADD COLUMN price_source VARCHAR(24);
