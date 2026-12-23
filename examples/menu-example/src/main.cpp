// The C++ behind the menu of ui-src/menu.as (docs/sdk.md, "Menus").
//
// The movie says "ready" each time the game (re)creates the main menu, asks
// for the numbers with "getFrames" and changes a setting with "setStep".
#include <luna/games/acit/game.h>
#include <luna/games/acit/ui.h>
#include <luna/luna.h>

using namespace Luna::Games::ACIT;

static std::uint32_t g_frames = 0;
static std::int32_t g_step = 1;

// fscommand("Luna.luna.menu_example.ready", "<clip path>"): the last line of
// the movie's script. A new movie knows nothing: send it everything.
LUNA_UI_COMMAND("ready", movie, args) {
    UI::Clip menu(movie, args[0]);
    menu.Invoke("setStep", g_step);
    Luna::Log("menu ready: %s", menu.Path());
}

// The movie asks: answer by calling one of its functions.
LUNA_UI_COMMAND("getFrames", movie, args) { UI::Clip(movie, args[0]).Invoke("setFrames", g_frames); }

// The movie changes something: "<clip path>|<step>".
LUNA_UI_COMMAND("setStep", movie, args) {
    g_step = args.AsInt(1, 1);
    UI::Clip(movie, args[0]).Invoke("setStep", g_step);
}

// Without being asked: while the menu is open, refresh it once per second.
LUNA_ON_FRAME() {
    g_frames += static_cast<std::uint32_t>(g_step);
    static int wait = 0;
    if (++wait < 60) return;
    wait = 0;
    UI::Clip menu = UI::FindClip("MainMenu");   // empty when the main menu is not loaded
    if (menu && menu.Get("isOpen").AsBool()) menu.Invoke("setFrames", g_frames);
}
