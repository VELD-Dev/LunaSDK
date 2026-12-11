# `decls/`: declarations not covered by the .fields

Status: **draft for review** (phase 2). Nothing reads these files yet.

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
| `decls/<game>/types.yaml` | Enums and structs missing from the `.fields`; later, skeletons of undocumented classes (phase 3) |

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
    hookable: true                # default false
    doc: "Size in bytes of an object of class `classNumber` ..."
    evidence: "2026-12-11, RPCS3 debugger: ..."
    class: 0x187                  # optional: the .fields class this function belongs to
    aliases: [sub_3DF54C]         # optional: old names kept compiling (deprecated)
```

- **`signature`** is `RETURN (TYPE NAME, ...)`, with types from the table
  above. Parameter names are required, except for `void ()`.
- **`unknown`** functions use `signature: raw`. That means up to eight
  integer arguments (`r3`–`r10`, as `u64`) and thirteen float arguments
  (`f1`–`f13`, as `double`), returning `u64`.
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

## `symbols/` entries

The pilot symbol file gains two kinds. Its full format is settled in phase 3.

```yaml
  - name: Class_SizeOf
    kind: function
    opd: 0x00CF4EB0         # function descriptor {code, toc}: what a hook replaces
    code: 0x003DF54C
    toc: 0x00D34770
    first_insn: 0xF821FF81  # checked before hooking
    status: verified        # the address, in this version
    evidence: "..."
    verified: "..."         # when status is verified: date and check
  - name: ClassTable_Sizes
    kind: global
    address: 0x00EDD73C
    status: verified
    verified: "..."
```

## What headergen generates

All headers live under `sdk/include/luna/games/<game>/`.

| Header | Holds |
| --- | --- |
| `classes.h` | Already done: `.fields` classes and enums |
| `types.h` | `types.yaml` enums and structs, in the same style as `classes.h` |
| `functions.h` | One descriptor per `verified` / `named` function |
| `globals.h` | One descriptor per `verified` / `named` global |
| `unsafe.h` | The same for `unknown` declarations, in `Luna::Unsafe::Games::<GAME>`. Included only by mods that opt in |

A function descriptor holds the name, status and signature as a type. It holds
**no address**: the loader resolves the name in the running game's symbol file
(phase 4). `LUNA_HOOK` and calls (phases 4–6) take a descriptor, so a wrong
hook signature fails at compile time.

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

`LUNA_NAMED` expands to `[[deprecated("named: not verified in game")]]`,
unless `LUNA_ALLOW_NAMED` is defined. Globals get the same kind of descriptor,
with `using Type = ...`.

`Signature` describes the function in the game's terms. How a call or hook
crosses between the mod's 8-byte pointers and the game's 4-byte ones is
the loader's job (phases 4 and 6), so `Ptr32` never needs converting by hand.

## Lint (`tools/declslint`, phase 2)

For each game, and for each symbol file of that game:

- the files parse, and each entry has the fields its status requires;
- names are valid C++ identifiers, unique across functions, globals and types,
  and do not clash with `.fields` classes and enums;
- every type exists, and every signature parses;
- struct layouts are valid (alignment, overlap, size);
- every `hookable` function has a `kind: function` entry with `opd`, `code`
  and `first_insn` in each symbol file;
- every global has a `kind: global` entry with an `address` in each symbol
  file;
- every `verified` declaration has a `verified` address in at least one
  version.

## Open questions

1. **`Class_Construct` (`0x3DF5AC`) is left out.** It dispatches to a
   per-class constructor through a jump table, so its full signature (extra
   arguments, what it returns) needs a look at the constructors first. It
   stays undeclared until then, so rule 2 is not broken.
2. **Lint scope.** "Each symbol file" means every hookable function must be
   found in every supported version. That's strict, but it is what keeps
   mods working across versions. ACIT has one version so far.
