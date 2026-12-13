# headergen: SDK headers from the .fields and decls/

`tools/headergen/headergen.py` writes `sdk/include/luna/games/<game>/`:

| Header | From | Described in |
| --- | --- | --- |
| `classes.h` | the pinned ReLunacy `.fields` (rule 9: class fields come only from there) | this page |
| `members.h` | the definitions of the member functions classes.h declares (virtual slots, `Impl`, functions of a class); included at the end of functions.h | [sdk.md](sdk.md) |
| `classinfo.h` | the same layouts as classes.h, as data: each class's own fields (offset, size, kind, member name, `.fields` type), for the RE helpers (`luna/reflect.h`) | [sdk.md](sdk.md) |
| `types.h`, `functions.h`, `globals.h`, `unsafe.h` | `decls/<game>/` (`tools/headergen/declsgen.py`) | [decls-format.md](decls-format.md) |

The output is committed; CTest checks it is current. If `decls/` has errors,
nothing is written and the errors are printed (the same ones
`tools/declslint/declslint.py` reports).

```sh
tools/headergen/headergen.py            # regenerate every game
tools/headergen/headergen.py --check    # exit 1 if a committed header is stale
```

After bumping `external/relunacy` or changing `decls/`, regenerate and commit
the headers with the change. Never edit a generated header by hand.

Supported games: `acit` (A Crack in Time, namespace `Luna::Games::ACIT`).

## What is generated

- One `enum class` per `.fields` enum, with the declared size as the underlying
  type. `flags` enums also get `LUNA_FLAGS(E)` (`|`, `&`, `~`, `any`).
- `enum class ClassNumber`, which holds every declared class.
- One struct per class, `<Name>Settings`. It holds the class object's settings
  data at the game's offsets, plus:
  - `static constexpr std::uint32_t kClassNumber`;
  - its parent as C++ base class (single, non-virtual inheritance), and
    `using Parent = ...`; `Luna::Ptr32<Child>` converts to
    `Luna::Ptr32<Parent>` like a C++ pointer;
  - explicit tail padding, so that a child never reuses a parent's tail
    padding (the Itanium ABI allows it for a non-POD base);
  - `static_assert(offsetof(...))` on every member, and `sizeof` on the
    struct. `offsetof` on a class with a base is "conditionally supported";
    GCC and Clang support it for this kind of inheritance, and the header
    silences their `-Winvalid-offsetof` warning. A mod that uses `offsetof` on
    a class with a parent gets that warning in its own code (standard C++).

Until 2026-12-12 the parent was embedded as a first member `base`, to keep a
standard layout. It became a base class so that class functions can be
member functions inherited by children (plan, phase 6).

### Names

| Kind | Rule | Example |
| --- | --- | --- |
| Types | PascalCase; inner capitals are kept | `swamp flyer / wasp` → `SwampFlyerWasp`, `NPCBase` |
| Unnamed class | Class number | `Class_0x14ASettings` |
| Fields | camelCase; an all-caps first word is lowercased | `NPC id` → `npcId` |
| Unnamed field | Offset | `unk_0xD20` |
| Repeated field name in a class | Offset suffix | `visible_0xD28` |
| C++ keyword, or `base` | Trailing `_` | `delete_` |

### Types

| `.fields` | C++ |
| --- | --- |
| `u8` `u16` `u32` `s32` `float` | `std::uint8_t` … `float` |
| `bool` / `bool32` | `std::uint8_t` / `std::uint32_t` |
| `ref`, `Moby`, `Volume`, … | `Luna::Handle<Luna::Ref::Kind>` |
| `X list` | `Luna::RefList<Luna::Ref::Kind>` |
| `ptr X` | `Luna::Ptr32<void>` |
| `text` `sound` `effect` `mobyclass` | `Luna::TextId` … `Luna::MobyClassId` |
| enum name | the generated `enum class` |
| `runtime` | wrapped in `Luna::ReadOnly<T>` (no assignment) |

The wrappers are in `sdk/include/luna/types.h`. Every one of them is 4 bytes,
because the games use 4-byte pointers while ppu-gcc uses 8-byte ones. No member
of a game struct is a C++ pointer.

### Layout

- **Parent.** The parent struct is the first member, `base`. Inheritance is not
  used, so the layout does not depend on the compiler's base-class rules. If the
  parent is missing from the `.fields`, its bytes are padding, and a note says
  so.
- **Padding.** Gaps are explicit `std::uint8_t _pad_0xNN[n]`. The headers never
  use `#pragma pack`, so every member keeps its natural alignment.
- **Components.** A `component(size)` becomes a nested struct
  `Component_0xOFF` that holds the fields inside it, as ReLunacy groups them.
  - Member offsets in the nested struct are relative to the component. The
    comments give the absolute offset.
  - The component falls back to a raw byte array when its members do not fit
    its alignment.
- **Omitted fields.** A field is left out, with an `// Omitted [...]` comment
  giving the reason and the `.fields` line, when it:
  - is misaligned for its type;
  - overlaps a previous field;
  - lies in the parent's bytes (a retype or a repeat of an inherited field);
  - crosses a component's end.

  These are the cases fieldslint reports. Fixes go upstream to ReLunacy.
- **Size.** The struct's size is the last member's end, rounded up to the
  struct's alignment. The game's real class sizes (`symbols/acit/*-classes.csv`)
  are larger: the `.fields` do not know the tail.

In ACIT (ReLunacy 41abc8d), five fields are omitted:

- three parent retypes: `0x198` and `0x6B2` at `0xD24`, `0x553` at `0x11C`;
- the misaligned `0x24C` at `0x54A`;
- the repeat of `Range` in `0x35E` at `0xC`.

## Tests

| CTest | Checks |
| --- | --- |
| `host.test_headergen` | Names, layout and omissions on small `.fields`. The generated output compiles. The ACIT omissions are the lint's findings. The committed header is current. |
| `headergen.up_to_date` | `headergen.py --check` (registered when the submodule is checked out). |
| `host.headers_compile` | `tests/host/headers/include_all.cpp` with `-std=c++17 -fsyntax-only -Wall -Wextra -Werror`. It runs with host g++ in the host preset and with ppu-g++ in the ppu preset. |
