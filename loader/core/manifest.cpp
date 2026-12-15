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
    r.field("description", json::Type::String, false, ok);   // for mod managers; not kept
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

    if (auto n = r.field("module", json::Type::String, false, ok)) {
        if (!valid_id(n->text)) return r.bad("module", "must be a file name in the mod's folder");
        if (!r.text("module", m.module, sizeof m.module, n->text)) return false;
    }
    if (!ok) return false;
    if (m.module[0] == '\0') {
        Buf b(m.module, sizeof m.module);
        b.add(Str(m.guid)).add(".sprx");
        if (b.truncated()) return r.bad("guid", "too long for a module name");
    }
    if (!Str(m.module).ends_with(".sprx")) return r.bad("module", "must be a .sprx file");
    if (auto n = r.field("icon", json::Type::String, false, ok)) {
        if (!valid_relative_path(n->text)) return r.bad("icon", "must be a path inside the mod's folder");
        if (!r.text("icon", m.icon, sizeof m.icon, n->text)) return false;
    }
    return ok;
}

}  // namespace luna
