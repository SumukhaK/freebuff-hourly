#!/usr/bin/env bash
# Single-line entry point for reactivecircus/android-emulator-runner.
# Usage: bash harness/run_bench.sh <api> <apk> <out.json>
set -o pipefail
API="$1"
APK="$2"
OUT="$3"
mkdir -p harness/out
LOG="harness/out/bench-${API}.log"
python3 harness/bench.py --api "$API" --apk "$APK" --out "$OUT" 2>&1 | tee "$LOG"
