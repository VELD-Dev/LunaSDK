// A Crack in Time: game helpers and events (phase 6). Hand-written over the
// generated declarations: no address or offset here, only descriptors.
//
//   #include <luna/games/acit/game.h>
//   using namespace Luna::Games::ACIT;
//
//   auto hero = Game::GetHero();                // the hero's update object, or null
//   auto chr = Game::As<HEROHeroCharacterSettings>(hero);   // null if it is not one
//   Level level = Game::CurrentLevel();
//   Luna::Ptr32<MobyInstance> m = Game::Resolve(handle);   // null once the moby is gone
//   float dt = Game::DeltaTime();               // game seconds this frame (scaled)
//
//   LUNA_ON_LEVEL_LOAD() { Luna::Log("level %d", int(Game::CurrentLevel())); }
//   LUNA_ON_FRAME() { ... }
#ifndef LUNA_GAMES_ACIT_GAME_H
#define LUNA_GAMES_ACIT_GAME_H

#include <cstdint>
#include <type_traits>

#include <luna/luna.h>
#include <luna/games/acit/classes.h>
#include <luna/games/acit/functions.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/types.h>

namespace Luna::Games::ACIT::Game {

/// The update object of the character player 0 controls, or null (no level
/// loaded). An update object is the C++ object behind a moby (MobyInstance::
/// settings): its class (Ratchet 0xF7, Clank...) gives its fields, the
/// <Class>Settings struct in classes.h, and its vtable (the class's code,
/// Update run every frame). Its type here is the root class; use As<T> to
/// get a particular class:
///   if (auto r = Game::As<RatchetSettings>(Game::GetHero())) { ... }
/// Safe in every state: null before the game creates its players (boot,
/// first menus), where calling Hero_Get directly crashes.
/// Players_Instance is *named*: docs/procedures/acit-players.md checks it.
inline Luna::Ptr32<IGGGameObjectUpdateSettings> GetHero() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<Luna::Ptr32<void>> players = Luna::GlobalPtr<Globals::Players_Instance>();
#pragma GCC diagnostic pop
    if (!players || !*players) return {};
    return Luna::Call<Functions::Hero_Get>(0u);
}

/// Value of ClassOf for null.
inline constexpr std::uint32_t kNoClass = 0xFFFFFFFFu;

/// The class number of an update object (its classNumber, +4), or kNoClass
/// for null.
inline std::uint32_t ClassOf(Luna::Ptr32<IGGGameObjectUpdateSettings> object) {
    return object ? static_cast<std::uint32_t>(object->classNumber) : kNoClass;
}

/// True if class `number` is `ancestor` or inherits from it, walking the
/// game's class table (ClassTable_Parents, verified).
inline bool IsA(std::uint32_t number, std::uint32_t ancestor) {
    constexpr std::uint32_t count = std::extent<Globals::ClassTable_Parents::Type>::value;
    for (std::uint32_t i = 0; number < count && i < count; ++i) {
        if (number == ancestor) return true;
        number = Global<Globals::ClassTable_Parents>()[number];
    }
    return false;
}

/// Checked cast, like C#'s `as`: the object as a `T` (a <Class>Settings struct
/// from classes.h) if its class is T's class or inherits from it, else null.
/// Casting to a parent class needs no As: Ptr32<RatchetSettings> converts to
/// Ptr32<HEROHeroCharacterSettings> by itself.
template <class T, class U>
Luna::Ptr32<T> As(Luna::Ptr32<U> object) {
    static_assert(std::is_base_of<IGGGameObjectUpdateSettings, T>::value,
                  "As<T>: T must be a class struct from classes.h (<Class>Settings)");
    static_assert(std::is_base_of<IGGGameObjectUpdateSettings, U>::value,
                  "As<T>(object): object must point to a class struct");
    Luna::Ptr32<IGGGameObjectUpdateSettings> base = object;
    if (!IsA(ClassOf(base), T::kClassNumber)) return {};
    return Luna::detail::PtrAccess::make<T>(base.address());
}

/// The level now loaded (0 if Level_GetCurrent cannot be resolved).
inline Level CurrentLevel() { return Luna::Call<Functions::Level_GetCurrent>(); }

/// The moby a handle names (MobyInstance::handle), or null if that moby has
/// been destroyed or its slot reused. Resolve again each time rather than
/// keeping the pointer across frames.
inline Luna::Ptr32<MobyInstance> Resolve(std::uint32_t handle) {
    return Luna::Call<Functions::Moby_FromHandle>(Luna::AddressOf(handle));
}

/// Seconds of game time this frame: the step most of the game moves by. 0
/// while paused; smaller under the time scale (Lua set_time_scale) and the
/// global slow-down. Per-object effects (the Time Bomb's field) are not in it.
/// Game_Clocks is *named*: docs/procedures/acit-frame-time.md checks it.
inline float DeltaTime() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Game_Clocks>().game.dt;
#pragma GCC diagnostic pop
}

/// Seconds of real time this frame, clamped to [1/75, 0.08]: not affected by
/// pause, the time scale or the slow-down (1/60 at 60 fps).
inline float UnscaledDeltaTime() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Game_Clocks>().frame.dt;
#pragma GCC diagnostic pop
}

}  // namespace Luna::Games::ACIT::Game

/// Runs once per level load, after the level data is in memory and before
/// gameplay starts (a postfix of Level_StartGameplay): Game::CurrentLevel()
/// is already the new level.
///   LUNA_ON_LEVEL_LOAD() { ... }
#define LUNA_ON_LEVEL_LOAD() LUNA_POSTFIX(::Luna::Games::ACIT::Functions::Level_StartGameplay, ())

/// Runs once per frame, after the game's update, in every state (menus and
/// loading screens included). A postfix of GameStates_Update (verified,
/// docs/procedures/acit-phase6.md step 1) on the main loop's call.
///   LUNA_ON_FRAME() { ... }
#define LUNA_ON_FRAME() LUNA_DETAIL_ON_FRAME(LUNA_DETAIL_CAT(luna_on_frame_, __COUNTER__))
#define LUNA_DETAIL_ON_FRAME(Id)                                                                     \
    static void Id();                                                                                \
    LUNA_POSTFIX(::Luna::Games::ACIT::Functions::GameStates_Update,                                  \
                 (::Luna::Ptr32<void>, bool fromMainLoop)) {                                         \
        if (fromMainLoop) Id();                                                                      \
    }                                                                                                \
    static void Id()

#endif  // LUNA_GAMES_ACIT_GAME_H
