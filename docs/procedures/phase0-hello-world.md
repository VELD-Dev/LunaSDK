# Phase 0 procedure: hello-world PRX in RPCS3

Goal (phase 0 criterion, RPCS3 half): a PRX built with the open toolchain is
loaded by the pilot game at boot and writes one line to the TTY.

Pilot: A Crack in Time, `NPUA80966` 01.20 (`docs/pilot.md`).

## 1. Build

```sh
distrobox enter ps3dev -- env PS3DEV=$HOME/Ghidra-PS3/tools/ps3dev tools/build-phase0.sh
```

Expected: `build/phase0/LunaModLoader.sprx` (about 1 KB),
`build/phase0/bootstrap.bin` (504 bytes), `build/phase0/luna_bootstrap.yml`.

## 2. Install (Flatpak RPCS3)

```sh
cfg=~/.var/app/net.rpcs3.RPCS3/config/rpcs3
mkdir -p $cfg/dev_hdd0/tmp/LunaModLoader
cp build/phase0/LunaModLoader.sprx $cfg/dev_hdd0/tmp/LunaModLoader/
```

Patch: in RPCS3, **Manage → Game Patches → Import** `build/phase0/luna_bootstrap.yml`,
then tick **LunaModLoader bootstrap** for A Crack in Time.

If you prefer to edit `patches/imported_patch.yml` by hand: it already holds
the key `PPU-139ccf98a8417bd91a222f3d61d6de0860b8c436` (the ReLunacy Lua TTY
patch). Add the `"LunaModLoader bootstrap":` block **under that existing key**;
a second copy of the key is a YAML duplicate and one of the two is lost.

Settings: no change needed. If the result differs from below, run it once
more with the PPU decoder set to **Interpreter (static)** and report both.

## 3. Run

Boot A Crack in Time. Then read the logs:
`~/.var/app/net.rpcs3.RPCS3/cache/rpcs3/TTY.log` and `RPCS3.log`.

## Expected results

| # | Where | Expected | Proves |
| --- | --- | --- | --- |
| 1 | `RPCS3.log` | `Allocated 0x10000 for code at 0x… (entry=0x10280)` | the `calloc` patch applied on the entry |
| 2 | `RPCS3.log` | `_sys_prx_load_module(path="/dev_hdd0/tmp/LunaModLoader/LunaModLoader.sprx"…` | the bootstrap ran and issued syscall 480 |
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
| Line 3 missing or `Unknown/Illegal type` relocation errors | prxgen layout or relocation bug | `RPCS3.log` from `Library` to the first error |
| Crash right after module_start | wrong TOC or descriptor | the PPU register dump (r2, LR, PC) |
| Game crashes later, at boot | a register not restored by the bootstrap | the crash dump |

## Symbol verification (same session, optional)

`process_entry` in `symbols/acit/NPUA80966-01.20.yaml` is `named`. To promote
it to `verified`: with the patch **disabled**, set a breakpoint on `0x10280` in
the RPCS3 debugger and boot. Expected: the breakpoint hits once, before
anything else of the game, with `PC = 0x10280` and the instruction
`li r2, 0`. Report it and the status becomes `verified`.

## Not covered here

The console half of the phase 0 criterion (HEN/CFW) needs the PRX wrapped as
a fake-signed SELF and the static EBOOT patch tool (`docs/loader-injection.md`).
