# Private source safety — release gate

**Status: engineering preview; production email and SMS authorization NOT ACCEPTED.**
Do not connect the primary mailbox or banking messages. Neither a green CI run nor synthetic data proves zero leakage. No permission request is needed to run the tests.

## Enforced changes
- Mail transport requires both explicit synthetic-preview and approved-test-account settings; no direct bearer-token environment fallback. Saved grants do not trigger scans or resume outside that mode. OAuth itself remains provider-scoped read-only, not label-scoped.
- Collector HTTP credentials are restricted to the exact Gmail/Graph read routes or the paired loopback inbox endpoints. No redirects, proxy environment, arbitrary HTTPS publication, or unpinned recipient. This is application enforcement, not an operating-system firewall.
- Exact templates allow one optional discarded masked identifier (`{masked_id}`: two to twelve mask characters followed by two to four ASCII digits). Never emit the matched suffix, derive account ownership from it, or accept a full number. Existing rules still work. The phone and desktop parser policies agree on this slot.
- Latest completed mail window counts accepted notices and fixed rejection reasons, encrypted with the existing checkpoint. Overlap can repeat counts; this is not lifetime unique count or evidence that every payment was imported. Raw rejected content stays at the provider. Old checkpoints remain readable.
- The cumulative encrypted archive, authenticated recipient, durable before-checkpoint writes, retries and explicit review are retained.

## Additional hardening (draft PR #317)
- Reject hardlinked and non-regular encrypted archives, source checkpoints, grant files and setup files. Open reads nonblocking before validating file metadata; FIFO inputs cannot stall the read path. Existing owner-only file permissions remain mandatory.
- Outlook next-page requests must preserve the original folder, metadata projection, page size and received-time filter, plus one bounded cursor. Reject duplicate JSON fields in HTTP responses. A provider pagination format not matching this policy stops the scan without advancing its checkpoint; actual-provider compatibility remains unverified.
- Desktop amount/date slots use ASCII digits consistently with the native parsers.
- `scripts/finance_source_archive.py` provides authenticated recovery copies of sanitized encrypted observations and their encrypted checkpoints. No grants, source rules, keys, raw notices or provider credentials are copied. The source lock keeps the snapshot consistent. Verify the persisted bundle, reject wrong keys/recipient or tampering, and restore only into a new directory with workers stopped. Owner-only bundle directory required. This is a recovery mechanism, not long-term rollover, an import acknowledgement, automatic backup scheduling, or production certification.
- Synthetic CLI (only with an isolated preview spool, existing test environment and its original recovery key/recipient): `python3 scripts/finance_source_archive.py backup --bundle /private/test-backups/recovery.enc`; use `verify` with the same bundle; `restore --bundle ... --target /private/new-test-spool` requires a new target. If the original directory is lost, use a new empty private spool directory for the key-bound verification context. Preserve the original source configuration separately; do not point a live worker at a restore until its source scopes and checkpoints are verified.
- New tests and exact-revision CI evidence remain pending. No actual owner/device, provider or independent host review has been performed.

## Synthetic acceptance
Run `python3 -m unittest discover -s tests -p 'test_finance_*.py' -v` in the existing test environment (install `scripts/requirements-private-source.txt` first). The Compose/syntax CI job now runs this suite, including enrollment, OAuth, mobile ingress, source safety, sync and recovery. Native parser tests exercise masked acceptance and full-number rejection. CI must pass on the exact candidate SHA.

## Open gates — not certified
1. Independent host-level egress enforcement on the actual Mac, DNS/TLS and local process inspection. Application URL checks are not an OS sandbox.
2. Physical iPhone/Android Shortcuts, device/network, retry, locked-screen and privacy acceptance. iOS cannot read historical Messages; device logs and Shortcuts history are outside ATLAS control.
3. Provider-registered dedicated synthetic accounts, exact label/folder binding and authorized sender/template catalog review; provider scopes can read more than selected folders. Do not authorize primary mail.
4. Real-world template coverage, private merchant allowlist and independently established anonymous account ownership. Do not infer accounts or self-transfers from masked suffixes or amounts. Existing observations remain unclassified pending review.
5. Long-term authenticated archival/acknowledgement protocol beyond 10,000 observations, explicit bounded historical backfill, recovery and storage exhaustion tests on the actual machine. Source retention is required; unsupported notices are not erased.
6. Independent security and release review, complete end-to-end canary checks across actual browser, local host, database, logs, export and AI boundaries. No unconditional 100% security promise.

Do not change the release status or enable real credentials merely to make a connection indicator green.
