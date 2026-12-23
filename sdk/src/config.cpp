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
        case ConfigType::Enum: return "one of its names";
        default: return "a string";
    }
}

void path(char (&out)[96]) {
    luna::Buf b(out, sizeof out);
    b.add(Api().mod_guid(Self())).add(".json");
}

char lower(char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c + ('a' - 'A')) : c; }

// Index of an enum's name, any case; -1 if it is none of them.
std::int32_t find_name(const ConfigSlot& s, Json::Text t) {
    for (std::uint32_t n = 0; n < s.name_count; ++n) {
        std::size_t k = 0;
        while (k < t.size && s.names[n][k] && lower(s.names[n][k]) == lower(t.data[k])) ++k;
        if (k == t.size && !s.names[n][k]) return static_cast<std::int32_t>(n);
    }
    return -1;
}

const char* name_of(const ConfigSlot& s, std::int64_t i) {
    return i >= 0 && i < static_cast<std::int64_t>(s.name_count) ? s.names[i] : "";
}

double step_of(const ConfigSlot& s) {
    if (s.type == ConfigType::Int) return s.step >= 1 ? static_cast<double>(static_cast<std::int64_t>(s.step)) : 1;
    if (s.step > 0) return s.step;
    return s.has_range && s.max > s.min ? (s.max - s.min) / 20 : 0.1;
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
        case ConfigType::Enum:
            if (v.GetType() == Json::Type::String) {
                const std::int32_t n = find_name(s, v.AsText());
                if ((ok = n >= 0)) s.i = n;
            }
            break;
    }
    if (ok && config_limit(s) && log_invalid) Log("config: '%s' is out of its range; using the nearest value", s.key);
    if (!ok && log_invalid) Log("config: '%s' should be %s; using its default", s.key, type_name(s.type));
    return ok;
}

void write_value(Json::Writer& w, const ConfigSlot& s, bool def) {
    switch (s.type) {
        case ConfigType::Bool: w.Bool(def ? s.default_b : s.b); break;
        case ConfigType::Int: w.Int(def ? s.default_i : s.i); break;
        case ConfigType::Float: w.Float(def ? s.default_f : s.f); break;
        case ConfigType::String: w.String(def ? s.default_s : s.s); break;
        case ConfigType::Enum: w.String(name_of(s, def ? s.default_i : s.i)); break;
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

// A number to read: "3", "0.25".
const char* number_text(double v, char* out, std::size_t cap) {
    luna::Buf b(out, cap);
    const std::int64_t whole = v > -9e15 && v < 9e15 ? static_cast<std::int64_t>(v) : 0;
    if (static_cast<double>(whole) == v) b.add_dec(whole);
    else b.add_float(v);
    return out;
}

// "Range: 0.5 to 3, step 0.1", "Values: Easy, Normal"; false: nothing to say.
bool limits_text(const ConfigSlot& s, char* out, std::size_t cap) {
    luna::Buf b(out, cap);
    char n[32];
    if (s.type == ConfigType::Enum) {
        b.add("Values: ");
        for (std::uint32_t k = 0; k < s.name_count; ++k) b.add(k ? ", " : "").add(s.names[k]);
        return true;
    }
    if (!s.has_range) return false;
    b.add("Range: ").add(number_text(s.min, n, sizeof n));
    b.add(" to ").add(number_text(s.max, n, sizeof n));
    return true;
}

// ---- What the loader hands to the Mods menu (LunaConfigOps) ----

char g_item_text[kConfigStringMax];

std::uint32_t ops_count() { return static_cast<std::uint32_t>(g_count); }

std::int32_t ops_get(std::uint32_t index, LunaConfigItem* out) {
    if (!out || index >= g_count) return LUNA_E_ARGS;
    const ConfigSlot& s = g_slots[index];
    *out = LunaConfigItem{};
    out->key = s.key;
    out->description = s.description ? s.description : "";
    out->text = g_item_text;
    g_item_text[0] = '\0';
    switch (s.type) {
        case ConfigType::Bool:
            out->type = LUNA_CONFIG_BOOL;
            out->value = s.b;
            out->default_value = s.default_b;
            copy_text(g_item_text, sizeof g_item_text, s.b ? "true" : "false");
            break;
        case ConfigType::Int:
        case ConfigType::Float: {
            const bool whole = s.type == ConfigType::Int;
            out->type = whole ? LUNA_CONFIG_INT : LUNA_CONFIG_FLOAT;
            out->value = whole ? static_cast<double>(s.i) : s.f;
            out->default_value = whole ? static_cast<double>(s.default_i) : s.default_f;
            out->has_range = s.has_range;
            out->min = s.min;
            out->max = s.max;
            out->step = step_of(s);
            number_text(out->value, g_item_text, sizeof g_item_text);
            break;
        }
        case ConfigType::String:
            out->type = LUNA_CONFIG_STRING;
            copy_text(g_item_text, sizeof g_item_text, s.s);
            break;
        case ConfigType::Enum:
            out->type = LUNA_CONFIG_ENUM;
            out->value = static_cast<double>(s.i);
            out->default_value = static_cast<double>(s.default_i);
            out->has_range = 1;
            out->max = s.name_count ? s.name_count - 1 : 0;
            out->step = 1;
            copy_text(g_item_text, sizeof g_item_text, name_of(s, s.i));
            break;
    }
    return LUNA_OK;
}

// A number moves along the multiples of its step from the smallest value (the
// default without a range), so that adding 0.1 ten times is exactly 1.
double stepped(double value, double from, double step, std::int32_t steps) {
    const double at = (value - from) / step;
    if (!(at > -9e15 && at < 9e15)) return value;
    std::int64_t whole = static_cast<std::int64_t>(at);
    if (static_cast<double>(whole) > at) --whole;   // rounded down
    const double part = at - static_cast<double>(whole);
    if (part > 0.999) ++whole;
    else if (part > 0.001 && steps < 0) ++whole;    // between two: the one below is the first step
    return from + static_cast<double>(whole + steps) * step;
}

std::int32_t ops_step(std::uint32_t index, std::int32_t steps) {
    if (index >= g_count) return LUNA_E_ARGS;
    ConfigSlot& s = g_slots[index];
    switch (s.type) {
        case ConfigType::Bool:
            if (steps % 2) s.b = !s.b;
            break;
        case ConfigType::Int: {
            const std::int64_t step = static_cast<std::int64_t>(step_of(s));
            const std::int64_t from = s.has_range ? static_cast<std::int64_t>(s.min) : s.default_i;
            s.i = static_cast<std::int64_t>(stepped(static_cast<double>(s.i), static_cast<double>(from),
                                                    static_cast<double>(step), steps));
            break;
        }
        case ConfigType::Float:
            s.f = stepped(s.f, s.has_range ? s.min : s.default_f, step_of(s), steps);
            break;
        case ConfigType::Enum:
            if (s.name_count) {   // goes round
                const std::int64_t n = s.name_count;
                s.i = ((s.i + steps) % n + n) % n;
            }
            break;
        case ConfigType::String: return LUNA_E_ARGS;
    }
    config_limit(s);
    return LUNA_OK;
}

std::int32_t ops_save() { return g_file.Save() ? LUNA_OK : LUNA_E_IO; }

const LunaConfigOps kOps = {sizeof(LunaConfigOps), ops_count, ops_get, ops_step, ops_save};

}  // namespace

bool config_limit(ConfigSlot& s) {
    if (s.type == ConfigType::Enum) {
        if (s.i >= 0 && s.i < static_cast<std::int64_t>(s.name_count)) return false;
        s.i = s.default_i;
        return true;
    }
    if (!s.has_range) return false;
    if (s.type == ConfigType::Int) {
        const double v = static_cast<double>(s.i);
        if (v < s.min) s.i = static_cast<std::int64_t>(s.min);
        else if (v > s.max) s.i = static_cast<std::int64_t>(s.max);
        else return false;
        return true;
    }
    if (s.type != ConfigType::Float) return false;
    // Not NaN either.
    if (!(s.f >= s.min)) s.f = s.min;
    else if (s.f > s.max) s.f = s.max;
    else return false;
    return true;
}

ConfigSlot* config_bind(const char* key, ConfigType type, const char* description, bool b, std::int64_t i, double f,
                        const char* s, const ConfigLimits& limits) {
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
    if (limits.range && !(limits.range->min <= limits.range->max)) {
        Log("config: the range of '%s' is upside down; '%s' is not bound", key, key);
        return nullptr;
    }
    if (limits.names && (i < 0 || i >= static_cast<std::int64_t>(limits.names->count))) {
        Log("config: '%s' has no name for its default; it is not bound", key);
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
    if (limits.range) {
        slot.has_range = true;
        slot.min = limits.range->min;
        slot.max = limits.range->max;
        slot.step = limits.range->step;
    }
    if (limits.step) slot.step = limits.step->step;
    if (limits.names) {
        slot.name_count = limits.names->count;
        for (std::uint32_t k = 0; k < limits.names->count; ++k) slot.names[k] = limits.names->names[k];
    }
    if (config_limit(slot)) {
        Log("config: the default of '%s' is out of its range", key);
        slot.default_i = slot.i;
        slot.default_f = slot.f;
    }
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
        char limits[320];
        if (limits_text(s, limits, sizeof limits)) w.Comment(limits);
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
        Api().config_publish(Self(), &kOps);     // the Mods menu shows it
    }
    return g_file;
}
}  // namespace ConfigManager

}  // namespace Luna
