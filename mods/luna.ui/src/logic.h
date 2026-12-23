// The parts of luna.ui that do not touch the game (with luna/ui.h). Host-tested (tests/host/sdk/test_ui_logic.cpp).
#ifndef LUNA_UI_LOGIC_H
#define LUNA_UI_LOGIC_H

#include <cstddef>
#include <cstdint>

#include <luna/ui.h>

namespace luna_ui {

using namespace Luna::UICommon::detail;   // names, hashes, Text

/// "luna.<guid>.<key>:<variable path>" (the arguments of Localize2).
struct LocalizeRequest {
    std::int32_t mod = -1;      ///< index given to guid_at, -1: not a mod's key
    const char* key = nullptr;  ///< not NUL-terminated
    std::size_t key_size = 0;
    const char* variable = nullptr;
};

/// guid_at(i) is the guid of mod i. Guids may contain dots and be a prefix of
/// another one: the longest that fits wins.
template <class GuidAt>
LocalizeRequest parse_localize(const char* args, std::uint32_t mods, GuidAt guid_at) {
    LocalizeRequest r;
    const char* rest = after(args, "luna.");
    if (!rest) return r;
    std::size_t best = 0;
    for (std::uint32_t i = 0; i < mods; ++i) {
        const char* guid = guid_at(i);
        const char* key = after(rest, guid);
        const std::size_t n = length(guid);
        if (!key || *key != '.' || n <= best) continue;
        ++key;
        std::size_t k = 0;
        while (key[k] && key[k] != ':') ++k;
        if (!k || key[k] != ':' || !key[k + 1]) continue;
        best = n;
        r.mod = static_cast<std::int32_t>(i);
        r.key = key;
        r.key_size = k;
        r.variable = key + k + 1;
    }
    return r;
}

/// File name of a language's texts (ui/lang/<code>.json) for a PS3 system
/// language number (Language_Current).
inline const char* language_code(std::uint32_t language) {
    static const char* const kCodes[] = {"ja", "en", "fr", "es", "de", "it", "nl", "pt", "ru", "ko",
                                         "zh", "zh", "fi", "sv", "da", "no", "pl", "pt", "en"};
    return language < sizeof kCodes / sizeof kCodes[0] ? kCodes[language] : "en";
}

}  // namespace luna_ui

#endif  // LUNA_UI_LOGIC_H
