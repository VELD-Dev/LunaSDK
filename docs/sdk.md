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

## Starting a mod

Copy `sdk/template/` anywhere (or into `examples/<mod>/` here) and follow
its README: copy `CMakeUserPresets.json.example` to `CMakeUserPresets.json`
with `PS3DEV` and `LUNA_SDK` (this checkout; found on its own inside it),
change the GUID and name in its `CMakeLists.txt`, then open the folder in
CLion (profile `ppu-local`) or `cmake --preset ppu-local && cmake --build
--preset ppu-local`.
The target `<name>_install` installs the staged mod into RPCS3 (`luna
install`, which regenerates the patch with the mod's hook stubs). CI builds
the template as an outside project (`ppu.template_builds`).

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

## Reading a function's declaration

Every game function is a struct in `<luna/games/acit/functions.h>`
(namespace `Luna::Games::ACIT::Functions`). Hover over its name in the IDE:
the comment says what it does, how sure we are (`Status`), and ends with
**Use:** lines to copy. For `Hero_Get`:

```cpp
/// Use:
/// Luna::Ptr32<IGGGameObjectUpdate> r = Luna::Call<Hero_Get>(player);
/// LUNA_HOOK(Hero_Get, Luna::Ptr32<IGGGameObjectUpdate>, (std::uint32_t player)) { return original(player); }
/// LUNA_PREFIX(Hero_Get, (std::uint32_t player)) { return Luna::Continue; }
/// LUNA_POSTFIX(Hero_Get, (std::uint32_t player), Luna::Ptr32<IGGGameObjectUpdate>& result) { }
struct Hero_Get {
    static constexpr bool kHookable = true;
    using Signature = Luna::Ptr32<IGGGameObjectUpdate>(std::uint32_t player);
};
```

`Signature` is the C++ function type: **result type `(` parameters `)`**.
Here: takes one `std::uint32_t` named `player`, returns a
`Ptr32<IGGGameObjectUpdate>` (a 32-bit game pointer, see
[Game memory](#game-memory)). `void()` means no parameters and no result:
`Level_StartGameplay` is `void()`. The Use lines are generated from the
signature and compiled by a test (`host.usage_snippets`), so they are always
right; the hook lines are only there when `kHookable` is true.

## Calling a game function

`Luna::Call<Function>(arguments...)`: the arguments are the signature's
parameters, in order; the result is what the call expression returns.

```cpp
using namespace Luna::Games::ACIT;
using namespace Luna::Games::ACIT::Functions;

auto hero = Luna::Call<Hero_Get>(0);          // player 0; hero is a Ptr32<IGGGameObjectUpdate>
if (hero) Luna::Log("hero at %x", hero.address());

Luna::Call<Level_StartGameplay>();            // void(): no arguments, nothing returned
```

- Arguments are converted to the parameter types like a normal C++ call
  (`0` becomes `std::uint32_t`); a wrong count or an impossible conversion
  is a compile error.
- A pointer result (`Ptr32<T>`) can be null: test it before `->`.
- A hookable function runs through every mod's hooks, the caller's
  included.
- The address is resolved on the first call. If it cannot be (the loader
  logs why), the call does nothing and returns zero / null.

Every declared function can be called; class functions also have member
syntax ([Member functions](#member-functions)), Lua functions a `Lua::`
wrapper ([Lua functions](#lua-functions-acit)).

## Hooks

A hook runs your code when the **game** calls a function. Only functions
with `kHookable = true` can be hooked (each needs a stub in the RPCS3 patch);
in ACIT today: `Hero_Get`, `Level_StartGameplay`, `GameStates_Update`,
`Class_SizeOf`, `Class_VtableOf`, `Class_IsA`, `Class_RegisterAll`. For the
per-frame and level-load ones, prefer `LUNA_ON_FRAME()` and
`LUNA_ON_LEVEL_LOAD()` ([Game helpers](#game-helpers-and-events-acit)).

Three kinds, as in Harmony. All of them repeat the function's parameters
**in parentheses**, with the signature's types (a mismatch is a compile
error); the names are yours to choose. A function without parameters uses
`()`.

| Macro | Arguments | Body | Use it to |
| --- | --- | --- | --- |
| `LUNA_PREFIX(Fn, (params))` | function, its parameters | returns `Luna::Continue` (run the function) or `Luna::Skip(value)` (don't; `value` becomes the result; `Luna::Skip()` for a `void` function) | look at or change the arguments, or cancel the call |
| `LUNA_POSTFIX(Fn, (params), Ret& result)` | function, its parameters, then the result as a reference (omit it for a `void` function) | returns nothing; may change `result` | look at or change the result |
| `LUNA_HOOK(Fn, Ret, (params))` | function, its result type (`void` if none), its parameters | calls `original(args...)` to run the function, returns the result | wrap the call: before and after, conditionally, with other arguments |

```cpp
// Prefix: change an argument (take it by non-const reference), or cancel.
LUNA_PREFIX(Hero_Get, (std::uint32_t& player)) {
    if (player > 3) return Luna::Skip(Luna::Ptr32<IGGGameObjectUpdate>{});   // result: null
    player = 0;                                                                     // passed on changed
    return Luna::Continue;
}

// Postfix on a function with a result: the last argument names it.
LUNA_POSTFIX(Hero_Get, (std::uint32_t player), Luna::Ptr32<IGGGameObjectUpdate>& result) {
    if (!result) Luna::Log("no hero for player %u", player);
}

// Postfix on a void() function: empty parentheses, no result.
LUNA_POSTFIX(Level_StartGameplay, ()) {
    Luna::Log("level started");
}

// Hook: original(...) runs the rest (other mods' hooks, then the game).
LUNA_HOOK(Class_SizeOf, std::uint32_t, (std::uint32_t c)) {
    std::uint32_t size = original(c);
    return size;
}

// Hook on a void() function.
LUNA_HOOK(Level_StartGameplay, void, ()) {
    Luna::Log("before");
    original();
    Luna::Log("after");
}
```

Order when several mods hook the same function: the prefixes and
`LUNA_HOOK`s form one list, by priority (lower first, then load order),
then the game function, then the postfixes in the same order. A `LUNA_HOOK`
is a prefix whose `original(...)` runs the rest of that list and the game
function at once (docs/hooks.md). A prefix's `Skip` stops the game
function, not the next prefixes. A `LUNA_HOOK` body that does not call `original` replaces the
call: the next mods' hooks and the game function do not run (postfixes
still do). Calling `original` more than once runs the rest only the first
time; the later calls return the first result.

`LUNA_HOOK_PRIO`, `LUNA_PREFIX_PRIO` and `LUNA_POSTFIX_PRIO` take a priority
after the function (default 0; lower runs first, docs/hooks.md).

A `LUNA_HOOK` body that does not call `original` replaces the call: the
next mods' hooks and the game function do not run (its postfixes still
do). Calling `original` more than once runs the rest only the first time;
the later calls return the first result.

The build reads each mod's hook targets from the ELF (`.luna.hooks`) into
`mod.json` (`hooks`, docs/mod-manifest.md): `luna install` adds their stubs
to the RPCS3 patch.

## Game memory

`Ptr32<T>` is a game pointer: mods run in the game's process, so it is
used like a C++ pointer (`p->field`, `*p`, `p[i]`, `if (p)`).

```cpp
Level level = Luna::Global<Level_Current>();          // a reference to the global
auto sizes = Luna::GlobalPtr<ClassTable_Sizes>();     // null if it cannot be resolved
std::uint32_t handle = ...;
auto moby = Luna::Call<Moby_FromHandle>(Luna::AddressOf(handle));
```

`Luna::Global<G>()` resolves the global's name once (`globals.h`).
`Luna::AddressOf(x)` gives the game a pointer to an object of the mod, for
functions that take one. `Luna::GameInfo()` describes the running game
(title, version, EBOOT hash).

## Game helpers and events (ACIT)

`<luna/games/acit/game.h>`, written over the generated descriptors:

```cpp
using namespace Luna::Games::ACIT;
auto hero = Game::GetHero();          // hero's update object (Hero_Get(0)), or null; safe in every state
auto chr = Game::As<HeroHeroCharacter>(hero);   // checked cast; null if not one
Level level = Game::CurrentLevel();   // Level_GetCurrent
auto moby = Game::Resolve(handle);    // MobyInstance for a u32 handle; null once it is gone
float dt = Game::DeltaTime();         // game seconds this frame (scaled; 0 in pause)
float rt = Game::UnscaledDeltaTime(); // real seconds this frame, clamped to [1/60, 0.08] in a level

LUNA_ON_LEVEL_LOAD() { Luna::Log("level %d", int(Game::CurrentLevel())); }
LUNA_ON_FRAME() { /* once per frame */ }
LUNA_ON_STATE_CHANGE(from, to) { /* pause, menus, movies, level loads: see Game states */ }
```

`LUNA_ON_LEVEL_LOAD` is a postfix of `Level_StartGameplay` (verified): once
per level load, data loaded, before gameplay. `LUNA_ON_FRAME` is a postfix of
`GameStates_Update` that runs only for the main loop's call: once per
frame, in every state (menus, loading). Both are verified in RPCS3.
A mod may define several of each; they are separate hooks.

Resolve takes the handle a moby stores (`MobyInstance::handle`). Whether
the `Handle<Ref::Moby>` fields of class settings hold the same kind of
value is not established yet, so Resolve does not take them.

### Mobies, update objects and classes

Every object in a level is a **moby** (`MobyInstance`, types.h): the world
instance, with a handle. Its behaviour is a C++ object of the game, its
**update object** (`MobyInstance::settings`, at +0x40; it points back to
its moby at +0x14). The update object's **class** (a number at +4, e.g.
0xF7 Ratchet) decides its fields and its code (its vtable; `Update` runs
every frame). classes.h has one struct per class, named after the class
(`Ratchet`, `HeroHeroCharacter`), with the game's inheritance:

```
IGGGameObjectUpdate (0x6)        root: vtable, classNumber
  MobyBaseUpdate (0x47)          mobyInstance, playingSounds...
    PlayerBase (0x52E)
      HeroHeroBase (0xE5)
        HeroHeroCharacter (0xF6)
          Ratchet (0xF7)         the hero in most levels
```

`Game::GetHero()` is null until the game has created its players (boot, first
menus: it tests `Players_Instance` first, because `Hero_Get` itself crashes
then). It returns the hero's update object typed as the root class,
since the hero can be several classes. To use its fields, cast it with
`Game::As<T>`, which checks the object's real class against the game's
class table (like C#'s `as`; null if it is not a `T`):

```cpp
if (auto hero = Game::As<HeroHeroCharacter>(Game::GetHero())) {
    // hero is a Ptr32<HeroHeroCharacter>: Ratchet, or any other
    // HERO_HeroCharacter class
}
if (auto ratchet = Game::As<Ratchet>(Game::GetHero())) {
    Luna::Ptr32<HeroHeroCharacter> chr = ratchet;   // to a parent: no As needed
}
```

`Game::ClassOf(object)` gives the class number and
`Game::IsA(number, ancestor)` tests inheritance; `ClassNumber::Ratchet`
(classes.h) names the numbers. Many fields are still `unk_0x...` or padding:
what is known comes from the ReLunacy `.fields`.

To keep mod code short, alias the namespace, or name the classes you use:

```cpp
namespace acit = Luna::Games::ACIT;
using acit::Ratchet;
auto r = acit::Game::As<Ratchet>(acit::Game::GetHero());
```

### Frame time

The game keeps four clocks in `Game_Clocks` (global, type `GameClocks`),
advanced once per frame from the console timebase. `DeltaTime()` is the
game clock's step (`Game_Clocks.game.dt`): what almost all gameplay moves
by. It is 0 while paused and smaller under the time scale (Lua
`set_time_scale`) and the global slow-down. `UnscaledDeltaTime()` is the real
frame step (`Game_Clocks.frame.dt`), not affected by any of those.

- The frame step never goes below 1/60 s in a level: the level loader sets
  `Game_Clocks.minDt` to 1/60 (1/75 before the first level). Above 60 fps the
  game would run fast; the game also caps its frame rate at the display's
  refresh (see [acit-game-states.md](acit-game-states.md#frame-rate-cap)).
- There is no fixed physics step (no `fixedDeltaTime`): no fixed-step loop
  was found in the clock update or in the physics objects' updates.
- Per-object time effects (the Time Bomb's field) are not in `DeltaTime()`:
  they slow only the objects inside the field; where that factor lives is not
  known yet.
- `Game_Clocks` is `named` (static analysis):
  `docs/procedures/acit-frame-time.md` checks it in RPCS3.

### Game states

The game runs as a stack of **states** (`GameState`, types.h): `Gameplay`
while a level is played, `Menu` over it for the pause and every in-game menu
(the world is frozen, the level stays loaded), `Movie` for a movie,
`FrontEnd` for the main menu, and a few more. The table, the modules behind
each state and what is still unknown are in
[acit-game-states.md](acit-game-states.md).

```cpp
GameState s = Game::CurrentState();     // GameState::None before the first one
if (Game::InGameplay()) { ... }          // a level is played: no menu, no movie, no change pending
if (Game::InMenu() && Game::MenuScreen() == GameMenuScreen::Upgrades) { ... }
Game::OpenMenu(GameMenuScreen::Pause);   // as the Start button does; only from InGameplay()
Game::QuitToMainMenu();                  // unloads the level (Lua show_frontend)

LUNA_ON_STATE_CHANGE(from, to) {         // once per change, after that frame's update
    if (to == GameState::Menu) Luna::Log("menu %u", unsigned(Game::MenuScreen()));
}
```

`LUNA_ON_STATE_CHANGE` checks the state once per frame (a postfix of
`GameStates_Update`, like `LUNA_ON_FRAME`); its first call has
`from == GameState::None`. A state becomes current when the game starts the
switch; its modules start over the next frames.

Hook points (every one `hookable`):

| Function | Hook it to |
| --- | --- |
| `GameStates_Request(states, state)` | see or cancel any state change (`Luna::Skip()` in a prefix): block the pause, a movie, the menu |
| `GameMenu_SetScreen(screen)` | know which menu screen opens, or open another |
| `Game_PlayMovie(movie)` | skip movies (prefix returns `Luna::Skip()`) |
| `Movie_Finish()` | run code when a movie ends |
| `Game_RequestGameplay()`, `Game_GoToFrontEnd()` | back to play, to the main menu |

To change level, use `Lua::set_level` (it adds the game's per-planet logic),
not a raw state request.

### Frame stepping

The game keeps a debug mode in its clock update (`GameClockMode::FrameStep`):
the game clocks stand still, except while controller slot 0 holds **R3** (the
game runs) and for one frame each time **L3** is pressed. Nothing in the
game turns it on; `Game::SetFrameStepping(true)` does (it writes
`Game_Clocks.mode`):

```cpp
LUNA_ON_FRAME() {
    auto pad = Game::Controllers[0];
    if (pad->IsHeld(PadButton::L1 | PadButton::L2) && pad->IsPressed(PadButton::Down))
        Game::SetFrameStepping(!Game::IsFrameStepping());
}
```

It turns on only while the clocks run normally (`Running`) and off only from
`FrameStep`, so it never fights a movie (`Stopped`). Everything that moves
by `DeltaTime()` stops; menus, the camera and rendering keep running.

All of this is `named`: [procedures/acit-re-round2.md](procedures/acit-re-round2.md)
checks it in RPCS3.

### Frame rate

The words, as the game uses them (static analysis; `GameClocks_Tick`
0x66A524 runs once per frame):

| Term | Where | Meaning |
| --- | --- | --- |
| Real time | `Game_Clocks.real` | Wall-clock time measured each frame from the timebase. Never clamped. |
| Frame step | `Game_Clocks.frame.dt`, `UnscaledDeltaTime()` | Real time of the frame clamped to [`minDt`, `maxDt`]. |
| `minDt` | `Game_Clocks.minDt` | Step floor: a faster frame still counts as `minDt` (1/60 s in a level, 1/75 s at boot). With vsync on (in a level) the frame end also waits 0.9 × `minDt`. |
| `maxDt` | `Game_Clocks.maxDt` | Step ceiling (0.08 s): a slower frame counts as 0.08 s, so below 12.5 fps the game slows down instead of taking huge steps. |
| Game step | `Game_Clocks.game.dt`, `DeltaTime()` | Frame step × the clock mode (0 in movies and frame stepping, reduced in slow-down) × the game clock's scale (Lua `set_time_scale`). What gameplay integrates. |
| Game time | `Game_Clocks.game.time` | Sum of the game steps. |
| Frame period | `Display_FramePeriod` | The software limiter's period (0.016683 s), used only without vsync (display sync mode 0, not in a level). |
| Frame stepping | `GameClockMode::FrameStep` | Debug mode: game step 0 except while R3 is held or for one frame on L3 (above). |

Two limits hold the game at 60 fps
([acit-game-states.md](acit-game-states.md#frame-rate-cap)): the frame
pacing (in a level the vsync, plus a wait of 0.9 × `minDt`; elsewhere,
without vsync, the software limiter's period) and the step floor `minDt`.
Above 60 fps with a floor of 1/60 s, each frame still counts as 1/60 s and
the game runs fast. Mods can change both at runtime:

| Helper | Does |
| --- | --- |
| `Game::FramePeriod()` / `SetFramePeriod(s)` | The software limiter's period (not used in a level) |
| `Game::MinFrameStep()`, `MaxFrameStep()` / `SetFrameStepLimits(min, max)` | The step bounds (in a level `min` also sets the frame wait) |
| `Game::SetMaxFrameRate(fps)` | Both: period 1/`fps`, floor lowered to 1/`fps` if higher |

```cpp
LUNA_ON_LEVEL_LOAD() { Game::SetMaxFrameRate(120.0f); }
```

The game reloads these values from constants (display setup, boot, every
level load). The setters write the live value and those constants
(`Display_Period*`, `GameClocks_Boot*`, `GameClocks_Level*`, all declared in
`globals.h`), so a change lasts until a mod changes it again; calling it once
is enough. In a level the display's refresh still caps the frame rate: above
60 fps needs RPCS3 with its frame limit off and a higher vblank rate.
Raising `minDt` above the real frame time speeds the whole game up (every
frame counts for more than it lasted); raising `maxDt` keeps real speed
under lag at the cost of larger steps. Code that counts frames instead of
reading the step would run faster at a higher frame rate; none is known, but
it has not been searched for. Status `named`; steps 3.5–3.6 of
[procedures/acit-re-round2.md](procedures/acit-re-round2.md) check it.

### Controllers

The game rebuilds 4 controller slots every frame (`Pad_Slots`, *named*:
`docs/procedures/acit-pads.md` checks it). Slot 0 is most likely player 1.
`Game::Controllers[i]` is the slot's `Game::Controller`, or null for `i >= 4`:

```cpp
const Game::Controller* pad = Game::Controllers[0];
if (pad->IsPressed(PadButton::Cross)) { ... }                    // went down this frame
if (pad->IsHeld(PadButton::L1 | PadButton::R1)) { ... }          // both down now
float r2   = pad->ReadValue<float>(PadButton::R2);                // pressure, 0..1
Luna::Vec2 left  = pad->ReadValue<Luna::Vec2>(PadButton::L3);     // left stick, -1..1
Luna::Vec2 right = pad->ReadValue<Luna::Vec2>(Game::PadAxis::RightStick);
Luna::Vec4 tilt  = pad->ReadValue<Luna::Vec4>(Game::PadAxis::Motion);   // Sixaxis x, y, z, G
```

| Call | True when |
| --- | --- |
| `IsHeld(b)` | every button of `b` is down |
| `IsPressed(b)` | every button of `b` is down and one of them went down this frame (one frame only; for `L1 \| R1`, the frame the second goes down) |
| `IsReleased(b)` | every button of `b` was down last frame and one went up this frame |

`ReadValue<T>` takes `float`, `Luna::Vec2` or `Luna::Vec4` (anything else does
not compile). A pairing that has no value returns `T{}` (zeros):

| Argument | `float` | `Luna::Vec2` | `Luna::Vec4` |
| --- | --- | --- | --- |
| d-pad, face buttons, L1, R1, L2, R2 | pressure 0..1 (0 or 1 if the game did not turn pressure on) | zeros | zeros |
| `L3`, `R3` | 0 or 1 | that stick | zeros |
| `Select`, `Start` | 0 or 1 | zeros | zeros |
| `PadAxis::LeftStick` / `RightStick` | zeros | the stick | zeros |
| `PadAxis::Motion` | zeros | zeros | Sixaxis (zeros unless the game turned sensors on) |

Sticks go from -1 (left, up) to 1 (right, down). The same reads on a
`PadSlot` you hold are in `Game::Pad::` (`Pad::IsHeld(slot, b)`, ...), and
`pad->Slot()` gives the raw `PadSlot` (`types.h`).

## Menus (ACIT)

The menu itself is a Scaleform movie made in the ReLunacy UI editor
([ui-patches.md](ui-patches.md)). `<luna/games/acit/ui.h>` is the C++ behind
it. `examples/menu-example/` shows all of this in one mod.

**One mod for both.** Export the UI from ReLunacy **with the mod's guid** into
a folder of the project, and name it in `luna_add_mod`:

```cmake
luna_add_mod(my_mod
    GUID me.mymod
    ...
    UI menu                  # menu/mod.json and menu/ui/, as exported
    SOURCES src/main.cpp)
```

Only the `"ui"` block of `menu/mod.json` is used; the rest of the manifest
comes from CMake. `menu/ui/` is copied with its subfolders at each build,
without the editor's `*.bak*` files. The configuration stops if the export has
another guid, or if a file it names is missing.

**The movie calls C++.** `fscommand("Luna.<guid>.<name>", "a|b")` runs:

```cpp
#include <luna/games/acit/ui.h>
using namespace Luna::Games::ACIT;

LUNA_UI_COMMAND("buy", movie, args) {       // fscommand("Luna.me.mymod.buy", "wrench|3")
    Luna::Log("%s x%d", args[0], args.AsInt(1));
}
```

- The guid is always this mod's own. The name is letters, digits and `_`.
- `args` is the text split at each `|`: `Count()`, `args[i]` (text),
  `AsInt(i, fallback)`, `AsNumber`, `AsBool`. At most 16 arguments and 1023
  characters.
- It is a table hook: no `luna sync` needed. Several mods can have commands.

**C++ calls the movie.** `UI::Movie` works with full paths (`"_root.a.b"`);
`UI::Clip` is this mod's own clip, and its names are inside the clip:

```cpp
UI::Clip menu(movie, args[0]);              // a clip path sent by the movie
menu.Invoke("setBolts", 1200);              // calls the function setBolts(1200)
menu.Set("title", "SHOP");                  // a variable
bool open = menu.Get("isOpen").AsBool();
UI::Value v;
if (menu.InvokeResult(v, "getPrice", "wrench")) Luna::Log("%d", int(v.AsNumber()));
```

Arguments may be booleans, numbers, `const char*` and `nullptr`. `Invoke`
returns false if the function does not exist. A text read from a movie is
valid only until the next call to that movie: copy it to keep it.

**Without being asked.** `UI::FindClip("MainMenu")` is this mod's clip in a
screen that is loaded now, else empty; `UI::FindMovie` is the screen's whole
movie.

```cpp
LUNA_ON_FRAME() {
    if (UI::Clip menu = UI::FindClip("MainMenu")) menu.Invoke("setBolts", g_bolts);
}
```

**Rules**

- Never keep a `Movie`, a `Clip` or a text read from one: the game deletes
  its movies when the screen or the level changes. Find them again.
- Main thread only: a command, `LUNA_ON_FRAME`, `LUNA_ON_STATE_CHANGE`...
- The clip exists before its script has run. The movie tells when it is
  ready, with a command as the **last line** of its first frame's script, so
  that everything the script defines exists by then:

  ```actionscript
  fscommand("Luna.me.mymod.ready", String(this));
  ```

  The game makes a new movie each time it rebuilds the screen, and `ready`
  comes again: treat it as "new movie, send it everything".
- A menu that closes on Circle gives `_root.focus` back **one frame later**,
  or the game's own menu handles the same press (`close()` in the example).

## Reverse-engineering helpers (ACIT)

`<luna/games/acit/re.h>`, read-only (it never writes game memory), for every
mod, not only unsafe ones:

```cpp
using namespace Luna::Games::ACIT;
Re::Describe(0x337);   // class 0x337 SimplePathFollower: size 0x158, vtable 0xC45230
                       //   parent 0x47 MobyBaseUpdate ...
int n = Re::ForEach<SimplePathFollower>(
    [](Luna::Ptr32<SimplePathFollower> obj, Luna::Ptr32<MobyInstance> moby) { Re::Dump(obj); });
```

| Helper | What it gives | From |
|---|---|---|
| `ClassOf(obj)` | the class number of a class object | its `classNumber` field (+4) |
| `NameOf(n)` | the class's name in `ClassNumber` | classinfo.h (generated) |
| `SizeOf(n)`, `ParentOf(n)`, `IsA(n, ancestor)`, `ParentChain` | size and parents | the running game's class table (verified globals) |
| `VtableOf(n)` | the vtable address | `ClassTable_Vtables` (*named*: not yet checked in game) |
| `Describe(n)` | logs all of the above | |
| `ForEachMoby(f)` | every moby of the level: `f(moby, index)` | `Moby_Table` |
| `ForEachObject(n, f)`, `ForEach<T>(f)` | mobies whose update object is of class n or a subclass: `f(object, moby)`; returns the count | `Moby_Table` and the class table |
| `Dump(obj, label)` | logs the class, then every known field of each class of its chain, root first, with its value | classinfo.h |
| `Watch(obj, offset, size, label)` + `Poll()` | logs the 4-byte words of a range (up to 256 bytes) that changed since the last poll | a copy of the bytes |

A dump line reads `+0x44 u32 handle = 65538 (0x10002)`: offset in the
object, the type as the `.fields` spells it, the classes.h member name, the
value. Only the fields classes.h has are shown (the same omissions); bytes
no class names are left out: `Luna::Unsafe::Dump` or the RPCS3 memory
viewer show those.

Limits:

- **Live objects are mobies only.** The game keeps no known list of other
  class objects. `ForEachMoby` keeps the entries `0..lastIndex` whose update
  object is set and whose handle carries their index; whether a freed entry
  always fails that test is not established yet.
- **Watches poll.** Call `Poll()` from `LUNA_ON_FRAME`: the bytes are compared
  once per frame, so a change undone within the frame is missed, and the
  watch cannot tell who wrote. To find the writer, set a memory breakpoint in
  RPCS3 on the address the watch reports. The watched object must stay alive
  (a moby can be freed: check it with `Moby_FromHandle`). Construct the watch
  at run time (in `OnLoad` or a hook), not as a global's initializer: static
  constructors do not run in a mod.

The generic part (`<luna/reflect.h>`, `sdk/src/reflect.cpp`: field formatting,
dumps, watches on plain pointers) is game-independent and host-tested.

## Member functions

Game classes have member functions, generated from `decls/` (vtable slots
with a signature, functions declared with `class`):

```cpp
Luna::Ptr32<Ratchet> ratchet = ...;
ratchet->Update();                              // virtual: runs Ratchet's own slot 6
Luna::Ptr32<MobyBaseUpdate> base = ratchet;
base->Update();                                 // still Ratchet's, as in C++
Ratchet::Impl::Update(ratchet);         // Ratchet's implementation, explicitly
Ratchet::Super::Update(ratchet.get());  // the parent's implementation
```

- **Virtual members** read the object's own game vtable (its first word)
  and call the entry for their slot, as the game does. C++ `virtual` cannot
  be used: the game's vtables hold 4-byte pointers to `.opd` descriptors.
  A qualified call (`obj->MobyBaseUpdate::Update()`) is still
  virtual for the same reason; use `Impl` for one class's version.
- **`Impl`** holds a class's own implementations: its vtable from the class
  table (`ClassTable_Vtables`), whatever the object is. `Super` is the
  parent's `Impl` (the `Base::F()` of C++). Both take the object as
  `Ptr32<T>` or as a `T*` (`this` in a mod's subclass, phase 10).
- **Functions of a class** (`class` in `decls/`) are members when their
  `self` is that class's struct: `obj->F(args)` calls
  `Functions::<Class>::F(obj, args)`, so hooks on it run.
- Members of `named` declarations warn like their descriptors
  (`LUNA_NAMED`). The definitions are in `members.h`, which `functions.h`
  (and so `game.h`) includes: including `classes.h` alone declares them but
  cannot call them.
- Declared so far (ACIT): `Update` (slot 6, `MobyBaseUpdate` and all its
  children). Overriding a slot from a mod is phase 10 (`LUNA_OVERRIDE`).

## Lua functions (ACIT)

`<luna/games/acit/lua.h>` (generated from the decls `lua` key) calls the
C++ function behind a Lua script function, under its exact Lua name:

```cpp
using namespace Luna::Games::ACIT;
moby_handle hero = Lua::get_hero();
std::int32_t n = Lua::get_num_in_pod(pod);       // pod: a pod_handle
moby_handle m = Lua::pick_rand(pod);             // overloads: pick_rand(area_handle) too
```

Each wrapper is `Luna::Call` on the native's descriptor (`Functions::Lua_*`),
so a hook on the native sees it. A module function is `Lua::Module::name`
(`Lua::ProcGen::spawn_ammo_crate`), a usertype method
`Lua::pod_handle::name(...)`. A Lua name with several natives gets one C++
overload per parameter list. Not generated, listed at the end of the
header with the reason: two natives with the same parameters (call
`Functions::Lua_screen_out_1` / `_2`), names that are C++ keywords
(`delete`, `new`) and Lua operators (`lua_vector..add`). The glues
(the `lua_CFunction`s the Lua VM calls, `kLuaGlue`) are only in
functions.h: they take a `lua_State*`.

The natives are *named* (not verified in game): a mod using one gets the
LUNA_NAMED warning unless it defines `LUNA_ALLOW_NAMED`. The handles
(`moby_handle`, `pod_handle`...) are opaque values: pass on what a native
returned. Integer parameters and results have the type the glue converts
them with (`std::uint32_t`, `std::uint8_t`, `std::int32_t`...;
[luabind.md](luabind.md)). A usertype's constructor (`moby_handle.new`) is
declared as `Functions::Lua_moby_handle_new(moby_handle* self, ...)`: it
fills an object you provide.

## Files

Paths are relative to the mod's own folder (`USRDIR/mods/<folder>/`) or,
with `Luna::Files::Root::Config`, to `USRDIR/modconfigs/`. Names of
`[A-Za-z0-9_.-]` joined by `/`; no `..`, nothing absolute. Results are
`LUNA_OK` or a negative `LUNA_E_*` (`Luna::Files::ErrorText`).

```cpp
char text[1024];
if (Luna::Files::ReadText("data/table.json", text, sizeof text) == LUNA_OK) { ... }
Luna::Files::WriteText("out/log.txt", "hello\n");      // creates out/
Luna::Files::List("data", [](const char* name, bool is_folder) { Luna::Log("%s", name); });
```

## JSON

`Luna::Json::Document<N>` parses with the loader's parser: the text is
modified in place and the strings point into it, so it must outlive the
document. Comments and trailing commas are accepted; numbers are integers
(`AsInt`) or doubles (`AsFloat`). Accessors are safe on missing values and
take a fallback. `Luna::Json::Writer` writes indented JSON into a buffer.

```cpp
Luna::Json::Document<64> doc;
if (doc.Parse(text)) {
    int speed = doc.Root().Get("speed").AsInt(10);
} else {
    Luna::Log("line %u: %s", doc.ErrorLine(), doc.Error());
}
```

## Configuration

BepInEx-style: each setting is bound once, with a default and a
description, and read through its entry.

```cpp
Luna::ConfigEntry<int> lives;

void Luna::OnLoad() {
    auto& cfg = Luna::ConfigManager::InitConfig();   // USRDIR/modconfigs/<guid>.json
    lives = cfg.Bind("lives", 3, "Extra lives at start");
}
// later: lives.Value(), lives.Set(5), Luna::ConfigManager::InitConfig().Save()
```

A fourth argument sets what the value may be, and what one press adds in the
in-game Mods menu:

```cpp
enum class Mode { Easy, Normal, Hard };   // 0, 1, 2...
cfg.Bind("speed", 1.0f, "Walk speed", Luna::ConfigRange(0.5, 3, 0.1));   // smallest, largest, step
cfg.Bind("max_bolts", 5000, "Bolts at most", Luna::ConfigStep(500));     // no limits
cfg.Bind("mode", Mode::Normal, "Difficulty", Luna::ConfigNames("Easy", "Normal", "Hard"));
```

Without a step: 1 for an integer, a twentieth of the range (0.1 without a
range) for a float. A value out of its range is brought back into it. The menu
changes the value in memory, then saves the file when it closes: read
`Value()` when you need it, not once in `OnLoad`.

Types: `bool`, integers, `float`/`double`, enums (at most 16 names; the file
has the name), `const char*` (127 characters at most). A key whose value in the file is missing or of another type takes
the default (an invalid one is logged). After `OnLoad`, the file is written
if any key was missing: it is created on the first run, and completed when
a new version of the mod binds new keys. Each key gets its description and
default as `//` comments (the loader's parser reads them; strict JSON tools
do not). Keys in the file that the mod no longer binds are kept if they are
plain values. At most 64 keys, 47 characters each; the file at most 16 KiB.

## Luna::Unsafe

For reverse engineering and mods tied to one EBOOT. Only a mod built with
`luna_add_mod(... UNSAFE)` can include `<luna/unsafe.h>`; its manifest says
`"unsafe": true` with the EBOOT's SHA-1, the loader lists it at startup and
loads it only on that EBOOT, and refuses the unsafe API to every other mod.
The unknown declarations are in `<luna/games/acit/unsafe.h>`
(`Luna::Unsafe::Games::ACIT::Functions::sub_<address>`).

```cpp
#include <luna/unsafe.h>
#include <luna/games/acit/unsafe.h>
using namespace Luna::Unsafe::Games::ACIT::Functions;

// Calls: an unknown descriptor (the argument types are those you pass,
// the result r3 as a raw word unless you name R), or any code address.
std::uint64_t r = Luna::Unsafe::Call<sub_4FB5C>(L, 1);
float f = Luna::Unsafe::CallAt<float(std::uint32_t)>(0x123450, 7u);

// Memory: fields not declared yet, raw reads, writes through the loader.
Luna::Unsafe::View<float>(hero, 0x1A0) = 2.0f;
auto w = Luna::Unsafe::Read<std::uint32_t>(0xF70E44);
Luna::Unsafe::Write(0xF70E44, w);

// Raw hooks: the body gets the registers (r3-r10 in gpr, f1-f13 in fpr).
LUNA_UNSAFE_PREFIX(sub_4FB5C, ctx) { Luna::Unsafe::Dump(ctx, "sub_4FB5C"); }
LUNA_UNSAFE_POSTFIX_AT(0x669840, ctx) { ctx.ret = 0; }

// Traces: count, registers and results of the first and the latest calls.
LUNA_UNSAFE_TRACE(sub_21D5DC);
```

A raw prefix may set `ctx.skip_original` (and `ctx.ret` / `ctx.fret`); a
raw postfix may change `ctx.ret` / `ctx.fret`. `_PRIO` variants take a
priority. Hooks on an unknown descriptor go by its code address, which its
`sub_<address>` name gives (`Luna::Unsafe::CodeOf<Fn>()`). Addresses must be
function starts (docs/hooks.md: `luna sync`).

`LUNA_UNSAFE_TRACE(Fn)` / `LUNA_UNSAFE_TRACE_AT(address)` write
`traces/<name>.json` (`traces/at_<address>.json`) in the mod's folder at the
1st, 16th, 256th, 4096th... call and on `Luna::Unsafe::SaveTraces()`. Each
holds the call count and, for the first 8 and the 8 most recent calls,
r3-r10, f1-f4 and the results. Import them into Ghidra with
`tools/ghidra/LunaTraceImport.java <traces folder>`: a pre comment on each
function (plate comments are left alone) and a `LunaTrace` bookmark.

## Types across the boundary

Integers, enums, `bool`, `float`/`double` and the 4-byte Luna wrappers
(`Ptr32`, `Handle`, `Id`, `RefList`) can be arguments and results. The
wrappers cross as 32-bit words; the SDK converts them.

Generated value types (types.h structs, such as the Lua handles): 4- and
8-byte ones can be arguments, in one GPR holding their bytes; larger ones
(a multiple of 4 bytes, such as the 12-byte `lua_vector`) cross as
themselves, left-justified in consecutive GPRs (r3:r4, bytes 8-11 in r4's
high word), as both the game (`Lua_glue_camera_shake_1`) and ppu-g++ do. Any
size can be a result, returned through memory (the caller passes a buffer in r3 and
the arguments move up one register; `Luna::Call` does this). Checked against
the game's glues: `Lua_glue_get_hero` passes a buffer to `Lua_get_hero`,
`Lua_glue_on_enter_1` passes two 4-byte handles as words and gets an
`event_handle` back through memory, and `Lua_glue_get_num_in_pod` loads its
8-byte `pod_handle` with one `ld r3`. Hooks on a function returning a value
type, or taking one larger than 8 bytes, are refused at compile time for now
(`LUNA_UNSAFE_` raw hooks work). No variadic functions.

Calls take any number of arguments: past r10 (or f13) they go in the
caller's frame at `48 + 8*i(r1)`, a float in the doubleword's low word,
which ppu-g++ does exactly like the game (checked against `Lua_glue_help`,
`Lua_glue_ProcGen_spawn_moving` and `Lua_glue_patch_set_f32v16`, 2026-12-13).
Hooks read registers only: up to 8 integer and 13 floating-point arguments.

Argument *i* is in GPR `r3+i` if it is an integer, else in the next free
FPR. A float argument also uses up a GPR position: this is what the mod's
compiler (ppu-g++, 64-bit ELFv1) does, checked with
`void g(u32, float, u32, double, u32)` (the integers land in r3, r5, r7),
and what the game does: `Lua_glue_radar_add_element_1` passes the handle in
r3, the float in f1 and the two integers in r5 and r6 (2026-12-13); the Lua
signature reader relies on it for every glue.

## Files

| File | Role |
|---|---|
| `sdk/include/luna/luna.h` | the API: `Call`, the hook macros, `Global`, `AddressOf`, `Log`, `OnLoad` |
| `sdk/include/luna/files.h`, `json.h`, `config.h` | files, JSON, configuration |
| `sdk/include/luna/unsafe.h`, `sdk/src/unsafe.cpp` | Luna::Unsafe (the .cpp only in unsafe mods) |
| `tools/ghidra/LunaTraceImport.java` | trace import into Ghidra |
| `sdk/include/luna/games/acit/game.h` | ACIT helpers and events (hand-written; the rest of the folder is generated) |
| `sdk/include/luna/games/acit/lua.h` | `Lua::<name>` wrappers (generated) |
| `sdk/include/luna/games/acit/re.h` | RE helpers for ACIT (hand-written) |
| `sdk/include/luna/games/acit/classinfo.h` | field table of classes.h, for dumps (generated) |
| `sdk/include/luna/reflect.h`, `sdk/src/reflect.cpp` | field formatting, dumps, polled watches (game-independent) |
| `sdk/src/runtime.cpp` | `module_start`, hook registration, `Log`, name resolution |
| `sdk/src/files.cpp`, `json.cpp`, `config.cpp` | their implementation (`json.cpp`, `config.cpp` host-tested: `tests/host/sdk`) |
| `sdk/prx/prx.ld` | `.luna.hookreg` (hook records, between `__luna_hookreg_start` and `__luna_hookreg_end`) |
| `tests/ingame/sdk/smoke.cpp`, `smoke_unsafe.cpp` | build checks of every macro (not example mods) |
