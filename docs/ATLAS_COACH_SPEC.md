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
| CO-03 | Comparison group includes closed and merged funds for past windows. | Fixture with a merged fund | Gap |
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

Evidence level: "Run here" means executed in the build sandbox. "Not run" means written and syntax checked only; it needs the owner's machine or hosted CI.

| Criterion | What exists | Evidence |
|---|---|---|
| CO-02 | 2y and 5y observed returns (`FundHistoryResearchService.windowCagr`), and a same-category, same-plan, same-option comparison for 1/2/3/5 years (`FundSimilarComparison`, attached as `fund_similar_comparison`). Missing history reads "not enough history". | Comparison logic and its 6 tests: run here with stand-in JUnit. SQL query and `windowCagr` JUnit test: not run. |
| CO-05 | Health tag from stored comparison inputs, withheld below 2 comparable periods (`FundCoach`, COACH-1). No "Fading" tag until a documented cause exists. | 8 tests run here with stand-in JUnit. |
| CO-08 | Rungs 1 (keep going) and "keep and review" only. Rungs 2 to 7 are not decided by the engine; they need a recorded budget, goal or eligible target fund. | Same 8 tests. |
| CO-09 | Raise or lower SIP side-by-side under three stated return assumptions (`mutual_fund_sip_whatif.py`, SIP-WHATIF-1). Shows the money effect only; the budget effect needs a recorded budget (open). | 5 new tests plus 4 existing planning tests: run here with the real runner, all pass. Route itself: not run. |
| CO-01 (partly) | `FundCoachCard` and `SipWhatIf` components, mounted in the Portfolio Doctor and the fund plan view. | Syntax checked only. vitest and type check not run. |
| CO-03, CO-04, CO-06, CO-07 | Not started. Merged-fund history, event detection and source-bound root cause are Phase 2. The card says plainly that no root cause has been checked. | n/a |

Known limits of the similar-funds comparison: the cohort uses the funds in the local NAV store, so closed and merged funds are included only if their history was stored (CO-03 is open). Peer start dates use the nearest NAV up to 14 days before the window start, without the gap check applied to the held fund's own series.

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
