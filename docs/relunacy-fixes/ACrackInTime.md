# Proposed fixes to ReLunacy's `ACrackInTime.fields`

These are fixes to send upstream to ReLunacy. The `.fields` are never edited in
this repository (rule 3). They apply to `dev` @ `41abc8d`, the pinned commit.

The evidence comes from the EBOOT of NPUA80966 01.20, studied in Ghidra on
2026-12-11. The class table (parents and sizes) was then verified in RPCS3
(`docs/procedures/acit-class-table.md`). The rest, how class methods use each
offset, is static analysis. Function names such as `PathFollower_Init` are the ones in
the shared Ghidra project.

## The class table

The game keeps three arrays of `0x8BF` entries each, indexed by class number:

| Array | Address | Read by |
| --- | --- | --- |
| Instance sizes | `0xEDD73C` | `Class_SizeOf` (`0x3DF54C`) |
| Parents (`-1` = none) | `0xEDFA3C` | `Class_IsA` (`0x3A8CE0`) |
| Vtables | `0xEE1D3C` | `Class_VtableOf` (`0x3DF4A0`) |

The arrays are in `.bss`. `Class_RegisterAll` (`0x3DF404`) fills them at boot
by calling 23 registration functions. `tools/ghidra/LunaClassTable.java`
emulates those functions in Ghidra and writes the table to a CSV. The dump has
1858 classes with a size and 1245 with a parent.

Checked against `ACrackInTime.fields`:

- All 423 classes in the file are in the table.
- 419 parents match the table exactly. The 4 that don't are classes with no
  parent in the file (fix 2).
- No field ends past its class's instance size.

The `.fields` offsets are therefore offsets in the instance, and the table can
be trusted for parents.

## 1. Parents missing from the file (warnings `undeclared-parent`)

These classes are missing from the file. Declare them with no name and no
fields, as the file already does for other unnamed classes (e.g.
`class 0x14A : 0x149`):

```
class 0x149 : 0x148
{
}

class 0x274 : 0x154
{
}

class 0x44B : 0x47
{
}

class 0x522 : 0x521
{
}

class 0x66C : 0x47
{
}
```

| Class | Parent (table) | Instance size | Children in the file |
| --- | --- | --- | --- |
| `0x149` | `0x148` | `0xB0` | `0x14A` |
| `0x274` | `0x154 WeaponBase` | `0x170` | `0x3C0`, `0x4DB` |
| `0x44B` | `0x47` | `0x88` | `0x44C` |
| `0x522` | `0x521` | `0x130` | `0x4E0` |
| `0x66C` | `0x47` | `0xF0` | `0x671`, `0x67B` |

Each parent listed is already declared in the file, so declaring these five
completes every chain.

## 2. Classes declared without their parent

According to the table, these classes have a parent, but the file declares
them without one. As a result, they don't inherit its fields.

| Class | Add |
| --- | --- |
| `0x589 PlatformGrappleWinding` | `: 0x4D` (PlatformGrappleBase) |
| `0x5A0 PlatformGrappleAutoSpring` | `: 0x4D` |
| `0x5C6 PlatformGrappleJunkDoor` | `: 0x4D` |
| `0x740 ping_pong_gears_machine` | `: 0x201` (PlatformBase) |

## 3. `NPCBase` (`0x187`) at `0xD24` and `0xD28` (errors `parent-retype`)

`NPCBase`'s instance size is `0xD30`, but `NPCBase_Init` writes nothing past
`0xD20`. Its children `0x198`, `0x6B2` and `0x86B` place their own fields in
that tail padding, at `0xD24` and up. The Itanium C++ ABI allows this; the game
uses it. Each child uses the offset differently:

| Class | Use of `0xD24` | Evidence |
| --- | --- | --- |
| `0x198 smuggler` | reference | `Smuggler_198_FixUp` (vtable slot 0) loads, converts and stores it back, like every reference |
| `0x6B2 Terachnoid` | reference | `Terachnoid_6B2_FixUp`, same pattern; its own fields go on to `0xD28`/`0xD2C` (size `0xD40`) |
| `0x86B dcs_galacton_tease_galacton` | float | `..._86B_Update` reads it with `lfs`; `..._86B_Init` and `npc_vorselon_set_visible` write it |

`npc_vorselon_set_visible` (`0x23C250`) checks `Class_IsA(…, 0x86B)` and then
calls `0x2BA648`. That function plays a sound, stores the visibility bool at
`0xD28` and resets `0xD24` to 0. The two `Visible` fields therefore belong to
`0x86B`, not to `NPCBase`:

```
class 0x187 NPCBase : 0x160
{
    ...
-   [0xD24, u32] Visible = "Used by the script function npc_vorselon_set_visible.";
-   [0xD28, bool] Visible = "Used by the script function npc_vorselon_set_visible.";
}

class 0x86B dcs_galacton_tease_galacton : 0x187
{
+   [0xD24, float, runtime] = "Reset to 0 by the script function npc_vorselon_set_visible.";
+   [0xD28, bool, runtime] Visible = "Set by the script function npc_vorselon_set_visible.";
}
```

Both are written by `..._86B_Init`, so they are `runtime`. The references in
`0x198` (`ref`) and `0x6B2` (`Area`) stay as they are. The FixUp confirms they
are references, though not their exact kind.

## 4. `PlatformBase` (`0x201`) at `0x11C` (error `parent-retype`)

This is the same tail-padding pattern. `PlatformBase`'s instance size is
`0x120`, but `PlatformBase_CopySettings` (vtable slot 49) copies only up to
`0x118`. The float at `0x11C` belongs to `0x54D PlatformRotating`: its own
`PlatformRotating_CopySettings` (OPD `0xCEB3E0`, also in `0x829`'s vtable) copies
`0x11C` as a float, then `0x120` as a word and `0x124` as a byte.
`PlatformProcedural` (`0x553`) instead converts `0x11C` as a reference in its
FixUp.

`gear_hazard_set_speed` calls `0x369478`, which stores its first number at
`0x11C` and its second at `0x160` (`0x829`'s own `Speed`).

```
class 0x201 PlatformBase : 0x47
{
-   [0x11C, float] Speed = "Used by the script function gear_hazard_set_speed.";
}

class 0x54D PlatformRotating : 0x201
{
+   [0x11C, float] Speed = "First number of the script function gear_hazard_set_speed.";
    [0x120, bool32] Unk = "";
    ...
}
```

`0x553 PlatformProcedural`'s `[0x11C, Volume]` stays.

## 5. `PathFollower` (`0x24C`) at `0x54A` (error `misaligned`)

The game reads `0x54A` as a byte: `PathFollower_Init` loads it with `lbz`, tests
it against 0 and chooses between two float constants. The floats are at
`0x54C` (`lfs`, passed as an argument in `PathFollower_v8`) and at `0x550`
(`lfs`, squared and compared to a squared distance in `PathFollower_v8`, so it
is a distance).

```
-   [0x54A, float] Far draw distance = "";
+   [0x54A, bool] = "";
+   [0x54C, float] = "";
+   [0x550, float] Far draw distance = "";
```

Attaching the name `Far draw distance` to `0x550` is a guess from the distance
comparison. Check it in game before upstreaming. Other bytes read by the class
and missing from the file: `0x544`, `0x545` and `0x54B`.

The lint's `possible-bool32` warning on `[0x547, bool] Moby flag` is wrong
here: `PathFollower_Init` and `PathFollower_v11` read `0x547` with `lbz`, so it
really is a byte.

## 6. `possible-bool32` warnings: no change

The lint guesses that a lone `bool` on the last byte of a 4-byte word may be
the low byte of a `bool32`. The class methods in the EBOOT settle most of
these warnings:

| Class | Field | Game | Verdict |
| --- | --- | --- | --- |
| `0x24C PathFollower` | `0x547` | `lbz` in `PathFollower_Init` and `_v11` | A byte: `bool` is right. |
| `0x35E` | `0x53` | `lbz` in `CarSpawner_Update` and `_v14` | A byte: `bool` is right. |
| `0x55B ant_swarm` | `0x1D7` | `0x1D4` is a `u16` written by `Ant_swarm_55B_Init` (`sth`) | Not a `bool32`; `0x1D7` itself is not read by the class's methods. |
| `0x668` | `0x157` | Not read by the class's methods | Unresolved. |

For ACIT, the heuristic is wrong in the 3 cases the EBOOT can decide.

## Still to check in game

Breakpoints in the RPCS3 debugger will confirm:

- ~~The three arrays and `Class_SizeOf`~~: verified 2026-12-11 (`docs/procedures/acit-class-table.md`).
- `0x2BA648` writing `0xD28` when a level calls `npc_vorselon_set_visible`.
- The meaning of `0x54A`, `0x54C` and `0x550` in a level with a path follower.
