// The mod side of LunaSDK, linked into every mod by luna_add_mod: module_start
// (keeps the loader's API, installs the LUNA_HOOK / LUNA_PREFIX /
// LUNA_POSTFIX hooks, calls Luna::OnLoad), Luna::Log, name resolution.
//
// module_start, module_stop and Luna::OnLoad are weak: a mod that defines its
// own module_start (C API, tests/ingame/hooks) gets nothing of this but the
// helpers.
#include <cstdarg>
#include <cstdint>

#include <luna/luna.h>
#include <luna/version.h>

#include "text.h"

extern "C" const Luna::detail::HookRecord __luna_hookreg_start[];   // sdk/prx/prx.ld
extern "C" const Luna::detail::HookRecord __luna_hookreg_end[];

namespace {
const LunaApi* g_api = nullptr;
LunaMod* g_self = nullptr;
}  // namespace

namespace Luna {

const LunaApi& Api() { return *g_api; }
LunaMod* Self() { return g_self; }

void Log(const char* format, ...) {
    char storage[256];
    luna::Buf b(storage, sizeof storage);
    va_list ap;
    va_start(ap, format);
    b.vfmt(format, ap);
    va_end(ap);
    if (g_api) g_api->log(g_self, b.c_str());
}

__attribute__((weak)) void OnLoad() {}

namespace detail {

bool resolve(const char* name, GameDescriptor& out) {
    std::uint32_t opd = g_api ? g_api->resolve(g_self, name) : 0;   // the loader logs failures
    if (!opd) return false;
    const auto* d = reinterpret_cast<const std::uint32_t*>(static_cast<std::uintptr_t>(opd));
    out.toc = d[1];
    out.env = 0;
    out.code = d[0];   // last: `code != 0` means resolved
    return true;
}

}  // namespace detail
}  // namespace Luna

extern "C" __attribute__((weak)) int module_start(std::uint64_t, void* argp) {
    const auto* s = static_cast<const LunaStart*>(argp);
    if (!s || s->magic != LUNA_START_MAGIC || !s->api || s->api->size < sizeof(LunaApi)) return -1;
    g_api = s->api;
    g_self = s->mod;
    // Each failure is logged by the loader with the reason; the mod's other
    // hooks still work.
    for (const auto* r = __luna_hookreg_start; r < __luna_hookreg_end; ++r)
        g_api->hook_function(g_self, r->name, r->prefix, r->postfix, nullptr, r->priority, nullptr);
    Luna::OnLoad();
    return 0;   // resident
}

extern "C" __attribute__((weak)) int module_stop(std::uint64_t, void*) { return 0; }
