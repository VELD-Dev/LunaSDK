# Phase 0 procedure: hello-world PRX in RPCS3

Goal (phase 0 criterion, RPCS3 half): a PRX built with the open toolchain is
loaded by the pilot game at boot and writes one line to the TTY.

Pilot: A Crack in Time, `NPUA80966` 01.20 (`docs/pilot.md`).

## 1. Build

```sh
distrobox enter ps3dev -- env PS3DEV=$HOME/Ghidra-PS3/tools/ps3dev tools/build-phase0.sh
```

Expected: `build/ppu/tests/ingame/LunaModLoader.sprx` (about 1 KB),
`build/ppu/loader/bootstrap/bootstrap-NPUA80966.bin` (about 500 bytes),
`build/ppu/loader/bootstrap/NPUA80966_patch.yml`, and
`ctest` reporting 3/3 tests passed.

## 2. Install (Flatpak RPCS3)

```sh
cfg=~/.var/app/net.rpcs3.RPCS3/config/rpcs3
cp build/ppu/tests/ingame/LunaModLoader.sprx $cfg/dev_hdd0/game/NPUA80966/USRDIR/
```

The loader sits next to the game's `EBOOT.BIN`. Not in `/dev_hdd0/tmp/`:
RPCS3 empties it at every boot (setting "Empty /dev_hdd0/tmp/", on by
default, `rpcs3/Emu/System.cpp`), and so may the console.

Patch: copy it under the name RPCS3 loads for this title at boot, then
enable it:

```sh
cp build/ppu/loader/bootstrap/NPUA80966_patch.yml $cfg/patches/
```

In RPCS3, **Manage → Game Patches**, tick **LunaModLoader bootstrap** under
A Crack in Time (01.20). Patches are off until ticked (`patch_config.yml`).

RPCS3 only reads `patches/patch.yml`, `patches/imported_patch.yml` and
`patches/<TITLE_ID>_patch.yml` at boot (`patch_engine::append_global_patches`
/ `append_title_patches`, `Utilities/bin_patch.cpp`); a file with another name
is silently ignored. Dragging the file onto the Patch Manager window instead
imports it into `imported_patch.yml` (only names ending in `patch.yml` are
accepted); use one route, not both.

Settings: no change needed. If the result differs from below, run it once
more with the PPU decoder set to **Interpreter (static)** and report both.

## 3. Run

Boot A Crack in Time. Then read the logs:
`~/.var/app/net.rpcs3.RPCS3/cache/rpcs3/TTY.log` and `RPCS3.log`.
Read the files, not RPCS3's log window: lines 2 to 4 are logged at Warning
and Notice level, which the window usually filters out. Between the two
`_sys_prx_start_module` lines, RPCS3 prints the thread context at Notice
level when `sys_tty_write` is called; that dump is not a crash.

## Expected results

| # | Where | Expected | Proves |
| --- | --- | --- | --- |
| 1 | `RPCS3.log` | `Allocated 0x10000 for code at 0x… (entry=0x10280)` | the `calloc` patch applied on the entry |
| 2 | `RPCS3.log` | `_sys_prx_load_module(path="/dev_hdd0/game/NPUA80966/USRDIR/LunaModLoader.sprx"…` | the bootstrap ran and issued syscall 480 |
| 3 | `RPCS3.log` | `Library LunaHello (rtoc=0x…)` and `** Special: [module_start]`, `[module_stop]` | prxgen's module info and export table are read correctly |
| 4 | `RPCS3.log` | two `_sys_prx_start_module(id=0x…, flags=0x0, …)` lines | the two-step start handshake |
| 5 | `TTY.log` | `[LunaSDK] hello from a GCC-built PRX` | module_start ran with the right TOC |
| 6 | game | boots and plays normally | registers and stack were restored |

**Phase 0 RPCS3 criterion met** when 5 and 6 hold.

## If it fails

| Symptom | Likely cause | Report |
| --- | --- | --- |
| No line 1 | patch not enabled, or the hash differs | the `PPU-…` hash RPCS3 prints for the game |
| Line 2 present, then an error on load | RPCS3 rejected the PRX file | the `sys_prx` / `ppu_loader` lines after it |
| `[LunaSDK] bootstrap: could not load or start …` in `TTY.log` | load or start syscall returned an error | the error code in `RPCS3.log` |
| `_sys_prx_load_module` fails with `CELL_ENOENT` | the `.sprx` is not at the path in line 2 | the path from line 2 and the folder listing |
| `CELL_PRX_ERROR_UNSUPPORTED_PRX_TYPE, Failed to decrypt file` | the file is not a SELF (e.g. the `.prx` was copied instead of the `.sprx`) | the first 4 bytes of the file (must be `SCE\0`) |
| Line 3 missing or `Unknown/Illegal type` relocation errors | prxgen layout or relocation bug | `RPCS3.log` from `Library` to the first error |
| Crash right after module_start | wrong TOC or descriptor | the PPU register dump (r2, LR, PC) |
| Game crashes later, at boot | a register not restored by the bootstrap | the crash dump |

## Symbol verification (optional)

`process_entry` in `symbols/acit/NPUA80966-01.20.yaml` was `named`; this check
promoted it to `verified` on 2026-12-11 (see Results). RPCS3 behaviours below are from its source
(master, 2026-12-11): `ppu_breakpoint` (`rpcs3/Emu/Cell/PPUThread.cpp`)
refuses breakpoints under the LLVM recompiler and on unmapped addresses;
with "Automatically start games after boot" off, `Emulator::Load`
(`rpcs3/Emu/System.cpp`) loads the game and stays ready without running it.

1. Game Patches: untick **LunaModLoader bootstrap** (otherwise `0x10280`
   holds the branch to the cave).
2. Game's custom configuration, CPU tab: **PPU Decoder → Interpreter
   (static)**. Then turn autostart off. The checkbox is on the settings'
   Debug tab, which RPCS3 hides unless `showDebugTab=true` is set under
   `[Meta]` in `GuiConfigs/CurrentSettings.ini` (`settings_dialog.cpp`). The
   simplest route is to close RPCS3 and set, in the game's custom config
   `custom_configs/config_NPUA80966.yml` (it overrides `config.yml`):

   ```yaml
   Miscellaneous:
     Automatically start games after boot: false
   ```
3. **View → Show Debugger**. Boot the game: it loads and stays stopped.
4. In the debugger, select the PPU main thread, press **Ctrl+G**, enter
   `10280`, then **double-click** the line at `0x10280` to set the
   breakpoint (it is highlighted).
5. Start emulation (**Emulation → Start**, or the debugger's Run button).

Expected: the debugger pauses on `0x10280`, PC = `0x10280`, instruction
`li r2, 0`. System libraries (liblv2 and the modules it loads) run before
it; no game code does. Report what you see and the status becomes
`verified`. Afterwards, restore the PPU decoder, autostart and the patch.

## Not covered here

The console half of the phase 0 criterion (HEN/CFW) needs the static EBOOT
patch tool (`docs/loader-injection.md`); the module is already a fake-signed
SELF, as RPCS3 requires too.

## Results

| Date | RPCS3 | Outcome |
| --- | --- | --- |
| 2026-12-10 | Flatpak | Patch applied, bootstrap ran; load failed `CELL_ENOENT`: `/dev_hdd0/tmp` is emptied at boot. Loader moved to `USRDIR`. |
| 2026-12-11 | Flatpak | Load failed `Failed to decrypt file`: RPCS3 needs a SELF. Modules now wrapped with `fself`. |
| 2026-12-11 | Flatpak | **All items observed.** 3: `Library LunaHello (rtoc=0x1228068)`, `[module_start]` at `0x1220028`, `[module_stop]` at `0x1220030`. 4: both start calls. 5: `[LunaSDK] hello from a GCC-built PRX`. 6: the game boots and plays normally. **RPCS3 half of the phase 0 criterion met.** |
| 2026-12-11 | Flatpak | Symbol check: breakpoint on `0x10280` hit with CIA = CTR = `0x10280`, `li r2,0`, r8 = `0xCA6B58` → `{0x10280, 0xD34770}`, r2 = `0xD34770`, LR `0x116015C` in liblv2. `process_entry` → `verified`. |
