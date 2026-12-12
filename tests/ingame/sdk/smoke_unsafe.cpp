// Build check of Luna::Unsafe (sdk/include/luna/unsafe.h), compiled for the
// PPU and inspected by tests (tests/ingame/CMakeLists.txt). A test fixture,
// never loaded (title NPXX00000); not an example mod.
#include <luna/games/acit/game.h>
#include <luna/games/acit/unsafe.h>
#include <luna/luna.h>
#include <luna/unsafe.h>

using namespace Luna::Games::ACIT;
using namespace Luna::Unsafe::Games::ACIT::Functions;

static_assert(Luna::Unsafe::CodeOf<sub_4FB5C>() == 0x4FB5C, "sub_ name to code address");
static_assert(Luna::Unsafe::CodeOf<Luna::Games::ACIT::Functions::Hero_Get>() == 0, "not a generated name");

LUNA_UNSAFE_PREFIX(sub_4FB5C, ctx) { Luna::Unsafe::Dump(ctx, "sub_4FB5C"); }
LUNA_UNSAFE_POSTFIX_AT(0x669840, ctx) {
    if (ctx.gpr[1] == 1) ctx.ret = 0;
}
LUNA_UNSAFE_TRACE(sub_21D45C);
LUNA_UNSAFE_TRACE_AT(0x21703C);

// Calls, memory (never run).
std::uint64_t smoke_unsafe(Luna::Ptr32<void> L) {
    std::uint64_t r = Luna::Unsafe::Call<sub_4FB5C>(L, 1);
    float f = Luna::Unsafe::CallAt<float(std::uint32_t, float)>(0x123450, 7u, 0.5f);
    auto hero = Game::GetHero();
    Luna::Unsafe::View<float>(hero, 0x10) = f;
    std::uint32_t w = Luna::Unsafe::Read<std::uint32_t>(0xF70E44);
    Luna::Unsafe::Write(0xF70E44, w);
    Luna::Unsafe::SaveTraces();
    return r + Luna::Unsafe::PtrAt<std::uint32_t>(0xF70E44).address();
}
