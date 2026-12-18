// A Crack in Time: game helpers and events (phase 6). Hand-written over the
// generated declarations: no address or offset here, only descriptors.
//
//   #include <luna/games/acit/game.h>
//   using namespace Luna::Games::ACIT;
//
//   auto hero = Game::GetHero();                // the hero's update object, or null
//   auto chr = Game::As<HeroHeroCharacter>(hero);   // null if it is not one
//   Level level = Game::CurrentLevel();
//   Luna::Ptr32<MobyInstance> m = Game::Resolve(handle);   // null once the moby is gone
//   float dt = Game::DeltaTime();               // game seconds this frame (scaled)
//
//   LUNA_ON_LEVEL_LOAD() { Luna::Log("level %d", int(Game::CurrentLevel())); }
//   LUNA_ON_FRAME() { ... }
//   LUNA_ON_STATE_CHANGE(from, to) { ... }   // pause, menus, movies, level loads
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
/// <Class> struct in classes.h, and its vtable (the class's code,
/// Update run every frame). Its type here is the root class; use As<T> to
/// get a particular class:
///   if (auto r = Game::As<Ratchet>(Game::GetHero())) { ... }
/// Safe in every state: null before the game creates its players (boot,
/// first menus), where calling Hero_Get directly crashes.
/// Players_Instance is *named*: docs/procedures/acit-players.md checks it.
inline Luna::Ptr32<IGGGameObjectUpdate> GetHero() {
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
inline std::uint32_t ClassOf(Luna::Ptr32<IGGGameObjectUpdate> object) {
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

/// Checked cast, like C#'s `as`: the object as a `T` (a <Class> struct
/// from classes.h) if its class is T's class or inherits from it, else null.
/// Casting to a parent class needs no As: Ptr32<Ratchet> converts to
/// Ptr32<HeroHeroCharacter> by itself.
template <class T, class U>
Luna::Ptr32<T> As(Luna::Ptr32<U> object) {
    static_assert(std::is_base_of<IGGGameObjectUpdate, T>::value,
                  "As<T>: T must be a class struct from classes.h (<Class>)");
    static_assert(std::is_base_of<IGGGameObjectUpdate, U>::value,
                  "As<T>(object): object must point to a class struct");
    Luna::Ptr32<IGGGameObjectUpdate> base = object;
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

/// Seconds of real time this frame, clamped to [1/60, 0.08] in a level
/// ([1/75, 0.08] before the first level loads): not affected by
/// pause, the time scale or the slow-down (1/60 at 60 fps).
inline float UnscaledDeltaTime() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Game_Clocks>().frame.dt;
#pragma GCC diagnostic pop
}

// ---- Game states -----------------------------------------------------------
// The game runs as a stack of states (global GameStates, *named*:
// docs/procedures/acit-re-round2.md checks it): Gameplay while a level is
// played, Menu over it for the pause and every in-game menu, Movie for a
// movie, FrontEnd for the main menu... (GameState, types.h; the full table is
// in docs/acit-game-states.md).
//
//   if (Game::InGameplay()) { ... }              // a level is played, no menu, no movie
//   LUNA_ON_STATE_CHANGE(from, to) { if (to == GameState::Menu) ... }

/// The state the game is in, or GameState::None before the first one (or if
/// GameStates cannot be resolved). It changes on the frame the game starts
/// the switch; the new state's modules start over the next frames.
inline GameState CurrentState() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameStateStack> states = Luna::GlobalPtr<Globals::GameStates>();
#pragma GCC diagnostic pop
    if (!states || !states->current) return GameState::None;
    return states->current->id;
}

/// The state the game was asked to move to and has not taken yet, or
/// GameState::None.
inline GameState RequestedState() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameStateStack> states = Luna::GlobalPtr<Globals::GameStates>();
#pragma GCC diagnostic pop
    if (!states || !states->requested) return GameState::None;
    return states->requested->id;
}

/// A level is played: GameState::Gameplay, no menu or movie over it, and no
/// change pending. The state where the game itself accepts the pause.
inline bool InGameplay() {
    return CurrentState() == GameState::Gameplay && RequestedState() == GameState::None;
}

/// The in-game menu is open (pause, upgrades, vendor, credits...): the
/// world is frozen under it. MenuScreen() says which screen.
inline bool InMenu() { return CurrentState() == GameState::Menu; }

/// The screen of the in-game menu (GameMenu_Screen). Meaningful only while
/// InMenu(); it keeps the last value after the menu closes.
inline GameMenuScreen MenuScreen() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameMenuScreen> screen = Luna::GlobalPtr<Globals::GameMenu_Screen>();
#pragma GCC diagnostic pop
    return screen ? *screen : GameMenuScreen::Pause;
}

/// Opens the in-game menu on `screen`, as the game does for the pause
/// (GameMenu_SetScreen, then GameStates_Request(Menu)). Only from
/// InGameplay(); returns false (and does nothing) otherwise.
inline bool OpenMenu(GameMenuScreen screen) {
    if (!InGameplay()) return false;
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameStateStack> states = Luna::GlobalPtr<Globals::GameStates>();
    if (!states) return false;
    Luna::Call<Functions::GameMenu_SetScreen>(screen);
    Luna::Call<Functions::GameStates_Request>(states, GameState::Menu);
#pragma GCC diagnostic pop
    return true;
}

/// Quits to the main menu, unloading the level (Game_GoToFrontEnd, the
/// game's Lua show_frontend). Only from InGameplay() or InMenu(); returns
/// false otherwise.
inline bool QuitToMainMenu() {
    if (!InGameplay() && !InMenu()) return false;
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Call<Functions::Game_GoToFrontEnd>();
#pragma GCC diagnostic pop
    return true;
}

// ---- Frame stepping ----------------------------------------------------------
// The game keeps a debug mode in its clock update (GameClockMode::FrameStep):
// the game clocks stand still, except while controller slot 0 holds R3 (the
// game runs) and for one frame each time L3 is pressed. Menus, the camera
// and rendering keep running; everything that moves by DeltaTime() stops.
// Nothing in the game turns it on: these helpers write Game_Clocks.mode.

/// Frame stepping is on.
inline bool IsFrameStepping() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameClocks> clocks = Luna::GlobalPtr<Globals::Game_Clocks>();
#pragma GCC diagnostic pop
    return clocks && clocks->mode == GameClockMode::FrameStep;
}

/// Turns frame stepping on or off. Turning it on works only while the clocks
/// run normally (not during a movie, which stops them itself); turning it off
/// only undoes FrameStep. Returns whether the mode changed. A movie that
/// starts while stepping replaces the mode, and the game resets it to
/// Running afterwards.
inline bool SetFrameStepping(bool on) {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Luna::Ptr32<GameClocks> clocks = Luna::GlobalPtr<Globals::Game_Clocks>();
#pragma GCC diagnostic pop
    if (!clocks) return false;
    GameClockMode from = on ? GameClockMode::Running : GameClockMode::FrameStep;
    if (clocks->mode != from) return false;
    clocks->mode = on ? GameClockMode::FrameStep : GameClockMode::Running;
    return true;
}

// ---- Frame rate ------------------------------------------------------------
// Two limits hold the game at 60 fps (docs/acit-game-states.md, "Frame-rate
// cap"; globals *named*, docs/procedures/acit-re-round2.md checks them):
//  - frame pacing: in a level the display runs with vsync, and the frame end
//    waits at least 0.9 x minDt; without vsync (sync mode 0, set outside
//    levels) a software limiter waits Display_FramePeriod (1/59.94) instead;
//  - the clocks clamp the frame step to [minDt, maxDt] (1/60 and 0.08 s in a
//    level), so above 60 fps each frame still counts as 1/60 s and the game
//    runs fast.
// Above 60 fps in a level also needs a display that refreshes faster: in
// RPCS3, a higher vblank rate (its frame limit off).
// The game reloads these from constants (display setup, boot, every level
// load); the setters write the live value and those constants, so a change
// lasts until the mod changes it again.
//
//   Game::SetMaxFrameRate(120.0f);   // cap at 120 fps, game speed unchanged

/// Seconds per frame of the software limiter (0.016683 on a 59.94 Hz
/// display). Used only without vsync (display sync mode 0), not in a level;
/// movies wait a fixed 1/29.97 s whatever it is.
inline float FramePeriod() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Display_FramePeriod>();
#pragma GCC diagnostic pop
}

/// Sets the software limiter's period to `seconds` (> 0). No effect on the
/// frame rate in a level (vsync); see SetFrameStepLimits. Render_BuildFrame
/// also reads it (a time ratio), with unknown effect at other values.
/// Returns false, changing nothing, if `seconds` is not > 0.
inline bool SetFramePeriod(float seconds) {
    if (!(seconds > 0.0f)) return false;
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Global<Globals::Display_Period5994Hz>() = seconds;
    Global<Globals::Display_Period50Hz>() = seconds;
    Global<Globals::Display_PeriodDefault>() = seconds;
    Global<Globals::Display_FramePeriod>() = seconds;
#pragma GCC diagnostic pop
    return true;
}

/// The bounds of the frame step, in seconds (Game_Clocks.minDt, maxDt).
inline float MinFrameStep() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Game_Clocks>().minDt;
#pragma GCC diagnostic pop
}
inline float MaxFrameStep() {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return Global<Globals::Game_Clocks>().maxDt;
#pragma GCC diagnostic pop
}

/// Sets the bounds of the frame step (0 < minSeconds <= maxSeconds), now and
/// for every later level load. In a level minSeconds also sets the frame
/// end's wait (0.9 x minSeconds), so it caps the frame rate at about
/// 1 / (0.9 x minSeconds) below the display's refresh. A frame faster than minSeconds still counts
/// as minSeconds; a slower one than maxSeconds counts as maxSeconds (the
/// game slows down rather than taking huge steps). Game defaults: 1/60 and
/// 0.08 in a level. Returns false, changing nothing, for bad bounds.
inline bool SetFrameStepLimits(float minSeconds, float maxSeconds) {
    if (!(minSeconds > 0.0f) || !(minSeconds <= maxSeconds)) return false;
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    Global<Globals::GameClocks_BootMinDt>() = minSeconds;
    Global<Globals::GameClocks_BootMaxDt>() = maxSeconds;
    Global<Globals::GameClocks_LevelMinDt>() = minSeconds;
    Global<Globals::GameClocks_LevelMaxDt>() = maxSeconds;
    GameClocks& clocks = Global<Globals::Game_Clocks>();
#pragma GCC diagnostic pop
    clocks.minDt = minSeconds;
    clocks.maxDt = maxSeconds;
    return true;
}

/// Lets the game run up to about `fps` at normal speed: lowers the step floor
/// (and with it the level's frame wait) to 1/fps if it is higher, and sets
/// the software limiter's period to 1/fps (what RPCS3's "Unlock FPS" patch
/// does, with a chosen value). The display's refresh still caps it. Returns false, changing nothing, if `fps` is not > 0.
inline bool SetMaxFrameRate(float fps) {
    if (!(fps > 0.0f)) return false;
    float period = 1.0f / fps;
    float maxStep = MaxFrameStep();
    if (!(period <= maxStep)) return false;
    if (!SetFramePeriod(period)) return false;
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    float levelMin = Global<Globals::GameClocks_LevelMinDt>();
#pragma GCC diagnostic pop
    // The floor in a level, not only the live one (1/75 at boot).
    if (period < MinFrameStep() || period < levelMin) SetFrameStepLimits(period, maxStep);
    return true;
}

// ---- Controllers -----------------------------------------------------------
// The game rebuilds 4 controller slots once per frame (global Pad_Slots,
// *named*: docs/procedures/acit-pads.md checks it). Slot 0 is most likely
// player 1. Safe in every state: the slots are static memory, zero until the
// game starts reading pads.
//
//   if (Game::Controllers[0]->IsPressed(PadButton::L1)) { ... }
//   float r2   = Game::Controllers[0]->ReadValue<float>(PadButton::R2);     // 0..1
//   Vec2 left  = Game::Controllers[0]->ReadValue<Luna::Vec2>(PadButton::L3); // left stick
//   Vec4 tilt  = Game::Controllers[0]->ReadValue<Luna::Vec4>(PadAxis::Motion);

/// Analog values that are not one button's.
enum class PadAxis : std::uint32_t { LeftStick, RightStick, Motion };

namespace Pad {

/// Index of the button's pressure in PadSlot::pressure, or -1 (not one
/// pressure-sensitive button).
constexpr int PressureIndex(PadButton b) {
    switch (b) {
    case PadButton::Right: return 0;
    case PadButton::Left: return 1;
    case PadButton::Up: return 2;
    case PadButton::Down: return 3;
    case PadButton::Triangle: return 4;
    case PadButton::Circle: return 5;
    case PadButton::Cross: return 6;
    case PadButton::Square: return 7;
    case PadButton::L1: return 8;
    case PadButton::R1: return 9;
    case PadButton::L2: return 10;
    case PadButton::R2: return 11;
    default: return -1;
    }
}

inline std::uint32_t Bits(PadButton b) { return static_cast<std::uint32_t>(b); }

/// All of `buttons` are down.
inline bool IsHeld(const PadSlot& s, PadButton buttons) {
    return Bits(buttons) && (Bits(s.held) & Bits(buttons)) == Bits(buttons);
}
/// All of `buttons` are down, and one of them went down this frame: true
/// on one frame only (for L1 | R1: the frame the second one goes down).
inline bool IsPressed(const PadSlot& s, PadButton buttons) {
    return IsHeld(s, buttons) && (Bits(s.pressed) & Bits(buttons)) != 0;
}
/// All of `buttons` were down last frame, and one of them went up this frame.
inline bool IsReleased(const PadSlot& s, PadButton buttons) {
    return Bits(buttons) && (Bits(s.heldBefore) & Bits(buttons)) == Bits(buttons) &&
           (Bits(s.released) & Bits(buttons)) != 0;
}

/// The analog value of an axis: Vec2 for a stick, Vec4 for the Sixaxis
/// (x, y, z, then G in w). Any other T: T{}.
template <class T>
T ReadValue(const PadSlot& s, PadAxis axis) {
    static_assert(std::is_same<T, float>::value || std::is_same<T, Luna::Vec2>::value ||
                      std::is_same<T, Luna::Vec4>::value,
                  "ReadValue<T>: T is float, Luna::Vec2 or Luna::Vec4");
    if constexpr (std::is_same<T, Luna::Vec2>::value) {
        if (axis == PadAxis::LeftStick) return {s.leftX, s.leftY};
        if (axis == PadAxis::RightStick) return {s.rightX, s.rightY};
    } else if constexpr (std::is_same<T, Luna::Vec4>::value) {
        if (axis == PadAxis::Motion) return {s.motion[0], s.motion[1], s.motion[2], s.motion[3]};
    }
    return T{};
}

/// The analog value of one button: float = its pressure 0..1 (0 or 1 for
/// select, start, L3, R3), Vec2 = L3's or R3's stick. Any other pairing (a
/// mask of several buttons, Vec2 for a non-stick button, Vec4): T{}.
template <class T>
T ReadValue(const PadSlot& s, PadButton button) {
    static_assert(std::is_same<T, float>::value || std::is_same<T, Luna::Vec2>::value ||
                      std::is_same<T, Luna::Vec4>::value,
                  "ReadValue<T>: T is float, Luna::Vec2 or Luna::Vec4");
    if constexpr (std::is_same<T, float>::value) {
        int i = PressureIndex(button);
        if (i >= 0) return s.pressure[i];
        switch (button) {
        case PadButton::Select: case PadButton::Start: case PadButton::L3: case PadButton::R3:
            return IsHeld(s, button) ? 1.0f : 0.0f;
        default: return 0.0f;
        }
    } else if constexpr (std::is_same<T, Luna::Vec2>::value) {
        if (button == PadButton::L3) return ReadValue<T>(s, PadAxis::LeftStick);
        if (button == PadButton::R3) return ReadValue<T>(s, PadAxis::RightStick);
    }
    return T{};
}

}  // namespace Pad

/// One controller slot. Get it from Game::Controllers; every call reads the
/// slot as the game left it this frame.
class Controller {
public:
    static constexpr std::uint32_t kCount = 4;
    constexpr explicit Controller(std::uint32_t index) : index_(index) {}

    std::uint32_t Index() const { return index_; }
    /// The slot itself (PadSlot fields), or null if Pad_Slots cannot be resolved.
    Luna::Ptr32<PadSlot> Slot() const {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
        Luna::Ptr32<PadSlot[kCount]> slots = Luna::GlobalPtr<Globals::Pad_Slots>();
#pragma GCC diagnostic pop
        return slots ? Luna::detail::PtrAccess::make<PadSlot>(slots.address() + index_ * sizeof(PadSlot))
                     : Luna::Ptr32<PadSlot>{};
    }

    /// A controller is plugged into the port this slot reads.
    bool IsConnected() const { auto s = Slot(); return s && s->connected; }
    /// All of `buttons` are down (PadButton::L1 | PadButton::R1: both).
    bool IsHeld(PadButton buttons) const { auto s = Slot(); return s && Pad::IsHeld(*s, buttons); }
    /// All of `buttons` are down and one went down this frame (one frame only).
    bool IsPressed(PadButton buttons) const { auto s = Slot(); return s && Pad::IsPressed(*s, buttons); }
    /// All of `buttons` were down and one went up this frame.
    bool IsReleased(PadButton buttons) const { auto s = Slot(); return s && Pad::IsReleased(*s, buttons); }
    /// Pressure (float), or L3/R3's stick (Luna::Vec2): see Pad::ReadValue.
    template <class T>
    T ReadValue(PadButton button) const { auto s = Slot(); return s ? Pad::ReadValue<T>(*s, button) : T{}; }
    /// A stick (Luna::Vec2) or the Sixaxis (Luna::Vec4): see Pad::ReadValue.
    template <class T>
    T ReadValue(PadAxis axis) const { auto s = Slot(); return s ? Pad::ReadValue<T>(*s, axis) : T{}; }

private:
    std::uint32_t index_;
};

namespace detail {
inline constexpr Controller kControllers[Controller::kCount] = {Controller(0), Controller(1), Controller(2),
                                                                Controller(3)};
struct ControllerList {
    /// The controller in slot i, or null for i >= 4.
    constexpr const Controller* operator[](std::uint32_t i) const {
        return i < Controller::kCount ? &kControllers[i] : nullptr;
    }
    static constexpr std::uint32_t size() { return Controller::kCount; }
};
}  // namespace detail

/// The 4 controller slots: Game::Controllers[0]->IsPressed(PadButton::Cross).
inline constexpr detail::ControllerList Controllers{};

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

/// Runs once each time the game's state changes (Game::CurrentState()), with
/// the state left and the state entered: pause and in-game menus (Menu),
/// movies, level loads (Gameplay), the main menu (FrontEnd). Checked once per
/// frame after the game's update (a postfix of GameStates_Update, like
/// LUNA_ON_FRAME); the first call has from = GameState::None.
///   LUNA_ON_STATE_CHANGE(from, to) { if (to == GameState::Menu) ... }
#define LUNA_ON_STATE_CHANGE(From, To) \
    LUNA_DETAIL_ON_STATE_CHANGE(LUNA_DETAIL_CAT(luna_on_state_change_, __COUNTER__), From, To)
#define LUNA_DETAIL_ON_STATE_CHANGE(Id, From, To)                                                    \
    static void Id(::Luna::Games::ACIT::GameState, ::Luna::Games::ACIT::GameState);                  \
    LUNA_POSTFIX(::Luna::Games::ACIT::Functions::GameStates_Update,                                  \
                 (::Luna::Ptr32<void>, bool fromMainLoop)) {                                         \
        static ::Luna::Games::ACIT::GameState last = ::Luna::Games::ACIT::GameState::None;           \
        if (!fromMainLoop) return;                                                                   \
        ::Luna::Games::ACIT::GameState now = ::Luna::Games::ACIT::Game::CurrentState();              \
        if (now == last) return;                                                                     \
        ::Luna::Games::ACIT::GameState was = last;                                                   \
        last = now;                                                                                  \
        Id(was, now);                                                                                \
    }                                                                                                \
    static void Id(::Luna::Games::ACIT::GameState From, ::Luna::Games::ACIT::GameState To)

#endif  // LUNA_GAMES_ACIT_GAME_H
