# Phase 5 — hooks in RPCS3

Checks the phase 5 criterion in RPCS3: a prefix that skips the original, a
postfix that changes `r3`, and two mods chained on the same function. Uses
both kinds of hook (docs/hooks.md), plus the `luna` install tool.

Setup: game NPUA80966 01.20, the RPCS3 setup of phase 4 (the "LunaModLoader
bootstrap" patch ticked in **Manage → Game Patches**). PPU decoder: LLVM
(the default).

The test mods (`tests/ingame/hooks/`):

- **hook-a** (loads first, hook priority 0):
  - a prefix on `Class_SizeOf`: for the probe class `0x7FFF0001` it skips
    the original and returns `0x1000`;
  - a prefix on Ratchet's Update (class `0xF7`, vtable slot 6): from the
    300th to the 479th frame it skips the original, so Ratchet freezes for
    about three seconds; at the 900th it removes itself.
- **hook-b** (loads after hook-a, hook priority 10):
  - a postfix on `Class_SizeOf`: for the probe class it adds `0x234`;
  - a postfix on Ratchet's Update: at the 60th frame it calls
    `Class_SizeOf` itself, with the probe class (expected `0x1234`, which
    is hook-a's `0x1000` plus its own `0x234`) and with class `0x869`
    (expected `0x1AC0`, the class table's value,
    docs/procedures/acit-class-table.md);
  - a hook on `Class_IsA`, which it does not declare: the loader refuses it.

The probe class is past the class table and only these mods pass it, so
changing its result does not affect the game.

## 1. Build

```sh
cmake --build build/ppu-local -j8 && ctest --test-dir build/ppu-local
```

Expected: every test passes. `build/ppu-local/USRDIR/mods/hook-a/mod.json`
and `hook-b/mod.json` end with `"hooks": ["Class_SizeOf"]`.

## 2. Install

```sh
cfg=~/.var/app/net.rpcs3.RPCS3/config/rpcs3
usr=$cfg/dev_hdd0/game/NPUA80966/USRDIR
cp build/ppu-local/USRDIR/LunaModLoader.sprx $usr/
tools/luna/luna.py -t NPUA80966 install build/ppu-local/USRDIR/mods/hook-a
tools/luna/luna.py -t NPUA80966 install build/ppu-local/USRDIR/mods/hook-b
```

Expected: each install prints `installed ...`. The first one prints
`wrote .../patches/NPUA80966_patch.yml (1 hook stubs)` and
`Class_SizeOf: hook-a`. The second prints `... is up to date (1 hook
stubs)` and `Class_SizeOf: hook-a, hook-b`. The phase 4 test mods may stay
in `mods/`: their lines appear between the ones below.

In **Manage → Game Patches**, "LunaModLoader bootstrap" is still ticked,
and its notes say "Hook stubs: 1."

## 3. Run

Boot the game and load a save, so that you control Ratchet in a level.
Play unpaused for about 30 seconds (Update is not called while paused, in
cutscenes or loads, so the frame counts stop there). Around the `skipping`
line, try a hyperstrike-type move.
Then quit and read `~/.var/app/net.rpcs3.RPCS3/cache/rpcs3/TTY.log`.

The first boot after the patch changes may spend longer compiling PPU
modules.

## Expected results

`TTY.log` contains these lines, in this order. Other lines (other mods,
the game) may appear between them. `<r3>` is the address of Ratchet's
update object.

```
[Luna] hook stubs in the Luna patch: 1
[Luna] loading hook-a 1.0.0 (hook-a/hook-a.sprx)
[Luna] hook-a hooks Class_SizeOf (priority 0)
[Luna] hook-a hooks vtable slot 6 of class 0xF7 (priority 0)
[Luna] loaded hook-a
[Luna] loading hook-b 1.0.0 (hook-b/hook-b.sprx)
[Luna] hook-b hooks Class_SizeOf (priority 10)
[Luna] hook-b hooks vtable slot 6 of class 0xF7 (priority 10)
[Luna] hook-b cannot hook Class_IsA: the function has no hook stub in the Luna RPCS3 patch: run `luna sync`
[Luna] [hook-b] Class_IsA without a stub: result (expected 0xFFFFFFFD, LUNA_E_NO_STUB) 0xFFFFFFFD
[Luna] loaded hook-b
...
[Luna] [hook-a] Ratchet Update prefix: first call, r3 = 0x<r3>
[Luna] [hook-a] Class_SizeOf prefix: probe class, skipping the original, result 0x1000
[Luna] [hook-b] Class_SizeOf postfix: probe class, result before +0x234: 0x00001000
[Luna] [hook-b] Class_SizeOf(probe) returned (expected 0x00001234): 0x00001234
[Luna] [hook-b] Class_SizeOf(0x869) returned (expected 0x00001AC0): 0x00001AC0
[Luna] [hook-a] Ratchet Update prefix: skipping the original (Ratchet freezes)
[Luna] [hook-a] Ratchet Update prefix: original runs again
[Luna] hook-a removed a hook
[Luna] [hook-a] Ratchet Update prefix: removed itself, result 0x00000000
[Luna] [hook-b] Ratchet Update postfix: still called at the 1200th frame
```

(`hook-a removed a hook` is written by the loader inside `unhook`, so it
comes before hook-a's own line.)

| # | Check | Proves |
|---|---|---|
| 1 | `hook stubs in the Luna patch: 1` | the patch's directory reaches the loader through the bootstrap |
| 2 | the `hooks ...` lines, and the `Class_IsA` refusal with `0xFFFFFFFD` | hook installation; a code hook without a stub is refused alone, with the `luna sync` hint |
| 3 | `first call`, then `still called at the 1200th frame` | table hook: the vtable entry reaches the loader every frame |
| 4 | `skipping the original (Ratchet freezes)`, then `original runs again` 180 calls later; in between, part of Ratchet's behaviour stops (seen 2026-12-12: hyperstrike-type moves pause; walking still works, so slot 6 is not his whole movement update) | **a prefix that skips the original** (table hook) |
| 5 | `result before +0x234: 0x00001000`, then `returned ... 0x00001234` | **a postfix that changes `r3`**, and the caller receives it; the code hook stub works under LLVM |
| 6 | hook-a's prefix line before hook-b's postfix line, on the same call | **two mods chained on the same function**, in priority order; hook-a's prefix also skipped the original (code hook) |
| 7 | `Class_SizeOf(0x869) ... 0x00001AC0` | an unchanged call runs the original through the stub (relocated first instruction, `r2`) and returns its result |
| 8 | `removed itself, result 0x00000000`, then `still called at the 1200th frame` | removing a hook keeps the rest of the chain (hook-b's postfix on the same slot) |
| 9 | the game keeps running normally to the end of the session | the entries save and restore what the game expects (LR, `r2`, the stack) |

**Phase 5 criterion met** when 1 to 9 hold. The relocator tests
(`tests/host/test_rpcs3patch.py`) run in step 1.

## If something fails

- No `hook stubs` line, but `no hook directory from the bootstrap`: the
  patch in use is an older one. Check that `luna sync` wrote
  `$cfg/patches/NPUA80966_patch.yml`, and that the entry is ticked.
- The game crashes at the first `Class_SizeOf` call: report the
  `RPCS3.log` lines that start with `PAT` (the `alloc` of `0x0FFF0000` and
  the `calloc`s), and the crash address and registers.
- Frame lines never appear: Ratchet's update object did not go through
  vtable slot 6. Report `RPCS3.log` errors, and check with
  `tools/ps3mem/ps3mem.py read 0xC30830 4` that the entry holds an address
  in the loader (above `0x01200000`) and not `0x00CC5790`.
- `Unregistered PPU Function` in `RPCS3.log` (with PPU debug on) is not an
  error: RPCS3 runs that code through its interpreter.

To uninstall: `tools/luna/luna.py -t NPUA80966 remove hook-a`, then `remove
hook-b`. The last removal writes the patch with 0 hook stubs.

## Results

| Date | RPCS3 | Result | Notes |
|---|---|---|---|
| 2026-12-12 | Flatpak, LLVM | Pass | All lines as expected. A pause at Update call 199 held the counters there (checked live with ps3mem), resumed fine. Skipping slot 6 for 180 calls paused Ratchet only during hyperstrikes and similar moves, not walking: the skip works, but `0x1705C4` is not his whole movement update. After hook-a removed itself, hook-b's postfix kept running (counter past 5600), vtable entry still the loader's. |
