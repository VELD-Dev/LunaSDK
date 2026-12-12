#include "order.h"

namespace luna {

namespace {

void skip(Mod& m, const char* format, const char* a = nullptr, const char* b = nullptr) {
    if (m.skipped) return;
    m.skipped = true;
    Buf r(m.reason, sizeof m.reason);
    r.fmt(format, a, b);
}

// Index of the live (not skipped) mod with this id, or -1.
long find(const Mod* mods, std::size_t count, Str id) {
    for (std::size_t i = 0; i < count; ++i)
        if (mods[i].has_manifest && !mods[i].skipped && Str(mods[i].manifest.id) == id) return static_cast<long>(i);
    return -1;
}

bool before(const Mod& a, const Mod& b) {
    if (a.manifest.priority != b.manifest.priority) return a.manifest.priority < b.manifest.priority;
    return compare(Str(a.manifest.id), Str(b.manifest.id)) < 0;
}

}  // namespace

void sort_by_folder(Mod* mods, std::size_t count) {
    // Insertion sort: few mods, and Mod is large, so swap through one temporary.
    static Mod tmp;
    for (std::size_t i = 1; i < count; ++i) {
        std::size_t j = i;
        if (compare(Str(mods[j - 1].folder), Str(mods[j].folder)) <= 0) continue;
        tmp = mods[i];
        while (j > 0 && compare(Str(mods[j - 1].folder), Str(tmp.folder)) > 0) {
            mods[j] = mods[j - 1];
            --j;
        }
        mods[j] = tmp;
    }
}

std::size_t plan_load_order(Mod* mods, std::size_t count, const Target& t, std::size_t* order) {
    char num[2][16];
    // 1. Each mod on its own.
    for (std::size_t i = 0; i < count; ++i) {
        Mod& m = mods[i];
        if (!m.has_manifest) {
            m.skipped = true;
            continue;
        }
        bool game = false;
        for (std::size_t g = 0; g < m.manifest.game_count; ++g)
            game = game || game_matches(Str(m.manifest.games[g]), t.game_key, t.title_id, t.app_ver);
        if (!game) {
            skip(m, "made for another game (manifest 'games')");
            continue;
        }
        if (m.manifest.api > t.api) {
            Buf(num[0], sizeof num[0]).add_dec(m.manifest.api);
            Buf(num[1], sizeof num[1]).add_dec(t.api);
            skip(m, "needs loader API %s; this loader has API %s", num[0], num[1]);
            continue;
        }
        for (std::size_t j = 0; j < i; ++j) {
            if (mods[j].has_manifest && !mods[j].skipped && Str(mods[j].manifest.id) == Str(m.manifest.id)) {
                skip(m, "id already used by the mod in folder '%s'", mods[j].folder);
                break;
            }
        }
    }
    // 2. Dependencies, until nothing changes: a skip can make another mod's
    //    dependency missing.
    for (bool changed = true; changed;) {
        changed = false;
        for (std::size_t i = 0; i < count; ++i) {
            Mod& m = mods[i];
            if (m.skipped) continue;
            for (std::size_t d = 0; d < m.manifest.dependency_count; ++d) {
                const Dependency& dep = m.manifest.dependencies[d];
                long k = find(mods, count, Str(dep.id));
                if (k < 0) {
                    bool exists = false;
                    for (std::size_t j = 0; j < count; ++j)
                        exists = exists || (mods[j].has_manifest && Str(mods[j].manifest.id) == Str(dep.id));
                    skip(m, exists ? "dependency '%s' is skipped" : "dependency '%s' is not installed", dep.id);
                } else if (compare(mods[k].manifest.version, dep.min) < 0) {
                    skip(m, "dependency '%s' is version %s, older than required", dep.id,
                         mods[k].manifest.version_text);
                }
                if (m.skipped) {
                    changed = true;
                    break;
                }
            }
        }
    }
    // 3. Topological order, smallest (priority, id) first among the ready mods.
    bool placed[kMaxMods] = {};
    std::size_t n = 0;
    while (true) {
        long best = -1;
        for (std::size_t i = 0; i < count && i < kMaxMods; ++i) {
            const Mod& m = mods[i];
            if (m.skipped || placed[i]) continue;
            bool ready = true;
            for (std::size_t d = 0; d < m.manifest.dependency_count && ready; ++d) {
                long k = find(mods, count, Str(m.manifest.dependencies[d].id));
                ready = k >= 0 && placed[k];
            }
            if (ready && (best < 0 || before(m, mods[best]))) best = static_cast<long>(i);
        }
        if (best < 0) break;
        placed[best] = true;
        order[n++] = static_cast<std::size_t>(best);
    }
    // 4. What is left waits on a cycle.
    for (std::size_t i = 0; i < count; ++i)
        if (!mods[i].skipped && !placed[i]) skip(mods[i], "dependency cycle");
    return n;
}

std::size_t skip_dependents(Mod* mods, std::size_t mod_count, const std::size_t* order, std::size_t from,
                            std::size_t order_count, std::size_t failed) {
    // In load order a dependent comes after what it depends on, so one pass
    // sees the whole chain.
    bool gone[kMaxMods] = {};
    gone[failed] = true;
    std::size_t n = 0;
    for (std::size_t k = from; k < order_count; ++k) {
        Mod& m = mods[order[k]];
        if (m.skipped) continue;
        for (std::size_t d = 0; d < m.manifest.dependency_count && !m.skipped; ++d) {
            Str dep(m.manifest.dependencies[d].id);
            for (std::size_t j = 0; j < mod_count && j < kMaxMods; ++j) {
                if (gone[j] && mods[j].has_manifest && Str(mods[j].manifest.id) == dep) {
                    skip(m, "dependency '%s' failed to load", m.manifest.dependencies[d].id);
                    gone[order[k]] = true;
                    ++n;
                    break;
                }
            }
        }
    }
    return n;
}

}  // namespace luna
