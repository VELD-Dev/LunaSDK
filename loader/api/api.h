// The LunaApi table given to mods (sdk/include/luna/loader_api.h).
#ifndef LUNA_LOADER_API_API_H
#define LUNA_LOADER_API_API_H

#include <cstddef>
#include <cstdint>

#include "luna/loader_api.h"
#include "order.h"

struct LunaMod {
    const char* guid;
    const char* folder = nullptr;   // USRDIR/mods/<folder>
    bool unsafe = false;            // manifest "unsafe": true
};

namespace luna::api {

// The running game and its folders; set by the loader before any mod starts.
void init(const LunaGameInfo& game, const char* usrdir);
const LunaApi& table();
// The mod list for mod_count/mod_info: order[0..order_count) first, then the
// other mods[0..count). The arrays stay owned by the loader.
void set_mods(const Mod* mods, std::size_t count, const std::size_t* order, std::size_t order_count);
const char* error_text(std::int32_t error);

}  // namespace luna::api

#endif  // LUNA_LOADER_API_API_H
