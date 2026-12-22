#!/usr/bin/env bash
# Every Python test of the repo, each file in its own process, as many at once as there are cores. The files are
# found, not listed: a list forgot two of them. werkstatt/scaffold/ holds copies (scripts/copies.sh compares them).
#   scripts/pytests.sh [file …]
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -gt 0 ] || mapfile -t files < <(git ls-files 'scripts/test_*.py' 'werkstatt/tests/test_*.py' 'templates/*/tests/test_*.py' 'skills/test_*.py' 'skills/*/test_run.py')
[ $# -eq 0 ] || files=("$@")
one() {
  local out=0 t=$SECONDS log; log=$(mktemp)
  python3 -m unittest "$1" >"$log" 2>&1 || out=$?
  if [ "$out" = 0 ]; then echo "ok $((SECONDS - t))s $1: $(grep -E '^Ran ' "$log")"; else echo "FAIL $1"; cat "$log"; fi
  rm -f "$log"; return "$out"
}
export -f one
printf '%s\0' "${files[@]}" | xargs -0 -n1 -P "$(nproc)" bash -c 'one "$1"' _
