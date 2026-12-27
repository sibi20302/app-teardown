#!/bin/bash
# One command, no AI needed: Android package(s) -> decompile -> ad-stack scan (xlsx) -> HTML teardown page per app.
# Usage: teardown.sh <package | file with one package per line> [work_dir=./app-teardown]
# Output: <work_dir>/outputs/<name>_adstack_scan.xlsx + <work_dir>/outputs/<pkg>_teardown.html (open in any browser).
# Archives stay in <work_dir>/data/apps/decomp/ (keep them out of git; they hold vendor code).
set -euo pipefail
ARG=${1:?usage: teardown.sh <package|list-file> [work_dir]}
W=${2:-./app-teardown}; S=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W/data/apps/decomp" "$W/outputs"
"$S/android_decompile.sh" "$ARG" "$W/data/apps/decomp"
if [ -f "$ARG" ]; then PKGS=$(grep -v '^\s*$' "$ARG"); NAME=$(basename "$ARG" .txt); else PKGS=$ARG; NAME=$ARG; fi
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
# shellcheck disable=SC2086
SCAN_TMP=$TMP nice -n 19 python3 -I "$S/android_scan.py" "$W/data/apps/decomp" $PKGS --out "$W/outputs/${NAME}_adstack_scan.xlsx"
python3 -I "$S/report.py" "$W/outputs/${NAME}_adstack_scan.xlsx" --out-dir "$W/outputs"
