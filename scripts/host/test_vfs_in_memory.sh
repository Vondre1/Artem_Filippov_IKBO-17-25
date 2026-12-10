#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
PYTHONUNBUFFERED=1 python3 - <<'PY'
import shutil
import subprocess
import tempfile
from pathlib import Path

for dataset in ("minimal", "files", "deep"):
    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary) / dataset
        shutil.copytree(Path("vfs") / dataset, source)
        with subprocess.Popen(
            ["./run.sh", "--vfs", str(source)], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, text=True,
        ) as process:
            process.stdin.write("vfs-info\n")
            process.stdin.flush()
            initial = [process.stdout.readline() for _ in range(4)]
            shutil.rmtree(source)
            remaining, _ = process.communicate("vfs-info\nexit\n", timeout=5)

        assert process.returncode == 0
        assert f"VFS: {dataset}\n" in initial[2]
        assert initial[3].startswith("SHA-256: ")
        assert f"VFS: {dataset}\n" in remaining
        assert initial[3] in remaining
        print(f"{dataset}: {initial[3].strip()} после удаления копии")
PY
