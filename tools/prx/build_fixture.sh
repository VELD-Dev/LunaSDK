#!/usr/bin/env bash
# Rebuild tests/host/fixtures/hello.{elf,sprx,dis}, the files the host tests
# read, from the current sources (CMake target update-fixtures).
# Run inside the ps3dev container, with PS3DEV pointing at the toolchain.
set -euo pipefail
: "${PS3DEV:?set PS3DEV to the ps3toolchain install}"
cd "$(dirname "$0")/../.."
cmake --preset ppu
cmake --build --preset ppu -t update-fixtures
"$PS3DEV/ppu/bin/ppu-objdump" -d tests/host/fixtures/hello.elf > tests/host/fixtures/hello.dis
echo "wrote tests/host/fixtures/hello.{elf,sprx,dis}"
