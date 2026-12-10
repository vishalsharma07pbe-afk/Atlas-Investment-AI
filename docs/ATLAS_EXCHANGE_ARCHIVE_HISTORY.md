# Source-independent raw daily history: official exchange archives

This is an additional evidence acquisition lane in the existing PostgreSQL market store, not an alternative application. Upstox's 401/403/429 cooldown remains authoritative for Upstox only. An independently permitted exchange archive can fill missing **raw, closed-session** NSE/BSE daily candles even when Upstox is unavailable. It never provides live quotes, intraday bars, corporate action adjustment, or valuation-grade evidence by itself.

## Permission and activation

Default off for both exchanges. Review the exchange's usage terms and obtain the right to automated retrieval, personal research, local retention and display before declaring authorization. A publicly accessible file, prior Upstox permission or local declaration is not independently verified authorization. Set the relevant `ATLAS_NSE_ARCHIVE_AUTHORIZED` or `ATLAS_BSE_ARCHIVE_AUTHORIZED` to true **only if those rights exist**, plus the actual permission expiry in `ATLAS_NSE_ARCHIVE_AUTHORIZED_UNTIL` or `ATLAS_BSE_ARCHIVE_AUTHORIZED_UNTIL` (ISO 8601 offset-aware timestamp). Leave blank otherwise. This is a separate expiring operator declaration, not a grant of rights.

Official report pages: https://www.nseindia.com/all-reports/ and https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx. NSE usage policy: https://www.nseindia.com/static/market-data/nse-data-policy.

The source URLs are fixed to official hosts and deterministic dated UDiFF filenames. There are no redirects, tokens, browser impersonation or alternative mirrors. The worker uses existing verified regular sessions in a rolling 15-month window, at most one request per venue per 15 minutes; source failures have separate durable retry/cooldown. It requires pre-existing exact exchange/ISIN registry identities; NSE also checks symbol. BSE is conservatively limited to A/B stock groups. It does not create missing instruments, discover unverified sessions or manufacture zero-volume bars.

## Acceptance

After applying migration V48, observe the existing local history-recovery endpoint plus `/api/v1/data-health/exchange-archive` and aggregate archive receipts:

```sql
SELECT exchange_code,status,count(*) AS sessions,sum(rows_written) AS inserted,
       max(session_date) AS latest_session
FROM exchange_archive_attempts GROUP BY exchange_code,status;
SELECT exchange_code,error_code,count(*) FROM exchange_archive_attempts
WHERE status='FAILED' GROUP BY exchange_code,error_code;
```

An archive SUCCESS means that an authorized, validated file was processed and at least one exact registry identity matched; it is **not** proof every symbol has a candle, all market data is current, or adjusted history is qualified. Archive inserts never overwrite existing dates or adjusted series. Retained raw observations are recorded separately from chart projections. If Upstox returns later, a matching raw overlap is skipped, a conflicting raw overlap is rejected, and an explicitly authorized adjusted window may replace only archive projections for dates present in its validated window while preserving the independent raw evidence. Manual/other-provider observations remain protected. Previously completed archive days inside the same rolling recovery window are automatically eligible for paced replay when the stable venue identity/eligibility fingerprint changes. V50 treats legacy receipts without a fingerprint as requiring replay. Re-download under existing permission and rate limits; a changed artifact hash or contradictory retained raw observation blocks replay rather than replacing the old source evidence. Newly matched instruments may fill missing sessions; original receipt linkage is preserved. Aggregate attempt counts describe the latest successful pass, while ingestion runs retain individual pass counts. Pending replay is separate from confirmed historical coverage. Live archive accessibility, real publisher payload schema, data rights, adjusted history, issuer filings, benchmark TRI, and other source-independent workflows require separate acceptance. No change to existing investment qualification.

Focused tests exercise archive parsing, exact venue/date/ISIN, duplicates, OHLC, zero volume, permission expiry, and default-off behavior. Hosted database/CI and local real-source verification are required before treating this as operational.
