# Project 02 — FinSight native research extension

Reference: https://github.com/ajay-yv/Fin-Sight-Autonomous-Indian-Stock-Intelligence-System at observed tree 03d0aa868e2d90427d6261aecab1d66fb40ad88f. README advertises MIT but LICENSE is not present in this tree (linked file returned 404). No source code, database, credentials, runtime or dependencies copied. Native design only.

## Scope and implementation

- Corporate filings/governance: preserve current authorized annual/interim XML/XBRL ingestion, exact pledge, audit and reconciliation prompts. Company evidence digest exposes current positive review findings; it is not a clearance assessment.
- Institutional: preserve authorized provider FII/DII paired sessions and exact local reported deal sides. Extend contiguous reconciled ownership histories to four-quarter change and acceleration anomaly diagnostics; withhold z when prior history insufficient. Do not infer transactions or institutional intent.
- Predictive: existing single-source adjusted history, calendar and action gates precede native price/volume features, descriptive volatility, historical outliers and regime-conditional nearest-neighbor five-session challenger. Training uses only completed labels; nonoverlapping evaluation against historical class frequency; suppress small, class-poor or non-improving samples. No calibrated probabilities or qualified signals.
- News: bounded exact normalized headline clustering, source article IDs preserved; no implied corroboration or sentiment.
- AI: surface actual existing committee reviewers without adding external payload or providers; retain existing critic, evidence claims and budgeting.
- UI: native company report, ownership card and price experiment panels. Existing selection/qualification unchanged.

## Remaining work and acceptance

Not complete: actual official announcement discovery/parsing for auditor resignation, going concern, RPT and insider trades; independently verified bulk/block acquisition; publication-time aligned ownership/price correlation; cross-stock EDA and independently dated expiry schedules; source-verified event/sentiment and material-thesis invalidation; broader autonomous progress/alert integration; calibrated predictive validation. Existing modules may cover portions; these require function-by-function integration audit, not claims based on README. No proxy dates, arbitrary composite weights, neutral fallback, paid provider, trade execution or source-permission changes.

CI and owner-local source acceptance not established by this commit. Synthetic unit fixtures are not live evidence.

## Additional official announcement preview and validation

NSE public table reference: https://www.nseindia.in/companies-listing/corporate-filings-announcements. Recognized CSV schema uses its published columns and an optional explicit ISIN. The actual export bytes/endpoint and entitlement were not verified. Existing scoped publisher scheduler can acquire an explicitly authorized direct CSV under COMPANY_ANNOUNCEMENT; no endpoint or permission invented. Symbol-only rows counted but never attributed. Exact ISIN rows retain source digest, subject, publication time and bounded topic leads; UI and deduplicated notification adapter expose review prompts, not verified events. No BSE format inferred. The classifier now evaluates only the current historical regime's nonoverlapping holdouts, and volume anomalies are displayed. No evidence or ranking gates relaxed.

## Multi-stock and expiry context

Bounded two-to-five public registry ID comparison, exact adjusted history, matching stored sessions and recorded actions, same interval, no duplicate company correlation. UI uses existing registry search and local backend; missing series/pairs remain unavailable. NSE final F&O UDiFF archive observation lane uses existing explicit source grants under EXPIRY_CONTEXT, with bounded ZIP extraction, filename/date, source and NIFTY index futures actual expiry field checks. Source: https://www.nseindia.in/all-reports-derivatives. No hardcoded Thursday or current Tuesday rule applied historically. Only confirmed file observations can enter a descriptive cash-equity pre/around-expiry study; no derivative trade, stock contract membership claim or calibrated pattern. Actual F&O archive bytes and access not yet verified; source contract may reject unsupported formats. The Upstox expired-instrument endpoint is Plus-only and is not activated. No new dependency or payment.

## Additional scoped official disclosure engineering

NSE Regulation 7 published iXBRL HTML table adapters (explicit ISIN, dates, equity-only row scope, holdings arithmetic, market transaction vs compensation/pledge distinctions). BSE attachment cover parser under bounded PDF extraction, requires explicit unique ISIN and unambiguous recent dated subject, never invents broadcast timestamp. NSE bulk/block public-format candidate requires explicit ISIN and exact report fields; no symbol-only attribution and no personal names forwarded. Source examples: https://nsearchives.nseindia.com/corporate/ixbrl/IT_2132_20260925_141557147_WEB.html and https://nsearchives.nseindia.com/corporate/ixbrl/IT_180_20260731_180428414_WEB.html; NSE report field references https://nsearchives.nseindia.com/content/circulars/cmtr4808.htm and https://nsearchives.nseindia.com/content/circulars/cmtr6846.htm. Actual raw export and authorized runtime acceptance remain open. Predictive holdout reliability bins are diagnostics, not independent calibration. New public observations stay separate from existing qualification and external AI payloads. No completed source evidence inferred from tests.

Dated cash identity recovery: V53 retains immutable NSE archive row symbol and ISIN on authorized replay; token-protected internal read checks current archive rights, successful original hash and unique same-session symbol. Symbol-only announcements/deal reports may now bind via that independently retained dated evidence; missing or revoked identity suppresses rows. No current registry backdating. Existing historical rows remain null until valid replay.

## Prospective ownership and material-event review

New provider captures retain only the latest reconciled quarter at its actual first-observed timestamp; revisions are separate, conflicting vintages excluded, no backdating. Descriptive correlation after 20-session nonoverlapping matured windows requires at least eight captures. Source-gated NSE broadcasts support a subsequent five-session price observation using the next completed close after broadcast date; no causal attribution. Material official topics, revised PIT and reported market disposal generate review prompts and route through existing decision-quality and thesis lifecycle; not automatic factual impairment. Exact document-linked news is identified without invented sentiment. No independent predictive calibration or retroactive first-observation data supplied by synthetic tests.

## Frozen prospective calibration path

The existing WATCH_OUTCOMES worker also freezes a bounded public five-session challenger (400 strict adjusted, calendar-matched, action-reconciled sessions), before future labels exist. At maturity it revalidates the exact training digest and recorded action scope; revised history is withheld; forecasts and matured outcomes are immutable. Fixed nonoverlapping issuer/venue samples compare against the frozen regime class-frequency baseline. UI exposes mature/pending counts and per-regime Brier diagnostics; fixed feature ablations on identical historical holdouts are not used for feature selection. Review-candidate threshold is a minimum 60 outcomes, 10 per class and lower Brier than baseline, not a qualification. Independent prospective results and independent human calibration sign-off remain external acceptance. No new API provider or automated trade.
