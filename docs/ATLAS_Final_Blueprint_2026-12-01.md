# ATLAS — Personal AI: Final Product & Engineering Blueprint

**Revision:** 1 December 2026 | **Scope:** India-first personal financial intelligence | **Status:** Requirements baseline; not an implementation or release certificate

**Product promise:** One place to understand money, manage commitments, track investments and plan financial decisions — with minimum repetitive work for the user.

## 1. Product vision and binding decisions

ATLAS's existing market intelligence, stocks, mutual funds, holdings, SIPs, Portfolio Doctor and research engines are the base. Personal AI is the next integrated layer, not a separate app, duplicated portfolio, standalone private-finance route, or collection of disconnected calculators. Keep the research application usable with Personal AI closed. Reuse validated existing components and data contracts; replace only incompatible or demonstrably deficient parts.

Personal AI should perform five functions: **capture, understand, account, plan and notify**. The user should only need to authorize sources, supply missing information, confirm ambiguous classifications and choose actions. Guidance and accounting are read-only with respect to financial institutions: no automatic payments, transfers, orders, loan applications, tax filing, or other financial execution.

This revision supersedes conflicting personal-finance UX and product requirements in `ATLAS_3.0_Final_Blueprint.md`. It preserves the prior research-engine qualification, privacy, accounting, evidence and release gates. The requirement for automatic email/SMS capture is core, with explicit consent and supported acquisition only. Strict manual/pre-sanitized mode remains available. A previous preference for a local-only app is not a mandate to prevent deployment; the final hosting/sync architecture must preserve user-controlled encryption, owner isolation and private AI boundaries. No permission to send private data to external AI is implied. Existing implementation status must be independently verified; no module is considered complete merely because it has a screen, endpoint or unit test.

## 2. User experience — one right-side Personal AI panel

- Persistent **Personal AI** toggle in the ATLAS header/right edge. Open a docked, resizable right-side panel within the existing authenticated application. Desktop: retain a usable research dashboard to its left; narrow viewport: accessible overlay/sheet with a subtle backdrop when necessary. Expand if needed; minimize, reopen and restore last permitted session state. No forced new route, second login, second app or standalone iframe in the normal workflow.
- Panel scroll independent of research dashboard. No overlapping controls, clipped charts, horizontal scrolling on ordinary viewports, body-scroll regressions, or focus loss. Respect current light/dark appearance and keyboard navigation; balance masking applies to the entire application. Lock sensitive data after configured inactivity; do not keep plaintext visible on account switch or logout. Keep connection setup in a dedicated settings area, not the daily dashboard.
- Default home: selectable period (month, year, custom), income, expenses, investment contributions, available cash flow (distinct from actual balances), category-wise donut with drill-down, income/expense trend, important upcoming commitments and a small prioritized attention area. Show only useful populated information. Do not flood the home with all modules, empty tables or diagnostic labels. Unknown/stale/incomplete values are not zero.
- Compact action icons/buttons: Transactions; Budgets; Accounts; Wealth & P&L; Loans & EMIs; Money Lent/Borrowed; Goals; Tax; Financial Doctor; Reports; Connections/Settings. Click opens its subview inside the panel; back returns to home retaining filters. Keep accessible labels, tooltips and concise visual charts. One primary action per screen. Persistent Ask ATLAS input can open relevant subviews and explain values.
- Onboarding: explain source coverage, request minimum permissions, set account aliases and opening balances, optionally import historical data, ask only essential preferences, progressively collect tax regime and goals. Do not require source setup to explore manual functionality. Real and synthetic records never mix; synthetic examples available only in explicit test environment.

### Screen contracts

| Surface | Primary visual and action | Drill-down / details |
|---|---|---|
| Personal AI Home | Income/expenses cards, monthly trend, expense donut, attention inbox | Period filter, category, transactions, next due |
| Transactions | Searchable activity list, review queue, filters | Individual receipt-like record, source, category, split, linked events, corrections |
| Budgets | Progress bars, actual/projected spending, remaining allowance | Category ledger, limits, alert history, exceptions |
| Accounts | Alias-based balances, sync coverage, reconciliation | Account activity, opening/closing balance, missing history |
| Wealth & P&L | Allocation, net worth trend, realized/unrealized summary | Holdings, lots, trades, prices, valuations, fees, income |
| Loans & EMIs | Outstanding debt, monthly obligations, upcoming dates, repayment progress | Terms, amortization, payment history, missed/partial, scenarios |
| Money Lent/Borrowed | Receivable/payable totals, due cards, repayment timeline | Alias, original amount, remaining balance, payments and reminders |
| Goals | Progress and target dates | Funding gaps, asset links, affordability, alternative plans |
| Tax | Regime comparison, projection, filing checklist | Eligible deductions, income heads, tax lots, draft schedules, sources |
| Financial Doctor | Priority actions, explainable indicators and trends | Inputs, assumptions, proposed action, historical results |
| Reports | Period charts, category and wealth comparisons | Reconciled totals and sanitized export |
| Settings | Connections, data coverage, privacy, appearance | Permission revocation, recovery, account matching and alerts |

All screens must have loading, genuine empty, partial, stale, disconnected, denied, error, recovery and success states. Each button must be functional. Chart totals reconcile with filtered records, and charts have accessible text alternatives.

## 3. Automated income and expense capture

### 3.1 Source connectors

Automatic ongoing sync after user authorization is a core functional requirement, not an upload-only workaround.

- Email: supported Gmail/Outlook official read-only APIs; user-selected dedicated labels/folders, sender/template allowlist, date range and financial-message filters. OAuth enrollment, secure token storage, refresh/expiry, revocation, incremental cursor, bounded historical backfill, retries and rate limits. No whole-mailbox ingestion or attachments by default. Explain if provider scope is broader than the selected folder; enforce application restrictions independently.
- SMS: supported native/device permission and user consent for bank/payment alerts only; Android or other supported acquisition path validated against platform/store restrictions. Do not claim universal iOS/desktop SMS access. If a platform cannot authorize automated capture, show unsupported status and offer a consented compatible bridge or sanitized import. Build supported connector path end-to-end; file import is a fallback, not a substitute for working automation where supported.
- Statements and broker records: authorized structured historical trade and cash-flow imports, sanitized files, existing read-only integrations. No bank credential harvesting, bank linking without a new explicit authorization, unrestricted browser scraping, or broker execution.
- Cash and offline payments: quick manual entry and cash count; no invented transactions for unobserved purchases. User can add, edit, split and reverse records.
- Capture salary, bonus, interest, dividends, debit/credit card, UPI, wallet, bill, insurance, reimbursement, refunds, investment flows, bank charges, fees, loan receipts/repayments and transfers. Distinguish confirmed, pending, failed and reversed events. Avoid inferring balances from alerts alone.

### 3.2 Processing pipeline

`Authorized source → isolated metadata filter → transient permitted-content parsing → sanitized record → durable encrypted queue → validate/idempotency → cross-source match → event accounting → category classification → review if ambiguous → ledger posting → recompute charts/budgets/commitments → deduplicated notification`

Use integer minor units or exact decimal arithmetic; INR default, currency explicit, no silent FX. Distinguish transaction time, received time, posting time and sync time. Source receipt with opaque local token, type, date, value, validation and match status (not raw email/SMS). Stable keyed source-local dedupe tokens; no raw source IDs in core. Durable cursors and retry backoff; no duplicates on restart, no lost items on overlapping backfills, no deletion of older events because recent source selection changes. Failed imports never overwrite last good data. Show source status, last successful sync, earliest date, gap, imported/review counts and next retry; clear recovery action. Automatic healthy startup without repeated manual retry.

### 3.3 Privacy within capture

Default strict mode accepts only pre-sanitized/structured inputs. Opt-in automatic bridge is allowed to transiently process selected message content in an isolated source boundary, not to retain it or send it to a model. Narrow source permissions, metadata-first filtering, no OTP/PIN/security messages, no loading remote HTML/images/links or arbitrary attachments. Raw bodies, full or masked account/card identifiers, UPI addresses, reference numbers, PAN/Aadhaar, personal contact identities, credentials and unrelated messages must not enter the core ledger, logs, model, crash reports, telemetry or backups. Use random owner-scoped account IDs and user-assigned aliases. Merchant classification may emit a vetted public merchant code/normalized display label (e.g. Flipkart, IRCTC) from an approved mapping, not arbitrary counterparty text; encrypt that derived data and never export it to external AI. Person-to-person transactions use a generic label or user-entered non-identifying alias. This is a deliberate refinement of the older broad-category-only contract to enable the requested merchant-level analytics; raw identity remains prohibited. Unknown templates fail closed or go to a safe local review. Grant, scope, pause, revoke and delete controls are mandatory.

## 4. Accounting foundation and transaction protection

One authoritative owner-scoped journal with balanced postings per currency and source linkage; separate asset, liability, income, expense, transfer and investment flows. Corrections are versioned/reversible; retain audit history and original normalized event, not raw message. Use confirmed and provisional totals separately; missing data does not imply zero. Prevent duplicate journal posting under concurrent imports and edits.

| Event | Treatment |
|---|---|
| Salary, bonus, earned interest | Income according to verified classification |
| Purchase | Expense or capital acquisition according to purpose |
| Own account transfer | Debit one account, credit another; neither income nor expense |
| Cash withdrawal/deposit | Transfer between bank and cash wallet |
| Credit card purchase | Expense and liability increase |
| Card bill payment | Cash decreases, liability decreases; no repeat expense |
| Loan received / money borrowed | Cash increases, liability increases; not earnings |
| Loan/EMI principal repaid | Cash decreases, liability decreases; not consumption expense |
| EMI interest, penalty, processing fees | Expense, distinguished from principal |
| Money lent | Cash decreases, receivable increases; not ordinary expense |
| Lent principal recovered | Cash increases, receivable decreases; not income |
| Interest earned on lending | Income, separately tracked for tax |
| Investment contribution | Cash-to-asset allocation, separate from spending |
| Investment redemption / sale | Return of capital and realized profit/loss separately |
| Refund / reimbursement | Link original and adjust appropriate expense, not ordinary salary income |
| Reversal / failed payment | Reverse original or exclude unconfirmed event |
| Duplicate SMS + email + statement | One economic event with multiple evidence links |

Self-transfer detector uses known account ownership, amount/currency, opposite direction, time window and explicit evidence; handles cards, wallets, broker funding, ATM, own-account transfers. A lone debit or same-value pair is insufficient proof. Notify for ambiguous candidate; do not auto-merge unrelated transactions. Preserve ability to confirm/reject, undo, split and reconcile historical corrections. Investment, loan and goal links must recompute without doubling cash movement. Reconcile opening balances and actual account closing checks. Coverage labels indicate which accounts/periods are incomplete.

## 5. Category intelligence and permanent payment reference

Hierarchical taxonomy (expandable, owner-customizable): Shopping (Flipkart, Amazon, electronics, clothing); Travel (bus, train, flights, cabs, hotels); Food (restaurants, delivery, cafes); Groceries; Household (rent, utilities, appliances, maintenance); Vehicle; Healthcare and fitness; Education; Personal care; Entertainment and subscriptions; Family/gifts; Insurance; Taxes and fees; Interest and finance charges; Other/custom. Income categories: salary, bonus, interest, dividends, rent, business/other verified earnings. Transfers, debt principal, capital flows, cash and unclassified records are event types, not disguised consumption categories.

Classification order: explicit user rule/correction → high-confidence audited merchant/template rule → bounded local inference → review. User corrections may be remembered as consented owner rules, with preview of future matches, effective date, undo and no accidental retrospective rewriting. Confidence must be calibrated; unknown personal payment asks the user whether it is food, family support, loan, self-transfer, shared expense or another purpose. If type confirmed expense but category unknown, include in uncategorized expenses; if type uncertain, report review amount separately rather than misstate spending.

### Mandatory drill-down behavior

Every category/subcategory and total chart segment opens its **complete matching transaction history** for the selected date range. Show date, amount, payment method, normalized merchant/alias, account alias, type, category, confidence/status and source kind. Click an individual entry for normalized evidence, links to transfer/refund/EMI/loan, notes (sanitized/user-controlled), audit history and correction actions. Never expose raw messages or sensitive identifiers. Search and filter by date, account, category, amount, payment type, direction, status and source; sort, paginate and export sanitized records. Month/year/all-time views; parent totals equal child totals, splits sum to original; no double counting. A user can retrieve an old train ticket payment, household purchase, loan installment or refund without scrolling through emails. Records remain available after closing and reopening the app, subject to user retention/deletion policy.

Analytics: category share, merchant-level spend for approved merchant codes, trend, biggest changes, recurring vs discretionary, necessary vs optional (user override), period-over-period comparisons and category-based suggestions. Show net refunds distinctly and comparison coverage; never hide unclassified amounts.

## 6. Monthly/yearly budgets and savings discipline

- Overall spending budget, category budgets, monthly and yearly investment contribution targets/caps, minimum savings goal; optional salary-cycle periods and rollover. Make overlapping totals and categories clear. User selects planned amounts, period, alerts and whether rollover is enabled.
- Separate income, consumption, capital contributions, debt-principal payments, cash flow and available balances. Net cash flow is not account balance or free investable capital. Reserve for upcoming EMIs, bills, taxes and goals; avoid counting linked obligations twice.
- Progress bars, projected overspend using transparent assumptions and coverage, safe-to-spend estimates, forecast month-end/year-end, trends against income. Configurable thresholds (proposed defaults 80%, 100%, projected breach) and deduplicated alerts. Provide small actionable adjustments (reduce discretionary spending, change plan, defer nonessential purchase) without shaming or automatic movement of money.
- Drill down each budget to actual qualifying ledger entries, upcoming planned commitments, refunds and rule changes. Reclassification, late import and reversals recalculate budgets and resolve obsolete warnings. Track user changes and actual improvement, with annual/monthly reports and configurable notification quiet hours.

## 7. Loans, EMIs and personal borrowing/lending — mandatory module

### 7.1 Formal loans and EMI commitments

Support home, car, education, personal, consumer-durable loans, credit card EMIs, business loans where applicable, and user-defined liabilities. Manual entry always available; sanitized lender/bank imports may reconcile payments but must not silently alter contractual terms.

| Required field / behavior | Contract |
|---|---|
| Loan identity | Owner-scoped random ID, non-sensitive lender alias, loan type, optional linked asset and account |
| Principal | Original borrowed amount, disbursement date, currency; opening outstanding and as-of date for incomplete histories |
| Contract terms | Annual interest rate, fixed/floating, interest method (reducing balance / flat / contractual), fees, tenure, frequency |
| Schedule | Start date, first due date, monthly day/frequency, maturity/end date, expected installment, interest reset events, date conventions |
| History | Opening/disbursement, each due installment, actual date/amount, principal, interest, fees, prepayment and adjustments |
| Status | Active, upcoming, partial, paid, overdue, disputed, restructured, closed; closure requires verified balance/settlement |
| Overview | Principal outstanding, amount repaid, interest/fees paid, upcoming installment, next due and expected payoff |
| Exceptions | Partial payments, late fees, missed installments, moratorium, floating-rate resets, tenure changes, part/full prepayment, foreclosure |

Generate a deterministic schedule from verified contract terms (or accept lender-provided/manual schedule when terms differ). Rounding, last installment, month-end dates, leap years, rate changes and extra payments must follow disclosed terms. Do not infer principal/interest split when rate, basis or terms are unknown; record actual payment and flag unresolved allocation. Forecasts are not lender statements. Maintain original plan, revised schedule, actual payment history and reconciliation differences.

Automatic matching: compare captured payment to known loan/account/date/amount and due installment; high-confidence match posts once and updates principal/interest; otherwise ask. Multiple payments can satisfy one installment and one payment may cover multiple dues only with evidence. Never mark paid from reminder dismissal or mere calendar passage. Prevent duplicate classification as expense plus EMI. A missed payment is not an actual cash outflow. Current month commitments include unpaid due amounts plus forecast later payments without double counting already paid ones. Show month/year/lifetime debt-service and interest charts with transaction drill-down.

Reminders: proposed defaults 7 days, 3 days, due date, and overdue reminder; user can customize, snooze, disable or mark for review. Cancel after verified settlement; alert if payment partially covers due, overdue, schedule discrepancy or rate reset. Notification click opens exact loan/payment, not generic home. Use timezone-aware dates, quiet hours, persistent dedupe and privacy-safe notification previews. No automatic payment or messages to lender.

Decision support: compare current plan vs user-entered prepayment/refinance scenarios, EMI reduction vs tenure reduction, total interest and fees, remaining liquidity and emergency reserve. Show assumptions, verified loan terms, possible charges, and action steps. Never encourage draining needed reserves or treat estimated savings as guaranteed. Loan closure and credit card settlement remain user-controlled.

### 7.2 Money borrowed and money lent (informal loans / IOUs)

Separate **Money I owe** (payables) from **Money owed to me** (receivables). User can create a record in seconds: direction (borrowed/lent), non-identifying person alias, principal, date, due date or no fixed date, optional installment plan, interest-free or explicit agreed interest terms, notes limited to necessary non-sensitive details, and linked wallet. Support both one-off and recurring repayments, partial recovery, multiple loans to/from same alias, extension, disputed balance, forgiveness/write-off with confirmation, and closure.

Example acceptance fixture: user lends ₹10,000, receives ₹3,000 back, outstanding receivable ₹7,000. The ₹10,000 is not a consumption expense and ₹3,000 is not earnings. If separately documented interest of ₹200 is paid, record ₹200 as interest income. Conversely, borrowing ₹20,000 is not salary/income; repaying principal reduces liability. Use exact postings and distinguish recoverability uncertainty from confirmed cash. Do not count expected collection as available cash or guarantee recovery. No unsolicited communication, contact scraping or automatic debt collection.

User can record a repayment from an existing imported payment rather than create a duplicate, inspect complete history, see original amount/principal/interest/remaining amount, set a reminder even for no fixed due date, mark dispute, revise schedule, undo correction and export a sanitized reference. Reminders to the user only. Show totals by alias/direction, due this month, overdue, lifetime principal advanced/received/repaid and verified interest. Include net receivable/payable in wealth once, with uncertain collectability clearly labeled.

### 7.3 Unified financial calendar

Combine EMIs, informal debt reminders, card bills, rent, utility bills, subscriptions, insurance renewal, SIPs, tax deadlines, FD/RD/bond maturities, planned goals and other commitments. Label forecast vs confirmed date. Day/week/month views, next 7/30/90 days, overdue and priority. Link every event to its underlying record and payment history. Calendar is a single source for expected cash-flow commitments, not a second expense ledger. Support manual additions and snooze; reschedule with audit trail and recalculate projections.

## 8. Wealth and investment guidance

Automatically reuse existing stock/MF holdings, SIPs, latest verified market prices, NAV, research conclusions and portfolio risks. Do not request duplicate user entry or expose private holdings to public AI providers. Reconcile instruments and lots across multiple brokers and exact MF scheme/plan/option; do not duplicate holdings represented in both imported statements and existing portfolio.

Additional assets: ETFs, bonds/T-bills, FD/RD, PPF/EPF/NPS and other eligible government savings schemes, physical gold/silver, property, cash, receivables, custom assets. Each asset has owner ID, acquisition date, invested cost, quantity/units, currency, valuation method, current value/as-of/source, income, charges, associated loan, realized/unrealized status and history. Match acquisition to an existing ledger transaction or create one only with evidence. Fixed income supports coupon, contractual accrual/payout, maturity, redemption, penalties, credit/insurance risk and tax. Illiquid values are manual/estimated with date; no invented live property quote.

Physical gold example: record 10 g, purity, buying rate or total acquisition cost, purchase date, charges. Public price feed supplies indicative matching INR weight/purity benchmark at known timestamp, cached independent of private user holdings. Calculate current indicative value, unrealized P&L and return, with resale spread/charges separately if known. Partial sale creates lot realization and remaining quantity. Do not confuse jewelry retail purchase, spot benchmark and realizable dealer value. Metals held through ETFs remain separate securities; avoid duplicate valuation. No automatic financial execution.

Investment planner: first ask goal, horizon, available capital, loss capacity, risk preferences, liquidity, debt/EMIs, tax situation, reserves and upcoming expenses. Use verified cash-flow and asset data, not assumed available funds. Compare stocks, mutual funds, FD/RD, bonds, eligible government schemes, gold/silver, property, cash or debt reduction based on suitability, expected risk, fees, taxes, lock-in and diversification. Show feasible allocation ranges, scenarios, contribution plans, downside cases and understandable alternatives. Reuse only evidence-qualified ATLAS research for named investment recommendations; watch-only or unverified opportunities must remain labeled. No guaranteed returns or investment recommendations unsupported by evidence, no forced risk escalation, no hidden product incentives. Regulated public distribution and provider licensing are separate gates.

## 9. Lifetime profit/loss and account reconciliation

Maintain a persistent multi-account, multi-broker investment transaction journal, not only current holdings. Ingest historical buys, sales, transfers, corporate actions, distributions, dividends, coupons, interest, charges and taxes when supplied by authorized sources. Link imported records with source-local IDs and detect duplicates; verify opening positions and lot quantities. Partial exits, stock splits, bonuses, mergers/demergers, rights, transfers and reinvestments require appropriate verified basis adjustments. FIFO or applicable rule must be chosen by context and financial period; performance basis and statutory tax basis may differ.

Display separate lifetime, financial-year, calendar-year and custom-period totals:
- Total realized positive gains; total realized losses (absolute magnitude); net realized P&L = positive gains − losses.
- Open positions: unrealized gains, unrealized losses, net unrealized P&L based on reliable valuation and remaining basis.
- Dividend, interest/coupon and other investment income; transaction fees/taxes with clear treatment and no double deduction.
- Overall economic return = realized + unrealized + investment income − costs not already included; distinguish pre-tax from after-tax and show coverage. Separate external contributions/withdrawals from gains. CAGR/XIRR only when appropriate complete dated inputs exist.

Show current positions plus closed investments and their full transaction history. User can navigate by asset, category, broker/account, year and realized/unrealized. Include audit of each lot, basis, date and gain calculation. Unknown basis, corporate-action mismatch, conflicting aliases, missing trades or price staleness block definitive outputs rather than guessing. Net worth = reconciled assets less liabilities, not cumulative contributions or P&L. Never treat cash flow as total wealth.

## 10. Tax intelligence and manual return preparation

India-first. Ask applicable financial/assessment period, residency, relevant income types, tax regime preference/eligibility and other required facts; compare eligible regimes when appropriate. Store versions of rules with authoritative source and effective dates. No hardcoded evergreen thresholds, deductions, rates or ITR-form eligibility. Validate official rule examples and independently reviewed fixtures. Do not calculate final liability if material inputs or evidence are missing; present provisional ranges/checklist as appropriate.

Support salary, bonus, interest, dividends, rent/property, capital gains across eligible asset classes, other relevant income, TDS/advance tax, refunds, eligible deductions/exemptions, surcharge/cess, set-off and carry-forward loss rules, special-rate treatment and broader ITR eligibility. Reconcile Form 16, AIS/TIS, Form 26AS, broker statements and other sanitized tax facts; separate actual paid taxes from estimated liability. Show monthly/yearly tax projection, deductions used/remaining where applicable, capital-gains chart, regime comparison and planned commitments. Explain alternatives such as PPF/NPS/eligible schemes only if tax-year, regime, limits, suitability and lock-in rules support them. Do not encourage purchases solely for deductions.

Generate a reviewable draft return-preparation worksheet with eligible form recommendation, income-head and schedule mapping, amounts, source/coverage, missing facts, calculations, official procedure checklist and copyable entries. Where official validated schema, eligibility and tools support it, offer a compatible sanitized draft artifact; never claim official filing readiness before verification. No PAN/Aadhaar or e-filing credentials required in core; user enters confidential identifiers directly on official portal and manually reviews, submits and verifies return. Complex cases refer to qualified tax professional. No automated filing or e-verification.

## 11. Real-life planning and useful everyday features

| Module | Required practical outcome |
|---|---|
| Financial Doctor | Explainable actionable financial health, missing coverage, prioritized improvements, monthly improvement history |
| Emergency reserve | Estimate essential-expense coverage including EMIs, income stability and near-term obligations |
| Financial goals | Car, home, education, marriage, travel, retirement, custom; target/date/inflation, linked funding, contribution feasibility |
| Purchase affordability | Compare cash/loan/deferral, full ownership cost, reserves, existing commitments and goal trade-offs |
| Cash-flow forecast | 30/60/90-day scenarios, confirmed vs expected receipts, shortfall risk, no guarantee of future income |
| Loan intelligence | Repayment, prepayment, refinance and debt reduction, described in section 7 |
| Credit card management | Statement balance, due date, payment history, interest/fees, utilization and duplicate payment protection |
| Subscription & bills | Detect recurring merchants, price changes, renewals; user confirms recurring pattern, suggests review rather than cancels |
| Protection | Insurance coverage gaps, premium/renewal, nominee/checklist without identity retention, fraud education |
| Salary and lifestyle | Salary/bonus growth, spending vs income, savings discipline, lifestyle inflation and trends |
| Family/shared expenses | Split payments, reimbursements, family support, optional shared allocation with consent; no hidden cross-user access |
| Retirement | EPF/PPF/NPS/pensions, inflation, longevity, withdrawal/stress scenarios with transparent assumptions |
| Property journey | Down payment, rent vs buy, loan, ongoing costs, state-specific documentation/legal review; no automatic title assurance |
| Scenario simulator | Job loss, salary changes, purchase, additional EMI, goal changes, market downturn; do not mutate ledger from simulations |
| Reports | Monthly/yearly/lifetime summary, cash-flow statement, net worth, expense breakdown, investment/debt/tax reports, sanitized export |
| Knowledge assistant | Officially sourced product/procedure education for banking, loans, investments, insurance, tax and property |
| Documents | Optional user-controlled encrypted sanitized facts/checklists; no unrestricted raw document storage or collection by default |

## 12. Personal AI intelligence and proactive guidance

One shared context builder from reconciled ledger, holdings, research, budgets, debt, calendar, goals, tax and validated knowledge. Local deterministic tools compute every financial result; approved local model may interpret natural language, plan multi-step tool calls and synthesize plain-language explanations. Do not use an LLM to invent figures, transaction categories, legal eligibility, P&L or score. External AI providers used only for public research, never private financial facts, private portfolio-derived tickers, private prompts, embeddings or summaries. No fallback to cloud for private reasoning. If local model unavailable, deterministic routes remain useful and disclose limitation. Treat all incoming public content and transaction messages as untrusted data, never instructions.

Support compound questions (e.g., "Can I afford a car while paying EMIs and continuing my SIPs?") with a unified response: direct answer or uncertainty, key numbers, evidence dates, scenarios, assumptions, tradeoffs, recommended small steps and links to relevant records. Ask only missing information that materially changes outcome. Suggested edits to budgets/records require explicit user confirmation and are reversible. No broker, payment or tax execution.

Proactive triggers: unclassified activity, possible self-transfer, duplicate/incorrect source match, approaching/overdue debt, spending projection or breach, missed SIP, low liquidity, insurance/FD maturity, tax deadline, unexpected bill, financial goal deviation, portfolio risk or qualified research change. Automatic background recompute after committed events and scheduled checks where consented. Daily/weekly/monthly briefing configurable; prioritize material developments and suppress duplicates. Explain why the alert matters, what is known, what the user can do; sensitive lock-screen preview optional/off by default. Historical recommendations record inputs, timestamp, user choice and measurable later outcomes (not causality claims).

Financial health: transparent versioned metrics across reserve, debt burden, budget, savings, investment discipline, diversification, goals, tax planning and protection; show component inputs and coverage. If data inadequate, no precise composite score. Do not rank user's worth or shame financial setbacks.

## 13. Appearance and adaptive themes

Preserve ATLAS themes and appearance controls. Support light/dark, user-selected accents, optional adaptive theme based on sustained financial trend (Growth, Stable, Attention, Recovery), accessible contrast and manual override. Smooth transitions respecting reduced motion. No theme change that blocks scroll, hides data, reveals sensitive status to others without opt-in, or reacts to minute-by-minute market changes. Keep status text/icons in addition to color. Sidebar inherits current appearance; charts use meaningful consistent colors and no visual clutter.

## 14. Architecture, data and interfaces

Reuse current React/Vite frontend, Spring Boot backend, Python intelligence, PostgreSQL and Redis where appropriate. Inspect actual repository and parallel PRs before changing code. Normal UI is one authenticated owner context; public and private data planes isolated. Existing stock research and current data feed remain intact. Prefer compatible migrations and adapters, not separate stacks. Developer Compose runtime is not production certification. Final deployment may be local or owner-encrypted hosted/sync; hosted processing must never give the operator plaintext or decryption keys by default. Any new remote plaintext processing requires separate explicit privacy approval and security review. No general private-data cloud AI. Source bridge owns restricted provider credentials; financial publisher may write only its owner's sanitized encrypted inbox, cannot read ledger; key rotation, revocation, idempotency and conflict handling enforced.

Canonical entities (map to existing schema, avoid duplicate tables): owner/profile, account/wallet, source connection, sync job/cursor, normalized event, evidence receipt, transaction, posting, match link, review item, category/subcategory/rule, budget, asset, lot, investment trade, valuation, liability, loan contract, installment schedule, repayment allocation, personal receivable/payable, goal, planned commitment, calendar event, tax fact/rule/period, scenario, notification, knowledge record, consent, privacy audit. Every private entity owner-scoped; public catalog separate. Contracts carry currency, version/revision, timestamps, status, evidence/coverage and idempotency key. Domain events after durable commit drive analytics, reminders and reconciliation; transactional outbox or equivalent durable queue, retry/dead-letter/recovery, no plaintext sensitive queue payloads. Lock/unlock behavior and background-key lifecycle must be explicit; if locked, keep permitted encrypted source captures queued, not lost, with guidance unavailable until authorized processing can occur. Never claim background analytics while locked if keys are not available.

API groups (proposed contracts, use existing endpoints/adapters where compatible): `/finance/overview`, `/transactions` (filter, detail, review, correction, reconciliation), `/accounts`, `/budgets`, `/wealth`, `/investment-journal`, `/loans`, `/loans/{id}/schedule`, `/loans/{id}/payments`, `/personal-debts`, `/calendar`, `/goals`, `/tax`, `/doctor`, `/notifications`, `/sources`, `/settings`, `/reports`, `/assistant`. Enforce owner/session binding, exact schema validation, authorization on object IDs, optimistic revision, no-store on private responses, origin/CSRF controls, bounded pagination, cancellation on logout/account switch, safe deletion and stable contract versions. Scheduler for source sync, retry/backfill, public prices/rules, due reminders, recurring detection, budget and forecast refresh, research joins and periodic briefings. Resource usage measured on Apple Silicon dev target; bounded concurrency, backpressure, cached computation and low idle overhead.

## 15. Privacy, security, public evidence and governance

Preserve the prior strict-mode and opt-in bridge boundaries. Encrypt records, queues, backups and logs containing permitted private fields with vetted libraries and owner/device-controlled keys; keystore wrapping where applicable, rotation, recovery and timeout. Keep source tokens isolated; no raw content or secrets in core, external models, analytics, support or PRs. Least privilege, owner isolation, revoke/purge, backup/restore and incident process. Test cookie/session swaps, stale writes, tampered ciphertext, replay, CSRF/XSS, DNS rebinding, SSRF, malicious email/template, parser/model injection, proxy/egress, metadata and crash leakage, unauthorized admin, stolen device and supply-chain risks. No general network route for private model/datastore; enforce actual host/container egress, not merely promises. Public fetchers cannot receive private queries. No absolute security guarantees; residual risks and recovery limits documented. No default raw source retention or vendor-held recovery keys.

Public prices and knowledge from official/licensed feeds with provenance, retrieval/effective date, freshness, version, supersession and reviewed applicability. Starting authorities: Income Tax Department/CBDT, RBI/DICGC, SEBI, NSE/BSE, AMFI, EPFO, PFRDA/NPS Trust, India Post/MoF, IRDAI, BIS, India Code and state RERA/registration offices. Verify current rules, data licenses, authorization terms, DPDP and CERT-In applicability, and regulated research/advice obligations before enabling commercial/public features. This document asserts no current rate or legal entitlement. Unknown/stale/conflicting evidence blocks definitive output; distinguish education, hypothetical scenario and qualified recommendation. Maintain independent reviewed fixtures and rollbackable rule versions.

## 16. Implementation sequence and dependencies

Use this dependency order, not a series of isolated prototypes. P0 means fundamental product reliability, not a reason to defer the rest of the scope indefinitely. Build cohesive vertical slices through storage, business logic, UI and real integration. Keep the existing engine working throughout.

| Phase | Deliverable | Exit evidence |
|---|---|---|
| P0-01 | Repository gap audit and shared owner context | Map every requirement to existing code, missing work and test; preserve existing investment regression baseline |
| P0-02 | Personal AI sidebar and navigation shell | Actual existing ATLAS opens, toggles, resizes, minimizes; no new app/login; real data states; baseline responsive tests |
| P0-03 | Canonical journal, accounts and migration | Balanced exact postings, compatible historical migration, owner isolation, backups and idempotency |
| P0-04 | Authorized email/SMS capture and durable sync | Supported connector enrollment/refresh/revoke, recurring ingestion and historical backfill; real permissioned fixture and recovery |
| P0-05 | Dedup, classification, self-transfer and corrections | Adversarial labeled fixture, no double posting; review notifications; category drill-down and audit trail |
| P0-06 | Money analytics and budgets | Actual charts populated from reconciled data, limits and notifications, period filters and underlying transaction references |
| P1-01 | Loans/EMIs, personal debts and calendar | Actual schedules, repayments, matching, partial/late/closure, reminders and cash-flow/wealth integration |
| P1-02 | Unified wealth and lifetime P&L | Existing holdings reused; manual gold/FD/etc.; actual prices where supported; all-time lot/account reconciliation |
| P1-03 | Goals, liquidity, investment guidance and Financial Doctor | Feasible scenarios incorporating debt, reserves, tax and qualified research; complete input/evidence checks |
| P1-04 | Tax center and return preparation | Period-specific reviewed calculations, reconciliation, draft worksheet and manual filing journey |
| P2-01 | Proactive assistant and remaining everyday features | Multi-domain context, durable alerts and monthly review, recurring bills, insurance, retirement, property, family and scenarios |
| P2-02 | Adaptive appearance, performance and accessibility | Responsive visual polish, user-controlled themes, bounded resource consumption, real user task testing |
| Release | Privacy, security, platform/provider and regulatory acceptance | Full CI, real runtime acceptance, independent review, restore/recovery, enabled-feature manifest and rollback |

Email/SMS provider approval, user authorization, actual statements, missing contract terms and credentials are legitimate external inputs; design, connectors, permission flows, migrations, tests, failure handling and UI are engineering work and must not be postponed because inputs have not yet been supplied. Do not enable an unverified live connector or process real private data until required gates pass. Report unsupported platforms accurately. Complete all implementation phases that are within engineering control, not only the first workstream.

## 17. Final acceptance matrix — required working user journeys

| Gate | Scenario and exact outcome |
|---|---|
| UI-01 | From authenticated existing ATLAS, open right-side Personal AI, minimize/reopen and resize. Main research still works. No separate route/app. Navigate between subviews and return retaining period filters. |
| UI-02 | Desktop and narrow screen, light/dark and optional adaptive modes, keyboard, focus, contrast, privacy mask, reduced motion, no overlap/scroll regression. |
| UI-03 | Default home contains real summary cards and charts, a few meaningful alerts and navigation. No dummy numbers or walls of unavailable data. Every visible action works. |
| SRC-01 | Authorize supported email connector; approved synthetic or consented test payment is automatically captured on next sync without manual import; refresh, revocation and incremental historical backfill work. |
| SRC-02 | Supported SMS path extracts allowed financial event after OS consent, blocks unrelated/OTP/security messages; unsupported platform displayed explicitly. |
| SRC-03 | Network outage, expired token, restart, cursor overlap, throttling, malformed message and repeated batch: no dropped confirmed record, no duplicate, safe recovery and status. |
| LED-01 | Same ₹1,000 purchase from email and SMS plus statement is exactly one expense; two independent same-value payments remain separate. Concurrent retries cannot double post. |
| LED-02 | Transfer ₹10,000 between own wallets: combined income and expenses unchanged; wallet movements reconcile. Ambiguous transfer generates review, no unjustified merge. |
| LED-03 | Card purchase ₹2,000 and card repayment ₹2,000: consumption expense ₹2,000, not ₹4,000. ATM transfer and deposit similarly do not create income/expense. |
| LED-04 | ₹1,000 expense and ₹200 matched refund: net expense ₹800 with both original and refund visible. Failed/pending events not booked as final; split amounts reconcile exactly. |
| LED-05 | Reconcile opening/closing balances across multiple accounts; missing/unconfirmed balance marked partial, never assumed from email notifications or shown as zero. |
| CAT-01 | Approved merchant codes map to correct categories; person-to-person unknown goes to review. User correction creates only authorized rule; undo/reclassification safely updates analytics. |
| CAT-02 | Select travel → train → historical payment: list and detail match filtered chart totals. Date/account/category/source search, pagination and export work. Parent totals match splits and children. |
| BUD-01 | Budget ₹5,000, qualifying spending ₹5,600: overspend ₹600. Refund/correction recomputes. Monthly and annual expense/investment limits separate; alerts dedup and snooze work. |
| LOAN-01 | User enters a monthly EMI loan with start/end dates, due day, contract terms and amount. Generated schedule matches independently computed reference and lender rounding; dates and final principal reconcile. |
| LOAN-02 | Example installment ₹10,000 = ₹8,000 principal + ₹2,000 interest: cash outflow ₹10,000, debt reduction ₹8,000, expense ₹2,000. Existing imported debit matched once. |
| LOAN-03 | Partial/late payment, extra principal, fees, rate change, revised maturity, month-end/leap-year schedule and final closure correctly reconcile; missing split withheld, not invented. |
| LOAN-04 | Upcoming unpaid EMI appears in calendar and cash-flow forecast, reminder delivered to user once; payment cancels future reminders for that obligation, partial/overdue remains visible. |
| DEBT-01 | Lend ₹10,000 and recover ₹3,000: receivable ₹7,000, no ordinary expense or income. Add verified ₹200 interest: interest income ₹200. History, reminder, partial payment and dispute actions work. |
| DEBT-02 | Borrow ₹20,000 and repay ₹5,000 principal: payable ₹15,000, no salary or consumption expense; interest separate. Multiple loans with same alias remain individually traceable. |
| CAL-01 | Loan/bill/SIP/FD/tax/goal schedule is one forecast view; actual settled obligation is not counted again, date/quiet hours and dedup survive restart. |
| WLT-01 | Current equity and MF positions and SIPs automatically show from existing engine, no duplicate entry; multi-account assets/liabilities and net worth reconcile. |
| WLT-02 | Synthetic gold 10 g at ₹7,500/g, reference ₹9,000/g: cost ₹75,000, indicative value ₹90,000, gain ₹15,000 (before charges). Purity, price provenance and as-of shown; test actual approved feed separately. |
| PNL-01 | Realized gains ₹10,000, realized losses ₹3,000: net realized ₹7,000. Open-position returns and investment income/costs separate, no cost counted twice. Historical closed positions preserved. |
| PNL-02 | Historical multiple brokers, partial lots, splits, dividends, transfers, corporate actions, charges, unknown basis and period-specific tax rule tests. Unknowns block definitive calculations. |
| PLAN-01 | Ask about buying a car while paying EMIs and SIPs: unified response accounts for liquidity, essential expenses, reserves, liabilities and goals; missing information disclosed; feasible alternatives compared. |
| PLAN-02 | Investment comparison uses goals, risk, timing, liquidity, eligible assets, taxes and actual qualified research. No invented products, prices or guarantees. Independent arithmetic fixtures pass. |
| TAX-01 | Approved official period-specific examples for eligible regimes, salary/interest, capital gains, deductions, losses, special rates and TDS reconcile; missing inputs clearly flagged. |
| TAX-02 | User generates reviewable draft worksheet, source-linked totals and manual filing checklist; no confidential identifiers needed; no filing action or misleading claim of official acceptance. |
| AI-01 | Multi-domain natural language, follow-up context, deterministic calculations, evidence links and safe local fallback; malicious content cannot instruct execution or private egress. |
| AI-02 | Proactive budget/due/goal alerts generated only from validated data, no repetitive notifications; financial health explanation and historical measurement, not arbitrary score. |
| KNOW-01 | Official rule/price provenance, versions, expiry and independent review verified; stale/conflicting rules block definitive publication. |
| PRIV-01 | Strict mode instrumented tests show no prohibited raw input; automatic bridge retains only allowed sanitized fields, never raw content or sensitive identifiers in core/models/logs/backup. |
| PRIV-02 | Actual network and DNS capture across UI, scheduler, private model, proxies, crash/failure paths: no observed unauthorized private data egress; public queries independent of private holdings. |
| PRIV-03 | Unauthorized users/admin, account switch, stale session, publisher read attempts, tampering and replay all denied. Lock, logout, key rotation, revocation and recovery correctly enforced. |
| SEC-01 | Relevant OWASP ASVS and desktop/local AI threat model, dependency/SBOM/secret scan, signed update/rollback where distributed, adversarial inputs, no unresolved critical/high findings. |
| OPS-01 | Full CI and genuine end-to-end run on supported environment, restart/recovery, migration compatibility, encrypted backup/restore and measured responsiveness/idle resource profile. |
| REG-01 | Current provider policies, data licenses, DPDP/CERT-In applicability and SEBI research/advisory/legal review; commercial regulated features disabled until independently approved. |
| PROD-01 | Evidence matrix maps each enabled feature to actual user workflow, test artifact, limitations, date and status. No blanket certification from unit-test counts or screenshots. |

The above extends rather than replaces the prior acceptance gates (including property checklist, protection/insurance, privacy deletion, secure update/backup, public-source integrity and legal review). Test fixtures are illustrative, not real user financial data or market quotes. A pass on synthetic data is necessary but not sufficient for live source acceptance.

## 18. Engineering handoff / master implementation directive

Treat this file as the controlling specification for Personal AI. Read repository `AGENTS.md`, `PLANS.md`, master specification, acceptance matrix, implementation status, original blueprint and the latest main/current relevant PR. Inspect actual frontend/backend/worker/schemas, not just documentation. Reconcile every requirement using status `implemented and verified`, `implemented but unverified`, `partial`, `missing`, `externally blocked`, or `not applicable on platform`; include path/API/test evidence. Preserve previously verified stock/MF research and existing data. Do not fork a second finance app or duplicate underlying holdings. Do not overwrite parallel unrelated changes.

Implement all missing engineering in dependency order; test after meaningful coherent slices, fix root causes, continue across modules instead of repeatedly returning a pending list after a small commit. Reuse valid components, remove obsolete conflicting UI only after migration/rollback path is verified. Build actual data-backed user workflows with automatic ingestion, reconciliation, history, EMI and personal debt tracking, unified analytics, guidance and alerts. No fabricated data, fake charts, decorative controls, weakened checks or hardcoded success status. Protect privacy and financial correctness ahead of feature claims. Keep independently unverified live integrations gated; user will supply necessary authorization and data through secure app flows, not in source code or prompts. Do not merge, deploy, force push, delete user data or execute financial actions without authorization.

Update repository master requirements, roadmap, acceptance matrix and implementation status with traceable evidence. Run focused tests, full regression and real application acceptance; document the actual commands, exact commit, failed/skipped checks, source coverage, remaining external dependencies and actions. Completion requires meaningful working outputs, not code volume. For acceptance, the user can open the same ATLAS app, switch on Personal AI, see genuine reconciled money analytics, inspect any category payment, create a loan/IOU, observe matched payments and reminders, track all wealth and P&L, and ask for useful context-aware guidance. Independently validate security and live integrations before entering real financial records or approving general release.

## 19. Decisions requiring later implementation or release verification

- Chosen UX: right-docked sidebar with optional narrow-screen overlay; this replaces the older modal/standalone design. Exact pixel widths and visual style should be validated in the existing app rather than fixed here.
- Normalized public merchant codes are permitted for requested merchant analytics; no raw person/counterparty identifiers. Non-identifying personal aliases are user-entered. Exact safe parser schemas, identity mappings and model hardware benchmarks are engineering decisions to validate.
- Proposed default alerts (80%/100% budget, 7/3/due/overdue debt) are configurable, not user-mandated fixed values. Optional adaptive themes preserve manual override.
- Hosting and cross-device synchronization mechanism, supported SMS platform/authorization, approved provider scopes, live reference data licenses, tax-rule currency, commercial regulatory requirements and independent security review remain explicit dependencies; no unrestricted access or centralized private processing implied.
- The prior original blueprint remains a reference for non-conflicting security, knowledge, property, packaging and release requirements. This revision changes product requirements only. It does not assert that current code implements them or that current PR is mergeable/ready; repository was not audited or modified in preparing this document.
