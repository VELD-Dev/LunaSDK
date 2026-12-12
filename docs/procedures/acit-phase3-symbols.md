# ACIT phase 3 symbols: verification in RPCS3

What this checks: the phase 3 declarations that are `named` (static analysis)
in `decls/acit/` and `symbols/acit/NPUA80966-01.20.yaml`, and two of the
plan's assumptions. Each step says what to read and what to expect; report the
values you see, and the declarations whose step passes become `verified`.

Setup: game NPUA80966 01.20, same RPCS3 as phase 0 (Flatpak), PPU decoder set
to **Interpreter** (breakpoints need it). The LunaModLoader patch can stay on.
All values are 32-bit big-endian words. "Read X" means: open the memory viewer
(**Utilities → Memory Viewer**, or from the debugger), go to address X, read the
word there.

Write down, for every step, the numbers you read. Steps 1–3 are required; 4
and 5 test the plan's assumptions.

## 1. Moby table (`Moby_Table`, `MobyInstance`)

1. Load a save and wait until you control Ratchet in a level. Note the level.
2. Pause emulation.
3. Read `0xF5CE00` → call it **P** (the moby array; expected: non-zero).
4. Read `0xF5CE18` → **N** (last valid index; expected: positive, not
   `0xFFFFFFFF`).
5. For i = 0, 1, 2: the moby is at **P + i × 0x180**. Read its word at
   `+0x44` (handle). Expected: the **low 16 bits equal i** (e.g. `0x0123_0001`
   for i = 1; the high bits can be anything). If one is 0, that slot is empty: try the next i.
6. For one of those mobies, read `+0x40` → **O** (its update object), then read
   **O + 4**. Expected: a class number below `0x8BF`.
   Then read **O + 0x14**. Expected: equal to the moby's own address
   (P + i × 0x180), when the class derives from MobyBaseUpdate (`0x47`).

Passes if 3–6 hold: `Moby_Table`, `MobyTable`, `MobyInstance` become verified.

## 2. Hero (`Hero_Get`)

1. In a level, open the debugger and set a breakpoint on **`0x16ACA8`**
   (`Hero_Get`). Resume.
2. Expected: it hits almost immediately (hundreds of callers), with **r3 = 0**
   most of the time (player 0).
3. Set a second breakpoint on **`0x16ACF0`** (its `blr`) and resume. At that
   hit, **r3 = H**, the hero's update object (non-zero).
4. Remove both breakpoints. Read **H + 4** (class number: write it down; it is
   the hero class) and **H + 0x14** → **M**. Read **M + 0x40**.
   Expected: **M + 0x40 = H** (the moby points back to the object).

Passes if 2–4 hold: `Hero_Get` becomes verified.

## 3. Level load (`Level_StartGameplay`, `Level_GetCurrent`, `Level_Current`)

1. From a level, set a breakpoint on **`0x21703C`** (`Level_StartGameplay`)
   and resume. Expected: **no hit** while you play (it is not per frame).
2. Travel to another level (ship, or reload a save in another level).
   Expected: **exactly one hit** during the load, before you get control.
3. At that hit, read **`0xEF7D90`** (`Level_Current`). Expected: the number of
   the level you are going to, as in the `Level` enum (`classes.h`): e.g.
   ZolarForest = 2, AxiomCity = 8, Tombli = 0xD, GreatClockA = 1.
4. Optional: breakpoint on **`0x299EB8`** (`Level_GetCurrent`) hits often; at
   its `blr` (`0x299ECC`), r3 equals the word at `0xEF7D90`.

Passes if 1–3 hold: `Level_StartGameplay`, `Level_Current` become verified
(`Level_GetCurrent` too if step 4 is done).

## 4. Assumption: Update is called through the vtable

The hero is class `0xF7` "Ratchet" (step 2), vtable `0xC30818`. Its slot 6
holds `.opd` `0xCC5790` → code **`0x1705C4`**, Ratchet's own Update. (Do not
use `0x1DF714`, HERO_HeroCharacter's Update: Ratchet's Update calls it
directly with `bl`, so its caller is not the virtual dispatch.)

1. In a level, set a breakpoint on **`0x1705C4`**. Expected: it hits
   **every frame**, with **r3 = H** (the hero object of step 2).
2. At the hit, note **LR**. Open the disassembly at **LR − 4**.
   Expected: the instruction there is **`bctrl`** (an indirect call, as a
   vtable call is), not a `bl`.
3. Read **r3 + 0** → **V** (expected `0x00C30818`), then **V + 0x18** (slot 6)
   → **D** (expected `0x00CC5790`), then **D** → expected `0x001705C4`.

Passes if 1–3 hold: the "class table holds update functions" assumption is
confirmed in game (as vtable slot 6, reachable from the class table), so table
hooks are possible.

## 5. Assumption: settings are used in place

The hero is a poor subject: its `.fields` fields are runtime state. Use a
level-placed object instead, whose values come from the level file:
`SimplePathFollower` (class `0x337`, seen in step 1), with two floats set in
the level data (`classes.h`, `SimplePathFollowerSettings`):
`+0x130` "Speed-like value" and `+0x14C` "Angle-like value".

Shortcut: `tools/ps3mem/ps3mem.py mobies --class SimplePathFollower --show`
([ps3mem.md](../ps3mem.md)) does points 1 and 2 while the game runs.

1. In a level (Zolar Forest is fine), pause and walk the moby table as in
   step 1: for i = 0, 1, 2…, read the update object O = word at
   P + i × 0x180 + 0x40, then O + 4. Stop at the first objects whose class
   number is `0x337`; take two or three of them.
2. For each, read **O + 0x130** and **O + 0x14C** (32-bit floats: the
   memory viewer may show them as hex; e.g. `3F800000` = 1.0,
   `40A00000` = 5.0, `00000000` = 0.0).
3. Open the same level in ReLunacy and list its SimplePathFollower instances
   with their "Speed-like value" and "Angle-like value".
   Expected: each pair you read appears in ReLunacy (the moby order may
   differ from ReLunacy's, so compare the values, not the positions).

Passes if the values match: the "load-in-place" assumption holds (the
`.fields` offsets are the object's offsets, with no disk/memory conversion).
If ReLunacy is not at hand, plausible floats (not huge or `NaN`, the same
for objects that move alike) are a weaker pass: note it as such.

## 6. Handle → moby (`Moby_FromHandle`)

`Moby_FromHandle` (`0x4F950C`) takes a pointer to a handle and returns the
moby, or 0 if the handle is stale. It has one `blr`, at `0x4F9558`. There,
`r10` still holds the handle (loaded at `0x4F9514`) and `r3` the result.
It has 1741 direct callers, many of them script bindings, so it should hit
during play, at the latest when a script runs (a cutscene, an ally order, a
level event).

1. Breakpoint on `0x4F9558`. Play until it hits.
2. Note `r10` (handle H), `r3` (result R) and `LR` (the caller).
3. Leave the game paused on the breakpoint and tell Claude H and R: it reads
   the moby table with `tools/ps3mem/ps3mem.py` while the game is paused.
   Or by hand: read `Moby_Table` (`0xF5CE00`) + 0 = P (the array) and
   + 0x18 = N (last index).
4. Resume, and repeat 2–3 for two more hits, preferably from different
   callers (different `LR`).

Expected, for each hit:

- if R ≠ 0: R = P + (H & 0xFFFF) × 0x180, (H & 0xFFFF) ≤ N, and the word at
  R + 0x44 equals H;
- if R = 0: (H & 0xFFFF) > N, or the word at P + (H & 0xFFFF) × 0x180 + 0x44
  differs from H (the moby was replaced).

## 7. Lua natives (`Lua_on_enter_1`, `Lua_get_pos_2`, `Lua_randint`)

What this checks, in short: every Lua function has a *glue* (what Lua calls:
it takes the arguments off the Lua stack) and a *native* (the C++ function the
glue then calls with plain C values). Scripts already show that the Lua side
works. The natives' addresses and C++ signatures were read from the glues'
code only (`docs/luabind.md`). The SDK lets mods call the natives directly
from C++, so those signatures have to be right. Pausing on the native's first
instruction shows its arguments in the registers (r3, r4, … and f1, f2, … for
floats). If each register holds what the signature predicts, the signature is
right. A value that does not fit shows where the reading is wrong. One passing native supports the method
used for all 1046 typed natives; each native that passes becomes `verified`.
Each of 7a–7c gives one hit, then remove its breakpoints. 7a is required; 7b (12-byte result) and 7c (floats) are optional: no script seen so far calls them. A sub-step that does
not hit within a few minutes of play (with a level load) is skipped: note it.

**7a. `on_enter`** (`Lua_on_enter_1`, `0x22750C`):
`event_handle (moby_handle arg1, volume_handle arg2, s32* arg3)`. Step 6
showed it runs at level load. The `event_handle` result goes through a hidden
pointer in `r3`, so the arguments start at `r4`.

1. Breakpoint on `0x22750C`. Load a level (or reload a save).
2. On the hit, note `LR`, `r3` (B, the result buffer), `r4` (H), `r5`, `r6`,
   and the word at `r6`.
3. Leave the game paused and tell Claude H (or check H as in step 6, 3).
4. Breakpoint on the address in `LR`, resume, and on the hit read the two
   words at B.

Expected: `LR` = `0x291F70` (in the glue `Lua_glue_on_enter_1`); `r6` = B − 4;
the word at `r6` is 3 (the callback, the third Lua argument, is passed as
its Lua stack index); H is a live moby handle (step 6's test passes:
P + (H & 0xFFFF) × 0x180 + 0x44 holds H); `r5` ≠ 0 (a volume handle); after
the return, B holds a nonzero 8-byte `event_handle`.

**7b. `get_pos` on a moby** (`Lua_get_pos_2`, `0x4FAC14`):
`lua_vector (moby_handle arg1)`. The 12-byte result also goes through `r3`.

1. Breakpoint on `0x4FAC14`. Play (scripted events, cutscenes, allies).
2. On the hit, note `LR`, `r3` (B) and `r4` (H).
3. Breakpoint on the address in `LR`, resume, read the three words at B.

Expected: `LR` = `0x51F62C` (in `Lua_glue_get_pos_2`); H is a live moby handle
(as in 7a); after the return, the three words at B are three ordinary floats
(world coordinates: finite, magnitudes from about 0.1 to a few thousand). Tell
Claude H and the three words: it compares them with the moby's data in memory.

**7c. `randint`** (`Lua_randint`, `0x4F9B04`): `float (s32 arg1, s32 arg2)`.
The two numbers arrive as integers in `r3` and `r4`, and the result comes
back as a float in `f1`.

1. Breakpoint on `0x4F9B04`. Play.
2. On the hit, note `LR`, `r3` (A) and `r4` (Z).
3. Breakpoint on `0x51EAE0`, resume, and note `f1`.

Expected: `LR` = `0x51EAE0`; A ≤ Z, both small integers; `f1` is a whole
number between A and Z.

## Results

| Step | Date | Values read | Result |
| --- | --- | --- | --- |
| 1 | 2026-12-11 | P = `0x49620D00`, N = `0x57F`; i = 0, 1, 2: handles `0x00010000`, `0x00020001`, `0x00030002`; O + 4 = `0x337` (SimplePathFollower, vtable `0xC45230` at O + 0 as in the class table); O + 0x14 = `0x49620D00`, `0x49620E80`, `0x49621000` | Pass |
| 2 | 2026-12-11 | r3 = 0 on entry; at `blr` H = `0x49170480`; H + 0 = `0x00C30818`, H + 4 = `0xF7` (Ratchet, vtable `0xC30818` as in the class table); H + 0x14 = M = `0x49690780`; M + 0x40 = `0x49170480` = H | Pass |
| 3 | 2026-12-11 | `0x21703C`: no hit while playing, one hit while loading Zolar Forest; `0xEF7D90` = `0x2` (ZolarForest); `0x299ECC`: r3 = `0x2` | Pass (with step 4 of the section) |
| 4 | 2026-12-11 | `0x1705C4` hit once per frame (not during cutscenes and loads); r3 = `0x4A4E0C00`; LR = `0x2A1F18`, `bctrl` at `0x2A1F14` (in `0x2A1E28`, which calls slot 6 of each moby's update object); r3 + 0 = `0x00C30818`, + 0x18 → `0x00CC5790` → `0x001705C4` | Pass |
| 5 | 2026-12-11 | Zolar Forest, read with `ps3mem.py mobies --class SimplePathFollower --show`: mobies 0–2 speed 5, angle 0 = ReLunacy Fish_Bridge_A/B/C (layer 0 #0–2, ref `0xF000`–`0xF002`); mobies `0x27`–`0x2A` speed 10, angle 360 = pterodactyl1–4 (layer 0 #39–42, ref `0xF027`–`0xF02A`) | Pass |
| 6 | 2026-12-12 | Hits 1–3 at LR = `0x227540` (`script_on_enter`, one call to `Moby_FromHandle`, so `on_enter` ran three times): H = `0x02D102D0`, R = `0x4AB1FA80`; hit 4 at LR = `0x2284F0` (`script_deactivate`): H = `0x02F502F4`, R = `0x4AB23080`. Read with `ps3mem.py`: P = `0x4AADC280`, N = `0x4EB`; indices `0x2D0`, `0x2F4` ≤ N; P + index × `0x180` = R; R + 0x44 = H in both cases (R + 0x40: Ratchet `0x4A4E0C00`, PromptTeleporter `0x4A4EE700`) | Pass |
| 7a | 2026-12-12 | Entry of `0x22750C`: LR = `0x291F70`; r3 = B = `0xD000F704`; r4 = `0x02D102D0` (Ratchet, step 6); r5 = `0x00940093`; r6 = `0xD000F700` = B − 4, word there = 3. Return (`0x291F70`): r3 = B; B holds `0x4B377680 0x00000000` (read with `ps3mem.py`) | Pass |
| 7b, 7c | 2026-12-12 | Not run: no known script calls `get_pos` on a moby or `randint`. Their cases (12-byte result, floats) stay `named`; phase 6 checks them by calling the natives from a test mod | Skipped |
