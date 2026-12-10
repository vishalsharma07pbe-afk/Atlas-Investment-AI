-- Observed provider roster, not a certified point-in-time index or exchange master.
-- No delisting, suspension or effective listing dates are inferred from absence.
CREATE TABLE market_listing_master_receipts (
  id UUID PRIMARY KEY,
  exchange VARCHAR(3) NOT NULL CHECK(exchange IN ('NSE','BSE')),
  observed_on DATE NOT NULL,
  observed_at TIMESTAMPTZ NOT NULL,
  source_sha256 CHAR(64) NOT NULL CHECK(source_sha256 ~ '^[a-f0-9]{64}$'),
  observed_count INTEGER NOT NULL CHECK(observed_count BETWEEN 1 AND 20000),
  mapped_count INTEGER NOT NULL CHECK(mapped_count BETWEEN 0 AND observed_count),
  UNIQUE(exchange,observed_on,source_sha256)
);
CREATE INDEX idx_listing_receipt_venue_time ON market_listing_master_receipts(exchange,observed_at DESC);
CREATE TABLE market_listing_master_observations (
  capture_id UUID NOT NULL REFERENCES market_listing_master_receipts(id) ON DELETE CASCADE,
  instrument_key VARCHAR(80) NOT NULL,
  isin VARCHAR(12) NOT NULL CHECK(isin ~ '^IN[A-Z0-9]{9}[0-9]$'),
  symbol VARCHAR(50) NOT NULL,
  provider_type VARCHAR(16) NOT NULL CHECK(provider_type IN ('EQ','EQUITY','A','B')),
  security_type VARCHAR(16) NOT NULL CHECK(security_type IN ('NORMAL','SME','RELIST','PCA','IPO','UNKNOWN')),
  registry_mapped BOOLEAN NOT NULL,
  PRIMARY KEY(capture_id,instrument_key)
);
CREATE INDEX idx_listing_observation_isin ON market_listing_master_observations(isin,capture_id);
