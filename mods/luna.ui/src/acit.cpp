// luna.ui for A Crack in Time (NPUA80966 01.20, Scaleform GFx 2.x).
//
// Contract with the mods' movies: docs/ui-patches.md. Three parts:
//   - the file opener hook gives the game a mod's file for an "override";
//   - once per frame, each new instance of a screen's movie gets the clips of
//     the mods that inject into it;
//   - the FSCommand hook answers Luna.GetMods, the settings commands
//     (Luna.GetConfig, Luna.StepConfig, Luna.SaveConfig) and Localize2 "luna.*".
// The game creates, runs and deletes its movies on the main thread, inside
// GameStates_Update; LUNA_ON_FRAME runs after it.
#define LUNA_ALLOW_NAMED
#include <luna/luna.h>
#include <luna/games/acit/game.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/types.h>
#include <luna/games/acit/ui.h>

#include "logic.h"

using namespace Luna::Games::ACIT;
using namespace Luna::Games::ACIT::Globals;
using luna_ui::Text;
using UI::Movie;

namespace {

// Slots of the vtables (decls/acit/globals.yaml).
constexpr std::uint32_t kOnCommand = 2;   // UIFSCommandHandler_Vtable
constexpr std::uint32_t kOpenFile = 2;    // UIFileOpener_Vtable

constexpr std::uint32_t kMaxInjects = 32, kMaxOverrides = 32;
constexpr std::uint32_t kFirstDepth = 100000;     // above the screens' own clips
// The game opens at most 100 UI files between two UI rebuilds, and an icon is
// two (.swf and .tga): the mods after these get the placeholder.
constexpr std::uint32_t kMaxIcons = 30;
constexpr const char* kMarker = "_root.luna_ui";  // set in a movie once its clips are in

// ---- What the mods ask for ------------------------------------------------------

struct Inject {
    const char* screen;
    std::uint32_t file_hash;   // of the screen's file, 0 until the UI file list has it
    std::uint32_t nth;         // the mod's nth movie in this screen
    const char* guid;
    Text<192> url;             // "/mods/<folder>/<movie>"
};
struct Override {
    const char* game_file;
    const char* guid;
    Text<192> file;
};

Inject g_injects[kMaxInjects];
std::uint32_t g_inject_count = 0;
Override g_overrides[kMaxOverrides];
std::uint32_t g_override_count = 0;
bool g_injecting = false;

void read_mods() {
    LunaModInfo m;
    for (std::uint32_t i = 0; Luna::Api().mod_info(i, &m) == LUNA_OK; ++i) {
        if (m.state == LUNA_MOD_FAILED) continue;
        for (std::uint32_t k = 0; k < m.inject_count; ++k) {
            if (g_inject_count == kMaxInjects) {
                Luna::Log("too many injected movies: %s's %s is left out", m.guid, m.injects[k].movie);
                continue;
            }
            Inject& in = g_injects[g_inject_count++];
            in.screen = m.injects[k].screen;
            in.guid = m.guid;
            in.nth = 1;
            for (std::uint32_t j = 0; j < k; ++j) in.nth += luna_ui::equal_no_case(m.injects[j].screen, in.screen);
            in.url.add("/mods/").add(m.folder).add("/").add(m.injects[k].movie);
        }
        for (std::uint32_t k = 0; k < m.override_count; ++k) {
            const LunaUiOverride& o = m.overrides[k];
            Override* slot = nullptr;
            for (std::uint32_t j = 0; j < g_override_count; ++j)
                if (luna_ui::equal_no_case(g_overrides[j].game_file, o.game_file)) slot = &g_overrides[j];
            if (slot) {
                Luna::Log("conflict: %s and %s both replace %s; %s is used (loaded later)", slot->guid, m.guid,
                          o.game_file, m.guid);
            } else if (g_override_count == kMaxOverrides) {
                Luna::Log("too many replaced files: %s's %s is left out", m.guid, o.game_file);
                continue;
            } else {
                slot = &g_overrides[g_override_count++];
            }
            *slot = Override{o.game_file, m.guid, {}};
            slot->file.add("/mods/").add(m.folder).add("/").add(o.path);
        }
    }
}

// ---- Replaced files ---------------------------------------------------------------

// open(this, path). May run on the UI's loading thread: g_overrides is not
// changed after OnLoad.
void on_open_file(LunaHookContext* ctx, void*) {
    const auto* path = reinterpret_cast<const char*>(static_cast<std::uintptr_t>(ctx->gpr[1] & 0xFFFFFFFFu));
    if (!path) return;
    for (std::uint32_t i = 0; i < g_override_count; ++i)
        if (luna_ui::equal_no_case(path, g_overrides[i].game_file)) {
            ctx->gpr[1] = UI::detail::address(g_overrides[i].file.c_str());
            return;
        }
}

// ---- Injected movies ----------------------------------------------------------------

/// Finds the files of the screens not found yet. The UI file list exists
/// only while the UI is loaded.
void find_screens() {
    static std::uint32_t wait = 0;
    if (wait) {
        --wait;
        return;
    }
    bool missing = false;
    for (std::uint32_t i = 0; i < g_inject_count; ++i) missing = missing || !g_injects[i].file_hash;
    if (!missing) return;
    wait = 60;
    for (std::uint32_t i = 0; i < g_inject_count; ++i)
        if (!g_injects[i].file_hash) g_injects[i].file_hash = UI::ScreenHash(g_injects[i].screen);
}

void inject(const Movie& movie, const Inject& in, std::uint32_t depth) {
    Text<128> name;
    luna_ui::clip_name(name, in.guid, in.nth);
    Text<160> load;
    load.add("_root.").add(name.c_str()).add(".loadMovie");
    if (!name.ok() || !load.ok() || !in.url.ok()) {
        Luna::Log("%s: name too long, not loaded into %s", in.guid, in.screen);
        return;
    }
    if (!movie.Invoke("_root.createEmptyMovieClip", name.c_str(), depth))
        Luna::Log("%s: cannot create %s in %s", in.guid, name.c_str(), in.screen);
    else if (!movie.Invoke(load.c_str(), in.url.c_str()))
        Luna::Log("%s: cannot load %s into %s", in.guid, in.url.c_str(), in.screen);
    else
        Luna::Log("%s: %s loaded into %s (%s)", in.guid, in.url.c_str(), in.screen, name.c_str());
}

void inject_all() {
    find_screens();
    UI::ForEachMovie([](const Movie& movie) {
        const std::uint32_t hash = movie.FileHash();
        if (!hash) return false;
        bool wanted = false;
        for (std::uint32_t k = 0; k < g_inject_count; ++k) wanted = wanted || g_injects[k].file_hash == hash;
        if (!wanted || movie.Has(kMarker)) return false;
        // The mark is in the movie itself: a new instance does not have it,
        // even at the address of a deleted one.
        movie.Set(kMarker, true);
        if (!movie.Has(kMarker)) {
            Luna::Log("cannot mark a movie as done: injected movies are off");
            g_injecting = false;
            return true;
        }
        for (std::uint32_t k = 0; k < g_inject_count; ++k)
            if (g_injects[k].file_hash == hash) inject(movie, g_injects[k], kFirstDepth + k);
        return false;
    });
}

// ---- Texts --------------------------------------------------------------------------

/// The texts of one language file, kept until another one is needed.
struct Texts {
    std::int32_t mod = -1;
    const char* code = nullptr;
    char text[16 * 1024];
    Luna::Json::Document<256> doc;

    Luna::Json::Text find(std::uint32_t index, const LunaModInfo& m, const char* language,
                          const luna_ui::LocalizeRequest& r) {
        if (mod != static_cast<std::int32_t>(index) || code != language) load(index, m, language);
        for (auto v = doc.Root().First(); !v.IsMissing(); v = v.Next()) {
            const Luna::Json::Text k = v.Key();
            if (k.size == r.key_size && __builtin_memcmp(k.data, r.key, k.size) == 0) return v.AsText();
        }
        return {};
    }

private:
    void load(std::uint32_t index, const LunaModInfo& m, const char* language) {
        mod = static_cast<std::int32_t>(index);
        code = language;
        text[0] = '\0';
        doc.Parse(text, 0);   // empties it
        Text<192> path;
        path.add(m.lang).add("/").add(language).add(".json");
        std::uint32_t size = 0;
        const std::int32_t r = Luna::Api().mod_file_read(index, path.c_str(), text, sizeof text - 1, &size);
        if (r != LUNA_OK) {
            Luna::Log("%s: %s: %s", m.guid, path.c_str(), Luna::Files::ErrorText(r));
            return;
        }
        text[size] = '\0';
        if (!doc.Parse(text, size)) Luna::Log("%s: %s:%u: %s", m.guid, path.c_str(), doc.ErrorLine(), doc.Error());
    }
};
Texts g_current, g_english;

/// Answers Localize2 for a mod's key. false: not a mod's key, the game's.
bool localize(const Movie& movie, const char* args) {
    if (!luna_ui::after(args, "luna.")) return false;
    LunaModInfo m;
    const auto r = luna_ui::parse_localize(args, Luna::Api().mod_count(), [&m](std::uint32_t i) {
        return Luna::Api().mod_info(i, &m) == LUNA_OK ? m.guid : "";
    });
    if (r.mod < 0 || Luna::Api().mod_info(static_cast<std::uint32_t>(r.mod), &m) != LUNA_OK) return false;
    if (!m.lang[0]) return true;
    const auto index = static_cast<std::uint32_t>(r.mod);
    const char* code = luna_ui::language_code(Luna::Global<Language_Current>());
    Luna::Json::Text t{};
    if (!luna_ui::equal(code, "en")) t = g_current.find(index, m, code, r);
    if (!t.data) t = g_english.find(index, m, "en", r);
    if (!t.data) {
        Luna::Log("no text for %s", args);
        return true;   // the movie keeps its default
    }
    static char value[1024];
    if (!t.CopyTo(value, sizeof value)) Luna::Log("text cut: %s", args);
    if (!movie.Set(r.variable, static_cast<const char*>(value))) Luna::Log("cannot set %s", r.variable);
    return true;
}

// ---- Luna.GetMods ---------------------------------------------------------------------

/// The settings that a Mods screen can change: all but the texts.
std::uint32_t settings(std::uint32_t mod) {
    const LunaConfigOps* ops = Luna::Api().mod_config(mod);
    std::uint32_t n = 0;
    LunaConfigItem item;
    for (std::uint32_t i = 0; ops && ops->get(i, &item) == LUNA_OK; ++i) n += item.type != LUNA_CONFIG_STRING;
    return n;
}

void send_mods(const Movie& movie, const char* clip) {
    Text<256> add, end;
    add.add(clip).add(".luna_addMod");
    end.add(clip).add(".luna_endMods");
    if (!add.ok() || !end.ok()) {
        Luna::Log("Luna.GetMods: path too long");
        return;
    }
    LunaModInfo m;
    std::uint32_t sent = 0, icons = 0;
    for (std::uint32_t i = 0; Luna::Api().mod_info(i, &m) == LUNA_OK; ++i) {
        Text<192> icon;
        if (m.has_icon_movie && icons++ < kMaxIcons) icon.add("/mods/").add(m.folder).add("/.luna/icon.swf");
        // A mod that did not load says why instead of what it does.
        Text<320> failed;
        if (m.state == LUNA_MOD_FAILED) failed.add("NOT LOADED: ").add(m.reason);
        if (!movie.Invoke(add.c_str(), m.guid, m.name, m.version, m.author,
                          m.state == LUNA_MOD_FAILED ? failed.c_str() : m.description, m.unsafe != 0, icon.c_str(), settings(i))) {
            Luna::Log("Luna.GetMods: %s is not callable", add.c_str());
            return;
        }
        ++sent;
    }
    if (icons > kMaxIcons) Luna::Log("Luna.GetMods: %u icons, only the first %u are shown", icons, kMaxIcons);
    if (movie.Invoke(end.c_str())) Luna::Log("Luna.GetMods: %u mods sent to %s", sent, clip);
    else Luna::Log("Luna.GetMods: %s is not callable", end.c_str());
}

// ---- Settings -------------------------------------------------------------------------

const LunaConfigOps* config_of(const char* guid) {
    LunaModInfo m;
    for (std::uint32_t i = 0; Luna::Api().mod_info(i, &m) == LUNA_OK; ++i)
        if (luna_ui::equal(m.guid, guid)) return Luna::Api().mod_config(i);
    return nullptr;
}

UI::Value value_of(const LunaConfigItem& item) {
    return item.type == LUNA_CONFIG_BOOL ? UI::Value(item.value != 0) : UI::Value(item.value);
}

/// "<clip>|<guid>": luna_addConfig for each setting, then luna_endConfig.
void send_config(const Movie& movie, const UI::Args& args) {
    static const char* const kTypes[] = {"bool", "int", "float", "string", "enum"};
    const UI::Clip clip(movie, args[0]);
    const LunaConfigOps* ops = config_of(args[1]);
    LunaConfigItem s;
    for (std::uint32_t i = 0; ops && ops->get(i, &s) == LUNA_OK; ++i) {
        if (s.type >= sizeof kTypes / sizeof kTypes[0]) continue;
        const UI::Value none;
        if (!clip.Invoke("luna_addConfig", s.key, kTypes[s.type], value_of(s), s.text, s.description,
                         s.has_range ? UI::Value(s.min) : none, s.has_range ? UI::Value(s.max) : none, s.step)) {
            Luna::Log("Luna.GetConfig: %s.luna_addConfig is not callable", args[0]);
            return;
        }
    }
    if (!clip.Invoke("luna_endConfig", args[1]))
        Luna::Log("Luna.GetConfig: %s.luna_endConfig is not callable", args[0]);
}

/// "<clip>|<guid>|<key>|<steps>": changes the setting, then luna_setConfig.
void step_config(const Movie& movie, const UI::Args& args) {
    const LunaConfigOps* ops = config_of(args[1]);
    LunaConfigItem s;
    for (std::uint32_t i = 0; ops && ops->get(i, &s) == LUNA_OK; ++i) {
        if (!luna_ui::equal(s.key, args[2])) continue;
        if (ops->step(i, args.AsInt(3, 1)) == LUNA_OK && ops->get(i, &s) == LUNA_OK)
            UI::Clip(movie, args[0]).Invoke("luna_setConfig", s.key, value_of(s), s.text);
        return;
    }
    Luna::Log("Luna.StepConfig: %s has no setting %s", args[1], args[2]);
}

// callback(this, movie, command, args)
void on_command(LunaHookContext* ctx, void*) {
    const auto text = [ctx](int i) {
        const auto* s = reinterpret_cast<const char*>(static_cast<std::uintptr_t>(ctx->gpr[i] & 0xFFFFFFFFu));
        return s ? s : "";
    };
    const char* command = text(2);
    const char* args = text(3);
    if (luna_ui::equal(command, "Localize2")) {
        const Movie movie(static_cast<std::uint32_t>(ctx->gpr[1]));
        if (movie && localize(movie, args)) ctx->skip_original = 1;
    } else if (luna_ui::after(command, "Luna.")) {
        // The game never sees a Luna command. Those of a mod
        // ("Luna.<guid>.<command>") are for that mod's LUNA_UI_COMMAND, a hook
        // on this slot too: it runs after this one.
        ctx->skip_original = 1;
        const Movie movie(static_cast<std::uint32_t>(ctx->gpr[1]));
        if (!movie) return;
        if (luna_ui::equal(command, "Luna.GetMods")) {
            send_mods(movie, args);
        } else if (luna_ui::equal(command, "Luna.GetConfig")) {
            send_config(movie, UI::Args(args));
        } else if (luna_ui::equal(command, "Luna.StepConfig")) {
            step_config(movie, UI::Args(args));
        } else if (luna_ui::equal(command, "Luna.SaveConfig")) {
            if (const LunaConfigOps* ops = config_of(args)) ops->save();   // logs its failure
        }
    }
}

}  // namespace

void Luna::OnLoad() {
    read_mods();
    if (Api().hook_table(Self(), UIFSCommandHandler_Vtable::kName, kOnCommand, on_command, nullptr, nullptr, 0,
                         nullptr) != LUNA_OK)
        return;   // the loader logged why; movies without answers are no use
    if (g_override_count)
        Api().hook_table(Self(), UIFileOpener_Vtable::kName, kOpenFile, on_open_file, nullptr, nullptr, 0, nullptr);
    g_injecting = g_inject_count != 0;
    Log("%u movies to inject, %u files replaced", g_inject_count, g_override_count);
}

LUNA_ON_FRAME() {
    if (g_injecting) inject_all();
}
