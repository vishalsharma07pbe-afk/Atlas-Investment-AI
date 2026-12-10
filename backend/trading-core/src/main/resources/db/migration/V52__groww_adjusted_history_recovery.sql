-- Preserve immutable adjusted-source observations separately from raw exchange archives.
CREATE TABLE groww_adjusted_observations (
 instrument_id BIGINT NOT NULL REFERENCES instruments(id),session_date DATE NOT NULL,
 source_id BIGINT NOT NULL REFERENCES data_sources(id),ingestion_run_id UUID NOT NULL REFERENCES ingestion_runs(id),
 source_revision VARCHAR(80) NOT NULL,open NUMERIC(18,6) NOT NULL,high NUMERIC(18,6) NOT NULL,
 low NUMERIC(18,6) NOT NULL,close NUMERIC(18,6) NOT NULL,volume BIGINT NOT NULL,
 PRIMARY KEY(instrument_id,session_date,source_id,ingestion_run_id),
 CHECK(low>0 AND high>=greatest(open,close,low) AND low<=least(open,close) AND volume>=0)
);
