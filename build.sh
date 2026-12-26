#!/bin/sh
# Builds dist/Uplink.app. With "server", also the Linux servers.
set -eu
cd "$(dirname "$0")"
PATH="$HOME/.blood/bin:$PATH"
scripts/opus.sh
version=$(cat VERSION)
build=$(git rev-list --count HEAD 2>/dev/null || echo 1)
app=dist/Uplink.app/Contents
# Nothing from an earlier build stays inside.
rm -rf dist/Uplink.app
mkdir -p "$app/MacOS" "$app/Resources"
blood build uplink.main -o "$app/MacOS/Uplink"
cp client/res/art.z client/res/sounds.z assets/Uplink.icns "$app/Resources/"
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
codesign --options runtime --entitlements scripts/uplink.entitlements --force --sign "${who:--}" "dist/Uplink.app"
if [ "${1:-}" = server ]; then scripts/server.sh; fi
