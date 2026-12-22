// Which mods load, and in which order.
//
// A mod is skipped, with the reason, when its manifest is missing or
// invalid, it targets another game, it needs a newer API, it is unsafe and was
// built against another EBOOT, its guid is already
// taken by a mod in an earlier folder (folders are read in name order), or a
// dependency is missing, outside the required version range, skipped or in a
// cycle. The others load
// dependencies first; among the mods whose dependencies are met, the lowest
// priority, then the smallest guid (byte order), loads first.
#ifndef LUNA_LOADER_CORE_ORDER_H
#define LUNA_LOADER_CORE_ORDER_H

#include <cstddef>
#include <cstdint>

#include "manifest.h"
#include "text.h"

namespace luna {

constexpr std::size_t kMaxMods = 64;
constexpr std::size_t kReasonMax = 160;

struct Mod {
    char folder[kFileMax] = {};
    bool has_manifest = false;   // false: the reason says why
    Manifest manifest;
    bool skipped = false;
    bool loaded = false;         // started (or UI-only)
    char reason[kReasonMax] = {};
};

struct Target {
    Str title_id;                // "NPUA80966"
    AppVersion app_ver;          // 01.20
    std::int32_t api;            // the loader's LUNA_API_VERSION
    Str eboot_sha1;              // of the running EBOOT (unsafe mods load only on theirs)
};

// Decides for mods[0..count): sets skipped/reason, and writes the indices of
// the mods to load, in order, to order[]. Returns how many.
std::size_t plan_load_order(Mod* mods, std::size_t count, const Target& target, std::size_t* order);

// After mods[failed] failed to load: skips, with a reason, every mod in
// order[from..order_count) that depends on it, directly or not. Returns how many.
std::size_t skip_dependents(Mod* mods, std::size_t mod_count, const std::size_t* order, std::size_t from,
                            std::size_t order_count, std::size_t failed);

// Sorts mods[0..count) by folder name (byte order).
void sort_by_folder(Mod* mods, std::size_t count);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_ORDER_H
