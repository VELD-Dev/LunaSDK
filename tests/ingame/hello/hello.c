/*
 * Phase 0 "hello world" PRX: writes one line to the TTY from module_start.
 * Freestanding: no libc, no PSL1GHT library, only the LV2 syscall.
 */
#include <stdint.h>

#define SYSCALL_TTY_WRITE 403 /* PSL1GHT lv2/syscalls.h */

static int32_t tty_write(int32_t ch, const void *buf, uint32_t len, uint32_t *written)
{
    register uint64_t r3 __asm__("3") = (uint64_t)ch;
    register uint64_t r4 __asm__("4") = (uint64_t)(uintptr_t)buf;
    register uint64_t r5 __asm__("5") = len;
    register uint64_t r6 __asm__("6") = (uint64_t)(uintptr_t)written;
    register uint64_t r11 __asm__("11") = SYSCALL_TTY_WRITE;
    __asm__ __volatile__("sc"
                         : "+r"(r3), "+r"(r4), "+r"(r5), "+r"(r6), "+r"(r11)
                         :
                         : "r0", "r7", "r8", "r9", "r10", "r12", "lr", "ctr", "xer",
                           "cr0", "cr1", "cr5", "cr6", "cr7", "memory");
    return (int32_t)r3;
}

static const char message[] = "[LunaSDK] hello from a GCC-built PRX\n";

int module_start(uint64_t argc, void *argv)
{
    (void)argc;
    (void)argv;
    uint32_t written = 0;
    tty_write(0, message, sizeof message - 1, &written);
    return 0; /* SYS_PRX_RESIDENT */
}

int module_stop(uint64_t argc, void *argv)
{
    (void)argc;
    (void)argv;
    return 0;
}
