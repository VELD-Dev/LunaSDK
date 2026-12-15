// A mod's manifest, mods/<folder>/mod.json (docs/mod-manifest.md).
#ifndef LUNA_LOADER_CORE_MANIFEST_H
#define LUNA_LOADER_CORE_MANIFEST_H

#include <cstddef>
#include <cstdint>

#include "text.h"
#include "version.h"

namespace luna {

constexpr std::size_t kGuidMax = 64;        // with the NUL
constexpr std::size_t kNameMax = 96;
constexpr std::size_t kFileMax = 128;       // folder and module names
constexpr std::size_t kIconMax = 160;       // a path inside the mod's folder
constexpr std::size_t kRangeTextMax = 48;
constexpr std::size_t kMaxGames = 16;
constexpr std::size_t kMaxDependencies = 16;

struct GameTarget {
    char title_id[10] = {};       // "NPUA80966"
    Range<AppVersion> versions;   // of its APP_VER
};

struct Dependency {
    char guid[kGuidMax] = {};
    Range<SemVer> versions;
    char range_text[kRangeTextMax] = {};   // as written, for messages ("" = any)
};

struct Manifest {
    char guid[kGuidMax] = {};    // unique; what dependencies name
    char name[kNameMax] = {};    // display name
    char author[kNameMax] = {};  // optional, free text ("A, B" for several)
    SemVer version;
    char version_text[64] = {};
    std::int32_t api = 0;        // minimum loader API version
    std::int32_t priority = 0;   // lower loads first
    bool unsafe = false;         // uses Luna::Unsafe (raw addresses, unknown symbols)
    char eboot_sha1[41] = {};    // the EBOOT an unsafe mod was built against ("" = none)
    GameTarget games[kMaxGames];
    std::size_t game_count = 0;
    Dependency dependencies[kMaxDependencies];
    std::size_t dependency_count = 0;
    char module[kFileMax] = {};  // SPRX file in the mod's folder (default <guid>.sprx)
    char icon[kIconMax] = {};    // optional, relative to the mod's folder
};

// Parses and validates mod.json. `text` is modified. On failure, writes one
// line to `error` ("line 3, column 5: ..." or "'version': ...").
bool parse_manifest(char* text, std::size_t size, Manifest& out, Buf& error);

// Whether the manifest targets this game version.
bool targets(const Manifest& m, Str title_id, const AppVersion& app_ver);

// A guid or file name: [A-Za-z0-9_.-], not starting with '.'.
bool valid_id(Str s);
// A relative path inside the mod's folder: names as valid_id joined by '/'.
bool valid_relative_path(Str s);
// A title ID: four capital letters and five digits ("NPUA80966").
bool valid_title_id(Str s);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_MANIFEST_H
