# Source authorization — engineering preview

ATLAS remains synthetic-only. No provider consent is requested or real email accessed during CI. The isolated collector uses dedicated Gmail labels or Outlook folders, metadata first, an exact allowlist of senders/templates, pending observations, and the existing encrypted cumulative spool.

The new `finance_source_oauth.py` module defines one-time, expiring, loopback-bound PKCE enrollment, exact read-only scopes, fixed HTTPS token endpoints, refresh rotation and Google grant revocation. Its mocked tests verify no broadened scopes, invalid state, callback reuse or untrusted endpoints. It is not a deployed consent listener or secure credential-store integration.

Official contracts:
- Google desktop OAuth: https://developers.google.com/identity/protocols/oauth2/native-app
- Microsoft authorization code flow: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow

Gmail read-only and Outlook Mail.Read are provider-wide capabilities; the local application must separately enforce selected label/folder restrictions. Microsoft offline_access enables refresh; removing the local credential is not provider-side revocation. Owner consent removal is required through the Microsoft account or organization. Do not request Mail.ReadWrite, Mail.Send or administrative session revocation.

Remaining: reviewed local callback listener and consent UI, OS secret-store persistence, actual provider registration/approval, refresh retry scheduler, incremental cursor/backfill, revocation UX and permissioned acceptance. The existing selected SMS synthetic export is not a phone-access integration. Android distribution/permissions and iOS limitations require explicit platform implementation and testing. No blanket mailbox access or bank linking is enabled.

## Isolated desktop enrollment and grant persistence

The subsequent `finance_source_enrollment.py` adds an owner-initiated loopback HTTP callback, one-time PKCE exchange, encrypted owner/client/selected-source-bound grant storage, atomic refresh rotation and local disconnect/Google revocation. The collector can consume the encrypted grant only in explicitly enabled approved-test-account mode, while its existing synthetic-source gate remains mandatory. No production activation is implied. Use a dedicated 32-byte key injected from an OS secret store; never share it with the core app or place it in source control. Register an appropriate desktop app and the exact supported loopback redirect with each provider. The command uses a dynamic loopback port by default; a registered fixed port can be selected. No real account was authorized in CI. Microsoft local disconnect still requires owner-side removal of provider consent. A browser-based in-panel enrollment UI and native mobile SMS bridge remain outstanding.

## Incremental preview runner

The owner-run isolated `finance_source_sync.py` supports bounded explicit historical start, 7-day windows, received-time filtering and metadata verification, 48-hour overlap, cap-driven window splitting, encrypted per-source checkpoints, archive-before-cursor durability, exponential retry, and cumulative publication retry. `--loop` performs one bounded cycle every five minutes. No real source is enabled by default. Older relabeled or backdated messages outside the overlap require a new explicit backfill/migration; this is not a provider history/delta completeness certificate. Gmail API filtering: https://developers.google.com/workspace/gmail/api/guides/filtering ; Outlook folder messages: https://learn.microsoft.com/en-us/graph/api/mailfolder-list-messages?view=graph-rest-1.0 . Native SMS permission and real-provider acceptance still required.

## Android SMS bridge (test-device preview)

The desktop TLS ingress accepts only bounded schema-2 pending payment observations, authenticates a separate device capability, commits to the shared encrypted archive before acknowledging the packet hash, and retries cumulative encrypted inbox publishing. The Android device never receives the ATLAS publisher credential or vault key. Bind explicitly to a private address; certificate pin and IP SAN are required. Use test messages only until permissioned release acceptance. Existing mail and SMS workers must share the same spool directory, key and recipient. No automatic amount-only duplicate collapse.

The Android companion is in `native/android-sms/`. It retains only sanitized pending observations, uses Android Keystore and atomic encrypted state, and retries pinned TLS delivery. Its distinct `Sanitized SMS notice` source enum is accepted by the existing archive and ledger. Equal-field cross-source matches require owner confirmation before the canonical duplicate resolution; no automatic nature or duplicate assumption. The new Android workflow compiles a debug preview and tests the parser, not a physical phone or real bank SMS. No full-inbox iOS authorization exists.

## iOS selected-message alternative

`native/ios-sms/` implements a Shortcuts App Intent, on-device strict parser, Keychain-backed encrypted sanitized outbox, pinned local TLS delivery, discretionary retry and explicit enable/pause/disconnect. It does not read the SMS inbox; the owner configures a selected-sender Message automation where iOS exposes its text, or invokes the action manually. Source identity is not authenticated and equal messages remain separately reviewable. Unsigned simulator build and synthetic parser checks are added to CI; signing, actual Shortcuts input support and real-device acceptance remain pending.
