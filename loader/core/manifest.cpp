#include "manifest.h"

#include "json.h"

namespace luna {

namespace {

constexpr std::size_t kMaxNodes = 256;

bool id_char(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.' ||
           c == '-';
}

// Splits "id:range" at the first ':'; range is empty without one.
void split(Str entry, Str& id, Str& range) {
    for (std::size_t i = 0; i < entry.n; ++i)
        if (entry[i] == ':') {
            id = Str(entry.p, i);
            range = Str(entry.p + i + 1, entry.n - i - 1);
            return;
        }
    id = entry;
    range = Str();
}

struct Reader {
    const json::Document& doc;
    const json::Node* root;
    Buf& error;

    bool bad(const char* key, const char* what) {
        error.fmt("'%s': %s", key, what);
        return false;
    }

    bool bad_entry(const char* key, Str entry, const char* what) {
        error.fmt("'%s': \"%S\": %s", key, &entry, what);
        return false;
    }

    // The member, or nullptr. A member of another type sets ok = false.
    const json::Node* field(const char* key, json::Type type, bool required, bool& ok) {
        const json::Node* n = doc.get(root, Str(key));
        if (!n) {
            if (required) ok = bad(key, "missing");
            return nullptr;
        }
        if (n->type != type) {
            static const char* const names[] = {"null", "true or false", "an integer", "a string", "an array",
                                                "an object"};
            error.fmt("'%s': must be %s", key, names[static_cast<int>(type)]);
            ok = false;
            return nullptr;
        }
        return n;
    }

    bool text(const char* key, char* dst, std::size_t cap, Str value) {
        if (value.n == 0) return bad(key, "empty");
        if (!copy(dst, cap, value)) return bad(key, "too long");
        return true;
    }
};


// A game UI file as the game's file opener sees it: "/scaleform/<name>".
bool valid_game_file(Str s) {
    return s.n > 1 && s[0] == '/' && valid_relative_path(Str(s.p + 1, s.n - 1));
}

bool parse_ui(Reader& r, const json::Node* ui, UiBlock& out) {
    const json::Document& doc = r.doc;
    out.present = true;
    const json::Node* v = doc.get(ui, Str("version"));
    if (!v) return r.bad("ui", "'version' missing (this loader reads version 1)");
    if (v->type != json::Type::Int) return r.bad("ui", "'version' must be an integer");
    if (v->integer != kUiVersion) return r.bad("ui", "unsupported 'version' (this loader reads version 1)");
    for (auto f = doc.child(ui); f; f = doc.next(f)) {
        Str k = f->key;
        if (!(k == Str("version") || k == Str("inject") || k == Str("override") || k == Str("lang"))) {
            r.error.fmt("'ui': unknown key \"%S\"", &k);
            return false;
        }
    }
    if (const json::Node* a = doc.get(ui, Str("inject"))) {
        if (a->type != json::Type::Array) return r.bad("ui", "'inject' must be an array");
        for (auto e = doc.child(a); e; e = doc.next(e)) {
            if (e->type != json::Type::Object)
                return r.bad("ui", "'inject' entries must be objects, e.g. {\"screen\": \"MainMenu\", \"movie\": \"ui/x.swf\"}");
            if (out.inject_count == kMaxUiInjects) return r.bad("ui", "too many 'inject' entries");
            const json::Node* screen = doc.get(e, Str("screen"));
            const json::Node* movie = doc.get(e, Str("movie"));
            if (!screen || screen->type != json::Type::String || !valid_id(screen->text))
                return r.bad("ui", "'inject': 'screen' must be a screen name, e.g. \"MainMenu\"");
            if (!movie || movie->type != json::Type::String || !valid_relative_path(movie->text) ||
                !movie->text.ends_with(".swf"))
                return r.bad("ui", "'inject': 'movie' must be a .swf path inside the mod's folder");
            for (auto f = doc.child(e); f; f = doc.next(f))
                if (!(f->key == Str("screen") || f->key == Str("movie"))) {
                    Str k = f->key;
                    r.error.fmt("'ui': 'inject': unknown key \"%S\"", &k);
                    return false;
                }
            UiInject& in = out.injects[out.inject_count++];
            if (!copy(in.screen, sizeof in.screen, screen->text)) return r.bad("ui", "'inject': 'screen' too long");
            if (!copy(in.movie, sizeof in.movie, movie->text)) return r.bad("ui", "'inject': 'movie' too long");
        }
    }
    if (const json::Node* o = doc.get(ui, Str("override"))) {
        if (o->type != json::Type::Object)
            return r.bad("ui", "'override' must be an object, e.g. {\"/scaleform/mainmenu.swf\": \"ui/mainmenu.swf\"}");
        for (auto e = doc.child(o); e; e = doc.next(e)) {
            if (out.override_count == kMaxUiOverrides) return r.bad("ui", "too many 'override' entries");
            if (!valid_game_file(e->key))
                return r.bad("ui", "'override': keys are game UI files as the game opens them, e.g. \"/scaleform/mainmenu.swf\"");
            if (e->type != json::Type::String || !valid_relative_path(e->text))
                return r.bad("ui", "'override': values must be paths inside the mod's folder");
            UiOverride& ov = out.overrides[out.override_count++];
            if (!copy(ov.game_file, sizeof ov.game_file, e->key)) return r.bad("ui", "'override': game file too long");
            if (!copy(ov.path, sizeof ov.path, e->text)) return r.bad("ui", "'override': path too long");
        }
    }
    if (const json::Node* l = doc.get(ui, Str("lang"))) {
        if (l->type != json::Type::String || !valid_relative_path(l->text))
            return r.bad("ui", "'lang' must be a folder inside the mod's folder");
        if (!copy(out.lang, sizeof out.lang, l->text)) return r.bad("ui", "'lang' too long");
    }
    return true;
}
}  // namespace

bool valid_id(Str s) {
    if (s.n == 0 || s[0] == '.') return false;
    for (std::size_t i = 0; i < s.n; ++i)
        if (!id_char(s[i])) return false;
    return true;
}

bool valid_relative_path(Str s) {
    if (s.n == 0) return false;
    std::size_t start = 0;
    for (std::size_t i = 0; i <= s.n; ++i) {
        if (i < s.n && s[i] != '/') continue;
        if (!valid_id(Str(s.p + start, i - start))) return false;   // also rejects "", "." and ".."
        start = i + 1;
    }
    return true;
}

bool valid_title_id(Str s) {
    if (s.n != 9) return false;
    for (std::size_t i = 0; i < 9; ++i) {
        bool ok = i < 4 ? (s[i] >= 'A' && s[i] <= 'Z') : (s[i] >= '0' && s[i] <= '9');
        if (!ok) return false;
    }
    return true;
}

bool targets(const Manifest& m, Str title_id, const AppVersion& app_ver) {
    for (std::size_t g = 0; g < m.game_count; ++g)
        if (Str(m.games[g].title_id) == title_id && m.games[g].versions.contains(app_ver)) return true;
    return false;
}

bool parse_manifest(char* text, std::size_t size, Manifest& m, Buf& error) {
    static json::Node nodes[kMaxNodes];   // the loader is single-threaded
    json::Document doc(nodes, kMaxNodes);
    json::Error je;
    m = Manifest{};
    if (!doc.parse(text, size, je)) {
        error.fmt("line %u, column %u: %s", static_cast<unsigned>(je.line), static_cast<unsigned>(je.column),
                  je.message);
        return false;
    }
    if (doc.root()->type != json::Type::Object) {
        error.add("the manifest must be a JSON object");
        return false;
    }
    Reader r{doc, doc.root(), error};
    bool ok = true;
    const char* why = nullptr;

    if (auto n = r.field("guid", json::Type::String, true, ok)) {
        if (!valid_id(n->text)) return r.bad("guid", "use letters, digits, '_', '.' and '-' only, e.g. me.mymod");
        if (!r.text("guid", m.guid, sizeof m.guid, n->text)) return false;
    }
    if (!ok) return false;
    if (auto n = r.field("name", json::Type::String, true, ok)) {
        if (!r.text("name", m.name, sizeof m.name, n->text)) return false;
    }
    if (!ok) return false;
    if (auto n = r.field("author", json::Type::String, false, ok)) {
        if (!r.text("author", m.author, sizeof m.author, n->text)) return false;
    }
    if (!ok) return false;
    if (auto n = r.field("description", json::Type::String, false, ok)) {
        if (!copy(m.description, sizeof m.description, n->text)) return r.bad("description", "too long");
    }
    if (!ok) return false;
    if (auto n = r.field("version", json::Type::String, true, ok)) {
        if (!parse_semver(n->text, m.version, why)) return r.bad("version", why);
        if (!copy(m.version_text, sizeof m.version_text, n->text)) return r.bad("version", "too long");
    }
    if (!ok) return false;
    if (auto n = r.field("api", json::Type::Int, true, ok)) {
        if (n->integer < 1 || n->integer > 0x7FFFFFFF) return r.bad("api", "must be a positive integer");
        m.api = static_cast<std::int32_t>(n->integer);
    }
    if (!ok) return false;
    if (auto n = r.field("priority", json::Type::Int, false, ok)) {
        if (n->integer < -1000000 || n->integer > 1000000) return r.bad("priority", "out of range");
        m.priority = static_cast<std::int32_t>(n->integer);
    }
    if (!ok) return false;
    if (auto n = r.field("unsafe", json::Type::Bool, false, ok)) m.unsafe = n->boolean;
    if (!ok) return false;
    if (auto n = r.field("eboot_sha1", json::Type::String, false, ok)) {
        bool hex = n->text.n == 40;
        for (std::size_t k = 0; hex && k < 40; ++k) {
            char c = n->text.p[k];
            hex = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f');
        }
        if (!hex) return r.bad("eboot_sha1", "must be 40 lowercase hexadecimal digits");
        copy(m.eboot_sha1, sizeof m.eboot_sha1, n->text);
    }
    if (!ok) return false;
    if (m.unsafe && !m.eboot_sha1[0])
        return r.bad("eboot_sha1", "required when 'unsafe' is true: the EBOOT the mod was built against");

    if (auto n = r.field("games", json::Type::Array, true, ok)) {
        if (n->count == 0) return r.bad("games", "lists no game");
        for (auto g = doc.child(n); g; g = doc.next(g)) {
            if (g->type != json::Type::String) return r.bad("games", "entries must be strings, e.g. \"NPUA80966:[01.00,)\"");
            if (m.game_count == kMaxGames) return r.bad("games", "too many entries");
            Str id, range;
            split(g->text, id, range);
            if (!valid_title_id(id)) return r.bad_entry("games", g->text, "not a title ID (e.g. NPUA80966)");
            GameTarget& t = m.games[m.game_count++];
            copy(t.title_id, sizeof t.title_id, id);
            if (!parse_range(range, t.versions, why)) return r.bad_entry("games", g->text, why);
        }
    }
    if (!ok) return false;

    if (auto n = r.field("dependencies", json::Type::Array, false, ok)) {
        for (auto d = doc.child(n); d; d = doc.next(d)) {
            if (d->type != json::Type::String)
                return r.bad("dependencies", "entries must be strings, e.g. \"me.lib:[1.0.0,2.0.0)\"");
            if (m.dependency_count == kMaxDependencies) return r.bad("dependencies", "too many entries");
            Str id, range;
            split(d->text, id, range);
            if (!valid_id(id)) return r.bad_entry("dependencies", d->text, "not a valid guid");
            if (id == Str(m.guid)) return r.bad_entry("dependencies", d->text, "a mod cannot depend on itself");
            for (std::size_t k = 0; k < m.dependency_count; ++k)
                if (id == Str(m.dependencies[k].guid)) return r.bad_entry("dependencies", d->text, "listed twice");
            Dependency& dep = m.dependencies[m.dependency_count++];
            if (!copy(dep.guid, sizeof dep.guid, id)) return r.bad_entry("dependencies", d->text, "guid too long");
            if (!parse_range(range, dep.versions, why)) return r.bad_entry("dependencies", d->text, why);
            if (!copy(dep.range_text, sizeof dep.range_text, range))
                return r.bad_entry("dependencies", d->text, "range too long");
        }
    }
    if (!ok) return false;

    if (auto n = r.field("ui", json::Type::Object, false, ok)) {
        if (!parse_ui(r, n, m.ui)) return false;
    }
    if (!ok) return false;

    bool has_module = false;
    if (auto n = r.field("module", json::Type::String, false, ok)) {
        if (!valid_id(n->text)) return r.bad("module", "must be a file name in the mod's folder");
        if (!r.text("module", m.module, sizeof m.module, n->text)) return false;
        has_module = true;
    }
    if (!ok) return false;
    if (!has_module && !m.ui.present) {   // a UI-only mod has no module unless it names one
        Buf b(m.module, sizeof m.module);
        b.add(Str(m.guid)).add(".sprx");
        if (b.truncated()) return r.bad("guid", "too long for a module name");
    }
    if (m.module[0] && !Str(m.module).ends_with(".sprx")) return r.bad("module", "must be a .sprx file");
    if (auto n = r.field("icon", json::Type::String, false, ok)) {
        if (!valid_relative_path(n->text)) return r.bad("icon", "must be a path inside the mod's folder");
        if (!r.text("icon", m.icon, sizeof m.icon, n->text)) return false;
    }
    return ok;
}

}  // namespace luna
