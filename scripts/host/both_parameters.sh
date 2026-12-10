#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
./run.sh --vfs vfs/minimal --script scripts/startup/stage2.txt <<< exit
