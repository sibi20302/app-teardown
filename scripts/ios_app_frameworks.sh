#!/bin/bash
# List the SDK frameworks bundled in an iOS app, with version and whether the binary is FairPlay-encrypted. Read-only.
# The app comes from an iPhone/iPad app installed on an Apple-silicon Mac (/Applications/<X>.app/Wrapper/<X>.app) or an unzipped
# .ipa (Payload/<X>.app). App Store binaries are usually encrypted (cryptid 1): use the vendor's own build of the same version
# (ios_sdk_fetch.py) for Ghidra, and use this list to pick the versions.
# Usage: ios_app_frameworks.sh <path to .app> [out.tsv]      Output columns: framework, version, build, cryptid, binary
set -u
APP=${1:?usage: ios_app_frameworks.sh <path to .app> [out.tsv]}; OUT=${2:-/dev/stdout}
[ -d "$APP/Wrapper" ] && APP=$(ls -d "$APP"/Wrapper/*.app | head -1)  # given the Mac wrapper, step into the real bundle
pl() { /usr/libexec/PlistBuddy -c "Print :$2" "$1" 2>/dev/null; }
crypt() { otool -l "$1" 2>/dev/null | awk '/LC_ENCRYPTION_INFO/{f=1} f&&/cryptid/{print $2; exit}'; }
{
  printf "framework\tversion\tbuild\tcryptid\tbinary\n"
  main=$APP/$(pl "$APP/Info.plist" CFBundleExecutable)
  printf "%s (app)\t%s\t%s\t%s\t%s\n" "$(pl "$APP/Info.plist" CFBundleIdentifier)" "$(pl "$APP/Info.plist" CFBundleShortVersionString)" \
    "$(pl "$APP/Info.plist" CFBundleVersion)" "$(crypt "$main")" "$main"
  for fw in "$APP"/Frameworks/*.framework; do
    [ -d "$fw" ] || continue
    exe=$(pl "$fw/Info.plist" CFBundleExecutable); bin=$fw/${exe:-$(basename "$fw" .framework)}
    printf "%s\t%s\t%s\t%s\t%s\n" "$(basename "$fw" .framework)" "$(pl "$fw/Info.plist" CFBundleShortVersionString)" \
      "$(pl "$fw/Info.plist" CFBundleVersion)" "$(crypt "$bin")" "$bin"
  done
  for d in "$APP"/Frameworks/*.dylib; do [ -f "$d" ] && printf "%s\t\t\t%s\t%s\n" "$(basename "$d")" "$(crypt "$d")" "$d"; done
} > "$OUT"
