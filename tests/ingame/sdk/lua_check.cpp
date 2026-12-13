// In-game check of the second Lua pass (docs/procedures/acit-lua-second-pass.md):
// calls Lua natives with no side effects once, 120 frames after a level
// starts, and logs results that check each other. A test fixture, not an
// example mod.
#define LUNA_ALLOW_NAMED
#include <luna/games/acit/functions.h>
#include <luna/games/acit/game.h>
#include <luna/games/acit/lua.h>
#include <luna/luna.h>

using namespace Luna::Games::ACIT;

namespace {

int g_frames = -1;   // frames since the level started; -1: not counting

// lua_vector holds three floats (x, y, z): its inline constructor
// (Lua_glue_lua_vector_new_2, 0x5223DC) stores them at 0, 4 and 8.
void floats(const lua_vector& v, float out[3]) { __builtin_memcpy(out, &v, 12); }

lua_vector make(float x, float y, float z) {
    lua_vector v;
    const float f[3] = {x, y, z};
    __builtin_memcpy(&v, f, 12);
    return v;
}

float root(float x) {   // no libm in a mod: Newton's method is enough for a log line
    if (x <= 0) return 0;
    float r = x > 1 ? x : 1;
    for (int i = 0; i < 40; ++i) r = 0.5f * (r + x / r);
    return r;
}

void check() {
    moby_handle hero = Lua::get_hero();
    std::uint32_t word;
    __builtin_memcpy(&word, &hero, 4);
    Luna::Log("lua-check: 1 get_hero = %x", word);

    // A 12-byte result through memory.
    lua_vector p = Lua::get_pos(hero);
    float f[3];
    floats(p, f);
    Luna::Log("lua-check: 2 get_pos = %f %f %f", f[0], f[1], f[2]);

    // A 12-byte argument in r3:r4.
    float mine = root(f[0] * f[0] + f[1] * f[1] + f[2] * f[2]);
    Luna::Log("lua-check: 3 get_length = %f (computed here: %f)", Lua::get_length(p), mine);

    // Two 12-byte arguments (r3:r4, r5:r6).
    Luna::Log("lua-check: 4 get_dist(p, p) = %f (expected 0)", Lua::get_dist(p, p));
    lua_vector up = make(f[0], f[1], f[2] + 10.0f);
    Luna::Log("lua-check: 5 get_dist(p, p + 10 z) = %f (expected 10)", Lua::get_dist(p, up));

    // Two integer arguments, a float result.
    for (int i = 0; i < 6; ++i) Luna::Log("lua-check: 6 randint(1, 6) = %f", Lua::randint(1, 6));

    // A constructor: fills the object passed as self.
    moby_handle made;
    __builtin_memset(&made, 0xA5, 4);
    Luna::Call<Functions::Lua_moby_handle_new>(Luna::AddressOf(made), 0, 0);
    __builtin_memcpy(&word, &made, 4);
    Luna::Log("lua-check: 7 moby_handle.new = %x (A5A5A5A5: not written)", word);
}

}  // namespace

LUNA_ON_LEVEL_LOAD() { g_frames = 0; }

LUNA_ON_FRAME() {
    if (g_frames < 0 || ++g_frames != 120) return;
    check();
}
