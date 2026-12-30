#!/usr/bin/env bash
set -euo pipefail

if ! command -v nu >/dev/null 2>&1; then
  echo "nu not found, skipping nushell validation"
  exit 0
fi

rc=0
for f in "$@"; do
  out=$(nu -c "nu-check $(printf '%q' "$f")" 2>&1) || true
  if [ "$out" != "true" ]; then
    echo "nu-check failed: $f"
    nu -c "nu-check --debug $(printf '%q' "$f")" 2>&1 || true
    rc=1
  fi
done

exit "$rc"
