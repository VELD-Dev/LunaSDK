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
#include "../main.hpp"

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

// Triggered each frame
LUNA_ON_FRAME() {

    // Used to find where CLank's HP are
    if (const auto clank = Game::As<Clank>(Game::GetHero())) {
        if (const float hp = Lua::hero_get_health(Lua::get_hero());
            hp != g_last)
        {
            g_last = hp;
            Narrow(clank, hp);
        }
        g_watch.Poll();
    }

    if (const auto ratchet = Game::As<Ratchet>(Game::GetHero()))
    {
        // This checks if DOWN and CROSS are held, and then if R1 is pressed (hence jump + chronobomb)
        const auto decreaseCombo = Game::Controllers[0]->IsHeld(PadButton::Down | PadButton::Cross);
        const auto increaseCombo = Game::Controllers[0]->IsHeld(PadButton::Up | PadButton::Cross);
        const auto trigger = Game::Controllers[0]->IsPressed(PadButton::R1);

        float& hp = ratchet->hp;
        // Can also be gotten through Luna::Unsafe::View<float>(ratchet, 0x17F0);
        // but this is not recommended for known fields! Though it can be really helpful for reverse engineering,
        // or when the doxygen lints aren't up to date.

        // View gets a reference as well
        // Max HP are at offset 0x17F4 in Ratchet's class
        float& maxHp = ratchet->maxHP;
        // Formerly Luna::Unsafe::View<float>(ratchet, 0x17F4);
        // same as float* maxHp = reinterpret_cast<float*>(static_cast<uintptr_t>(ratchet.address() + 0x17F4));

        // If the buttons are pressed, then increase HP
        if (increaseCombo && trigger) {
            maxHp += 1.0f;
            Luna::Log("increased maxHp: %f", maxHp);
        }
        else if (decreaseCombo && trigger) {  // or decrease
            maxHp -= 1.0f;
            Luna::Log("decreased maxHp: %f", maxHp);
        }
    }
}

// Reset the watcher on a level load
LUNA_ON_LEVEL_LOAD() {
    g_started = false;
    g_last = -1.0f;
    g_watch = Re::Watch();

    Game::SetMaxFrameRate(maxFps);
}