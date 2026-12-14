# ACIT: controller slots (`Pad_Slots`, `PadSlot`, `PadButton`)

What this checks: the global `Pad_Slots` (`0xF6AA24`, 4 × `0x64` bytes), the
layout of `PadSlot` and the bits of `PadButton`, all *named* from static
analysis of `Pad_Update` (`0x65D1E0`). `Game::Controllers` reads them.

Setup: NPUA80966 01.20, the current loader, one controller. The memory viewer
shows big-endian words: a float `0x3F800000` is 1.0, `0xBF800000` is -1.0.

## Steps

1. Load a save and wait until you control Ratchet. Pause emulation, then
   read the word at **`0xF6AA7C`** (slot 0, held) → **H0**.
2. Hold **L1** and **cross** on the controller, resume for a moment, pause
   with them still held, read **`0xF6AA7C`** → **H1**.
3. Still pausing between moves, read **`0xF6AA24`** and **`0xF6AA28`**
   (left stick X, Y) with the stick pushed fully right → **SR**, then fully
   up → **SU**.
4. Hold **R2** halfway and read **`0xF6AA4C`** (R2 pressure) → **P**.
5. Read the byte at **`0xF6AA85`** (slot 0 connected) → **C0**, and the word
   at **`0xF6AAE0`** (slot 1 held) while pressing buttons → **H2**.

Or, as a mod, log every frame:
`Luna::Log("%x", unsigned(Game::Controllers[0]->Slot()->held))` and the
values of `ReadValue`.

## Expected

| Value | Expected | Shows |
| --- | --- | --- |
| H0 | `0x00000000` | nothing held |
| H1 | `0x00000044` | L1 = `0x40`, cross = `0x4`, slot 0 is the controller in port 1 |
| SR | X near `0x3F800000` (1.0), Y near 0 | stick X at `+0x0`, right is positive |
| SU | X near 0, Y near `0xBF800000` (-1.0) | stick Y at `+0x4`, up is negative |
| P | between 0 and 1 (e.g. `0x3F000000`), or exactly 0/1 | 0/1 means the game leaves pressure mode off: `ReadValue<float>` is then digital |
| C0 | `0x01` | `connected` at `+0x61` |
| H2 | `0x00000000` | slot 1 unused with one controller |

Each other button, for the bit table: hold it alone and read `0xF6AA7C`
(triangle 0x1, circle 0x2, cross 0x4, square 0x8, L2 0x10, R2 0x20, L1 0x40,
R1 0x80, select 0x100, start 0x200, L3 0x400, R3 0x800, up 0x1000, right
0x2000, down 0x4000, left 0x8000; start and select may open menus, so check
them last).

If they all match, `Pad_Slots`, `PadSlot` and `PadButton` can become
`verified` (decls/acit/globals.yaml, types.yaml and the symbol file, with the
date and this procedure).
