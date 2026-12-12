#include "version.h"

namespace luna {

namespace {

bool digit(char c) { return c >= '0' && c <= '9'; }
bool ident_char(char c) { return digit(c) || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '-'; }

Str trim(Str s) {
    while (s.n && s.p[0] == ' ') {
        ++s.p;
        --s.n;
    }
    while (s.n && s.p[s.n - 1] == ' ') --s.n;
    return s;
}

// A number at s[i..), at most 32 bits; advances i.
bool number(Str s, std::size_t& i, std::uint32_t& out) {
    if (i >= s.n || !digit(s[i])) return false;
    std::uint64_t v = 0;
    while (i < s.n && digit(s[i])) {
        v = v * 10 + static_cast<std::uint64_t>(s[i++] - '0');
        if (v > 0xFFFFFFFFu) return false;
    }
    out = static_cast<std::uint32_t>(v);
    return true;
}

// Dot-separated identifiers of [0-9A-Za-z-], none empty; numeric ones
// without leading zeros when `strict_numbers`.
bool identifiers(Str s, bool strict_numbers) {
    if (s.n == 0) return false;
    std::size_t start = 0;
    for (std::size_t i = 0; i <= s.n; ++i) {
        if (i < s.n && s[i] != '.') {
            if (!ident_char(s[i])) return false;
            continue;
        }
        std::size_t len = i - start;
        if (len == 0) return false;
        bool numeric = true;
        for (std::size_t k = start; k < i; ++k) numeric = numeric && digit(s[k]);
        if (strict_numbers && numeric && len > 1 && s[start] == '0') return false;
        start = i + 1;
    }
    return true;
}

int compare_prerelease(Str a, Str b) {
    if (a.n == 0 || b.n == 0) return a.n == b.n ? 0 : (a.n == 0 ? 1 : -1);   // a release is higher
    std::size_t i = 0, j = 0;
    while (i < a.n && j < b.n) {
        std::size_t ie = i, je = j;
        while (ie < a.n && a[ie] != '.') ++ie;
        while (je < b.n && b[je] != '.') ++je;
        Str x(a.p + i, ie - i), y(b.p + j, je - j);
        bool xn = true, yn = true;
        for (std::size_t k = 0; k < x.n; ++k) xn = xn && digit(x[k]);
        for (std::size_t k = 0; k < y.n; ++k) yn = yn && digit(y[k]);
        int c;
        if (xn && yn)   // no leading zeros: longer is larger
            c = x.n != y.n ? (x.n < y.n ? -1 : 1) : compare(x, y);
        else if (xn != yn)
            c = xn ? -1 : 1;   // numeric identifiers sort first
        else
            c = compare(x, y);
        if (c) return c;
        i = ie + (ie < a.n);
        j = je + (je < b.n);
    }
    bool a_more = i < a.n, b_more = j < b.n;
    return a_more == b_more ? 0 : (a_more ? 1 : -1);
}

template <class V, class Parse>
bool parse_range_impl(Str s, Range<V>& out, const char*& error, Parse parse) {
    out = Range<V>{};
    s = trim(s);
    if (s.n == 0) return true;
    char open = s[0];
    if (open != '[' && open != '(') {   // a single version: exactly it
        if (!parse(s, out.lo, error)) return false;
        out.hi = out.lo;
        out.has_lo = out.has_hi = out.lo_inclusive = out.hi_inclusive = true;
        return true;
    }
    char close = s[s.n - 1];
    if (s.n < 2 || (close != ']' && close != ')')) {
        error = "a range ends with ']' or ')'";
        return false;
    }
    Str inner(s.p + 1, s.n - 2);
    std::size_t comma = inner.n;
    for (std::size_t i = 0; i < inner.n; ++i)
        if (inner[i] == ',') {
            if (comma != inner.n) {
                error = "a range has one comma";
                return false;
            }
            comma = i;
        }
    if (comma == inner.n) {
        error = "a range needs a comma: [low,high]";
        return false;
    }
    Str lo = trim(Str(inner.p, comma)), hi = trim(Str(inner.p + comma + 1, inner.n - comma - 1));
    if (lo.n == 0 && hi.n == 0) {
        error = "a range needs at least one bound";
        return false;
    }
    if ((lo.n == 0 && open == '[') || (hi.n == 0 && close == ']')) {
        error = "an open end takes '(' or ')'";
        return false;
    }
    if (lo.n) {
        if (!parse(lo, out.lo, error)) return false;
        out.has_lo = true;
        out.lo_inclusive = open == '[';
    }
    if (hi.n) {
        if (!parse(hi, out.hi, error)) return false;
        out.has_hi = true;
        out.hi_inclusive = close == ']';
    }
    if (out.has_lo && out.has_hi) {
        int c = compare(out.lo, out.hi);
        if (c > 0 || (c == 0 && !(out.lo_inclusive && out.hi_inclusive))) {
            error = "the range is empty";
            return false;
        }
    }
    return true;
}

}  // namespace

bool parse_app_version(Str s, AppVersion& out) {
    out = AppVersion{};
    std::size_t i = 0;
    for (int k = 0;; ++k) {
        if (k == 4 || !number(s, i, out.part[k])) return false;
        if (i == s.n) return true;
        if (s[i++] != '.') return false;
    }
}

int compare(const AppVersion& a, const AppVersion& b) {
    for (int k = 0; k < 4; ++k)
        if (a.part[k] != b.part[k]) return a.part[k] < b.part[k] ? -1 : 1;
    return 0;
}

bool parse_semver(Str s, SemVer& out, const char*& error) {
    out = SemVer{};
    error = "must be semver: MAJOR.MINOR.PATCH, e.g. 1.4.2 or 2.0.0-beta.1";
    std::size_t i = 0;
    std::uint32_t* parts[3] = {&out.major, &out.minor, &out.patch};
    for (int k = 0; k < 3; ++k) {
        std::size_t start = i;
        if (!number(s, i, *parts[k])) return false;
        if (i - start > 1 && s[start] == '0') return false;   // no leading zeros
        if (k < 2 && (i >= s.n || s[i++] != '.')) return false;
    }
    std::size_t end = s.n;
    for (std::size_t k = i; k < s.n; ++k)
        if (s[k] == '+') {
            if (!identifiers(Str(s.p + k + 1, s.n - k - 1), false)) return false;
            end = k;
            break;
        }
    if (i < end) {
        if (s[i] != '-') return false;
        Str pre(s.p + i + 1, end - i - 1);
        if (!identifiers(pre, true)) return false;
        if (!copy(out.pre, sizeof out.pre, pre)) {
            error = "pre-release part too long";
            return false;
        }
    }
    error = nullptr;
    return true;
}

int compare(const SemVer& a, const SemVer& b) {
    if (a.major != b.major) return a.major < b.major ? -1 : 1;
    if (a.minor != b.minor) return a.minor < b.minor ? -1 : 1;
    if (a.patch != b.patch) return a.patch < b.patch ? -1 : 1;
    return compare_prerelease(Str(a.pre), Str(b.pre));
}

bool parse_range(Str s, Range<AppVersion>& out, const char*& error) {
    return parse_range_impl(s, out, error, [](Str v, AppVersion& o, const char*& e) {
        if (parse_app_version(v, o)) return true;
        e = "a game version is numbers separated by dots, e.g. 01.20";
        return false;
    });
}

bool parse_range(Str s, Range<SemVer>& out, const char*& error) {
    s = trim(s);
    if (s.n == 0 || (s[0] != '^' && s[0] != '~')) return parse_range_impl(s, out, error, parse_semver);
    // From X.Y.Z up to the next release that changes the fixed part,
    // excluding that release's pre-releases (bound -0, the lowest
    // pre-release). As npm:
    //   ~X.Y.Z: minor fixed          ~1.2.3 = [1.2.3,1.3.0-0)
    //   ^X.Y.Z: leftmost non-zero    ^1.2.3 = [1.2.3,2.0.0-0),
    //           part fixed           ^0.2.3 = [0.2.3,0.3.0-0), ^0.0.3 = [0.0.3,0.0.4-0)
    bool caret = s[0] == '^';
    out = Range<SemVer>{};
    if (!parse_semver(Str(s.p + 1, s.n - 1), out.lo, error)) return false;
    out.has_lo = out.lo_inclusive = out.has_hi = true;
    const SemVer& lo = out.lo;
    SemVer& hi = out.hi;
    hi.major = lo.major;
    if (caret && lo.major) {
        hi.major = lo.major + 1;
    } else if (!caret || lo.minor) {
        hi.minor = lo.minor + 1;
    } else {
        hi.minor = 0;
        hi.patch = lo.patch + 1;
    }
    if ((hi.major | hi.minor | hi.patch) == 0 || hi.major < lo.major ||
        (hi.major == lo.major && hi.minor < lo.minor) ||
        (hi.major == lo.major && hi.minor == lo.minor && hi.patch <= lo.patch)) {
        error = caret ? "version too large for '^'" : "version too large for '~'";
        return false;
    }
    hi.pre[0] = '0';
    hi.pre[1] = '\0';
    return true;
}

}  // namespace luna
