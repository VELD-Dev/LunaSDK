#!/usr/bin/env bash
# Rebuild tests/host/fixtures/hello.elf (the ppu-ld output prxgen's tests read).
# Run inside the ps3dev container, with PS3DEV pointing at the toolchain.
set -euo pipefail
: "${PS3DEV:?set PS3DEV to the ps3toolchain install}"
export PATH="$PS3DEV/bin:$PS3DEV/ppu/bin:$PATH"
root="$(cd "$(dirname "$0")/../.." && pwd)"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
cflags=(-O2 -fPIC -ffreestanding -fno-asynchronous-unwind-tables -fno-exceptions
        -ffunction-sections -fdata-sections -mcpu=cell)
ppu-gcc "${cflags[@]}" -c "$root/tests/ingame/hello/hello.c" -o "$tmp/hello.o"
ppu-gcc -DLUNA_PRX_NAME='"LunaHello"' -c "$root/sdk/prx/prx_module.S" -o "$tmp/prx_module.o"
ppu-ld -q --no-relax -z max-page-size=0x100 -T "$root/sdk/prx/prx.ld" \
       -o "$root/tests/host/fixtures/hello.elf" "$tmp/hello.o" "$tmp/prx_module.o"
ppu-objdump -d "$root/tests/host/fixtures/hello.elf" > "$root/tests/host/fixtures/hello.dis"
echo "wrote tests/host/fixtures/hello.elf"
