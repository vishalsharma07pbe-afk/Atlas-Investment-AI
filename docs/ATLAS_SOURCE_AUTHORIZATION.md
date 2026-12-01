# Source authorization — engineering preview

ATLAS remains synthetic-only. No provider consent is requested or real email accessed during CI. The isolated collector uses dedicated Gmail labels or Outlook folders, metadata first, an exact allowlist of senders/templates, pending observations, and the existing encrypted cumulative spool.

The new `finance_source_oauth.py` module defines one-time, expiring, loopback-bound PKCE enrollment, exact read-only scopes, fixed HTTPS token endpoints, refresh rotation and Google grant revocation. Its mocked tests verify no broadened scopes, invalid state, callback reuse or untrusted endpoints. It is not a deployed consent listener or secure credential-store integration.

Official contracts:
- Google desktop OAuth: https://developers.google.com/identity/protocols/oauth2/native-app
- Microsoft authorization code flow: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow

Gmail read-only and Outlook Mail.Read are provider-wide capabilities; the local application must separately enforce selected label/folder restrictions. Microsoft offline_access enables refresh; removing the local credential is not provider-side revocation. Owner consent removal is required through the Microsoft account or organization. Do not request Mail.ReadWrite, Mail.Send or administrative session revocation.

Remaining: reviewed local callback listener and consent UI, OS secret-store persistence, actual provider registration/approval, refresh retry scheduler, incremental cursor/backfill, revocation UX and permissioned acceptance. The existing selected SMS synthetic export is not a phone-access integration. Android distribution/permissions and iOS limitations require explicit platform implementation and testing. No blanket mailbox access or bank linking is enabled.
