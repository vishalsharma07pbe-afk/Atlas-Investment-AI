# ATLAS acceptance matrix
Rows marked UNVERIFIED await present-revision evidence. Historical audit is a lead, not current proof. Map existing original priorities/tasks and test anchors to these IDs; add rows for gaps without deleting scope. Update each row with status and evidence (source path/version, test command/result, CI, deployed revision/config, authorized data sample/coverage, dependency). Status: missing/partial/disconnected/defective/tested/awaiting-data/operational/awaiting-effectiveness/external-block. No guessed percentage.

| ID | Requirement and minimum proof | Status and evidence |
|---|---|---|
| P01 | Capital planner fail-closed on absent/partial/unknown/expired/held policy; backend/UI parity, positive valid case | Tested locally. Expiring backend eligibility and consumer fail-closed tests passed. Scheduled owner sizing runs the same eligibility gate. No live positive case observed. |
| P02 | Exact mandate-effective TRI; category proxy rejected; date-split change/ambiguous interval tests | Tested. Exact ISIN, plan and mandate intervals, changeover, missing marks and proxy rejection covered. Live mandate-matched counts remain zero. |
| P03 | Versioned stock policy, shadow/positive/hold/stale/cancel/downgrade; promotion only validated | Tested and locally deployed. Versioned 60-day shadow study, immutable publication and hold/cancel/expiry paths. Policy promotion awaits independent validation. |
| P04 | Release code/image/migrations/redacted effective config and readiness parity; rerun exact release | Operational locally. All three images rebuilt, tested Java bytecode and frontend files match, intelligence source/settings match and V41 is applied with 39 SQL migrations. Pinned production-format Compose rehearsed locally. GitHub release parity outstanding. |
| P05 | Entitlements and revocation/expiry/recovery, unaffected work continues | Partial and tested. Optional account-specific scoped restrictions for covered NSE/AMFI/AMC/TRI adapters tested for expiry, revocation, replacement and isolation. Existing general flags persist. Actual source grants and additional adapter coverage pending. |
| D01 | Automatic Upstox startup, tick/HTTP fallback, retry/reconnect/tab resume, token lifecycle; no manual Retry normal startup | UNVERIFIED |
| D02 | Dated NSE/BSE eligible universe and issuer identity, venue prices, cross-listing/IPO/delisting/special session | UNVERIFIED |
| D03 | Prefilter, prioritized fair acquisition, rate limits, queue throughput/backfill/restart and coverage denominator | UNVERIFIED |
| D04 | Both venues raw/adjusted/total-return history, corporate-action reconciliation/gap/correction invalidation | UNVERIFIED |
| S01 | Automatic official filing extraction with traceable period/scope/units/source/revisions, changed filing | Awaiting data. The annual job can retain a verified index lead when the quarterly document is unusable, or read a separately authorized annual manifest. Provenance and withdrawal tests passed. Live index and archive evidence remains outstanding. |
| S02 | Sector-appropriate fundamentals/quality/earnings estimates and forecast errors | UNVERIFIED |
| S03 | Source-bound valuation, dilution/assumptions, bear/base/bull, risk and quarterly scenarios; real financial/nonfinancial cases | Partial and awaiting data. Authorized annual archive receipts can qualify for the existing FCFF/FCFE path without index access. Consumer regression passed. Both live stock rows required annual filings, with zero real valuation scenarios. |
| S04 | Verified technical calculations per horizon, risk/entry/invalidation | UNVERIFIED |
| S05 | FIP and all advertised strategy families, exclusions/criteria, ranking, up to ten deduped eligible selections | Partial. Fixed rules and limited adaptations are exposed by the catalog. Verified earnings without a qualifying surprise are now distinguished from missing estimate evidence. Fixture tests passed. Broad live coverage and full versions of the listed proxy strategies remain open. |
| S06 | Catalysts, emerging opportunities, confirmed/expected distinctions, revisions and alert outcomes | UNVERIFIED |
| F01 | Exact AMFI plan/option and historical NAV/scheme identity, merger/distribution | UNVERIFIED |
| F02 | Authorized TER crosswalk and representative multi-AMC current facts/holdings/fees, conflict handling | Partial. Exact SSD rotation, fee-source grant checks, repeated identifier reconciliation and typed publisher/document diagnostics tested. Latest live directory had 48 leads, 81 target identities, one mapping and zero current TER matches. |
| F03 | Exact authorized TRI, rolling returns/risk/costs/benchmark switch and no double TER | Partial. Scheme-effective chaining, proxy rejection, shared direct/website lease and partial ingest protection tested. Runtime showed publisher cooldown after HTTP rejection, zero current indices and zero of 15 expected chunks. Authorized exact-match TRI and broad coverage outstanding. |
| F04 | Core cap categories, distinct methods for other supported fund types, shortlist/outlook and drilldown | UNVERIFIED |
| F05 | Mutual fund holdings create/sync, exact plan, SIP/lots, look-through and overlap coverage | UNVERIFIED |
| O01 | Persisted owner mandate, consent/change, isolation, differing suitability | Partial. V40 and owner-scoped mandate API/form deployed. Save, conflicting revision, isolation and revocation passed in disposable database. Real owner acceptance and broader mandate constraints pending. |
| O02 | Holdings/cash/lots/fees/tax/actions reconciliation, live P&L and idempotent partial fills | Partial. Dated cash anchor, conservative cash-journal reconciliation and exact equity ISIN matching in provisional FIFO tested. Mixed canonical and legacy evidence is withheld. Broker-settled cash, verified lots, fees/tax and external fills remain open. |
| O03 | Meaningful Portfolio Doctor and alternatives beyond P&L | UNVERIFIED |
| O04 | Owner-local background authoritative sizing, browser closed; stale hold and reproducibility | Partial. Local scheduled backend plan with persisted inputs and expiry deployed. Disposable tests passed for browser-independent refresh, repeat-call deduplication, holdings-change withdrawal, sizing and stale inputs. Concurrent claims, expiry, recalculation and immediate browser expiry passed disposable tests. Real owner acceptance pending. |
| O05 | Whole-portfolio feasibility/reserves/after-cost alternatives including SIP redirection/switch/hold | UNVERIFIED |
| O06 | Ranked action queue, freshness/expiry/invalidation, acknowledgement/external reconciliation and dedup | Partial. V41 owner-scoped acknowledgement, exact journal association, quantity/price/amount reconciliation, amount comparison and deletion invalidation passed disposable PostgreSQL and browser component tests. Independently verified broker fills, multiple fills per item and real owner acceptance remain open. |
| M01 | Institutional/news/market regime intelligence, dated source, thesis updates, rumor/conflict handling | UNVERIFIED |
| A01 | Provider-specific router, budgets/health/fallback, actual valid inference; four reviewer diagnostics repaired where authorized | Partial live. All lanes validated across actual packets. The 16:53 IST scheduled packet validated Gemini, Groq and Ollama. ChatGPT Plan returned `PLAN_USAGE_LIMIT` after an earlier accepted review. Independent timeout and rate-limit retry tested on one packet. Four reviews for one current packet remain unverified. |
| A02 | Source-bound committee claim/schema validation, injection resistance, independence and deterministic fallback | Partial. Typed committee responses, exact citation enums and legal reason/decision pairs passed tests including unsupported citations, exhausted budgets and deterministic withholding. Four live provider lanes validated across separate packets. Current-packet agreement and coverage remain open. |
| V01 | Authorized point-in-time long history, delisted/inactive, vintage evidence, independent reconciliation | UNVERIFIED |
| V02 | Full after-cost walk-forward, baselines/regimes/cost stress; strict replay and channel/shared-cash experiments | Partial implementation. Exact archived ranks now replay against a bounded execution corpus with shared settled cash, prior liquidity, overlap, stop/target risk, illustrative dated charges/load and gains tax, cash and TRI controls, and holdout and stress results. Fixture tests passed. Exact owner-policy execution, contributions, reconciled actions, authorized execution history and observed maturity remain open. |
| V03 | Frozen prospective decisions/abstentions with alternatives, mature/immature/unobservable counts and uncertainty | Partial. New daily immutable public trace records exact candidates, observed dates, ranks, dispositions and coverage. Two older daily observations retained, with zero newer trace days observed at checkpoint. Mature outcomes and broad private decision recording remain open. |
| V04 | Predeclared policy effectiveness criteria, promotion/suspension/rollback, no synthetic maturity | UNVERIFIED |
| V05 | Evidence lineage and exact as-issued/corrected replay | Partial. Immutable first observation plus first completed scan retain exact eligible identities, rank, timestamps, risk/benchmark anchors and digest. Replay verifies those inputs. Corrected replay and independent historical vintages remain open. |
| U01 | Unified decision pipeline; healthy empty scan vs partial/unavailable/expired | Tested and local operational. Per-asset complete, partial, stale and empty states. Two stock and 15 fund research candidates observed. |
| U02 | Material notifications, dedup and revision/expiry | Partial. Owner plan notification dedup tested with concurrent claims and cash-triggered recalculation. Full material change notification coverage remains unverified. |
| U03 | TV-Suggestion date sections, top ten max, correct symbol, 429/partial retry/idempotent | UNVERIFIED |
| U04 | Approved responsive UI/header/ticker/theme/dark dots/blur/opacity/scroll and no overlap | UNVERIFIED |
| U05 | Elite cards, balanced overview, real charts, drilldown and no dummy data | UNVERIFIED |
| R01 | Durable scheduler, restart/outage/correction/late NAV/expiry/duplicate, no starvation | Partial. Separate stored-price scan and provider work groups tested for claim isolation and local observed completion. Close-time soak and full outage acceptance pending. |
| R02 | Redacted observability, source/stage/strategy/owner coverage, deadlines and budgets | Partial. Redacted source and document diagnostics, aggregate parity and queue fields. Bounded public overview p95 improved from 8,075 ms to 1,707 ms at concurrency two. Close-time soak, broader coverage and alerting remain open. |
| R03 | Local privacy, auth/owner isolation/cache/log/AI boundaries, export/delete/consent/key rotation | UNVERIFIED |
| R04 | Safe migration, backup/isolated restore incl. mounts, rollback, load and recovery objectives | Partial local. Pre-V41 backup `20261130T164503Z` passed checksums, eight SQLite integrity checks and an isolated TimescaleDB restore with all 38 prior SQL migrations. The V41 production-format rehearsal restored three SQLite databases, exact alert and scheduler state, and PostgreSQL migrations, counts and holding ownership. Gateway passed 100 requests before and after restart. Real evidence mounts, production rollback and recovery/load objectives remain pending. |
| X01 | Representative unattended stock and fund workflows through revision and healthy no-action | Partial. Stock and core fund scans observed. Both full authorized evidence paths and live publisher revision cases outstanding. |
| X02 | Closed-browser owner workflow, authorized test owner and real-data acceptance | Pending. Disposable owner API isolation passed and no-session request returned 401. Actual authorized owner login required. |
| X03 | Full-stack/production image/security regression on exact intended release | Partial. 1,004 Python, 305 Java, 271 UI and 27 operations tests passed. The deployed Spring 7 image passed the isolated production gateway, restart, readiness and recovery rehearsal. Local pinned OSV scans reported zero findings for the 106 resolved Java/Python components and npm lockfile. Exact-commit GitHub CI, CodeQL and production deployment remain pending. |
| X04 | Reconcile original 18 priorities/54 tasks and all current audit findings; explicit scope and external dependencies | UNVERIFIED |

For each ID record actual evidence inline or in referenced durable test artifacts; no credentials or private records. Keep separate engineering, operational, authorized-data, policy and effectiveness gates. A healthy no-action day can pass operational acceptance. External entitlements and elapsed market time cannot be synthesized. Final engineering acceptance requires all independently implementable major blockers resolved, operational acceptance requires actual runtime and authorized source proof, and actionable policy requires its own validation.

## Personal finance expansion
PF01–PF12 are additional mandatory requirements tracked in [ATLAS_3_PRIVATE_FINANCE.md](ATLAS_3_PRIVATE_FINANCE.md), including implementation and independent launch acceptance. Current partial code is not runtime or security certification.

## ATLAS 3 final release controls
See [ATLAS_3_RELEASE_READINESS.md](ATLAS_3_RELEASE_READINESS.md) for exact-commit engineering gate and 13 independent external review gates. No existing UNVERIFIED row is promoted merely by adding automation. Actual authorized device, legal, source and security acceptance remain required.

## Unified finance migration acceptance (PR #315)
| Gate | Required evidence | State |
|---|---|---|
| UF01 | Existing portfolio, SIP and owner research fetched directly, no manual file dependency or duplicate wealth | Code and synthetic tests added; CI/runtime unverified |
| UF02 | V42 owner snapshot, authentication, strict envelope shape, no-store, compare-and-swap, stale revision and erase isolation | Code and PostgreSQL integration test added; CI/runtime unverified |
| UF03 | Legacy encrypted backup migration retains complete validated ledger, preserves original, reopens after save, no profile overwrite | Code added; synthetic create/reopen smoke added; actual legacy backup round trip remains to be verified |
| UF04 | Existing finance workflows reachable in same app, no separate service required, responsive and accessible, legacy fallback retained | Code and browser fixture added; actual browser/device acceptance pending |
| UF05 | Combined recorded finance and tax/goal/expense analysis, no duplicate portfolio or planned SIPs, missing/stale evidence withheld | Deterministic code/tests added; qualification and end-to-end evidence pending |
| UF06 | Secure approved backend private computation, autonomous jobs with restart/revocation and no external private egress | Not implemented by opaque encrypted snapshot |
| UF07 | Authorized email/SMS ingestion, source permissions, transient sanitization, replay and cross-source reconciliation | Existing sanitized import reusable; provider integrations/acceptance pending |
| UF08 | Advanced general reasoning with validated tool calls, qualified cross-domain optimization and personalized tax lots | Partial typed tool review only; pending |
| UF09 | V43 encrypted inbox owner isolation, recipient-bound format, revision conflicts, explicit revocation and integrated unlocked import | Code and API integration test added; CI/runtime pending. Actual provider authorization and least-privilege publisher access remain UF07 dependencies. |

| UF10 | V44 publisher limited scope, hash-only credential, rotation/revocation, selected Gmail/Outlook/SMS extraction, no security messages, encrypted pending records | Code + synthetic regressions added; actual provider/device grants, worker and exact-head verification pending |
| UF11 | Integrated isolated model planner, vocabulary restriction, validated multi-tool output, no external fallback | Code + tests + Compose contract added; actual approved model execution and CI pending |
| UF12 | Realized journal FIFO coverage incl. exact fully sold identities, separate FY results, no duplicate redemption/tax assumption | Code + tests added; statutory lots, source reconciliation and CI pending |
| UF13 | Cross-domain goal/SIP sensitivity with evidence gates and explicit scenario assumptions | Code added; qualified personalized allocation, independent validation and CI pending |

Voice deferred. Synthetic finance records only until new trust boundary and independent acceptance pass.

## 1 December Personal AI revision — initial slice
| Gate | Evidence / status |
|---|---|
| UI-01/02 | Docked panel, explicit legacy fallback, width control and responsive CSS; browser tests updated, unverified. |
| UI-03/CAT-02 | Ledger-derived period overview and net category drill-down with paging; selector test added, unverified. Full hierarchy/merchant/account/export/source detail remains incomplete. |
| SRC/LED/LOAN/DEBT/WLT/PNL/TAX/AI/PRIV/SEC/OPS/REG/PROD | Prior requirements retained; not certified by this slice. |
