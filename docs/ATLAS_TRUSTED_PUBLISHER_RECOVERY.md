# Trusted publisher recovery (source-independent batch)

The existing stock, fund and market intelligence pipelines remain authoritative.
A new independently scheduled research lane uses explicitly authorized official publisher
index pages or direct documents, discovers matching same-publisher links, collects bounded
document receipts and routes compatible documents through typed parsers. It does not use an
AI allowance or broker credentials. The official NSE corporate-action lane additionally feeds
the existing positive historical-crossing caution logic.

Enable only with independently established automated collection and local research/retention
rights. The declaration is not proof of authorization. Set ATLAS_TRUSTED_PUBLISHER_RECOVERY_ENABLED=true
and MARKET_DATA_USAGE_RIGHTS_CONFIRMED=true only when permitted. Use the already mounted local
data/filing-reports/publisher-recovery.json; its exact schema is:

```json
{"schema":"TRUSTED-PUBLISHER-RECOVERY-1","sources":[]}
```

A source row contains publisher, objective, identity, url, kind (INDEX or DOCUMENT),
valid_until (actual offset-aware expiry), and permission_reference (local contractual reference).
An example index for Reliance (INE002A01018) is https://www.ril.com/investors/financial-reporting.
Do not activate or fabricate authorization. A row can bind that index to ANNUAL_AUDITED,
QUARTERLY_FILING or VALUATION_CAPITAL. Other reviewed hosts include BSE, DSP, ITI, PPFAS,
AMFI, BSE_INDEX, SEBI, RBI and MOSPI. Supported objective names are in the adapter.
No arbitrary host, redirects, credential forwarding, browser impersonation or login bypass.

The stock statement parser accepts only the existing exact consolidated Ind-AS HTML contract
(identity, quarter, INR units, accounting reconciliation). Reliance annual PDF capital-note
extraction reuses the bounded audited-capital parser; its output is a candidate, not a signed
price-date diluted-capital determination. TER and holdings CSV parsers support explicitly
specified exact identity and field contracts; publisher spreadsheet formats outside those
contracts remain document receipts. BSE 100 gross TRI accepts only the explicit gross series
CSV contract, not a price index. The existing AMC mandate notice parser is reused where applicable.
No alternate candidate is yet admitted automatically into qualified valuation or fund rankings.
Market context and corporate-action PDF leads remain receipt-only.

ATLAS_NSE_CORPORATE_ACTIONS_ENABLED separately permits the official NSE corporate actions
website transport (not a guaranteed API); existing scoped entitlements apply if configured.
It stores dated, exact-ISIN positive events without deriving split ratios or claiming absence
of events as clearance. No automatic adjusted-history promotion.

Read the investment analyst overview's trusted_publisher_recovery and
official_corporate_action_recovery diagnostics. A document receipt is not a verified financial
statement; typed candidates require native source reconciliation and independent review before
qualification. Real publisher schemas, access permissions, live-source acceptance and
coverage across issuer/AMC registries remain release gates.

Current compatible typed candidates are compared on the exact identity, date and accounting/series basis. Identical bytes are not independent evidence; disagreements are displayed as conflict reviews, never silently averaged. Native filing observations participate only when current, authorized and provenance-bearing. This is a read-only analyst review; qualification gates and native decision paths remain unchanged.

## Decision integration

Current alternate receipts enter the public analyst before model review and decision quality. Exact reported quarters and audited annual cash-flow packets are research inputs. Reconciled historical share notes remain distinct from price-date dilution. Same-period conflicts withdraw the valuation projection and prevent priority research. Direct Growth TER can fill a missing or older reported fee; same-date disagreement withholds it. Holdings comparisons can veto existing growth-driver evidence; partial portfolios cannot replace complete composition. Publisher benchmark notices can veto contradictory mandate intervals. BSE gross TRI participates in existing exact-date mandate computation and read-time mark checks; no substitute benchmark is admitted. Official RSS feeds contribute dated release headlines, not inferred economic values. Native signed valuation, portfolio completeness, historical mandate and independent review gates remain intact.

Configured manifest work advances even when current market screening has no candidates. Real publisher transport/schema acceptance, PDF/XLSX contracts outside existing parsers, broad issuer/AMC mappings and independently reviewed alternate-source native valuation admission remain open. No production readiness claim.

### Signed alternate filing admission

An exact alternate annual statement may enter the existing conditional valuation calculator only when its SHA-256 matches a currently verified signed issuer review, its approval predates the price reference, and native/alternate same-period observations do not conflict. A missing native interim can be replaced only by a current exact alternate quarter bound to the signed movement document's interim hash. Existing share-capital filings, action reconciliation, cash/debt bridge, reviewed assumptions, and financial-sector controls remain mandatory. Legacy unsigned reviews cannot authorize this route. This does not confer automatic investment qualification or fabricate review documents. Live acceptance remains pending.

## Additional publisher formats and numeric context

The registry now includes exact Reliance, TCS and Infosys ISIN/issuer bindings, NSE/BSE exchange-wide exact-ISIN scopes, and HDFC, Axis and Nippon India AMC hosts alongside the existing AMCs. Fund document identity is read from the current official AMFI NAV catalogue and matched to the publisher family, rather than requiring an active shortlist. This is not a claim that every issuer or AMC layout is covered. Use separate scoped manifest entries for SHARE_CAPITAL and MACRO_NUMERIC. A Regulation 31 HTML document is parsed through the existing aggregate validation, with complete paid-up/convertible/warrant/ESOP arithmetic. Its exact hash can enter a signed price-date valuation review; the original action, conversion-financing and review gates remain mandatory.

The Infosys consolidated September half-year PDF parser checks the actual six-column Ind-AS results layout, dates, issuer CIN, unit, audit scope and income reconciliations. It supplies a research-only reported quarter, not a complete annual valuation statement. Existing audited-note parsing now supports additional exact issuer bindings where the layout actually matches. XLSX supports exact scheme-code/ISIN/date column contracts plus scheme-level monthly portfolio layouts with exact AMFI base title and explicit date/ISIN/NAV-weight columns. Formulas, external workbook links, excessive decompression, ambiguous sheets and unknown layouts fail closed. Partial holdings never establish complete composition. The numeric macro adapter supports RBI MPC rate decisions and MoSPI national combined CPI/CFPI releases; release date, unit, period, revision, base and embargo handling are explicit. No forecast or market impact inferred.

Reference public formats (not authorization): https://www.infosys.com/investors/reports-filings/quarterly-results/2026-2027/q2/documents/q2-and-h1-fy27-financial-results-auditorsreports.pdf ; https://rbi.org.in/scriptS/BS_PressReleaseDisplay.aspx?prid=64116 ; https://mospi.gov.in/uploads/latestreleasesfiles/1794480048335-Press%20Release%20of%20CPI%20for%20October%202026%20.pdf . Real transport and binary-format acceptance remain to be performed under actual source grants. Other PDF layouts, exchange XBRL full conversion fields, broad scheme names and additional macro measures are not asserted supported.

## Shared watch-scope and acceptance diagnostics

An explicitly authorized publisher index can now use identity `PUBLIC_WATCH` for NSE/BSE stock objectives or registered AMC/AMFI fund objectives. This is a broader grant than a single-instrument declaration: enable it only when the publisher permission covers the public research watch scope. The index is fetched once and links are routed only to a unique exact current ISIN/symbol or AMFI scheme title/code match; generic and ambiguous links are not assigned. The downloaded document must still independently validate the exact instrument. The root grant, objective, host and expiry are checked again for use. Successful downloads are paced at five minutes per publisher; access/rate-limit failures retain the longer cooldown. The health response includes objective-specific configured root, fresh typed, receipt-only, failed and pending counts. A zero or receipt-only count must not be interpreted as acceptance. Macro coverage also includes published MoSPI quarterly real/nominal GDP and GVA levels and YoY growth, with stated base, release date, fiscal period and rounded-level reconciliation. Public format reference: https://mospi.gov.in/uploads/release_calendar/1796035887893_Press_Note_on_GDP_Estimates_for_Q2_2026-27.pdf .


## Yahoo Finance and official exchange supplementary research

Upstox remains primary. Yahoo's India terms (https://legal.yahoo.com/in/en/yahoo/terms/otos/index.html) require express prior permission for automated data collection. This route does **not** scrape Yahoo, call undocumented endpoints or install yfinance. Use only an authorized local daily CSV export and actual local-use/retention rights. No subscription is purchased. NSE and BSE official existing authorized acquisition lanes remain active where granted; NSE shareholding and financial directory leads are added to the inactive source candidate catalogue. BSE's separate official data service is https://marketdata.bseindia.com/; availability and rights must be confirmed. BSE historical source comparisons now recognize the independently documented BSE special sessions. No source permission is created by this PR.

Place an authorized Yahoo CSV in data/filing-reports with exact header Date,Open,High,Low,Close,Adj Close,Volume, ascending completed dates and at least 253 observations. Add data/filing-reports/yahoo-history-imports.json with schema YAHOO-LOCAL-DAILY-RESEARCH-1 and sources array; each row contains isin, exchange, symbol, yahoo_symbol, file, sha256, currency (INR), exported_on, valid_until, permission_reference. The mapping must be verified by the owner (particularly BSE .BO symbols); permission reference must describe actual export and local retention rights. No personal data or secrets in the manifest. Maximum 32 files. Refresh exports within seven days; session audit is bounded to last 500 observations, and current registry identity is required. The Investment Analyst displays observed 252-session adjusted-close return, historical volatility and 200-session moving-average comparison, separate from strict OHLCV, FCFF/FCFE, recommendations and investment qualification. No independently validated adjustment, action completeness, or 5-year coverage is claimed. No canonical candles are written. No real local import is verified by this change alone.
