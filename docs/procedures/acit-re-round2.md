# ACIT: Ghidra RE round 2 candidates (hero helpers, game states, clocks, rumble)

What this checks: the functions and globals found by static analysis in
Ghidra RE rounds 1 and 2 (2026-12-17) that are proposed for `decls/`. None of
them is declared yet; each step says what would change if it passes.

Setup: NPUA80966 01.20, PPU decoder **Interpreter** (breakpoints), the
memory viewer for "read X" (32-bit big-endian words; decode floats with any
hex-to-float tool). Write down every value you read. Remove each breakpoint
before the next step.

Two calling-convention reminders: a function whose first parameter is a
float receives it in **f1** and its first pointer in **r3** (floats do not
use a GPR); the return value is in **r3** when the function returns (step
out, or read r3 at the caller's next instruction).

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
   Expected: **f1 = the XP amount**, **r3 = H**. Write down **r4** and **r5**
   (their meaning is not known; r5 is a 0/1 flag). Read the word at
   **`0xE24F64`** (inventory XP) before and after: it grows by about f1.

If they match: `HeroCharacter_Heal` (`void (f32 amount, HeroCharacter* hero)`),
`HeroCharacter_AddBolts` (`void (HeroCharacter* hero, s32 amount)`) become
`verified` entries in `decls/acit/functions.yaml`; `HeroCharacter_AddXP` too
once r4 is understood.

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

If they match: `GameStates_Request` (`void (GameStates* s, s16 id)`),
`Game_GetCurrentState` (`0x329AD4`, `s16 ()`), the global `GameStates`
(`0xF70DE0`) and an enum `GameState` (1, 3, 5, 11, 12, 13; others unknown)
can be declared.

## 3. Clock mode 1: frame stepping

`GameClocks_GameStep` (`0x66A320`) reads mode 1 as a debug pause.

1. In play, set the word at **`0xF70E00`** to **`0x00000001`**. Expected: the
   game freezes (menus and the camera may still move).
2. Hold **R3**: the game runs while it is held. Release it. Press **L3**
   once: the game advances by one frame.
3. Set `0xF70E00` back to **`0x00000000`**. Expected: normal play.

If this matches: the `mode` field of `GameClocks` (`decls/acit/types.yaml`)
gets the documented value 1 (frame stepping: R3 held runs, L3 steps one
frame), and the SDK may expose it.

## 4. Movie state and clock mode 2

1. Start a cutscene that is a movie (FMV), for example the intro movie of a
   new game. Breakpoint on **`0x2AB9A8`** (`Movie_Start`) before it starts.
   Expected: a hit. Remove it, resume, pause during the movie.
2. Read `0xF70E00` (clock mode) and `0xF70DF8` (state). Expected: mode
   **2**, state `0x00DE1A30` (3, in game) or `0x00DE1C88` (13, from the
   front end) or `0x00DE1C10` (11, boot).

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
| 1.3 AddXP | f1 > 0, r3 = H, `0xE24F64` grows; note r4, r5 |
| 2.1–2.4 states | 12 in menu, 1 in play, request 5 with screen 0 on Start, 5 then 1 |
| 2.5 LoadLevel | r3 = new level = `Level_Current` |
| 3 frame step | freeze; R3 runs; L3 steps one frame |
| 4 movie | `Movie_Start` hits; mode 2; state 3, 13 or 11 |
| 5 rumble | port 0, handle = slot<<24 \| 0<<16 \| counter |
