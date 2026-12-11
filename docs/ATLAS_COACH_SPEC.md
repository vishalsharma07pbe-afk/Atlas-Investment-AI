# ATLAS Coach: guide, plan and next best move

Status: draft for owner review, 11 December 2026 IST. Nothing here is implemented. It records the product direction discussed with the owner and maps it to what the repository already has.

Scope of the first release: **mutual funds only**, for a user who knows little about investing. Stock coaching follows later (section 9).

ATLAS remains research-only. It never places orders or moves money.

## 1. Why a coach

Today the user must collect data from several apps, read patterns, decide what matters and predict the next move. Mistakes and regret follow. ATLAS sits in the middle. It reads the situation, explains it in pictures, says what is happening and why, how long it may take, and what the next best move is, always with an honest statement of how sure it is.

## 2. Principles

1. **Calm first.** Start with what is going right. Never open with alarm.
2. **Pictures first, words short, numbers on demand.** One screen answers: how is it doing, is it healthy, what should I do. Detail sits behind "show me more".
3. **One move at a time.** At most one or two suggested moves per review.
4. **"Keep going" and "wait" are real answers.** The coach never invents work to look useful. A weak evidence base produces "keep going and keep watching".
5. **The gentlest move that solves the problem.** Prefer changes to future money over selling existing units.
6. **Every claim has a source and a date.** "What we know" and "what we don't know" are shown separately. AI may summarise evidence. It may not invent it or replace calculations.
7. **Honest uncertainty.** Ranges, not single futures. Confidence is earned from tracked outcomes, never asserted.
8. **Loss alone is not a reason to sell. A lower price alone is not a reason to buy.**
9. **No averaging down for mutual funds.**
10. **Plain language.** No ratios, jargon or acronyms in the first view.

Regulatory note (not legal advice): personalised buy, sell or switch advice to other people in India may fall under SEBI's investment adviser and research analyst rules. For the owner's personal use ATLAS is a research tool. If it is ever offered to other users, obtain legal advice first and re-check this spec.

## 3. The coach loop

1. **Understand.** Goal, when the money is needed, comfort with falls, monthly SIP, emergency cushion. Stored in the existing owner mandate (O01) and extended only as needed.
2. **Diagnose.** For each fund: performance and health. For the portfolio: fit, overlap, sector and category balance.
3. **Decide.** Choose a move from the ladder in section 6.
4. **Explain.** One coach card per fund and one portfolio summary.
5. **Plan.** Show whether the goal is on track and what a change would do.
6. **Follow up.** A calm review rhythm (default every six months) and alerts only for material changes.
7. **Learn.** Freeze each recommendation, track the outcome, and use the record to calibrate confidence.

## 4. The coach card (per fund)

Pictures first. Each element has a plain-language caption.

| Element | What it shows |
|---|---|
| Health tag | Strong, Steady, Watch or Fading, with one plain sentence of reason and the source |
| Report card | Now, 1, 2, 3 and 5 years, each coloured against similar funds (above, in line, below) |
| Growth line | How 10,000 rupees would have grown in this fund against the average of similar funds |
| Bumpiness bar | The worst fall in the period and how long recovery took |
| Consistency strip | How often over rolling periods the fund beat similar funds |
| Why | Root cause in one or two lines, each with a source chip. A separate "we don't know" line when evidence is missing |
| Time frame | How long the situation has lasted and a review date. Never a promised recovery date |
| Next move | One move from the ladder, with its cost, what would change our view and when we look again |
| How sure | Two gauges (section 7) |
| Details | Opens the numbers: returns, drawdown, cost, manager, size, holdings, sources |

## 4a. Simplicity rules (information budget)

The user must never be shown more than they need to act. These rules override any wish to display more data.

1. **Three layers.** Layer 1 "glance" (readable in five seconds): health tag, one picture, one sentence, one next move. Layer 2 "why" (thirty seconds): the picture explained and the reason with its source. Layer 3 "numbers" (for the curious, opened by choice): the full figures. A user can stop at Layer 1 and still act correctly.
2. **First-screen budget per fund:** one health tag, one headline picture, one plain sentence of reason, one next move, two confidence gauges. Nothing else. At most three numbers (money put in, worth today, gain or loss).
3. **Every number comes with a picture or a plain sentence.** A bare number never appears alone.
4. **A data point earns its place only if it can change the move.** If it cannot, it lives in Layer 3.
5. **Portfolio first.** The home screen opens with the whole portfolio in one line and one picture. Funds that need attention come next, at most three at once, ordered by importance. All other funds collapse into "everything else looks fine".
6. **Plain words.** Short sentences (about fifteen words or fewer), no jargon or abbreviations on Layers 1 and 2. A needed term is explained once, in a tap-to-read note.
7. **Colour is never the only signal.** Each status colour is paired with an icon and a word. Use at most three status colours with fixed meaning across the product.
8. **Calm by default.** No flashing, countdowns or alarm wording. Bad news is stated plainly with the next step beside it.
9. **No wall of text.** A text block on Layers 1 and 2 stays under about forty words.

Illustrative first view (example figures only, not a real fund):

```
Example Flexi Cap Fund                         [ Steady ]
You put in ₹1,20,000  ->  worth ₹1,48,000   up ₹28,000

How it did against similar funds
  Now   1 year   2 years   3 years   5 years
   ●      ●        ●         ●         ●
 green = ahead   amber = in line   red = behind

₹10,000 grew to ₹19,400   (similar funds: ₹18,100)
   ▁▂▃▃▄▅▆▇

Why: steady results, same manager for six years.
Next move: keep your SIP going.     Look again: June 2027

How sure are we about the facts:  ■■■■□
What could happen in 5 years:     a range, not a promise
                                              [ Show me more ]
```

## 5. Performance and health

### 5.1 Windows and comparison
- Windows: since last month, 1, 2, 3 and 5 years where history exists. A window without enough history shows "not enough history", never a blank or a guess.
- Comparison group: **similar funds**, meaning the same AMFI category and the same plan and option (Direct Growth against Direct Growth), using official AMFI NAV. The label reads "versus similar funds". It is never called a benchmark.
- Index comparison appears only when authorised, exact, mandate-effective total-return data exists. Today it does not (F03). Category-proxy indices are never shown as the benchmark.
- Include closed and merged funds in the comparison group for historical windows so the picture is not flattered by survivors.
- NAV already reflects ongoing expenses. Returns are not reduced by TER a second time.

### 5.2 Health tag (proposal, thresholds to be set by replay)
The tag uses several signals together, not one number: standing among similar funds across windows, consistency over rolling periods, recent trend against the fund's own record, worst fall, size growth, manager or strategy change, cost and fund-house events. Proposed meaning:
- **Strong:** in line or above on most windows, consistent, no adverse events.
- **Steady:** acceptable, no clear concern.
- **Watch:** one concern, such as a recent slowdown or a manager change.
- **Fading:** lasting weakness across windows with an identified cause.

Judgement rules: no verdict from under one year of data. A move away from a fund needs the concern to persist across two consecutive reviews unless a serious event is documented.

### 5.3 Fund-house and fund events to watch
Manager change, strategy or mandate change, unusually high cash holding, large outflows or inflows, size growth beyond a sensible limit, regulator or exchange orders, fee changes, exit load changes. Each event needs a source and a date. An event never produces a verdict by itself. It raises a Watch and a review.

## 6. The move ladder

The coach chooses the lowest rung that solves the problem.

| # | Move | Applies when | Does not apply when | Extra evidence needed |
|---|---|---|---|---|
| 1 | Keep going | Person, fund and portfolio fit | Any rung below is warranted | None |
| 2 | Raise SIP | Goal projection falls short and budget has room | SIP already strains the budget | Recorded budget or mandate |
| 3 | Lower SIP | SIP strains the budget or cushion is thin | Goal is close and shortfall is large (show the trade-off) | Recorded budget |
| 4 | Pause SIP | Short, stated cash need | Fund is healthy and the pause would break a habit without need | Stated reason |
| 5 | Redirect future SIP | Fund is Watch or Fading, or the portfolio is overweight in a sector or category | Redirect target is not eligible or evidence is thin | Eligible target fund with its own health tag |
| 6 | Stage a lump sum | One-time money to invest | Money needed within the goal horizon's safe window | Mandate and horizon |
| 7 | Switch or reduce | Concern persists across two reviews with a documented cause, or the goal is near and risk is too high | Cost of moving exceeds the likely benefit, or tax and load cannot be estimated | Exit load, tax estimate, alternative's health tag |

Rules for every move: show the cost (exit load, tax where known, stamp duty), the alternative of doing nothing, what would change the view, and the next review date. One or two moves per review. If tax cannot be estimated for a fund, the coach says so and prefers rungs 1 to 6.

Sector and category reallocation (portfolio level): compare current mix against the user's target mix and risk, show overweight and underweight areas, and suggest redirecting future SIP before any sale. Show before and after pictures of the mix for the proposed change.

## 7. Confidence and uncertainty

Two separate gauges, never one invented percentage.
- **How sure we are about the facts:** data freshness, coverage of the portfolio disclosure, identity certainty, number of sources agreeing.
- **How uncertain the outcome is:** shown as a range and a scenario, with the assumptions named.

Confidence labels are enabled only after ATLAS has frozen and tracked enough of its own recommendations to compare with outcomes. Until then the card says "early version: confidence not yet measured."

## 8. Plan

- Goal path: target amount, date, current value, SIP, expected range of outcomes (low, middle, high scenarios), and the gap.
- What-if control: change the SIP or a one-time amount and see the range move. Step-up SIP supported.
- Break-even and recovery maths shown as exact arithmetic (for example, a 40 percent fall needs a 67 percent gain), separate from scenarios.
- Scenario ranges are labelled as scenarios, never as forecasts or promises.

## 9. Later: stocks

Out of scope for the first release. Stock coaching will reuse the card, the confidence gauges and the review rhythm. Averaging rules for stocks need their own spec and caution because adding to a falling holding can compound a mistake. The stock valuation engine must first produce qualified inputs.

## 10. Acceptance criteria

Status values: **Gap**, **Partial**, **Exists** (from my read of the repository, not a test result).

| ID | Criterion | Evidence required | Status |
|---|---|---|---|
| CO-01 | A beginner sees one screen per fund with health tag, report card, growth line, why, next move and two gauges, with no unexplained jargon. | UI test, plain-language review | Gap |
| CO-02 | Report card shows now, 1, 2, 3 and 5 years against similar funds, using official AMFI NAV, same category, plan and option. Short history shows "not enough history". | Known-answer test per window | Gap (1 and 3 year CAGR exist; 2 and 5 year not found) |
| CO-03 | Survivorship is disclosed: for each window, how many similar funds existed at the window start and how many have since closed or merged. Closed funds are counted, never ranked (they have no NAV on the shared end date). Nothing is shown without a valid owner-attested file. | Tests with a valid, stale and invalid file; a fund counted at window start; a fund that closed before the start not counted; a merged fund counted once | Partial (code and tests; no real file) |
| CO-04 | No index comparison is shown without authorised, exact, mandate-effective total-return data. | Test with missing index data | Exists in principle (F03 gates), blocked by publisher |
| CO-05 | Health tag is reproducible from stored inputs and withheld below the minimum history. | Replay test | Gap |
| CO-06 | Fund-house events (manager, mandate, cash, outflow, regulator, fee, load) are detected with source and date and never produce a verdict alone. | Event fixtures per type | Partial (manager and exit load from scheme documents) |
| CO-07 | Root cause lists sources and a separate "we don't know" item. AI-generated text cannot add facts not in cited sources. | Source-binding and injection tests | Gap |
| CO-08 | Move ladder applies the table in section 6, including "does not apply when" conditions. | Rule tests per rung | Partial (SIP continue, pause, redirect replay exists) |
| CO-09 | Raise or lower SIP what-if shows an outcome range and the budget effect. | Known-answer test | Gap (step-up in goal planner exists) |
| CO-10 | Redirect target must itself be eligible with a health tag of Steady or Strong. | Test with a Fading target | Gap |
| CO-11 | Portfolio sector and category map shows overweight and underweight areas with disclosure dates and coverage percentage. Unknown stays unknown. | Look-through test | Partial (equity-only, secondary weights) |
| CO-12 | Any move touching existing units shows exit load and tax, or states that tax cannot yet be estimated and withholds the move. | Test for a fund with no tax rule | Gap (fund tax unsupported) |
| CO-13 | At most two suggested moves per review. A repeat view does not duplicate or escalate a move. | Review test | Gap |
| CO-14 | Each recommendation is frozen with inputs, version and date, and its outcome tracked. | Immutability and tracking test | Partial (prospective validation infrastructure exists) |
| CO-15 | Confidence gauges follow section 7 and the "not yet measured" label shows until calibration data exists. | UI and logic tests | Gap |
| CO-16 | Stale, missing or conflicting evidence yields "keep going and keep watching", never a stronger move. | Fail-closed tests | Partial |
| CO-17 | Private holdings and statements never go to an external AI provider or logs. | Payload and log audit | Partial |
| CO-18 | Plain-language and colour use pass accessibility checks, including colour-blind safe palettes and text equivalents for every graphic. | Accessibility test | Gap |
| CO-19 | Coach output is identical across API, dashboard and alerts for the same inputs. | Parity test | Partial |
| CO-20 | Layer 1 for a fund shows only the items in rule 2 of section 4a (one tag, one picture, one sentence, one move, two gauges, at most three numbers). Extra items fail the test. | UI test that counts elements on Layer 1 | Gap |
| CO-21 | No number appears without a paired picture or plain sentence on Layers 1 and 2. | UI test and content review | Gap |
| CO-22 | Layers 1 and 2 use short sentences and no unexplained jargon. Each needed term has a tap-to-read note. | Automated length and term-list check plus human review | Gap |
| CO-23 | The home screen shows the portfolio in one line and one picture, at most three attention items, and collapses the rest. | UI test with ten funds | Gap |
| CO-24 | Status never relies on colour alone. Each state has an icon and a word, and passes a colour-blind palette check. | Accessibility test | Gap |
| CO-25 | Beginner comprehension: with five people who do not invest, each can say within one minute what is happening, why, and what to do next, using only Layers 1 and 2. A failure means the layout is revised. | Moderated test with a short script and recorded results | Gap |

## 10a. Implementation status (Phase 1 slice, branch feature/atlas-claude-engine)

Evidence level: "Run" means executed on the owner's machine (11 Dec 2026: JDK 21 and Maven, Python 3.12, Node, Testcontainers Postgres). "Not run" means not executed. "Live" would mean run against the running stack with real data; nothing here has been checked live.

| Criterion | What exists | Evidence |
|---|---|---|
| CO-02 | 2y and 5y observed returns (`FundHistoryResearchService.windowCagr`), and a same-category, same-plan, same-option comparison for 1/2/3/5 years (`FundSimilarComparison`, attached as `fund_similar_comparison`). Missing history reads "not enough history". | Run: targeted Maven tests for FundHistoryResearchService (incl. the 2y/5y and cohort-cache tests) and FundSimilarComparison pass against a Testcontainers Postgres. `EXPLAIN ANALYZE` on the largest category: not run (no Postgres with NAV data available). Live: no. |
| CO-05 | Health tag from stored comparison inputs, withheld below 2 comparable periods (`FundCoach`, COACH-1). No "Fading" tag until a documented cause exists. | Run: FundCoachTest (8 tests) passes in Maven. Live: no. |
| CO-08 | Rungs 1 (keep going) and "keep and review" only. Rungs 2 to 7 are not decided by the engine; they need a recorded budget, goal or eligible target fund. | Run: same FundCoachTest. |
| CO-09 | Raise or lower SIP side-by-side under three stated return assumptions (`mutual_fund_sip_whatif.py`, SIP-WHATIF-1). Shows the money effect only; the budget effect needs a recorded budget (open). | Run: Python suite (1,482 tests on Python 3.12) passes, including the SIP what-if tests; the app loads with the route. Live: no. |
| CO-01 (partly) | `FundCoachCard` and `SipWhatIf` components, mounted in the Portfolio Doctor and the fund plan view. | Run: `tsc --noEmit` clean and vitest passes (176 files, 558 tests) with these components rendering in jsdom. Live: no. |
| CO-11 (partly) | `PortfolioMixMap` (new, mounted by one line in the diversification section of the Portfolio Doctor) shows the current mix by fund category as one picture with a text equivalent and one sentence. The industry picture and the numbers sit behind a fold, with the disclosure date and the share of the portfolio that could be placed in an industry; unknown stays "Not classified". No target mix exists, so no overweight or underweight is shown. "Send future SIP money somewhere else" shows before and after as plain arithmetic on recorded values (no growth, nothing sold). Reuses `PortfolioDiversification` and `PortfolioLookThrough` output; no backend change. | Run: known-answer tests for the redirect arithmetic, unknown-category handling, missing industry data, and rendering. Live: no. Overweight and underweight: blocked on a recorded target mix (needs stored owner data, not added). |
| CO-03 | **Code complete, no data.** `fund_closures.py` (FUND-CLOSURES-2) validates an owner-attested `fund-closures.json` and gives per-category, plan and option counts of schemes listed at each window start and absent from today's AMFI listing. A new internal route hands only those counts to the backend. `FundSurvivorship` adds `no_longer_listed_count`, `confirmed_closed_or_merged_count` and `existed_at_start_count` to each window that has a cohort, and the coach card shows one sentence per window inside "See the numbers" (not on the first screen). The wording is "no longer listed"; "closed or merged" appears only for the entries the owner refined to CLOSED or MERGED with a source ("N of them are confirmed closed or merged"). When the file also carries `unplaced_no_longer_listed` (per category and window, schemes that left the listing with no stated plan or option, written by the generator), the same fold adds: "Another N schemes in this category are also no longer listed. AMFI did not say whether they were Direct or Regular, so we can't tell if they're comparable." It shows only when N is above zero and the file is VALID; it is never used in ranking or in the counts above it. `scripts/generate_fund_closures_candidate.py` (manual, needs `--fetch`, not in CI) builds a candidate for the owner to review. `closed_funds_included` stays false and the label is unchanged. No real file exists, so no survivorship line is shown anywhere today. | Run: 24 Python tests in the two closure test files plus the route test (valid, stale, invalid, future, symlink, limits, counted at window start, closed before start not counted, merged counted once, route needs the service token), 9 JUnit tests, 4 vitest tests. Live: no. Open: the owner must review and attest a real file; the generator has run only offline against one real 5-year pair of AMFI files. |
| CO-06 (partly) | **Part 1 built: automatic events.** `FundEvents` (new, one hook line in `PortfolioReviewService` after the existing fund-change step) turns the changes that `PortfolioFundThesisChanges` already finds between consecutive reviews into events of four types: manager, exit load, benchmark, Riskometer. Each event carries the source name and URL, the source document date, the previous document date and the detected-on date, or it is dropped. Events are kept 365 days (the old detector forgets after 7; kept 90 days until 11 Dec 2026, see the owner decisions) and de-duplicated by type, document date and new value. A document with a new date but the same value gives no event. | Run: 11 JUnit tests (each type, no source, no real change, repeat review, 90-day staleness at 30, 89 and 95 days, changed identity, 13 rejected claims, template wording) and a mutation check that the staleness test fails when the limit is loosened. Live: no. |
| CO-06 (part 3) | **Built; no live data.** Age rules: an event raises or holds a Watch for 180 days, stays listed for 365 days (automatic: from detected-on; owner-attested: from effective date), then drops. An exit-load change is a fact only. New type `CASH_HOLDING_HIGH` (`FundCashRule`): pure equity categories from an explicit allow-list (15 category names under both AMFI spellings, "Equity Scheme" and "Equity Schemes", 30 entries; a few combinations do not occur in AMFI files, which is harmless); cash 10% or more AND up 5 points or more versus the previous monthly disclosure, compared in exact decimals; the two disclosures must be 27 to 35 days apart (a missed month gives no event); one disclosure gives none. The previous month comes from a small baseline stored in the existing review snapshot (`fund_cash_baseline`, public disclosure values only, last 3 months). Wording: "The fund held X% of its portfolio in cash on D, up from Y% on D0." | Run: 15 cash tests (each rule, boundaries 10% and +5 points, 9.9 and 4.9, 27/26 and 35/36 days, every listed category plus spacing variants, 14 excluded categories, 8 unknown or missing categories failing closed, single disclosure, invalid data, changed identity, repeat review keeps its first detected-on date, Watch-only and no verdict wording, injected text, a fund already on Watch keeping its reason), age boundaries 179/180/181 and 364/365/366 for automatic, owner and cash events, exit-load-only and mixed cases; mutation checks (changing 10, 5, 27 or 180) fail the tests. Live: no. Limits: the first monthly disclosure only sets a baseline, so a cash event can appear no earlier than the second month ATLAS sees; categories outside the list (including index funds and fund-of-funds) never get one. |
| CO-06 (part 2) | **Loader and use built; no real file exists.** `fund_events.py` (schema `FUND-EVENTS-1`) validates an owner-attested `fund-events.json`: `authorization_attested` true, `attested_on`, up to 500 entries, up to 30 `attested_domains`, stale after 90 days, an invalid or stale file ignored whole with a visible status (`GET /api/v1/intelligence/mutual-funds/event-manifest-status`, counts only). Types: STRATEGY_CHANGE, LARGE_OUTFLOWS, REGULATOR_ORDER, FEE_CHANGE. Each entry names one target (a scheme code or a fund house), an effective date, a source date, a source title and an https source URL on `amfiindia.com`, `portal.amfiindia.com`, `sebi.gov.in` or a domain listed in the file's own `attested_domains` (exact host or dot-boundary subdomain; no wildcards; no userinfo, port, fragment, backslash, percent-encoding or non-ASCII; no news, social or shared-hosting domains). `FundEvents` merges the validated entries into the same Watch-and-review path as the automatic events (a scheme entry matches the held scheme; a fund-house entry matches the holding's AMC name, ignoring case and spacing). No file is created and nothing is stored. | Run: 14 Python loader tests (valid file with all types and both targets, 90-day staleness at the edge, 32 rejected URLs including `sebi.gov.in.evil.example`, `evilsebi.gov.in`, userinfo tricks, http, `javascript:`, uppercase, ports, trailing dot, a homoglyph, `x.com` and a news site; 19 rejected domain lists; 29 invalid structures (plus a future-dated case), oversized, duplicate, NaN, symlink; route needs the service token) and 9 JUnit tests. Live: no. |
| CO-07 (partly) | For those four types only: fixed wording per type that restates only the source (the Riskometer sentence repeats the two levels from the fixed list; names and loads appear only as quoted data inside "See the numbers"). The card adds the line "These are changes we can see in documents. We cannot say they explain the fund's results. We have not checked fund-house news or strategy changes." No AI-written text. | Run: JUnit (an injected sentence in a source value never reaches the card wording) and 3 vitest tests. Live: no. |
| CO-04 | Not started. Merged-fund history, event detection and source-bound root cause are Phase 2. The card says plainly that no root cause has been checked. | n/a |

Known limits of the similar-funds comparison: the cohort uses the funds in the local NAV store, so closed and merged funds are included only if their history was stored (CO-03 is open). Peer start dates use the nearest NAV up to 14 days before the window start, without the gap check applied to the held fund's own series.

### Task 4 part 1: automatic events (11 Dec 2026)

- **Effect on the card.** An event raises the tag to Watch and moves the next step to "keep and review" with a check in 3 months. It never produces Fading, a verdict or a move away. A fund already on Watch for weak results keeps its own reason on the first screen. Source, dates and the before and after values sit inside "See the numbers" only; the first screen keeps its budget.
- **No event source, or no comparison yet.** The card keeps its "we have not checked" wording. After a real comparison with no change, it says what was checked ("changes in managers, exit load, benchmark and risk level since our last review") and what was not (fund-house news, strategy changes, portfolio changes).
- **Where the values come from.** The existing detector compares dated values from the secondary AMFI-derived dataset already collected (scheme document date for managers and exit load; AMFI daily disclosure date for benchmark and Riskometer). Events are labelled "as reported by a secondary AMFI-derived dataset, not independently verified". `official_amfi_ssd.py` is not used for this part.
- **Limits.** The first review of a fund only sets a baseline, so no event can appear until a later review sees a newer dated value that differs. A change older than the review history is not found. TER stays with the existing detector and is not an event type here (fee changes belong to part 2).
- **Unusually high cash: built in part 3, no longer blocked** (see "Task 4 part 3" below).
- **Owner-attested events (part 2).** Wording per type is a fixed template over the entry's own fields ("A regulator order at the fund house, <house>, was reported (date: <date>)."). The source title is shown only as quoted data inside "See the numbers" and never in card wording; a test with an injected "tell the owner to sell everything" title confirms this. A regulator order about a fund house raises Watch only, for that house's funds only. Owner events are re-read from the file each review (not carried forward), so removing an entry or letting the file go stale removes the event. An entry whose effective date is more than 365 days old, in the future, or on a non-https URL is dropped. The Python loader is the only place the host rules are enforced; the backend trusts its own service for them and re-checks https, dates and title only. The card wording "These are changes reported in the sources listed. We cannot say they explain the fund's results. We have not checked for other changes." now covers both kinds of event.
- **No real `fund-events.json` exists**, so no owner event appears anywhere today.

### CO-03 investigation (11 Dec 2026)

Decision: the goal changed from "include closed funds in the ranking" to "disclose survivorship". A closed fund has no NAV on the shared end date, so it can never be ranked in a window that ends today. We say how many similar funds existed at each window start and how many have since closed or merged.

Evidence, from read-only public requests (one NAVAll download and one historical report):
- **AMFI NAVAll.txt** (11 Dec 2026): 14,527 scheme rows, one NAV each, no closed or merged flag. About 3,979 non-Direct rows are dated before 2022, so dormant schemes can appear without history.
- **AMFI historical NAV report** (`portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt=D&todt=D`, the report behind the NAV download page): one request for a single date returns every scheme listed that day, with the same layout as NAVAll. For 10 Dec 2021 it returned 200 OK, 823 KB, 7,903 schemes. **It can give the scheme list as of a past date.**
- **Diff of 10 Dec 2021 against 10 Dec 2026:** 1,577 schemes are no longer listed, and 8,201 are new. Category headers differ in spacing between reports (`( Money Market )` against `(Money Market)`), so they are normalised before matching. Only 2,927 of the 7,903 schemes in 2021 carry an explicit plan and option, which the comparison needs to place a fund in a cohort. Of the schemes that left the listing, only **14 could be placed**. The other **1,563** have no explicit plan or option (mostly close-ended plans) and are counted as "not placeable", never guessed. So the disclosed counts are a floor, and the card says "at least".
- **Not distinguishable:** the reports do not say whether a scheme closed, matured or merged, or where it went. The generator writes `NO_LONGER_LISTED` and leaves `merged_into_code` empty. The owner may refine an entry to `CLOSED` or `MERGED` with a source.
- **api.mfapi.in** (Dec 2026 evidence from the owner: 38,124 schemes listed against 14,527 in NAVAll) is not used here. One earlier request from this environment failed to connect. Survivorship needs listings, not NAV history, so no bulk mfapi.in use is needed.
- The generator runs at most 5 requests (plus up to 3 earlier-weekday retries per window if a report is empty), at least 8 seconds apart, only with `--fetch`, never in CI or on a schedule. The 1, 2 and 3 year snapshots have not been fetched yet; only the 5-year pair was fetched and diffed here.

File format `FUND-CLOSURES-2` (optional `unplaced_no_longer_listed`: category, years, count): `current_listing_date`, `snapshots` (years and date, within 14 days before the window start), entries with `listed_in_years`, up to 5,000 entries, stale after 90 days. Counting rules: a scheme counts for a window only if it was listed in that window's start snapshot and is absent today; a scheme that closed before the window start is not counted for it; each scheme counts once whatever it merged into, and the merge target is never added. Existed at start = funds with a start NAV in the comparison cohort + the closed count. With no valid file, nothing changes and nothing is shown.

**Why only 14 were placed (offline check on the saved 5-year file pair, no new requests).** Of the 1,563 schemes that left the listing and could not be placed, 1,512 (97%) have a blank Plan **and** a blank Option in AMFI's own 2021 report (914 open-ended, 598 close-ended). Their names do not state them either: only 1 of the 1,512 names carries both an explicit plan and option ("... Regular Plan - Growth"), 9 name a plan and 24 mention an option word. A sample of 30 open-ended ones was all of this kind (for example Sundaram Low Duration Fund, IDBI Midcap Fund, Principal Cash Management Fund, L&T Triple Ace Bond Fund, BNP Paribas Large Cap Fund, Tata Banking & PSU Debt Fund): the report gives only the category. Most are schemes merged away when fund houses were taken over. 1,248 other 2021 rows with blank plan and option survive today, so the blank is how AMFI listed that period, not a parsing failure. The other 51 unplaced schemes have an explicit plan but an option the comparison does not use: the long form "IDCW (Income Distribution CUM Capital Withdrawal)" (21), IDCW variants such as monthly, weekly or payout, bonus, institutional, and unclaimed dividend.

Verdict: the parsing is not too strict, and the generator's rules are unchanged: a plan and option count only when AMFI states them in their own columns, using the same mapping as `AmfiFeedService`. Reading them from the scheme name would be guessing, and one name in 1,512 would not change the count. The placed count stays 14. Two follow-ups for the owner to decide: (1) the importer does not map the long IDCW wording either, which leaves about 154 current schemes without an option and therefore out of every comparison cohort; fixing that changes live classification and is not part of CO-03; (2) because category is stated in the header for every scheme, a later change could disclose, exactly, how many schemes left each category with an unknown plan and option ("N more left this category; their plan was not stated"). That needs a design decision and is not built.

**Known gaps, not fixed (CO-03):**
1. **Importer does not map the long IDCW wording.** `AmfiFeedService` accepts only `IDCW` and `IDCW Option`. Today's AMFI file also uses "IDCW (Income Distribution CUM Capital Withdrawal)" for about 154 current schemes. Their `amfi_option` stays empty, so they sit in no comparison cohort, and any held fund of that kind gets no peer comparison. Fixing it changes live classification and needs its own change and replay check.
2. **Closed, matured and merged cannot be told apart.** AMFI listings show only that a scheme was listed on a past date and is absent today. They do not give the reason or the merge target. Entries are `NO_LONGER_LISTED` until the owner confirms `CLOSED` or `MERGED` with a source, and only then does the card say so.

CO-03 now needs the owner to run the generator with `--fetch`, review the candidate, and attest it. Nothing else is missing.

### Task 5 Phase A: move rules proposal (11 Dec 2026)

`docs/ATLAS_COACH_MOVE_RULES.md` proposes decision tables for rungs 1 to 7, the FADING condition, persistence counters and a test plan. Evidence level: written, not built, not run. Rungs 2, 3, 4, 6 stay disabled until the owner answers Q1 and Q2 in that document.

### Task 5 Phase B1: FADING, rung 1 and rung 5 fund path (11 Dec 2026)

Built: `FundMoveRules` (every threshold and every word, in one place, "owner-approved default"), `FundMoveState` (counters in the review snapshot, `move_baseline` per fund, next to `fund_cash_baseline`; no migration), `FundMoves` (FADING, selection, cells 1-A, 1-B, 1-C and 5-A, rung 7 disabled), one hook line in `PortfolioReviewService` after `sip_comparison`, and the card ladder picture and fold text in `FundCoachCard.tsx` (one hook-free CSS block in `style.css`).

Not built, by the owner's scope: rungs 2, 3, 4, 6 and the rung 5 mix path (they need numbers typed in per session; that is B2). Rung 7 exists only as a disabled step with the visible reason "tax cannot be estimated for funds yet".

| Item | Evidence |
|---|---|
| Decision cells 1-A, 1-B (five reasons), 1-C, 5-A; FADING; selection; rung 7 off | Run: `FundMovesTest` (cell id in each test name) |
| Counter rules and fail-closed cases | Run: `FundMoveStateTest` |
| Boundaries T3 74/75/76, T4 219/220/221, T13 50 percent, T14 1/2, T19 2 vs 3, event age 0/179/180/181 | Run, inside those two classes |
| Wording (no sell, buy, switch now; no causal phrases; injected titles and odd names; one sentence) | Run |
| Snapshot holds only counters, dates, scheme codes and rung numbers | Run (asserted on `move_baseline` and `last_moves`) |
| Card ladder, fold text, FADING tag | Run: vitest `FundCoachCard.test.tsx` |
| Live stack, browser view, real owner data | Not run |

Mutation checks (constant changed by one unit, or `>=` flipped; the named tests must fail). All were killed:

| Mutation | Result |
|---|---|
| T3 75 to 76 and to 74; `>=` to `>` on the gap | killed |
| T4 220 to 221 and to 219; `>` to `>=` on the age | killed |
| T14 2 to 1 and to 3; `<` to `<=` | killed |
| FADING reviews 2 to 1 and to 3; `>=` to `>` | killed |
| T13 50 to 51 and to 49 | killed |
| T19 2 to 3 and to 1; cap off by one | killed |
| Event age 180 to 181 and to 179; `<=` to `<`; `>=0` to `>0` (a first mutation of `>=0` survived until an age-0 row was added) | killed |
| Counter cap 9 to 8; review months 3 to 4; `amount<=0` to `<0` | killed |

Counter clarification (11 Dec 2026, owner decision): a review with no usable comparison (Too early, missing or unknown tag, a card without a compared period) leaves the counter, its dates and `last_seen_on` untouched; only Strong or Steady resets it to 0. Evidence: Run, `FundMovesTest` (seven spoiled-card cases, reset only on Strong or Steady, a Too-early review between two Watch reviews keeps the chain, no prior writes nothing, stale still restarts). Mutation check: treating Too early as a resetting review, ignoring the compared-period test, writing a counter when none existed, and advancing `last_seen_on` were each killed.

Known gaps, not fixed: the move list is not yet compared with the previous review (`last_moves` is stored but not yet used); a fund name taken from AMFI or a SIP record is cleaned to plain letters and digits but its words are not otherwise checked; a Strong or Steady review resets the counter, as the owner decided (a review with no usable comparison no longer does); the counter needs two reviews at least 75 days apart, so FADING cannot appear in the first months after this ships.

### Task 5 Phase B2: session "What if" panel, rungs 2, 3, 4, 6 and the rung 5 mix path (11 Dec 2026)

Built: `intelligence/app/coach_session_moves.py` and its route (new logic in new files; one route hook in `main.py`), a public `fund_moves.funds` list and `stamp_duty_percent` in the review snapshot (public values already in the review), `coachSession.ts` and `CoachWhatIf.tsx` (the labelled "What if" panel; numbers live in React state only), three hook lines in `PortfolioDoctor.tsx`, and a crowded-out note on fund cards. The same ladder picture is reused. Details and the cells added for uncovered cases are in `ATLAS_COACH_MOVE_RULES.md` (B2 notes).

| Item | Evidence |
|---|---|
| Cells 2-A to 2-G, 3-A to 3-E, 4-A to 4-E, 5-B, 5-C, 5-E to 5-H, 6-A to 6-F | Run: `test_coach_session_moves.py` (one row per cell) |
| Boundaries T5 9.99/10/10.01, T6 80 percent, T7 6 months, T8 35/36/37, T9 3996/4000/4003/4004, T10 5/6/7, T11 12 and 12 months + 1 day, T12 4.9/5, T13 50 percent, T15 36 months less a day, T16 six parts, T19 two vs three | Run |
| Missing input disables the rung with "Add your numbers to see this."; no default is used | Run (every input blanked in turn) |
| Nothing stored or logged: no file write, no sqlite, no log line (uvicorn, fastapi, starlette, app), no stdout, module has no logging, sqlite, file or network code; browser: no storage write, no cookie, no console call, one POST | Run (Python and vitest) |
| Only held funds named; loss alone is not an input; rung 7 off; wording bans; one-sentence headlines | Run |
| Counter clarification (earlier commit), `fund_moves.funds` | Run: `FundMovesTest` |
| Panel and card text, before and after mix pictures inside the fold | Run: vitest |
| Running service, browser, real owner data | Not run |

Mutation checks on `coach_session_moves.py`: each of T5, T6, T7, T8, T9, T10, T11, T12, T13, T15, T16 and T19 changed by one unit in both directions, plus Rs 500 rounding (to 100 and 1000), the mix tolerance (0.4 and 0.6), the cash date age (6 and 8), and the flips `<` to `<=` or `>` to `>=` on T5 (rungs 2 and 3), T6 (rungs 2 and 3), T7 (rungs 2 and 3), T8, spare cash against the need, the 12-month window, the 5-point gap, the 36-month safe window, cash after the lump against the reserve, the mix sum, the goal range, rounding that ignores the caps and pause months off by one. All 52 were killed.

Known gaps, not fixed: the typed goal does not include money you already hold for it, so the shortfall can look larger than it is (the panel says so); the cap of two moves is shared across cards and the panel only while the panel is open; fund names are limited to plain characters but not otherwise screened; nothing was seen in a running stack or browser; no Playwright or screen check.

### Task 5 follow-up fixes and Task 6 notes (11 Dec 2026)

**Goal arithmetic and rung 6 fallback (owner decisions of 11 Dec 2026, see the rules document).** Exact months replace whole years, "already set aside" is an optional session-only input, rung 2 reads "too soon for a SIP to help" under 12 months, and rung 6 without a target mix picks the smallest held Strong or Steady fund. Evidence: Run (`test_coach_session_moves.py`: exact months against a month-by-month simulation and against `goal_plan` for 12, 24, 36, 60 and 120 months with and without money set aside; 11, 12, 480 and 481 months; weight ties and missing weights; the no-persistence test now also carries the set-aside amount; `FundMovesTest` for the public weight). Mutation checks, all killed except one equivalent mutant: minimum months 12 to 11 and 13, maximum 480 to 479 and 481, both flips, rung 3 ignoring near goals, set-aside ignored, whole years again, largest weight, tie to the higher code, unweighted fund allowed, weight range ignored. The mutant "past date allowed" survives because a past date gives fewer than 1 month and is refused by the next test anyway; the two guards overlap. `goal_plan` finds its required SIP through a projection rounded to cents, so its figure can differ from the exact smallest whole rupee by a few rupees; the panel uses the exact one.

**Note, no code change: expense ratio is counted twice.** `mutual_fund_recommendations.py` penalises expense ratio in `_top_score` at line 154 (passive funds, 10 points per percentage point) and line 160 (active funds, a 5 percent weight on a cost score). NAV is already published net of the expense ratio (section 5.1), so the penalty counts the cost a second time. Not changed here; the owner should decide whether to remove it or to keep it as a fee preference shown apart from performance.

**Where the card text lives (to add a translation later).** Not yet one file per layer. English text is in:
- Backend, moves and ladder: `FundMoveRules.java` (all of it). Health tag and next-step wording: inline in `FundCoach.java`. Event templates (automatic, cash and owner-attested) and caveats: constants and methods in `FundEvents.java`. Survivorship wording is passed to the card by `FundSurvivorship.java` and rendered in `FundCoachCard.tsx`.
- Python, session moves: `intelligence/app/coach_session_moves.py` (all of it, top of file).
- Frontend: `FundCoachCard.tsx` (a `TEXT` object plus some inline labels such as "Next step", "Facts behind this" and the band names), `CoachWhatIf.tsx` (a `TEXT` object), `PortfolioMixMap.tsx` (inline).
Moving `FundCoach` and `FundEvents` text into `FundMoveRules`-style constants, and the inline card labels into `TEXT`, is a small refactor and the step before a second language. It was not done here.

**Acceptance matrix.** `docs/ATLAS_ACCEPTANCE_MATRIX.md` has no coach rows, and none of this work was checked against its rows, so it was not edited.

**CO-20 first-view test (11 Dec 2026).** `coachFirstView.test.tsx` renders `FundCoachCard` for Strong, Steady, Watch, Fading and Too early, each with and without a move and with and without events, plus a crowded-out move, and `CoachWhatIf` before an answer, with no moves, one move, two moves with a crowded-out one, a mix move and an error. "First view" is everything outside `<details>`. The limits are one constant, `FIRST_VIEW_LIMITS` in `coachFirstView.ts`: 1 tag, 1 headline sentence, 1 picture (period bars or ladder), 1 next-step sentence, 1 date, no table, no `%` or `₹`, at most 8 text lines (text blocks outside the picture). A pin test fixes those values.

Cards fixed because they broke the limit (the test was not loosened):
- The step ladder is now inside "See the numbers" on a fund card, so the first view has one picture (the period bars). In the What if panel the ladder is the one picture.
- A Fading headline no longer carries the event date (the sentence now reads "The fund's manager change was reported, and the fund has also been behind similar funds across two reviews."). The date stays in the numbers and the sources. The first view holds one date, the next check.
- The What if panel shows its form behind a closed "Type your numbers" fold with one privacy sentence in front; only the top step shows in the first view and a second step sits behind "Another step to look at".

Mutation checks, all killed: pictures 1 to 2, dates 1 to 2, text lines 8 to 9, tables 0 to 1, signs 0 to 1, tags 1 to 2 (the pin test fails), and removing the `<details>` around the card's numbers, the panel's form and the panel's numbers (the first-view limits fail). Evidence: Run (jsdom, vitest 613 tests, `tsc` clean, `Fund*Test` Maven classes pass). Not run: a real browser or a human reading of the layout. This covers Layer 1 only; CO-21 to CO-23 are separate.

**CO-23 home screen (11 Dec 2026).** `CoachHome.tsx` (logic in `homeAttention.ts`) sits at the top of the Portfolio Doctor for mutual funds: one sentence ("Of your N funds: …"), one picture (a stacked bar, each segment a symbol, a word and a count), at most three attention items (FADING, then Watch with a sourced event, then Watch, then any fund with a move; ties by larger holding), each a button that opens that fund's card, and every fund under one "See all N funds" fold. With no attention items it shows only "Everything looks steady across your N funds." Limits are one constant, `HOME_FIRST_VIEW_LIMITS` in `coachFirstView.ts` (1 sentence, 1 picture, 3 items, no table, no `%` or `₹`, 5 text lines), measured with the CO-20 machinery. Tests (`CoachHome.test.tsx`, 9): ten mixed funds, no attention items, a move versus an event-only fund, ordering, fold, opening a card, symbol and word per segment, stocks and cardless funds ignored. Mutation checks, all killed: item limit 3 to 4, sentences 1 to 2, pictures 1 to 2, text lines 5 to 9, removing the `<details>` fold. The FADING symbol changed from ◆ to ▼ so it differs from Watch. Evidence: Run (jsdom). Not run: a real browser.

**CO-01 growth line (11 Dec 2026).** `FundGrowthLine` (new, pure) builds a public-values-only series from NAV rows: indexed to 100 at the start of the longest available window up to 5 years, one point a week (every 7 days from the start, plus the latest NAV date), and the same indexing of the similar-funds median when at least 4 similar funds (`MINIMUM_COHORT` minus the held fund) cover the same weeks. Every point is the latest real NAV on or before its date; a gap over 14 days, a stale last NAV (over 7 days old) or under 364 days of history gives "Not enough history yet", never an estimate. Without enough similar funds the median is left out and the payload says so. `FundHistoryResearchService.growthLine` reads public NAV rows only (the fund, and at most 60 same-category, same-plan, same-option funds sampled one lookup a week); `PortfolioThesisService` hooks it in and `FundCoach` puts it on the card as `growth_line`. The card draws it in `GrowthLine.tsx` inside "See the numbers" only, labelled "Past results only". `ObservationChart` was not reused because it keeps only the last 30 points of one series, so a two-line picture needed its own small SVG, in the same chart style. Tests: `FundGrowthLineTest` (12: indexing to 100, 5-year cap, weekly count, real-values-only, gap and short-history boundaries 14/15 days and 363/364 days, stale and future series, median with 4 peers, too few peers, peers with gaps, no private keys, card attachment, service reads no holding data) and `GrowthLine.test.tsx` (7, including CO-20 limits unchanged). Mutation checks, all killed: 5 years to 6, gap 14 to 13 and to 15, step 7 to 8, minimum span 364 to 300 and to 365, minimum peers off by one both ways, dropping the end point, shifting every value, stale limit 7 to 30, and moving the picture out of the fold. Evidence: Run (unit and jsdom). Not run: the SQL against a real database (mocked), a real browser. The 60-peer cap means the median is of up to 60 similar funds, not every one.

**CO-21 and CO-22 plain language (11 Dec 2026).** Layers 1 and 2 mean everything outside a `<details>` fold, on the fund card (every tag, with and without a move and events), the home summary and the What if panel (before and after each kind of answer). `coachLanguage.ts` holds the checks and one named constant each: `MAX_SENTENCE_WORDS` (20), `TERMS` (similar funds, Riskometer, exit load, benchmark, SIP, category, no longer listed) and `JARGON` (words with no note, such as NAV, CAGR, median, peer, cohort, rung, stamp duty, which may not appear). `CoachTerms.tsx` adds one native `<details>` "What these words mean" per card or panel, with a short beginner note for each term that the visible text uses (notes in `TERM_NOTES`, no advice). `coachLanguage.test.tsx` (29 tests) checks: every sentence at most 20 words, no jargon, every term shown has its note, no bare number line, every picture has a text alternative, and the notes themselves are plain and give no advice. A pin test fixes the limit and the term list. Wording fixed, not the test: the step 5 sentences in `FundMoveRules` and `coach_session_moves.py` were over 20 words and are now one shorter sentence ("Part of your monthly SIP from A could go to B, a fund you hold."; the mix version ends "to balance your mix."), and the notes for exit load and Riskometer lost words the test caught. Mutation checks, all killed: limit 20 to 25, dropping a term, removing the notes from the card and from the panel, jargon in a period line, a picture without words, a stray number, advice in a note, and a word-count error. A first run showed the checker itself missed text where two spans touched ("1 yearNAV"); the walker now puts a space at every element edge. Evidence: Run (jsdom). The check covers fixture text with short fund names, so a very long real fund name can still push one sentence past 20 words. Not done: a human review of the wording, and the Riskometer is described but no card shows it yet.

**CO-24 accessibility (11 Dec 2026).** `coachAccessibility.test.tsx` (24 tests) and `colourCheck.ts`. Symbol and word: every tag has its own symbol and its own word (FADING changed from ◆ to ▼ because it shared ◆ with Watch); every home bar segment reads symbol, word and count; every ladder step now shows its number, a state symbol (● you are here, – not now, ? needs your numbers, × off) and a hidden sentence with the step name and state word, so state is no longer carried by shading alone. Colour: the check reads the palette from `style.css` and runs every pair of the five states through protanopia, deuteranopia and tritanopia (Machado 2009, CIE76 distance in Lab). Limits are named constants: `MIN_DELTA_E` 20 and `MIN_CONTRAST` 4.5 against the page background, for the dark theme, the light theme and the system light preference. **The first run found a real fault:** Strong and Steady used the same colour (`--accent`). The palette is now one set of `--coach-*` variables per theme (dark: #5aa9ff, #f5f7ff, #ffb000, #ff6b6b, #8190aa; light: #2a5caa, #10152a, #9a5b00, #9b2226, #6b6b6b), the smallest distance is 29 (dark) and 21 (light), and a rule test fails if a raw colour comes back. Names and keyboard: every button, link, input, select and summary on the card, home summary, What if panel (before and after an answer), notes and growth line has a computed accessible name and is in the tab order, with no positive tab index and no clickable div. Mutation checks, all killed: dark Strong equal to Steady, light Watch equal to Fading, a state colour too faint, a raw colour in a rule, Fading sharing Watch's symbol, two ladder states sharing a symbol, the ladder words dropped, a bar segment without its symbol, an item out of the tab order, an item with no name, the distance threshold relaxed, and the deuteranopia simulation skipped. Evidence: Run (jsdom and computed colours). Not run: a real screen reader, a real browser, the colours on the real panel (the check uses the page background, not the translucent panel on top of it), or a person with colour blindness.

**Final status of the coach criteria.** "Run" means executed tests on the owner's machine; nothing was seen in a running stack or browser, so no row is "live".

| ID | Status | Evidence |
|---|---|---|
| CO-01 | partly | Run: tests. Tag, picture, why, next step and facts gauge exist; growth line built (`FundGrowthLineTest`, `GrowthLine.test.tsx`, mutation-checked, unit and jsdom only); no plain-language review |
| CO-02 | built | Run: known-answer tests for 1, 2, 3 and 5 years |
| CO-03 | blocked | Run: loader and card tests. Needs the owner-attested `fund-closures.json` |
| CO-04 | blocked | Not run. No licensed index data |
| CO-05 | partly | Run: tag from stored inputs, counters. No replay test |
| CO-06 | partly | Run: manager, benchmark, Riskometer, exit load, cash; owner-attested types need a real file |
| CO-07 | partly | Run: fixed templates and injection tests. No AI root cause by design |
| CO-08 | partly | Run: rungs 1 to 6 built; rung 7 off |
| CO-09 | partly | Run: existing SIP what-if and session raise or lower. No outcome range on the session steps |
| CO-10 | built | Run: only a held Strong or Steady fund is ever a target |
| CO-11 | partly | Run: category and sector map; overweight and underweight only against a typed target mix |
| CO-12 | built | Run: moves that sell are withheld (rung 7 off); no fund tax estimate exists |
| CO-13 | partly | Run: at most two moves. `last_moves` is stored but not yet used to stop repeats |
| CO-14 | not started | Prospective-validation infrastructure exists; coach moves are not frozen |
| CO-15 | partly | Run: facts level and "not yet measured" text; no calibration |
| CO-16 | partly | Run: fail-closed counters, missing input and 1-C cases |
| CO-17 | partly | Run: session numbers are not stored or logged; no external AI call in the coach; no full payload and log audit |
| CO-18 | not started | |
| CO-19 | partly | Run: dashboard and API share one snapshot; alerts do not use it |
| CO-20 | built | Run: `coachFirstView.test.tsx` counts first-view items per state; mutation-checked. Fund card and What if panel only; the home screen is CO-23 |
| CO-21 | built | Run: `coachLanguage.test.tsx` bare-number and picture-words checks on card, home and What if panel; mutation-checked; jsdom only |
| CO-22 | partly | Run: 20-word limit, term list, jargon list and tap-to-read notes tested; no human wording review yet; fixtures use short fund names |
| CO-23 | built | Run: `CoachHome.test.tsx`; mutation-checked. jsdom only, no browser |
| CO-24 | built | Run: `coachAccessibility.test.tsx` symbol and word per state, colour-blind palette check (fixed a Strong and Steady colour clash), accessible names and tab order; mutation-checked. jsdom and computed colours only; no screen reader or real browser |
| CO-25 | not started | Needs five people |

Count after the 11 Dec 2026 work (25 rows): **7 built** (CO-02, 10, 12, 20, 21, 23, 24), **13 partly** (CO-01, 05, 06, 07, 08, 09, 11, 13, 15, 16, 17, 19, 22), **2 blocked** (CO-03, 04) and **3 not started** (CO-14, 18, 25). No row is "live": nothing was seen in a running stack or browser.

## 11. Dependencies and blockers

- **Holding identity and folio (MFH-01, MFH-06):** the coach needs exact plan and option per holding. See `ATLAS_MF_PORTFOLIO_REVIEW_AND_ACCEPTANCE.md`.
- **Five years of official AMFI NAV history** loaded and kept current for held and comparison funds.
- **Fund tax and tiered exit loads (MFH-08, MFH-09)** before any move that sells units.
- **Official fund portfolio disclosure** for sector and debt look-through (MFH-11).
- **Event sources** for fund-house events (regulator orders, outflows, cash holding).
- **Index total-return access (F03):** externally blocked. The coach uses similar funds meanwhile.
- **Fund categories beyond the current ten (MFH-10).**

## 12. Phasing

1. **Phase 1, deterministic coach.** Performance windows against similar funds, report card and growth line, bumpiness, SIP what-if, portfolio sector and category map, coach card, "keep going" logic. No new external sources.
2. **Phase 2, health and root cause.** Consistency, health tag, fund-house event watch, sourced root cause, move ladder rungs 5 to 6.
3. **Phase 3, selling moves.** Fund tax, tiered exit loads, rung 7.
4. **Phase 4, calibration and stocks.** Confidence from tracked outcomes, then the stock coach.

## 13. Decisions needed from the owner

1. Approve the principles in section 2, especially "no averaging for funds" and "future SIP before selling".
2. Confirm windows (now, 1, 2, 3, 5 years) and comparison against similar funds.
3. Name the fund categories you hold, so Phase 1 covers them.
4. Review cadence: default six months?
5. Who reviews and approves the health-tag thresholds before they are used.
6. Whether any other person will ever use ATLAS, which triggers the regulatory check in section 2.
7. Language: English only at first, or English and Hindi from the start. Plain-language rules in section 4a need to be written and tested for each language.
8. Who the five beginner testers will be for the comprehension test (CO-25).

### Owner decisions recorded (11 Dec 2026)

| Item | Decision | Effect |
|---|---|---|
| 3. Fund categories | All fund categories are supported. | No category is excluded from Phase 1. |
| 7. Language | Card language is English only. All card text stays in one place so a translation can be added later. | Hindi is not built. Task 6 needs no Hindi work. |
| Approved fund-event hosts (for `fund-events.json`, Task 4) | `amfiindia.com`, `portal.amfiindia.com`, `sebi.gov.in`, and the official domain of each fund house the owner holds. Each fund-house domain is attested individually. | A fund-house domain is not approved until the owner attests it. No wildcard or sibling domains. |
| Event sources not allowed | No news and no social media sources. | An event with only such a source is rejected. |

#### Task 4 part 3 decisions (11 Dec 2026)

| Item | Decision | Effect |
|---|---|---|
| Event ages | Owner-attested events stay visible in "See the numbers" for 12 months (dropped after 365 days). An event raises or holds a Watch only while it is 180 days old or less; older events are shown as history with no tag change. The same 180-day rule applies to automatic events, measured from their detected-on date. | 180 days counts as recent; 181 days is history. 365 days is still shown; 366 days is dropped. Owner events are measured from their effective date. Automatic events are now kept 365 days instead of 90. |
| Exit-load-only change | Shown as a fact in "See the numbers" with its source and date. It does not change the tag or the next step. Manager, benchmark and Riskometer changes still raise Watch. | `EXIT_LOAD_CHANGE` is the only type that never raises Watch. |
| Unusually high cash (`CASH_HOLDING_HIGH`) | From the monthly portfolio disclosure (Cash share with its date). Pure equity categories only, by an explicit list; anything unlisted fails closed. Triggers only when both hold: cash is 10% or more, and it rose 5 percentage points or more on the fund's previous monthly disclosure. Needs two consecutive dated disclosures. A fact with source and date; Watch and review only. Thresholds are "owner-approved default" constants in one place. | The two numbers and the category list live in `FundCashRule.java` only. |

#### Task 5 decisions (11 Dec 2026)

The full list is in `docs/ATLAS_COACH_MOVE_RULES.md` section 13. In short: budget, goal and similar inputs are session-only (no migration); rung 7 is off at launch because fund tax cannot be estimated yet; no fallback category cap; a redirect goes only to a held fund in the same category; two counted reviews are at least 75 days apart before any redirect or FADING; a goal within 36 months stops new equity money and is the only goal path to reducing equity.

| Item | Decision | Effect |
|---|---|---|
| 4. Review cadence | 6 months; 3 months while a fund is on Watch. | Matches the existing card dates. |
| 5. Who approves health-tag and move thresholds | The owner. | Each threshold is a named constant labelled "owner-approved default". |

Still open: items 1 and 2 (approve the principles; confirm windows and similar-fund comparison), 6 (any other person using ATLAS triggers the regulatory check before they do) and 8 (five beginner testers).
