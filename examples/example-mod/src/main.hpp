// Your mod starts here. The API: docs/sdk.md in LunaSDK. What the game
// exposes: <luna/games/acit/functions.h>, globals.h, classes.h, game.h.
#include <luna/luna.h>
#include <luna/games/acit/game.h>

using namespace Luna::Games::ACIT;

inline Luna::ConfigFile Config;
inline Luna::ConfigEntry<float> maxFps;

void Luna::OnLoad() {
    Log("loaded");
    Config = ConfigManager::InitConfig();
    maxFps = Config.Bind<float>("max_framerate", 60.0f, "Maximum framerate.");
}