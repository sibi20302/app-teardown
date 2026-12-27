#!/bin/bash
# Decompile one iOS SDK binary (framework Mach-O or static .a library) to pseudo-C with Ghidra headless. One SDK per run: a big
# SDK takes 20-90 min and several GB of RAM. Reruns skip finished outputs.
# Input: an unencrypted binary (cryptid 0 from ios_app_frameworks.sh, or a vendor build from ios_sdk_fetch.py); pick the
#        ios-arm64 slice of an .xcframework, not the simulator one.
# Output: <out_dir>/<name>.c.zst (every function with address and recovered Obj-C / Swift name) + <name>.log
# Usage: ios_decompile.sh <name, e.g. AppLovinSDK-13.6.0> <binary> [out_dir=./data/apps/ios_sdks/decomp]
# Env:   GHIDRA_HEADLESS (default: Homebrew ghidra's analyzeHeadless), JAVA_HOME (default: Homebrew openjdk@21), MAX_CPU (default 6)
set -u
NAME=${1:?usage: ios_decompile.sh <name> <binary> [out_dir]}; BIN=${2:?binary path}; O=${3:-./data/apps/ios_sdks/decomp}
HERE=$(cd "$(dirname "$0")" && pwd); P=$O/ghidra_proj; mkdir -p "$O" "$P"
H=${GHIDRA_HEADLESS:-/opt/homebrew/opt/ghidra/libexec/support/analyzeHeadless}
export JAVA_HOME=${JAVA_HOME:-/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home}; export PATH=$JAVA_HOME/bin:$PATH
[ -x "$H" ] || { echo "Ghidra analyzeHeadless not found at $H (brew install ghidra, or set GHIDRA_HEADLESS)"; exit 1; }
[ -s "$O/$NAME.c.zst" ] && { echo "$NAME skip (done)"; exit 0; }
[ -f "$BIN" ] || { echo "$NAME FAIL missing $BIN"; exit 1; }
if otool -l "$BIN" 2>/dev/null | awk '/LC_ENCRYPTION_INFO/{f=1} f&&/cryptid/{print $2; exit}' | grep -q 1; then
  echo "$NAME FAIL $BIN is FairPlay-encrypted (cryptid 1): fetch the vendor build of the same version instead"; exit 1
fi
s=$(date +%s); rm -f "$O/$NAME.c"; src=$BIN; rec=""
if file "$BIN" | grep -q "ar archive"; then  # static library: unpack the .o members and import them all (one program each)
  src=$O/tmp_$NAME; rm -rf "$src"; mkdir -p "$src"; abs=$(cd "$(dirname "$BIN")" && pwd)/$(basename "$BIN")
  (cd "$src" && ar -x "$abs") && rm -f "$src/__.SYMDEF"*; rec="-recursive"
fi
nice -n 19 "$H" "$P" "$NAME" -import "$src" $rec -overwrite -scriptPath "$HERE/ghidra" -postScript DecompileAll.java "$O/$NAME.c" \
  -deleteProject -max-cpu "${MAX_CPU:-6}" > "$O/$NAME.log" 2>&1
[ -s "$O/$NAME.c" ] || { echo "$NAME FAIL (no output) $(grep -m2 -E 'ERROR|Exception' "$O/$NAME.log")"; exit 1; }
rm -rf "$O/tmp_$NAME"; zstd -q -19 -T2 --rm "$O/$NAME.c"
echo "$NAME ok $(grep -o 'DecompileAll: [0-9]* functions ok, [0-9]* failed' "$O/$NAME.log" | awk '{o+=$2; f+=$5; n++} END{print n" program(s), "o" functions ok, "f" failed"}') min=$(( ($(date +%s) - s) / 60 ))"
