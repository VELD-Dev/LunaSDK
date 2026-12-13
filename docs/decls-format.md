# `decls/`: declarations not covered by the .fields

Status: **settled** (phase 2, reviewed 2026-12-11). Read by
`tools/headergen` (headers) and `tools/declslint` (lint).

Rule 9 splits the game headers between two sources:

- class fields come from ReLunacy's `.fields`;
- everything else comes from `decls/<game>/`: functions, other types and
  globals.

Declarations are **version-independent**: they hold names, types and
documentation, never an address. Addresses are in
`symbols/<game>/<titleid>-<version>.yaml`, one file per game version, matched
by name.

| File | Holds |
| --- | --- |
| `decls/<game>/functions.yaml` | Functions: name, signature, documentation |
| `decls/<game>/globals.yaml` | Global variables: name, type |
| `decls/<game>/types.yaml` | Enums and structs missing from the `.fields`, skeletons of undocumented classes, vtables (phase 3) |

All three are YAML, and each starts with `game: <game>`, the directory name.

## Status

Every declaration has a `status`. It is about the **declaration**: its name,
signature and meaning. Each `symbols/` entry has its own status, about its
**address** in one version.

| Status | Meaning | In the SDK |
| --- | --- | --- |
| `verified` | Name, signature and behaviour checked in game. `evidence` says how and when. | Public API |
| `named` | Name and signature from static analysis, not checked in game. `evidence` says how they were found. | Public API, with a compile-time warning (`LUNA_ALLOW_NAMED` silences it) |
| `unknown` | Not understood. Generated name `sub_<code address in the pilot version>`, raw signature. | `Luna::Unsafe` only |

`evidence` is required for `verified` and `named`. A `verified` declaration
needs a `verified` address in at least one version.

## Types in declarations

Signatures, globals and struct fields use the `.fields` type names where they
exist, plus a few more:

| Type | C++ | Notes |
| --- | --- | --- |
| `void` | `void` | Return type only |
| `u8` `u16` `u32` `u64` `s8` `s16` `s32` `s64` | `std::uint8_t` … `std::int64_t` | |
| `float` `double` | `float` `double` | |
| `bool` | `bool` | In a signature (returned in a register) |
| `char` | `char` | A character; `char*` is a C string (game pointer) |
| `bool8` `bool32` | `std::uint8_t` `std::uint32_t` | In memory: a 1- or 4-byte flag, as in the `.fields` |
| `T*` | `Luna::Ptr32<T>` | A game pointer, always 4 bytes. `T` is any type here, a `types.yaml` type, or a class as `<Name>Settings` |
| `T[N]` | `T[N]` | Fixed array; `N` decimal or hex |
| enum or struct name | generated type | From `types.yaml` or the `.fields` |

A name that is not one of these is an error.

## `functions.yaml`

```yaml
functions:
  - name: Class_SizeOf            # C++ identifier; must match a symbols/ entry (kind: function)
    status: verified              # verified | named | unknown
    signature: "u32 (u32 classNumber)"
    hookable: true                # default false; every function is callable
    doc: "Size in bytes of an object of class `classNumber` ..."
    evidence: "2026-12-11, RPCS3 debugger: ..."
    aliases: [sub_3DF54C]         # optional: old names kept compiling (deprecated)

  - name: LiftOff                 # a function of a class (example, not a real declaration)
    class: AphelionShipHero       # a ClassNumber name (classes.h)
    status: named
    signature: "void (AphelionShipHeroSettings* self, float height)"
    doc: "..."
    evidence: "..."
```

- **Calling and hooking.** Every declared function can be **called** by a
  mod, including from inside a hook on another function: a hook on
  `Hero::Jump` can call `AphelionShipHero::LiftOff`. `hookable: true` means
  it can also be **hooked**, which needs more from the symbol files (see the
  lint). A call goes to the game's entry point, so it runs the hooks other mods
  put on that function. Inside a hook, `original(...)` is the way to skip the
  hooks and run the game's code (phases 5 and 6).
- **`class`** puts the function in a namespace named after the class
  (`Functions::AphelionShipHero::LiftOff`), and its symbol name becomes
  `AphelionShipHero::LiftOff` in the symbol files. The object comes first, as
  a pointer named `self`. Its type is whatever the game passes (a settings
  struct, a moby once phase 3 declares it, or `void*`), so it is written out,
  not implied. Classes missing from the `.fields` get their name with the
  phase 3 skeletons.

- **`signature`** is `RETURN (TYPE NAME, ...)`, with types from the table
  above. Parameter names are required, except for `void ()`.
- **`unknown`** functions use `signature: raw`. That means up to eight
  integer arguments (`r3`–`r10`, as `u64`) and thirteen float arguments
  (`f1`–`f13`, as `double`), returning `u64`.
- **`slot`** (optional) makes the function a vtable entry: the slot
  number it fills, and in `classes` the numbers of the classes whose vtable
  holds it in that slot without inheriting it from their parent. See
  [Vtables](#vtables). A slot function never also has `class`.

  ```yaml
  - { name: sub_527E6C, status: unknown, signature: raw, slot: 6, classes: [0x337] }
  ```
- **`lua`** (optional) is the exact name under which the game's Lua scripts
  call the function, as tolua++ registers it (`module.name` inside a module,
  `class..op` for an operator). The function is that binding's native: Lua
  calls it with the arguments shown. One Lua name can have several natives
  (C++ overloads); headergen gives each a `kLuaName`. With **`glue: true`**
  the function is the binding's glue instead (a `lua_CFunction`,
  `s32 (void* L)`, `kLuaGlue`). These entries come from
  `tools/symbols/luabind.py decls`: see [luabind.md](luabind.md).

  ```yaml
  - name: Lua_on_enter_1
    status: named
    lua: on_enter
    signature: "event_handle (moby_handle arg1, volume_handle arg2, s32* arg3)"
  ```
- **Promotion.** When an `unknown` function gets a real name, its old
  `sub_…` name moves to `aliases`. Mods that used it still compile, with a
  deprecation warning.

## `globals.yaml`

```yaml
globals:
  - name: ClassTable_Sizes        # must match a symbols/ entry (kind: global)
    status: verified
    type: "u32[0x8BF]"
    doc: "..."
    evidence: "..."
```

## `types.yaml`

```yaml
enums:
  - name: MenuState
    status: named
    size: 4                       # 1, 2 or 4 bytes
    flags: false                  # true: bit flags (LUNA_FLAGS)
    entries: { Closed: 0, Open: 1 }
    doc: "..."
    evidence: "..."

structs:
  - name: CameraState
    status: named
    size: 0x40                    # sizeof, checked by static_assert
    fields:
      - { offset: 0x0, type: float, name: fov, doc: "..." }
      - { offset: 0x4, type: "Moby*", name: target }
    doc: "..."
    evidence: "..."
```

- Struct fields use the same layout rules as the `.fields` classes: explicit
  padding, `static_assert(offsetof)` on each field, and no field that is
  misaligned or overlapping (an error here, since `decls/` is ours to fix).
- Names must not clash with `.fields` classes and enums.

### Skeletons of undocumented classes

```yaml
classes:
  - { number: 0x1FD, status: unknown, parent: 0x47, size: 0x160 }
```

One entry per class of the game's class table that has no `.fields` entry
(phase 3). Its name is generated, `Class_0x1FD`, and its struct
`Class_0x1FDSettings`: the parent as base class, then the rest of `size` as one
opaque array `unk`. Number, parent and size come from the class table of the
pilot version (`symbols/<game>/<version>-classes.csv`), which is why the
status is `unknown`: nothing about the class is understood yet. A name is
given only once proven (for example from the game's own debug strings), with
`evidence`; once ReLunacy documents the class, the `.fields` take over and the
skeleton is removed. A `.fields` class whose parent is a skeleton inherits
from it.

### Vtables

```yaml
vtables:
  - { class: 0x337, status: named, slots: 58, evidence: "Slot count measured in the EBOOT ..." }
  - class: 0x47
    status: named
    slots: 58
    names: { 6: Update }
    doc: "Vtable of MobyBaseUpdate (class 0x47). Slot 6 is Update, ..."
    evidence: "... RPCS3 debugger (docs/procedures/acit-phase3-symbols.md, step 4) ..."
```

A named slot can also have a **signature**, the object first as `self`
(a pointer to the class's own settings struct):

```yaml
  - class: 0x47
    names: { 6: Update }
    signatures: { 6: "void (MobyBaseUpdateSettings* self)" }
```

The slot then becomes a member function of the class (and, through C++
inheritance, of its children), declared in `classes.h` and defined in
`members.h` (see [sdk.md](sdk.md), "Member functions"). It carries the
vtable entry's status (`LUNA_NAMED` when named). A signature may only use
types `classes.h` can name (built-in types, `.fields` enums, class structs);
the generator refuses a member whose name is already a field or constant of
the class.

Functions with **`class`** whose `self` is `<Class>Settings*` also become
members of that class; the others stay `Functions::<Class>::<Name>` only,
with a comment in the class saying why.

One entry per class with a vtable (`.fields` classes and skeletons). `slots`
is its number of entries; `doc` is optional (default "Vtable of class
0x…"). In `classes.h` each class gets `kVtableSlots`, and a class that names
a slot gets `kSlot<Name>` (inherited by its children). `names` names slots, on the class that introduces
them (the first class in the chain whose vtable is that long); a slot without
a name is `slot_N`. A child's vtable starts with all of its parent's slots,
so `slots` never decreases down the hierarchy (lint).

Which function fills a slot is in `functions.yaml` (`slot`, `classes`); a
class that lists no function for a slot inherits its parent's. All three
(vtables, slot functions, their symbol entries with signatures) are appended
by `tools/symbols/skeletons.py vtables --game <game> --symbols <file> --elf
<EBOOT.elf>`, which never modifies existing entries and reports any that
disagree with the EBOOT (`--check` for a dry run). Their symbol entries have
status `named`: the address comes from static analysis.

**How the slot count is measured** (A Crack in Time, 2026-12-12). A vtable
is the class table's vtable address; each entry is the 4-byte address of an
`.opd` descriptor. Entries are read until the first word that is not one
(always a zero word in ACIT: vtables are separated by two zero words). Two
corrections, both from evidence in the EBOOT:

- a parent has at most as many slots as its shortest child (two cases:
  `0x207` and `0x3ED` are followed by data that the zero rule took for one
  more slot);
- a last entry that code references directly and that is followed by a zero
  word is the first `{function, 0}` pair of a table of member-function
  pointers, not a slot (31 leaf classes; checked on `0xC24B78`, which code
  indexes in 8-byte steps).

A reference into the middle of a vtable is not a cut: the one case
(`0xC50008`, class `0x764`) is a word of a table of small integers.

C++ cannot use these slots as `virtual` functions (the game's entries are
4-byte, the mod compiler's are 8-byte). How mods call and override them is
phase 6 and 10 of the plan: members that read the object's own game vtable.

## `symbols/` entries

The pilot symbol file gains two kinds. Phase 3 adds `signature`.

```yaml
  - name: Class_SizeOf
    kind: function
    opd: 0x00CF4EB0         # function descriptor {code, toc}: what a hook replaces
    code: 0x003DF54C
    toc: 0x00D34770
    first_insn: 0xF821FF81  # checked before hooking
    signature: "F821FF81 7C0802A6 48000001/FC000003 ..."   # optional, see below
    status: verified        # the address, in this version
    evidence: "..."
    verified: "..."         # when status is verified: date and check
  - name: ClassTable_Sizes
    kind: global
    address: 0x00EDD73C
    status: verified
    verified: "..."
```

`signature` finds the function again in another version of the game. It is a
list of instruction words from `code`: a plain word must match exactly, a
`VALUE/MASK` word matches when `insn & MASK == VALUE`. The masks hide what
moves between builds: branch offsets, TOC-relative displacements and absolute
address halves. `tools/symbols/lunasym.py` checks a symbol file against the
EBOOT it names (OPD words, `first_insn`, signature unique) and writes the
shortest unique signature of each function (`sign`); `find` searches another
EBOOT for one. The EBOOT stays outside the repository.

## What headergen generates

All headers live under `sdk/include/luna/games/<game>/`.

| Header | Holds |
| --- | --- |
| `classes.h` | `.fields` classes and enums, skeletons, and each class's vtable size (`kVtableSlots`) |
| `types.h` | `types.yaml` enums and structs, in the same style as `classes.h` |
| `functions.h` | One descriptor per `verified` / `named` function |
| `globals.h` | One descriptor per `verified` / `named` global |
| `unsafe.h` | The same for `unknown` declarations (slot functions also get `kSlot` and `kClasses`), in `Luna::Unsafe::Games::<GAME>`. Included only by mods that opt in |
| `lua.h` | `Lua::<name>(...)` wrappers of the verified and named natives (`lua` set, `glue` false), under their Lua names, modules as namespaces, one overload per parameter list; skipped natives are listed at its end with the reason (docs/sdk.md, "Lua functions") |

A function descriptor holds the name, status and signature as a type. It holds
**no address**: the loader resolves the name in the running game's symbol file
(phase 4). Hooks and calls (phases 5–6) both take a descriptor, so a wrong
hook signature or a wrong call fails at compile time. A function of a class
also has `kClass`; a function that is not hookable says so in its comment and
has `kHookable = false`, which `LUNA_HOOK` will reject.

```cpp
namespace Luna::Games::ACIT::Functions {

/// Size in bytes of an object of class `classNumber`, ...
/// Status: verified (2026-12-11, RPCS3 debugger: ...).
struct Class_SizeOf {
    static constexpr const char* kName = "Class_SizeOf";
    static constexpr Luna::Status kStatus = Luna::Status::Verified;
    static constexpr bool kHookable = true;
    using Signature = std::uint32_t(std::uint32_t classNumber);
};

/// Status: named (static analysis: ...).
struct LUNA_NAMED Class_IsA {
    static constexpr const char* kName = "Class_IsA";
    static constexpr Luna::Status kStatus = Luna::Status::Named;
    static constexpr bool kHookable = true;
    using Signature = bool(std::uint32_t classNumber, std::uint32_t ancestor);
};

}  // namespace Luna::Games::ACIT::Functions
```

`LUNA_NAMED` (`luna/decl.h`) expands to
`[[deprecated("named: not verified in game ...")]]`, unless `LUNA_ALLOW_NAMED`
is defined. Globals get the same kind of descriptor, with `using Type = ...`.
`unknown` functions have `using Signature = Luna::RawSignature;`.

Types in `types.h` carry their status in their comment only, not
`LUNA_NAMED`: a named struct used inside another would warn in the SDK's own
headers. The warning is on descriptors, which is where a mod touches the game.

`Signature` describes the function in the game's terms: every pointer is a
4-byte `Luna::Ptr32`, whether it points into the game or into a mod (decision
of 2026-12-11). There is one kind of pointer in game types, so pointers to
pointers and structs shared between the game and mods need no conversion.

How a call or hook crosses between the mod's own 8-byte C++ pointers and the
4-byte `Ptr32` is the SDK's job (phases 4 and 6), so `Ptr32` never needs
converting by hand.

## Lint (`tools/declslint`, phase 2)

For each game, and for each symbol file of that game:

- the files parse, and each entry has the fields its status requires;
- names are valid C++ identifiers, unique across functions, globals and types,
  and do not clash with `.fields` classes and enums;
- every type exists, and every signature parses;
- struct layouts are valid (alignment, overlap, size);
- every function has a `kind: function` entry with `opd`, `code` and `toc`
  in each symbol file, so a mod can call it in every version; a `hookable`
  one also needs `first_insn`;
- an `unknown` function's `sub_` name is its code address in a symbol file;
- a function of a class names a `ClassNumber` class and takes `self` first;
- every global has a `kind: global` entry with an `address` in each symbol
  file;
- every `verified` declaration has a `verified` address in at least one
  version.

Run it with `tools/declslint/declslint.py` (CMake target `declslint`); CTest
runs it as `declslint.acit`. Messages are `where: error: message [rule]`; the
rule names are listed in the script's help.

## Decisions (review of 2026-12-11)

1. Status is per declaration; symbol entries have their own, per address.
2. `named` descriptors warn (`LUNA_NAMED`) unless `LUNA_ALLOW_NAMED`.
3. Descriptors carry no address; the loader resolves them by name. Every
   declared function is callable by mods, not only hookable ones, including
   functions of other classes from inside a hook.
4. `T*` is always a 4-byte `Luna::Ptr32<T>`, mod pointers included.
5. The lint checks every symbol file of the game, so a declaration works in
   every supported version.

Added 2026-12-12 (phase 3):

6. Parents are C++ base classes; class functions will be members (phase 6),
   and supersede the `Functions::<Class>::<Name>(self, ...)` layout of
   decision 3 once calls exist.
7. Undocumented classes are skeletons named `Class_0xNNN`, body opaque.
8. Every vtable slot a class does not inherit is declared, as an `unknown`
   function until understood; a virtual is declared once, on the class that
   introduces its slot.

`Class_Construct` (`0x3DF5AC`) is left out: it dispatches to per-class
constructors through a jump table, and its full signature needs those
constructors first (phase 3). It stays undeclared until then (rule 2).
