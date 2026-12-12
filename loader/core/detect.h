// Game and version detection: each supported EBOOT has a list of (address,
// word) pairs from its symbol file, words of its code the loader reads in
// memory. The generated table (games.gen.cpp, tools/symbols/gamestable.py)
// lists them.
#ifndef LUNA_LOADER_CORE_DETECT_H
#define LUNA_LOADER_CORE_DETECT_H

#include <cstddef>
#include <cstdint>

namespace luna {

struct CheckWord {
    std::uint32_t address;
    std::uint32_t word;
};

struct GameVersion {
    const char* game;       // decls/<game>: "acit"
    const char* title;      // "Ratchet & Clank Future: A Crack in Time"
    const char* title_id;   // "NPUA80966"
    const char* app_ver;    // "01.20"
    const char* eboot_sha1;
    const CheckWord* checks;
    std::size_t check_count;
};

extern const GameVersion kGameVersions[];
extern const std::size_t kGameVersionCount;

// read32(address, &word) reads the running game's memory; false if the
// address cannot be read.
using Read32 = bool (*)(std::uint32_t address, std::uint32_t& word);

struct Detection {
    const GameVersion* game = nullptr;   // the match, or nullptr
    // Without a match: the closest candidate and how many of its words matched.
    const GameVersion* closest = nullptr;
    std::size_t closest_matched = 0;
};

// The game version whose every check word matches.
Detection detect(const GameVersion* table, std::size_t count, Read32 read32);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_DETECT_H
