# ACIT: the players singleton (`Players_Instance`)

What this checks: `Players_Instance` (global `0xEE7600`, *named*), which
`Game::GetHero()` tests before calling `Hero_Get`. Static analysis says
`Hero_Get` reads this pointer through `0x49E83C` → `0x49EBF8` with no null
check. Calling `Hero_Get` at boot crashed reading `0x54`
(2026-12-13), so the pointer is null then.

Setup: NPUA80966 01.20, PPU decoder **Interpreter** (breakpoints need it),
memory viewer for "read X" (32-bit big-endian words).

## Steps

1. Boot the game and stop at the first screen (before the title menu if
   you can: pause emulation right away). Read **`0xEE7600`** → **P0**.
2. Load a save and wait until you control Ratchet. Read **`0xEE7600`** →
   **P1**.
3. Set a breakpoint on `Hero_Get` (**`0x16ACA8`**) and let it hit (it is
   called every frame in play). At the breakpoint, step over the call at
   `0x16ACBC` (`bl 0x49E83C`) and read **r3** → **R**.
4. Remove the breakpoint and go back to the title menu. Read
   **`0xEE7600`** → **P2**.

## Expected

| Value | Expected | Shows |
| --- | --- | --- |
| P0 | `0x00000000` | null before the game creates its players: `GetHero` must not call `Hero_Get` then |
| P1 | non-zero, a heap address | the singleton exists in play |
| R | equal to P1 | `0x49E83C` returns exactly this variable's value |
| P2 | write it down: null or not | whether it lives across levels; `GetHero` handles both |

If P1 = R, `Players_Instance` can become `verified` (decls/acit/globals.yaml
and the symbol file, with the date and this procedure).
