#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")/.."
for crate in unicode-ident quote syn; do
    printf '\n=== %s ===\n' "$crate"
    docker run --rm --workdir /work \
        --mount "type=bind,src=$PWD/demo/cargo/$crate,dst=/demo,readonly" \
        rust:1.85-slim sh -ec '
            cp -R /demo/Cargo.toml /demo/src /work/
            set -x
            cargo --version
            cargo generate-lockfile
            cargo tree --locked -e normal,build
            cargo build --locked -j 1 -v > build.log 2>&1 || {
                cat build.log
                exit 1
            }
            sed -n "/Compiling/p; /Running .*\/build-script-build/p" build.log
        '
done
