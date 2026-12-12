// Strings without a C library: views, bounded buffers, a small formatter.
// Portable: built into the loader (PPU, freestanding) and the host tests.
#ifndef LUNA_LOADER_CORE_TEXT_H
#define LUNA_LOADER_CORE_TEXT_H

#include <cstdarg>
#include <cstddef>
#include <cstdint>

namespace luna {

// A view of characters, not NUL-terminated.
struct Str {
    const char* p = nullptr;
    std::size_t n = 0;

    constexpr Str() = default;
    constexpr Str(const char* s, std::size_t len) : p(s), n(len) {}
    Str(const char* cstr);   // NOLINT: implicit from a C string

    bool operator==(Str o) const;
    bool operator!=(Str o) const { return !(*this == o); }
    bool ends_with(Str suffix) const;
    char operator[](std::size_t i) const { return p[i]; }
};

// Byte-wise order (ASCII), shorter first on a common prefix.
int compare(Str a, Str b);

std::size_t cstrlen(const char* s);

// A dotted version, "1.2.0": up to 4 numeric parts, missing parts are 0.
struct Version {
    std::uint32_t part[4] = {0, 0, 0, 0};
};
bool parse_version(Str s, Version& out);
int compare(const Version& a, const Version& b);

// A fixed-capacity text buffer; output past the capacity is dropped and
// `truncated` is set. Always NUL-terminated.
class Buf {
public:
    Buf(char* storage, std::size_t capacity);
    Buf& add(Str s);
    Buf& add(char c);
    Buf& add_dec(std::int64_t v);
    Buf& add_hex(std::uint64_t v, int min_digits = 1);   // without 0x
    // %s (const char*), %S (Str*), %d (int), %u (unsigned), %x (unsigned, 0x + hex),
    // %X (u64, 0x + hex), %% ; one argument per conversion, in order.
    Buf& fmt(const char* format, ...);
    Buf& vfmt(const char* format, va_list ap);

    const char* c_str() const { return data_; }
    Str str() const { return Str(data_, len_); }
    std::size_t size() const { return len_; }
    bool truncated() const { return truncated_; }
    void clear();

private:
    char* data_;
    std::size_t cap_;
    std::size_t len_ = 0;
    bool truncated_ = false;
};

// Copies s into dst (capacity cap, NUL-terminated); false if it did not fit.
bool copy(char* dst, std::size_t cap, Str s);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_TEXT_H
