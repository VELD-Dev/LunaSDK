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

// A function by name: the 64-bit FNV-1a hash of its name (hash_name), its
// code address and its .opd descriptor (0 if none). Sorted by hash.
struct FunctionEntry {
    std::uint64_t hash;
    std::uint32_t code;
    std::uint32_t opd;
};

// A verified or named global: its address. Sorted by hash.
struct GlobalEntry {
    std::uint64_t hash;
    std::uint32_t address;
};

// A class's vtable in the EBOOT's static data. Sorted by class.
struct VtableEntry {
    std::uint16_t class_id;
    std::uint16_t slots;
    std::uint32_t address;
};

struct GameVersion {
    const char* game;       // decls/<game>: "acit"
    const char* title;      // "Ratchet & Clank Future: A Crack in Time"
    const char* title_id;   // "NPUA80966"
    const char* app_ver;    // "01.20"
    const char* eboot_sha1;
    const CheckWord* checks;
    std::size_t check_count;
    const FunctionEntry* functions;
    std::size_t function_count;
    const VtableEntry* vtables;
    std::size_t vtable_count;
    std::uint32_t toc = 0;                     // the game's r2 (most functions')
    const GlobalEntry* globals = nullptr;
    std::size_t global_count = 0;
};

constexpr std::uint64_t hash_name(const char* s, std::size_t n) {
    std::uint64_t h = 0xCBF29CE484222325ull;
    for (std::size_t i = 0; i < n; ++i) h = (h ^ static_cast<unsigned char>(s[i])) * 0x100000001B3ull;
    return h;
}

// nullptr if the version has no function or class of that name or number.
const FunctionEntry* find_function(const GameVersion& g, std::uint64_t hash);
const VtableEntry* find_vtable(const GameVersion& g, std::uint32_t class_id);
const GlobalEntry* find_global(const GameVersion& g, std::uint64_t hash);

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
