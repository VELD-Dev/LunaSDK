// Your mod starts here. The API: docs/sdk.md in LunaSDK. What the game
// exposes: <luna/games/acit/functions.h>, globals.h, classes.h, game.h.
#include <luna/luna.h>
#include <luna/games/acit/game.h>

using namespace Luna::Games::ACIT;

void Luna::OnLoad() {
    Luna::Log("loaded");
}
