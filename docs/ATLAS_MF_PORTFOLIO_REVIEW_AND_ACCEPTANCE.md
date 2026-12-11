# Mutual fund portfolio holdings: code review and acceptance criteria

Scope: the owner's recorded mutual fund holdings, transactions, SIPs, valuation, P&L, costs, tax, look-through and decisions. Stocks and equity holdings are out of scope except where a shared module is named.

Basis: `main` at `98296e5`, read-only review of source and docs on 11 December 2026 IST. No tests, services or databases were run for this review. "Implemented" below means the code is present and reads as correct, not that a test or runtime check passed. Findings marked **Verified** were read in the cited file. Findings marked **Likely** are inferred from adjacent code.

This document does not replace `ATLAS_ACCEPTANCE_MATRIX.md`. It refines the mutual fund portfolio part of IDs F01, F02, F03, F05 and O01 to O06. Broker, RTA and statutory tax-lot reconciliation stay `DEFERRED_OWNER_AUTHORIZATION` as the matrix already records.

## 1. What exists today

| Layer | Files | What it does |
|---|---|---|
| Schema | `infrastructure/postgres/init/002_portfolio.sql`, `V5`, `V14`, `V16`, `V17`, `V24` | `personal_holdings`, `portfolio_transactions` (journal), `mutual_fund_sip_plans`, `historical_investments`, `mutual_fund_schemes` plan/option metadata |
| Holdings API | `PortfolioController.java` | Create or replace a holding. A numeric scheme code resolves to the official AMFI scheme and latest AMFI NAV |
| Journal and CAS | `PortfolioHistoryController.java`, `casStatement.ts`, `CasStatementReview.tsx` | Browser-side CAS parsing, owner-confirmed import of BUY and SELL rows |
| Lots | `PortfolioJournalLots.java` | Provisional FIFO from journal rows; marked as not broker or statutory lots |
| Valuation and history | `PortfolioLiveValuationService`, `PortfolioFlowAdjustedPerformance` (Modified Dietz), `PortfolioHistoryController` | NAV valuation, day change, flow-adjusted performance |
| SIP | `PortfolioSipComparison.java`, `SavedSipPlans.tsx` | Replays continue vs redirect vs cash on official NAV dates with modelled stamp duty |
| Costs | `PortfolioFundExitLoad.java`, `PortfolioEquityTaxReference.java` | Conditional exit-load illustration; equity-only tax reference |
| Look-through | `PortfolioLookThrough.java`, `fund_portfolios.py`, `fund_holdings_binding.py` | Weighted underlying exposure and fund-pair overlap with coverage percentage |
| Decisions | `PortfolioReviewService`, `PortfolioDecisionReview`, `OwnerResearchActions`, `PortfolioFundThesisChanges` | Doctor review, research actions, acknowledgement |
| Frontend | `MutualFundHoldings.tsx`, `HoldingEditor.tsx`, `PortfolioDoctor.tsx` | Overview, editor, research views |
| Tests present | About 40 Java, 40 Python and 18 frontend test files named for funds or portfolio | Not run for this review |

Strengths worth keeping: official AMFI NAV is the pricing anchor and is never stamped with `now()` (`PortfolioController.java:62-63`); CAS import fails closed and returns `qualified:false`; the journal and lots are labelled provisional; owner scoping uses `user_id` in the queries read; SIP replay uses the AMFI NAV on each date and models purchase stamp duty from 1 July 2020.

## 2. Review findings

Severity: High means a wrong or missing result for a normal owner workflow. Medium means a limit that blocks a supported use. Low means hygiene.

| ID | Sev | Finding | Evidence | Basis |
|---|---|---|---|---|
| MFH-01 | High | A fund holding has no structured identity beyond `symbol`. No scheme-code foreign key, ISIN, plan, option, folio or purchase date. One row per `(user, symbol, asset_type)`, so a second folio or purchase collapses into one average cost. | `002_portfolio.sql`, `V5` unique index | Verified |
| MFH-02 | High | Saving a holding replaces quantity and cost (`ON CONFLICT ... SET quantity=EXCLUDED.quantity`). It does not add to them and does not derive them from the journal. Two sources of truth (holding row vs journal) can drift. | `PortfolioController.java:76-79` | Verified |
| MFH-03 | Medium | A fund with a numeric code that is not in the catalog, or a free-text symbol, is accepted silently as a manual holding with a client-supplied price. Identity is then unverified but the holding still counts in totals. | `PortfolioController.java:83-92` | Verified |
| MFH-04 | High | CAS import is not incremental. Only an exact repeat of the whole stored history is accepted. A newer statement that adds one installment returns 409 "requires reconciliation". | `PortfolioHistoryController.java:77-91` | Verified |
| MFH-05 | Medium | Only Purchase, SIP and Redemption lines are supported. The browser parser rejects switch, transfer, stamp duty, tax, fee, dividend, reinvestment and reversal lines; the backend accepts only BUY and SELL. A realistic statement with stamp-duty or IDCW lines is likely to fail. | `casStatement.ts:41-43`, `PortfolioHistoryController.java:60` | Verified (parser); realistic-statement effect Likely |
| MFH-06 | Medium | Multiple folios of one ISIN are rejected (`MULTIPLE_FOLIOS_FOR_ISIN`), and the journal has no folio column. Folio-level reconciliation (F05) is impossible. | `casStatement.ts:34`, `V14` | Verified |
| MFH-07 | Medium | No database uniqueness on journal rows. Only CAS imports dedupe in application code. The manual journal insert path read has no duplicate check. | `V14:51-69`, `PortfolioHistoryController.java:132-136` | Verified |
| MFH-08 | High | Mutual fund tax is not computed. The tax reference refuses any non-equity lot ("fund tax status is not established"), hard-codes 20% short-term, 12.5% long-term and a 125,000 threshold, and is pinned to tax year 2026-27. After 31 March 2027 it withholds. Fund after-tax comparisons (B15, O05) therefore cannot exist yet. | `PortfolioEquityTaxReference.java:11-33` | Verified |
| MFH-09 | Medium | Exit load parsing accepts one text pattern ("x% if redeemed on or before N days ... nil thereafter"). Tiered or multi-condition loads return no rule. The code treats the recorded purchase date as the allotment date and uses current secondary disclosure text. | `PortfolioFundExitLoad.java:14-30` | Verified |
| MFH-10 | Medium | Category coverage is 10 labels. No ELSS, focused, value or contra, sectoral or thematic, liquid or overnight, gilt, balanced advantage, multi-asset, fund of funds. SIP comparison accepts only 5 category suffixes. Research APIs raise `UNSUPPORTED_CATEGORY`. Whether a held fund in another category gets a coverage status (as the spec requires) was not verified. | `fund_categories.py`, `PortfolioSipComparison.java:~15`, `FundHistoryResearchService.java:64` | Verified (lists); coverage status Unverified |
| MFH-11 | Medium | Look-through counts only equity ISINs (`INE...`) so debt and hybrid underlying holdings are excluded, uses "dated secondary fund weights", and requires evidence retrieved within 3 days. Official AMC portfolio disclosure is monthly. | `PortfolioLookThrough.java:~10-35` | Verified |
| MFH-12 | Medium | SIP plans store only monthly amount, start date and next date. No frequency, end date, step-up, folio or day-of-month rule, and one plan per scheme (`UNIQUE(user_id, scheme_code)`). | `V16__mutual_fund_sip_plans.sql` | Verified |
| MFH-13 | Medium | Database baseline lives outside Flyway: three Docker init scripts, Flyway `baseline-version: 2` with `baseline-on-migrate`. Tests use a separate hand-written `test-schema.sql`. A rebuild or restore depends on both staying in step. | `application.yml:15-19`, `test-schema.sql` | Verified; drift risk Likely |
| MFH-14 | Low | `personal_holdings.id` is `BIGSERIAL` while the journal and SIP tables use `UUID`. Mixed key types complicate joins and exports. | `002_portfolio.sql`, `V14`, `V16` | Verified |
| MFH-15 | Low | Stored NAV staleness rule for funds is 7 days. Reasonable for weekends and holidays but loose for daily-NAV categories. | `PortfolioController.java:36` | Verified |

Related, already in the acceptance matrix: current official TER overlap is zero for the watched funds (F02) and gross TRI is blocked at the publisher (F03). Separate design question: `mutual_fund_recommendations.py` (lines 154 and 160) reduces a fund's score for its expense ratio while NAV returns already include it. Decide whether that is intended before F03 closes.

## 3. Acceptance criteria for mutual fund portfolio holdings

Status key (my read of the code, not a test result): **Implemented**, **Partial**, **Gap**, **Unverified** (could not tell from reading), **Deferred** (owner authorization), **External** (needs data or licence).

### A. Identity and holding record (F01, F05)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFA-01 | Every fund holding resolves to exactly one official AMFI scheme code, with ISIN, plan (Direct or Regular) and option (Growth or IDCW) stored as structured fields, never inferred from the name. | Schema test and API test with Direct/Regular and Growth/IDCW siblings | Partial (code in `symbol`; plan and option read by join) |
| MFA-02 | A holding whose code is unknown, ambiguous or free text is stored only as `UNVERIFIED_IDENTITY`, excluded from research and look-through, and labelled in totals. | API test with unknown code and free text | Gap (MFH-03) |
| MFA-03 | The same scheme in two folios is two positions, aggregated for display and decisions. | Test with two folios, one scheme | Gap (MFH-01, MFH-06) |
| MFA-04 | Rename, merger, closure and predecessor mapping carry held units to the successor scheme with an explicit gap marker when history is incomplete. | Test fixtures for a merger and a rename | Unverified |
| MFA-05 | Holdings, transactions and SIPs are visible only to their owner. | Two-owner isolation test on every read and write endpoint | Implemented (queries scope by `user_id`); endpoint-wide test Unverified |

### B. Transactions and lots (F05, O02)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFB-01 | The journal supports purchase, SIP purchase, redemption, switch in and out, IDCW payout, IDCW reinvestment, bonus units, stamp duty and fees, transfer, merger and reversal, each with folio, units, NAV, amount and date. | Schema and import tests per type | Gap (BUY, SELL, DIVIDEND, FEE only) |
| MFB-02 | Importing a statement that overlaps or extends existing history adds only new rows and flags conflicting rows. Re-importing the same statement changes nothing. | Idempotency test: same file twice; superset file; conflicting file | Gap (MFH-04) |
| MFB-03 | Duplicate prevention is enforced by the database (unique key), not only by application code, including under concurrent requests. | Concurrency test | Gap (MFH-07) |
| MFB-04 | When the journal is complete for a scheme, holding units and cost derive from it. A mismatch is flagged with the difference, and a manual override is explicit and recorded. | Reconciliation test with matched and mismatched cases | Partial (reconciliation status exists; holding still manually replaceable) |
| MFB-05 | Lots use provisional FIFO per scheme and folio with acquisition dates, and are labelled non-statutory. | Lot test with partial redemptions | Partial (FIFO present; folio absent) |
| MFB-06 | An unknown opening balance or lot withholds only the calculations that depend on it. | Test with missing opening balance | Partial |

### C. Valuation and P&L (F05, O02)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFC-01 | Value uses the official AMFI NAV with its NAV date, never stamped with the retrieval time, and stale or missing NAV is labelled. | Test with stale and missing NAV | Implemented |
| MFC-02 | P&L is units x NAV minus recorded cost, with counts of priced and unpriced holdings and an as-of date. | UI and API test | Implemented |
| MFC-03 | Day change uses the previous official NAV. | Test across weekend and holiday | Implemented (`previous_close`) |
| MFC-04 | Owner return reports the method by name: flow-adjusted (Modified Dietz) and, where dated flows are complete, a money-weighted rate. Incomplete flows give "unknown", not a number. | Known-answer tests | Partial (Modified Dietz present; money-weighted not reviewed) |
| MFC-05 | NAV refresh runs without a browser, and a failed refresh keeps the last verified NAV with its date. | Scheduler test | Unverified |

### D. SIP (F05, O05)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFD-01 | A SIP records frequency, amount, start, end, step-up, day rule and folio, and an owner may hold more than one SIP in a scheme. | Schema and API tests | Gap (MFH-12) |
| MFD-02 | Expected versus recorded installments are compared, and a missed or late installment is flagged. | Test with a skipped month | Unverified |
| MFD-03 | Continue, pause and redirect alternatives replay on exact official NAV dates, with identical cash flows and modelled purchase stamp duty by effective date. | Known-answer replay | Implemented for 5 categories (MFH-10) |
| MFD-04 | A held fund in an unsupported category receives a coverage status and no comparison, never an error or a generic equity result. | Test with a liquid or ELSS fund | Gap or Unverified (MFH-10) |

### E. Look-through and overlap (F05)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFE-01 | Look-through uses a dated AMC portfolio disclosure and reports the disclosure date and percentage of assets covered. Unknown stays unknown. | Test with partial coverage | Partial (dated and covered; source is secondary) |
| MFE-02 | Covers equity, debt, hybrid, cash and other assets, not only equity ISINs. | Test with a debt and a hybrid fund | Gap (MFH-11) |
| MFE-03 | Pairwise fund overlap and combined issuer, sector and market-cap exposure are computed from the same disclosure dates. | Known-answer overlap | Implemented (pairs); sector and cap Partial |
| MFE-04 | A fund without a portfolio disclosure leaves overlap unknown and does not block unrelated results. | Test with a missing portfolio | Implemented per tests named; Unverified |

### F. Costs, loads and tax (F02, F03, O05)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFF-01 | TER comes from the official AMFI record for the exact scheme and date. NAV-based returns are not reduced by TER again. A ranking that also scores cost states how it avoids double counting. | Test; design note | External for live TER overlap (F02); design question open |
| MFF-02 | Exit load handles tiered and holding-period rules with the rule in force at allotment, applied per lot. Unparsed text gives "unknown", not zero. | Test with tiered and unparsed text | Partial (MFH-09) |
| MFF-03 | After-tax estimates for funds classify each scheme (equity-oriented, debt, hybrid, other) from dated evidence, apply dated per-lot rules and loss set-off, and are labelled conditional estimates. | Test per class; legal-source citation per rule year | Gap (MFH-08) |
| MFF-04 | When a tax rule year expires, the product says so and tells the owner what to refresh. It never reuses an old rate silently. | Test on the first day of a new year | Implemented (withholds); cliff on 1 April 2027 |
| MFF-05 | A switch is costed as exit load, tax and purchase stamp duty, compared with staying invested and with redirecting future SIP. | Known-answer test | Partial |

### G. Portfolio Doctor and decisions (O03, O05)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFG-01 | Doctor reports allocation by category, AMC and market cap, concentration, overlap, risk and drawdown, each with its data date. | UI and API test | Unverified (O03) |
| MFG-02 | Each fund receives one of continue, hold, add via future contributions, pause SIP, redirect SIP, switch, redeem or wait, with evidence, alternatives, downside and invalidation. A loss alone is never the reason to sell. | Decision test cases including loss without thesis change | Partial |
| MFG-03 | Missing evidence blocks only the affected claim and is named. | Test with missing TER or benchmark | Partial |
| MFG-04 | The same holdings with different recorded liquidity or mandate can produce different, explained decisions. | Two-owner test | Partial (O01) |
| MFG-05 | Plans are produced by a scheduled backend job with the browser closed, reproducible from stored inputs, and withdrawn when holdings change. | Disposable-database test | Implemented per matrix (O04); real owner run pending |

### H. Action queue (O06)

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFQ-01 | Each fund action shows exact scheme and plan, amount or units, NAV basis and date, expiry, reason, alternative, downside and invalidation. | UI and API test | Partial |
| MFQ-02 | Accept, decline, expire and externally completed states reconcile to journal entries without duplicates. | Test with partial completion | Partial (V41, V45) |
| MFQ-03 | Broker or RTA confirmation of fills. | Owner-authorized run | Deferred |

### I. Security, privacy and reliability

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| MFI-01 | Private holdings and CAS content never go to an external AI provider or a log. CAS parsing stays in the browser. | Log and payload audit; test | Partial (browser parsing confirmed; log audit not done) |
| MFI-02 | A fresh database built from scripts equals one upgraded through all migrations, and the test schema matches both. | Schema diff in CI | Gap (MFH-13) |
| MFI-03 | Holdings, journal and SIP tables are in the verified backup, and an isolated restore reproduces them. | Backup and restore run | Unverified |
| MFI-04 | The UI separates healthy empty, partial, stale and unavailable states. | UI tests | Partial |

## 4. Decisions needed from the owner

1. **Folio as a first-class field.** Recommended yes. It changes the schema and the CAS import.
2. **Fund categories required for first release.** The code covers 10. Name any others you hold (for example ELSS, liquid, balanced advantage).
3. **Tax scope.** Equity-oriented funds first, with debt and hybrid classification later, or all at once? Someone must also own the yearly tax-rule refresh and cite the source for each rule.
4. **CAS formats.** Which statement providers and layouts you use, so synthetic test statements can match them. Do not share a real statement.
5. **Official portfolio disclosure source** for look-through, replacing the secondary weights.

## 5. Suggested build order

1. Identity and folio in the schema, with a safe migration of existing holdings (MFA-01 to MFA-03, MFH-01).
2. Incremental, idempotent import with database uniqueness (MFB-02, MFB-03).
3. Full transaction types and CAS line coverage (MFB-01, MFH-05).
4. Fund tax classification and tiered exit loads (MFF-02, MFF-03).
5. SIP model and look-through coverage (MFD-01, MFE-02).

Each step needs a Flyway migration. None is applied by this document; they need the owner's approval and a verified backup first.
