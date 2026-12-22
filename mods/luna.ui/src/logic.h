// The parts of luna.ui that do not touch the game: names, hashes, the
// commands' arguments. Host-tested (tests/host/sdk/test_ui_logic.cpp).
#ifndef LUNA_UI_LOGIC_H
#define LUNA_UI_LOGIC_H

#include <cstddef>
#include <cstdint>

namespace luna_ui {

inline std::size_t length(const char* s) {
    std::size_t n = 0;
    while (s[n]) ++n;
    return n;
}

inline bool equal(const char* a, const char* b) {
    while (*a && *a == *b) ++a, ++b;
    return *a == *b;
}

inline char lower(char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c + 32) : c; }

inline bool equal_no_case(const char* a, const char* b) {
    while (*a && lower(*a) == lower(*b)) ++a, ++b;
    return lower(*a) == lower(*b);
}

/// `s` after `prefix`, or null if it does not start with it.
inline const char* after(const char* s, const char* prefix) {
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

/// "luna.<guid>.<key>:<variable path>" (the arguments of Localize2).
struct LocalizeRequest {
    std::int32_t mod = -1;      ///< index given to guid_at, -1: not a mod's key
    const char* key = nullptr;  ///< not NUL-terminated
    std::size_t key_size = 0;
    const char* variable = nullptr;
};

/// guid_at(i) is the guid of mod i. Guids may contain dots and be a prefix of
/// another one: the longest that fits wins.
template <class GuidAt>
LocalizeRequest parse_localize(const char* args, std::uint32_t mods, GuidAt guid_at) {
    LocalizeRequest r;
    const char* rest = after(args, "luna.");
    if (!rest) return r;
    std::size_t best = 0;
    for (std::uint32_t i = 0; i < mods; ++i) {
        const char* guid = guid_at(i);
        const char* key = after(rest, guid);
        const std::size_t n = length(guid);
        if (!key || *key != '.' || n <= best) continue;
        ++key;
        std::size_t k = 0;
        while (key[k] && key[k] != ':') ++k;
        if (!k || key[k] != ':' || !key[k + 1]) continue;
        best = n;
        r.mod = static_cast<std::int32_t>(i);
        r.key = key;
        r.key_size = k;
        r.variable = key + k + 1;
    }
    return r;
}

/// File name of a language's texts (ui/lang/<code>.json) for a PS3 system
/// language number (Language_Current).
inline const char* language_code(std::uint32_t language) {
    static const char* const kCodes[] = {"ja", "en", "fr", "es", "de", "it", "nl", "pt", "ru", "ko",
                                         "zh", "zh", "fi", "sv", "da", "no", "pl", "pt", "en"};
    return language < sizeof kCodes / sizeof kCodes[0] ? kCodes[language] : "en";
}

}  // namespace luna_ui

#endif  // LUNA_UI_LOGIC_H
