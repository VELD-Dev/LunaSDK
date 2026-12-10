#!/usr/bin/env bash
# Build the phase 0 artifacts into build/phase0/:
#   LunaModLoader.sprx    the "hello world" PRX (plain PRX ELF, RPCS3 only for now)
#   bootstrap.bin         the bootstrap blob
#   luna_bootstrap.yml    the RPCS3 patch that runs it in the pilot game
#
# Run inside the ps3dev container, with PS3DEV set to the ps3toolchain install
# (see docs/toolchain.md), e.g.:
#   distrobox enter ps3dev -- env PS3DEV=$HOME/Ghidra-PS3/tools/ps3dev tools/build-phase0.sh
set -euo pipefail
: "${PS3DEV:?set PS3DEV to the ps3toolchain install (docs/toolchain.md)}"
export PATH="$PS3DEV/bin:$PS3DEV/ppu/bin:$PATH"
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/build/phase0"
mkdir -p "$out"
# Python with PyYAML (tools/requirements.txt). Inside distrobox, fall back to
# the host's interpreter when the container's has no PyYAML.
if [[ -n "${PYTHON:-}" ]]; then
    python=("$PYTHON")
elif python3 -c 'import yaml' 2>/dev/null; then
    python=(python3)
elif command -v distrobox-host-exec >/dev/null && distrobox-host-exec python3 -c 'import yaml' 2>/dev/null; then
    python=(distrobox-host-exec python3)
else
    echo "need a Python 3 with PyYAML: pip install -r tools/requirements.txt, or set PYTHON" >&2
    exit 1
fi
loader_path='"/dev_hdd0/tmp/LunaModLoader/LunaModLoader.sprx"'
symbols="$root/symbols/acit/NPUA80966-01.20.yaml"

cflags=(-O2 -fPIC -ffreestanding -fno-asynchronous-unwind-tables -fno-exceptions
        -ffunction-sections -fdata-sections -mcpu=cell)

# Hello PRX
ppu-gcc "${cflags[@]}" -c "$root/tests/ingame/hello/hello.c" -o "$out/hello.o"
ppu-gcc -DLUNA_PRX_NAME='"LunaHello"' -c "$root/sdk/prx/prx_module.S" -o "$out/prx_module.o"
ppu-ld -q --no-relax -z max-page-size=0x100 -T "$root/sdk/prx/prx.ld" \
       -o "$out/hello.elf" "$out/hello.o" "$out/prx_module.o"
"${python[@]}" "$root/tools/prx/prxgen.py" "$out/hello.elf" "$out/LunaModLoader.sprx"

# Bootstrap
ppu-gcc -c -DLUNA_LOADER_PATH="$loader_path" "$root/loader/bootstrap/bootstrap.S" \
        -o "$out/bootstrap.o"
if ppu-readelf -r "$out/bootstrap.o" | grep -q 'Relocation section'; then
    echo "bootstrap.o has relocations: it must be position-independent" >&2
    exit 1
fi
ppu-objcopy -O binary -j .text "$out/bootstrap.o" "$out/bootstrap.bin"
"${python[@]}" "$root/tools/rpcs3patch/rpcs3patch.py" bootstrap --bin "$out/bootstrap.bin" \
          --symbols "$symbols" --out "$out/luna_bootstrap.yml"

echo "built:"
ls -l "$out/LunaModLoader.sprx" "$out/bootstrap.bin" "$out/luna_bootstrap.yml"
