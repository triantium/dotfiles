#!/usr/bin/env bash
set -euo pipefail

if ! command -v systemd-analyze >/dev/null 2>&1; then
  echo "systemd-analyze not found, skipping systemd unit validation"
  exit 0
fi

if [ "$#" -eq 0 ]; then
  exit 0
fi

out=$(systemd-analyze verify --man=no -- "$@" 2>&1) || rc=$?
rc=${rc:-0}

# Filter to lines that mention one of the checked files (basename match) or
# generic fatal summary lines.
patterns=()
for f in "$@"; do
  patterns+=("-e" "$(basename "$f")")
done

relevant=$(printf '%s\n' "$out" | grep -F "${patterns[@]}" || true)

# Fatal syntax/parse issues we should not ignore.
fatal=$(printf '%s\n' "$relevant" | grep -E "(bad unit file setting|Failed to parse|Unknown key name|Invalid|Missing =|not a valid unit|Failed to load|Cannot add dependency job|Unit .* has a bad)" || true)

if [ -n "$fatal" ]; then
  printf '%s\n' "$relevant"
  exit 1
fi

# If systemd-analyze failed but only with environment-specific issues (missing
# executables/units on this machine), warn but don't block commits.
if [ "$rc" -ne 0 ] && [ -n "$relevant" ]; then
  echo "systemd-analyze reported environment-only warnings for checked units (not failing):"
  printf '%s\n' "$relevant"
fi

exit 0
