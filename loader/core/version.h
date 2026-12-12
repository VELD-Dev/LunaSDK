// Versions and version ranges in manifests (docs/mod-manifest.md).
//
// Two kinds of versions:
//   - a game's APP_VER, "01.20": 1 to 4 numbers separated by dots, leading
//     zeros allowed, compared number by number (missing parts are 0);
//   - a mod's version, semver 2.0.0: MAJOR.MINOR.PATCH[-prerelease][+build],
//     compared by semver precedence (build metadata ignored).
// A range is written in interval notation:
//   "1.2.0"           exactly this version
//   "[1.0.0,2.0.0)"   from 1.0.0 included to 2.0.0 excluded
//   "[1.0.0,)"        1.0.0 and higher      "(,1.2.0]"  up to 1.2.0 included
// '[' and ']' include the bound, '(' and ')' exclude it; an open end takes
// '(' or ')'. Spaces around the bounds are allowed.
// Mod (semver) ranges also take "^1.2.0": same major version, 1.2.0 or later,
// pre-releases of those included, the next major's excluded (npm's caret:
// [1.2.0,2.0.0-0); for 0.x, the leftmost non-zero part stays fixed), and
// "~1.2.0": same minor version, 1.2.0 or a later patch ([1.2.0,1.3.0-0)).
#ifndef LUNA_LOADER_CORE_VERSION_H
#define LUNA_LOADER_CORE_VERSION_H

#include <cstddef>
#include <cstdint>

#include "text.h"

namespace luna {

struct AppVersion {
    std::uint32_t part[4] = {0, 0, 0, 0};
};
bool parse_app_version(Str s, AppVersion& out);
int compare(const AppVersion& a, const AppVersion& b);

constexpr std::size_t kPrereleaseMax = 32;   // with the NUL

struct SemVer {
    std::uint32_t major = 0, minor = 0, patch = 0;
    char pre[kPrereleaseMax] = {};   // "beta.1"; empty for a release
};
// error: a static message on failure.
bool parse_semver(Str s, SemVer& out, const char*& error);
int compare(const SemVer& a, const SemVer& b);

template <class V>
struct Range {
    bool has_lo = false, lo_inclusive = false;
    bool has_hi = false, hi_inclusive = false;
    V lo, hi;

    bool contains(const V& v) const {
        if (has_lo) {
            int c = compare(v, lo);
            if (c < 0 || (c == 0 && !lo_inclusive)) return false;
        }
        if (has_hi) {
            int c = compare(v, hi);
            if (c > 0 || (c == 0 && !hi_inclusive)) return false;
        }
        return true;
    }
};

// An empty string is "any version". error: a static message on failure.
bool parse_range(Str s, Range<AppVersion>& out, const char*& error);
bool parse_range(Str s, Range<SemVer>& out, const char*& error);

}  // namespace luna

#endif  // LUNA_LOADER_CORE_VERSION_H
