// A mod's manifest, mods/<folder>/mod.json (docs/mod-manifest.md).
#ifndef LUNA_LOADER_CORE_MANIFEST_H
#define LUNA_LOADER_CORE_MANIFEST_H

#include <cstddef>
#include <cstdint>

#include "text.h"

namespace luna {

constexpr std::size_t kIdMax = 64;          // with the NUL
constexpr std::size_t kNameMax = 96;
constexpr std::size_t kFileMax = 128;
constexpr std::size_t kGameMax = 32;
constexpr std::size_t kMaxGames = 8;
constexpr std::size_t kMaxDependencies = 16;

struct Dependency {
    char id[kIdMax] = {};
    Version min;            // the oldest version accepted
};

struct Manifest {
    char id[kIdMax] = {};        // unique; what dependencies name
    char name[kNameMax] = {};    // display name (defaults to id)
    Version version;
    char version_text[24] = {};
    std::int32_t api = 0;        // minimum loader API version
    char games[kMaxGames][kGameMax] = {};
    std::size_t game_count = 0;
    std::int32_t priority = 0;   // lower loads first
    Dependency dependencies[kMaxDependencies];
    std::size_t dependency_count = 0;
    char module[kFileMax] = {};  // SPRX file in the mod's folder (default <id>.sprx)
    char icon[kFileMax] = {};    // optional PNG in the mod's folder
};

// Parses and validates mod.json. `text` is modified. On failure, writes one
// line to `error` ("line 3, column 5: ..." or "'version': ...").
bool parse_manifest(char* text, std::size_t size, Manifest& out, Buf& error);

// Whether `entry` of a manifest's "games" names this game: its key ("acit")
// or its exact version ("NPUA80966-01.20").
bool game_matches(Str entry, Str game_key, Str title_id, Str app_ver);

// An id or file name a manifest may use: [A-Za-z0-9_.-], not starting with
// '.', and (file names) no '/'.
bool valid_id(Str s);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_MANIFEST_H
