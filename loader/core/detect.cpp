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

const FunctionEntry* find_function(const GameVersion& g, std::uint64_t hash) {
    std::size_t lo = 0, hi = g.function_count;
    while (lo < hi) {
        std::size_t mid = lo + (hi - lo) / 2;
        if (g.functions[mid].hash < hash)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < g.function_count && g.functions[lo].hash == hash ? &g.functions[lo] : nullptr;
}

const GlobalEntry* find_global(const GameVersion& g, std::uint64_t hash) {
    std::size_t lo = 0, hi = g.global_count;
    while (lo < hi) {
        std::size_t mid = lo + (hi - lo) / 2;
        if (g.globals[mid].hash < hash)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < g.global_count && g.globals[lo].hash == hash ? &g.globals[lo] : nullptr;
}

const VtableEntry* find_vtable(const GameVersion& g, std::uint32_t class_id) {
    std::size_t lo = 0, hi = g.vtable_count;
    while (lo < hi) {
        std::size_t mid = lo + (hi - lo) / 2;
        if (g.vtables[mid].class_id < class_id)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < g.vtable_count && g.vtables[lo].class_id == class_id ? &g.vtables[lo] : nullptr;
}

}  // namespace luna
