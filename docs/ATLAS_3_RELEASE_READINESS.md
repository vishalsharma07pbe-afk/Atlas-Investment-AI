# ATLAS 3 — engineering acceptance and release gates

No public release, real-data security certification, or investment certification is implied by CI. This document uses the blueprint because the original itemized 13-row P3 checklist was unavailable. Review requirements remain cumulative with ATLAS_ACCEPTANCE_MATRIX.md, ATLAS_FINAL_ACCEPTANCE.md and PF01–PF12.

## Exact engineering evidence

Run with an authenticated read-only GitHub CLI session:
```sh
python3 scripts/release_readiness.py --repo OWNER/REPO --commit FULL_SHA --event pull_request
```
The command checks the exact SHA, workflow path/name/event, latest run and attempt, all required jobs and unexpected failures across application, security and macOS workflows. No skipped required check, older success, different commit, partial page, or missing evidence qualifies. It returns nonzero if blocked. PR engineering acceptance does not authorize a release.

## Independent gates (13)

| Gate | Required actual evidence, outside CI |
|---|---|
| scope-reconciliation | Original requirements, unresolved P0/P1 and P2/P3 exceptions, no hidden exclusions |
| native-signed-notarized-package | Trusted developer identity, notarization, tested actual signed package |
| owner-isolation-and-egress | Real owner boundaries, host network denial, no private data to public or cloud models |
| independent-security-review | Adversarial assessment, threat model, issues resolved or explicitly rejected |
| privacy-and-regulatory-review | Applicable privacy, securities, tax/financial guidance and provider policy review |
| dependency-and-data-rights | Software and actual provider/source license approvals |
| authorized-live-research-acceptance | Actual local acceptance using entitled data, no fabricated observations |
| investment-effectiveness-and-policy | Independent validated strategies and policy scope, or explicitly approved disabled recommendation scope |
| recovery-and-upgrade-drill | Isolated backup restore, prior populated version upgrade, rollback and recovery timing |
| device-usability-and-resource-budget | Actual Mac/Safari/device UX, resource and performance evidence |
| incident-response-and-operational-ownership | Named local owner responsibility and remediation/notification procedure, no identity in receipt |
| release-provenance-and-rollback | Exact signed commit/package, image digests, immutable tags, retained prior release |
| explicit-owner-release-approval | Explicit owner authorization of the exact release scope and commit |

No approval file is bundled. An independent reviewer must review redacted evidence, record its SHA-256 for each gate, and sign an approval JSON with exactly version (1), scope (PUBLIC_RELEASE), commit (full SHA), tag (vX.Y.Z), reviewed_on and expires_on (ISO dates, maximum 30 days), and gates (exact keys above; each value is {status: APPROVED, evidence_sha256: 64 lowercase hex characters}). The signature is checked with an independently pinned reviewer public-key SHA-256 fingerprint (DER encoding). A valid signature is an attestation, not proof that evidence is accurate. No personal records, credentials, portfolio values or raw documents belong in the approval.

## Public release workflow

Tag push no longer publishes. Public distribution requires explicit workflow dispatch from an existing exact tag on main history, an independently approved SHA, the `atlas-public-release` environment with owner-controlled approval and variable `ATLAS_PUBLIC_RELEASE_ENABLED=true`, current main-push CI including native preview, a pinned independent reviewer key and signed approval via environment secrets. Configure required reviewers/protected environment and immutable registry tags independently before enabling. The gate cannot infer environment protection settings. The workflow re-runs application verification before publishing; images carry SBOM/provenance and digest receipts. Registry preflight refuses existing visible tags; registry-side immutability and partial publication recovery must be separately enforced. No tag, release, distribution or credential provisioning has occurred.

## Operations and incidents

Stop affected private workflow on unexplained access, Keychain failure, encryption/backup corruption, mismatched package, stale policy or egress. Do not reset the vault, disable controls, delete volumes, or send logs containing owner data. Preserve encrypted backups and package hashes, record only generic incident code/time and version, isolate device, review locally, seek independent security/regulatory assistance when required. Rotate affected credentials through their providers only with owner consent. Restore into a separate disposable profile and compare verified observations before any replacement. Keep prior verified release and protected config. Use existing scripts/backup-production.sh and scripts/ci_recovery_drill.py for the research stack and the private recovery workspace for private envelopes. Run local_research_acceptance.py --full-acceptance on the authorized device; healthy no-action may pass operations but not populated research/effectiveness requirements. P0/P1 gaps remain open until actual evidence closes them.

## Current state

Engineering gate implemented; no external approval, production signing, independent certification or live acceptance asserted. Synthetic Mac storage build is a preview. Review latest exact CI after every change.
