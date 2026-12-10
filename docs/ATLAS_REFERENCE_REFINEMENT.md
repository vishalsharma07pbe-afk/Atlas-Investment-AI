# Standalone reference-driven refinement

This is original ATLAS implementation, not an integration of external applications. No new runtime dependency, provider, permission, credential or financial qualification is introduced.

## Implemented in this batch

- Empirical midrank, quartiles, range and ties for the existing bounded matched peer samples (including undated multiples); never a population percentile or quality grade. The original matching and evidence gates are unchanged. The UI renders accessible sample-position indicators with explicit scope. Old cached records without distribution remain supported.
- Long-history baseline return-period statistics, underwater-session duration, Calmar ratio and period profit factor. Distinguish return periods from trades. No zero fill for missing marks, no post-depletion resurrection; zero denominator yields unavailable. Versioned replay cache invalidation.

## Reference decisions

- Automated Fundamental Analysis: independently implement descriptive peer distributions, not scraping, proxy use or arbitrary grades. https://github.com/faizancodes/Automated-Fundamental-Analysis
- QuantStats: independently implement relevant metrics; no library dependency or downloaded data. https://github.com/ranaroussi/quantstats
- TradingAgents: audit existing routing, evidence and AI budgeting before extending; no third-party authentication or runtime. https://github.com/TauricResearch/TradingAgents
- FinSight and Quant Stock Analyzer: examine structured filings and source adapters only where actual entitlements and source identity are verified; no fabricated data or neutral fallback masquerading as evidence. https://github.com/ajay-yv/Fin-Sight-Autonomous-Indian-Stock-Intelligence-System and https://github.com/onkarsabale15/quant-stock-analyzer
- AI Hedge Fund: compare existing replay/portfolio state and policy lifecycle before adding missing capabilities; research only. https://github.com/virattt/ai-hedge-fund
- Portfolio Performance: independently evaluate local CAS import, cash/lot reconciliation and expected-session diagnostics; no copied EPL code. https://github.com/portfolio-performance/portfolio

Remaining reference candidates are not implemented or accepted by this batch. Actual financial evidence, rights, independent reviews and local acceptance remain separate from software tests.
