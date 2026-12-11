# ATLAS — Personal Portfolio Stock Coach

**Master implementation blueprint | Fragment 1 | Version 1.0 | 11 December 2026**

**Status:** Agreed product scope; engineering and live acceptance are not yet complete.  
**Repository:** `vishalsharma07pbe-afk/Atlas-Investment-AI`  
**Implementation owner:** Local Codex. **Product/methodology and independent review:** ChatGPT.  
**Suggested repository location:** `docs/ATLAS_PORTFOLIO_STOCK_COACH_BLUEPRINT.md`

## 1. Mission and product contract

ATLAS must become an advanced, evidence-driven personal stock researcher and beginner-friendly investment coach, not a price-alert system or a collection of long financial reports. It must research the companies a user already owns, understand their actual position and produce a concise, conditional, personalized next-best-move assessment. It must explain the root cause, confidence, appropriate timing, capital implications and conditions that would change the assessment.

**User experience contract:** zero clicks to understand the equity portfolio; one click to understand a selected holding; two clicks to access a contextual research tool. Keep research depth in the backend. Use readable labels, charts, price zones and visual hierarchy; disclose detailed evidence only on demand. No long default report, no mandatory navigation through multiple tabs, no repetitive threshold alerts.

A useful answer might be: “Wait before adding. The business evidence remains stable, but the price is weak. Reassess at the identified entry zone and next earnings release.” This is an example of language, not a precomputed recommendation or a rule to apply to every loss-making stock.

## 2. Scope freeze

### In scope

- All existing positive-quantity equity holdings in the signed-in local owner's portfolio; NSE/BSE cash equities, identified by canonical ISIN and exact venue instrument key.
- Manual holdings, with existing authorized market-data feeds (including Upstox) and existing source-independent research adapters. Preserve manual holdings as a permanent supported mode. Do not make brokerage authorization a prerequisite.
- Per-stock business, financial, technical, valuation, ownership, event and root-cause research; personal position analysis; conditional entry, averaging, target, profit-booking, stop-loss/risk-review levels; outlook and confidence.
- Equity-only portfolio health, concentration, capital prioritization, action plans, thesis memory, automated updates and material-change notifications.
- Desktop and mobile responsive, progressive-disclosure UI within the existing ATLAS portfolio experience; local end-to-end acceptance.

### Explicitly out of scope

Mutual funds, SIPs, fund look-through, new-stock discovery, market-wide opportunity rankings, intraday signal generation, derivatives, order execution, automatic trades, bank linking, private-finance workflows, new paid APIs or AI subscriptions. Do not remove or break existing out-of-scope modules. Peer/benchmark data may be used solely to understand existing holdings, without turning it into a new-stock recommendation or market-wide acceptance dependency.

## 3. Development baseline and reuse

Start by inspecting the actual clean local checkout, current branches and latest merged main. PR #376 was observed merged in the preceding repository review; verify what is deployed locally before assuming any fixes are active. Existing repository evidence is not proof of current owner-local live coverage.

Known starting points (verify paths, contracts, callers and tests in the current checkout):

| Existing area | Reuse / investigate |
|---|---|
| `intelligence/app/main.py` | Existing owner-authenticated holdings retrieval, portfolio research, stress/concentration endpoints and internal thesis route. The older portfolio research route mixes equity and funds and is a readiness view, not the final coach. |
| `intelligence/app/portfolio_thesis.py` | Isolated held-identity research cache, public company evidence reuse, governance attachments, company news, local AI review. Current local AI packet contains limited selected ratios and news-topic counts; expand typed evidence without exposing private holdings. |
| `intelligence/app/portfolio_scenarios.py`, `portfolio_concentration.py`, `portfolio_allocation.py` | Existing deterministic arithmetic and risk/planning foundations. Verify equity-only scope, denominators, source and freshness semantics before reuse. |
| `intelligence/app/qsa_functional.py` and existing valuation/financial modules | Reuse stock indicators, audited evidence, factor methods, historical cash-flow sensitivities, peer comparisons and valuation gates. Do not implement a second competing stock engine. |
| Existing Java portfolio services, journals, registry, refresh jobs and authenticated review API | Locate actual services; preserve owner isolation, manual cost basis and verified market-price handling; extend existing review workflow. |
| `frontend/trading-dashboard/src/PortfolioDoctor.tsx`, `InvestmentPlan.tsx`, `PortfolioBenchmarkRisk.tsx`, `CompanyEvidenceCard.tsx` | Existing portfolio review and visual components. Refactor composition into a simpler coach experience rather than creating a duplicate application. |
| `docs/ATLAS_IMPLEMENTATION_STATUS.md`, `docs/ATLAS_ACCEPTANCE_MATRIX.md` | Existing evidence and known blockers. Preserve strict source and qualification gates. |

**Implementation discipline:** audit first, use existing contracts where possible, reuse normalized evidence, preserve migration compatibility, write tests before/alongside changes, fix all independently resolvable defects in a batch, and record residual external blockers. Avoid speculative rewrites, diagnostic-only PRs, company-specific hardcoding, new provider dependencies and synthetic-only completion claims.

## 4. Architecture and data flow

```text
Owner-local equity holdings + optional goals/risk/cash constraints
                  |
       Canonical held-stock identity set
                  |
   Existing authorized source adapters / evidence caches
                  |
    Company research + price/sector/benchmark analysis
                  |
   Evidence validation + root cause + thesis assessment
                  |
   Conditional scenarios + candidate action evaluation
                  |
      Owner-local sizing + shared capital/risk checks
                  |
         Versioned personalized action plans
             /                    \
    Visual portfolio coach    Material change monitor
```

Shared public company research may be reused by exact identity and fiscal/market date. Keep private held-derived selection and research in the existing isolated private path. Do not enqueue held identities into public discovery because they are held. Public evidence may be read from existing caches. Deduplicate company research by ISIN while retaining venue-specific price, volume and adjustment semantics. Owner-level position/quantity/cost calculations remain local and owner-scoped. Preserve cache permissions, entitlements, existing retry budgets and source licensing constraints.

Build a coherent versioned report contract (prefer extending the current authenticated portfolio review API if compatible). It must contain a portfolio summary plus one result per held stock, including missing/unsupported states. A stock may never disappear because some research is unavailable. Keep public company facts distinct from owner-specific conclusions. Compute asynchronously through existing local workers; serve cached accepted results quickly, with timestamps, progress and stale-state indicators. A UI request must not synchronously trigger research for all holdings.

## 5. Research foundation — every holding

Use existing authorized feeds and official issuer/exchange evidence where permitted. A trusted source is not a license to scrape or a reason to override authorization. Resolve source conflicts explicitly; fallback only to permitted sources that support the same metric, identity, units, period and price basis. Never fill missing data with zero or silently upgrade provider summaries to audited facts.

| Research domain | Required output / evidence |
|---|---|
| Identity and position | ISIN, venue, symbol, business name, quantity, average recorded cost, current value, unrealized P&L in rupees and percent; journal basis/holding period where recorded. |
| Price and history | Latest valid quote or labeled last close, prior trading-session close, day change, dated OHLCV, calendar, corporate actions, explicit adjusted/raw basis; venue-correct history. |
| Technical context | Trend, momentum, volatility, volume, support/resistance zones with methodology and timestamps. Reuse existing indicators (moving averages, RSI, ATR, etc.) when adequate valid history exists. |
| Business and industry | Business model, major segments, growth drivers, material risks, sector conditions and suitable peers/benchmark. |
| Financial performance | Matched annual/quarterly revenue, profit, EPS, margins, operating cash flow, capex, debt, liquidity, profitability and meaningful trends; consolidated vs standalone basis and units. |
| Governance/ownership | Dated promoter and institutional ownership, pledging, dilution, material filings and governance concerns. Missing ownership evidence is not zero pledging. |
| Valuation | Appropriate earnings/relative valuation and cash-flow methods, conditional bear/base/bull cases, exact share/cash/debt basis where required. Financial companies use suitable financial-sector models rather than forced industrial FCFF. |
| Events/news | Dated official announcements, results, corporate actions and corroborated material news; distinguish confirmed facts, reported claims and unknowns. |

Position math: invested = recorded quantity × recorded average cost; market value = quantity × valid mark; gross unrealized P&L = market value − recorded cost; return = P&L / positive recorded cost. Display unknown price/cost as unknown, and disclose coverage for totals. Label whether returns exclude dividends, fees and tax. Realized/total return, tax lots or cash settlement must not be claimed without appropriate journal evidence. Portfolio weights must use the explicitly labeled equity denominator and disclose unpriced positions. Do not use manual cost basis as an intrinsic value input.

Research for held stocks must not depend on whether they appear in a market-wide shortlist. Prioritize existing holdings in the private authorized acquisition workflow. Historical BSE adjusted history, independent reviews, exact current capital/cash/debt and audited statements may still be genuine source dependencies; handle each affected model separately rather than blocking unrelated research or lowering its standards.

## 6. Root cause and confidence

### Root-cause investigation

Investigate changes over relevant holding and market windows. Compare stock performance with broad market and appropriate sector/peer data on matched sessions and consistent price/return bases. Assess earnings changes, margin trends, leverage/cash generation, valuation changes, official disclosures, macro/industry risks and technical weakness. Consider multiple explanations; use timestamp ordering, corroboration and contradictory evidence. A price decline is not evidence of business decline by itself. A positive return is not evidence of a good entry at today's price.

Return up to three material causes, ordered by support and relevance: confirmed event, supported explanation, plausible hypothesis or unknown. Explicitly label causal uncertainty; use “may be contributing” for associations, not invented causal percentages. Produce one plain-language sentence per major cause and linked evidence for expansion.

### Confidence contract

Maintain separate assessments for **business/thesis health**, **evidence quality**, **valuation/outlook uncertainty** and **confidence in the proposed action**. Technical timing is separate from business health. Use transparent categorical levels (strong/stable, mixed/under pressure, deteriorating, insufficient evidence; or high/moderate/limited evidence confidence) with documented criteria and reason codes. No arbitrary numerical confidence percentages, no AI vote count interpreted as probability, no guaranteed return/recovery. If a numerical predictive probability is ever displayed it requires independently validated calibration, adequate point-in-time data, outcomes and explicit scope; otherwise withhold it.

A missing critical input must reduce or withhold the dependent conclusion. An available basic position report is not the same as a decision-ready stock assessment. Do not suppress known adverse evidence because other data is missing.

## 7. Personalized next-best-move engine

Generate candidate actions from evidence, not fixed profit/loss thresholds. Compare hold/monitor, wait for entry, conditional accumulation, pause additions, review partial profit booking, reduce exposure, exit/thesis reassessment and no supported action. Include the unchanged-position baseline and the option to keep cash. The user's historical purchase price matters for their position, break-even, taxes and risk, but must not anchor a forward-looking business valuation. A loss does not justify averaging; a profit does not automatically justify selling.

Use the owner's existing quantity, average cost, known investment horizon, recorded goal, available additional capital, maximum tolerable exposure/loss and relevant portfolio constraints. Offer simple optional settings, explain them in beginner language and preserve existing local preferences. Do not infer that salary, savings or unverified proceeds are available for investing. Where goals or capital are unknown, give conditional analysis rather than personalized sizing. No mandatory questionnaire before viewing holdings.

For each candidate action, compare:

- Business thesis and evidence quality, valuation relative to price, trend and event risk.
- Expected scenario outcomes from the current mark, incremental capital at risk, transaction costs where supported, opportunity cost, concentration and liquidity.
- User's position outcome (gross P&L, new cost basis, break-even) separately from prospective decision quality. Treat costs/taxes as estimates unless exact evidence supports them.
- Conditions, time horizon, invalidation criteria, competing actions and reasons the preferred action is better supported.

Output a clear primary action with one short reason, conditions for action, alternative if conditions fail, next checkpoint, evidence confidence, and data timestamp. Preserve the underlying calculation and source references for inspection. If evidence is mixed or inadequate, explicitly say “Wait for evidence” or “No supported price plan”; do not force an action just to populate the UI. No automatic brokerage orders.

### 7.1 Entry timing and averaging zones

An entry range requires both price/valuation attractiveness and an acceptable business thesis; for timing, use venue-correct recent history, volatility, volume, identifiable support, trend and material event risk. Explain whether a lower entry is a conditional opportunity rather than a predicted bottom. If selling pressure continues or evidence invalidates the thesis, withdraw the zone. Require fresh evidence and appropriate confirmation before changing a waiting plan into a conditional accumulation assessment. The range is allowed to be unavailable. Do not guarantee a price will be reached or a reversal will follow.

Compute possible quantities within the user's shared portfolio capital and risk limits. Compare no addition versus one or more feasible staged additions. Account for feasible whole-share quantities, existing position, execution-cost buffers and liquidity; do not allocate the same cash to multiple stocks. No automatic averaging merely to lower cost basis.

For current quantity Q, average A, hypothetical added quantity q at price p (before costs):

- Additional capital = q × p.
- Total recorded gross cost = Q × A + q × p.
- New average = total gross cost / (Q + q), when positive.
- At future price x, gross P&L = (Q + q) × x − total gross cost.
- Recovery required from reference price r = (new average / r − 1) × 100%, with r positive and clearly labeled.
- Compare incremental downside at the adverse scenario and projected portfolio weight against no-addition baseline. Show existing loss separately; averaging cannot erase it.

Include optional interactive quantity/entry controls; calculations update instantly locally. A hypothetical calculator must remain distinct from an evidence-supported accumulation plan. If no supported entry exists, the primary view should withhold it, not fabricate a number. If a user explicitly enters a hypothetical price, label it as user-defined, not an ATLAS recommendation.

### 7.2 Targets, profit-taking and downside protection

Separate fundamental valuation scenarios (earnings/valuation or cash-flow basis) from nearer-term technical resistance/entry zones. Derive levels using appropriate validated evidence, not arbitrary round prices or a percentage of purchase cost. Show ranges rather than fake precision; respect market tick size and appropriate price basis. Include date, horizon, rationale and invalidation conditions. Targets must not imply a guaranteed return or guaranteed reversal.

Allow one or more conditional profit-review zones and, if supported, partial-reduction alternatives. Compare remaining upside, downside, concentration and costs. Distinguish profit on the current lot from loss reduction: a target below the user's cost is not profit booking. Avoid fixed percentages of shares sold without a reasoned sizing policy and known owner constraints.

Distinguish technical stop-loss from fundamental thesis invalidation. For shorter-horizon positions, a supported volatility/support/risk-based stop-loss may be appropriate; for long-term holdings, a price-level risk review and business-thesis invalidation may be more appropriate than an automatic stop. Display the downside in rupees and percent of equity portfolio where known. Explain gaps, slippage and the possibility of a worse execution price. Never execute the stop or imply protection is guaranteed. An entry, stop and target must be coherent for the selected horizon; withhold conflicting levels.

### 7.3 Conditional outlook and review timeframe

Publish bear/base/bull outcomes only when supported by an explicit model and dated assumptions. Use appropriately reconciled earnings, cash flows, capital and valuation inputs. Keep historical sensitivity separate from current price target. Show scenario assumptions, implied return from current mark, potential owner P&L, and what would invalidate each case. Do not present interpolated paths as predicted future prices, assign unsupported probabilities, or force a recovery date from the purchase average.

Distinguish investment horizon, expected evidence checkpoint (e.g., next earnings release), plan expiration and possible recovery scenario. If a timeframe cannot be supported, display the next review event rather than invent months until recovery. Use dated evidence and avoid look-ahead bias.

### 7.4 Portfolio-wide decision coordination

Rank attention by severity, evidence, capital at risk and urgency, not by raw loss percentage or number of warnings. Apply shared capital and exposure constraints across all candidate actions; prevent independent per-stock recommendations from overcommitting capital. Show competing priorities, remaining unallocated cash, existing concentration and sector risks. The engine may prioritize waiting rather than spending. Use exact holdings and a consistent denominator; avoid double-counting the same ISIN on two venues. If available cash or risk preferences are unknown, do not assert feasible personalized rupee allocations. No sale proceeds considered available without a valid settlement basis; hypothetical proceeds are explicitly conditional.

## 8. AI research and reasoning

Reuse existing authorized AI routing and budgets: ChatGPT Plan, Gemini, Ollama and Groq where configured and permitted. Do not introduce a paid tier or assume every provider is always available. Preserve local-only processing of owner quantities, costs, balances, holding identities as a portfolio list, notes and goals. External reviewers, if permitted, may receive only allowlisted public company evidence without revealing the user's selection/positions; if safe separation cannot be ensured, use local reasoning only. No user credentials, account identifiers, transaction records or private payloads in model requests, logs, external tools or public caches.

Deterministic code owns calculations, input validation, source authorization, dates, capital/risk constraints and decision publication gates. AI investigates evidence, explains causal hypotheses, challenges the thesis, compares alternatives and translates results into simple language. AI cannot override missing evidence, invent numbers/targets, modify portfolio state or authorize trading. Require structured bounded outputs with source IDs and validated numerical claims. Independently challenge material decisions where authorized and useful; do not equate agreement with correctness. Handle provider timeout/busy/quota using existing failover, bounded retries and local fallback. Cache by evidence/version and refresh only on meaningful changes or expiration; no four-model calls for every holding every day.

## 9. Visual-first product design

Use the existing ATLAS theme and layout conventions, informed by Groww's simplicity, Upstox's contextual tools, Zerodha's compact holdings and Angel One's portfolio visualization. Do not clone another application's branding or trading workflow. No separate application, oversized cards, cluttered navigation or stacked report sections. Keep one cohesive screen per context, use responsive layout, meaningful whitespace, compact typography, consistent color semantics and accessible focus/keyboard controls. Red/amber/green must have words/icons as well as color; never imply green means guaranteed profit.

### 9.1 Portfolio overview (zero clicks)

- Main summary: equity portfolio value, invested amount, gross unrealized P&L, day change where available, coverage/freshness.
- One compact visual showing holdings by action/attention category; use the actual counts and distinguish incomplete data from no action.
- A short prioritized portfolio briefing (only material changes) and grouped sector/common risks, if present.
- Holdings list/table: company, current price, position return, compact trend when supported, next-move label. Search/sort/filter by name, return, portfolio weight or attention; no unsolicited detail overload.
- Clicking any stock opens its connected intelligence view. Preserve search/filter/scroll state when returning.

### 9.2 Stock detail (one click)

Desktop: existing app shell; compact holdings/navigation on left if room, selected stock price/chart and position summary in the main area, coach insight and contextual tools alongside where width permits. Avoid one tall column of all cards. Mobile: dedicated responsive stock screen, concise summary, optional bottom sheet or contextual panel. No horizontal overflow, clipped labels or scroll traps. Fit primary content naturally within typical viewports; optional details may scroll in a sensible accessible region.

Always visible: identity, current price and freshness, compact history chart with supported time periods, quantity/average/P&L, next best move, short root cause, business outlook/evidence confidence, horizon or next checkpoint. Prioritize action over raw financial ratios. Use one plain sentence for the reason. No unsupported chart history; actual dates/marks, loading/empty states, not synthetic lines.

### 9.3 Optional tools (second click)

| Tool | On-demand content |
|---|---|
| Price plan | One coherent visual price roadmap showing current mark, entry range, target/profit-review range, risk/stop level and purchase average as a separate reference; supported conditions and timeframe. |
| Averaging | Interactive price/quantity controls, extra capital, new average, break-even, hold-vs-add outcomes, downside and concentration; clearly label hypothetical user input. |
| Outlook | Bear/base/bull selector, assumptions, potential owner P&L and review checkpoints; not a predicted trajectory. |
| Financials | Visual trends for revenue, profit, margins, debt, cash flow, returns on capital; source/date and reporting basis on demand. |
| Risks | Position, sector, business, valuation and liquidity risk; show the rupee impact of plausible adverse scenarios and appropriate coverage. |
| Why this action? | Brief reasoning, alternatives, supporting/conflicting evidence, conditions that change the plan. |
| Ownership / events | Material promoter/institutional changes, governance, relevant filings, announcements and company news. |
| Sources | Links, document/period, retrieval time, verification status, assumptions and detailed calculations. |

Open a single optional tool at a time in the selected stock's context (desktop side panel/drawer or mobile sheet). Closing returns to the same stock and state. Do not force all panels open or add unrelated global tabs. Unsupported tools show a concise reason or unavailable status; never pretend a missing metric is valid. Interactive widgets use actual backend data and deterministic calculation, not hardcoded demo values. Do not send a brokerage order from any UI element.

## 10. Monitoring, thesis memory and notifications

Maintain an immutable versioned history of accepted research and action plans: as-of time, inputs/source IDs, thesis state, material risks, entry/target/risk conditions, scenario assumptions, confidence, recommendation type, checkpoint, model/methodology version, superseded/retracted state. Evaluate later results against original records, not retroactively edited forecasts.

Track material changes: new official results/disclosures, thesis deterioration or improvement, supported price-zone crossings, governance events, material risk concentration or plan expiry/invalidation. A crossing alone triggers revalidation of the active plan, not an automatic trade. Do not issue the same notification every refresh, on a repeated static loss/profit threshold, or from stale quotes. Deduplicate by owner, canonical identity or common event, event type and plan/version; apply crossing hysteresis, cooldown, acknowledgement and recovery rules. Persist state across process restarts. Update a pending alert if new evidence supersedes it.

Default behaviour: silent routine monitoring; a consolidated daily briefing only when meaningful information exists; optional weekly summary; urgent notification only for validated material events (e.g., an active plan invalidation or material governance risk), respecting user preferences. Combine related sector events into one portfolio-level message with affected holdings. Include what changed, why it matters, next step and checkpoint; link directly to the stock/context. A quiet day can produce zero alerts. Show stale-data or outage status once at portfolio level instead of sending dozens of per-stock missing-data alerts. Preserve genuine distinct urgent events; do not impose a notification cap that hides them. No unsolicited external messages or newly enabled delivery channels.

## 11. Validation and learning

Separate arithmetic correctness, evidence completeness, decision methodology validity, model effectiveness and actual live owner acceptance. Passing unit tests does not prove predictive skill. Reuse existing replay and outcome tracking; never weaken qualification to show more outputs. Use point-in-time availability (not later restated filings), adjusted price/total-return semantics, correct trading sessions, corporate actions, delisted/suspended instrument handling where required, no leakage, realistic costs and liquidity assumptions, and explicit baselines. Benchmark historical action candidates against hold/no-add or other appropriate unchanged baseline; compare returns, downside/drawdown, turnover, calibration if applicable, and opportunity cost. Label insufficient historical corpus and sample sizes. No automatic methodology promotion solely because a recent sample looks favourable. Log methodology changes, validate on untouched holdouts, support rollback and preserve past outcomes. Await naturally mature outcomes where necessary rather than fabricating them.

## 12. Five consolidated implementation batches

Each batch delivers working code, tests, local verification and an acceptance record. Codex owns code changes; ChatGPT reviews requirements and evidence independently. Use one coherent PR per completed batch where practical, not dozens of diagnostics-only PRs. Keep unrelated modules stable; do not run destructive resets or change production credentials. Continue independently implementable work inside a batch even when a genuine external dependency remains; report separate statuses for engineering and live evidence.

| Batch | Deliverables | Exit gate |
|---|---|---|
| **1 — Held-stock research foundation** | Audit actual local portfolio and deployed baseline; canonical held-identity routing; equity-only coverage and position arithmetic; connect existing technical, fundamental, ownership, governance, news, financial and valuation evidence; independent source/period checks; fresh/stale/missing states; owner-local report contract. | Every held equity is accounted for with an exact identity or actionable unresolved status, correct position arithmetic, and domain-by-domain evidence status. Verify actual prices/history and sample source-bound research for held issuers. Prove held-stock research does not require a public shortlist or MF gates. |
| **2 — Personal decision engine** | Root causes, separate confidence, thesis assessment, candidate comparison, conditional timing/entry, averaging, target, risk/SL, profit review, scenarios, timeframes and shared capital/risk planning; AI evidence expansion with privacy and deterministic safeguards. | Demonstrate different actions for different evidence (not P&L threshold), valid formulas, shared capital constraints, no unsupported targets or confidence, decision changes on new evidence, and correct no-action handling. Validate real supported held-stock outputs separately from synthetic tests. |
| **3 — Visual investment coach** | Portfolio overview, clickable stock view, responsive connected layout, optional tools, actual charts/visuals and interactive calculations; existing theme. | Zero/one/two-click navigation, no long default report, correct selected-stock context, accurate visual and numeric data, keyboard/accessibility and mobile/desktop tests. Verify with actual local portfolio in browser, without sharing private screenshots unless owner chooses. |
| **4 — Intelligent automation** | Dedicated/paced held-stock jobs, versioned thesis, action-plan validity, change detection, deduplication, daily briefing, quiet days, event grouping, provider retry/fallback, learning/outcome history. | A simulated 30-stock portfolio with unchanged conditions generates no routine repeated alerts. Common event groups correctly; new validated urgent events remain visible; revalidation prevents stale action prompts. Verify restart recovery, real due-job execution, cache freshness and privacy. |
| **5 — Consolidated acceptance** | Run complete integration, local owner acceptance, financial arithmetic checks, scenario tests, replay/validation, privacy/security, performance and regression suite. | Clean CI, local deployment matches reviewed commit, owner equity-only workflows pass, all critical failures fixed or explicitly documented as genuine external dependencies. No blanket completion while essential live functionality is unverified. |

### Execution sequence

Start Batch 1 with a read-only inventory of actual local holdings (do not expose private details externally), baseline revision, running containers, migrations, owner authentication, configured source permissions, available per-issuer evidence and current API/UI contracts. Map each stock to missing/available/stale source sections and identify engineering versus external gaps. Reuse current workers and adapters; implement the whole held-equity pipeline. Then proceed to Batch 2 after the Batch 1 gate is demonstrated or a clearly isolated external evidence lane is recorded and safe degraded mode works. Avoid making the rest of the engine depend on one unavailable optional model. For example, a valid financial-health assessment may exist even when intrinsic valuation is withheld.

## 13. Measurable acceptance matrix

| ID | Test and pass condition |
|---|---|
| A01 | All current positive-quantity equity holdings represented; no MF holdings, MF dependencies or unrelated discovery prerequisites. Exact identity or explicit unresolved state for every holding. |
| A02 | Invested, mark, P&L, day change and weight calculations independently reconciled on sample actual positions; unpriced/stale/zero-cost cases labeled, no fabricated totals. |
| A03 | Per-holding technical, financial, governance, news, valuation evidence has source, date, scope, basis, status and reason if missing; no look-ahead or silent conflicts. |
| A04 | Supported root-cause explanations cite actual evidence; loss alone never forces sell/average, gain alone never forces profit booking. Unknown causes remain unknown. |
| A05 | Business, evidence, valuation and action confidence separate; no arbitrary percentages or false assurance. |
| A06 | Candidate hold/wait/add/reduce/exit comparisons explain preferred action and conditional alternatives; absent user constraints prevent unsupported personalized sizing. |
| A07 | Averaging arithmetic, whole-share rounding, costs/coverage and downside correct; no-add baseline displayed; no duplicate capital allocations. |
| A08 | Supported entry, target and downside zones have methodology, horizon, price basis and invalidation. Stale/contradictory/unsupported evidence withholds or retracts affected levels. |
| A09 | Scenario P&L and returns correct; no guarantee of price recovery or fabricated probability/timeframe. Targets below cost are not mislabeled profit booking. |
| A10 | Portfolio risk/concentration and capital prioritization use equity-only denominators and actual constraints; missing cash or marks clearly identified. |
| A11 | UI default compact, correct selected stock, 0/1/2-click workflow; optional panels close cleanly; responsive and accessible; no synthetic production chart data. |
| A12 | Thirty-stock unchanged fixture yields zero repeated threshold alerts across multiple refreshes and restart; common event grouped; genuine material events revalidated and delivered according to preferences. |
| A13 | Private quantities, cost, goals, portfolio composition, credentials and account data remain local; no unauthorized network calls, cross-owner data leaks or broker actions. |
| A14 | Real local holdings report produced through authenticated owner workflow; record redacted coverage counts and per-domain gaps. Test data and live data clearly distinguished. |
| A15 | Historical decisions immutable, point-in-time replay and baseline comparisons reproducible where data exists; no unvalidated model promotion or fabricated outcomes. |
| A16 | Existing stock/MF/private-finance functionality unaffected; required CI, migrations, service health, recovery and regression checks pass; no secrets in logs/artifacts. |
| A17 | Every material unresolved blocker has fixed reason, affected functionality, evidence, next executable action and owner involvement only if genuinely required. |

Required test cases: financially stable company with price weakness; deteriorating company with loss; profitable company with expensive valuation; strong business with unattractive entry timing; mixed or missing evidence; corporate action or venue mismatch; missing price/cost; no available extra capital; competing positions under one capital budget; risk-level gap; repeated unchanged alerts; materially changed thesis; provider busy/timeout; restart; owner isolation. Use generic deterministic fixtures plus actual held-stock verification. Do not hardcode Reliance, Birlasoft or example prices/actions; examples from design discussion are not live research.

## 14. Codex delivery and reporting protocol

For every batch, Codex must report the exact baseline/head commit, changes grouped by functionality, reused modules, tests executed and results, deployment state, live acceptance evidence, remaining engineering gaps, true external dependencies, and decisions made without explicit guidance. Include redacted evidence and commands sufficient for independent review. Do not include raw private holdings, tokens or identifiers in reports or GitHub. Never claim tests or deployments not performed.

Maintain a single living implementation/acceptance matrix tied to this blueprint. Use status vocabulary such as `NOT_STARTED`, `IMPLEMENTED_TESTED`, `LIVE_VERIFIED`, `PARTIAL_EVIDENCE`, `EXTERNAL_BLOCKED`, `FAILED` and `NOT_APPLICABLE`, with engineering status separate from live status. Record actual count/denominator and test revision; do not invent completion percentages. Mark completion only when applicable gates pass; optional unsupported advanced features must be safely withheld and explicitly documented. A safe withheld valuation is correct behaviour, but not proof that live valuation coverage has been achieved.

At review, ChatGPT checks diffs, financial reasoning, source boundaries, privacy, UX and acceptance evidence. Codex resolves independently fixable defects within the same batch. Request the owner only for genuine decisions, source entitlements, local authenticated actions or missing private inputs that cannot be safely inferred. Do not ask the owner to run repetitive diagnostic commands that Codex can execute locally. Merge only after appropriate review and CI; verify deployed revision and preserve local data with the existing backup/migration procedure.

## 15. Completion definition

Fragment 1 is successful when an ordinary beginner can open ATLAS, understand their equity portfolio at a glance, select any holding, understand the reason for its condition and the evidence-supported next move, and explore entry/averaging, targets, downside, outlook, risks or detailed evidence within one additional interaction. The system must automatically maintain and revalidate the research without flooding the user with notifications. It must respect actual position, known goals, capital and risk constraints, distinguish uncertainty and withhold unsupported conclusions, and remain research-only. Passing tests and a polished interface are necessary but not sufficient: verify against actual local holdings and disclose remaining external evidence limitations.

**Principle:** Research deeply. Decide conditionally and intelligently. Explain visually. Notify selectively. Protect the user's data and capital constraints.

---

## Start instruction for Codex

Read this blueprint in full and treat it as the frozen product contract for Fragment 1. Inspect the existing repository and running local stack before editing. Begin with Batch 1 only. Reuse the current portfolio and stock engines, preserve owner-local manual equity holdings and all existing source/qualification safeguards, and exclude mutual funds and market-wide discovery from this work. Complete independently resolvable engineering tasks in the batch, run relevant tests and verify real held-equity evidence locally where authorized. Update the acceptance matrix with verified results and exact residual blockers. Do not start a parallel rewrite, hardcode example companies, fabricate data, weaken qualification, expose private information or perform broker actions. Report the resulting implementation and acceptance evidence for review before proceeding to Batch 2.
