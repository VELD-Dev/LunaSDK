# Lua bindings (`tools/symbols/luabind.py`)

The game's scripts call C++ through **tolua++ 1.0.93**. This page explains how
the bindings are found, how a native's signature is read from its glue, and
what ends up in `decls/`.

## How the game binds its script functions

Generated registration functions (`tolua_<package>_open`) call
`tolua_function(L, "name", glue)` between `tolua_beginmodule` and
`tolua_endmodule`. A *glue* is a `lua_CFunction`. It:

1. reads its Lua arguments with `tolua_tousertype`, `tolua_tonumber`,
   `tolua_toboolean`, `tolua_tostring` or `tolua_tovalue` (the Lua index is in r4);
2. calls one *native* C++ function with plain C arguments;
3. pushes the results (`tolua_pushnumber`, `tolua_pushboolean`,
   `tolua_copy` + `tolua_pushusertype_and_takeownership`, `tolua_pushvalue`).

A name registered twice is a C++ overload. The later glue checks its
argument types (`tolua_isusertype`, `tolua_isboolean` …) and, when they don't
match, calls the earlier glue. tolua++ binds a C++ function under its own name,
so the Lua name is most likely also the native's C++ name. Usertype names
(`moby_handle`, `lua_vector` …) come from the glues' strings, and are the
game's C++ type names.

In A Crack in Time (NPUA80966 01.20), five registration functions make 1163
registrations (1010 distinct names), in the modules `_G`, `ProcGen`, `tolua`
and one table per usertype or config class.

## Reading a signature from a glue

`tools/symbols/ppcflow.py` follows the glue instruction by instruction, on
every path, with symbolic values: a `tolua_to*` result is "Lua argument *i*",
and a native's result is "the return value of call *n*". At the native call,
the PPC64 lv2 ABI gives the parameters:

| What the glue passes | Parameter |
| --- | --- |
| `tolua_tonumber` result in `f<k>` (also uses a GPR slot) | `float` |
| the same, converted into its GPR slot (even if `f<k>` still holds it: `tolua_tonumber` returns in f1) | an integer, see below |
| `tolua_toboolean` / `tolua_tostring` / `tolua_tovalue` result | `bool` / `char*` / `s32` (a `lua_Object`: a stack index) |
| the `tolua_tousertype` pointer itself | `<type>*` |
| words loaded through that pointer, over one or more GPRs | `<type>` by value |
| the address of a frame slot holding an argument (tolua++ in/out parameters, pushed back afterwards) | `<type>*` |
| `L` (the glue's r3) | `void* L` |
| r3 = a frame buffer that is later copied and pushed as `<type>` | returns `<type>` (by value; hidden pointer in r3) |
| r3 = the object a call just allocated (`(L, 0, 0, size)`), pushed afterwards with `tolua_pushusertype_and_takeownership` | `<type>* self`: a constructor (`<type>.new`) |

Past r10 (and f13) parameters are in the glue's frame at `48 + 8*i(r1)`
(parameter doubleword *i*, r3 being 0; a float in the low word, `stfs`),
where the reader finds them too.

A usertype's name comes from the "Invalid `<type>` parameter." message of
its null check. The compiler merges identical error tails, so one error
block can serve several arguments: each argument gets the message of the
block its own null check branches to (target or fall-through).

**Integer types** come from the outermost conversion the glue applies:

| Conversion | Type |
| --- | --- |
| `fctiwz` (possibly then `extsw`) | `s32` |
| `fctidz`, then `clrldi …,32` (how compilers convert to unsigned) | `u32` |
| `lbz` / `lhz` / `lha` of the converted word | `u8` / `u16` / `s16` |
| result: `extsw` / `clrldi 32` / `clrldi 48` / `clrldi 56` before `fcfid` | `s32` / `u32` / `u16` / `u8` |

A 4-byte struct is passed in the low word of its GPR (`lwz`), an 8-byte one
in the whole GPR (`ld`), a larger one from the high end of consecutive GPRs:
a register only belongs to a by-value struct if it holds the struct's next
8 bytes (a leftover load in the following register is not part of it).

The result pushed with `tolua_pushnumber` (from f1 or r3),
`tolua_pushboolean` or `tolua_pushusertype` gives the return type. A
signature is given only when every Lua argument reaches exactly one parameter
in order. Otherwise `report` says why.

The PPU compiler (ppu-gcc 13.2) passes and returns opaque 4-, 8- and 12-byte
structs exactly as the glues do (`lwz`; `ld`; `ld` and the upper half of the next
GPR; returned through a hidden pointer), so the opaque usertype structs below
call correctly.

Not read: see [Still not read](#still-not-read).

## What `decls` writes

```sh
python3 tools/symbols/luabind.py report --game acit --symbols symbols/acit/NPUA80966-01.20.yaml --elf EBOOT.elf -o luabind.json
python3 tools/symbols/luabind.py decls  --game acit --symbols symbols/acit/NPUA80966-01.20.yaml --elf EBOOT.elf [--check]
```

- **`types.yaml`**: each usertype passed or returned by value, as an opaque
  struct of the size the glues copy (`moby_handle` 4, `pod_handle` and
  `event_handle` 8, `lua_vector` 12 …). Its contents are not declared.
- **`functions.yaml`**: each native, status `named`, named
  `Lua_<module>_<name>`, with `_<k>` for overload *k* in registration order,
  and `lua: <module>.<name>`. Parameters are `arg<i>` for Lua argument *i*:
  the real names are not in the binary. The `Lua_` prefix keeps them apart from
  other functions. The exact Lua name is the `lua` field, which Phase 6 uses to
  make `Lua::<name>(...)` overload sets.
- **Glues**: every glue, status `named`, as `Lua_glue_<module>_<name>[_<k>]`
  with `lua` and `glue: true`, signature `s32 (void* L)`. A glue is a
  `lua_CFunction`, so this signature is certain. Push the arguments on `L`,
  call the glue, and read its results (the return value is how many). This
  covers every script function, including those whose native is not
  declared. Headergen gives them `kLuaGlue = true`.
- If the signature could not be read, the native is declared `unknown`
  (`sub_<HEX>`, `signature: raw`), still with its `lua` name.
- **Symbol file**: each native's `.opd` descriptor, code, TOC, first
  instruction and signature.
- Not declared: `tolua.*` (tolua++'s own library), and a native that several
  Lua names share (`lua_vector.new` and `pfx_node_handle.new` both reach
  0x50E6E8, a Lua allocator).

`decls` never changes an existing entry: a native already in the symbol file
is skipped. `--check` reports what it would add.

`decls` also updates what an earlier version declared: a native it left
`unknown` ("signature not read") whose signature is now read is renamed
`Lua_<name>` (decls and symbol file, status `named`), and a native whose
signature now differs only in number types (integer width, signedness,
integer instead of float) gets the new signature, with a note in its
evidence. Nothing else in an existing entry changes.

## Second pass (2026-12-13)

The second pass reads 1135 of the 1163 glues (the first: 1095):

| Change | Natives |
| --- | ---: |
| Usertype names through shared error blocks | 46 named (were `unknown`) |
| Parameters on the stack (more than 8 GPR slots); 12-byte struct in r3:r4 | 12 named (were `unknown`) |
| Constructors (`<type>.new`): `<type>* self` and the arguments | 27 added, and 16 `*Config` types (sizes from the allocation) |
| Integer width and signedness | 139 signatures |
| Integer parameters the first pass read as `float` (the argument was still in f1) | 24 signatures |

Checked by hand in the EBOOT: `Lua_glue_space_match_aphelions` (merged
error block), `Lua_glue_queue_cannon_spawn` / `0x27DD54` (two types, two
blocks), `Lua_glue_help`, `Lua_glue_ProcGen_spawn_moving` and
`Lua_glue_patch_set_f32v16` (stack parameters, after a hidden result
pointer), `Lua_glue_camera_shake_1` (12-byte struct, leftover load in r5),
`Lua_glue_store_table` (`fctidz`→`u32`, `lbz`→`u8`, the argument left in f1),
`Lua_glue_get_challenge_successes` and `Lua_glue_moby_handle_new`. The
mod's compiler passes stack parameters and 12-byte structs the same way
(sdk.md, "Types across the boundary").

The in-game check of a sample is `docs/procedures/acit-lua-second-pass.md`.

## Still not read

| Glues | Case | Today |
| ---: | --- | --- |
| 11 | `<type>..eq`: the glue compares the two handles itself (no native) | glue only |
| 3 | Constructors written inline (`lua_vector.new`, `pfx_node_handle.new`): the glue allocates and stores the fields | glue only |
| 5 | The glue calls a helper besides its native (`enemy_set_patrol_path`, `was_damaged`, `unset_event`, `prompt_set_debug_text`...) | glue only |
| 4 | r3 points into the glue's frame, but no copy of it is pushed (`FixTimeGameConfig.GetValueForLevel`, `queue_cannon_spawn`, `queue_spinner_sprinter`) | native `unknown` |
| 1 | `patch_get_lua_vector` overload 1: its usertype argument is neither checked nor named | native `unknown` |
| 5 | `tolua.*`, tolua++'s own library | glue only |

Every one of them can still be called through its glue (`Lua_glue_*`).
