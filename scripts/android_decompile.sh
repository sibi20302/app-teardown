#!/bin/bash
# Download an Android app from APKPure (apkeep, arm64-v8a) -> jadx Java sources + the APK's text assets -> one <pkg>.tar.zst
# archive, then delete the APK and the working tree. Static only: the app is never installed or run. Skips packages already
# archived, so a killed run resumes where it stopped.
#
# Usage: android_decompile.sh <package | file with one package per line> [out_dir=./data/apps/decomp] [parallel=1]
# Env:   DISK_FLOOR_GB (default 30) - a package is skipped when the out_dir disk has less free space than this.
# Archive layout: out/sources/** (jadx), out/assets/<apk>/** (json/xml/txt/js/html/properties under 2 MB, from assets/ and
#                 res/raw/ of every APK in the bundle), out/meta.json (package, version, APK sha256, UTC time, file counts).
# Log: <out_dir>/decompile.log (one line per package: ok / skip / FAIL with the reason).
set -u
ARG=${1:?usage: android_decompile.sh <package|list-file> [out_dir] [parallel]}
OUT=${2:-./data/apps/decomp}; P=${3:-1}; HERE=$(cd "$(dirname "$0")" && pwd); export OUT HERE DISK_FLOOR_GB=${DISK_FLOOR_GB:-30}
mkdir -p "$OUT"; LOG=$OUT/decompile.log
for t in apkeep jadx zstd python3; do command -v $t >/dev/null || { echo "missing tool: $t (see SKILL.md setup)"; exit 1; }; done

one() {
  pkg=$1; arc=$OUT/$pkg.tar.zst
  [ -f "$arc" ] && { echo "$pkg skip (archived)"; return; }
  free=$(df -g "$OUT" | awk 'NR==2{print $4}')
  [ "$free" -lt "$DISK_FLOOR_GB" ] && { echo "$pkg skip (disk ${free} GB < ${DISK_FLOOR_GB} GB floor)"; return; }
  w=$OUT/tmp/$pkg; rm -rf "$w"; mkdir -p "$w/out"
  apkeep -a "$pkg" -d apk-pure -o arch=arm64-v8a,acknowledge_dangers=true "$w" >"$w/dl.log" 2>&1
  f=$(ls "$w"/*.xapk "$w"/*.apk 2>/dev/null | head -1)
  [ -z "$f" ] && { echo "$pkg FAIL download: $(tail -1 "$w/dl.log")"; rm -rf "$w"; return; }
  nice -n 19 jadx --no-res -j 2 -d "$w/out" "$f" >"$w/jadx.log" 2>&1
  n=$(find "$w/out/sources" -name '*.java' 2>/dev/null | wc -l | tr -d ' ')
  [ "$n" -eq 0 ] && { echo "$pkg FAIL jadx: $(tail -1 "$w/jadx.log")"; rm -rf "$w"; return; }
  # text assets (remote-config defaults, ad-unit maps, bundled JS) that --no-res leaves out, + meta.json
  nice -n 19 python3 -I "$HERE/android_assets.py" "$f" "$w/out" "$pkg" "$n" >/dev/null || echo "$pkg WARN assets/meta step failed"
  COPYFILE_DISABLE=1 tar -C "$w" -cf - out | zstd -q -T2 -o "$arc"
  echo "$pkg ok java=$n size=$(du -h "$arc" | cut -f1)"; rm -rf "$w"
}
export -f one
if [ -f "$ARG" ]; then LIST=$ARG; else LIST=$(mktemp); echo "$ARG" > "$LIST"; fi
echo "START $(date -u '+%F %T') UTC $(grep -c . "$LIST") app(s) P=$P" >> "$LOG"
grep . "$LIST" | xargs -P "$P" -I{} bash -c 'one {}' 2>&1 | tee -a "$LOG"
rmdir "$OUT/tmp" 2>/dev/null
echo "DONE $(date -u '+%F %T') UTC" >> "$LOG"
