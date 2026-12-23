// UI helpers that do not depend on the game: text in fixed buffers, clip and
// command names (the contract of docs/ui-patches.md), the arguments of a
// movie's command. Included by luna/games/<game>/ui.h; host-tested
// (tests/host/sdk/test_ui_logic.cpp).
#ifndef LUNA_UI_H
#define LUNA_UI_H

#include <cstddef>
#include <cstdint>

namespace Luna::UICommon {

namespace detail {

constexpr std::size_t length(const char* s) {
    std::size_t n = 0;
    while (s[n]) ++n;
    return n;
}

constexpr bool equal(const char* a, const char* b) {
    while (*a && *a == *b) ++a, ++b;
    return *a == *b;
}

constexpr char lower(char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c + 32) : c; }

constexpr bool equal_no_case(const char* a, const char* b) {
    while (*a && lower(*a) == lower(*b)) ++a, ++b;
    return lower(*a) == lower(*b);
}

/// `s` after `prefix`, or null if it does not start with it.
constexpr const char* after(const char* s, const char* prefix) {
    while (*prefix)
        if (*s++ != *prefix++) return nullptr;
    return s;
}

/// The game's hash of file and command names (djb2, signed characters).
inline std::uint32_t hash(const char* s) {
    std::uint32_t h = 5381;
    for (; *s; ++s) h = h * 33 + static_cast<std::uint32_t>(static_cast<std::int32_t>(static_cast<signed char>(*s)));
    return h;
}

/// Text built from pieces in a fixed buffer. ok() is false if it was cut.
template <std::size_t N>
class Text {
public:
    Text& add(const char* s) {
        while (*s) put(*s++);
        return *this;
    }
    Text& add(const char* s, std::size_t n) {
        for (std::size_t i = 0; i < n; ++i) put(s[i]);
        return *this;
    }
    Text& number(std::uint32_t v) {
        char d[10];
        int n = 0;
        do d[n++] = static_cast<char>('0' + v % 10);
        while (v /= 10);
        while (n) put(d[--n]);
        return *this;
    }
    bool ok() const { return !cut_; }
    const char* c_str() const { return data_; }

private:
    void put(char c) {
        if (size_ + 1 < N) {
            data_[size_++] = c;
            data_[size_] = '\0';
        } else {
            cut_ = true;
        }
    }
    char data_[N] = {};
    std::size_t size_ = 0;
    bool cut_ = false;
};

/// The clip of a mod's movie in a screen: "luna_" + the guid with everything
/// but [A-Za-z0-9_] replaced by '_'. A mod's 2nd, 3rd... movie in the same
/// screen gets "_2", "_3"...
template <std::size_t N>
void clip_name(Text<N>& out, const char* guid, std::uint32_t nth) {
    out.add("luna_");
    for (; *guid; ++guid) {
        const char c = *guid;
        const bool keep = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_';
        out.add(keep ? guid : "_", 1);
    }
    if (nth > 1) out.add("_").number(nth);
}

/// A mod's command name: [A-Za-z0-9_]+. No dot: guids have some, and
/// "Luna.<guid>.<name>" must read in one way only.
constexpr bool valid_command(const char* name) {
    if (!*name) return false;
    for (; *name; ++name) {
        const char c = *name;
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_')) return false;
    }
    return true;
}

/// True if `command` is "Luna.<guid>.<name>".
inline bool is_command(const char* command, const char* guid, const char* name) {
    const char* rest = after(command, "Luna.");
    if (rest) rest = after(rest, guid);
    return rest && *rest == '.' && equal(rest + 1, name);
}

/// The decimal number that is all of `s` ("-12.5", "3e2"). false: not one.
inline bool parse_number(const char* s, double& out) {
    const bool negative = *s == '-';
    if (*s == '-' || *s == '+') ++s;
    double v = 0;
    int digits = 0, scale = 0;
    for (; *s >= '0' && *s <= '9'; ++s, ++digits) v = v * 10 + (*s - '0');
    if (*s == '.')
        for (++s; *s >= '0' && *s <= '9'; ++s, ++digits, --scale) v = v * 10 + (*s - '0');
    if (!digits) return false;
    if (*s == 'e' || *s == 'E') {
        ++s;
        const bool down = *s == '-';
        if (*s == '-' || *s == '+') ++s;
        if (*s < '0' || *s > '9') return false;
        int e = 0;
        for (; *s >= '0' && *s <= '9'; ++s)
            if (e < 1000) e = e * 10 + (*s - '0');
        scale += down ? -e : e;
    }
    if (*s) return false;
    double power = 1;
    for (int i = scale < 0 ? -scale : scale; i > 0 && power < 1e300; --i) power *= 10;
    v = scale < 0 ? v / power : v * power;
    out = negative ? -v : v;
    return true;
}

}  // namespace detail

/// The arguments of a movie's command: the second parameter of its
/// fscommand(), split at each '|'. "" has none; "a||b" has three, the second
/// one empty. The 16th argument holds all that is left. Everything reads as
/// text; an argument that is missing reads as "" or as the fallback.
class Args {
public:
    static constexpr std::uint32_t kMax = 16;

    explicit Args(const char* text) {
        std::size_t n = 0;
        if (*text) starts_[count_++] = 0;
        for (; *text; ++text) {
            if (n + 1 == sizeof text_) {
                cut_ = true;
                break;
            }
            if (*text == '|' && count_ < kMax) {
                text_[n++] = '\0';
                starts_[count_++] = static_cast<std::uint16_t>(n);
            } else {
                text_[n++] = *text;
            }
        }
        text_[n] = '\0';
    }

    std::uint32_t Count() const { return count_; }
    /// Argument i as text. Valid while this object is: copy it to keep it.
    const char* operator[](std::uint32_t i) const { return i < count_ ? text_ + starts_[i] : ""; }
    double AsNumber(std::uint32_t i, double fallback = 0) const {
        double v;
        return detail::parse_number((*this)[i], v) ? v : fallback;
    }
    /// The fraction is dropped. The fallback if it does not fit.
    std::int32_t AsInt(std::uint32_t i, std::int32_t fallback = 0) const {
        const double v = AsNumber(i, fallback);
        return v > -2147483649.0 && v < 2147483648.0 ? static_cast<std::int32_t>(v) : fallback;
    }
    /// "true" or "1", "false" or "0" (what ActionScript makes of a Boolean).
    bool AsBool(std::uint32_t i, bool fallback = false) const {
        const char* s = (*this)[i];
        if (detail::equal(s, "true") || detail::equal(s, "1")) return true;
        if (detail::equal(s, "false") || detail::equal(s, "0")) return false;
        return fallback;
    }
    /// True if the text was longer than 1023 characters: the end is missing.
    bool IsCut() const { return cut_; }

private:
    char text_[1024];
    std::uint16_t starts_[kMax] = {};
    std::uint32_t count_ = 0;
    bool cut_ = false;
};

}  // namespace Luna::UICommon

#endif  // LUNA_UI_H
