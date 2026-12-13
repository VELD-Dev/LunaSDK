# ACIT: Lua second pass (calls from a mod)

What this checks: natives declared by the second Lua pass ([luabind.md](../luabind.md),
"Second pass"), called from a mod with the SDK's calling convention:

- a 12-byte `lua_vector` returned through memory;
- one or two 12-byte `lua_vector` arguments in r3:r4 and r5:r6;
- integer arguments with a float result;
- a usertype constructor that fills the object passed as `self`.

The test mod `lua-check` (`tests/ingame/sdk/lua_check.cpp`, a test fixture)
calls them once, 120 frames (about 2 s) after a level starts, and logs to the
TTY. None of them changes the game.

Setup: NPUA80966 01.20, the current loader installed (CLion: *Install loader
into RPCS3*; terminal: `cmake --build build/ppu-local -t luna_loader_install`)
and the "LunaModLoader bootstrap" patch ticked, PPU decoder LLVM or Interpreter.

## 1. Install

```sh
cmake --build build/ppu-local
tools/luna/luna.py -t NPUA80966 install build/ppu-local/USRDIR/mods/lua-check
```

Expected: `installed lua-check`. (Remove the other test mods first if they
are still installed: `tools/luna/luna.py -t NPUA80966 list`.)

## 2. Run

1. Boot the game, load a save, wait until you control Ratchet, and stand still
   for a few seconds.
2. Read the `lua-check:` lines in the TTY (or `RPCS3.log`). Write them down.

## Expected

| Line | Expected | What it shows |
| --- | --- | --- |
| `1 get_hero = …` | non-zero | (already verified in phase 3) |
| `2 get_pos = x y z` | three plausible world coordinates (not 0 0 0, no NaN); different if you move and reload the level | 12-byte result through memory |
| `3 get_length = A (computed here: B)` | A = B (to a few decimals) | 12-byte argument in r3:r4 |
| `4 get_dist(p, p) = …` | `0.000000` | two 12-byte arguments |
| `5 get_dist(p, p + 10 z) = …` | `10.000000` (to a few decimals) | the second argument is really in r5:r6 |
| `6 randint(1, 6) = …` (6 lines) | whole numbers from 1 to 6 | integer arguments, float result |
| `7 moby_handle.new = …` | not `A5A5A5A5` (write the value down) | the constructor writes `self` |

The game must keep running normally afterwards.

If line 3 or 5 is wrong but line 2 is right, the 12-byte argument passing
is wrong (sdk.md, "Types across the boundary"). In that case don't change
the declarations: report the lines.

## Result

If every line matches, the `lua_vector` argument and result passing is
verified in game. So are `Lua_get_pos_2`, `Lua_get_length_2`, `Lua_get_dist`,
`Lua_randint` and `Lua_moby_handle_new`: they can become `verified`, with the
date and this procedure. Then uninstall the mod:
`tools/luna/luna.py -t NPUA80966 remove lua-check`.
