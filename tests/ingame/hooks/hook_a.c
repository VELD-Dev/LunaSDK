/*
 * hook-a (priority 0, loaded first):
 *   - code hook, prefix on Class_SizeOf: for PROBE_CLASS, skips the original
 *     and returns 0x1000;
 *   - table hook, prefix on Ratchet's Update (class 0xF7, slot 6): from the
 *     300th to the 479th call skips the original (Ratchet freezes for about
 *     three seconds), and removes itself at the 900th call.
 */
#include "hook_test.h"

LUNA_CODE_HOOK_TARGET(Class_SizeOf);

static LunaHook* g_update_hook;
static uint32_t g_frames;

static void sizeof_prefix(LunaHookContext* ctx, void* user)
{
    (void)user;
    if ((uint32_t)ctx->gpr[0] != PROBE_CLASS) return;
    g_api->log(g_mod, "Class_SizeOf prefix: probe class, skipping the original, result 0x1000");
    ctx->skip_original = 1;
    ctx->ret = 0x1000;
}

static void update_prefix(LunaHookContext* ctx, void* user)
{
    (void)user;
    ++g_frames;
    if (g_frames == 1) log_hex("Ratchet Update prefix: first call, r3 = ", (uint32_t)ctx->gpr[0]);
    if (g_frames == 300) g_api->log(g_mod, "Ratchet Update prefix: skipping the original (Ratchet freezes)");
    if (g_frames == 480) g_api->log(g_mod, "Ratchet Update prefix: original runs again");
    if (g_frames >= 300 && g_frames < 480) ctx->skip_original = 1;
    if (g_frames == 900) {
        int32_t r = g_api->unhook(g_update_hook);
        log_hex("Ratchet Update prefix: removed itself, result ", (uint32_t)r);
    }
}

int module_start(uint64_t argc, void* argp)
{
    (void)argc;
    if (start(argp) != 0) return -1;
    if (g_api->hook_function(g_mod, "Class_SizeOf", sizeof_prefix, 0, 0, 0, 0) != LUNA_OK) return -1;
    if (g_api->hook_vtable(g_mod, RATCHET_CLASS, UPDATE_SLOT, update_prefix, 0, 0, 0, &g_update_hook) != LUNA_OK)
        return -1;
    return 0;   /* resident: the hooks stay */
}

int module_stop(uint64_t argc, void* argp)
{
    (void)argc;
    (void)argp;
    return 0;
}
