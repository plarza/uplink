#!/bin/sh
# Builds dist/Uplink.app. With "server", also the Linux servers.
set -eu
cd "$(dirname "$0")"
PATH="$HOME/.blood/bin:$PATH"
# Offline asset preparation is separate from fast app-only rebuilds.
if [ "${1:-}" = assets ]; then
    uv run --with numpy==2.5.5 --with pillow==13.0.0 --with embreex==4.4.0.post1 python games/pack.py --all
    set -- compact
fi
if [ "${1:-}" = compact ]; then
    exec uv run --with numpy==2.5.5 --with pillow==13.0.0 python games/compact.py
fi
if [ "${1:-}" = packs ]; then
    shift
    exec uv run --with numpy==2.5.5 --with pillow==13.0.0 --with embreex==4.4.0.post1 python games/packs.py "$@"
fi
scripts/opus.sh
version=$(cat VERSION)
build=$(git rev-list --count HEAD 2>/dev/null || echo 1)
mkdir -p dist
stage=$(mktemp -d dist/.build.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
app=$stage/Uplink.app/Contents
mkdir -p "$app/MacOS" "$app/Resources"
blood build uplink.main -o "$app/MacOS/Uplink"
if xcrun -f metal >/dev/null 2>&1; then
    python3 scripts/game-shaders.py "$app/Resources/arena.metallib"
fi
cp client/res/art.z client/res/sounds.z assets/Uplink.icns "$app/Resources/"
# Fun data is fetched as a single archive from the pinned release on first selection.
cat > "$app/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>Uplink</string>
<key>CFBundleIdentifier</key><string>network.aza.uplink</string>
<key>CFBundleExecutable</key><string>Uplink</string>
<key>CFBundleIconFile</key><string>Uplink</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$version</string>
<key>CFBundleVersion</key><string>$build</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>LSApplicationCategoryType</key><string>public.app-category.social-networking</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSMicrophoneUsageDescription</key><string>Uplink sends your voice to the people in your channel.</string>
<key>NSCameraUsageDescription</key><string>Uplink shows your camera to the people in your channel when you turn it on.</string>
<key>NSLocalNetworkUsageDescription</key><string>Uplink connects to servers on your own network.</string>
<key>CFBundleURLTypes</key><array><dict><key>CFBundleURLName</key><string>Uplink invitation</string><key>CFBundleURLSchemes</key><array><string>uplink</string></array></dict></array>
</dict></plist>
P
# A steady signature, so that macOS remembers what it has allowed from one build to the next.
who=$(security find-identity -v -p codesigning | awk '/Apple Development|Developer ID Application/ { print $2; exit }')
codesign --options runtime --entitlements scripts/uplink.entitlements --force --sign "${who:--}" "$stage/Uplink.app"
codesign --verify --deep --strict "$stage/Uplink.app"
if [ -d dist/Uplink.app ]; then mv dist/Uplink.app "$stage/previous.app"; fi
if ! mv "$stage/Uplink.app" dist/Uplink.app; then
    if [ -d "$stage/previous.app" ]; then mv "$stage/previous.app" dist/Uplink.app; fi
    exit 1
fi
if [ "${1:-}" = server ]; then scripts/server.sh; fi
