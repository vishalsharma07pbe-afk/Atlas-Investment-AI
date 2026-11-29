# Research runtime stabilization

This branch addresses the local acceptance blockers observed after PR 307. It does not certify returns or activate paid AI, broker execution, or any source without the required entitlement.

## Adjusted daily history

The existing Upstox V3 daily importer labels historical candles raw. The new optional path re-fetches a complete rolling 30-month window and validates identity, dates, OHLCV, target session and claim ownership before transactional writes. It does not bulk relabel existing data. It preserves manual and independently adjusted rows, records the provider-price basis in source_revision, and uses the existing request and cooldown ledger. Price adjustments are not dividend-inclusive total returns. Enable the NSE and BSE flags separately only after confirming the provider semantics and storage/use rights for the corresponding venue. Defaults remain off.

- ATLAS_UPSTOX_PRICE_ADJUSTED_NSE_CONFIRMED
- ATLAS_UPSTOX_PRICE_ADJUSTED_BSE_CONFIRMED

## Fund evidence and official TRI

An authorized PPFAS publisher index can now be used without a manual source manifest. Existing malformed manifests are not ignored. The optional Nifty Indices historical website JSON route is separately gated by ATLAS_MF_TRI_WEBSITE_ENABLED and the existing official TRI and market-data-rights settings. It uses bounded date chunks, exact gross TRI fields, identity checks, persisted source digests and cooldown. This is a website transport, not a supported API contract; actual publisher responses and permissions must be verified locally. An authorized direct CSV manifest or operator export remains an alternative. Category proxy comparisons do not invent scheme mandates, TER or riskometer. Exact common NAV/TRI observations are still required.

## Remaining dependencies

AMFI official TER requires an exact, authenticated scheme identity crosswalk (not a fuzzy name match). Broader AMC holdings/valuation documents, independent historical universes and actual source-bound valuations remain evidence requirements. Ollama's local probe succeeded but the investment committee must produce actual reviews; ChatGPT/Gemini/Groq require individual availability and authorization. No free-tier eligibility or paid consent is presumed.

## Acceptance

Run CI on this branch before deploying. Keep existing data volumes and back up before upgrading. Start only authorized source paths, allow scheduled acquisition to progress, then run the existing local acceptance script with strict analyst, multi-strategy, qualification, advanced and recovery audits. Verify nonzero adjusted histories, company evidence, fund comparisons, actual AI inference and populated conditional research. A failed source or insufficient evidence remains an explicit blocker, not a recommendation. Do not certify independent five-to-ten-year results from current-survivor Upstox histories.

The Java timestamp compatibility change accepts nanosecond precision on older Python versions; the original local recovery failure may also have another cause and must be retested.
