#!/bin/bash
# Verify only; never mount, install, launch or update a candidate.
set -euo pipefail
[[ "$(uname -s)" == Darwin ]] || { echo "macOS required" >&2; exit 1; }
[[ $# == 3 ]] || { echo "Usage: verify-native-package.sh APP ZIP TRUSTED_SHA256 (set ATLAS_EXPECTED_TEAM_ID)" >&2; exit 2; }
app="$1"; zip="$2"; expected="$3"
team="${ATLAS_EXPECTED_TEAM_ID:?Supply independently trusted Developer ID Team ID}"
commit="${ATLAS_EXPECTED_RELEASE_SHA:?Supply independently approved full commit SHA}"
arch="${ATLAS_EXPECTED_ARCH:-arm64}"
root="$(cd "$(dirname "$0")/.." && pwd)"
python3 "$root/scripts/native_package_manifest.py" verify "$app" "$commit" "$arch" developer-signed-preview
[[ "$team" =~ ^[A-Z0-9]{10}$ && "$expected" =~ ^[a-f0-9]{64}$ && -d "$app" && ! -L "$app" && -f "$zip" && ! -L "$zip" ]] || exit 2
actual="$(/usr/bin/shasum -a 256 "$zip" | /usr/bin/awk '{print $1}')"
[[ "$actual" == "$expected" ]] || { echo "Archive checksum mismatch" >&2; exit 1; }
# Require byte-for-byte match of the archive's regular file contents to the
# selected app (no extraction, symlinks, alternate paths or extra files).
python3 - "$app" "$zip" <<'PY'
import hashlib, os, pathlib, stat, sys, zipfile
app=pathlib.Path(sys.argv[1])
files={}
for p in app.rglob("*"):
    if p.is_symlink(): raise SystemExit("Symlink rejected")
    if p.is_file(): files[p.relative_to(app.parent).as_posix()]=hashlib.sha256(p.read_bytes()).digest()
with zipfile.ZipFile(sys.argv[2]) as z:
    seen=set(); total=0
    for item in z.infolist():
        name=item.filename
        if name.startswith("__MACOSX/"): continue
        if item.is_dir(): continue
        mode=item.external_attr>>16
        if stat.S_ISLNK(mode) or name not in files or name in seen: raise SystemExit("Unexpected archive member")
        total+=item.file_size
        if total>100_000_000: raise SystemExit("Package too large")
        if hashlib.sha256(z.read(item)).digest()!=files[name]: raise SystemExit("Archive/app mismatch")
        seen.add(name)
    if seen!=set(files): raise SystemExit("Missing package files")
PY
/usr/bin/codesign --verify --strict --verbose=2 --requirement="anchor apple generic and certificate leaf[subject.OU] = \"$team\" and identifier \"local.atlas.private-preview\"" "$app"
/usr/sbin/spctl --assess --type execute "$app"
xcrun stapler validate "$app"
echo "Signature, notarization, pinned developer and archive match verified. No installation performed."
