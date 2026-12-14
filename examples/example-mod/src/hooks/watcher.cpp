//
// Created by veld on 13/12/2026.
//

#define LUNA_ALLOW_NAMED
#include <luna/luna.h>
#include <luna/reflect.h>
#include <luna/games/acit/game.h>
#include <luna/games/acit/re.h>
#include <luna/games/acit/lua.h>
#include <luna/unsafe.h>

using namespace std;
using namespace Luna::Games::ACIT;

// This is how we figured the offset of HP in the class of Ratchet, and also in the class of Clank and Aphelion.
namespace {
    constexpr uint32_t kWords = sizeof(ClankSettings) / 4;
    bool g_candidate[kWords];
    bool g_started = false;
    float g_last = -1.0f;
    Re::Watch g_watch;

    void Narrow(Luna::Ptr32<ClankSettings> clank, float hp)
    {
        const float* words = reinterpret_cast<float*>(clank.get());
        int left = 0;
        uint32_t last = 0;
        for (uint32_t i = 0; i < kWords; i++) {
            g_candidate[i] = (g_started ? g_candidate[i] : true) && words[i] == hp;
            if(!g_candidate[i]) continue;
            last = i * 4;
            if(++left <= 16) Luna::Log("  candidate +0x%x", last);
        }
        g_started = true;
        Luna::Log("health %f: %d candidates(s)", hp, left);
        if(left == 1) g_watch = Re::Watch(clank, last & ~0xFu, 0x20, "around health");
    }
}

// Check each frame if HP has changed, if it did, narrow the fields.
LUNA_ON_FRAME() {
    auto clank = Game::As<ClankSettings>(Game::GetHero());
    if (clank) {
        float hp = Lua::hero_get_health(Lua::get_hero());
        if (hp != g_last) {
            g_last = hp;
            Narrow(clank, hp);
        }
        g_watch.Poll();
    }

    auto ratchet = Game::As<RatchetSettings>(Game::GetHero());
    if (ratchet) {
        // should be documented as hp later in ReLunacy .fields
        auto hp = static_cast<float>(ratchet->unk_0x17F0);
        // Can also be gotten through Luna::Unsafe::View<float>(ratchet, 0x17F0);

        // View gets a reference as well
        float& maxHp = Luna::Unsafe::View<float>(ratchet, 0x17F4);
        // same as float* maxHp = reinterpret_cast<float*>(static_cast<uintptr_t>(ratchet.address() + 0x17F4));
        // Which is what View<T>(gameObject, offset) does internally
    }
}

// Reset the watcher on a level load
LUNA_ON_LEVEL_LOAD() {
    g_started = false;
    g_last = -1.0f;
    g_watch = Re::Watch();
}