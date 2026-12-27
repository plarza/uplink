#!/bin/sh
# Builds everything, has Apple notarise the app, and publishes it all as a GitHub release.
# Without "publish" it stops before that; publishing the same commit afterwards takes what was built.
# The version is in VERSION. Needs the Account Holder's Apple ID in Xcode, Settings, Accounts.
set -eu
cd "$(dirname "$0")/.."
key=JH8H9T3AN9; issuer=570b1823-77bf-407c-b0a6-8b4c726f5741
p8="$HOME/.appstoreconnect/private_keys/AuthKey_$key.p8"
version=$(cat VERSION); out=dist/release
grep -q "RELEASE: str = \"$version\"" wire/model.blood || { echo "wire/model.blood has another version than VERSION" >&2; exit 1; }
if [ "$(cat "$out/commit" 2>/dev/null)" != "$(git rev-parse HEAD)" ]; then
# Before the long part: a server without its maps cannot run a match.
scripts/server-games.sh dist/server/Games dist/uplinkd-games.tar.gz
./build.sh server
rm -rf "$out"; mkdir -p "$out/Uplink.xcarchive/Products/Applications"
ditto dist/Uplink.app "$out/Uplink.xcarchive/Products/Applications/Uplink.app"
# An archive as Xcode makes them, so that Xcode signs it with the certificate it keeps for this team.
cat > "$out/Uplink.xcarchive/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>ApplicationProperties</key><dict>
<key>ApplicationPath</key><string>Applications/Uplink.app</string><key>Architectures</key><array><string>arm64</string></array>
<key>CFBundleIdentifier</key><string>network.aza.uplink</string><key>CFBundleShortVersionString</key><string>$version</string><key>CFBundleVersion</key><string>1</string>
<key>SigningIdentity</key><string>Apple Development</string><key>Team</key><string>H5A6B4L9W8</string></dict>
<key>ArchiveVersion</key><integer>2</integer><key>CreationDate</key><date>$(date -u +%Y-%m-%dT%H:%M:%SZ)</date><key>Name</key><string>Uplink</string><key>SchemeName</key><string>Uplink</string>
</dict></plist>
P
cat > "$out/export.plist" <<'P'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>method</key><string>developer-id</string><key>destination</key><string>export</string><key>signingStyle</key><string>automatic</string><key>teamID</key><string>H5A6B4L9W8</string>
</dict></plist>
P
xcodebuild -exportArchive -archivePath "$out/Uplink.xcarchive" -exportOptionsPlist "$out/export.plist" -exportPath "$out" -allowProvisioningUpdates > "$out/export.log" 2>&1 || { grep -E "error|EXPORT" "$out/export.log" >&2; exit 1; }
codesign --verify --deep --strict "$out/Uplink.app"
notarise() {
  xcrun notarytool submit "$1" --key "$p8" --key-id "$key" --issuer "$issuer" --wait | tee "$out/notary.log" | grep -E "^  id|status" | tail -1
  grep -q "status: Accepted" "$out/notary.log"
}
# The app is vouched for by itself, so that it opens without a connection, and then the image it comes in.
ditto -c -k --keepParent "$out/Uplink.app" "$out/notarise.zip"
notarise "$out/notarise.zip"
xcrun stapler staple -q "$out/Uplink.app"
uv run -q --with dmgbuild --with pillow art/dmg.py "$out/Uplink.app" "$out/Uplink.dmg"
notarise "$out/Uplink.dmg"
xcrun stapler staple -q "$out/Uplink.dmg"
# What the app reads to learn of a newer version (client/update.blood).
printf '{\n  "version": "%s",\n  "url": "https://github.com/plarza/uplink/releases/download/v%s/Uplink.dmg",\n  "size": %s,\n  "sha256": "%s"\n}\n' "$version" "$version" "$(stat -f %z "$out/Uplink.dmg")" "$(shasum -a 256 "$out/Uplink.dmg" | cut -d' ' -f1)" > "$out/update.json"
cp dist/uplinkd-linux-x86_64 dist/uplinkd-linux-arm64 dist/uplinkd-scribe-linux-x86_64 dist/uplinkd-scribe-linux-arm64 dist/uplinkd-games.tar.gz "$out/"
git rev-parse HEAD > "$out/commit"
fi
[ "${1:-}" = publish ] || { echo "ready in $out; run with publish to release it"; exit 0; }
# What NixOS fetches, by its hash.
hash() { shasum -a 256 "$out/$1" | cut -d' ' -f1; }
printf '{\n  "version": "%s",\n  "uplinkd-linux-x86_64": "%s",\n  "uplinkd-linux-arm64": "%s",\n  "uplinkd-scribe-linux-x86_64": "%s",\n  "uplinkd-scribe-linux-arm64": "%s",\n  "uplinkd-games.tar.gz": "%s"\n}\n' "$version" "$(hash uplinkd-linux-x86_64)" "$(hash uplinkd-linux-arm64)" "$(hash uplinkd-scribe-linux-x86_64)" "$(hash uplinkd-scribe-linux-arm64)" "$(hash uplinkd-games.tar.gz)" > server/release.json
git add server/release.json && git commit -qm "chore: release $version"
git push -q github main
gh release create "v$version" -R plarza/uplink --title "Uplink $version" --notes-file docs/release.md "$out/Uplink.dmg" "$out/update.json" "$out/uplinkd-linux-x86_64" "$out/uplinkd-linux-arm64" "$out/uplinkd-scribe-linux-x86_64" "$out/uplinkd-scribe-linux-arm64" "$out/uplinkd-games.tar.gz"
# Last, because pushing here is what updates the servers. With "later" that waits, for when people are talking.
[ "${2:-}" != later ] || { echo "released; git push origin main updates the servers"; exit 0; }
git push -q origin main
