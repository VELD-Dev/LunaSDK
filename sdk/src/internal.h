// Shared by the SDK runtime's files (sdk/src); not part of the API.
#ifndef LUNA_SDK_SRC_INTERNAL_H
#define LUNA_SDK_SRC_INTERNAL_H

#include <luna/loader_api.h>

namespace Luna::detail {

// After OnLoad: writes the config file if a bound key was missing or invalid.
void config_after_load();

}  // namespace Luna::detail

#endif  // LUNA_SDK_SRC_INTERNAL_H
