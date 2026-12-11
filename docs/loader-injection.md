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
settled 2026-12-12).
Not `/dev_hdd0/tmp/`: RPCS3 empties it at every boot ("Empty
/dev_hdd0/tmp/", default on, `rpcs3/Emu/System.cpp`), which made the first
phase 0 run fail with `CELL_ENOENT`. The bootstrap is built per title for
this reason (`loader/bootstrap/CMakeLists.txt`). Disc releases keep their
EBOOT on `/dev_bdvd`. For them, the loader and mods are loaded from the
uncached copy of the game files on the HDD (decision of 2026-12-12), not
from the disc or the game data cache. The exact folder (RPCS3 and console)
is checked when the first disc title is added.
