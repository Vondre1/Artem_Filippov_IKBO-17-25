#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
for dataset in minimal files deep; do
    bash "scripts/host/test_vfs_${dataset}.sh"
done
bash scripts/host/test_vfs_in_memory.sh
