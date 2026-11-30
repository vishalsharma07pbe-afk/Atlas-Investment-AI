#!/bin/bash
# Build only on macOS; never install, notarize, publish or access an owner vault.
set -euo pipefail
umask 077
[[ "$(uname -s)" == Darwin ]] || { echo "macOS required" >&2; exit 1; }
root="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:?Supply a NEW output directory outside the repository}"
[[ ! -e "$out" ]] || { echo "Output already exists; refusing overwrite" >&2; exit 1; }
mkdir -m 700 "$out"
out="$(cd "$out" && pwd)"
app="$out/ATLAS Private Preview.app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cd "$root/frontend/trading-dashboard"
ATLAS_PRIVATE_AI_MODE=0 npm run build:private
cp -R dist-private "$app/Contents/Resources/web"
cd "$root"
cp native/macos/Info.plist "$app/Contents/Info.plist"
xcrun swiftc -swift-version 5 -O -target "$(uname -m)-apple-macosx13.0" native/macos/AtlasVaultStore.swift native/macos/StaticServer.swift native/macos/main.swift -o "$app/Contents/MacOS/ATLAS"
# Ad-hoc signature is for engineering preview only, never consumer distribution.
identity="${ATLAS_NATIVE_SIGN_IDENTITY:--}"
codesign --force --sign "$identity" --options runtime --entitlements native/macos/Preview.entitlements "$app"
codesign --verify --strict --verbose=2 "$app"
"$app/Contents/MacOS/ATLAS" --synthetic-self-test
/usr/bin/ditto -c -k --keepParent "$app" "$out/atlas-native-preview.zip"
(cd "$out" && /usr/bin/shasum -a 256 atlas-native-preview.zip > atlas-native-preview.zip.sha256)
echo "Native preview packaged; not notarized or approved for real financial data."
