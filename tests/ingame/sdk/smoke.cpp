// Build check of the C++ SDK (sdk/include/luna/luna.h): every hook macro and
// a call, compiled for the PPU and inspected by tests (tests/ingame/CMakeLists.txt).
// A test fixture, not an example mod; its manifest names a title that does
// not exist, so the loader skips it.
#define LUNA_ALLOW_NAMED
#include <luna/games/acit/functions.h>
#include <luna/luna.h>

using namespace Luna::Games::ACIT;
using namespace Luna::Games::ACIT::Functions;

LUNA_HOOK(Class_SizeOf, std::uint32_t, (std::uint32_t c)) {
    return original(c) + (c == 0x7FFF0001 ? 1 : 0);
}

LUNA_PREFIX(Hero_Get, (std::uint32_t & player)) {
    if (player > 3) return Luna::Skip(Luna::Ptr32<IGGGameObjectUpdateSettings>{});
    player = 0;
    return Luna::Continue;
}

LUNA_POSTFIX_PRIO(Class_SizeOf, 5, (std::uint32_t c), std::uint32_t& result) {
    if (c == 0x7FFF0001) result += 0x10;
}

LUNA_POSTFIX(Level_StartGameplay, ()) { Luna::Log("level %u", static_cast<unsigned>(Luna::Call<Level_GetCurrent>())); }

// Float argument and result through a call (never run).
float smoke_float(Luna::Ptr32<void> L) { return Luna::Call<tolua_tonumber>(L, 1, 0.5f); }

void Luna::OnLoad() {
    auto hero = Luna::Call<Hero_Get>(0u);
    Luna::Log("hero %x", hero.address());
}
