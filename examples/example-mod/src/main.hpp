// Your mod starts here. The API: docs/sdk.md in LunaSDK. What the game
// exposes: <luna/games/acit/functions.h>, globals.h, classes.h, game.h.
#pragma once
#include <luna/luna.h>
#include <luna/games/acit/game.h>

using namespace Luna::Games::ACIT;

class ExampleMod {
public:
    static inline Luna::ConfigFile Config;
    static inline Luna::ConfigEntry<float> maxFps;

    static void OnLoad();
};

