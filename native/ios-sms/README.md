# iPhone selected-message SMS connection — synthetic preview

iOS does not allow a normal third-party app to read the Messages database. This companion exposes an App Intents action for a user-created Shortcuts Message automation, not general inbox permission. The actual Personal AI, accounting and reporting stay in ATLAS on the desktop.

Build the unsigned simulator preview with Xcode: xcodebuild -project native/ios-sms/AtlasSMS.xcodeproj -target AtlasSMS -sdk iphonesimulator -configuration Debug CODE_SIGNING_ALLOWED=NO build. For a real test device, select your authorized signing team in Xcode. Do not distribute the preview as a production app.

Use the same owner-operated TLS receiver and private pairing file format described in native/android-sms/README.md. Transfer the pairing file privately, import it in the companion, delete the transfer copy, and explicitly enable selected-message capture. Allow Local Network access if iOS requests it. No ATLAS account token or vault key goes to the phone. No HTTP or unpinned TLS fallback.

On a supported iOS version:
1. In Shortcuts, create a personal Message automation limited to one approved test bank sender and the corresponding exact template. Select automatic execution if offered.
2. Add the ATLAS SMS Preview action **Capture approved payment notice**. Use the exact approved sender as a constant for that single-sender trigger (or a selected sender value where supported). Pass the selected message text as the action input if your iOS version exposes it. Never add an action that uploads the original text or sends it to cloud AI.
3. Run the automation with synthetic notices and inspect the pending observation in ATLAS. If the trigger does not expose message text on that device, use the action manually with a selected test message. Do not use private APIs, accessibility scraping, or an unrestricted Messages export.
4. The companion filters on-device. It retains only sanitized pending observations in an AES-GCM protected outbox, with a device-only Keychain key, and attempts pinned TLS delivery. Retry on the next action, via the retry button, or through discretionary iOS background refresh. The desktop receipt means the shared encrypted archive is durable, not that the payment has been confirmed.
5. Pause or disconnect in the companion and remove the Shortcuts automation. Rotate the receiver capability to invalidate a pairing. A request already in flight may arrive after pause.

Important limitations: no historical inbox access, no verified provider SMS ID or sender authentication from the Shortcut, no guaranteed background timing. Each selected capture gets a new UUID; retries preserve the queued UUID. Identical text may represent distinct payments, so automatic deduplication by text/amount is prohibited. The existing ATLAS review can explicitly link matching observations. Shortcuts is managed by iOS; its own input handling and histories are not controlled by this app. Real-device signing, supported Shortcuts variables, locked-device execution, local network permission and live test-device acceptance remain unverified. Only synthetic messages are authorized at this stage.

Apple references: https://support.apple.com/guide/shortcuts/communication-triggers-apdd711f9dff/ios and https://support.apple.com/guide/shortcuts/add-automations-apdfbdbd7123/ios
