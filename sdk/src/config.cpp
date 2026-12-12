// Luna::ConfigManager (sdk/include/luna/config.h): USRDIR/modconfigs/<guid>.json.
// Portable: uses only Luna::Api() (host-tested with a fake one, tests/host/sdk).
#include <luna/config.h>
#include <luna/json.h>
#include <luna/luna.h>

#include "internal.h"
#include "text.h"

namespace Luna {

namespace detail {
namespace {

constexpr std::size_t kTextMax = 16 * 1024;
constexpr std::size_t kNodesMax = 512;

ConfigSlot g_slots[kConfigEntriesMax];
std::size_t g_count = 0;
bool g_initialized = false;
bool g_incomplete = false;   // a key was missing or invalid: write after OnLoad
char g_text[kTextMax];       // the file as read; the document's strings point into it
LunaJsonNode g_nodes[kNodesMax];
std::int32_t g_node_count = 0;
char g_out[kTextMax];
ConfigFile g_file;

const char* type_name(ConfigType t) {
    switch (t) {
        case ConfigType::Bool: return "a boolean";
        case ConfigType::Int: return "an integer";
        case ConfigType::Float: return "a number";
        default: return "a string";
    }
}

void path(char (&out)[96]) {
    luna::Buf b(out, sizeof out);
    b.add(Api().mod_guid(Self())).add(".json");
}

Json::Value root() { return g_node_count > 0 ? Json::Value(g_nodes, 0) : Json::Value(); }

// Reads the file into g_text / g_nodes; false if there is none or it is invalid.
bool read_file() {
    g_node_count = 0;
    char p[96];
    path(p);
    std::uint32_t size = 0;
    std::int32_t r = Api().file_read(Self(), LUNA_ROOT_CONFIG, p, g_text, kTextMax - 1, &size);
    if (r == LUNA_E_IO) return false;   // no file yet
    if (r != LUNA_OK) {
        Log("config modconfigs/%s: %s; using the defaults", p, Files::ErrorText(r));
        return false;
    }
    g_text[size] = '\0';
    LunaJsonError e{};
    g_node_count = Api().json_parse(g_text, size, g_nodes, kNodesMax, &e);
    if (g_node_count <= 0) {
        Log("config modconfigs/%s: line %u, column %u: %s; using the defaults", p, e.line, e.column,
            g_node_count == LUNA_E_TOO_LARGE ? "too many values" : e.message);
        g_node_count = 0;
        return false;
    }
    if (root().GetType() != Json::Type::Object) {
        Log("config modconfigs/%s: not a JSON object; using the defaults", p);
        g_node_count = 0;
        return false;
    }
    return true;
}

// Takes the file's value of the slot's key; false if missing or unusable.
bool take(ConfigSlot& s, bool log_invalid) {
    Json::Value v = root().Get(s.key);
    if (v.IsMissing()) return false;
    bool ok = false;
    switch (s.type) {
        case ConfigType::Bool:
            if ((ok = v.GetType() == Json::Type::Bool)) s.b = v.AsBool();
            break;
        case ConfigType::Int:
            if ((ok = v.GetType() == Json::Type::Int)) s.i = v.AsInt();
            break;
        case ConfigType::Float:
            if ((ok = v.IsNumber())) s.f = v.AsFloat();
            break;
        case ConfigType::String:
            if ((ok = v.GetType() == Json::Type::String)) {
                Json::Text t = v.AsText();
                ok = t.size < kConfigStringMax;
                if (ok) t.CopyTo(s.s, kConfigStringMax);
            }
            break;
    }
    if (!ok && log_invalid) Log("config: '%s' should be %s; using its default", s.key, type_name(s.type));
    return ok;
}

void write_value(Json::Writer& w, const ConfigSlot& s, bool def) {
    switch (s.type) {
        case ConfigType::Bool: w.Bool(def ? s.default_b : s.b); break;
        case ConfigType::Int: w.Int(def ? s.default_i : s.i); break;
        case ConfigType::Float: w.Float(def ? s.default_f : s.f); break;
        case ConfigType::String: w.String(def ? s.default_s : s.s); break;
    }
}

bool bound(Json::Text key) {
    for (std::size_t k = 0; k < g_count; ++k)
        if (key == g_slots[k].key) return true;
    return false;
}

void copy_text(char* dst, std::size_t cap, const char* src) {
    std::size_t k = 0;
    for (; src && src[k] && k + 1 < cap; ++k) dst[k] = src[k];
    dst[k] = '\0';
}

}  // namespace

ConfigSlot* config_bind(const char* key, ConfigType type, const char* description, bool b, std::int64_t i, double f,
                        const char* s) {
    if (!g_initialized) ConfigManager::InitConfig();
    if (!key || !key[0] || luna::cstrlen(key) >= kConfigKeyMax) {
        Log("config: invalid key '%s' (1 to %u characters)", key ? key : "", unsigned(kConfigKeyMax - 1));
        return nullptr;
    }
    for (std::size_t k = 0; k < g_count; ++k) {
        if (luna::Str(g_slots[k].key) == luna::Str(key)) {
            if (g_slots[k].type == type) return &g_slots[k];
            Log("config: '%s' is already bound as %s", key, type_name(g_slots[k].type));
            return nullptr;
        }
    }
    if (g_count == kConfigEntriesMax) {
        Log("config: more than %u keys; '%s' is not bound", unsigned(kConfigEntriesMax), key);
        return nullptr;
    }
    ConfigSlot& slot = g_slots[g_count++];
    slot = ConfigSlot{};
    copy_text(slot.key, sizeof slot.key, key);
    slot.description = description;
    slot.type = type;
    slot.b = slot.default_b = b;
    slot.i = slot.default_i = i;
    slot.f = slot.default_f = f;
    copy_text(slot.s, sizeof slot.s, s);
    copy_text(slot.default_s, sizeof slot.default_s, s);
    if (!take(slot, true)) g_incomplete = true;
    return &slot;
}

void config_after_load() {
    if (g_initialized && g_incomplete) g_file.Save();
}

}  // namespace detail

bool ConfigFile::Save() {
    using namespace detail;
    Json::Writer w(g_out, sizeof g_out);
    w.BeginObject();
    for (std::size_t k = 0; k < g_count; ++k) {
        const ConfigSlot& s = g_slots[k];
        if (s.description && s.description[0]) w.Comment(s.description);
        char def[kConfigStringMax + 16];
        Json::Writer dw(def, sizeof def);   // the default, as JSON
        write_value(dw, s, true);
        char line[sizeof def + 16];
        luna::Buf l(line, sizeof line);
        l.add("Default: ").add(dw.Data());
        w.Comment(line);
        w.Key(s.key);
        write_value(w, s, false);
    }
    // Keys of the file that the mod does not bind (an older or newer
    // version's): kept if they are plain values.
    for (Json::Value v = root().First(); !v.IsMissing(); v = v.Next()) {
        if (bound(v.Key())) continue;
        char key[kConfigKeyMax];
        if (!v.Key().CopyTo(key, sizeof key)) continue;
        switch (v.GetType()) {
            case Json::Type::Null: w.Key(key); w.Null(); break;
            case Json::Type::Bool: w.Key(key); w.Bool(v.AsBool()); break;
            case Json::Type::Int: w.Key(key); w.Int(v.AsInt()); break;
            case Json::Type::Float: w.Key(key); w.Float(v.AsFloat()); break;
            case Json::Type::String: w.Key(key); w.String(v.AsText()); break;
            default: break;   // arrays and objects are dropped
        }
    }
    w.EndObject();
    char p[96];
    path(p);
    if (!w.Ok()) {
        Log("config modconfigs/%s: larger than %u bytes; not saved", p, unsigned(sizeof g_out));
        return false;
    }
    std::int32_t r = Api().file_write(Self(), LUNA_ROOT_CONFIG, p, w.Data(), static_cast<std::uint32_t>(w.Size()));
    if (r != LUNA_OK) {
        Log("config modconfigs/%s: cannot write it: %s", p, Files::ErrorText(r));
        return false;
    }
    g_incomplete = false;
    return true;
}

bool ConfigFile::Reload() {
    using namespace detail;
    if (!read_file()) return false;
    for (std::size_t k = 0; k < g_count; ++k) take(g_slots[k], true);
    return true;
}

namespace ConfigManager {
ConfigFile& InitConfig() {
    using namespace detail;
    if (!g_initialized) {
        g_initialized = true;
        if (!read_file()) g_incomplete = true;   // created after OnLoad
    }
    return g_file;
}
}  // namespace ConfigManager

}  // namespace Luna
