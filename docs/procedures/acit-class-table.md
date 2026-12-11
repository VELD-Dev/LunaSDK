# ACIT class table: verification in RPCS3

What this checks:

- the class table in `symbols/acit/NPUA80966-01.20-classes.csv`;
- the evidence for the ACIT `.fields` fixes (now on ReLunacy's dev branch).

That table was dumped in Ghidra by emulating the registration functions (static
analysis). This procedure reads the real arrays in the running game. The
table became `verified` on 2026-12-11 (see Results).

Setup: game NPUA80966 01.20, same RPCS3 as phase 0. The LunaModLoader patch
can stay on; it does not touch these arrays.

## 1. The arrays after boot (required)

`Class_RegisterAll` (`0x3DF404`) fills the arrays early in boot. By the main
menu they are complete.

1. Boot the game and wait for the main menu.
2. Pause emulation (**Emulation → Pause**).
3. Open RPCS3's memory viewer. Recent builds have it in the **Utilities** menu;
   it is also reachable from the debugger window. Enter each address below and
   read the 32-bit big-endian word there.

| Class | Parent word at | Expected | Size word at | Expected |
| --- | --- | --- | --- | --- |
| `0x47` | `0xEDFB58` | `0x00000006` | `0xEDD858` | `0x00000060` |
| `0x149` (missing from the `.fields`) | `0xEDFF60` | `0x00000148` | `0xEDDC60` | `0x000000B0` |
| `0x187 NPCBase` | `0xEE0058` | `0x00000160` | `0xEDDD58` | `0x00000D30` |
| `0x201 PlatformBase` | `0xEE0240` | `0x00000047` | `0xEDDF40` | `0x00000120` |
| `0x589 PlatformGrappleWinding` | `0xEE1060` | `0x0000004D` | `0xEDED60` | `0x00000490` |
| `0x740 ping_pong_gears_machine` | `0xEE173C` | `0x00000201` | `0xEDF43C` | `0x00000550` |
| `0x86B dcs_galacton_tease_galacton` | `0xEE1BE8` | `0x00000187` | `0xEDF8E8` | `0x00000D30` |

The addresses follow the same formula: parent at `0xEDFA3C + 4 × class`, size
at `0xEDD73C + 4 × class`. Any other class in the CSV can be checked the same
way.

Expected: all 14 words match. Report any that differ, with the value seen.

## 2. Breakpoint on `Class_SizeOf` (optional)

This shows the game reading the size array through the function named in
Ghidra. It needs the debugger setup of
`docs/procedures/phase0-hello-world.md`, "Symbol verification": Interpreter
(static) decoder, autostart off.

1. Before starting emulation, set a breakpoint on `0x3DF54C`: **Ctrl+G**, then
   double-click the line.
2. Start emulation. On each hit, note `r3` (a class number), press **Step
   over** until the `blr`, and note the returned `r3` (its size).

Expected: every pair (class, size) matches the CSV. A few hits are enough;
remove the breakpoint afterwards.

## Results

| Date | RPCS3 | Result |
| --- | --- | --- |
| 2026-12-11 | Flatpak | Step 1: all 14 words match (7 classes, parent and size). Step 2: `Class_SizeOf` hit 3 times, `r3` = `0x5A3`, `0x5A4`, `0x869`; returns read for the last two, `0x290` and `0x1AC0`, both match the CSV (the first return was not read). No further hit. Class table → `verified`. |
