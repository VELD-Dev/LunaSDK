// Build check of the C++ SDK (sdk/include/luna/luna.h): every hook macro and
// a call, compiled for the PPU and inspected by tests (tests/ingame/CMakeLists.txt).
// A test fixture, not an example mod; its manifest names a title that does
// not exist, so the loader skips it.
#define LUNA_ALLOW_NAMED
#include <luna/games/acit/functions.h>
#include <luna/games/acit/game.h>
#include <luna/games/acit/lua.h>
#include <luna/games/acit/re.h>
#include <luna/luna.h>

using namespace Luna::Games::ACIT;
using namespace Luna::Games::ACIT::Functions;

LUNA_HOOK(Class_SizeOf, std::uint32_t, (std::uint32_t c)) {
    return original(c) + (c == 0x7FFF0001 ? 1 : 0);
}

LUNA_PREFIX(Hero_Get, (std::uint32_t & player)) {
    if (player > 3) return Luna::Skip(Luna::Ptr32<IGGGameObjectUpdate>{});
    player = 0;
    return Luna::Continue;
}

LUNA_POSTFIX_PRIO(Class_SizeOf, 5, (std::uint32_t c), std::uint32_t& result) {
    if (c == 0x7FFF0001) result += 0x10;
}

LUNA_POSTFIX(Level_StartGameplay, ()) { Luna::Log("level %u", static_cast<unsigned>(Luna::Call<Level_GetCurrent>())); }

// Float argument and result through a call (never run).
float smoke_float(Luna::Ptr32<void> L) { return Luna::Call<tolua_tonumber>(L, 1, 0.5f); }

// Events and helpers (luna/games/acit/game.h).
LUNA_ON_LEVEL_LOAD() { Luna::Log("level %d", static_cast<int>(Game::CurrentLevel())); }
LUNA_ON_FRAME() {
    if (auto hero = Game::GetHero()) Luna::Log("hero %x", hero.address());
    Luna::Log("dt %f unscaled %f", double(Game::DeltaTime()), double(Game::UnscaledDeltaTime()));
}
LUNA_ON_FRAME() {}   // a second one is a distinct hook

// Files, JSON and config (never run).
Luna::ConfigEntry<int> smoke_lives;
void smoke_services() {
    smoke_lives = Luna::ConfigManager::InitConfig().Bind("lives", 3, "Extra lives");
    char text[256];
    if (Luna::Files::ReadText("table.json", text, sizeof text) == LUNA_OK) {
        Luna::Json::Document<16> doc;
        if (doc.Parse(text)) Luna::Log("%d", static_cast<int>(doc.Root().Get("n").AsInt()));
    }
    std::uint32_t handle = 0x00010000;
    Luna::Log("%x", Game::Resolve(handle).address());
}

// Value types (never run): a memory result, 4-byte value arguments, void.
std::uint32_t smoke_values(Luna::Ptr32<std::int32_t> out) {
    moby_handle hero = Luna::Call<Lua_get_hero>();
    volume_handle volume{};
    event_handle e = Luna::Call<Lua_on_enter_1>(hero, volume, out);
    Luna::Call<Level_StartGameplay>();
    pod_handle pod{};
    std::uint32_t w;
    __builtin_memcpy(&w, &e, 4);
    return w + static_cast<std::uint32_t>(Luna::Call<Lua_get_num_in_pod>(pod));
}

// Lua:: wrappers (never run): Lua names, overloads, a module. Named, so
// they warn; the warning is the point of LUNA_NAMED, silenced here.
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
std::int32_t smoke_lua() {
    moby_handle hero = Lua::get_hero();
    pod_handle pod{};
    moby_handle any = Lua::pick_rand(pod);
    area_handle area{};
    volume_handle v = Lua::pick_rand(area);
    (void)hero;
    (void)any;
    (void)v;
    return Lua::get_num_in_pod(pod);
}

// Arguments past r10/f13 (on the stack), a 12-byte value in r3:r4, a value
// result through memory (never run).
float smoke_lua_wide() {
    lua_vector a{}, b{};
    Lua::camera_shake(a, 1.0f, 2.0f, 3.0f, 4.0f, 5.0f, true);
    Lua::help(1, Luna::Ptr32<char>{}, true, false, true, false, true, false, true);
    moby_handle m = Lua::ProcGen::spawn_moving(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14);
    (void)m;
    Lua::patch_set_f32v16(Luna::Ptr32<char>{}, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16);
    return Lua::get_dist(a, b);
}
#pragma GCC diagnostic pop

// RE helpers (never run).
Re::Watch g_watch;
// Member functions (classes.h / members.h): a virtual call through the
// object's game vtable, one class's implementation, the parent's (never run).
void smoke_members(Luna::Ptr32<Ratchet> ratchet) {
    ratchet->Update();                              // Ratchet's own slot 6
    Ratchet::Impl::Update(ratchet);         // Ratchet's implementation, explicitly
    Ratchet::Super::Update(ratchet.get());  // the parent's (HeroHeroCharacter)
    Luna::Ptr32<MobyBaseUpdate> base = ratchet;
    base->Update();                                 // still Ratchet's: virtual
}

int smoke_re() {
    Re::Describe(0x337);
    int n = Re::ForEach<SimplePathFollower>([](Luna::Ptr32<SimplePathFollower> o,
                                                       Luna::Ptr32<MobyInstance>) { Re::Dump(o, "follower"); });
    Re::ForEachMoby([](Luna::Ptr32<MobyInstance> m, std::uint32_t) { Re::Dump(m->settings); });
    g_watch = Re::Watch(Game::GetHero(), 0x40, 0x10, "hero");
    return n + g_watch.Poll() + (Re::IsA(0x337, 0x47) ? 1 : 0) + int(Re::SizeOf(0x337));
}

void Luna::OnLoad() {
    auto hero = Luna::Call<Hero_Get>(0u);
    Luna::Log("hero %x", hero.address());
}

// Game::As: checked downcast of an update object (and the implicit upcast).
Luna::Ptr32<HeroHeroCharacter> smoke_as() {
    Luna::Ptr32<Ratchet> r = Game::As<Ratchet>(Game::GetHero());
    Luna::Ptr32<HeroHeroCharacter> up = r;
    return up ? up : Game::As<HeroHeroCharacter>(Game::GetHero());
}

// Game::Controllers: buttons, pressure, sticks, Sixaxis.
float smoke_pad() {
    const Game::Controller* pad = Game::Controllers[0];
    if (!pad->IsConnected()) return 0.0f;
    if (pad->IsPressed(PadButton::L1 | PadButton::R1)) Luna::Log("L1+R1");
    Luna::Vec2 left = pad->ReadValue<Luna::Vec2>(PadButton::L3);
    Luna::Vec4 tilt = pad->ReadValue<Luna::Vec4>(Game::PadAxis::Motion);
    return pad->ReadValue<float>(PadButton::R2) + left.x + tilt.w;
}

// Game states, menu screens, frame stepping.
LUNA_ON_STATE_CHANGE(from, to) {
    Luna::Log("state %d -> %d", static_cast<int>(from), static_cast<int>(to));
    if (to == GameState::Menu) Luna::Log("screen %u", static_cast<unsigned>(Game::MenuScreen()));
}
LUNA_ON_STATE_CHANGE(from, to) { (void)from; (void)to; }   // a second one is a distinct hook
LUNA_PREFIX(GameStates_Request, (Luna::Ptr32<GameStateStack>, GameState state)) {
    if (state == GameState::Movie) return Luna::Skip();
    return Luna::Continue;
}
bool smoke_states() {
    if (Game::InGameplay() && Game::Controllers[0]->IsPressed(PadButton::Select)) return Game::OpenMenu(GameMenuScreen::Upgrades);
    if (Game::Controllers[0]->IsPressed(PadButton::L3 | PadButton::R3)) return Game::SetFrameStepping(!Game::IsFrameStepping());
    return Game::InMenu() || Game::QuitToMainMenu();
}

// Frame rate: the cap and the step bounds (compile check).
bool smoke_frame_rate() {
    if (Game::FramePeriod() > 0.02f) return Game::SetFramePeriod(1.0f / 60.0f);
    if (Game::MinFrameStep() > Game::MaxFrameStep()) return Game::SetFrameStepLimits(1.0f / 60.0f, 0.08f);
    return Game::SetMaxFrameRate(120.0f);
}
