#!/bin/bash
# Build VOPA.app, a launcher for the local runtime that opens with a double
# click, into ~/Applications (or into the folder given as the first argument).
#
# The app opens scripts/local/VOPA.command of this checkout in Terminal, so it
# needs the repository, uv and the `local` extra, and must be rebuilt if the
# repository moves. It is not signed: it runs on the Mac that built it.
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
dest_dir="${1:-$HOME/Applications}"
app="$dest_dir/VOPA.app"
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

mkdir -p "$dest_dir"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"

cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>VOPA</string>
  <key>CFBundleDisplayName</key>
  <string>VOPA</string>
  <key>CFBundleIdentifier</key>
  <string>io.github.leobernazzoli.vopa</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>VOPA</string>
  <key>CFBundleIconFile</key>
  <string>VOPA</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>15.0</string>
</dict>
</plist>
PLIST

{
  echo '#!/bin/bash'
  printf 'exec open -a Terminal %q\n' "$repo/scripts/local/VOPA.command"
} > "$app/Contents/MacOS/VOPA"
chmod +x "$app/Contents/MacOS/VOPA"

# Icon: drawn with Pillow, then packed with the macOS tools sips and iconutil.
iconset="$(mktemp -d)/VOPA.iconset"
mkdir -p "$iconset"
if (cd "$repo" && uv run python scripts/local/make_icon.py "$iconset/icon_512x512@2x.png"); then
  for size in 16 32 128 256 512; do
    sips -z "$size" "$size" "$iconset/icon_512x512@2x.png" --out "$iconset/icon_${size}x${size}.png" >/dev/null
    double=$((size * 2))
    if [ "$size" -ne 512 ]; then
      sips -z "$double" "$double" "$iconset/icon_512x512@2x.png" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
    fi
  done
  iconutil -c icns "$iconset" -o "$app/Contents/Resources/VOPA.icns"
else
  echo "Could not draw the icon; VOPA.app gets the default one." >&2
fi
rm -rf "$(dirname "$iconset")"

echo "Built $app"
echo "Open it from Finder or Spotlight. The first start builds the web app and creates the databases."
