#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
for scenario in scripts/startup/error_*.txt; do
    code=0
    output="$(./run.sh --vfs vfs/deep --script "$scenario")" || code=$?
    if [[ "$code" -ne 1 ]] || ! grep -q '^Ошибка:' <<< "$output"; then
        printf 'Не получена ожидаемая ошибка: %s (код %s)\n' "$scenario" "$code"
        exit 1
    fi
    printf '%s\n' "$scenario"
    grep '^Ошибка:' <<< "$output"
done
