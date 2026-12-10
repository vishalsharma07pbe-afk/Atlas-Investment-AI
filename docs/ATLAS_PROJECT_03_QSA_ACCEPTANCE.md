# Project 3 — Quant Stock Analyzer engineering and evidence acceptance

## Scope

Project 3 uses the existing ATLAS Indian cash-equity research engine, not a second stock product. Raw and adjusted data are distinct; exchange, ISIN and session bindings remain exact. This checklist does not promote conditional models to investment recommendations or waive source entitlements, independent reviews, or owner-local verification.

| Workstream | Implementation / acceptance anchor | Required actual evidence |
|---|---|---|
| Source-independent raw and adjusted history | Existing Upstox, exchange-archive and optional Groww recovery; replay_evidence; source_acceptance | Authorized current candles, adjustment semantics and corporate-action reconciliation, both venues separately |
| Financial statements | qsa_xbrl_annual, qsa_xbrl_statement, qsa_financial_reconciliation | Exact dated audited and quarterly filings; signed mappings for arbitrary taxonomies; resolve source differences |
| Five-domain conditional factor score | quant_stock_review, qsa_financial_reconciliation, company_reports | All 100-point domain criteria observed for exact listing/horizon; reviewed sector thresholds; no missing-value imputation |
| Forecasting and risk | stock_price_experiment, forward_earnings, official_earnings_validation, valuation_multiple_experiment | Current observations and causal holdout windows; independently reviewed calibration remains separate |
| Valuation | integrated_valuation, independent_valuation, source_review_packet | Dated fully diluted capital, cash/debt reconciliation, reviewed assumptions and source-bound FCFF/FCFE |
| Decision and UI integration | investment_analyst, decision_quality, analyst_committee, existing company-report UI | Conflicting or unavailable evidence cannot produce a positive decision; preserve conditional status |
| Validation | Reviewed long-history corpus, policy_replay, capability_evidence, local source acceptance | Authorized point-in-time corpus and actual historical/prospective outcomes |

## Single local acceptance

After CI and merge, deploy the exact merged revision locally. With the existing local account and authorized source configuration, run:

```sh
python3 scripts/local_research_acceptance.py --source-acceptance
```

The existing redacted report at `data/filing-reports/source-acceptance-redacted.json` now includes `project3_acceptance`. It projects eight stock-only sample checks from the canonical capability audit; unrelated mutual fund, broker and owner-portfolio evidence is not a QSA gate. Inspect this section, native acquisition observations, and other stock diagnostics together. The existing read-only source audit neither downloads missing data nor certifies adjusted history, adequate population coverage, investment qualification, model effectiveness or production readiness. The same source command can prepare unsigned local reviewer packets when suitable public evidence exists. A sample can be absent because access, evidence or calibration is missing; review the actual reason before assigning an engineering defect. Do not regenerate, simulate or self-sign real evidence.

## Engineering gate

Regression tests cover duplicate representation conflicts, audit-opinion contradictions, quarterly conflict withholding, exact per-venue/horizon factor evidence, conservative decision projection and stock-only acceptance. Require hosted application, security and native CI for the final PR head; exact-release deployment and owner-local acceptance remain distinct. No real source or deployment is verified by this document.

## Restart recovery

Local NSE/BSE scans now hold a POSIX exclusive lock alongside the persistent research database throughout claim, scan and finish. A new cooperating worker that acquires the lock can reclaim an interrupted local scan immediately rather than wait for its 30-minute SQLite lease. Other job groups, source cooldowns, failure backoff, action reconciliation and stored research snapshots remain unchanged. Deploy by replacing the existing single intelligence service, not by running old and new workers against the same volume concurrently. The redacted `project3_diagnostics` section separates current scan depth, action exclusions, strict calendar-matched adjusted features, replay hints and actual holdouts from the eight evidence gates. A populated funnel does not qualify an investment.

## Calendar-window and descriptive holdout recovery

Strict full-year FIP continues to require exactly 253 verified regular sessions. A shorter fixed horizon can use a contiguous, fully matched regular-session suffix that stops before the first unknown or special day; it cannot skip interior observations. All existing adjusted-price fingerprints, structure and action protections remain in place. The redacted scan funnel reports this verified suffix length. Official exact NSE listing corroboration may also enable non-qualified close-only model holdouts under the existing full-calendar and revision/action checks; the cached result is excluded when the current listing corroboration disappears. Strict bracket, FIP and candidate replay gates still require registry listing evidence. Existing replay cache entries are naturally refreshed on the established schedule; no evidence is fabricated or forced eligible.

## Existing replay cache recovery

A fresh exact-identity full descriptive NSE replay with official listing corroboration and no holdout review may receive one bounded local re-audit in the existing additional replay pass. Ordinary rotation remains. The re-audit requires current consent, registry and price evidence, all existing revision, action and calendar checks, and actual model computation. Fixed 316-session experiments, stale or revoked sources, and reviewed results are not promoted by this recovery lane. A persisted review version prevents repeat special-priority retries. Source budgets and investment qualification are unchanged.

## Consolidated QSA evidence recovery

- Verified NSE historical live-session circulars MSD60340, MSD60677, MSD61893 and CMTR64628 extend the separately labelled daily-session audit. BSE's 2025 budget session is bound to NSDL/POLICY/2025/0012; its 2026 budget session is bound to a verified copy of BSE equity notice 20260116-33. No unverified session is inferred from another venue; January 1, 2024 and unresolved BSE sessions remain subject to documentary review. Strict regular-session bracket, FIP, live hours and investment gates are unchanged.
- Full current matched daily adjusted replay inputs are now reported separately from strict technical brackets; they require an actual full manifest, replay audit, current exact scan hint, current listing consent, and action/continuity checks. They do not satisfy the unchanged strict acceptance gate or certify adjustment completeness.
- Already-authorized alternate publisher shareholding HTML documents can supply independently parsed aggregate ownership even when full conversion capital is missing. Native masked/rejected documents are not bypassed. Same-period aggregate disagreements withhold the ownership result; partial capital never becomes diluted shares. This route requires real current scoped publisher receipts.
- Reviewed monthly multiple history may include a separately signed current_observation with exact date, positive diluted TTM EPS and source hashes. It is not added to the monthly forecast fit. A valid dated historical-median comparison can be used for the valuation factor even when the forecast fit fails. Missing price/EPS or review inputs remain withheld. For reconciled nonfinancial issuers, missing provider profit/cash-conversion criteria can use the exact audited source facts; missing growth is not fabricated.
- Existing unsigned source preparation now includes exact-issuer sector and point-in-time multiple review requests alongside the existing capital and valuation packets. The ordinary redacted source acceptance also emits the acquisition/factor/valuation dependency funnel in one report. No signature, entitlement, new data or qualification is fabricated.
- Remaining owner/source dependencies: valid BSE adjusted-history authorization and adjustment semantics (Upstox or reviewed Groww), any unresolved circulars, current unmasked actual shareholding and financial documents, dated independent sector and valuation reviews, and actual independent calibration. No request budget, raw/adjusted distinction, native strict gate or investment decision policy is weakened.

## Functional research acceptance (separate from strict evidence)

Upstox already requests fs=true for its annual income, cash flow and balance sheet endpoints. Preserve additional documented detailed fields in the existing bounded normalizer (https://upstox.com/developer/api-documentation/get-cash-flow/ and https://upstox.com/developer/api-documentation/get-balance-sheet/). In particular Equity Capital is a reported monetary field, not diluted shares; Change in WC is a reported line, not automatically an FCFF deduction; investing flow is never substituted for capex. Existing cache entries gain these fields during normal refresh, not by re-dating existing data. No new provider requests or permissions.

The Investment Analyst's functional QSA view recomputes current exact-ISIN Upstox research from fresh source blocks, separately lists annual, quarterly and ownership evidence, and reports fixed five-domain earned/observed weights. Undated positive multiples are relative-to-reported-sector observations, not a dated valuation. Missing criteria earn no points and are never normalized to 100. No cross-sector, cross-date, cross-venue, cross-horizon or mismatched criterion/period comparison. Source conflicts withhold affected scores; no comparison of conflicted outputs. Raw listing prices remain raw; only existing dated adjusted technical criteria contribute to the technical domain. The new view is appended after every existing decision and qualification consumer. No strict score, capital decision, trade or forecast release is changed.

Exact current audited annual receipts can provide a separately displayed FCFF/FCFE arithmetic cash-stream sensitivity using the existing reconciled cash-input and fiscal arithmetic contracts without a current price or diluted-capital review. It is not a per-share valuation or an estimate of company-specific WACC. Signed per-share valuation, sector review, strict adjustment history and independent calibration requirements remain unchanged. Missing financial leaves and source conflicts continue to block affected results. Existing native NSE and authorized alternate NSE/BSE sources remain in use; no new permission or live source acceptance is inferred. BSE raw history is not relabelled. Yahoo is optional and not a functional requirement.

The same local source acceptance command now emits project3_functional, a separate redacted count of actual functional outputs. Zero counts identify still missing research observations, not an independent certification failure. The original eight strict sample checks remain unchanged. Hosted tests and owner-local runtime acceptance are still required before claiming successful completion.

Current full audited replay observations now also expose bounded 253-point descriptive return, historical volatility and drawdown research, via the existing packed local history. It must match the full current replay observation dates, the existing exact-identity/calendar/action/revision audit, and current listing grant checks. The regular and official-special cohorts remain distinct. No raw price series is promoted, and no strict execution or investment gate consumes this view. Counts report each exchange separately.
