# The C++ SDK

What a mod includes and calls (phase 6). One header, `<luna/luna.h>`,
plus the generated game declarations (`<luna/games/acit/functions.h>`,
`classes.h`, ...). `luna_add_mod` (sdk/cmake/LunaMod.cmake) compiles the
SDK runtime (`sdk/src/runtime.cpp`) into every mod.

```cpp
#include <luna/luna.h>
#include <luna/games/acit/functions.h>
using namespace Luna::Games::ACIT::Functions;

void Luna::OnLoad() { Luna::Log("loaded"); }
```

Game functions are always named by their generated descriptor
(`Class_SizeOf`, `Hero_Get`, ...). The loader finds the descriptor's name
in the running game's symbol table: no address appears in a mod.

## Lifetime

The runtime's `module_start` keeps the loader's API, installs every hook
the mod declared (`LUNA_HOOK`, `LUNA_PREFIX`, `LUNA_POSTFIX`), then calls
`Luna::OnLoad()` if the mod defines it. A hook the loader refuses (for
example, no stub: run `luna sync`) is logged with the reason; the mod's
other hooks still work. `module_start`, `module_stop` and `OnLoad` are
weak: a mod written against the C API (`loader_api.h`) defines its own
`module_start` and gets none of this.

Static constructors do not run in a mod. Globals with constant
initializers are fine; anything else goes in `OnLoad`.

## Calling a game function

```cpp
auto hero = Luna::Call<Hero_Get>(0u);   // Ptr32<IGGGameObjectUpdateSettings>
```

The arguments have the descriptor's `Signature` types. A hookable function
runs through its hooks, the calling mod's included. The address is resolved
on the first call and cached. If the name cannot be resolved (the loader
logs why), the call returns a zero value.

## Hooks

Three kinds, after Harmony. Each declares the hooked function's parameters,
with the types of its `Signature` (a mismatch is a compile error). Only
functions with `kHookable = true` can be hooked.

```cpp
// Wraps every call. original(...) runs the rest of the chain (the next
// mods' hooks, then the game function) with the given arguments.
LUNA_HOOK(Class_SizeOf, std::uint32_t, (std::uint32_t c)) {
    return original(c);
}

// Before the call. Parameters taken by non-const reference are passed on
// changed. Luna::Skip(value) (Luna::Skip() for void) does not run the game
// function; the next mods' prefixes still run.
LUNA_PREFIX(Hero_Get, (std::uint32_t player)) {
    if (player != 0) return Luna::Skip(Luna::Ptr32<IGGGameObjectUpdateSettings>{});
    return Luna::Continue;
}

// After the call. The optional last macro argument names the result, which
// the body may change.
LUNA_POSTFIX(Class_SizeOf, (std::uint32_t c), std::uint32_t& result) {
    if (c == 0x7FFF0001) result += 1;
}
```

`LUNA_HOOK_PRIO`, `LUNA_PREFIX_PRIO` and `LUNA_POSTFIX_PRIO` take a priority
after the function (default 0; lower runs first, docs/hooks.md).

A `LUNA_HOOK` body that does not call `original` replaces the call: the
next mods' hooks and the game function do not run (its postfixes still
do). Calling `original` more than once runs the rest only the first time;
the later calls return the first result.

The build reads each mod's hook targets from the ELF (`.luna.hooks`) into
`mod.json` (`hooks`, docs/mod-manifest.md): `luna install` adds their stubs
to the RPCS3 patch.

## Types across the boundary

Integers, enums, `bool`, `float`/`double` and the 4-byte Luna wrappers
(`Ptr32`, `Handle`, `Id`, `RefList`) can be arguments and results. The
wrappers cross as 32-bit words; the SDK converts them. Up to 8 arguments,
13 of them floating-point; no stack arguments, no variadic functions.

Argument *i* is in GPR `r3+i` if it is an integer, else in the next free
FPR. A float argument also uses up a GPR position: this is what the mod's
compiler (ppu-g++, 64-bit ELFv1) does, checked with
`void g(u32, float, u32, double, u32)` (the integers land in r3, r5, r7).
**Not yet checked against the game's code** for a function with a float
before an integer; none of the current hook or call tests has one.

## Files

| File | Role |
|---|---|
| `sdk/include/luna/luna.h` | the API: `Call`, the hook macros, `Log`, `OnLoad` |
| `sdk/src/runtime.cpp` | `module_start`, hook registration, `Log`, name resolution |
| `sdk/prx/prx.ld` | `.luna.hookreg` (hook records, between `__luna_hookreg_start` and `__luna_hookreg_end`) |
| `tests/ingame/sdk/smoke.cpp` | build check of every macro (not an example mod) |
