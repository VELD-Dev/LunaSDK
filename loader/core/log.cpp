#include "log.h"

#include <cstdarg>

#include "lv2.h"
#include "text.h"

namespace luna::log {

namespace {

std::int32_t g_fd = -1;
// Lines from before the file opened (game detection comes first).
char g_early[2048];
std::size_t g_early_len = 0;

void to_file(const char* s, std::size_t n) {
    std::uint64_t written;
    if (g_fd >= 0) lv2::write(g_fd, s, n, written);
}

}  // namespace

void open_file(const char* path) {
    std::int32_t fd;
    if (lv2::open(path, lv2::kOpenWrite | lv2::kOpenCreate | lv2::kOpenTruncate, fd) != 0) {
        line("cannot open the log file %s; logging to the TTY only", path);
        return;
    }
    g_fd = fd;
    to_file(g_early, g_early_len);
    g_early_len = 0;
}

void close_file() {
    if (g_fd >= 0) lv2::close(g_fd);
    g_fd = -1;
}

void line(const char* format, ...) {
    char storage[512];
    Buf b(storage, sizeof storage - 1);   // room for the newline
    b.add("[Luna] ");
    va_list ap;
    va_start(ap, format);
    b.vfmt(format, ap);
    va_end(ap);
    std::size_t n = b.size();
    storage[n++] = '\n';
    lv2::tty_write(storage, n);
    if (g_fd >= 0) {
        to_file(storage, n);
    } else if (g_early_len + n <= sizeof g_early) {
        for (std::size_t i = 0; i < n; ++i) g_early[g_early_len++] = storage[i];
    }
}

}  // namespace luna::log
