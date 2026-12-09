# Source-independent acceptance handoff (2026-12-09)

This is a source discovery and authorization **review** catalogue, not an active entitlement manifest. Do not copy the list wholesale into the grant file; a public page is not proof of permission to automate, retain or display its contents. No paid subscriptions or broker authorization are created by this work.

## Public source routes reviewed

| Evidence | Official starting page | Remaining check |
|---|---|---|
| NSE daily archive | https://www.nseindia.com/all-reports | https://www.nseindia.com/static/market-data/nse-data-policy ; automated research/retention/display scope |
| BSE daily archive | https://www.bseindia.com/markets/MarketInfo/BhavCopy.aspx | Actual access and terms (route previously configured; live retrieval not certified) |
| Exchange issuer filings | https://www.nseindia.com/companies-listing/corporate-filings-application | Document-specific scope and actual response |
| Reliance | https://www.ril.com/investors/financial-reporting | ANNUAL_AUDITED, QUARTERLY_FILING, VALUATION_CAPITAL; exact INE002A01018 |
| Infosys | https://www.infosys.com/investors/reports-filings/quarterly-results.html | QUARTERLY_FILING; exact INE009A01021 |
| AMFI NAV | https://www.amfiindia.com/net-asset-value/nav-download | Authorized historical coverage |
| AMFI TER | https://www.amfiindia.com/ter-of-mf-schemes | Exact direct-growth fee and document identity |
| Nifty gross TRI | https://niftyindices.com/reports/historical-data | https://www.niftyindices.com/disclaimer ; index data licence/access, no price-index substitution |
| RBI | https://rbi.org.in/scripts/Disclaimer.aspx | Publication-specific terms and automated access; not a blanket reproduction grant |
| MoSPI | https://www.mospi.gov.in/files/press_release | https://www.mospi.gov.in/CopyrightPolicy ; specific release rights and actual format |

The public source pages are search-verified leads (BSE route is an existing configuration). They are not a transport test from the owner's Mac. Do not enter fictional permission references or expiry dates. Source rights may be available without a paid API, but no paid/free conclusion is assumed for data licences.

## Local acceptance, no brokerage connection

After updating the merged branch and starting the existing application, run:

```sh
python3 scripts/local_research_acceptance.py --source-acceptance
```

Use the existing local ATLAS login when prompted. Only the three public-research read endpoints are queried after authentication; no provider call is triggered, no portfolio request, no order, no grant change. The output is aggregate-only. Exit 1 is expected while evidence is absent. An archive success can be a matching raw observation with zero new inserts; it never certifies adjusted history. A typed receipt is only a sample, not market-wide coverage. An empty corporate-action result is not affirmative clearance.

Source-specific configuration is in `data/entitlements/sources.json` and `data/filing-reports/publisher-recovery.json` (local, not committed). Separate archive flags and expiries are documented in ATLAS_EXCHANGE_ARCHIVE_HISTORY.md. The source report separates missing/invalid/expired manifest, unavailable diagnostics, failed acquisition, receipt-only layouts, stale evidence, and actual typed samples. Existing full acceptance still requires signed valuation inputs, matched historical mandates, replay, model reviews, current adjusted evidence and applicable owner checks. No acceptance gates are relaxed.

## Owner / reviewer boundary

The owner confirms actual rights and locally authorizes credentials only if needed. A genuinely independent reviewer signs the issuer valuation and assumptions/replay review where required; never generate a self-attestation as independent approval. Engineering prepares source leads, validates formats, supplies review packets, repairs acquisition and reviews CI. Local runtime, provider rights, live responses, review signatures and unsupported publisher-specific formats remain unverified until evidence exists. Do not expose local credentials, signing keys, permission references, or holdings in the diagnostic output.

## Dated public format cross-checks

Reviewed 9 December 2026: RBI MPC release dated 4 December 2026 (https://www.rbi.org.in/scripts/bs_pressreleasedisplay.aspx/BS_PressReleaseDisplay.aspx?prid=64116), MoSPI October CPI release dated 12 November 2026 (https://mospi.gov.in/uploads/latestreleasesfiles/1794480048335-Press%20Release%20of%20CPI%20for%20October%202026%20.pdf), and Q2 GDP/GVA release dated 30 November 2026 (https://mospi.gov.in/uploads/latestreleasesfiles/1796035596614-Press%20Note%20on%20GDP%20Estimates%20for%20Q2%202026-27.pdf). The RBI URL validator permits only the observed alternate release route and numeric release ID. Unicode date typography and dash normalization support the MoSPI layout; GDP reconciliation is exercised using the published levels and rates. This is a public document/format cross-check, not evidence that ATLAS has downloaded the original binary on the owner's network. Publication terms and permissions remain separate.
