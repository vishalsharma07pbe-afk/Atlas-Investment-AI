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

## Source configuration and reviewer preparation

`docs/atlas-publisher-review-candidates.json` contains 19 individually scoped official discovery leads. It is intentionally not a valid grant manifest: no permissions, no fabricated expiry dates, no automatic activation. The NSE terms prohibit automated collection via its website (https://betanseapi.nseindia.com/static/nse-terms-of-use); obtain applicable express authorization or licensed transport. NSE Indices states that use of index data requires licensing (https://www.niftyindices.com/disclaimer). BSE offers an official EOD/reference data service (https://marketdata.bseindia.com/). Ask those providers for single-user personal research, automated local retrieval/retention/display, no redistribution or order execution; do not assume a free entitlement. The public issuer/AMC index pages are leads, not verified API formats; HDFC's rendered page may require an authorized alternative document route. No credentials or requests sent to providers.

Reliance's 30 September 2026 Table I (https://www.ril.com/sites/default/files/2026-10/SHP30092026.pdf, page 3) explicitly reports 13,532,538,722 total shares including 219,789,868 shares underlying depositary receipts, plus 993,949 potential conversion shares, giving 13,533,532,671 reported fully diluted shares. The combined potential security field does not distinguish options, warrants and convertibles. The new bounded PDF layout adapter returns a distinct aggregate research observation, never the signed price-date valuation capital schema. Actual PDF binary extraction remains to be verified locally; regression uses the observed numerical table layout. Do not bypass depositary receipt treatment or price-date movement review.

Run `python3 scripts/local_research_acceptance.py --review-packet` after real source acquisition. It reads only the public research overview and prepares unsigned public issuer input packets with source hashes, missing review requirements and historical validation review checklist. It deliberately does not generate a signable valuation or historical-review envelope from incomplete inputs. The detailed packet is stored only in the ignored `data/filing-reports/unsigned-public-review-packet.json` file with exclusive creation and owner-only permissions. The console prints aggregate status and counts only. Move the old unsigned packet locally before creating another one. Independent reviewer approval and actual full backtest evidence still required. No private credentials or owner portfolio requested.

The source scope validator is now shared with the offline preflight. RBI press releases and MoSPI latest releases are additional public discovery candidates, not permissions or verified API contracts. The distinct valuation reviewer fingerprint is passed through both Compose variants. Partial typed observations remain separate from full typed observations.

## Offline configuration preparation

Run `python3 -m intelligence.app.source_configuration` from the repository root, without starting any services. It validates source flags, existing declarations, archive expiries and actual public-key fingerprint matches without printing any secrets or changing .env. `--candidate-list` shows the public candidate IDs. Once actual rights exist, `--prepare` can build an inactive proposed manifest using local ignored `data/filing-reports/publisher-approvals.json`: schema ATLAS-EXPLICIT-SOURCE-APPROVALS-1 and approved list of candidate_id, rights_confirmed, permission_reference, valid_until. The flag must be true only after permission review and the expiry must be valid. The command refuses duplicates and overwrites, writes a separate 0600 proposal, and never enables any adapter. Existing approved sources remain preserved. No keys are generated, rotated or pinned automatically. This offline audit is not a transport or authorization test. Do not share permission references, tokens or keys.

The review-packet command now uses a separate result path and emits only a fixed success or blocked status. No review-export values enter the general acceptance JSON logger. If blocked, check for an existing packet file, a missing local filing directory, absent issuer inputs or a failed session logout. The existing redacted acceptance report is unchanged.

### Dedicated public acceptance entry point

The existing full-engine CLI retains its pre-PR implementation. The two public modes dispatch to a separate loopback-only entry point. `python3 scripts/local_research_acceptance.py --source-acceptance` now writes only the aggregate redacted report to `data/filing-reports/source-acceptance-redacted.json` (owner-only, atomically refreshed). The terminal contains fixed status labels, not authenticated response values. To inspect or share the redacted diagnostic, use `cat data/filing-reports/source-acceptance-redacted.json`. The detailed unsigned reviewer packet remains a separate protected file and should not be shared as an acceptance report. Existing grants and environment files are untouched.

## Stock Batch 1 consolidated owner checkpoint

After the existing local stack is backed up and the reviewed main branch is deployed using LOCAL_DEPLOYMENT_VERIFICATION.md, run the following from the root of the same checkout:

```sh
python3 -m intelligence.app.source_configuration
python3 scripts/local_research_acceptance.py --source-acceptance
cat data/filing-reports/source-acceptance-redacted.json
```

A source acceptance exit of 1 may indicate missing evidence; inspect the redacted report. The second command covers funds as well as stocks; its overall sample status is not a standalone Stock Batch 1 pass. For stock scope, examine both venue lanes, annual/interim/share-capital and corporate-action observations, native receipt counts, and valuation outputs. The preflight also checks each venue's adjusted-price declaration and the separate historical review key fingerprint. Duplicate local declarations are ambiguous; neither a flag nor a fingerprint proves actual entitlement or approval. Do not share .env, token values, private signing keys or detailed unsigned review packets.

The archive writer now rejects a conflicting complete provider-validated raw OHLCV overlap regardless of whether the archive arrives after the other provider; the session transaction rolls back, leaving previous projections unchanged. The redacted report identifies such failed sessions as RAW_PRICE_RECONCILIATION_REQUIRED even when earlier sessions succeeded. This is a fail-closed acquisition check, not automatic adjudication, a historical conflict scan, or proof of adjusted-price equivalence. Registry expansion now triggers bounded replay of previously processed dates (V50); changed source hashes and raw-price conflicts remain explicit review blockers. Adjusted-history scheduling admits only same-venue raw projections with exact retained provenance, and adjusted-window acceptance requires all retained same-venue raw session dates. Raw and adjusted values are not equated: economic adjustment reconciliation still requires actual authorized basis and reviewed action evidence.

Owner actions are limited to maintaining the local market-data token if needed; supplying real source grants/expiry and exact adjusted-price permissions where missing; obtaining independent valuation and historical review signatures from a distinct reviewer; and running the existing local acceptance and isolated recovery checks. Engineering owns acquisition, mapping, parsing, conflict investigation and review packet preparation. Use existing licensed alternatives where sufficient; do not assume a public download permits automated retention or purchase anything merely to clear a diagnostic.

### BSE action document acceptance

Use the existing publisher manifest with an actual permitted BSE document URL and objective CORPORATE_ACTION, scoped to the exact issuer ISIN. The new adapter accepts a bounded CSV export containing Security Code, ISIN, Ex Date and Purpose, with explicit six-digit security code, valid equity ISIN and unambiguous dated association. An export lacking ISIN or a conflicting date/code mapping remains receipt-only. No inferred ISIN from names, ticker aliases or a current undated security master. This is an input contract for an explicitly authorized export, not a claim that the currently inaccessible BSE public website emits that layout. The public BSE corporate action page and RSS were not accessible during verification; an actual licensed/authorized export (or a separately verified dated identity mapping for code-only data) is still needed.

Positive exact BSE events are retained under the original grant and fed into the existing crossing guards, rescans, valuation and replay checks without depending on Upstox permission. No action absence, adjustment factor, settlement or full coverage is inferred. Source revisions are retained as positive cautions rather than authorizing adjustments. Live transport and actual document format acceptance are pending.

## Capability-based source audit (V2)

The same `--source-acceptance` command now reports `CAPABILITY_AUDIT_COMPLETED` (exit 0 means diagnostic/runtime completed, not evidence qualification). Stock capability observations are separated by venue, annual/quarterly facts, ownership, conditional score, valuation and descriptive predictive holdouts; fund TER and mandate TRI are separate by category. The former all-lane requirement remains visible as `independent_source_coverage`, a redundancy coverage diagnostic rather than an operating gate. Disabled optional routes are never represented as source samples. The full-engine qualification and independent review contracts are unchanged. The report still distinguishes native receipt counts from parsed evidence. One audit also prepares a protected, content-addressed unsigned reviewer packet if reviewable evidence is available, with bounded XBRL selector hints where present. No signed file is produced or overwritten, and no permission granted. Existing `--review-packet` remains available. The background replay worker now computes descriptive model holdouts from the same already validated, action-checked regular-session window, using fixed chronological seeds, without another provider request. Independent calibration is still required; no automatic model promotion. The analyst panel displays capability-level status. Current samples are not broad market coverage. No local deployment or real-data certification is implied.
