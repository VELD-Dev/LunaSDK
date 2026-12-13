# ACIT phase 6: verification in RPCS3

What this checks: the phase 6 declarations that are `named` (static
analysis) and that the SDK's events rely on. Same setup as
`acit-phase3-symbols.md`: NPUA80966 01.20, PPU decoder **Interpreter**
(breakpoints need it), memory viewer for "read X" (32-bit big-endian words).
Write down every value you read.

## 1. Per-frame update (`GameStates_Update`, used by `LUNA_ON_FRAME`)

`GameStates_Update(states, fromMainLoop)` at **`0x669840`**: the main loop
(`0x4E14B4`) calls it once per iteration with `r3 = 0xF70DE0` (the
game-state stack) and `r4 = 1`. Each call adds the frame time step (the float
at `0xF70E44`) to the float at `0xF70DE0`.

1. Load a save and wait until you control Ratchet. Pause emulation.
2. Read **`0xF70E44`** → **S** (the step, a float: decode it with any
   hex-to-float tool). Expected: a small positive number, about one frame
   (`0x3D088889` = 1/30 s or `0x3C888889` = 1/60 s). Write down the exact word.
3. Set a breakpoint on **`0x669840`** and resume. Expected: it hits at once.
   At the hit: **r3 = `0xF70DE0`**, **r4 = 1**, **LR = `0x4E1550`** (the
   main loop). Read **`0xF70DE0`** → **C1** (a float).
4. Resume once. Expected: the next hit, with the same r3, r4 and LR. Read
   **`0xF70DE0`** → **C2**. Expected: **C2 > C1**. (Not C1 + S: the step is
   rewritten every frame, and the frame after a debugger pause adds more;
   the 2026-12-12 run added 0.08.)
5. Repeat step 4 two or three times: each hit adds S again and LR stays
   `0x4E1550`. (If a hit has another LR, write it down: that would be a
   second caller during play.)
6. Remove the breakpoint. Optional: put it back during a loading screen
   (travel to another planet) and in the pause menu. Expected: it keeps
   hitting there too (the SDK documents OnFrame as running in every state).

**Result 2026-12-12: passed** (S = `0x3C888888`, five hits with the
expected r3/r4/LR, C1 23.2757 → C2 23.3557, hits on a loading screen).

Passes if 2–5 hold: `GameStates_Update` becomes verified, and
`LUNA_ON_FRAME` no longer needs `LUNA_ALLOW_NAMED`. Report S and whether
step 6 kept hitting.
