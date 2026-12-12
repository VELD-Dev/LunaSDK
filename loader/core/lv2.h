// LV2 system calls the loader uses (PPU only). Numbers and argument orders
// from PSL1GHT (lv2/syscalls.h, sys/file.h); calling a module's lv2 entry
// descriptor, from the bootstrap's _sys_prx_start_module handshake.
#ifndef LUNA_LOADER_CORE_LV2_H
#define LUNA_LOADER_CORE_LV2_H

#include <cstddef>
#include <cstdint>

namespace luna::lv2 {

constexpr int kTtyWrite = 403;
constexpr int kPrxLoadModule = 480;
constexpr int kPrxStartModule = 481;
constexpr int kFsOpen = 801;
constexpr int kFsRead = 802;
constexpr int kFsWrite = 803;
constexpr int kFsClose = 804;
constexpr int kFsOpendir = 805;
constexpr int kFsReaddir = 806;
constexpr int kFsClosedir = 807;
constexpr int kFsStat = 808;
constexpr int kFsMkdir = 811;

// Open flags (PSL1GHT lv2/sysfs.h).
constexpr int kOpenRead = 0;
constexpr int kOpenWrite = 1;
constexpr int kOpenCreate = 0100;
constexpr int kOpenTruncate = 01000;

// d_type of a directory entry (PSL1GHT sys/dirent.h; CellFsDirent).
constexpr std::uint8_t kDirentDirectory = 1;
constexpr std::uint8_t kDirentRegular = 2;

struct Dirent {
    std::uint8_t type;
    std::uint8_t name_length;
    char name[1025];   // PSL1GHT MAXPATHLEN + 1; RPCS3 writes 256
};

std::int32_t tty_write(const char* text, std::size_t size);
std::int32_t open(const char* path, int flags, std::int32_t& fd);
std::int32_t read(std::int32_t fd, void* buffer, std::uint64_t size, std::uint64_t& got);
std::int32_t write(std::int32_t fd, const void* data, std::uint64_t size, std::uint64_t& written);
std::int32_t close(std::int32_t fd);
std::int32_t opendir(const char* path, std::int32_t& fd);
std::int32_t readdir(std::int32_t fd, Dirent& entry, std::uint64_t& got);   // got 0: end
std::int32_t closedir(std::int32_t fd);
bool exists(const char* path);
std::int32_t mkdir(const char* path);   // mode 0777

// Loads a PRX (syscall 480): its id, or a negative error.
std::int32_t prx_load(const char* path);
// Starts a loaded PRX the way liblv2 does: query its module_start, call it
// with (0, argp), report the result. Returns the syscall error (negative) or
// 0, and module_start's result in `result` (0 = resident, 1 = done, other =
// error; 0 when the module has no module_start).
std::int32_t prx_start(std::int32_t id, std::int32_t& result, const void* argp = nullptr);

}  // namespace luna::lv2

#endif  // LUNA_LOADER_CORE_LV2_H
