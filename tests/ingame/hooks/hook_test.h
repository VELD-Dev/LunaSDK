/*
 * Phase 5 hook test mods (docs/procedures/phase5-hooks.md): shared helpers.
 * Logging goes through the loader's API, so lines read "[Luna] [<guid>] ...".
 */
#ifndef HOOK_TEST_H
#define HOOK_TEST_H

#include <stdint.h>

#include <luna/loader_api.h>

/* Out of the class table: the original Class_SizeOf returns 0 for it, and
   only these test mods ever pass it (so changing its result is harmless). */
#define PROBE_CLASS 0x7FFF0001u
#define RATCHET_CLASS 0xF7u      /* class of Ratchet's update object (vtable 0xC30818) */
#define UPDATE_SLOT 6u           /* decls/acit/types.yaml: slot 6 is Update */

static const LunaApi* g_api;
static LunaMod* g_mod;

/* Builds "<text><hex>" in a buffer and logs it (no libc in a mod). */
static void log_hex(const char* text, uint32_t value)
{
    char buf[128];
    unsigned n = 0;
    while (*text && n < sizeof buf - 12) buf[n++] = *text++;
    buf[n++] = '0';
    buf[n++] = 'x';
    for (int shift = 28; shift >= 0; shift -= 4) buf[n++] = "0123456789ABCDEF"[(value >> shift) & 0xF];
    buf[n] = 0;
    g_api->log(g_mod, buf);
}

static int start(void* argp)
{
    const LunaStart* s = (const LunaStart*)argp;
    if (!s || s->magic != LUNA_START_MAGIC || !s->api || s->api->size < sizeof(LunaApi)) return -1;
    g_api = s->api;
    g_mod = s->mod;
    return 0;
}

#endif
