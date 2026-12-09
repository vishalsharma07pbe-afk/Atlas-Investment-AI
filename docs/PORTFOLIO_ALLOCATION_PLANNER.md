# Portfolio Allocation & Contribution Planner

This module adds a complete read-only planning workflow to **My Portfolio**: a Python calculation engine, validated POST API, React form/results table, unit tests and UI tests.

## Workflow

1. Record holdings and optional last prices/NAVs in the existing local portfolio workspace.
2. Open **Allocation & contribution planner** and enter an additional INR contribution.
3. Specify asset-type targets that total exactly 100%, e.g. `EQUITY` and `MUTUAL_FUND` (use asset types matching your holdings).
4. Select **Calculate hypothetical allocation**. The result shows current weights, target weights, a cash-only hypothetical allocation and remaining target gaps.

API: `POST /api/v1/intelligence/portfolio/allocation-plan` with `{"contribution":"10000","targets":[{"asset_type":"EQUITY","weight_percent":"70"},{"asset_type":"MUTUAL_FUND","weight_percent":"30"}]}`.

The engine uses **only locally recorded last prices**. Holdings without a price are explicitly excluded and reported. Targets must be unique, uppercase asset types, and sum to exactly 100%. No recorded positive value returns `NO_PRICED_VALUE` instead of fabricated weights. Contributions are distributed proportionally among positive target-value deficits; it never recommends selling existing positions. Paise-level rounding differences may appear.

This is hypothetical arithmetic, **not a trade recommendation, live market valuation, tax-aware rebalance, order placement or forecast**. Actual prices, costs, risk, tax treatment and suitability need separate verification. No broker or exchange connection is initiated.

Tests: Python unit tests under `intelligence/tests/test_portfolio_allocation.py` and React/Vitest tests under `frontend/trading-dashboard/src/PortfolioAllocation.test.tsx`.

## Owner-local settlement-aware research alternatives

The existing owner capital plan separates the conditional additional cash after full hypothetical sale settlement from the conservative cash needed to pre-fund purchases and all modeled charges before any sale proceeds are available. Both scenarios use the same recorded cash balance, owner reserve, and next recorded SIP installments. Negative headroom is a shortfall. Sale settlement remains unverified, and neither hypothetical proceeds nor provisional tax estimates are used as spendable sizing cash. Incomplete conditional costs or incomplete SIP schedules withhold the affected combined calculation. All comparisons remain independent and research-only. Owner review-derived manual alternatives expire with their source review even when no fresh capital is allocated. Official fund tax classification, statutory tax lots and actual settlement remain separate evidence requirements.

## Integrated owner portfolio decision review

The existing owner capital plan now provides one prioritized research queue covering reserve and SIP obligations, holding thesis and risk review, whole-portfolio rebalance evidence, and qualified new-capital research. Ranking is review urgency, not a security recommendation or a common score across incompatible alternatives. Existing holdings, manual journal, exact identities, fund-only/mixed/direct-equity history, mandate, and provisional sale costs are reused; no external owner payload or order interface is added. For a portfolio with funds, the existing cross-asset report also supports fund-only portfolios with at least two exact Growth schemes; the legacy MIXED_ALLOCATION scope key is retained for compatibility. Equity-only portfolios use the existing adjusted-close report. The earlier-sample selection is frozen; later return and risk validate it rather than select a different winner. One-time turnover cost stress excludes ongoing friction. A separate conditional comparison uses current provisional tax/load/cost assumptions, never historical statutory tax or actual settled cash. Incomplete, conflicting, or adverse evidence withholds the rebalance comparison; even a favorable comparison remains research-only. The current owner review and plan revisions/expiry apply to the integrated view. Actual authorized holdings, fund tax treatment, settlement, point-in-time data, prospective evidence and authenticated local acceptance remain necessary.
