/*
 * hook-b (priority 10, loaded after hook-a), chained with it on both targets:
 *   - code hook, postfix on Class_SizeOf: for PROBE_CLASS, adds 0x234 to the
 *     result (hook-a's 0x1000 -> 0x1234);
 *   - table hook, postfix on Ratchet's Update: at the 60th call, calls
 *     Class_SizeOf itself through the hooked function, with PROBE_CLASS
 *     (expected 0x1234) and class 0x869 (expected 0x1AC0, the original's
 *     result, docs/procedures/acit-class-table.md); logs at the 1200th call,
 *     after hook-a removed its own Update hook.
 *   - asks for a code hook on Class_IsA without declaring it: refused, the
 *     loader says to run `luna sync`.
 */
#include "hook_test.h"

LUNA_CODE_HOOK_TARGET(Class_SizeOf);

/* loader/core/lv2_call.S, linked into this mod: calls an lv2 descriptor. */
extern int32_t luna_lv2_call(const void* descriptor, uint64_t a, uint64_t b);

static uint32_t g_sizeof_opd;
static uint32_t g_frames;

static void sizeof_postfix(LunaHookContext* ctx, void* user)
{
    (void)user;
    if ((uint32_t)ctx->gpr[0] != PROBE_CLASS) return;
    log_hex("Class_SizeOf postfix: probe class, result before +0x234: ", (uint32_t)ctx->ret);
    ctx->ret += 0x234;
}

static void update_postfix(LunaHookContext* ctx, void* user)
{
    (void)ctx;
    (void)user;
    ++g_frames;
    if (g_frames == 60) {
        const void* d = (const void*)(uintptr_t)g_sizeof_opd;
        log_hex("Class_SizeOf(probe) returned (expected 0x00001234): ", (uint32_t)luna_lv2_call(d, PROBE_CLASS, 0));
        log_hex("Class_SizeOf(0x869) returned (expected 0x00001AC0): ", (uint32_t)luna_lv2_call(d, 0x869, 0));
    }
    if (g_frames == 1200) g_api->log(g_mod, "Ratchet Update postfix: still called at the 1200th frame");
}

static void unused(LunaHookContext* ctx, void* user)
{
    (void)ctx;
    (void)user;
}

int module_start(uint64_t argc, void* argp)
{
    (void)argc;
    if (start(argp) != 0) return -1;
    g_sizeof_opd = g_api->resolve(g_mod, "Class_SizeOf");
    if (!g_sizeof_opd) return -1;
    if (g_api->hook_function(g_mod, "Class_SizeOf", 0, sizeof_postfix, 0, 10, 0) != LUNA_OK) return -1;
    if (g_api->hook_vtable(g_mod, RATCHET_CLASS, UPDATE_SLOT, 0, update_postfix, 0, 10, 0) != LUNA_OK) return -1;
    int32_t r = g_api->hook_function(g_mod, "Class_IsA", unused, 0, 0, 0, 0);
    log_hex("Class_IsA without a stub: result (expected 0xFFFFFFFD, LUNA_E_NO_STUB) ", (uint32_t)r);
    return 0;
}

int module_stop(uint64_t argc, void* argp)
{
    (void)argc;
    (void)argp;
    return 0;
}
