# ATLAS Coach: move rules (Task 5, Phase A proposal)

Status: **owner decisions recorded 11 December 2026 IST (section 13). Nothing here is built yet.** No code, migration or data file accompanies this document. Phase B1 may start; B2 follows after B1 is reviewed. Where this document and section 13 differ, section 13 wins.

Labels used below:
- **SPEC** = already in `ATLAS_COACH_SPEC.md` or an owner decision recorded there.
- **EXISTING** = implemented today.
- **PROPOSED (Tn)** = a number or rule I chose. Each has a one-sentence reason and appears in section 12 for approval.
- **NEEDS OWNER APPROVAL** = would need stored owner data, a migration or a new legal check. Not built, not assumed.

Research only. The coach never places orders or moves money. Wording stays at "worth reviewing", never "sell" or "buy" (spec section 2, SEBI adviser caution).

## 0. Two findings that shape everything

1. **Most inputs for rungs 2, 3, 4, 6 and the mix part of 5 are not stored anywhere today.** The owner mandate (`CapitalMandate`) holds goal text, risk (LOW, MODERATE, HIGH), horizon in months with no start date, cash, reserve, position limit and exclusions. It has **no** monthly budget, monthly expenses, target amount, goal date, stated cash need, lump sum or target mix. So those rungs can only run on numbers the owner types into the what-if control **in that session** (spec section 8, `goal_plan` already returns `"stored": false`). They never appear in a background review. Storing them needs a migration: NEEDS OWNER APPROVAL (Q1).
2. **Tax for mutual funds cannot be estimated by existing code.** `PortfolioEquityTaxReference.assess` accepts only lots with asset `EQUITY` on NSE or BSE (listed shares) and otherwise returns `INSUFFICIENT_RULE_SCOPE` ("fund tax status is not established"). So today **rung 7 is disabled for every fund**. Enabling it needs a separate, owner-approved extension for equity-oriented funds, with the rules re-verified against official sources (Q2). Debt and hybrid funds stay "tax cannot be estimated" and never reach rung 7.

## 1. Vocabulary

| Term | Meaning | Source today |
|---|---|---|
| `HEALTH` | STRONG, STEADY, WATCH, TOO_EARLY, or (new) FADING | EXISTING `FundCoach.card`; FADING new |
| `EVENT_SOURCED` | A fund event with source URL, source date and detected-on date, `raises_watch` true (type in `WATCH_TYPES`, age 180 days or less) | EXISTING `FundEvents` |
| `CONCERN_REVIEWS` | Number of counted reviews in a row in which `HEALTH` was WATCH or FADING | NEW public counter (section 3) |
| `SIP_NOW` | Active recorded SIP amount for a fund | EXISTING `mutual_fund_sip_plans`, `PortfolioSipComparison` |
| `HELD_OK` | A fund the owner holds now (units above zero in the latest snapshot), `HEALTH` STRONG or STEADY, exact scheme identity, no unresolved event | EXISTING data, new filter |
| `SESSION` | Typed by the owner in the current session, held in the browser, sent with the request, never written to the database, logs or snapshot | NEW, no storage |
| `CUSHION_MONTHS` | Months of expenses set aside for emergencies = SESSION emergency savings / SESSION monthly expenses. The mandate `reserve` is NOT used for this | SESSION |
| `WEIGHT_GAP` | Category weight minus the owner's session target weight, in percentage points, from the current mix | EXISTING mix (`PortfolioMixMap`), target is SESSION |

## 2. FADING: exact condition (SPEC rung 5 and 7 refer to it; the tag does not exist yet)

A fund is **FADING** when all three hold at the same review:
1. The existing WATCH logic holds (behind similar funds in two or more compared periods, or a recent slowdown).
2. At least one `EVENT_SOURCED` event exists for the fund (or its fund house) with age 180 days or less. Event types: manager, benchmark, Riskometer, strategy, large outflows, regulator order, fee change. **Cash high does not count** (a fund may hold cash on purpose) and **exit-load-only does not count** (fact only, owner decision 11 Dec 2026).
3. `CONCERN_REVIEWS` is 2 or more, counting this review.

FADING is "a documented change at the fund house *and* weak results that lasted two reviews". It is a tag, not a verdict. The card reports the two facts side by side and never claims one caused the other: no "because of", "caused by", "due to" or similar wording. Loss alone, a short bad patch, or an event alone never produces it. If the event ages past 180 days the fund falls back to WATCH (history kept in "See the numbers").

## 3. Persistence (no new table)

Small public-value counters in the existing review snapshot, next to `fund_cash_baseline`, written by a new `FundMoveState` class (hook line only in Phase B). Per fund, per snapshot:

```
move_baseline: { concern_reviews: int 0..9, last_counted_on: "YYYY-MM-DD", last_health: "WATCH|FADING|OK" }
```
Portfolio level: `last_moves: [{ rung: 1..7, scheme_code, shown_on }]`, at most 2 entries.

Rules:
- A review counts only if it is at least **75 days** after `last_counted_on` (T3, changed from 28 on 11 Dec 2026: the card promises a check in 3 months, so two counted reviews must be about five months apart and page refreshes can never create "persistence").
- If the previous snapshot is more than **220 days** old, the counter restarts at 1 (PROPOSED T4: the spec's default cadence is six months, plus about five weeks of slack; older evidence is stale).
- Any review where `HEALTH` is not WATCH or FADING resets the counter to 0.
- Different scheme code or missing prior snapshot: counter is 1 if concerned, else 0. Fail closed, never infer.
- No owner amounts, goals, names or notes are stored. Only counts, dates, scheme codes and rung numbers.

## 4. Inputs, where each comes from

| Input | Today | Phase B |
|---|---|---|
| `HEALTH`, tag reasons | EXISTING card | read |
| Events with source and dates | EXISTING `FundEvents` | read |
| Holdings, category weights, held funds | EXISTING review/mix | read |
| Active SIP per fund, next installment date | EXISTING `mutual_fund_sip_plans` (also `PortfolioSipComparison`) | read |
| Exit load text and cost on a hypothetical sale | EXISTING `PortfolioFundExitLoad`; only inside a `PROVISIONAL_SALE_EVIDENCE` sale scenario, with reconciled journal lots and dated current disclosure | read; a move amount needs a matching scenario |
| Stamp duty | EXISTING 0.005 percent of each purchase (`PortfolioSipComparison.DUTY`) | read |
| Fund tax | NOT AVAILABLE (finding 2) | NEEDS OWNER APPROVAL (Q2) |
| Goal shortfall | EXISTING arithmetic `goal_plan` (required SIP, projected value, shortfall) | needs SESSION target, years, assumed return |
| Monthly investable amount, monthly expenses | none | SESSION only (Q1 to store) |
| Goal date | mandate has horizon months without a start | SESSION; mandate horizon used only as a cross-check |
| Cash need (amount, month), lump sum (amount) | none | SESSION only |
| Target mix | none | SESSION only |
| Reserve and cash | EXISTING mandate (`reserve`, `cash`, whole INR, dated within 7 days) | read; used only for the rung 4 and rung 6 "cash minus reserve" tests |
| Emergency savings (for `CUSHION_MONTHS`) | none | SESSION only; the mandate `reserve` is an investing reserve and is not treated as an emergency fund |
| Risk label | EXISTING mandate `risk` | read |

When a SESSION input is missing, the rung says "add your numbers to see this" (section 9). It is never guessed.

## 5. Decision tables

Rule: choose the **lowest rung that applies**; show at most **2** moves per review (SPEC, T19). "Values needed" are the named inputs. A rung that lacks any needed input is **disabled, not approximated**.

### Rung 1: Keep going (SPEC)
| Cell | Condition | Result |
|---|---|---|
| 1-A applies | `HEALTH` STRONG, STEADY or TOO_EARLY; no rung 2 to 7 cell applies | Keep going, next review in 6 months |
| 1-B applies | `HEALTH` WATCH, no rung 5 or 7 cell applies | Keep going and keep watching, next review in 3 months (EXISTING) |
| 1-C not enough | data stale or identity not exact | "Not enough information" (section 9) |
| Does not apply | any cell of rungs 2 to 7 applies | that rung is shown instead (lowest first) |

### Rung 2: Raise SIP (SPEC)
Values needed (all SESSION): target amount, goal date, assumed return, monthly investable amount, monthly expenses, emergency savings.
| Cell | Condition | Result |
|---|---|---|
| 2-A applies | `shortfall` is at least **10 percent of target** (T5) AND total SIP is 80 percent or less of the monthly investable amount after the raise (T6) AND emergency cushion is at least **6 months** (T7) | Suggest a raise = the smaller of (required extra SIP, 25 percent of the current SIP (T9), the free room), rounded up to Rs 500 |
| 2-B does not apply | total SIP already above 80 percent of investable amount (SPEC "SIP already strains the budget") | go to rung 3 |
| 2-C does not apply | shortfall under 10 percent | keep going |
| 2-D does not apply | cushion under 6 months | rung 3 or 4 first; a thin cushion is never fixed by investing more |
| 2-E disabled | any SESSION value missing, or no active SIP on this fund | "add your numbers" |

### Rung 3: Lower SIP (SPEC)
Values needed (SESSION): monthly investable amount, monthly expenses, emergency savings.
| Cell | Condition | Result |
|---|---|---|
| 3-A applies | total SIP above 80 percent of investable amount (T6) OR cushion under 6 months (T7) | Suggest lowering by the smaller of 25 percent of the SIP (T9) or the amount that brings SIP to 80 percent |
| 3-B does not apply | goal is within **36 months** (T8) AND shortfall is at least 10 percent (T5) | Show the trade-off (lower SIP widens a large gap); suggest no change |
| 3-C disabled | SESSION value missing | "add your numbers" |

### Rung 4: Pause SIP (SPEC)
Values needed (SESSION): stated cash need amount and month.
| Cell | Condition | Result |
|---|---|---|
| 4-A applies | stated need is within **12 months** (T11) AND cash minus reserve (mandate) is below the need | Suggest pausing for no more than **6 months** (T10), with the restart date shown |
| 4-B does not apply | no stated reason, or need is beyond 12 months, or cash minus reserve already covers it | keep going |
| 4-D disabled | stated need missing | "add your numbers" |

### Rung 5: Redirect future SIP (SPEC)
Redirect targets are **only funds the owner already holds** with `HELD_OK`, in the underweight category. No new fund is ever suggested (research-only; a named outside fund would be personal advice under SEBI adviser rules, and the owner has no research on it). Move size is at most **50 percent** of the source SIP (T13), once per review.
Values needed: for the Watch path none beyond stored data; for the mix path, SESSION target mix.
| Cell | Condition | Result |
|---|---|---|
| 5-A applies (fund path) | source `HEALTH` WATCH or FADING for **2 counted reviews** (T14) AND SIP_NOW above zero AND a `HELD_OK` target exists in the **same category** (decision 11 Dec 2026: a redirect never changes the portfolio's risk level without the owner choosing it) | Redirect up to 50 percent of the SIP to that held fund |
| 5-B applies (mix path) | a category is **5 or more points** over target and another is 5 or more points under (T12) AND a `HELD_OK` fund exists in the underweight category AND SIP_NOW above zero in some fund of the overweight category | Redirect future SIP, show before and after mix |
| 5-C does not apply | no `HELD_OK` target in the same category (fund path) | say so; keep watching, rung 1-B (SPEC "target not eligible") |
| 5-D does not apply | target fund has its own event, WATCH, FADING or TOO_EARLY | not eligible |
| 5-E does not apply | gap under 5 points, or WATCH only 1 review | keep watching |
| 5-F disabled | mix path with no target mix entered | "add your target mix" |
No sale happens, so no exit load and no tax. Stamp duty on the new purchase is shown.

### Rung 6: Stage a lump sum (SPEC)
Values needed (SESSION): lump sum amount, month the money is needed.
| Cell | Condition | Result |
|---|---|---|
| 6-A applies | lump sum above zero AND money not needed for at least **36 months** for equity categories (T15) AND the lump sum leaves cash at or above reserve | Split into **6 equal monthly parts** (T16) into `HELD_OK` funds, underweight category first |
| 6-B does not apply | money needed within 36 months | do not invest in equity funds; show "outside safe window" |
| 6-C does not apply | cash would fall below reserve | not offered |
| 6-D does not apply | no `HELD_OK` fund | "no eligible target" |
| 6-E disabled | any SESSION value missing | "add your numbers" |

### Rung 7: Worth reviewing whether to move (SPEC; strictest)
Wording is always "worth reviewing whether to move part of this", never sell or buy.
| Cell | Condition | Result |
|---|---|---|
| 7-A applies (cause path) | `HEALTH` FADING (section 2) AND `CONCERN_REVIEWS` at least 2 (T2) AND sourced cause (an `EVENT_SOURCED`, not cash-high, not exit-load-only) AND exit load known for the amount (`CONDITIONAL_CURRENT_TERMS`) AND equity-oriented fund tax estimable AND a `HELD_OK` target in the same category AND cost within **2 percent** of the amount moved (T17) AND no lower rung applies | Show the move with all cost lines |
| 7-B applies (goal path) | goal within **36 months** (T18, aligned with T8 and T15 on 11 Dec 2026) AND equity categories are **50 percent or more** of fund value (T18) AND the other conditions of 7-A except the cause and the persistence | Show reducing equity exposure; the target must be a held lower-risk fund |
| 7-C does not apply | cost above 2 percent, or exit load unknown/withheld, or tax cannot be estimated | stay at rung 1 to 6 and say why |
| 7-D does not apply | trigger is a loss, drawdown or price fall alone | never shown (SPEC rule 8) |
| 7-E does not apply | only one review of concern | rungs 1 to 5 only |
| 7-F disabled today | fund tax unavailable (finding 2) | rung 7 off for all funds until Q2 |
Reducing is by a stated part, never "all", and the do-nothing alternative is shown with equal weight.

## 6. Selection and limits

1. Evaluate rungs 1 to 7 per fund; the lowest applicable rung above 1 wins for that fund.
2. Across the portfolio keep at most **2** moves (T19), ordered by (lowest rung, then FADING before WATCH, then larger SIP). The rest read "also noticed, will look again next review".
3. If nothing above rung 1 applies: "Keep going" is the answer.
4. A move shown at the last review is repeated only if its cell still holds; otherwise the card says what changed.

## 7. Every move shows

| Line | Rule |
|---|---|
| Cost | exit load (EXISTING, conditional illustration with date), stamp duty 0.005 percent of each purchase, tax where known; where not known, the words "tax cannot be estimated" |
| Do nothing | one sentence: what happens if the owner changes nothing |
| What would change our view | at least one named, checkable fact |
| Next review date | 3 months when WATCH or FADING, else 6 (EXISTING), shown as a date |
| Evidence | source and date for every event used; "early version: confidence not yet measured" (spec section 7) |
Layer rule (spec section 4a): the first view is one short sentence; costs and numbers sit behind "See the numbers". No figure appears as a forecast. A replay of past NAVs may appear only as "what would have happened" with that label.

## 8. Worked examples (fictional funds and numbers, for review only)

First view in quotes; the rest sits behind "See the numbers".

- **Rung 1 (keep going).** "Sample Flexi Cap Fund is doing fine. Nothing to change." Behind: kept pace with similar funds in 3 of 3 periods; no fund-house changes found (we have only checked sources listed); next review 6 months, 12 Jun 2027.
- **Rung 2 (raise).** "Your goal is about Rs 1.4 lakh short. Adding Rs 1,000 a month to Sample Large Cap Fund would close part of it." Behind: needed extra Rs 3,800; capped at 25 percent of Rs 4,000 = Rs 1,000; stamp duty Re 0.05 a month; no exit load; no tax; do nothing: the gap stays; would change: if monthly budget falls, we will suggest the opposite. This appears only while you have entered your numbers.
- **Rung 3 (lower).** "Your SIPs take most of your monthly money. Lowering Sample Mid Cap Fund by Rs 1,000 may feel easier." Behind: SIP Rs 9,000 of Rs 10,000 (90 percent, limit 80); lowering by 25 percent is Rs 1,250, capped at the amount reaching 80 percent, Rs 1,000; no exit load; no tax; do nothing: budget stays tight.
- **Rung 4 (pause).** "You will need Rs 2 lakh in 5 months. Pausing Sample Small Cap SIP for 3 months may help." Behind: cash minus reserve Rs 80,000 is below the need; restart 12 Mar 2027; no cost; do nothing: you may need to redeem later.
- **Rung 5 (redirect).** "Sample Mid Cap Fund has been behind for two reviews after its manager changed. You could send half of its SIP to Sample Mid Cap Fund Two, which you already hold in the same category." Behind: manager change 14 Oct 2026, source SEBI filing; SIP Rs 5,000, half is Rs 2,500; no sale, so no exit load or tax; stamp duty Re 0.125; before and after mix pictures; do nothing: SIP continues as is; would change: manager change reversed or two periods of catching up.
- **Rung 6 (stage).** "You have Rs 60,000 to invest and no need for it for 5 years. Splitting it into 6 monthly parts of Rs 10,000 is a calm way in." Behind: into Sample Flexi Cap Fund, your underweight category; stamp duty Re 0.50 per part; do nothing: the money stays in cash.
- **Rung 7 (worth reviewing a move).** "Worth reviewing whether to move part of Sample Mid Cap Fund to Sample Mid Cap Fund Two." Behind: fading for two reviews; fund-house change documented 14 Oct 2026; amount Rs 50,000; exit load nil (all units over 1 year old, disclosure dated 02 Dec 2026); tax estimate line (shown only once Q2 is approved); total cost 0.9 percent, under 2 percent; do nothing: keep holding, fund stays on watch; would change: if the next review shows catching up. Not a recommendation to sell or buy.
- **No move.** "Nothing to do now." Behind: fund is on Watch for one review only; we need a second review before suggesting a change; next review 3 months, 11 Mar 2027.

## 9. When the coach says nothing or "not enough information"

- Review data older than the freshness window, or scheme identity not exact: "not enough information".
- `TOO_EARLY` (fewer than 2 compared periods): keep going, no move.
- A needed SESSION input is missing: "add your numbers to see this" for rungs 2, 3, 4, 6 and the mix path of 5.
- Only one review of concern: no rung 5 (fund path) or 7.
- Source of an event missing, stale (over 180 days) or outside approved hosts: it cannot cause WATCH, FADING or a move.
- Loss, drawdown or "price is lower" alone: nothing, ever.
- Exit load withheld or complex text, or tax not estimable: no rung 7; the card states why.
- Fewer than 75 days since the last counted review: counter does not move.
- No `HELD_OK` target: no rung 5, 6 or 7; no outside fund is named.
- Fund closed, not listed, or in a cohort with unplaced entries (CO-03 gaps): survivorship note stays, no move built on it.

## 10. Test plan (Phase B)

One table-driven JUnit test class per rung (`Rung1RulesTest`...`Rung7RulesTest`) plus `FundMoveStateTest`, `FadingTest`, `MoveSelectionTest`, `MoveCostLinesTest`, and a vitest file for the card text.
1. **One row per decision cell** in section 5 (1-A..7-F), naming the cell id in the test name.
2. **Boundaries** for every threshold, below, at and above: T3 74/75/76 days; T4 219/220/221 days; T5 9.99/10/10.01 percent; T6 79.99/80/80.01 percent; T7 5/6 months; T8 35/36/37 months; T9 24/25/26 percent; T10 6/7 months; T11 11/12/13 months; T12 4.99/5/5.01 points; T13 50 percent; T14 1/2 reviews; T15 35/36/37 months; T16 6 tranches; T17 1.99/2/2.01 percent; T18 35/36/37 months and 49.99/50/50.01 percent; T19 two vs three candidate moves; event age 179/180/181 days.
3. **Mutation check per threshold:** change each constant by one unit (and flip each `>=` to `>`), run the named tests, confirm at least one fails; record the table in spec 10a.
4. **Negative tests:** every "does not apply" cell, loss-only trigger, injected text in titles never reaching wording, missing SESSION input disables the rung (no default value used), no outside fund ever in a target, SESSION values never written to the snapshot (assert snapshot JSON has only counters), rung 7 off while tax unavailable.
5. **Wording tests:** rung 7 text contains "worth reviewing whether to move" and never "sell", "buy", "switch now"; no card text pairing a fund event with weak results uses "because of", "caused by", "due to", "as a result of" or "led to"; first view is one sentence.
6. Same checks as before: targeted then full Maven with the bridge, Python unittest, `tsc`, vitest. EXPLAIN and live checks stay "not run" until a running stack exists.

## 11. Out of scope

New-fund discovery, SIP automation, order placement, goal/budget storage (Q1), fund tax rules (Q2), stocks, AI-written reasons.

## 12. Owner approvals needed (original proposal; the decisions are in section 13)

| # | Item | PROPOSED value | Why | Question |
|---|---|---|---|---|
| Q1 | Store budget, expenses, goal date, cash need, lump sum, target mix | none stored; SESSION only | avoids a migration and private data at rest | Keep session-only, so rungs 2 to 4 and 6 never appear in background reviews? Or approve a migration (I would write it under `docs/` for review)? |
| Q2 | Fund tax estimate for rung 7 | rung 7 off | existing code covers listed shares only | Approve extending the tax reference to equity-oriented funds, after official rules are re-verified? |
| T3 | Min gap between counted reviews | 28 days (CHANGED to 75, see section 13) | stops repeat refreshes counting as persistence | OK? |
| T4 | Counter stale | 220 days | six-month cadence plus slack | OK? |
| T5 | Goal gap that matters | 10 percent of target | small gaps are noise | OK? |
| T6 | SIP strain | above 80 percent of investable amount | leaves room for living costs | OK? |
| T7 | Emergency cushion | 6 months of expenses | common planning norm | OK? |
| T8 | Goal "close" | 36 months | equity needs time to recover | OK? |
| T9 | Max SIP change per review | 25 percent | gentle steps | OK? |
| T10 | Max pause | 6 months | longer breaks the habit | OK? |
| T11 | Cash need window | 12 months | nearer needs only | OK? |
| T12 | Over/underweight | 5 percentage points | avoids reacting to drift | OK? |
| T13 | Max redirect | 50 percent of the SIP | gentle and reversible | OK? |
| T14 | Watch reviews before redirect (fund path) | 2 | one review is "keep watching" | OK, or 1 (spec says "Watch" only)? |
| T15 | Safe window for equity lump sum | 36 months | same logic as T8 | OK? |
| T16 | Staging | 6 monthly parts | smooths entry | OK? |
| T17 | Max cost of a move | 2 percent of amount | benefit cannot be forecast, so cost must be small | OK? |
| T18 | Goal-path reduce | goal within 24 months and equity 50 percent or more (CHANGED to 36 months, see section 13) | spec says "goal near, risk too high" without numbers | OK? |
| T19 | Moves per review | 2 (SPEC) | confirmation | Keep? |
| Q3 | Fallback for 5-B without a target mix | none | no guessing | Allow a plain cap (no category above 40 percent) as a fallback? |
| Q4 | FADING event types | all `WATCH_TYPES` except cash high | cash high may be deliberate | OK? |
| Q5 | Existing items 4, 5 (review cadence, who approves thresholds) | open in spec section 13 | these numbers depend on them | Please decide with this list. |

## 13. Owner decisions (11 December 2026 IST)

The owner approved the recommended answers to section 12 as follows. Each threshold stays a named constant in one place, labelled "owner-approved default".

| Item | Decision |
|---|---|
| Q1 | Budget, expenses, emergency savings, goal date, cash need, lump sum and target mix are SESSION only. No migration, nothing stored. Rungs 2, 3, 4, 6 and the rung 5 mix path appear only while the owner has typed numbers in. |
| Q2 | Rung 7 is off at launch, with a visible reason. Extending the tax reference to equity-oriented funds is a separate later task, started only after the rules are re-checked against official sources. |
| Q3 | No fallback cap. The mix path stays disabled until a session target mix is entered. |
| Q4 | FADING uses all `WATCH_TYPES` except cash-high and exit-load-only. |
| Q5 | Review cadence 6 months, 3 months while on Watch. The owner approves thresholds. If any other person will ever use ATLAS, the SEBI adviser-rule check comes first. |
| T3 | 75 days between counted reviews (changed from 28). |
| T14 | 2 counted reviews before a rung 5 fund-path redirect. |
| T18 | Goal within 36 months (changed from 24), equity 50 percent or more. |
| Rung 5 fund path | Same category only; otherwise keep watching. |
| Emergency cushion | SESSION input (emergency savings / monthly expenses), not the mandate reserve. |
| FADING wording | No causal phrases; the card reports the event and the weak results side by side. |
| T4 to T13, T15 to T17, T19 | Approved as proposed. |

### Clarification, 11 December 2026 IST: reviews without a usable comparison

A review with no usable comparison leaves the concern counter exactly as it was: it is not reset, not advanced, and `last_seen_on` is not updated. "No usable comparison" means tag TOO_EARLY, a missing or unknown tag, or a coach card built without a comparison (no compared period). The counter resets to 0 only on STRONG or STEADY. A fund in that state builds no move (TOO_EARLY reads "keep going"; an unknown or missing tag reads "not enough information"), and when there is no valid earlier counter nothing is written. This replaces the earlier wording in section 3 that any review where `HEALTH` is not WATCH or FADING resets the counter.

### Phase B2 implementation notes, 11 December 2026 IST

Rungs 2, 3, 4, 6 and the rung 5 mix path are built in `intelligence/app/coach_session_moves.py` (route `/api/v1/intelligence/mutual-funds/coach-session`), because the numbers are typed in for one session and the service stores and logs nothing. Fund facts (health, held_ok, SIP, category) come from the public `fund_moves.funds` list in the review snapshot. The goal arithmetic is the existing `goal_plan`. Cells added where the tables had no row for a case:

| Cell | Meaning |
|---|---|
| 2-F | the raise that fits the caps would be under one rupee |
| 2-G | goal date under 12 months or over 40 years away (the goal planner works in whole years) |
| 3-D | budget and emergency savings are fine, so no cut |
| 3-E | the cut that fits would be under one rupee |
| 4-E | no confirmed SIP to pause |
| 5-G | no active SIP in the type that sits above target |
| 5-H | half of that SIP is under one rupee |
| 6-F | monthly parts would be under one rupee |

Interpretations to confirm (none changes an approved threshold): (1) a raise or cut is rounded **up** to Rs 500, then held inside the 25 percent and budget caps, so it can end below a multiple of 500; (2) the goal planner is run with whole years (months divided by 12, rounded down), with no initial amount, so the shortfall counts only monthly SIPs; the card says so; (3) rung 6 below 36 months offers nothing at all (6-B), not a non-equity fund; (4) without a target mix, rung 6 starts with a Strong fund you already hold, larger SIP first; (5) rung 4 and 6 read the saved research plan for cash and reserve and are disabled when it is missing, unconsented, over 7 days old for its cash date, or expired; (6) the 2-move cap is shared with the rung 5 fund-path moves already on the cards; a crowded-out card move reads "also noticed"; (7) a typed target mix must use the fund types shown and add up to 100, give or take 0.5.

### Clarification, 11 December 2026 IST (second): goal arithmetic and the rung 6 fallback

1. **Exact months.** The session goal arithmetic uses the exact number of months to the goal date, not whole years rounded down. It keeps the goal planner's convention (payment at the start of each month, effective monthly rate, no step-up) and is checked against `goal_plan` for whole-year goals.
2. **Already set aside.** A new optional session-only input, "money already set aside for this goal", counts toward the projected value. It is never stored or logged. When it is blank the numbers say "Rs 0, because you did not enter an amount", so the assumption is visible.
3. **Too soon.** Rung 2 is disabled with "Your goal is too soon for a SIP to help." when the goal is under 12 months away; no shortfall is computed for it. The lowering check (cell 3-B) still looks at a nearer goal, because a close goal with a gap is a reason not to cut a SIP.
4. **Rung 6 without a target mix.** It chooses the held Strong or Steady fund (no unresolved event) with the smallest portfolio weight; a tie goes to the lower scheme code. A fund with no known weight is never chosen by guess, and if none has one the rung is disabled with a reason.

