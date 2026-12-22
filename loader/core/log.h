// The loader's log: every line goes to the TTY and, once a file is open,
// to USRDIR/luna.log (overwritten at each boot), until the game exits. PPU only.
#ifndef LUNA_LOADER_CORE_LOG_H
#define LUNA_LOADER_CORE_LOG_H

namespace luna::log {

// Opens (truncates) the log file; lines logged before are written to it too.
void open_file(const char* path);
// One line, "[Luna] " + format (see Buf::fmt) + "\n".
void line(const char* format, ...);

}  // namespace luna::log

#endif  // LUNA_LOADER_CORE_LOG_H
