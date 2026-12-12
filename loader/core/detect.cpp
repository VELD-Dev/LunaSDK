#include "detect.h"

namespace luna {

Detection detect(const GameVersion* table, std::size_t count, Read32 read32) {
    Detection d;
    for (std::size_t g = 0; g < count; ++g) {
        const GameVersion& v = table[g];
        std::size_t ok = 0;
        for (std::size_t i = 0; i < v.check_count; ++i) {
            std::uint32_t w;
            if (read32(v.checks[i].address, w) && w == v.checks[i].word) ++ok;
        }
        if (v.check_count && ok == v.check_count) {
            d.game = &v;
            return d;
        }
        if (!d.closest || ok > d.closest_matched) {
            d.closest = &v;
            d.closest_matched = ok;
        }
    }
    return d;
}

}  // namespace luna
