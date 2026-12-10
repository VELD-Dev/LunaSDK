#!/usr/bin/env bash
# Build the phase 0 artifacts with the CMake "ppu" preset (CMakePresets.json):
#   build/ppu/tests/ingame/LunaModLoader.sprx                    hello-world PRX
#   build/ppu/loader/bootstrap/bootstrap-NPUA80966.bin            bootstrap blob
#   build/ppu/loader/bootstrap/NPUA80966_patch.yml                RPCS3 patch
#
# Run inside the ps3dev container, with PS3DEV set (docs/toolchain.md):
#   distrobox enter ps3dev -- env PS3DEV=$HOME/Ghidra-PS3/tools/ps3dev tools/build-phase0.sh
set -euo pipefail
: "${PS3DEV:?set PS3DEV to the ps3toolchain install (docs/toolchain.md)}"
cd "$(dirname "$0")/.."
cmake --preset ppu
cmake --build --preset ppu
ctest --preset ppu
