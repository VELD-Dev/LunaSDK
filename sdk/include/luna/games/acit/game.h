// A Crack in Time: game helpers and events (phase 6). Hand-written over the
// generated declarations: no address or offset here, only descriptors.
//
//   #include <luna/games/acit/game.h>
//   using namespace Luna::Games::ACIT;
//
//   auto hero = Game::GetHero();                // the hero's update object, or null
//   Level level = Game::CurrentLevel();
//   Luna::Ptr32<MobyInstance> m = Game::Resolve(handle);   // null once the moby is gone
//
//   LUNA_ON_LEVEL_LOAD() { Luna::Log("level %d", int(Game::CurrentLevel())); }
//   LUNA_ON_FRAME() { ... }                     // needs LUNA_ALLOW_NAMED (see below)
#ifndef LUNA_GAMES_ACIT_GAME_H
#define LUNA_GAMES_ACIT_GAME_H

#include <luna/luna.h>
#include <luna/games/acit/classes.h>
#include <luna/games/acit/functions.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/types.h>

namespace Luna::Games::ACIT::Game {

/// The update object of the character player 0 controls (Ratchet, Clank...),
/// or null (no level loaded). Its class number is at +4: check it before
/// treating it as a particular <Class>Settings.
inline Luna::Ptr32<IGGGameObjectUpdateSettings> GetHero() { return Luna::Call<Functions::Hero_Get>(0u); }

/// The level now loaded (0 if Level_GetCurrent cannot be resolved).
inline Level CurrentLevel() { return Luna::Call<Functions::Level_GetCurrent>(); }

/// The moby a handle names (MobyInstance::handle), or null if that moby has
/// been destroyed or its slot reused. Resolve again each time rather than
/// keeping the pointer across frames.
inline Luna::Ptr32<MobyInstance> Resolve(std::uint32_t handle) {
    return Luna::Call<Functions::Moby_FromHandle>(Luna::AddressOf(handle));
}

}  // namespace Luna::Games::ACIT::Game

/// Runs once per level load, after the level data is in memory and before
/// gameplay starts (a postfix of Level_StartGameplay): Game::CurrentLevel()
/// is already the new level.
///   LUNA_ON_LEVEL_LOAD() { ... }
#define LUNA_ON_LEVEL_LOAD() LUNA_POSTFIX(::Luna::Games::ACIT::Functions::Level_StartGameplay, ())

/// Runs once per frame, after the game's update, in every state (menus and
/// loading screens included). A postfix of GameStates_Update, which is
/// *named*, not yet verified in game: until it is
/// (docs/procedures/acit-phase6.md), using it warns unless the mod defines
/// LUNA_ALLOW_NAMED before its includes.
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
