#include "api.h"

#include <cstddef>

#include "hook.h"
#include "json.h"
#include "log.h"
#include "lv2.h"
#include "luna/version.h"
#include "manifest.h"
#include "text.h"

// json_parse hands the loader's nodes to mods as LunaJsonNode.
static_assert(sizeof(luna::json::Node) == sizeof(LunaJsonNode), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, integer) == offsetof(LunaJsonNode, integer), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, number) == offsetof(LunaJsonNode, number), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, text) == offsetof(LunaJsonNode, text), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, key) == offsetof(LunaJsonNode, key), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, first) == offsetof(LunaJsonNode, first), "LunaJsonNode layout");
static_assert(offsetof(luna::json::Node, count) == offsetof(LunaJsonNode, count), "LunaJsonNode layout");
static_assert(static_cast<int>(luna::json::Type::Float) == LUNA_JSON_FLOAT, "LunaJsonNode types");

namespace luna::api {

namespace {

constexpr std::size_t kPathMax = 512;

LunaGameInfo g_game{};
const char* g_usrdir = "";

const char* guid(LunaMod* mod) { return mod && mod->guid ? mod->guid : "?"; }

void api_log(LunaMod* mod, const char* text) { log::line("[%s] %s", guid(mod), text ? text : ""); }

std::int32_t api_hook_function(LunaMod* mod, const char* name, LunaHookFn prefix, LunaHookFn postfix,
                               void* user, std::int32_t priority, LunaHook** out) {
    std::int32_t r = hook::hook_function(mod, name, prefix, postfix, user, priority, out);
    if (r == LUNA_OK)
        log::line("%s hooks %s (priority %d)", guid(mod), name, priority);
    else
        log::line("%s cannot hook %s: %s", guid(mod), name ? name : "(null)", error_text(r));
    return r;
}

std::int32_t api_hook_vtable(LunaMod* mod, std::uint32_t class_id, std::uint32_t slot, LunaHookFn prefix,
                             LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out) {
    std::int32_t r = hook::hook_vtable(mod, class_id, slot, prefix, postfix, user, priority, out);
    if (r == LUNA_OK)
        log::line("%s hooks vtable slot %u of class %x (priority %d)", guid(mod), slot, class_id, priority);
    else
        log::line("%s cannot hook vtable slot %u of class %x: %s", guid(mod), slot, class_id, error_text(r));
    return r;
}

std::int32_t api_unhook(LunaHook* h) {
    LunaMod* mod = hook::owner(h);
    std::int32_t r = hook::unhook(h);
    if (r == LUNA_OK) log::line("%s removed a hook", guid(mod));
    return r;
}

std::uint32_t api_resolve(LunaMod* mod, const char* name) {
    std::uint32_t opd = hook::resolve(name);
    if (!opd) log::line("%s cannot resolve %s", guid(mod), name ? name : "(null)");
    return opd;
}

const char* api_mod_guid(LunaMod* mod) { return guid(mod); }

std::uint32_t api_resolve_global(LunaMod* mod, const char* name) {
    std::uint32_t a = hook::resolve_global(name);
    if (!a) log::line("%s cannot resolve the global %s", guid(mod), name ? name : "(null)");
    return a;
}

// USRDIR/mods/<folder>/<path> or USRDIR/modconfigs/<path>.
bool full_path(LunaMod* mod, std::int32_t root, const char* path, Buf& out, bool allow_root) {
    if (!mod || !path) return false;
    Str rel(path);
    if (!(rel.n == 0 ? allow_root : valid_relative_path(rel))) return false;
    if (root == LUNA_ROOT_MOD && mod->folder)
        out.fmt("%s/mods/%s", g_usrdir, mod->folder);
    else if (root == LUNA_ROOT_CONFIG)
        out.fmt("%s/modconfigs", g_usrdir);
    else
        return false;
    if (rel.n) out.add('/').add(rel);
    return !out.truncated();
}

std::int32_t read_whole(const char* p, void* buffer, std::uint32_t capacity, std::uint32_t* size) {
    if (!buffer && capacity) return LUNA_E_ARGS;
    std::int32_t fd;
    if (lv2::open(p, lv2::kOpenRead, fd) != 0) return LUNA_E_IO;
    auto* out = static_cast<char*>(buffer);
    std::uint32_t n = 0;
    std::int32_t r = LUNA_OK;
    while (true) {
        std::uint64_t got = 0;
        if (n == capacity) {   // full: one more byte means too large
            char extra;
            if (lv2::read(fd, &extra, 1, got) != 0) r = LUNA_E_IO;
            else if (got) r = LUNA_E_TOO_LARGE;
            break;
        }
        if (lv2::read(fd, out + n, capacity - n, got) != 0) {
            r = LUNA_E_IO;
            break;
        }
        if (got == 0) break;
        n += static_cast<std::uint32_t>(got);
    }
    lv2::close(fd);
    if (size) *size = n;
    return r;
}

std::int32_t api_file_read(LunaMod* mod, std::int32_t root, const char* path, void* buffer, std::uint32_t capacity,
                           std::uint32_t* size) {
    char p[kPathMax];
    Buf b(p, sizeof p);
    if (!full_path(mod, root, path, b, false)) return LUNA_E_PATH;
    return read_whole(p, buffer, capacity, size);
}

std::int32_t api_file_write(LunaMod* mod, std::int32_t root, const char* path, const void* data,
                            std::uint32_t size) {
    char p[kPathMax];
    Buf b(p, sizeof p);
    if (!full_path(mod, root, path, b, false)) return LUNA_E_PATH;
    if (!data && size) return LUNA_E_ARGS;
    // The folders on the way, from the root on (existing ones fail; fine).
    std::size_t start = b.size() - cstrlen(path);
    if (root == LUNA_ROOT_CONFIG) {
        p[start - 1] = '\0';
        lv2::mkdir(p);
        p[start - 1] = '/';
    }
    for (std::size_t i = start; p[i]; ++i) {
        if (p[i] != '/') continue;
        p[i] = '\0';
        lv2::mkdir(p);
        p[i] = '/';
    }
    std::int32_t fd;
    if (lv2::open(p, lv2::kOpenWrite | lv2::kOpenCreate | lv2::kOpenTruncate, fd) != 0) return LUNA_E_IO;
    const auto* in = static_cast<const char*>(data);
    std::uint32_t n = 0;
    std::int32_t r = LUNA_OK;
    while (n < size) {
        std::uint64_t written = 0;
        if (lv2::write(fd, in + n, size - n, written) != 0 || written == 0) {
            r = LUNA_E_IO;
            break;
        }
        n += static_cast<std::uint32_t>(written);
    }
    lv2::close(fd);
    return r;
}

std::int32_t api_file_list(LunaMod* mod, std::int32_t root, const char* path, LunaDirFn fn, void* user) {
    char p[kPathMax];
    Buf b(p, sizeof p);
    if (!full_path(mod, root, path, b, true)) return LUNA_E_PATH;
    if (!fn) return LUNA_E_ARGS;
    std::int32_t dir;
    if (lv2::opendir(p, dir) != 0) return LUNA_E_IO;
    static lv2::Dirent entry;   // 1 KiB: not on the caller's stack
    char name[257];
    while (true) {
        std::uint64_t got = 0;
        if (lv2::readdir(dir, entry, got) != 0 || got == 0) break;
        Str n(entry.name, entry.name_length);
        if (n == Str(".") || n == Str("..")) continue;
        copy(name, sizeof name, n);
        fn(name, entry.type == lv2::kDirentDirectory ? 1 : 0, user);
    }
    lv2::closedir(dir);
    return LUNA_OK;
}

std::int32_t api_json_parse(char* text, std::uint32_t size, LunaJsonNode* nodes, std::uint32_t capacity,
                            LunaJsonError* error) {
    if (!text || !nodes || !capacity) return LUNA_E_ARGS;
    json::Document doc(reinterpret_cast<json::Node*>(nodes), capacity);
    json::Error e;
    if (doc.parse(text, size, e)) return static_cast<std::int32_t>(doc.size());
    if (error) *error = LunaJsonError{static_cast<std::uint32_t>(e.line), static_cast<std::uint32_t>(e.column), e.message};
    return e.too_many ? LUNA_E_TOO_LARGE : LUNA_E_JSON;
}

std::int32_t api_hook_address(LunaMod* mod, std::uint32_t code, LunaHookFn prefix, LunaHookFn postfix, void* user,
                              std::int32_t priority, LunaHook** out) {
    std::int32_t r = mod && mod->unsafe ? hook::hook_code(mod, code, prefix, postfix, user, priority, out)
                                        : LUNA_E_UNSAFE;
    if (r == LUNA_OK)
        log::line("%s hooks the function at %x (unsafe, priority %d)", guid(mod), code, priority);
    else
        log::line("%s cannot hook the function at %x: %s", guid(mod), code, error_text(r));
    return r;
}

std::int32_t api_write_memory(LunaMod* mod, std::uint32_t address, const void* data, std::uint32_t size) {
    if (!mod || !mod->unsafe) {
        log::line("%s cannot write to %x: %s", guid(mod), address, error_text(LUNA_E_UNSAFE));
        return LUNA_E_UNSAFE;
    }
    if (!data && size) return LUNA_E_ARGS;
    hook::write_memory(address, data, size);
    return LUNA_OK;
}

const Mod* g_mods = nullptr;
std::size_t g_mod_count = 0;
std::size_t g_list[kMaxMods];   // load order, then the others
bool g_icon_movie[kMaxMods];     // per g_mods entry: .luna/icon.swf exists

const LunaConfigOps* g_config[kMaxMods];   // per g_mods entry: config_publish

std::uint32_t api_mod_count() { return static_cast<std::uint32_t>(g_mod_count); }

bool has_icon_movie(const Mod& m) {
    char p[kPathMax];
    Buf b(p, sizeof p);
    b.fmt("%s/mods/%s/.luna/icon.swf", g_usrdir, m.folder);
    std::int32_t fd;
    if (b.truncated() || lv2::open(p, lv2::kOpenRead, fd) != 0) return false;
    lv2::close(fd);
    return true;
}

std::int32_t api_mod_file_read(std::uint32_t index, const char* path, void* buffer, std::uint32_t capacity,
                               std::uint32_t* size) {
    if (!path || index >= g_mod_count) return LUNA_E_ARGS;
    if (!valid_relative_path(Str(path))) return LUNA_E_PATH;
    char p[kPathMax];
    Buf b(p, sizeof p);
    b.fmt("%s/mods/%s/%s", g_usrdir, g_mods[g_list[index]].folder, path);
    if (b.truncated()) return LUNA_E_PATH;
    return read_whole(p, buffer, capacity, size);
}

std::int32_t api_mod_info(std::uint32_t index, LunaModInfo* out) {
    if (!out || index >= g_mod_count) return LUNA_E_ARGS;
    const Mod& m = g_mods[g_list[index]];
    const Manifest& f = m.manifest;
    *out = LunaModInfo{};
    out->guid = f.guid[0] ? f.guid : m.folder;
    out->name = f.name[0] ? f.name : m.folder;
    out->author = f.author;
    out->description = f.description;
    out->version = f.version_text;
    out->folder = m.folder;
    out->module = f.module;
    out->icon = f.icon;
    out->reason = m.reason;
    out->state = m.loaded ? LUNA_MOD_LOADED : (m.skipped || !m.has_manifest) ? LUNA_MOD_FAILED : LUNA_MOD_PENDING;
    out->unsafe = f.unsafe;
    out->has_ui = f.ui.present;
    out->has_icon_movie = g_icon_movie[g_list[index]];
    out->inject_count = static_cast<std::uint32_t>(f.ui.inject_count);
    for (std::size_t i = 0; i < f.ui.inject_count; ++i)
        out->injects[i] = LunaUiInject{f.ui.injects[i].screen, f.ui.injects[i].movie};
    out->override_count = static_cast<std::uint32_t>(f.ui.override_count);
    for (std::size_t i = 0; i < f.ui.override_count; ++i)
        out->overrides[i] = LunaUiOverride{f.ui.overrides[i].game_file, f.ui.overrides[i].path};
    out->lang = f.ui.lang;
    return LUNA_OK;
}

std::int32_t api_hook_table(LunaMod* mod, const char* vtable_global, std::uint32_t slot, LunaHookFn prefix,
                            LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out) {
    std::int32_t r = hook::hook_table(mod, vtable_global, slot, prefix, postfix, user, priority, out);
    if (r == LUNA_OK)
        log::line("%s hooks %s slot %u (priority %d)", guid(mod), vtable_global, slot, priority);
    else
        log::line("%s cannot hook %s slot %u: %s", guid(mod), vtable_global ? vtable_global : "?", slot,
                  error_text(r));
    return r;
}

std::int32_t api_config_publish(LunaMod* mod, const LunaConfigOps* ops) {
    if (!mod || !ops || ops->size < sizeof(LunaConfigOps)) return LUNA_E_ARGS;
    for (std::size_t k = 0; k < g_mod_count; ++k)
        if (g_mods[g_list[k]].manifest.guid == mod->guid) {   // the same string, not an equal one
            g_config[g_list[k]] = ops;
            return LUNA_OK;
        }
    return LUNA_E_ARGS;
}

// Not those of a mod that failed to start: its module is gone.
const LunaConfigOps* api_mod_config(std::uint32_t index) {
    return index < g_mod_count && g_mods[g_list[index]].loaded ? g_config[g_list[index]] : nullptr;
}

const LunaApi kApi = {
    sizeof(LunaApi), LUNA_API_VERSION, api_log, api_hook_function, api_hook_vtable, api_unhook,
    hook::call_original, api_resolve,
    &g_game, api_mod_guid, api_resolve_global, api_file_read, api_file_write, api_file_list, api_json_parse,
    api_hook_address, api_write_memory,
    api_mod_count, api_mod_info, api_hook_table, api_mod_file_read,
    api_config_publish, api_mod_config,
};

}  // namespace

void init(const LunaGameInfo& game, const char* usrdir) {
    g_game = game;
    g_usrdir = usrdir;
}

const LunaApi& table() { return kApi; }

void set_mods(const Mod* mods, std::size_t count, const std::size_t* order, std::size_t order_count) {
    g_mods = mods;
    g_mod_count = 0;
    for (std::size_t i = 0; i < count && i < kMaxMods; ++i) g_icon_movie[i] = has_icon_movie(mods[i]);
    for (std::size_t k = 0; k < order_count && g_mod_count < kMaxMods; ++k) g_list[g_mod_count++] = order[k];
    for (std::size_t i = 0; i < count && g_mod_count < kMaxMods; ++i) {
        bool planned = false;
        for (std::size_t k = 0; k < order_count; ++k) planned = planned || order[k] == i;
        if (!planned) g_list[g_mod_count++] = i;
    }
}

const char* error_text(std::int32_t error) {
    switch (error) {
        case LUNA_OK: return "ok";
        case LUNA_E_ARGS: return "invalid argument";
        case LUNA_E_NO_SYMBOL: return "no verified or named function of that name in this game version";
        case LUNA_E_NO_STUB: return "the function has no hook stub in the Luna RPCS3 patch: run `luna sync`";
        case LUNA_E_NO_VTABLE: return "no vtable for that class, or slot out of range";
        case LUNA_E_FULL: return "too many hooks";
        case LUNA_E_UNSAFE: return "only an unsafe mod (manifest \"unsafe\": true) may do this";
        case LUNA_E_PATH: return "invalid path";
        case LUNA_E_IO: return "cannot open, read or write the file";
        case LUNA_E_TOO_LARGE: return "too large";
        case LUNA_E_JSON: return "invalid JSON";
        default: return "unknown error";
    }
}

}  // namespace luna::api
