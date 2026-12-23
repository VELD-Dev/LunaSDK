// Build check of the menus' C++ API (luna/games/acit/ui.h): see
// tests/ingame/CMakeLists.txt. A test fixture, not an example mod.
#include <luna/games/acit/game.h>
#include <luna/games/acit/ui.h>
#include <luna/luna.h>

using namespace Luna::Games::ACIT;

LUNA_UI_COMMAND("ready", movie, args) {
    UI::Clip clip(movie, args[0]);
    clip.Invoke("show", "text", 1, 2.5f, true, nullptr, UI::Value());
    clip.Set("count", 3u);
}
LUNA_UI_COMMAND("buy", movie, args) { Luna::Log("%s %d", args[0], args.AsInt(1)); }

LUNA_ON_FRAME() {
    UI::Clip clip = UI::FindClip("MainMenu");
    if (!clip) return;
    UI::Value v;
    if (clip.InvokeResult(v, "total", 2)) Luna::Log("%d %s", static_cast<int>(v.AsNumber()), v.AsString("none"));
    if (clip.Get("isOpen").AsBool()) clip.GetMovie().Invoke("_root.play");
}
