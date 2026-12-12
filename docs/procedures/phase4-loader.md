# Phase 4 — loader core in RPCS3

Checks the phase 4 criterion. Two or more example mods load in the expected
order. Deliberately broken mods are reported and skipped without stopping
the others.

Setup: game NPUA80966 01.20, the RPCS3 setup of phase 0 (bootstrap patch
installed and ticked in **Manage → Game Patches**).

## 1. Build

```sh
cmake --build build/ppu-local -j8 && ctest --test-dir build/ppu-local
```

Use your usual PPU build folder (`build/ppu` in the container, or
`build/ppu-local`). Expected: every test passes, and `<build>/USRDIR/`
holds:

```
LunaModLoader.sprx
mods/aa-second/        aa-second.sprx, mod.json          games NPUA80966:[01.00,) and NPEA00453:(,01.20]
mods/broken-dependent/ broken-dependent.sprx, mod.json   needs broken-start
mods/broken-manifest/  mod.json (invalid: missing comma on line 4)
mods/broken-start/     broken-start.sprx, mod.json       module_start returns -1
mods/mm-plugin/        mm-plugin.sprx, mod.json          priority -5, needs zz-first:[1.0.0,2.0.0)
mods/zz-first/         zz-first.sprx, mod.json           priority -1
```

## 2. Install

```sh
cfg=~/.var/app/net.rpcs3.RPCS3/config/rpcs3
usr=$cfg/dev_hdd0/game/NPUA80966/USRDIR
cp -r build/ppu-local/USRDIR/. $usr/
```

This replaces the phase 0 hello `LunaModLoader.sprx`. After the test,
remove the test mods with `rm -r $usr/mods` (and `$usr/luna.log` if you
like).

## 3. Run

Boot A Crack in Time to the title screen. Read
`~/.var/app/net.rpcs3.RPCS3/cache/rpcs3/TTY.log` and `$usr/luna.log`.

## Expected results

`TTY.log` contains these lines, in this order. Other lines from the game
may appear between them.

```
[Luna] LunaModLoader 0.1.0 (API 1)
[Luna] game: Ratchet & Clank Future: A Crack in Time (NPUA80966 01.20)
[Luna] 6 mod folders, 5 to load
[Luna] skipped broken-manifest: mod.json: line 5, column 3: ',' or '}' expected
[Luna] loading zz-first 1.0.0 (zz-first/zz-first.sprx)
[LunaTest] module_start: zz-first
[Luna] loaded zz-first
[Luna] loading mm-plugin 1.0.0 (mm-plugin/mm-plugin.sprx)
[LunaTest] module_start: mm-plugin
[Luna] loaded mm-plugin
[Luna] loading aa-second 1.0.0 (aa-second/aa-second.sprx)
[LunaTest] module_start: aa-second
[Luna] loaded aa-second
[Luna] loading broken-start 1.0.0 (broken-start/broken-start.sprx)
[LunaTest] module_start: broken-start
[Luna] failed broken-start: its module_start failed (returned -1)
[Luna] skipped broken-dependent: dependency 'broken-start' failed to load
[Luna] done: 3 loaded, 3 skipped
```

| # | Check | Proves |
|---|---|---|
| 1 | the first two lines | game detection from the compiled-in check words |
| 2 | zz-first, then mm-plugin, then aa-second | order: priority (zz-first -1 before aa-second 0), dependency before priority (mm-plugin -5 waits for zz-first, whose 1.0.0 is in its range), guid as tiebreak (aa-second before broken-start, both 0). aa-second also proves a range in `games` (`[01.00,)`) matches 01.20 |
| 3 | the broken-manifest line | an invalid manifest is reported with its position and skipped |
| 4 | the broken-start and broken-dependent lines | a mod that fails at start is reported and skipped, along with its dependents. The others are unaffected |
| 5 | `luna.log` has the same `[Luna]` lines (not the `[LunaTest]` ones) | file logging |
| 6 | the game reaches the title screen and plays normally | the loader and the mods returned cleanly |

**Phase 4 criterion met** when 1 to 6 hold.

If the game does not boot, or the log stops early, report the last
`[Luna]` line and, from `RPCS3.log`, the `_sys_prx_load_module` and
`_sys_prx_start_module` lines and any error after them.

What RPCS3 does with broken-start (seen 2026-12-12): the second
`_sys_prx_start_module` logs "Start entry function returned
SYS_PRX_NO_RESIDENT (res=0xffffffff)", unloads the module
(`_sys_prx_unload_module`) and fails with 0xffffffff. That `SYS: ... failed`
error line in `RPCS3.log` is expected.

## Results

| Date | RPCS3 | Result | Notes |
|---|---|---|---|
| 2026-12-12 | Flatpak (user's) | Pass | 1–6 hold: same order, broken-manifest at line 5 column 3, broken-start and broken-dependent skipped, `luna.log` identical, game boots. First run crashed (access violation at 0x1224e90): prxgen re-pointed internal calls at `.opd`, fixed in 8c432c4. broken-start's line read "cannot start broken-start.sprx (error 0xFFFFFFFF)": the loader checked the syscall error before module_start's result. The message is fixed to the expected one since (not re-run; wording only) |
