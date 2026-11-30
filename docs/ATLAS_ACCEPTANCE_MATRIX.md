# ATLAS acceptance matrix
Initial status UNVERIFIED against current main/runtime unless noted. Historical audit is a lead, not current proof. Map existing original priorities/tasks and test anchors to these IDs; add rows for gaps without deleting scope. Update each row with status and evidence (source path/version, test command/result, CI, deployed revision/config, authorized data sample/coverage, dependency). Status: missing/partial/disconnected/defective/tested/awaiting-data/operational/awaiting-effectiveness/external-block. No guessed percentage.

| ID | Requirement and minimum proof | Initial status |
|---|---|---|
| P01 | Capital planner fail-closed on absent/partial/unknown/expired/held policy; backend/UI parity, positive valid case | Audit defect; reverify |
| P02 | Exact mandate-effective TRI; category proxy rejected; date-split change/ambiguous interval tests | Audit defect; reverify |
| P03 | Versioned stock policy, shadow/positive/hold/stale/cancel/downgrade; promotion only validated | Audit blocker; reverify |
| P04 | Release code/image/migrations/redacted effective config and readiness parity; rerun exact release | Audit drift; reverify |
| P05 | Entitlements and revocation/expiry/recovery, unaffected work continues | UNVERIFIED |
| D01 | Automatic Upstox startup, tick/HTTP fallback, retry/reconnect/tab resume, token lifecycle; no manual Retry normal startup | UNVERIFIED |
| D02 | Dated NSE/BSE eligible universe and issuer identity, venue prices, cross-listing/IPO/delisting/special session | UNVERIFIED |
| D03 | Prefilter, prioritized fair acquisition, rate limits, queue throughput/backfill/restart and coverage denominator | UNVERIFIED |
| D04 | Both venues raw/adjusted/total-return history, corporate-action reconciliation/gap/correction invalidation | UNVERIFIED |
| S01 | Automatic official filing extraction with traceable period/scope/units/source/revisions, changed filing | UNVERIFIED |
| S02 | Sector-appropriate fundamentals/quality/earnings estimates and forecast errors | UNVERIFIED |
| S03 | Source-bound valuation, dilution/assumptions, bear/base/bull, risk and quarterly scenarios; real financial/nonfinancial cases | UNVERIFIED |
| S04 | Verified technical calculations per horizon, risk/entry/invalidation | UNVERIFIED |
| S05 | FIP and all advertised strategy families, exclusions/criteria, ranking, up to ten deduped eligible selections | UNVERIFIED |
| S06 | Catalysts, emerging opportunities, confirmed/expected distinctions, revisions and alert outcomes | UNVERIFIED |
| F01 | Exact AMFI plan/option and historical NAV/scheme identity, merger/distribution | UNVERIFIED |
| F02 | Authorized TER crosswalk and representative multi-AMC current facts/holdings/fees, conflict handling | UNVERIFIED |
| F03 | Exact authorized TRI, rolling returns/risk/costs/benchmark switch and no double TER | UNVERIFIED |
| F04 | Core cap categories, distinct methods for other supported fund types, shortlist/outlook and drilldown | UNVERIFIED |
| F05 | Mutual fund holdings create/sync, exact plan, SIP/lots, look-through and overlap coverage | UNVERIFIED |
| O01 | Persisted owner mandate, consent/change, isolation, differing suitability | UNVERIFIED |
| O02 | Holdings/cash/lots/fees/tax/actions reconciliation, live P&L and idempotent partial fills | UNVERIFIED |
| O03 | Meaningful Portfolio Doctor and alternatives beyond P&L | UNVERIFIED |
| O04 | Owner-local background authoritative sizing, browser closed; stale hold and reproducibility | UNVERIFIED |
| O05 | Whole-portfolio feasibility/reserves/after-cost alternatives including SIP redirection/switch/hold | UNVERIFIED |
| O06 | Ranked action queue, freshness/expiry/invalidation, acknowledgement/external reconciliation and dedup | UNVERIFIED |
| M01 | Institutional/news/market regime intelligence, dated source, thesis updates, rumor/conflict handling | UNVERIFIED |
| A01 | Provider-specific router, budgets/health/fallback, actual valid inference; four reviewer diagnostics repaired where authorized | UNVERIFIED |
| A02 | Source-bound committee claim/schema validation, injection resistance, independence and deterministic fallback | UNVERIFIED |
| V01 | Authorized point-in-time long history, delisted/inactive, vintage evidence, independent reconciliation | UNVERIFIED |
| V02 | Full after-cost walk-forward, baselines/regimes/cost stress; strict replay and channel/shared-cash experiments | UNVERIFIED |
| V03 | Frozen prospective decisions/abstentions with alternatives, mature/immature/unobservable counts and uncertainty | UNVERIFIED |
| V04 | Predeclared policy effectiveness criteria, promotion/suspension/rollback, no synthetic maturity | UNVERIFIED |
| V05 | Evidence lineage and exact as-issued/corrected replay | UNVERIFIED |
| U01 | Unified decision pipeline; healthy empty scan vs partial/unavailable/expired | UNVERIFIED |
| U02 | Material notifications, dedup and revision/expiry | UNVERIFIED |
| U03 | TV-Suggestion date sections, top ten max, correct symbol, 429/partial retry/idempotent | UNVERIFIED |
| U04 | Approved responsive UI/header/ticker/theme/dark dots/blur/opacity/scroll and no overlap | UNVERIFIED |
| U05 | Elite cards, balanced overview, real charts, drilldown and no dummy data | UNVERIFIED |
| R01 | Durable scheduler, restart/outage/correction/late NAV/expiry/duplicate, no starvation | UNVERIFIED |
| R02 | Redacted observability, source/stage/strategy/owner coverage, deadlines and budgets | UNVERIFIED |
| R03 | Local privacy, auth/owner isolation/cache/log/AI boundaries, export/delete/consent/key rotation | UNVERIFIED |
| R04 | Safe migration, backup/isolated restore incl. mounts, rollback, load and recovery objectives | UNVERIFIED |
| X01 | Representative unattended stock and fund workflows through revision and healthy no-action | UNVERIFIED |
| X02 | Closed-browser owner workflow, authorized test owner and real-data acceptance | UNVERIFIED |
| X03 | Full-stack/production image/security regression on exact intended release | UNVERIFIED |
| X04 | Reconcile original 18 priorities/54 tasks and all current audit findings; explicit scope and external dependencies | UNVERIFIED |

For each ID record actual evidence inline or in referenced durable test artifacts; no credentials or private records. Keep separate engineering, operational, authorized-data, policy and effectiveness gates. A healthy no-action day can pass operational acceptance. External entitlements and elapsed market time cannot be synthesized. Final engineering acceptance requires all independently implementable major blockers resolved, operational acceptance requires actual runtime and authorized source proof, and actionable policy requires its own validation.

## Personal finance expansion
PF01–PF12 are additional mandatory requirements tracked in [ATLAS_3_PRIVATE_FINANCE.md](ATLAS_3_PRIVATE_FINANCE.md), including implementation and independent launch acceptance. Current partial code is not runtime or security certification.

## ATLAS 3 final release controls
See [ATLAS_3_RELEASE_READINESS.md](ATLAS_3_RELEASE_READINESS.md) for exact-commit engineering gate and 13 independent external review gates. No existing UNVERIFIED row is promoted merely by adding automation. Actual authorized device, legal, source and security acceptance remain required.
