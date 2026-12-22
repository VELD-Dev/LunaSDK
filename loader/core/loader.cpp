// LunaModLoader: started by the bootstrap before the game's entry point
// (docs/loader-injection.md). Detects the game, then loads the mods in
// USRDIR/mods/<folder>/ in dependency, priority and id order
// (docs/mod-manifest.md), logging to the TTY and USRDIR/luna.log.
#include <luna/version.h>

#include "api.h"
#include "detect.h"
#include "hook.h"
#include "log.h"
#include "lv2.h"
#include "manifest.h"
#include "order.h"
#include "text.h"
#include "version.h"

namespace luna {

namespace {

constexpr std::size_t kPathMax = 256;
constexpr std::size_t kManifestMax = 16 * 1024;

Mod g_mods[kMaxMods];
LunaMod g_luna_mods[kMaxMods];     // what each mod's API calls name it by
LunaStart g_starts[kMaxMods];      // module_start's argp
std::size_t g_order[kMaxMods];
char g_manifest_text[kManifestMax];

bool read_memory(std::uint32_t address, std::uint32_t& word) {
    // The check words lie in the EBOOT's code segment, mapped in any process
    // the bootstrap was patched into (the RPCS3 patch matches the EBOOT hash).
    if (address & 3) return false;
    word = *reinterpret_cast<const volatile std::uint32_t*>(static_cast<std::uintptr_t>(address));
    return true;
}

// Reads a whole file into buf (NUL-terminated); its size, or -1.
long read_file(const char* path, char* buf, std::size_t cap) {
    std::int32_t fd;
    if (lv2::open(path, lv2::kOpenRead, fd) != 0) return -1;
    std::size_t n = 0;
    while (n + 1 < cap) {
        std::uint64_t got = 0;
        if (lv2::read(fd, buf + n, cap - 1 - n, got) != 0) {
            lv2::close(fd);
            return -1;
        }
        if (got == 0) break;
        n += static_cast<std::size_t>(got);
    }
    // One more byte means the file is larger than the buffer.
    char extra;
    std::uint64_t got = 0;
    bool more = n + 1 >= cap && lv2::read(fd, &extra, 1, got) == 0 && got == 1;
    lv2::close(fd);
    if (more) return -2;
    buf[n] = '\0';
    return static_cast<long>(n);
}

// Lists the mod folders; returns how many.
std::size_t scan(const char* mods_dir) {
    std::int32_t dir;
    if (lv2::opendir(mods_dir, dir) != 0) {
        log::line("no mods folder (%s)", mods_dir);
        return 0;
    }
    static lv2::Dirent entry;
    std::size_t count = 0;
    bool full = false;
    while (true) {
        std::uint64_t got = 0;
        if (lv2::readdir(dir, entry, got) != 0 || got == 0) break;
        Str name(entry.name, entry.name_length);
        if (entry.type != lv2::kDirentDirectory || name == Str(".") || name == Str("..")) continue;
        if (count == kMaxMods) {
            full = true;
            continue;
        }
        Mod& m = g_mods[count];
        m = Mod{};
        if (!copy(m.folder, sizeof m.folder, name)) {
            log::line("skipped a folder with a name longer than %u characters", unsigned(kFileMax - 1));
            continue;
        }
        ++count;
    }
    lv2::closedir(dir);
    if (full) log::line("more than %u mod folders; the others are ignored", unsigned(kMaxMods));
    return count;
}

void read_manifests(const char* mods_dir, std::size_t count) {
    char path[kPathMax];
    for (std::size_t i = 0; i < count; ++i) {
        Mod& m = g_mods[i];
        Buf p(path, sizeof path);
        p.fmt("%s/%s/mod.json", mods_dir, m.folder);
        Buf reason(m.reason, sizeof m.reason);
        long n = p.truncated() ? -1 : read_file(path, g_manifest_text, sizeof g_manifest_text);
        if (n == -2) {
            reason.fmt("mod.json is larger than %u bytes", unsigned(kManifestMax - 1));
            continue;
        }
        if (n < 0) {
            reason.add("no mod.json in the folder");
            continue;
        }
        char error[kReasonMax - 16];
        Buf e(error, sizeof error);
        if (parse_manifest(g_manifest_text, static_cast<std::size_t>(n), m.manifest, e)) {
            m.has_manifest = true;
        } else {
            reason.fmt("mod.json: %s", error);
        }
    }
}

// Loads and starts one mod; false (with m.reason) on failure.
bool load(const char* mods_dir, Mod& m, std::size_t index) {
    g_luna_mods[index].guid = m.manifest.guid;
    g_luna_mods[index].folder = m.folder;
    g_luna_mods[index].unsafe = m.manifest.unsafe;
    if (m.manifest.module[0] == '\0') return true;   // UI-only mod: nothing to load (its "ui" block is served later)
    char path[kPathMax];
    Buf p(path, sizeof path);
    p.fmt("%s/%s/%s", mods_dir, m.folder, m.manifest.module);
    Buf reason(m.reason, sizeof m.reason);
    if (p.truncated()) {
        reason.add("path too long");
        return false;
    }
    if (!lv2::exists(path)) {
        reason.fmt("%s not found in the folder", m.manifest.module);
        return false;
    }
    std::int32_t id = lv2::prx_load(path);
    if (id < 0) {
        reason.fmt("cannot load %s (error %x)", m.manifest.module, static_cast<unsigned>(id));
        return false;
    }
    std::int32_t result = 0;
    g_starts[index] = LunaStart{LUNA_START_MAGIC, sizeof(LunaStart), &api::table(), &g_luna_mods[index]};
    std::int32_t r = lv2::prx_start(id, result, &g_starts[index]);
    // module_start: 0 = stays resident, 1 = done (and may be unloaded).
    // Anything else is a failure: lv2 unloads the module and returns the
    // result as the error of the second _sys_prx_start_module (RPCS3,
    // 2026-12-12), so check it before r.
    if (result != 0 && result != 1) {
        reason.fmt("its module_start failed (returned %d)", result);
        return false;
    }
    if (r != 0) {
        reason.fmt("cannot start %s (error %x)", m.manifest.module, static_cast<unsigned>(r));
        return false;
    }
    return true;
}

void run(const void* directory) {
    log::line("LunaModLoader %s (API %d)", LUNA_LOADER_VERSION, LUNA_API_VERSION);
    Detection d = detect(kGameVersions, kGameVersionCount, read_memory);
    if (!d.game) {
        if (d.closest)
            log::line("unknown game or version (closest: %s %s %s, %u of %u check words match); no mods loaded",
                      d.closest->title, d.closest->title_id, d.closest->app_ver, unsigned(d.closest_matched),
                      unsigned(d.closest->check_count));
        else
            log::line("unknown game or version; no mods loaded");
        return;
    }
    const GameVersion& g = *d.game;
    char usrdir[kPathMax], mods_dir[kPathMax], log_path[kPathMax];
    Buf(usrdir, sizeof usrdir).fmt(LUNA_USRDIR_FORMAT, g.title_id);
    Buf(mods_dir, sizeof mods_dir).fmt("%s/mods", usrdir);
    Buf(log_path, sizeof log_path).fmt("%s/luna.log", usrdir);
    log::open_file(log_path);
    log::line("game: %s (%s %s)", g.title, g.title_id, g.app_ver);
    static char usrdir_keep[kPathMax];
    copy(usrdir_keep, sizeof usrdir_keep, Str(usrdir));
    api::init(LunaGameInfo{g.game, g.title, g.title_id, g.app_ver, g.eboot_sha1, g.toc}, usrdir_keep);
    int stubs = hook::init(&g, static_cast<const std::uint32_t*>(directory));
    if (stubs < 0)
        log::line("no hook directory from the bootstrap (older Luna patch?): code hooks unavailable");
    else
        log::line("hook stubs in the Luna patch: %d", stubs);

    std::size_t count = scan(mods_dir);
    sort_by_folder(g_mods, count);
    read_manifests(mods_dir, count);
    Target t{Str(g.title_id), AppVersion{}, LUNA_API_VERSION, Str(g.eboot_sha1)};
    parse_app_version(Str(g.app_ver), t.app_ver);   // checked by gamestable.py
    std::size_t n = plan_load_order(g_mods, count, t, g_order);
    api::set_mods(g_mods, count, g_order, n);   // mod_count / mod_info (API 3)
    log::line("%u mod folders, %u to load", unsigned(count), unsigned(n));
    for (std::size_t i = 0; i < count; ++i)
        if (g_mods[i].skipped) log::line("skipped %s: %s", g_mods[i].folder, g_mods[i].reason);
    {
        char list[256];
        Buf u(list, sizeof list);
        for (std::size_t k = 0; k < n; ++k)
            if (g_mods[g_order[k]].manifest.unsafe) u.add(u.size() ? ", " : "").add(Str(g_mods[g_order[k]].manifest.guid));
        if (u.size())
            log::line("warning: unsafe mods (raw addresses, unknown symbols; this EBOOT only): %s", list);
    }

    std::size_t loaded = 0;
    for (std::size_t k = 0; k < n; ++k) {
        Mod& m = g_mods[g_order[k]];
        if (m.skipped) {   // a dependency failed to load
            log::line("skipped %s: %s", m.folder, m.reason);
            continue;
        }
        log::line("loading %s %s (%s/%s)", m.manifest.guid, m.manifest.version_text, m.folder,
                  m.manifest.module[0] ? m.manifest.module : "UI only");
        if (m.manifest.unsafe)
            log::line("warning: %s uses unsafe features (Luna::Unsafe: raw addresses or unknown symbols)",
                      m.manifest.guid);
        if (load(mods_dir, m, g_order[k])) {
            m.loaded = true;
            ++loaded;
            log::line("loaded %s", m.manifest.guid);
        } else {
            m.skipped = true;
            log::line("failed %s: %s", m.manifest.guid, m.reason);
            skip_dependents(g_mods, count, g_order, k + 1, n, g_order[k]);
        }
    }
    log::line("done: %u loaded, %u skipped", unsigned(loaded), unsigned(count - loaded));
    // The log file stays open: mods log while the game runs. Every line is
    // written at once, and the system closes the file when the game exits.
}

}  // namespace

}  // namespace luna

// argp: the hook directory, from the bootstrap (docs/hooks.md).
extern "C" int module_start(std::uint64_t, void* argp) {
    luna::run(argp);
    return 0;   // stays resident: phase 5 hooks and phase 6 services live here
}

extern "C" int module_stop(std::uint64_t, void*) { return 0; }
