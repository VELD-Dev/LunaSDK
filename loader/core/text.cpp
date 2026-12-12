#include "text.h"

namespace luna {

std::size_t cstrlen(const char* s) {
    std::size_t n = 0;
    while (s && s[n]) ++n;
    return n;
}

Str::Str(const char* cstr) : p(cstr), n(cstrlen(cstr)) {}

bool Str::operator==(Str o) const {
    if (n != o.n) return false;
    for (std::size_t i = 0; i < n; ++i)
        if (p[i] != o.p[i]) return false;
    return true;
}

bool Str::ends_with(Str s) const {
    return n >= s.n && Str(p + n - s.n, s.n) == s;
}

int compare(Str a, Str b) {
    std::size_t n = a.n < b.n ? a.n : b.n;
    for (std::size_t i = 0; i < n; ++i) {
        auto x = static_cast<unsigned char>(a.p[i]), y = static_cast<unsigned char>(b.p[i]);
        if (x != y) return x < y ? -1 : 1;
    }
    return a.n == b.n ? 0 : (a.n < b.n ? -1 : 1);
}

Buf::Buf(char* storage, std::size_t capacity) : data_(storage), cap_(capacity) {
    if (cap_) data_[0] = '\0';
}

void Buf::clear() {
    len_ = 0;
    truncated_ = false;
    if (cap_) data_[0] = '\0';
}

Buf& Buf::add(char c) {
    if (len_ + 1 < cap_) {
        data_[len_++] = c;
        data_[len_] = '\0';
    } else {
        truncated_ = true;
    }
    return *this;
}

Buf& Buf::add(Str s) {
    for (std::size_t i = 0; i < s.n; ++i) add(s.p[i]);
    return *this;
}

Buf& Buf::add_dec(std::int64_t v) {
    char tmp[24];
    int n = 0;
    std::uint64_t u = v < 0 ? 0 - static_cast<std::uint64_t>(v) : static_cast<std::uint64_t>(v);
    do {
        tmp[n++] = static_cast<char>('0' + u % 10);
        u /= 10;
    } while (u);
    if (v < 0) add('-');
    while (n) add(tmp[--n]);
    return *this;
}

Buf& Buf::add_hex(std::uint64_t v, int min_digits) {
    char tmp[16];
    int n = 0;
    do {
        tmp[n++] = "0123456789ABCDEF"[v & 15];
        v >>= 4;
    } while (v);
    while (n < min_digits && n < 16) tmp[n++] = '0';
    while (n) add(tmp[--n]);
    return *this;
}

Buf& Buf::fmt(const char* f, ...) {
    va_list ap;
    va_start(ap, f);
    vfmt(f, ap);
    va_end(ap);
    return *this;
}

Buf& Buf::vfmt(const char* f, va_list ap) {
    for (; *f; ++f) {
        if (*f != '%' || !f[1]) {
            add(*f);
            continue;
        }
        switch (*++f) {
        case 's': add(Str(va_arg(ap, const char*))); break;
        case 'S': add(*va_arg(ap, const Str*)); break;
        case 'd': add_dec(va_arg(ap, int)); break;
        case 'u': add_dec(va_arg(ap, unsigned)); break;
        case 'x': add("0x").add_hex(va_arg(ap, unsigned)); break;
        case 'X': add("0x").add_hex(va_arg(ap, std::uint64_t)); break;
        case '%': add('%'); break;
        default: add('%').add(*f); break;
        }
    }
    return *this;
}

bool copy(char* dst, std::size_t cap, Str s) {
    if (cap == 0) return false;
    std::size_t n = s.n < cap - 1 ? s.n : cap - 1;
    for (std::size_t i = 0; i < n; ++i) dst[i] = s.p[i];
    dst[n] = '\0';
    return n == s.n;
}

}  // namespace luna
