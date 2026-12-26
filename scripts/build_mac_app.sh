#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/dist/Gotchu.app"
BIN="$APP/Contents/MacOS/Gotchu"
PLIST="$APP/Contents/Info.plist"
ICONSET="$ROOT/dist/Gotchu.iconset"
MASTER="$ROOT/dist/GotchuIcon.png"

rm -rf "$APP" "$ICONSET" "$ROOT/dist/AI Caller.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$ICONSET"

swiftc -O "$ROOT/macos/render_icon.swift" -framework AppKit -o /tmp/gotchu-render-icon
/tmp/gotchu-render-icon "$MASTER"

for size in 16 32 64 128 256 512; do
  sips -z "$size" "$size" "$MASTER" --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
  double=$((size * 2))
  sips -z "$double" "$double" "$MASTER" --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Gotchu.icns"

cp "$ROOT/macos/Fonts/"*.ttf "$APP/Contents/Resources/"
cp "$ROOT/macos/Fonts/OFL.txt" "$APP/Contents/Resources/Barlow-OFL.txt"

swiftc -parse-as-library -O \
  -framework SwiftUI -framework AppKit -framework WebKit -framework AVFoundation -framework CoreText \
  "$ROOT/macos/GotchuApp.swift" \
  -o "$BIN"

sed "s|PROJECT_ROOT|$ROOT|g" "$ROOT/macos/Info.plist" > "$PLIST"
chmod +x "$BIN"
echo "Built $APP"
