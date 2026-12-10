# Standalone reference-driven refinement

This is original ATLAS implementation, not an integration of external applications. No new runtime dependency, provider, permission, credential or financial qualification is introduced.

## Implemented in this batch

- Empirical midrank, quartiles, range and ties for the existing bounded matched peer samples (including undated multiples); never a population percentile or quality grade. The original matching and evidence gates are unchanged. The UI renders accessible sample-position indicators with explicit scope. Old cached records without distribution remain supported.
- Long-history baseline return-period statistics, underwater-session duration, Calmar ratio and period profit factor. Distinguish return periods from trades. No zero fill for missing marks, no post-depletion resurrection; zero denominator yields unavailable. Versioned replay cache invalidation.

## Reference decisions

- Automated Fundamental Analysis: independently implement descriptive peer distributions, not scraping, proxy use or arbitrary grades. https://github.com/faizancodes/Automated-Fundamental-Analysis
- QuantStats: independently implement relevant metrics; no library dependency or downloaded data. https://github.com/ranaroussi/quantstats
- TradingAgents: audit existing routing, evidence and AI budgeting before extending; no third-party authentication or runtime. https://github.com/TauricResearch/TradingAgents
- FinSight and Quant Stock Analyzer: examine structured filings and source adapters only where actual entitlements and source identity are verified; no fabricated data or neutral fallback masquerading as evidence. https://github.com/ajay-yv/Fin-Sight-Autonomous-Indian-Stock-Intelligence-System and https://github.com/onkarsabale15/quant-stock-analyzer
- AI Hedge Fund: compare existing replay/portfolio state and policy lifecycle before adding missing capabilities; research only. https://github.com/virattt/ai-hedge-fund
- Portfolio Performance: independently evaluate local CAS import, cash/lot reconciliation and expected-session diagnostics; no copied EPL code. https://github.com/portfolio-performance/portfolio

Remaining reference candidates are not implemented or accepted by this batch. Actual financial evidence, rights, independent reviews and local acceptance remain separate from software tests.

## Consolidated changes on PR 362

- Ownership velocity and acceleration across three adjacent reconciled quarters, with review-only interpretation and missing evidence left unavailable.
- Source recovery UI displays actual raw/adjusted failure reasons and outstanding adjusted-history work, rather than equating raw coverage with adjusted coverage.
- Company research is isolated from optional news and macro requests. Superseded responses cannot overwrite a newer company selection.
- Native bounded XML/XBRL filing receipt inventory: exact ISIN context, periods, unit identifiers, numerical concepts and ambiguity checks. Reject DTD/entity declarations. Receipt-only: no normalized cash, share or earnings assertions without reconciliation.
- Owner-reviewed local CAS text import: exact AMFI identity, chronological zero-opening purchase/redemption unit reconciliation, decimal arithmetic, atomic authenticated journal write, repeat-import idempotence and conflicting existing history rejection. Raw statement text, folio/account numbers and private records never go to public providers. No statutory tax-lot claim or synthetic holdings.
- Native historical five-session block resampling of observed baseline paths; fixed 60-session horizon and 512 reproducible samples. No predicted return or calibrated loss probability. Existing historical performance metrics and actual committee review coverage are visible in the analyst workspace.

## Preserve existing ATLAS capabilities

- Entitlement-aware quote routing, source cooldowns, scheduled raw and adjusted history repair, stored-calendar interior-gap/depth checks and missing/unexpected session audits.
- Objective-specific authorized publisher recovery, exact filing evidence, independently reviewed FCFF/FCFE and financial-sector valuation, scenario sensitivity and reverse valuation.
- Four-provider role-specific committee, bounded evidence packets, consent, budgets, partial retries, disagreement/adversarial review and immutable evidence references.
- Existing strategy catalog, chronological folds, shared-capital and channel replay, prospective and as-issued policy outcomes.
- Existing FIFO journal, cash-adjusted portfolio return, XIRR, risk/benchmark metrics, exact fund identities, NAV, fees, mandates and benchmark matching.

## Outstanding implementation versus external acceptance

Engineering remaining: actual publisher-taxonomy normalization (units, scope, audit status, period and share/cash bridges) and additional permitted source adapters based on real format evidence; expanded CAS PDF extraction, fees, switches, distributions, multiple folios and statutory lot reconciliation; calibrated independent predictive model validation and complete feature-by-feature acceptance against the reference register. None is assigned to the owner as an engineering task.

External acceptance: actual source-specific permissions and receipts, complete adjusted histories and corporate actions, exact issuer valuation inputs and independent review, exact TER and mandate-matched TRI (use existing three-year datasets where valid), actual four-provider responses and local runtime acceptance, and optional owner-local records for portfolio reconciliation. Do not weaken gates or ask for secrets or private records in chat.

No external runtime, paid API, broker action or external repository integration. Seven identifiable external references are linked above; ATLAS is the implementation codebase. No separate eighth external repository has been identified.

## Additional standalone quantitative implementation

- Peer samples now include reported cash/profit and liabilities/assets where matching annual periods and units exist; no universal favorable grade.
- Native Omega, Ulcer index, empirical lower-tail return and worst-tail mean, tail ratio and completed-month return observations.
- Fixed 252-session training and nonoverlapping 21-session historical predictive challenger; observed interval coverage, median forecast absolute error against zero-return baseline and loss-event Brier. This is descriptive historical validation, not a calibrated live price forecast.
- UI exposes these analytics on the existing analyst report. No new dependency.

- Structured filing inventory now resolves explicit XBRL currency/share unit QNames and exposes exact decimal conversion candidates, refusing ambiguous prefix mappings, arbitrary unit names and inline scaling. Scope, taxonomy semantics and audit status remain unresolved; no change to qualification.

## Project 01 price-model implementation

Native on-demand conditional lognormal and empirical jump-diffusion distributions (six horizons, 4096 outcomes each). Exact active equity, single-source adjusted bars, matched stored sessions and recorded-action review required. No default growth, volatility or jump parameters. Includes chronological held-out interval/error/loss diagnostics and unchanged baseline; descriptive only. Stock Explorer exposes the models without altering selection or qualification.

## Project 01 authorized source adapter

Optional Groww authenticated read-only quote and daily preview, based on the documented official API (https://groww.in/trade-api/docs/curl/backtesting and https://groww.in/trade-api/docs/curl/live-data). No website scraping or paid activation. Requires valid source-account/venue/dataset grants, token, explicit flags and exact pinned local instrument master (https://groww.in/trade-api/docs/curl/instruments). Master valid-until is operator-reviewed, max 31 days. Daily naive IST semantics require separate confirmation. Quote uses pinned exact request identity and provider timestamp, existing cooldown/failover; history remains unverified adjustment preview, not canonical imports. Official API has no documented fundamentals endpoint in reviewed material. No financial evidence inferred.

- Project 01 quantitative factor review: separate solvency, valuation, quality, technical and ownership criteria using the existing exact evidence. Missing criteria withhold domain points; undated multiples cannot score valuation; no blended score or qualification. Empirical normal-normal conditional historical growth adjustment uses matching company history and at least five same-industry peers, not default growth assumptions. Integrated in unified company report.

## Project 01 multiple and source comparison

Reviewed monthly log P/E AR(1) (discrete OU) requires 36–120 chronological observations, positive raw close and then-known consolidated diluted trailing EPS on independently reviewed matching share basis, dated source hashes, current review and existing pinned valuation-review signature. Local file valuation-multiple-history-{NSE|BSE}-{ISIN}.json; the reader accepts only schema ATLAS-REVIEWED-MULTIPLE-HISTORY-1 with isin, exchange, reviewed_on, expires_on, basis REVIEWED_POINT_IN_TIME_CONSOLIDATED_DILUTED_TTM_SAME_SHARE_BASIS and observations (price_date, raw_close, diluted_ttm_eps, earnings_published_on, price_source_sha256, earnings_source_sha256). No signed evidence is generated or implied. Six multiple-only horizons, no price target; no forced stationary fit. Historical diagnostics compare nonoverlapping windows against unchanged multiples.

Groww preview now compares dated local bars and alternate bars against the stored calendar, reports overlapping numeric discrepancies, missing dates and gap candidates, and explicitly prohibits canonical writes. Source agreement is not adjustment verification. Exact embedded ISIN and EQ series checked in generic reconciliation.

### Project 01 acceptance boundary

The Stock Explorer exposes optional alternate-history comparison and the six-horizon price and multiple experiments. Missing evidence is visible; no automatic canonical writes, score promotion or external request on rendering. The pre-existing native Upstox instrument-master sync, authorized official archive recovery, and filing/provider financial comparison are retained. Groww's documented market-data API is optional, not a documented fundamental feed; unverified historical adjustment semantics remain a canonical-ingestion blocker. Full market-wide adjusted coverage, historical point-in-time EPS receipts, independent predictive calibration and aggregate qualified scoring remain unaccepted. A provider's total-liability field cannot establish equity without taxonomy reconciliation. No default price estimates, synthetic inputs or subscription activation.

## Project 01 automatic raw recovery

New independent Spring scheduler uses the documented epoch-seconds Groww daily historical range endpoint via authenticated Python internal acquisition, bounded 180-day windows, exact local identity, same provider cooldown, independent attempt ledger, transactional immutable raw evidence and missing-only canonical insertion. Reviewed raw basis requires an expiring Ed25519 historical-review envelope `groww-raw-basis-{NSE|BSE}.json` and exact retained receipt hash; all scope grants and flags remain required. No adjusted-basis claims. Existing Upstox raw/adjusted recovery can reconcile or replace only the retained raw chart projection, never the original source observation. Disabled by default. Source docs: https://groww.in/trade-api/docs/curl/historical-data.

## Project 01 financial and identity completion paths

Retain exact reconciled audited asset, liability and equity totals in the existing issuer parser. Native/alternate publisher annual statements are compared on exact annual period and economic concepts, with source hashes, explicit ambiguous provider revenue/profit scope and conflict withholding. Complete conditional per-listing/horizon 100-point score requires full evidence, reviewed sector classification and dated reviewed P/E; bank/NBFC/insurance use signed regulatory criteria rather than industrial cash-conversion rules. Scores never qualify selections. Optional source master auto-fetch uses official fixed CSV endpoint, scoped NSE/BSE listing grants and existing reviewed SHA-256 pin; no automatic approval of changed bytes or outbound credential. No new dependencies.

## Project 01 point-in-time preparation and combined predictive research

New independently signed fixed-share-basis daily price and dated diluted TTM EPS input automatically prepares monthly matched history, validates exact session and source receipts, rejects future or same-day unknown-time earnings and avoids gaps. 760–3000 daily / 36–120 monthly observations, source receipt rehash and expiry. Joint statistical/earnings/P/E models use empirical paired innovations and a fixed equal mixture, causal nonoverlapping holdout comparisons for all six horizons and separate long-history daily validation; insufficient calibration remains explicit. Integrated log-scale distribution charts and model diagnostics. No qualified target, recommendation or automatic weighting promotion.

### Final source-bound XBRL and overlap guards

Optional signed per-document XBRL mappings (`qsa-xbrl-<receipt sha256>.json`) now normalize exact authorized annual NSE/BSE receipt concepts, INR units, audited consolidated context and balanced assets/liabilities/equity into the separate QSA reconciliation layer. Unknown taxonomies remain inventory-only; no general valuation eligibility is conferred. Retained raw archive observations are cross-checked even after adjusted projection replaces a raw canonical candle. Recovery rechecks active equity classification and suspension before commit.

PostgreSQL acceptance fixture exercises the actual authorized writer on the migrated database, verifying raw provenance, identical retries and rollback of a partial batch when a later row conflicts. The test rolls back its isolated fixture and performs no network requests.

## Project 01 adjusted alternative recovery

Disabled-by-default exclusive adjusted recovery mode (`ATLAS_GROWW_ADJUSTED_RECOVERY_ENABLED`); signed expiring `groww-adjusted-basis-{NSE|BSE}.json` with schema ATLAS-GROWW-ADJUSTED-BASIS-1 and basis PRICE_ADJUSTED_SPLIT_BONUS_DEMERGER_OHLCV_NOT_TOTAL_RETURN. Same documented endpoint, source grants, pinned master, bounded chunks, shared pacing, complete calendar audit. No assertion that Groww provides this basis today. The whole 30-month window is transactionally projected only after exact scope, lease and coverage checks; raw archive retained, prior adjusted observations retained, cross-provider numeric disagreements block replacement. Both raw and adjusted modes enabled simultaneously are inert. No total-return or strategy qualification inferred.

## Broader reviewed XBRL normalization

Generic bounded numeric concept discovery supports additional taxonomy namespaces and local concept names. Exact signed V2 per-document review (`qsa-xbrl-v2-<sha256>.json`, schema ATLAS-QSA-XBRL-STATEMENT-2) can select additional facts, explicitly identify CIN/other entity scheme and value, and declare exact consolidated explicit dimensions. Signed selectors are applied on normal authorized re-fetch, without taxonomy network requests. Annual, standalone quarter and fiscal YTD durations are separate; INR crore, shares and INR/share units validated, positive integer share counts, audited annual balance arithmetic required. Quarterly cross-publisher observations are compared separately and exposed in the company report. Unknown or unreviewed taxonomies remain discovery only. No change to valuation qualification.

Added migrated PostgreSQL acceptance of adjusted whole-window storage, unchanged revision preservation, historical observation retention and incomplete-window rejection, plus internal service-token isolation. Legacy XBRL V1 normalization refuses alias-selected V2 contexts.

Existing completed Upstox raw-discovery projections with matching ingestion-run provenance are now preserved in the immutable raw observation ledger before adjusted replacement; untraceable or conflicting raw projections remain protected. The database acceptance fixture checks the raw mark survives a different adjusted mark.
