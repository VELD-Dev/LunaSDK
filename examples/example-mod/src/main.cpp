// Your mod starts here. The API: docs/sdk.md in LunaSDK. What the game
// exposes: <luna/games/acit/functions.h>, globals.h, classes.h, game.h.
#include <luna/luna.h>
#include <luna/games/acit/game.h>

using namespace Luna::Games::ACIT;

void Luna::OnLoad() {
    Luna::Log("loaded");
    ConfigFile config = ConfigManager::InitConfig();
    ConfigEntry<int> entry = config.Bind<int>("value_a", 10, "A value stored in a config file that can be used anywhere.");
}