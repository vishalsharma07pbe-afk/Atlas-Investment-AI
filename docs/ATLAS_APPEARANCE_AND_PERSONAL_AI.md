# ATLAS unified appearance and Personal AI

## Appearance

The original light and dark palettes remain available alongside twelve approved concept-derived palettes. The shared catalog is the source of truth for the terminal and integrated finance workspace. Auto is a system-following preference, not a fifteenth theme. Selection is persisted locally. The assistant mark is one original, reusable SVG inspired by the final concept; it is not a pixel-exact reproduction of the generated 3D image. No remote image service is used.

| Palette | Direction |
| --- | --- |
| Original Dark | Existing dark |
| Original Light | Existing light |
| Lavender Cloud | Soft lavender |
| Peach Serenity | Warm peach |
| Midnight Orbit | Deep navy/violet |
| Electric Prism | Bright multicolor |
| Emerald Graphite | Emerald and graphite |
| Indigo Nebula | Indigo and blue |
| Midnight Gold | Black and gold |
| Coral Quartz | Coral and rose |
| Sunset Ember | Copper and orange |
| Jade Forest | Jade and green |
| Cyber Magenta | Pink and violet |
| Blue Violet Aurora | Blue and violet |

## Integrated workspace

The Personal AI modal floats over the research dashboard, blurs its backdrop, and preserves research layout. Minimize/close resumes the current workspace; explicit vault locking remains available. Overview can be explored without creating encrypted records. Existing vault passwords and encrypted backups are not reset. Setup and restore are deliberate actions. Category tiles drill down to actual ledger entries, period totals use canonical financial logic, and holdings use the existing portfolio interface with freshness and missing-price state. Empty or unobserved values are not fabricated. Cash flow is not cash balance. Chart gains/loss colors retain meaning independently of the selected theme.

## Approved test-source connections (not production release)

1. Unlock or create the encrypted test workspace. Open Personal AI → Connections and explicitly enable its encrypted inbox. Copy the temporary local setup package only when prompted.
2. On the Mac, in the ATLAS repository, create or activate a suitable local Python virtual environment, install `python3 -m pip install -r scripts/requirements-private-source.txt`, and run `python3 scripts/finance_source_setup.py --confirm-synthetic-preview`. The owner-operated console binds only to 127.0.0.1:5182. macOS Command Line Tools and Keychain authorization are required.
3. Paste the package into that local console, verify pairing, clear the clipboard. Register a desktop OAuth client for Gmail/Outlook, choose a dedicated approved label/folder and exact sanitized payment template rules, and explicitly authorize the selected test account.
4. For iPhone, build/sign the preview companion in Xcode, start the TLS receiver on an explicit private LAN address, transfer the private pairing package directly, and configure the supported selected-message Shortcuts automation. Historical iPhone inbox access is not supported. Android requires an appropriate installation and permission review. Delete pairing files after import. A receiver-ready status does not establish that a handset has been connected or a transaction observed.
5. Keep the helper running while collecting approved test data. Pause or disconnect within the local console; revoke Microsoft access separately where required. Imports remain pending until reviewed. The main UI requests only coarse status from the paired local origin; the helper does not return financial values or credentials in that status. No local setup status is assumed when the browser cannot reach the helper.

The feature remains engineering-preview/test-only. Actual provider registration, device signing, real-message template validation, live-source security acceptance and automatic OS startup are outstanding. Do not use real financial data or production credentials until those release gates are accepted. The local consent console is separate only for credential isolation; all financial navigation remains inside ATLAS.
