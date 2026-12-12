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
| the same, converted with `fctiwz` (stored, reloaded) into a GPR | `s32` |
| `tolua_toboolean` / `tolua_tostring` / `tolua_tovalue` result | `bool` / `char*` / `s32` (a `lua_Object`: a stack index) |
| the `tolua_tousertype` pointer itself | `<type>*` |
| words loaded through that pointer, over one or more GPRs | `<type>` by value |
| the address of a frame slot holding an argument (tolua++ in/out parameters, pushed back afterwards) | `<type>*` |
| `L` (the glue's r3) | `void* L` |
| r3 = a frame buffer that is later copied and pushed as `<type>` | returns `<type>` (by value; hidden pointer in r3) |

The result pushed with `tolua_pushnumber` (from f1 or r3),
`tolua_pushboolean` or `tolua_pushusertype` gives the return type. A
signature is given only when every Lua argument reaches exactly one parameter
in order. Otherwise `report` says why.

The PPU compiler (ppu-gcc 13.2) passes and returns opaque 4-, 8- and 12-byte
structs exactly as the glues do (`lwz`; `ld`; `ld` and the upper half of the next
GPR; returned through a hidden pointer), so the opaque usertype structs below
call correctly.

Not read: see [Not covered yet](#not-covered-yet-second-pass).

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

Integer signedness is not checked: a number argument converted with `fctiwz`
is `s32`, and an integer result is assumed to be `s32` too.

## Not covered yet (second pass)

The first pass (2026-12-12, A Crack in Time 01.20) reads 1095 of the 1163
glues. Every glue is declared, so every script function can be called
through a Lua state. A native is declared with its signature only when the
glue shows it plainly. A **second pass is planned later in development**
(action plan, phase 6) for:

| Glues | Case | Today |
| ---: | --- | --- |
| 36 | The glue calls more than one function (besides the 5 `tolua.*` below): usertype `new` constructors (through the Lua allocator 0x50E6E8), defaults built by a call, some helpers | glue only |
| 12 | The native takes more than eight register arguments (the rest go on the stack) | native `unknown` |
| 11 | The glue does the work itself (no native) | glue only |
| 4 | r3 points into the glue's frame, but no copy of it is pushed | native `unknown` |
| (63 natives) | Read, but an argument is a usertype of unknown name, or similar | native `unknown`, reason in its `doc` |
| 5 | `tolua.*`, tolua++'s own library | glue only |

The pass also covers integer signedness, and an in-game check of a sample of
natives (an RPCS3 procedure in `docs/procedures/`).
