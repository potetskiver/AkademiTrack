#!/bin/bash
# Builds AkademiTrack's macOS helpers from source as universal (arm64 + x86_64) binaries.
#
#   Native/macOS/build.sh <output-dir> [version]
#
# Produces:
#   <output-dir>/AkademiTrackNotifier.app   notification helper (needs its own bundle id)
#   <output-dir>/AkademiAuth                Touch ID / password check
#
# Both are ad-hoc signed here; build.py re-signs them with a real identity when given one.
# Called automatically by AkademiTrack.csproj when building on macOS.
set -euo pipefail

OUT="${1:?usage: build.sh <output-dir> [version]}"
VERSION="${2:-0.0.0}"
SRC="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$SRC/../.." && pwd)"

CFLAGS=(-arch arm64 -arch x86_64 -mmacosx-version-min=11.0 -fobjc-arc -O2 -Wall)

rm -rf "$OUT"
mkdir -p "$OUT"

# Notification helper bundle
APP="$OUT/AkademiTrackNotifier.app/Contents"
mkdir -p "$APP/MacOS" "$APP/Resources"
xcrun clang "${CFLAGS[@]}" -framework AppKit -framework UserNotifications \
    "$SRC/AkademiNotify.m" -o "$APP/MacOS/AkademiTrackNotifier"
sed "s/__VERSION__/$VERSION/g" "$SRC/Notifier-Info.plist" > "$APP/Info.plist"
cp "$ROOT/Assets/AT-1024.icns" "$APP/Resources/Icon.icns"
codesign --force --sign - "$OUT/AkademiTrackNotifier.app"

# Identity check
xcrun clang "${CFLAGS[@]}" -framework Foundation -framework LocalAuthentication \
    "$SRC/AkademiAuth.m" -o "$OUT/AkademiAuth"
codesign --force --sign - "$OUT/AkademiAuth"
