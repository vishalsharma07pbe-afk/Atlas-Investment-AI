# Private source safety — release gate

**Status: engineering preview; production email and SMS authorization NOT ACCEPTED.**
Do not connect the primary mailbox or banking messages. Neither a green CI run nor synthetic data proves zero leakage. No permission request is needed to run the tests.

## Enforced changes
- Mail transport requires both explicit synthetic-preview and approved-test-account settings; no direct bearer-token environment fallback. Saved grants do not trigger scans or resume outside that mode. OAuth itself remains provider-scoped read-only, not label-scoped.
- Collector HTTP credentials are restricted to the exact Gmail/Graph read routes or the paired loopback inbox endpoints. No redirects, proxy environment, arbitrary HTTPS publication, or unpinned recipient. This is application enforcement, not an operating-system firewall.
- Exact templates allow one optional discarded masked identifier (`{masked_id}`: two to twelve mask characters followed by two to four ASCII digits). Never emit the matched suffix, derive account ownership from it, or accept a full number. Existing rules still work. The phone and desktop parser policies agree on this slot.
- Latest completed mail window counts accepted notices and fixed rejection reasons, encrypted with the existing checkpoint. Overlap can repeat counts; this is not lifetime unique count or evidence that every payment was imported. Raw rejected content stays at the provider. Old checkpoints remain readable.
- The cumulative encrypted archive, authenticated recipient, durable before-checkpoint writes, retries and explicit review are retained.

## Synthetic acceptance
Run `python3 -m unittest tests.test_finance_source_safety tests.test_finance_message_publisher tests.test_finance_source_sync tests.test_finance_observation_spool tests.test_finance_source_setup -v` in the existing test environment. Native parser tests exercise masked acceptance and full-number rejection. CI must pass on the exact candidate SHA.

## Open gates — not certified
1. Independent host-level egress enforcement on the actual Mac, DNS/TLS and local process inspection. Application URL checks are not an OS sandbox.
2. Physical iPhone/Android Shortcuts, device/network, retry, locked-screen and privacy acceptance. iOS cannot read historical Messages; device logs and Shortcuts history are outside ATLAS control.
3. Provider-registered dedicated synthetic accounts, exact label/folder binding and authorized sender/template catalog review; provider scopes can read more than selected folders. Do not authorize primary mail.
4. Real-world template coverage, private merchant allowlist and independently established anonymous account ownership. Do not infer accounts or self-transfers from masked suffixes or amounts. Existing observations remain unclassified pending review.
5. Long-term authenticated archival/acknowledgement protocol beyond 10,000 observations, explicit bounded historical backfill, recovery and storage exhaustion tests on the actual machine. Source retention is required; unsupported notices are not erased.
6. Independent security and release review, complete end-to-end canary checks across actual browser, local host, database, logs, export and AI boundaries. No unconditional 100% security promise.

Do not change the release status or enable real credentials merely to make a connection indicator green.
