// LunaSDK: files of a mod (docs/sdk.md, "Files"). Included by <luna/luna.h>.
//
// Paths are relative to a root: the mod's own folder (USRDIR/mods/<folder>/,
// where its mod.json and data files are) or the config folder
// (USRDIR/modconfigs/). Names of [A-Za-z0-9_.-] joined by '/'; no "..".
// The loader does the file system work.
//
// Hand-written on purpose: SDK API, not game declarations (rule 9).

#ifndef LUNA_FILES_H
#define LUNA_FILES_H

#include <cstdint>
#include <utility>

#include <luna/loader_api.h>

namespace Luna::Files {

enum class Root : std::int32_t {
    Mod = LUNA_ROOT_MOD,         ///< USRDIR/mods/<the mod's folder>/
    Config = LUNA_ROOT_CONFIG,   ///< USRDIR/modconfigs/
};

/// Results are LUNA_OK (0) or a negative LUNA_E_* code; ErrorText names it.
const char* ErrorText(std::int32_t result);

/// Reads the whole file into buffer; `size` is its size. LUNA_E_TOO_LARGE
/// (size = capacity) if it does not fit.
std::int32_t Read(const char* path, void* buffer, std::uint32_t capacity, std::uint32_t& size,
                  Root root = Root::Mod);
/// The same, NUL-terminated (at most capacity - 1 characters).
std::int32_t ReadText(const char* path, char* buffer, std::uint32_t capacity, Root root = Root::Mod);

/// Creates or replaces the file, and the folders on its path.
std::int32_t Write(const char* path, const void* data, std::uint32_t size, Root root = Root::Mod);
std::int32_t WriteText(const char* path, const char* text, Root root = Root::Mod);

/// Calls fn(name, is_folder) for each entry of the folder ("" = the root).
std::int32_t List(const char* path, void (*fn)(const char* name, bool is_folder, void* user), void* user,
                  Root root = Root::Mod);
template <class F>
std::int32_t List(const char* path, F&& fn, Root root = Root::Mod) {
    return List(
        path, [](const char* name, bool is_folder, void* user) { (*static_cast<F*>(user))(name, is_folder); },
        static_cast<void*>(&fn), root);
}

}  // namespace Luna::Files

#endif  // LUNA_FILES_H
