/*
 * The loader's API for mods, C ABI (docs/hooks.md).
 *
 * The loader calls each mod's module_start(argc, argp) with argp pointing to
 * a LunaStart. Phase 6 builds the C++ API (LUNA_HOOK, ...) on top of this;
 * until then, test mods use it directly.
 *
 * Hooks
 *   A hook adds a prefix and/or a postfix to a game function:
 *     - prefixes run first, in priority order (lower first, then load order);
 *       they may change the arguments (ctx->gpr, ctx->fpr), set
 *       ctx->skip_original, and set the result (ctx->ret, ctx->fret);
 *     - a prefix may also call call_original(ctx): that runs the rest of
 *       the chain at once (the later prefixes, then the original) with
 *       ctx's arguments, and returns with its result in ctx. This is how a
 *       hook wraps the call (LUNA_HOOK's original()). The rest of the chain
 *       runs once: after a prefix that ran it, the walk stops;
 *     - the original runs at the end of the prefixes, unless a prefix set
 *       skip_original (the later prefixes still run);
 *     - postfixes run last, same order; they may change the result.
 *   Two kinds of target:
 *     - hook_function(name): a code hook, every call of the function. In
 *       RPCS3 the function needs a stub in the Luna patch: declare it with
 *       LUNA_CODE_HOOK_TARGET(name) and run `luna sync` after installing
 *       the mod; otherwise LUNA_E_NO_STUB;
 *     - hook_vtable(class, slot): a table hook, the virtual calls that go
 *       through that class's vtable slot. No stub needed.
 *   Supported signatures: up to 8 integer/pointer and 13 float arguments in
 *   registers, an integer/pointer or float result. Not supported: arguments
 *   on the stack, vector arguments, variadic functions.
 */
#ifndef LUNA_LOADER_API_H
#define LUNA_LOADER_API_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define LUNA_START_MAGIC 0x4C554E41u /* "LUNA" */

/* Errors (negative int32_t). */
#define LUNA_OK              0
#define LUNA_E_ARGS         -1  /* invalid argument */
#define LUNA_E_NO_SYMBOL    -2  /* no verified or named function of that name in this game version */
#define LUNA_E_NO_STUB      -3  /* the function has no hook stub: run `luna sync` */
#define LUNA_E_NO_VTABLE    -4  /* no vtable for that class, or slot out of range */
#define LUNA_E_FULL         -5  /* too many hooks */

typedef struct LunaHookContext {
    uint64_t gpr[8];        /* 0x00 r3..r10: integer and pointer arguments */
    double fpr[13];         /* 0x40 f1..f13: float arguments */
    uint64_t ret;           /* 0xA8 r3 on return */
    double fret;            /* 0xB0 f1 on return */
    uint32_t skip_original; /* 0xB8 set by a prefix: do not run the original */
    uint32_t _ran_from;     /* 0xBC loader: deepest position the rest of the chain ran from */
    uint32_t _site;         /* 0xC0 loader */
    uint32_t _orig_code;    /* 0xC4 loader */
    uint32_t _orig_toc;     /* 0xC8 loader */
    uint32_t _pos;          /* 0xCC loader: position of the running prefix in the chain */
} LunaHookContext;

typedef void (*LunaHookFn)(LunaHookContext* ctx, void* user);
typedef struct LunaMod LunaMod;    /* the calling mod, opaque */
typedef struct LunaHook LunaHook;  /* an installed hook, opaque */

typedef struct LunaApi {
    uint32_t size;          /* sizeof(LunaApi) of the loader */
    uint32_t api_version;   /* LUNA_API_VERSION of the loader */

    /* Writes "[<mod guid>] <text>" to the TTY and luna.log. */
    void (*log)(LunaMod* mod, const char* text);

    int32_t (*hook_function)(LunaMod* mod, const char* name, LunaHookFn prefix, LunaHookFn postfix,
                             void* user, int32_t priority, LunaHook** out);
    int32_t (*hook_vtable)(LunaMod* mod, uint32_t class_id, uint32_t slot, LunaHookFn prefix,
                           LunaHookFn postfix, void* user, int32_t priority, LunaHook** out);
    /* Removes the hook; the function behaves as before once no hook is left. */
    int32_t (*unhook)(LunaHook* hook);

    /* From a prefix: run the rest of the chain now (the later prefixes, then
       the original unless skipped), with ctx's arguments; the result is in
       ctx->ret / ctx->fret on return. Once per prefix call. */
    void (*call_original)(LunaHookContext* ctx);

    /* Address of the lv2 descriptor {u32 code, u32 toc} of the verified or
       named game function `name`, or 0 (unknown name, or no descriptor). */
    uint32_t (*resolve)(LunaMod* mod, const char* name);
} LunaApi;

typedef struct LunaStart {
    uint32_t magic;         /* LUNA_START_MAGIC */
    uint32_t size;          /* sizeof(LunaStart) of the loader */
    const LunaApi* api;
    LunaMod* mod;
} LunaStart;

/* Declares a code hook target: `luna sync` gives it a stub in the RPCS3
   patch. Use at file scope or in a function; repeats are fine. */
#define LUNA_CODE_HOOK_TARGET(name) \
    __asm__(".pushsection .luna.hooks,\"\",@progbits\n.asciz \"" #name "\"\n.popsection")

#ifdef __cplusplus
}
#endif

#endif /* LUNA_LOADER_API_H */
