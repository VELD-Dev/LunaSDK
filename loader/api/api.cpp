#include "api.h"

#include "hook.h"
#include "log.h"
#include "luna/version.h"

namespace luna::api {

namespace {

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

const LunaApi kApi = {
    sizeof(LunaApi), LUNA_API_VERSION, api_log, api_hook_function, api_hook_vtable, api_unhook,
    hook::call_original, api_resolve,
};

}  // namespace

const LunaApi& table() { return kApi; }

const char* error_text(std::int32_t error) {
    switch (error) {
        case LUNA_OK: return "ok";
        case LUNA_E_ARGS: return "invalid argument";
        case LUNA_E_NO_SYMBOL: return "no verified or named function of that name in this game version";
        case LUNA_E_NO_STUB: return "the function has no hook stub in the Luna RPCS3 patch: run `luna sync`";
        case LUNA_E_NO_VTABLE: return "no vtable for that class, or slot out of range";
        case LUNA_E_FULL: return "too many hooks";
        default: return "unknown error";
    }
}

}  // namespace luna::api
