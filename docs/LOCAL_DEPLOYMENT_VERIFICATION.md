# ATLAS local deployment verification (Mac)

ATLAS is a private, local-first, research-only application. The stock and fund collection adapters require authorized data access and configured credentials; no provider access or recommendations are guaranteed by a successful Docker startup. All development published ports bind to loopback.

## Upgrade or start

1. Start Docker Desktop and confirm adequate memory and disk space.
2. If upgrading, start the **existing** stack from its original checkout/project, then run `bash scripts/backup-production.sh --local` before rebuilding. It selects the local Compose file and checkout's existing .env, requires running PostgreSQL/intelligence, briefly stops intelligence, verifies the archive and prints the completed backup directory. If it fails, do not proceed with the upgrade. Preserve the existing .env, vault master/previous keys, provider declarations, imported source files and named volumes separately in protected storage; the database archive does not include those configuration files. On a new installation only, copy `.env.example` to `.env` and configure strong unique credentials as documented there.
3. Run `python3 scripts/check_p0_local_config.py` and `docker compose config --quiet`. Do not print the resolved configuration or share the environment file.
4. Run `docker compose up --build -d` and `docker compose ps` using the same project and ports. Verify healthy PostgreSQL and backend plus running frontend, intelligence and Redis. Never run `docker compose down -v`, reset the database or change the project name to recover a failed upgrade.
5. Open `http://127.0.0.1:5173` and sign in with your existing local account. Verify Overview, My Portfolio, and Settings.
6. If services fail, inspect logs locally. Never share tokens, credentials, holdings or unredacted logs.
7. To stop, run `docker compose stop` (retain containers) or `docker compose down` without volume deletion. Local services default to `unless-stopped`: Docker can restart unexpectedly exited services and previously running containers when its daemon restarts. Explicitly stopped containers remain stopped. Set `ATLAS_LOCAL_RESTART_POLICY=no` in the existing `.env` for nonpersistent development, then recreate containers with `docker compose up -d`. Docker Desktop must be running; this policy cannot wake a sleeping Mac or start Docker Desktop.

### Stock recovery acceptance

After upgrading, use `docker compose ps` and inspect each service's restart policy locally with `docker compose ps -q | xargs -n 1 docker inspect --format '{{.Name}} {{.HostConfig.RestartPolicy.Name}}'`. Confirm the intended five local containers have the configured policy. During authorized maintenance, exercise an unexpected process exit and Docker daemon restart, check readiness and scheduled ledger recovery, then explicitly stop/start the stack and verify no duplicate publications. Never kill a live database process; use a disposable isolated stack for destructive fault injection. `ATLAS_DISCOVERY_HISTORY_BATCHES_PER_CYCLE` is available in both local and production Compose (default 1; worker clamps to 1–4). Only increase after observing source permissions, cooldown, throughput and host load; existing pacing and source gates remain mandatory. Configuration alone is not proof of runtime recovery.

## Stock Batch 1 focused acceptance

Run `python3 scripts/local_research_acceptance.py --stock-batch-one-audit` after deploying the exact intended revision. This separate read-only audit reports local NSE/BSE scan coverage and redacted counts for the same-issuer official annual, audited/quarterly capital, interim balances, cash/debt reconciliation, and signed FCFF/FCFE path. It does not require mutual fund output or broker authorization. Exit zero observes current local scans and at least one complete signed nonfinancial issuer path, not full-market coverage or investment qualification. Independently verify source permissions, deployment parity, actual revision withdrawal and unattended recovery. Do not change gates or manufacture data to obtain a pass.

## Functional acceptance using authorized evidence

Run from the repository root:

```bash
python3 scripts/local_research_acceptance.py
```

For the production loopback gateway, use `--base-url http://127.0.0.1:8088`. Provide your local ATLAS login when prompted; this is not your Upstox password or token. The password is not echoed, no credential is saved, and the separate acceptance session is revoked on completion. The tool uses only fixed loopback URLs, disables environment proxies and redirects, and prints status labels without account information or portfolio values.

- **runtime:** all twelve automatic research sections processed, portfolio review contract, scheduler enabled, research-only mode and current workflow checks.
- **workflow_runtime:** current daily briefing coverage, exact canonical stock report linkage (up to five per daily horizon), strict fund result contract, portfolio-level risk, public notification revision metadata and registered durable alert job. An empty but valid research result can pass the contract; unavailable history or mismatched report identity blocks it.
- **final_runtime:** separate intraday watch contract, private notification count and authenticated research-notes journal read. Denied/closed intraday session may pass the contract with empty results; this does not prove intraday coverage.
- **populated_portfolio / intraday_evidence:** observation markers only, not validated holdings accuracy or strategy evidence.
- **product_acceptance:** NOT_CERTIFIED. See [final acceptance matrix](ATLAS_FINAL_ACCEPTANCE.md) for remaining evidence and verification.
- **investment_qualification:** NOT_CERTIFIED for this release. A successful contract check does not certify investment picks or validate execution, strategy, valuation or suitability.
- **stored_provider_evidence:** recent Upstox registry, validated daily history, official AMFI NAV, operator rights declarations, eligible equity history and historical fund evidence. Empty or stale data cannot pass.
- **live_feed:** OBSERVED only when the readiness endpoint reports a fresh authorized tick. A closed market can legitimately report NOT_OBSERVED. Add `--require-live` during a known live trading session if this is an acceptance requirement.

Exit code zero requires runtime and stored-provider checks to pass; `--require-live` additionally requires a fresh tick. A blocked result is diagnostic, not permission to enable provider rights without approval. A zero exit code does not establish data coverage for every instrument, provider SLA, legal authorization, verified model accuracy or suitability for trading. CI tests the same evaluator and current read contracts on deliberately empty provider evidence; actual provider access must be checked on the operator's device. No provider request, forced refresh, portfolio mutation or order is initiated by this command.

## Independent tests

- Python: `cd intelligence && python3 -m pip install -r requirements.txt && python3 -m unittest discover -s tests -v`.
- React: `cd frontend/trading-dashboard && npm ci && npm test && npm run build`.
- Backend: `cd backend/trading-core && mvn -B -ntp test` (database integration requires Docker; cross-service tests require the separate Python probe used in CI).
- Deployment: repository CI checks existing endpoints, real development HTTP and Chromium workflows, production images, gateway authorization, synthetic readiness load and isolated backup recovery.

These synthetic tests cannot verify real provider entitlements, real portfolio accuracy, representative load or real-data recovery. Preserve authentication and encrypted credential storage; do not publish the development ports or disable security controls. See the production deployment and disaster recovery runbooks for the separate production contract.

## Production gateway security boundary
The production image preserves the configured browser security headers on HTML, cached assets and streaming routes even where Nginx location-level headers override inheritance. Browser-facing proxy paths strip X-Atlas-Service-Token; direct internal container-to-container calls are unaffected. CI exercises authenticated and anonymous notification reads, session revocation and rejection of the disposable service token through the browser gateway. These checks do not certify a multi-user deployment: development ports/proxy are intended only for trusted local use. The Python research-notes journal now verifies the Spring session on each CRUD request and stores notes by account UUID. Do not expose either environment publicly or share accounts until remaining isolation and deployment acceptance is complete.

### Existing research notes after upgrade
The legacy installation-wide `data/research-journal/entries.json` (production: `/app/journal/entries.json` in its mounted journal volume) is preserved, but never exposed or assigned automatically. New notes use `owners/<authenticated-account-UUID>.json` in the same journal directory, included in the existing backup root. If legacy notes exist, back up and stop intelligence, verify the intended account UUID using that account's authenticated `/api/v1/auth/me` locally, then copy the validated legacy JSON to that account's owner file **only if the destination does not exist**. Do not assign ambiguous shared notes or overwrite new notes; keep the original as a protected offline backup. Create the owners directory with restricted access and ensure the intelligence container user can read/write it. Restart intelligence and verify the intended account's notes. If an owner file already exists, keep both files and reconcile offline; no automatic merge or deletion is performed. Never expose these paths or credentials publicly.

Legacy Python portfolio research, stress scenarios, allocation and concentration now forward only the caller's validated-session credential to the existing Spring owner-filtered holdings endpoint. No fallback to service-wide data, redirects or environment proxy; denied or revoked sessions remain denied. Development browser proxies also strip internal service credentials. Development remains a trusted loopback environment, not a public gateway; its non-private intelligence tools are not universally session-gated.

## Local backup verification and upgrade boundaries
Run `python3 scripts/verify-production-backup.py backups/<timestamp>` against the reported backup directory (or the configured ATLAS_BACKUP_DIR). The same verifier runs automatically before publication. The backup command prefers the currently installed intelligence image and refuses a stopped or missing source stack. If Docker Desktop no longer retains that image, local mode builds the trusted checkout's intelligence helper before quiescing the source, resolves its immutable image ID and records the fallback in the manifest. The helper uses the original stopped container's mounts read-only, no network and no service environment secrets; it does not recreate services. Production mode fails closed when the installed image is missing. If local Compose retains an old running intelligence container after a build, use `docker compose up -d --build --no-deps --force-recreate intelligence` only after the backup has verified successfully. Preserve the same project and volumes. It preserves the existing local journal bind mount and SQLite state roots in the archive; PostgreSQL is dumped while online, so this is not a cross-service atomic snapshot. Stop making manual edits during backup. Redis cache, .env, provider declaration/import files and vault keys are not archived. Keep protected copies separately. A backup integrity pass is not a recovery or upgrade certificate: use the isolated recovery runbook and local acceptance script after the rebuild. Git ignores private research-journal files; if such files were previously tracked, inspect tracked paths locally and remove them from version control without deleting the local copies. Never commit or share the backup or credentials.

### Investment qualification evidence audit
Use `python3 scripts/local_research_acceptance.py --qualification-audit` to add a redacted breakdown of current stock domain states by horizon, per-exchange history/watch counts, prospective mature outcome counts and fund top/growth missing-gate counts by category. It uses the same already-fetched overview with no extra provider requests. Unknown or missing evidence remains unknown; no raw identifiers, symbols, scheme names, private rows or unrecognized gate labels are output. Default acceptance, exit semantics and recommendation gates remain unchanged. The optional output is diagnostic, not a certification or substitute for source verification.


## Consolidated final local acceptance checkpoint
Use the same local account and existing Compose project. Back up before rebuilding backend, intelligence and frontend together; retain .env and keys separately and never reset volumes. Run:
```bash
git pull --ff-only origin main
bash scripts/backup-production.sh --local
python3 scripts/check_p0_local_config.py
docker compose config --quiet
docker compose up -d --build --no-deps --force-recreate backend intelligence frontend
docker compose ps
python3 scripts/local_research_acceptance.py --qualification-audit
```
Stop on any failure; commands may be joined with &&. The updated audit verifies current exact intraday company identities, review/qualification count and withheld decision contract. Redacted coverage now includes aggregate company acquisition, annual archive, per-section coverage, prospective matched index and close paths, and replay counts. Null is unknown; no raw source rows or account data are printed. Green contract checks do not certify investment quality. The six original acceptance categories remain open until actual evidence verifies them: authorized source coverage, qualified investment research, populated portfolio accuracy, actual local upgrade/recovery, representative resources/UX, and actual privacy. Use the existing disaster recovery runbook for an isolated real-data drill, never the guarded synthetic CI script on operator data. During a regular session rerun with --require-live. Compare actual holdings, transactions and reports privately, verify scheduler recovery and source coverage, inspect populated Safari/mobile layouts and notifications, and observe CPU/memory over a representative session. No additional feature packages are planned; address only evidenced defects or original acceptance gaps. Do not report product complete until those checks are independently met.


### Stock Batch 1 — source and review acceptance

The bulk final-day raw history, official corporate-action observations and dated
provider roster are separate evidence layers. Do not enable a source merely
because a public download exists. Confirm rights, exact dataset scope, and
live response schema independently for each venue before enabling
`ATLAS_NSE_DAILY_FINAL_ENABLED`, `ATLAS_BSE_DAILY_FINAL_ENABLED` or
`ATLAS_NSE_CORPORATE_ACTIONS_ENABLED`. Both compose profiles default them
to false. The official NSE All Reports and BSE Bhav Copy pages describe UDiFF;
the candidate adapters still require authorized live response acceptance.

- The bulk raw store is separate from PostgreSQL adjusted candles. Current
  exact final close can supply a price-date valuation reference, but a
  contradictory Upstox raw close blocks the reference. A revised receipt
  invalidates any dependent published sweep; it is never silently stitched.
- The master import retains dated exact provider rosters and source hashes
  with permission, and reports observed additions, absences and symbol
  changes. Absence is not proof of delisting; this is not historic index
  membership or a certification of the historical investable universe.
- Same-venue adjusted/raw price-factor arithmetic and positive known action
  checks are diagnostics only. BSE adjusted acquisition still requires its
  separate Upstox entitlement; dividend-reinvested TRI requires independently
  verified authorized return data. No factor match creates a qualified series.
- Masked shareholding alternatives remain research-only unless an independently
  signed issuer basis explicitly binds the alternate document hash, original
  masked directory URL and hash, period, verified publisher revision
  equivalence and complete reviewed capital bridge. Native current aggregate
  evidence takes precedence. Do not generate a reviewer signature on behalf
  of the engine or infer missing financing/cash/debt movements.
- Use `python scripts/local_research_acceptance.py --stock-batch-one-audit`
  after the consolidated branch passes CI and is deployed. The script checks
  current exchange scans and one exact signed nonfinancial stock path, and
  reports roster counts, adjusted entitlement/depth and price-factor review
  counts separately. A single-stock observation does not establish full-market
  coverage, financial-sector valuation, historical TRI, elapsed outcomes or
  investment qualification. Confirm a subsequent real filing revision and
  repeat restart/recovery acceptance separately.


### Batch 1: BSE actions, reviewed raw returns and document-bound price-date valuation

BSE corporate actions are independently enabled with `ATLAS_BSE_CORPORATE_ACTIONS_ENABLED` and a BSE source grant. The candidate public endpoint returns a security code, symbol and ex-date rather than an ISIN. A positive action is bound only to an exact BSE daily final-file security code and symbol on the same ex-date with an available current digest. Unresolved actions remain in the separate observed-action store. Verify the BSE daily UDiFF FinInstrmId mapping against an authorized sample before enabling either adapter. No current master/ticker substitution is made.

The existing long-history worker accepts an independently signed sidecar `long-history-review.json` in the filing-reports directory. Use a distinct Ed25519 public key in `historical-review-public-key.bin`, pinned by `ATLAS_HISTORICAL_REVIEW_TRUST_KEY_SHA256`. Its payload declares `REVIEWED-RAW-MARKET-HISTORY-1`, review and expiry dates, declared historical universe scope, authorization and coverage review, corpus file and digest, and exact supporting source files/digests/roles/venues. All retained file hashes are checked before calculation. The corpus contains explicit calendar sessions, initial listing and membership state, dated listing/membership transitions, reviewed action economics and exact raw/terminal/suspended marks. Gross return uses (post-shares per pre-share × raw close + gross cash equivalent per pre-share) / prior raw close. A missing observation, ambiguous economics, conflicting membership, or attempted trade during suspension blocks the relevant replay. No source coverage, historical market membership, return entitlement or policy approval is inferred. The sidecar is optional for legacy descriptive replay, but invalid present sidecars fail closed. Its results are labeled independently reviewed declared-universe observations, not full-market or strategy certification.

A signed nonfinancial issuer proof can include `price_date_documents` (`DOCUMENT-BOUND-PRICE-DATE-1`). It binds annual, interim and current shareholding receipt hashes and the exact price date; references actual retained document bytes for fiscal capital, each fiscal-to-quarter movement, interim noncash debt adjustments and each price-date cash/debt movement; and requires the existing reviewed quarterly-to-price-date capital chain. Both fiscal and quarterly capital components and cash/debt checkpoints are rechecked. Existing research-only outputs remain available where their original requirements pass, but the strict stock Batch 1 audit cannot exit successfully without at least one document-bound price-date reconciliation. Independent reviewers and authorized actual issuer documents must be supplied through the approved local review workflow; synthetic fixtures never satisfy live acceptance.
