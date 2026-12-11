# ATLAS Coach: build prompt for Claude Code

How to use: open Claude Code in this repo on branch `feature/atlas-claude-engine` and say:
"Read docs/ATLAS_COACH_BUILD_PROMPT.md and carry it out, starting with Task 1."
Suggested model: Sonnet 5.5 at medium effort for Tasks 1, 2, 3 and 6. Use a stronger model or higher effort for Task 4 (source-bound text) and Task 5 (move rules). Any database migration needs the owner's approval first.

---

You are continuing work on ATLAS Investment AI (research-only Indian equities and mutual-fund intelligence engine).

## Branch and rules
- Work on `feature/atlas-claude-engine`. Check it out and `git pull`. Never force-push. Never merge into `main`. Never commit `.env`, credentials or private data. Open a pull request to `main` only after Task 1 passes, and leave it unmerged for the owner.
- Read first: `AGENTS.md` (binding: research-only, no orders or money movement, no fabricated evidence, never weaken gates, no private portfolio data to external AI, no paid-provider calls, loss alone is never a reason to sell), then `docs/ATLAS_COACH_SPEC.md` (sections 2, 4a, 5, 6, 7, 10, 10a, 13), then `docs/ATLAS_MF_PORTFOLIO_REVIEW_AND_ACCEPTANCE.md`.
- Product intent: ATLAS is a coach for mutual-fund holders. Per fund: a plain-language health tag, how it compares with similar funds, the root cause, a next best move and a confidence note, in text and pictures with numbers one tap away. Research and education, not personalised investment advice.

## What was built (Phase 1 slice)
Only the Python SIP what-if tests and the pure-logic Java classes were run in the sandbox. Everything else is syntax-checked only.
- `backend/trading-core/src/main/java/com/trading/market/FundHistoryResearchService.java`: `windowCagr` (2y, 5y added to `metrics()`), `holdingEvidence` reads 1900 days, `similarFunds(schemeCode)` (one SQL with LATERAL joins) with a 30-minute per-cohort cache.
- `.../market/FundSimilarComparison.java` (+test), `.../market/FundCoach.java` (+test, COACH-1).
- `.../market/PortfolioThesisService.java`: attaches `fund_similar_comparison` and `coach_card` to each MUTUAL_FUND holding.
- `intelligence/app/mutual_fund_sip_whatif.py` (+tests), route `POST /api/v1/intelligence/mutual-funds/sip-what-if` in `main.py`.
- `frontend/trading-dashboard/src/FundCoachCard.tsx`, `SipWhatIf.tsx` (+tests), mounted in `PortfolioDoctor.tsx` and `MutualFundHoldings.tsx`; styles appended to `style.css`.

## Task 1: verify and fix (first)
Run and fix every failure at its cause, never by weakening a test or gate:
- Backend: `cd backend/trading-core && mvn -q test` (targeted: FundHistoryResearchServiceTest, FundSimilarComparisonTest, FundCoachTest, PortfolioThesisServiceTest, InternalFundResearchControllerTest; then the full suite).
- Python: `cd intelligence && python -m unittest discover -s tests -v`.
- Frontend: `cd frontend/trading-dashboard && npm ci && npx tsc --noEmit && npx vitest run`.
Check specifically:
- a) `similarFunds` SQL: placeholder order (today, today, category, plan, option), `::date` casts, and `EXPLAIN ANALYZE` on real Postgres for the largest category. The cohort cache (30 minutes, per category/plan/option/day) is new: confirm `similarFundsReadsEachCohortOnceForManyHeldFunds` passes. If the first query is still slow, push the work into SQL or precompute once a day.
- b) `twoAndFiveYearReturnsAreObservedOrNull` passes. Existing 1y and 3y numbers and the NEEDS_HISTORY gate are unchanged.
- c) FundCoachCard and SipWhatIf render in jsdom; existing PortfolioDoctor and MutualFundHoldings tests still pass.
Then run `scripts/local_research_acceptance.py` as AGENTS.md describes and report the real output. Commit fixes in small commits and push.

## Task 2: sector and category map (reuse, do not rebuild)
Reuse `PortfolioLookThrough.java`, `portfolio_concentration.py`, `PortfolioConcentration.tsx`. Show the current mix by fund category and sector across the owner's funds. Overweight and underweight against a target mix only once the owner has set one; until then show the current mix only. Show before and after for "redirect future SIP". One picture first, numbers behind a fold (spec section 4a).

## Task 3: closed and merged funds (CO-03)
Today the similar-funds comparison says, in its notice and in `closed_funds_included:false`, that closed and merged funds are not included. Keep that label until real data replaces it. Steps:
1. Investigate, with evidence, whether the free sources already used (AMFI NAV files, the history provider in `AmfiFeedService`, AMFI scheme master) list discontinued schemes and their old NAV history. Do not assume. Record the finding in the spec.
2. If they do, include those schemes in the cohort for the windows they cover (their history stops at the merge date, so they count only for windows ending on the shared official date when they still existed; define this rule in a test and in the spec, and keep the same-end-date rule).
3. If they do not, add an owner-attested file following the existing `amfi-ter-crosswalk.json` pattern in `official_amfi_ter.py`: `data/.../fund-closures.json` with scheme code, category, plan, option, closed or merged-into code, effective date, source URL and title, attested-on date, at most N entries, stale after 90 days, invalid file ignored with a visible status. NAV history for closed schemes then comes only from sources the repo already permits. If history cannot be obtained, leave the label in place and mark CO-03 BLOCKED with the exact missing input.
Never scrape unapproved sites, and never fill a gap with an estimate.

## Task 4: fund-house events and root cause (CO-06, CO-07)  (use a stronger model or higher effort)
Reuse `PortfolioFundThesisChanges.java` (manager and exit-load changes from scheme documents). Add event types only where a dated source exists:
1. Automatic, from documents the repo already collects: compare consecutive scheme documents (AMFI SSD) for manager, exit load, benchmark and Riskometer changes; use monthly portfolio disclosure already parsed for unusually high cash holding. Each event stores source document, source date and detected-on date.
2. Owner-attested, for what cannot be automated (strategy or mandate change, large outflows, regulator orders, fee changes): `fund-events.json` using the same attested-manifest pattern: scheme code or fund house, event type from a fixed list, effective date, source URL on an owner-approved host list, source title, attested-on date, at most 500 entries, stale after 90 days, invalid file ignored with a visible status.
Rules:
- Every event needs a source and a date. An event raises a Watch and a review; it never produces a verdict alone.
- Root-cause text may only restate facts in the cited sources. If any AI-written wording is used, it must be source-bound, receive no private portfolio data, and have injection and unsupported-claim tests. Prefer fixed templates per event type.
- Keep the card's "we have not checked" wording when no event source exists.
- No "Fading" tag without an event with a documented cause. A move away from a fund needs the concern to persist across two consecutive reviews (spec 5.2).
- If a needed source is unavailable within the allowlist and free providers, mark that event type BLOCKED in the spec instead of approximating.

## Task 5: move ladder rungs 2 to 7 (CO-08, CO-09)
Implement only the rules in spec section 6, with every "does not apply when" condition tested. Rungs needing a recorded budget, goal or eligible target fund stay disabled until that input exists. Do NOT add a database migration or new stored owner data without the owner's approval and a verified backup: write the proposed migration under `docs/` for review and stop. Show cost (exit load, stamp duty, tax where known) and the "do nothing" alternative for every move. If tax cannot be estimated for a fund, prefer rungs 1 to 6 and say so. Never say sell because of a loss.

## Task 6: small items
- Hindi text only if the owner confirms; keep all card text in one place so it can be translated.
- Flag, do not change: `mutual_fund_recommendations.py` lines ~154 and ~160 penalise expense ratio although NAV is already net of it (spec 5.1). Note it in the docs.
- Update spec section 10a with exact evidence levels after each task. Update `docs/ATLAS_ACCEPTANCE_MATRIX.md` only for rows you actually verified.

## Quality rules
Reuse and modify before rebuilding. Plain language a beginner can follow. No fabricated numbers, scenarios, sources or confidence figures; missing data is shown as missing. Do not weaken auth, privacy or investment-qualification gates; keep `qualified:false` where it applies. Small cohesive commits; after each task run the tests, push, and note the result.

## Report back
What passed and failed (with command output summaries), what changed, what is still open, and the owner decisions needed: fund categories held, language, review cadence, who approves health-tag thresholds, beginner testers, and approved source hosts for `fund-events.json`.
