/*
 * Phase 4 loader test mods: each writes one TTY line from module_start, so
 * the TTY shows the load order (docs/procedures/phase4-loader.md).
 * TEST_MOD_ID and TEST_MOD_RESULT are set by tests/ingame/CMakeLists.txt.
 */
#include <stdint.h>

static int32_t tty_write(const void *buf, uint32_t len)
{
    uint32_t written = 0;
    register uint64_t r3 __asm__("3") = 0;
    register uint64_t r4 __asm__("4") = (uint64_t)(uintptr_t)buf;
    register uint64_t r5 __asm__("5") = len;
    register uint64_t r6 __asm__("6") = (uint64_t)(uintptr_t)&written;
    register uint64_t r11 __asm__("11") = 403; /* TTY write */
    __asm__ __volatile__("sc"
                         : "+r"(r3), "+r"(r4), "+r"(r5), "+r"(r6), "+r"(r11)
                         :
                         : "r0", "r7", "r8", "r9", "r10", "r12", "lr", "ctr", "xer",
                           "cr0", "cr1", "cr5", "cr6", "cr7", "memory");
    return (int32_t)r3;
}

static const char message[] = "[LunaTest] module_start: " TEST_MOD_ID "\n";

int module_start(uint64_t argc, void *argv)
{
    (void)argc;
    (void)argv;
    tty_write(message, sizeof message - 1);
    return TEST_MOD_RESULT;
}

int module_stop(uint64_t argc, void *argv)
{
    (void)argc;
    (void)argv;
    return 0;
}
