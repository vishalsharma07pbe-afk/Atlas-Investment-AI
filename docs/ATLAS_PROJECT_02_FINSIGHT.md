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
