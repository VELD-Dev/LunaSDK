#include "lv2.h"

// Calls an lv2 entry descriptor {u32 code, u32 toc} with two arguments
// (lv2_call.S): a C++ function pointer is a 24-byte ELFv1 descriptor instead.
extern "C" std::int32_t luna_lv2_call(const void* descriptor, std::uint64_t a, std::uint64_t b);

namespace luna::lv2 {

namespace {

std::uint64_t sc(std::uint64_t n, std::uint64_t a1 = 0, std::uint64_t a2 = 0, std::uint64_t a3 = 0,
                 std::uint64_t a4 = 0, std::uint64_t a5 = 0, std::uint64_t a6 = 0) {
    register std::uint64_t r3 __asm__("3") = a1;
    register std::uint64_t r4 __asm__("4") = a2;
    register std::uint64_t r5 __asm__("5") = a3;
    register std::uint64_t r6 __asm__("6") = a4;
    register std::uint64_t r7 __asm__("7") = a5;
    register std::uint64_t r8 __asm__("8") = a6;
    register std::uint64_t r11 __asm__("11") = n;
    __asm__ __volatile__("sc"
                         : "+r"(r3), "+r"(r4), "+r"(r5), "+r"(r6), "+r"(r7), "+r"(r8), "+r"(r11)
                         :
                         : "r0", "r9", "r10", "r12", "lr", "ctr", "xer", "cr0", "cr1", "cr5", "cr6", "cr7",
                           "memory");
    return r3;
}

std::int32_t s32(std::uint64_t v) { return static_cast<std::int32_t>(v); }
std::uint64_t p(const void* x) { return static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(x)); }

}  // namespace

std::int32_t tty_write(const char* text, std::size_t size) {
    std::uint32_t written = 0;
    return s32(sc(kTtyWrite, 0, p(text), size, p(&written)));
}

std::int32_t open(const char* path, int flags, std::int32_t& fd) {
    // sysLv2FsOpen(path, oflags, &fd, mode, arg, argsize); mode 0666 for created files.
    return s32(sc(kFsOpen, p(path), static_cast<std::uint64_t>(flags), p(&fd), 0666, 0, 0));
}

std::int32_t read(std::int32_t fd, void* buffer, std::uint64_t size, std::uint64_t& got) {
    return s32(sc(kFsRead, static_cast<std::uint64_t>(fd), p(buffer), size, p(&got)));
}

std::int32_t write(std::int32_t fd, const void* data, std::uint64_t size, std::uint64_t& written) {
    return s32(sc(kFsWrite, static_cast<std::uint64_t>(fd), p(data), size, p(&written)));
}

std::int32_t close(std::int32_t fd) { return s32(sc(kFsClose, static_cast<std::uint64_t>(fd))); }

std::int32_t opendir(const char* path, std::int32_t& fd) { return s32(sc(kFsOpendir, p(path), p(&fd))); }

std::int32_t readdir(std::int32_t fd, Dirent& entry, std::uint64_t& got) {
    return s32(sc(kFsReaddir, static_cast<std::uint64_t>(fd), p(&entry), p(&got)));
}

std::int32_t closedir(std::int32_t fd) { return s32(sc(kFsClosedir, static_cast<std::uint64_t>(fd))); }

bool exists(const char* path) {
    // sysFSStat is 0x34 bytes (packed); room to spare.
    alignas(8) std::uint8_t stat[0x80];
    return s32(sc(kFsStat, p(path), p(stat))) == 0;
}

std::int32_t mkdir(const char* path) { return s32(sc(kFsMkdir, p(path), 0777)); }

std::int32_t prx_load(const char* path) { return s32(sc(kPrxLoadModule, p(path), 0, 0)); }

std::int32_t prx_start(std::int32_t id, std::int32_t& result, const void* argp) {
    // sys_prx_start_stop_module_option_t: size, cmd, entry, res, entry2.
    alignas(8) std::uint64_t opt[5] = {0x28, 1, 0, 0, 0};
    result = 0;
    std::int32_t r = s32(sc(kPrxStartModule, static_cast<std::uint64_t>(id), 0, p(opt)));
    if (r != 0) return r;
    if (opt[2] != ~std::uint64_t{0})
        result = luna_lv2_call(reinterpret_cast<const void*>(static_cast<std::uintptr_t>(opt[2])), 0,
                              static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(argp)));
    opt[1] = 2;
    opt[3] = static_cast<std::uint32_t>(result);   // as liblv2 passes it (zero-extended s32)
    return s32(sc(kPrxStartModule, static_cast<std::uint64_t>(id), 0, p(opt)));
}

}  // namespace luna::lv2
