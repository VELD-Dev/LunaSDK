#include "manifest.h"

#include "json.h"

namespace luna {

namespace {

constexpr std::size_t kMaxNodes = 256;

bool id_char(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.' ||
           c == '-';
}

struct Reader {
    const json::Document& doc;
    const json::Node* root;
    Buf& error;

    bool bad(const char* key, const char* what) {
        error.fmt("'%s': %s", key, what);
        return false;
    }

    const json::Node* field(const char* key, json::Type type, bool required, bool& ok) {
        const json::Node* n = doc.get(root, Str(key));
        if (!n) {
            if (required) ok = bad(key, "missing");
            return nullptr;
        }
        if (n->type != type) {
            static const char* const names[] = {"null", "a boolean", "an integer", "a string", "an array",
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

bool game_matches(Str entry, Str game_key, Str title_id, Str app_ver) {
    if (entry == game_key) return true;
    // TITLEID-APPVER
    if (entry.n != title_id.n + 1 + app_ver.n) return false;
    return Str(entry.p, title_id.n) == title_id && entry[title_id.n] == '-' &&
           Str(entry.p + title_id.n + 1, app_ver.n) == app_ver;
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

    if (auto n = r.field("id", json::Type::String, true, ok)) {
        if (!valid_id(n->text)) return r.bad("id", "use letters, digits, '_', '.' and '-' only");
        if (!r.text("id", m.id, sizeof m.id, n->text)) return false;
    }
    if (!ok) return false;
    if (auto n = r.field("name", json::Type::String, false, ok)) {
        if (!r.text("name", m.name, sizeof m.name, n->text)) return false;
    } else if (ok) {
        copy(m.name, sizeof m.name, Str(m.id));
    }
    if (!ok) return false;
    if (auto n = r.field("version", json::Type::String, true, ok)) {
        if (!parse_version(n->text, m.version)) return r.bad("version", "must be numbers separated by dots, e.g. 1.2.0");
        if (!r.text("version", m.version_text, sizeof m.version_text, n->text)) return false;
    }
    if (!ok) return false;
    if (auto n = r.field("api", json::Type::Int, true, ok)) {
        if (n->integer < 1 || n->integer > 0x7FFFFFFF) return r.bad("api", "must be a positive integer");
        m.api = static_cast<std::int32_t>(n->integer);
    }
    if (!ok) return false;
    if (auto n = r.field("games", json::Type::Array, true, ok)) {
        if (n->count == 0) return r.bad("games", "lists no game");
        for (auto g = doc.child(n); g; g = doc.next(g)) {
            if (g->type != json::Type::String || g->text.n == 0) return r.bad("games", "entries must be strings");
            if (m.game_count == kMaxGames) return r.bad("games", "too many entries");
            if (!copy(m.games[m.game_count++], kGameMax, g->text)) return r.bad("games", "entry too long");
        }
    }
    if (!ok) return false;
    if (auto n = r.field("priority", json::Type::Int, false, ok)) {
        if (n->integer < -1000000 || n->integer > 1000000) return r.bad("priority", "out of range");
        m.priority = static_cast<std::int32_t>(n->integer);
    }
    if (!ok) return false;
    if (auto n = r.field("dependencies", json::Type::Object, false, ok)) {
        for (auto d = doc.child(n); d; d = doc.next(d)) {
            if (m.dependency_count == kMaxDependencies) return r.bad("dependencies", "too many entries");
            Dependency& dep = m.dependencies[m.dependency_count++];
            if (!valid_id(d->key) || !copy(dep.id, sizeof dep.id, d->key))
                return r.bad("dependencies", "a key is not a valid mod id");
            if (d->key == Str(m.id)) return r.bad("dependencies", "a mod cannot depend on itself");
            if (d->type != json::Type::String || !parse_version(d->text, dep.min))
                return r.bad("dependencies", "values must be minimum versions, e.g. \"1.0.0\"");
        }
    }
    if (!ok) return false;
    const char* const file_keys[] = {"module", "icon"};
    char* const file_dsts[] = {m.module, m.icon};
    for (int k = 0; k < 2; ++k) {
        const char* key = file_keys[k];
        char* dst = file_dsts[k];
        if (auto n = r.field(key, json::Type::String, false, ok)) {
            if (!valid_id(n->text)) return r.bad(key, "must be a file name in the mod's folder");
            if (!r.text(key, dst, kFileMax, n->text)) return false;
        }
        if (!ok) return false;
    }
    if (m.module[0] == '\0') {
        Buf b(m.module, sizeof m.module);
        b.add(Str(m.id)).add(".sprx");
        if (b.truncated()) return r.bad("id", "too long for a module name");
    }
    if (!Str(m.module).ends_with(".sprx")) return r.bad("module", "must be a .sprx file");
    if (m.icon[0] && !Str(m.icon).ends_with(".png")) return r.bad("icon", "must be a .png file");
    return true;
}

}  // namespace luna
