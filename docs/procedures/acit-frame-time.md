# ACIT: frame clocks (`Game_Clocks`, `Game::DeltaTime`)

What this checks: the `named` global `Game_Clocks` (`0xF70E00`, type
`GameClocks` in `decls/acit/types.yaml`) that `Game::DeltaTime()` and
`Game::UnscaledDeltaTime()` read. Same setup as `acit-phase6.md`:
NPUA80966 01.20, PPU decoder **Interpreter**, memory viewer for "read X"
(32-bit big-endian words; decode floats with any hex-to-float tool). Write
down every value you read.

The addresses used below:

| Address | Field | Meaning |
| --- | --- | --- |
| `0xF70E00` | `mode` | 2 = paused, 4 = slowed (statically) |
| `0xF70E44` | `frame.dt` | unscaled step: `UnscaledDeltaTime()` |
| `0xF70EA0` | `game.scale` | time scale (Lua `set_time_scale`) |
| `0xF70EA4` | `game.dt` | scaled step: `DeltaTime()` |
| `0xF70EB4` | `game.time` | game seconds |
| `0xF70ED0` | `frameCount` | frames in which game time moved |
| `0xF70ED4` | `slowDown` | slow-down amount in mode 4 |

## 1. The tick

1. Load a save and wait until you control Ratchet.
2. Set a breakpoint on **`0x66A524`** (`GameClocks_Tick`). Expected: it hits
   at once with **r3 = `0xF70E00`**. Resume twice: one hit per frame, same r3.
   Remove the breakpoint.

## 2. Normal play

1. Pause emulation while walking around. Read `0xF70E00`, `0xF70E44`,
   `0xF70EA0`, `0xF70EA4`, `0xF70EB4`, `0xF70ED0`.
2. Expected: `0xF70E44` about `0x3C888889` (1/60 s); `0xF70EA0` =
   `0x3F800000` (1.0); `0xF70EA4` equal or very close to `0xF70E44`.
3. Resume for a second or two and pause again. Expected: `0xF70EB4` and
   `0xF70ED0` have grown (by about the seconds and frames that passed).

## 3. Pause menu

1. Open the in-game pause menu, wait a second, pause emulation. Read the
   same words.
2. Expected: `0xF70EA4` = **0**; `0xF70E44` still about 1/60; `0xF70EB4` and
   `0xF70ED0` no longer grow between two reads a second apart.
   `0xF70E00` = 2 or 1 (write it down).

## 4. Weapon quick select

1. Hold the quick-select button so the menu is open, pause emulation. Read
   the same words plus `0xF70ED4`.
2. Expected (to confirm): `0xF70EA4` much smaller than `0xF70E44` but not 0;
   `0xF70E00` = 4 and `0xF70ED4` non-zero, or else `0xF70EA0` (the scale)
   lowered. Write down which: it tells which mechanism the quick select uses.

## 5. Time Bomb (per-object, expected unchanged)

1. Throw a Time Bomb near enemies and pause emulation while its field is
   active. Read `0xF70EA0` and `0xF70EA4`.
2. Expected: same as in step 2 (the Time Bomb slows objects in its field
   only, not the game clock).

## Result

If steps 1–3 match, `Game_Clocks` and the `GameClocks`/`GameClock` types
can become `verified` (decls and symbols, with the date and these steps).
Step 4 completes the meaning of `mode` and `slowDown`.
