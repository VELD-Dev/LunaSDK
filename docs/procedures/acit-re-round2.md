# ACIT: Ghidra RE round 2 candidates (hero helpers, game states, clocks, rumble)

What this checks: the functions and globals found by static analysis in
Ghidra RE rounds 1 and 2 (2026-12-17). The game states, menu screens, movie
functions and clock modes (steps 2–4) are already declared as `named` in
`decls/` and used by the SDK (`Game::CurrentState`, `LUNA_ON_STATE_CHANGE`,
`Game::SetFrameStepping`...); if a step passes, its entries become `verified`.
The hero helpers (step 1) are not declared yet. Reference:
[acit-game-states.md](../acit-game-states.md).

Setup: NPUA80966 01.20, PPU decoder **Interpreter** (breakpoints), the
memory viewer for "read X" (32-bit big-endian words; decode floats with any
hex-to-float tool). Write down every value you read. Remove each breakpoint
before the next step.

Two calling-convention reminders: argument *i* is in **r(3+i)** if it is an
integer or pointer; a float goes in the next free **f** register (f1 first)
but still uses up its GPR position, so in `(hero, float, flag)` the hero is
in r3, the float in f1 and the flag in **r5** (r4 is unused). The return
value is in **r3** (or **f1** for a float) when the function returns (step
out, or read it at the caller's next instruction).

## 1. Hero helpers (round 1)

1. **Heal `0x1DEB34`.** Load a save, take some damage, set a breakpoint on
   `0x1DEB34`, then pick up a health orb (nanotech). Expected: a hit with
   **f1 > 0** (the amount) and **r3 = the hero** → **H**. Read the floats at
   **H + 0x17F0** (health) and **H + 0x17F4** (max health) before resuming,
   then again after one resumed frame (pause again). Expected: health grew by
   f1, capped at max health.
2. **AddBolts `0x1DEDBC`.** Breakpoint on `0x1DEDBC`, break a bolt crate.
   Expected: **r3 = H** (same as step 1), **r4 = the bolt amount** (small
   positive integer). Read the word at **`0xE24F68`** (inventory bolts) before
   and after one resumed frame: it grows by r4.
3. **AddXP `0x1DED48`.** Breakpoint on `0x1DED48`, defeat an enemy.
   Expected: **f1 = the XP amount**, **r3 = H**. Write down **r5** (third
   argument, a 0/1 flag whose meaning is not known; r4 is only the float's
   unused GPR slot). Read the word at
   **`0xE24F64`** (inventory XP) before and after: it grows by about f1.

If they match: `HeroCharacter_Heal` (`void (HeroCharacter* hero, float amount)`),
`HeroCharacter_AddBolts` (`void (HeroCharacter* hero, s32 amount)`) and
`HeroCharacter_AddXP` (`void (HeroCharacter* hero, float xp, bool flag)`,
the flag's meaning still open) become `verified` entries in
`decls/acit/functions.yaml`.

## 2. Game states

The current state is the word at **`0xF70DF8`**: a pointer to a state
definition. Definitions: `0xDE19B8` = 1 gameplay, `0xDE1A30` = 3 movie in
game, `0xDE1AA8` = 5 in-game menu, `0xDE1C10` = 11 boot movie,
`0xDE1C4C` = 12 front end, `0xDE1C88` = 13 movie from the front end.

1. In the main menu, read `0xF70DF8`. Expected: **`0x00DE1C4C`** (12).
2. Load a save; in play, read it again. Expected: **`0x00DE19B8`** (1).
3. Breakpoint on **`0x669EAC`** (`GameStates_Request`), then press **Start**.
   Expected: a hit with **r3 = `0xF70DE0`**, **r4 = 5**. Read the word at
   **`0xEE7618`** (menu screen): expected **0** (pause). Remove the
   breakpoint, resume, read `0xF70DF8`: expected **`0x00DE1AA8`** (5).
4. Close the menu, read `0xF70DF8`: back to **`0x00DE19B8`**.
5. Optional: breakpoint on **`0x32A1B4`** (`Game_LoadLevel`) and travel to
   another planet. Expected: **r3 = the new level number**; after the load,
   the word at `0xEF7D90` (`Level_Current`) equals it.

6. Breakpoint on **`0x4A74CC`** (`GameMenu_SetScreen`). In play, press
   **Start**: expected **r3 = 0** (`GameMenuScreen::Pause`). Close the menu,
   press **Select**: expected **r3 = 7** (`SelectButton`); write down what
   the screen shows (the map?).

If they match: `GameStates_Request`, `Game_GetCurrentState`,
`Game_GetRequestedState`, `Game_IsStateRequestPending`, `GameMenu_SetScreen`,
the globals `GameStates` and `GameMenu_Screen`, the types `GameState`,
`GameStateStack`, `GameStateDef` and `GameMenuScreen` become `verified`
(Select's screen gets its name).

## 3. Clock mode 1: frame stepping

`GameClocks_GameStep` (`0x66A320`) reads mode 1 as a debug pause.

1. In play, set the word at **`0xF70E00`** to **`0x00000001`**. Expected: the
   game freezes (menus and the camera may still move).
2. Hold **R3**: the game runs while it is held. Release it. Press **L3**
   once: the game advances by one frame.
3. Set `0xF70E00` back to **`0x00000000`**. Expected: normal play.

If this matches: `GameClockMode` (`decls/acit/types.yaml`) and
`Game::SetFrameStepping` become `verified`.

4. Frame-step floor (no frame stepping needed). In the main menu, read the
   floats at **`0xF70E04`** (`minDt`) and **`0xF70E08`** (`maxDt`). Expected:
   **`0x3C5A740E`** (1/75) and **`0x3DA3D70A`** (0.08). Load a save and read
   them again in play. Expected: **`0x3C888889`** (1/60) and `0x3DA3D70A`.

5. Frame-rate cap. In RPCS3, set **Configuration > GPU > Frame limit** to
   **Off** and, if your build has it, raise the **VBlank rate** to 120 (in a
   level the game flips with vsync, so the vblank rate caps it). In play,
   read **`0xF6CB84`** (display sync mode). Expected: **2**. Read
   **`0xF4DEE0`** (`Display_FramePeriod`). Expected: **`0x3C88AB86`**
   (0.016683, 59.94 Hz), or `0x3CA3D70A` (50 Hz) / `0x3C888889` (other).
   Write **`0x3C088889`** (1/120) there. Expected: **no change** in the FPS
   counter (the period is not used in mode 2). Then write `0x3C088889` to
   **`0xF70E04`** (`minDt`). Expected: the FPS counter goes above 60 (up to
   the vblank rate, if your PC keeps up), at normal game speed. Write
   `0x3C88AB86` and `0x3C888889` back to restore.
6. Constants. Read the words at **`0xC9420C`** (`0x3C888889`), **`0xC94214`**
   (`0x3DA3D70A`), **`0xCA3FD8`** (`0x3DA3D70A`), **`0xCA3FE0`**
   (`0x3C5A740E`) and **`0xCA2370`** (`0x3C88AB86`). Write `0x3C088889` to
   `0xC9420C`, then load another level and read `0xF70E04` again. Expected:
   `0x3C088889` (the level load copies the constant). Restart the game
   afterwards.

If this matches: the `minDt` doc (1/60 in a level) becomes verified, and so
do the frame-rate globals (`Display_FramePeriod`, `Display_Period*`,
`GameClocks_Boot*` / `GameClocks_Level*`) and `Game::SetFramePeriod`,
`SetFrameStepLimits` and `SetMaxFrameRate`. If the game crashes or misbehaves
at 120 fps, note what happens: the doc lists the period's other readers.

## 4. Movie state and clock mode 2

1. Start a cutscene that is a movie (FMV), for example the intro movie of a
   new game. Breakpoint on **`0x2AB9A8`** (`Movie_Start`) before it starts.
   Expected: a hit. Remove it, resume, pause during the movie.
2. Read `0xF70E00` (clock mode) and `0xF70DF8` (state). Expected: mode
   **2**, state `0x00DE1A30` (3, in game) or `0x00DE1C88` (13, from the
   front end) or `0x00DE1C10` (11, boot).
3. Optional, from the main menu: breakpoint on **`0x32A148`**
   (`Game_PlayMovie`) and play a movie from the extras, if the menu offers
   one. Expected: a hit with **r3** a small number (the movie); the state
   then becomes `0x00DE1C88` (13). At the end, breakpoint on **`0x2AA580`**
   (`Movie_Finish`): a hit, then the state goes back to 12.

If they match: `Game_PlayMovie`, `Movie_Finish` and `GameClockMode::Stopped`
become `verified`.

## 5. Rumble (optional)

1. Breakpoint on **`0x65EB70`** (`Rumble_Play`) and do something that
   vibrates the controller (take a hit, an explosion). Expected: **r3 = 0**
   (port 0), **r4** a pointer (the pattern). Step out: **r3** is a handle
   whose top byte is the effect slot (0..31), the next byte 0 (port), the low
   16 bits a counter that grows with each effect.

## Expected, in short

| Step | Expected |
| --- | --- |
| 1.1 Heal | f1 > 0, r3 = hero H, H+0x17F0 += f1 (≤ H+0x17F4) |
| 1.2 AddBolts | r3 = H, r4 > 0, `0xE24F68` += r4 |
| 1.3 AddXP | f1 > 0, r3 = H, `0xE24F64` grows; note r5 |
| 2.1–2.4 states | 12 in menu, 1 in play, request 5 with screen 0 on Start, 5 then 1 |
| 2.6 menu screens | Start: r3 = 0; Select: r3 = 7 (note the screen) |
| 2.5 LoadLevel | r3 = new level = `Level_Current` |
| 3 frame step | freeze; R3 runs; L3 steps one frame; `minDt` 1/75 in the menu, 1/60 in play |
| 3.5–3.6 frame rate | sync mode 2, period `0x3C88AB86`; period 1/120: no change; `minDt` 1/120: > 60 fps at normal speed; level load copies `0xC9420C` |
| 4 movie | `Movie_Start` hits; mode 2; state 3, 13 or 11; optional `Game_PlayMovie` / `Movie_Finish` |
| 5 rumble | port 0, handle = slot<<24 \| 0<<16 \| counter |
