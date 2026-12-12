# How LunaModLoader gets into the game

**Decision (2026-12-10): bootstrap patch.** One mechanism for both targets.

1. A small bootstrap (hand-written PPC, a few dozen instructions) is placed
   in a free, zero-filled area of the game's code segment.
2. The game's entry is redirected to it. It:
   - loads `/dev_hdd0/game/<TITLE_ID>/USRDIR/LunaModLoader.sprx` with LV2 syscall **480**
     (`sys_prx_load_module`), then starts it with syscall **481**
     (`sys_prx_start_module`). Numbers from PSL1GHT `lv2/syscalls.h`;
     syscalls are used because the pilot does not import
     `sys_prx_start_module` (see `docs/pilot.md`);
   - logs and carries on if loading fails: the game must always boot;
   - jumps to the original entry.
3. Delivery:
   - **RPCS3**: a `patch.yml` entry keyed by the EBOOT's PPU hash, so no
     game file is redistributed. It uses RPCS3's `calloc` patch type
     (`Utilities/bin_patch.cpp`, `patch_type::code_alloc`) on the entry's
     first instruction (`0x10280`): RPCS3 allocates an executable cave,
     branches to it from `0x10280`, fills it with the following `be32`
     entries in order, and ends it with a branch back to `0x10284`. The
     bootstrap is therefore position-independent, starts with a branch over
     its data, and ends with the displaced instruction (`li r2, 0`),
     appended by `tools/rpcs3patch/rpcs3patch.py` from `symbols/`. This
     avoids the static cave in RPCS3, where it would lie past `LOAD[0]`'s
     `memsz` and outside the range RPCS3 registers as executable;
   - **HEN/CFW**: the same bytes applied to the user's own decrypted EBOOT by
     a host tool (`tools/`), with a byte-identical revert, then re-signed as
     a fake-signed SELF.

All addresses come from `symbols/acit/`, never from the bootstrap source.

## Pilot facts (A Crack in Time, `docs/pilot.md`)

- Free area: VA `0xC19560`–`0xC20000` (`0x6AA0` bytes), right after the end
  of `LOAD[0]` and before `LOAD[1]`. Checked zero-filled in the file. Using it
  on console requires raising `LOAD[0]`'s `p_filesz`/`p_memsz`.
- Entry descriptor: `0xCA6B58` (RW data).

The RPCS3 patch is keyed by `PPU-139ccf98a8417bd91a222f3d61d6de0860b8c436`,
computed by `rpcs3patch.py ppu-hash` the way `ppu_load_exec` does; it matches
the key of the existing ReLunacy patch for this build.

## To verify manually

See `docs/procedures/phase0-hello-world.md`. Still open after it: the console
delivery.

## Module location

**Decision (2026-12-11):** `LunaModLoader.sprx` sits next to the game's
`EBOOT.BIN`, in `/dev_hdd0/game/<TITLE_ID>/USRDIR/`; mods go in
`USRDIR/mods/`, one folder per mod: the loader loads
`USRDIR/mods/*/*.sprx` (the folder may hold the mod's other files; layout
settled 2026-12-12). Each folder holds a `mod.json` that names the module
(docs/mod-manifest.md, phase 4).
Not `/dev_hdd0/tmp/`: RPCS3 empties it at every boot ("Empty
/dev_hdd0/tmp/", default on, `rpcs3/Emu/System.cpp`), which made the first
phase 0 run fail with `CELL_ENOENT`. The bootstrap is built per title for
this reason (`loader/bootstrap/CMakeLists.txt`). Disc releases keep their
EBOOT on `/dev_bdvd`. For them, the loader and mods are loaded from the
game data cache on the HDD (decision of 2026-12-12); the exact folder
(RPCS3 and console) is checked when the first disc title is added.

## What the loader does (phase 4)

`LunaModLoader.sprx` is built from `loader/core/` (`loader.cpp` holds
`module_start`). In order:

1. **Detection.** It reads the check words of every supported version
   (first instructions of known functions, taken from `symbols/` at build
   time by `tools/symbols/gamestable.py`) and picks the version where all
   of them match. Without a match it writes "unknown game or version ... no
   mods loaded" to the TTY and stops. It reads those addresses directly,
   without probing them first: lv2 has a page-attribute syscall (351), but
   PSL1GHT does not document its arguments, so it is not used. This is safe
   while the bootstrap only runs inside an EBOOT the RPCS3 patch matched by
   hash. On console the delivery may change that (still open).
2. **Log.** It opens `USRDIR/luna.log` (overwritten at each boot); every
   line also goes to the TTY, prefixed `[Luna]`.
3. **Mods.** It lists the folders of `USRDIR/mods/`, reads each
   `mod.json`, decides the order (docs/mod-manifest.md), then loads and
   starts each module with syscalls 480 and 481, using the bootstrap's
   handshake. A mod that fails is logged and skipped, together with the mods
   that depend on it. The others still load.
4. It stays resident (`module_start` returns 0): the hooks (phase 5) and the
   mod API (phase 6) will live in it.

The symbol table is compiled into the loader (decision of 2026-12-12), and
not read from a file at startup.
