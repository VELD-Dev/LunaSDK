// The LunaApi table given to mods (sdk/include/luna/loader_api.h).
#ifndef LUNA_LOADER_API_API_H
#define LUNA_LOADER_API_API_H

#include <cstdint>

#include "luna/loader_api.h"

struct LunaMod {
    const char* guid;
};

namespace luna::api {

const LunaApi& table();
const char* error_text(std::int32_t error);

}  // namespace luna::api

#endif  // LUNA_LOADER_API_API_H
