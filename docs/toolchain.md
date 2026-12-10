# Toolchain

## Choice

**PSL1GHT** (ps3toolchain: GCC 13.2.0, binutils 2.22, newlib 1.20.0), open
source. The official SDK is never required nor committed; a modder may set it
up locally, but no build path depends on it.

The toolchain runs in the `ps3dev` distrobox (Ubuntu 22.04), prefix
`powerpc64-ps3-elf-` / `ppu-`. Build scripts read its location from
**`PS3DEV`** and fail if it is unset; nothing hard-codes a path. On the
maintainer's machine it is built in `~/Ghidra-PS3/tools/ps3dev`:

```sh
distrobox enter ps3dev -- env PS3DEV=$HOME/Ghidra-PS3/tools/ps3dev tools/build-phase0.sh
```

The toolchain is **not** a submodule: ps3toolchain only holds scripts that
download and build GCC/binutils/newlib (30–90 min), and phase 7 ships it
prebuilt. The version in use is pinned here instead:

| Component | Version |
| --- | --- |
| ps3toolchain | `e13aa539c07abe86cdbcd095dc1340492dbca213` (2026-09-13) |
| GCC (PPU) | 13.2.0 |
| binutils | 2.22 |
| newlib | 1.20.0 |

Python tools need PyYAML (`tools/requirements.txt`). The ps3dev container's
Python has none; CMake (`sdk/cmake/LunaPython.cmake`) then uses the host's
Python through `distrobox-host-exec`. Old GCC and
binutils releases do not build under current host compilers, which is why the
container exists. Phase 7 ships it ready-built for Windows, Linux and macOS.

## Phase 0 finding: PSL1GHT cannot emit an SPRX

Checked against the installed toolchain:

- `ppu_rules` only builds executables: `ppu-gcc` → `.elf` → `sprxlinker`
  → `make_self` / `make_self_npdrm` (usage: `input.elf output.self`).
- `sprxlinker` only rewrites the `.lib.stub` section, i.e. it fixes the
  *imports* of an executable that calls system SPRXs.
- `lv2-sprx.o` (pulled in by GCC's `STARTFILE_LV2_SPEC`) only holds an empty
  `.lib.ent` / `.lib.stub` pair and the executable's `.sys_proc_prx_param`.
- Nothing produces a PRX: no ELF type `0xFFA4`, no `sceModuleInfo`, no export
  table for `module_start` / `module_stop`, no PRX relocation segment.

So, per the plan, the open toolchain has to be completed rather than replaced.

## How LunaSDK produces a PRX with GCC (implemented)

1. Compile `-fPIC -ffreestanding -fno-asynchronous-unwind-tables`.
2. Link with **`ppu-ld` directly** (not `ppu-gcc`: its PS3 specs add their own
   script), `-q --no-relax -T sdk/prx/prx.ld`, including
   `sdk/prx/prx_module.S` (module info, export table, descriptor fixups).
3. `tools/prx/prxgen.py` converts the result into a PRX (see
   `docs/prx-format.md`), refusing anything it cannot relocate.
4. PSL1GHT's `fself` (`$PS3DEV/bin/fself`) wraps it as a fake-signed SELF
   (`.sprx`): RPCS3 rejects a plain PRX (`docs/prx-format.md`, "Loading
   requires a SELF"). `tools/prx/unself.py` then replays RPCS3's fake-SELF
   extraction and fails the build unless it gives back the exact PRX.

`sdk/cmake/LunaPrx.cmake` (`luna_add_prx`) runs the whole chain.

## Building with CMake

Two configurations, both in `CMakePresets.json`:

| Preset | Needs | Builds | Tests (`ctest --preset …`) |
| --- | --- | --- | --- |
| `host` | CMake 3.22+, Python 3.9+ with PyYAML | nothing to compile | host tool tests (`tests/host/`) |
| `ppu` | the above + `PS3DEV` | PRXs, bootstrap, RPCS3 patches | host tests + a check that `tests/host/fixtures/hello.elf` matches the sources |

```sh
cmake --preset host && ctest --preset host
# inside the ps3dev container:
cmake --preset ppu && cmake --build --preset ppu && ctest --preset ppu
```

`ppu` uses `sdk/cmake/ps3-ppu.toolchain.cmake`. A module is declared with:

```cmake
luna_add_prx(my_mod NAME MyMod SOURCES main.c)   # -> my_mod.sprx
```

Cache options: `LUNA_LOADER_PATH_PATTERN` (path the bootstrap loads,
`{TITLE_ID}` substituted; default `/dev_hdd0/game/{TITLE_ID}/USRDIR/LunaModLoader.sprx`),
`LUNA_BOOTSTRAP_SYMBOLS` (symbol files to generate a patch for),
`LUNA_PYTHON` (Python command). After a deliberate change to the hello module
or `prx.ld`, `cmake --build --preset ppu -t update-fixtures` refreshes the
host test fixture. The minimum CMake is 3.22 because that is what the ps3dev
container (Ubuntu 22.04) ships.

## Original analysis: work needed to produce an SPRX with GCC

1. Compile position-independent (`-fPIC`), link with a dedicated linker script
   that keeps relocations (`--emit-relocs` or `-r` + final layout).
2. A host post-linker (`tools/prx/`, Python, unit tested) that:
   - writes the module info (name, version, attributes, TOC, export/import
     table bounds);
   - builds the export table with `module_start` / `module_stop`;
   - converts the ELF relocations into the PRX relocation segment;
   - sets the ELF type and program headers the LV2 loader expects.
3. Wrap the PRX as a fake-signed SPRX (needed by RPCS3 as well, as it turned
   out).

Every structure layout used by the post-linker must be checked against a
reference implementation (RPCS3's PRX loader) before it is coded; none is
taken from memory.

## Open questions

- Does the console (HEN/CFW) accept `fself`'s output for a PRX as is? The
  program type it writes is "APP" (4); game SPRXs may use another type.
- Exact PRX layout the post-linker targets: `docs/prx-format.md`.
- How the loader gets into the game: `docs/loader-injection.md`.
