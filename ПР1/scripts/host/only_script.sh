#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
./run.sh --script scripts/startup/stage2.txt <<< exit
