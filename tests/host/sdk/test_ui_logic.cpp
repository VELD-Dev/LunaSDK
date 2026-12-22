// Host tests of luna.ui's game-independent part (mods/luna.ui/src/logic.h).
#include <cstdio>
#include <cstring>
#include <string>

#include "logic.h"

static int g_checks = 0, g_failures = 0;
#define CHECK(c)                                                              \
    do {                                                                      \
        ++g_checks;                                                           \
        if (!(c)) {                                                           \
            ++g_failures;                                                     \
            std::fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #c); \
        }                                                                     \
    } while (0)

using namespace luna_ui;

static std::string clip(const char* guid, std::uint32_t nth) {
    Text<64> t;
    clip_name(t, guid, nth);
    return t.c_str();
}

int main() {
    // The value read in the running game for the main menu's file.
    CHECK(hash("/scaleform/mainmenu.swf") == 0x1A061CB7u);
    CHECK(hash("") == 5381u);

    CHECK(clip("luna.mods_screen", 1) == "luna_luna_mods_screen");
    CHECK(clip("a-b.C9", 1) == "luna_a_b_C9");
    CHECK(clip("a", 12) == "luna_a_12");

    CHECK(equal_no_case("MainMenu", "mainmenu") && !equal_no_case("MainMenu", "mainmenu2"));
    CHECK(equal("a", "a") && !equal("a", "ab") && !equal("ab", "a") && !equal("a", "A"));
    CHECK(!after("Lun", "Luna.") && std::strcmp(after("Luna.x", "Luna."), "x") == 0);

    Text<4> cut;
    CHECK(cut.add("abc").ok() && !cut.add("d").ok() && std::strcmp(cut.c_str(), "abc") == 0);
    Text<16> n;
    CHECK(std::strcmp(n.number(0).add(" ").number(4294967295u).c_str(), "0 4294967295") == 0);

    static const char* const guids[] = {"luna", "luna.mods_screen", "veld.mod"};
    const auto at = [](std::uint32_t i) { return guids[i]; };
    auto r = parse_localize("luna.luna.mods_screen.none:_level0.clip.str_none", 3, at);
    CHECK(r.mod == 1 && std::string(r.key, r.key_size) == "none");
    CHECK(r.variable && std::strcmp(r.variable, "_level0.clip.str_none") == 0);
    r = parse_localize("luna.veld.mod.a.b:x", 3, at);
    CHECK(r.mod == 2 && std::string(r.key, r.key_size) == "a.b");
    CHECK(parse_localize("luna.other.a:x", 3, at).mod == -1);
    CHECK(parse_localize("luna.veld.mod.a", 3, at).mod == -1);      // no variable
    CHECK(parse_localize("luna.veld.mod.a:", 3, at).mod == -1);
    CHECK(parse_localize("luna.veld.mod.:x", 3, at).mod == -1);     // no key
    CHECK(parse_localize("UI_START:x", 3, at).mod == -1);           // the game's own keys

    CHECK(equal(language_code(1), "en") && equal(language_code(2), "fr") && equal(language_code(15), "no"));
    CHECK(equal(language_code(99), "en"));

    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures != 0;
}
