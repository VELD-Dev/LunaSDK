// Host tests of the SDK runtime's portable parts: Luna::Json (values, writer)
// and Luna::ConfigManager, over a fake loader API (files in memory, the
// loader's real JSON parser).
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

#include <luna/luna.h>
#include <luna/reflect.h>
#include <luna/games/acit/game.h>

#include "internal.h"
#include "json.h"   // loader/core: the parser behind json_parse
#include "text.h"

static int g_checks = 0, g_failures = 0;
#define CHECK(c)                                                              \
    do {                                                                      \
        ++g_checks;                                                           \
        if (!(c)) {                                                           \
            ++g_failures;                                                     \
            std::fprintf(stderr, "%s:%d: CHECK(%s)\n", __FILE__, __LINE__, #c); \
        }                                                                     \
    } while (0)

// ---- a fake loader ----------------------------------------------------------

static std::map<std::string, std::string> g_files;   // "<root>:<path>"
static std::vector<std::string> g_log;
static int g_writes = 0;

static std::string key(std::int32_t root, const char* path) { return std::to_string(root) + ":" + path; }

static const char* fake_guid(LunaMod*) { return "me.test"; }
static std::int32_t fake_read(LunaMod*, std::int32_t root, const char* path, void* buffer, std::uint32_t cap,
                              std::uint32_t* size) {
    auto it = g_files.find(key(root, path));
    if (it == g_files.end()) return LUNA_E_IO;
    if (it->second.size() > cap) return LUNA_E_TOO_LARGE;
    std::memcpy(buffer, it->second.data(), it->second.size());
    *size = static_cast<std::uint32_t>(it->second.size());
    return LUNA_OK;
}
static std::int32_t fake_write(LunaMod*, std::int32_t root, const char* path, const void* data, std::uint32_t size) {
    g_files[key(root, path)] = std::string(static_cast<const char*>(data), size);
    ++g_writes;
    return LUNA_OK;
}
static std::int32_t fake_parse(char* text, std::uint32_t size, LunaJsonNode* nodes, std::uint32_t cap,
                               LunaJsonError* error) {
    luna::json::Document doc(reinterpret_cast<luna::json::Node*>(nodes), cap);
    luna::json::Error e;
    if (doc.parse(text, size, e)) return static_cast<std::int32_t>(doc.size());
    *error = LunaJsonError{static_cast<std::uint32_t>(e.line), static_cast<std::uint32_t>(e.column), e.message};
    return e.too_many ? LUNA_E_TOO_LARGE : LUNA_E_JSON;
}

static const LunaConfigOps* g_ops = nullptr;
static std::int32_t fake_publish(LunaMod*, const LunaConfigOps* ops) {
    g_ops = ops;
    return LUNA_OK;
}

static LunaApi make_api() {
    LunaApi a{};
    a.size = sizeof a;
    a.mod_guid = fake_guid;
    a.file_read = fake_read;
    a.file_write = fake_write;
    a.json_parse = fake_parse;
    a.config_publish = fake_publish;
    return a;
}
static const LunaApi g_api = make_api();

namespace Luna {
const LunaApi& Api() { return g_api; }
LunaMod* Self() { return nullptr; }
void Log(const char* format, ...) {
    char s[256];
    luna::Buf b(s, sizeof s);
    va_list ap;
    va_start(ap, format);
    b.vfmt(format, ap);
    va_end(ap);
    g_log.push_back(s);
}
namespace Files {
const char* ErrorText(std::int32_t) { return "error"; }
}
namespace Json::detail {
std::int32_t parse(char* text, std::size_t size, LunaJsonNode* nodes, std::size_t capacity, LunaJsonError& error) {
    return fake_parse(text, static_cast<std::uint32_t>(size), nodes, static_cast<std::uint32_t>(capacity), &error);
}
}  // namespace Json::detail
}  // namespace Luna

// ---- JSON ---------------------------------------------------------------------

static void test_json_values() {
    char text[] = R"({"speed": 10, "scale": 1.5, "name": "Clank", "on": true, "list": [1, 2, 3], "nested": {"x": -1}})";
    Luna::Json::Document<32> doc;
    CHECK(doc.Parse(text));
    auto root = doc.Root();
    CHECK(root.GetType() == Luna::Json::Type::Object && root.Size() == 6);
    CHECK(root.Get("speed").AsInt() == 10);
    CHECK(root.Get("speed").AsFloat() == 10.0);
    CHECK(root.Get("scale").AsFloat() == 1.5);
    CHECK(root.Get("scale").AsInt(-7) == -7);   // not an integer: the fallback
    CHECK(root.Get("name").AsText() == "Clank");
    CHECK(root.Get("on").AsBool());
    CHECK(root.Get("list").At(2).AsInt() == 3);
    CHECK(root.Get("list").At(3).IsMissing());
    CHECK(root.Get("nested").Get("x").AsInt() == -1);
    CHECK(root.Get("missing").Get("deeper").AsInt(5) == 5);   // safe on Missing
    char name[4];
    CHECK(!root.Get("name").AsText().CopyTo(name, sizeof name));
    CHECK(std::strcmp(name, "Cla") == 0);
    int n = 0;
    for (auto v = root.Get("list").First(); !v.IsMissing(); v = v.Next()) n += static_cast<int>(v.AsInt());
    CHECK(n == 6);

    char bad[] = "{\"a\": }";
    CHECK(!doc.Parse(bad));
    CHECK(doc.Error() && doc.ErrorLine() == 1);
    Luna::Json::Document<2> small;
    char three[] = "[1, 2, 3]";
    CHECK(!small.Parse(three));
    CHECK(std::strcmp(small.Error(), "more values than the document holds") == 0);
}

static void test_json_writer() {
    char buf[512];
    Luna::Json::Writer w(buf, sizeof buf);
    w.BeginObject();
    w.Comment("first");
    w.Key("a");
    w.Int(1);
    w.Comment("second\nline");
    w.Key("b");
    w.BeginArray();
    w.Float(0.5);
    w.String("q\"\\\n");
    w.Bool(false);
    w.Null();
    w.EndArray();
    w.Key("c");
    w.BeginObject();
    w.EndObject();
    w.EndObject();
    CHECK(w.Ok());
    const char* expected =
        "{\n"
        "  // first\n"
        "  \"a\": 1,\n"
        "  // second line\n"
        "  \"b\": [\n"
        "    0.5,\n"
        "    \"q\\\"\\\\\\n\",\n"
        "    false,\n"
        "    null\n"
        "  ],\n"
        "  \"c\": {}\n"
        "}\n";
    if (std::strcmp(buf, expected) != 0) std::fprintf(stderr, "%s", buf);
    CHECK(std::strcmp(buf, expected) == 0);
    // What it writes reads back.
    Luna::Json::Document<32> doc;
    CHECK(doc.Parse(buf));
    CHECK(doc.Root().Get("b").At(1).AsText() == "q\"\\\n");

    char tiny[8];
    Luna::Json::Writer t(tiny, sizeof tiny);
    t.String("too long for it");
    CHECK(!t.Ok() && std::strlen(tiny) == 7);
}

// ---- config -------------------------------------------------------------------

static void test_config() {
    // No file: defaults, and the file is created after OnLoad.
    auto& cfg = Luna::ConfigManager::InitConfig();
    auto lives = cfg.Bind("lives", 3, "Extra lives at start");
    auto speed = cfg.Bind("speed", 1.25f, "Walk speed multiplier");
    auto god = cfg.Bind("god", false);
    auto title = cfg.Bind("title", "Ratchet");
    CHECK(lives.Value() == 3 && speed.Value() == 1.25f && !god.Value() && std::strcmp(title.Value(), "Ratchet") == 0);
    CHECK(g_writes == 0);
    Luna::detail::config_after_load();
    CHECK(g_writes == 1);
    const std::string& file = g_files["1:me.test.json"];
    CHECK(file.find("// Extra lives at start\n  // Default: 3\n  \"lives\": 3,") != std::string::npos);
    CHECK(file.find("\"speed\": 1.25") != std::string::npos);
    CHECK(file.find("\"title\": \"Ratchet\"") != std::string::npos);
    Luna::detail::config_after_load();   // complete: not written again
    CHECK(g_writes == 1);

    // Same key, same type: same entry; another type: an empty entry.
    CHECK(cfg.Bind("lives", 9).Value() == 3);
    CHECK(!cfg.Bind("lives", 1.0).IsBound());

    // Set + Save, then the file as a user edited it: Reload takes its values,
    // an invalid one keeps the current value, unknown keys are kept on save.
    lives.Set(5);
    CHECK(cfg.Save() && g_files["1:me.test.json"].find("\"lives\": 5") != std::string::npos);
    g_files["1:me.test.json"] =
        "{ // edited\n \"lives\": 7, \"speed\": 2, \"god\": \"yes\", \"title\": \"Clank\", \"old\": 4, \"arr\": [1] }";
    g_log.clear();
    CHECK(cfg.Reload());
    CHECK(lives.Value() == 7 && speed.Value() == 2.0f && !god.Value() && std::strcmp(title.Value(), "Clank") == 0);
    CHECK(g_log.size() == 1 && g_log[0] == "config: 'god' should be a boolean; using its default");
    CHECK(cfg.Save());
    const std::string& saved = g_files["1:me.test.json"];
    CHECK(saved.find("\"old\": 4") != std::string::npos);
    CHECK(saved.find("arr") == std::string::npos);

    // Invalid keys.
    g_log.clear();
    CHECK(!cfg.Bind("", 1).IsBound());
    CHECK(!cfg.Bind("a_key_that_is_much_longer_than_forty_seven_characters", 1).IsBound());
    CHECK(g_log.size() == 2);
}

// Ranges, steps and enums, and the settings as the Mods menu gets them.
enum class Mode { Easy, Normal, Hard };

static LunaConfigItem item(const char* key, std::uint32_t* index = nullptr) {
    LunaConfigItem s{};
    for (std::uint32_t i = 0; g_ops->get(i, &s) == LUNA_OK; ++i)
        if (std::strcmp(s.key, key) == 0) {
            if (index) *index = i;
            return s;
        }
    CHECK(!"no such setting");
    return {};
}
static std::string step(const char* key, std::int32_t steps) {
    std::uint32_t i = 0;
    item(key, &i);
    CHECK(g_ops->step(i, steps) == LUNA_OK);
    return item(key).text;
}

static void test_config_menu() {
    g_files["1:me.test.json"] = "{ \"scale\": 9, \"mode\": \"hARD\", \"other_mode\": \"Brutal\", \"odd\": 7 }";
    auto& cfg = Luna::ConfigManager::InitConfig();
    cfg.Reload();
    g_log.clear();
    auto scale = cfg.Bind("scale", 1.0f, "Size", Luna::ConfigRange(0.5, 3, 0.1));
    auto mode = cfg.Bind("mode", Mode::Normal, "How hard", Luna::ConfigNames("Easy", "Normal", "Hard"));
    auto other = cfg.Bind("other_mode", Mode::Normal, nullptr, Luna::ConfigNames("Easy", "Normal", "Hard"));
    CHECK(scale.Value() == 3.0f && mode.Value() == Mode::Hard && other.Value() == Mode::Normal);
    CHECK(g_log.size() == 2 && g_log[0] == "config: 'scale' is out of its range; using the nearest value" &&
          g_log[1] == "config: 'other_mode' should be one of its names; using its default");

    CHECK(g_ops && g_ops->size == sizeof(LunaConfigOps) && g_ops->get(g_ops->count(), nullptr) == LUNA_E_ARGS);
    LunaConfigItem s = item("scale");
    CHECK(s.type == LUNA_CONFIG_FLOAT && s.has_range && s.min == 0.5 && s.max == 3 && s.step == 0.1 && s.value == 3 &&
          std::strcmp(s.text, "3") == 0 && std::strcmp(s.description, "Size") == 0);
    // The steps add up exactly, and stop at the limits.
    CHECK(step("scale", 1) == "3" && step("scale", -1) == "2.9" && step("scale", -19) == "1");
    CHECK(step("scale", -100) == "0.5");
    for (int k = 0; k < 7; ++k) step("scale", 1);
    CHECK(std::strcmp(item("scale").text, "1.2") == 0);
    scale.Set(99);
    CHECK(scale.Value() == 3.0f);
    // From between two steps: to the next one on that side.
    scale.Set(0.77f);
    CHECK(step("scale", 1) == "0.8");
    scale.Set(0.77f);
    CHECK(step("scale", -1) == "0.7");

    auto bolts = cfg.Bind("bolts", 5000, nullptr, Luna::ConfigStep(500));
    CHECK(!item("bolts").has_range && step("bolts", 2) == "6000" && step("bolts", -3) == "4500" && bolts == 4500);
    auto odd = cfg.Bind("odd", 0, nullptr, Luna::ConfigRange(0, 10, 4));
    CHECK(odd == 7 && step("odd", 1) == "8" && step("odd", 1) == "10" && step("odd", -1) == "8");
    cfg.Bind("plain", 1);
    cfg.Bind("ratio", 1.0, nullptr, Luna::ConfigRange(0, 1));
    CHECK(step("plain", 1) == "2" && item("ratio").step == 0.05 && step("ratio", -1) == "0.95");

    // An enum goes round; a Boolean flips; a text cannot be stepped.
    CHECK(item("mode").type == LUNA_CONFIG_ENUM && item("mode").max == 2 && step("mode", 1) == "Easy" &&
          step("mode", -1) == "Hard" && step("mode", -4) == "Normal" && mode.Value() == Mode::Normal);
    CHECK(item("god").type == LUNA_CONFIG_BOOL && step("god", 1) == "true" && step("god", 1) == "false");
    std::uint32_t title = 0;
    CHECK(item("title", &title).type == LUNA_CONFIG_STRING && g_ops->step(title, 1) == LUNA_E_ARGS);

    CHECK(g_ops->save() == LUNA_OK);
    const std::string& file = g_files["1:me.test.json"];
    CHECK(file.find("// Size\n  // Default: 1.0\n  // Range: 0.5 to 3\n  \"scale\": 0.7") != std::string::npos);
    CHECK(file.find("// Values: Easy, Normal, Hard\n  \"mode\": \"Normal\"") != std::string::npos);

    // Mistakes in the binding.
    CHECK(!cfg.Bind("upside_down", 1, nullptr, Luna::ConfigRange(5, 1)).IsBound());
    CHECK(!cfg.Bind("unnamed", Mode::Hard, nullptr, Luna::ConfigNames("Easy")).IsBound());
    CHECK(cfg.Bind("default_out", 50, nullptr, Luna::ConfigRange(0, 10)) == 10);
}

static void collect(const char* line, void* user) { static_cast<std::vector<std::string>*>(user)->push_back(line); }

static void test_reflect() {
    using Luna::Reflect::Kind;
    // Two classes: 0x10 (root, fields at 0x0 and 0x4) and 0x20 : 0x10.
    static const Luna::Reflect::Field fields[] = {
        {0x0, 4, Kind::Ptr, "vtable", "ptr"},
        {0x4, 4, Kind::U32, "classNumber", "u32"},
        {0x8, 4, Kind::F32, "speed", "float"},
        {0xC, 1, Kind::Bool, "on", "bool(1)"},
        {0xD, 1, Kind::U8, "count", "u8"},
        {0xE, 2, Kind::Enum, "mode", "enum Mode"},
        {0x10, 4, Kind::S32, "delta", "s32"},
        {0x14, 6, Kind::Bytes, "raw", "component(0x6)"},
    };
    static const Luna::Reflect::Class classes[] = {
        {0x10, Luna::Reflect::kNoClass, 0x8, "Base", 0, 2},
        {0x20, 0x10, 0x1C, "Thing", 2, 6},
    };
    const Luna::Reflect::Table table{classes, 2, fields};
    CHECK(Luna::Reflect::Find(table, 0x10) == &classes[0]);
    CHECK(Luna::Reflect::Find(table, 0x20) == &classes[1]);
    CHECK(Luna::Reflect::Find(table, 0x15) == nullptr && Luna::Reflect::Find(table, 0x30) == nullptr);

    alignas(4) unsigned char obj[0x1C] = {};
    std::uint32_t u = 0xC45230, cls = 0x20;
    float speed = 1.5f;
    std::int32_t delta = -3;
    std::uint16_t mode = 2;
    std::memcpy(obj, &u, 4);
    std::memcpy(obj + 4, &cls, 4);
    std::memcpy(obj + 8, &speed, 4);
    obj[0xC] = 1;
    obj[0xD] = 200;
    std::memcpy(obj + 0xE, &mode, 2);
    std::memcpy(obj + 0x10, &delta, 4);
    for (int i = 0; i < 6; ++i) obj[0x14 + i] = static_cast<unsigned char>(0xA0 + i);

    char v[64];
    Luna::Reflect::FormatValue(fields[0], obj, v, sizeof v);
    CHECK(std::strcmp(v, "0x00C45230") == 0);
    Luna::Reflect::FormatValue(fields[1], obj, v, sizeof v);
    CHECK(std::strcmp(v, "32 (0x20)") == 0);
    Luna::Reflect::FormatValue(fields[2], obj, v, sizeof v);
    CHECK(std::strcmp(v, "1.5") == 0);
    Luna::Reflect::FormatValue(fields[3], obj, v, sizeof v);
    CHECK(std::strcmp(v, "true") == 0);
    Luna::Reflect::FormatValue(fields[4], obj, v, sizeof v);
    CHECK(std::strcmp(v, "200 (0xC8)") == 0);
    Luna::Reflect::FormatValue(fields[5], obj, v, sizeof v);
    CHECK(std::strcmp(v, "2") == 0);
    Luna::Reflect::FormatValue(fields[6], obj, v, sizeof v);
    CHECK(std::strcmp(v, "-3") == 0);
    Luna::Reflect::FormatValue(fields[7], obj, v, sizeof v);
    CHECK(std::strcmp(v, "A0A1A2A3 A4A5") == 0);
    CHECK(Luna::Reflect::FormatValue(fields[1], obj, v, 4) == 3 && std::strcmp(v, "32 ") == 0);   // truncated

    std::vector<std::string> lines;
    Luna::Reflect::DumpFields(table, classes[1], obj, collect, &lines);
    CHECK(lines.size() == 6);
    CHECK(lines.size() == 6 && lines[0] == "  +0x8 float speed = 1.5");
    CHECK(lines.size() == 6 && lines[5] == "  +0x14 component(0x6) raw = A0A1A2A3 A4A5");

    // Watch: words 0x8 and 0x10 change, 0xC changes then changes back.
    Luna::Reflect::Watch w(obj, 0x8, 0xE, "thing");   // rounded up to 0x10 bytes
    CHECK(w.size() == 0x10);
    lines.clear();
    CHECK(w.Poll(collect, &lines) == 0 && lines.empty());
    speed = 2.0f;
    std::memcpy(obj + 8, &speed, 4);
    delta = 7;
    std::memcpy(obj + 0x10, &delta, 4);
    obj[0xC] = 0;
    obj[0xC] = 1;
    CHECK(w.Poll(collect, &lines) == 2);
    CHECK(lines.size() == 2 && lines[0] == "thing +0x8: 0x3FC00000 -> 0x40000000 (float 1.5 -> 2.0)");
    CHECK(lines.size() == 2 && lines[1].rfind("thing +0x10: 0xFFFFFFFD -> 0x7 (float ", 0) == 0);
    lines.clear();
    CHECK(w.Poll(collect, &lines) == 0);
    CHECK(Luna::Reflect::Watch(obj, 0, 1000, nullptr).size() == Luna::Reflect::Watch::kMaxBytes);
}

// ---- controllers (game.h, Pad::) ---------------------------------------------

static void test_pad() {
    using namespace Luna::Games::ACIT;
    namespace Pad = Game::Pad;
    PadSlot s{};
    s.leftX = -0.5f; s.leftY = 0.25f; s.rightX = 1.0f; s.rightY = -1.0f;
    s.motion[0] = 0.1f; s.motion[3] = 0.4f;
    s.pressure[8] = 0.75f;    // L1
    s.pressure[11] = 0.5f;    // R2
    s.heldBefore = PadButton::L1;
    s.held = PadButton::L1 | PadButton::R1 | PadButton::L3;
    s.pressed = PadButton::R1 | PadButton::L3;
    s.released = PadButton::Cross;

    CHECK(Pad::IsHeld(s, PadButton::L1));
    CHECK(Pad::IsHeld(s, PadButton::L1 | PadButton::R1));
    CHECK(!Pad::IsHeld(s, PadButton::L1 | PadButton::Cross));
    CHECK(!Pad::IsHeld(s, static_cast<PadButton>(0)));
    CHECK(Pad::IsPressed(s, PadButton::R1));
    CHECK(!Pad::IsPressed(s, PadButton::L1));                   // held since last frame
    CHECK(Pad::IsPressed(s, PadButton::L1 | PadButton::R1));    // combo completes now
    CHECK(!Pad::IsReleased(s, PadButton::Cross));               // was not held before
    s.heldBefore = s.heldBefore | PadButton::Cross;
    CHECK(Pad::IsReleased(s, PadButton::Cross));

    CHECK(Pad::ReadValue<float>(s, PadButton::L1) == 0.75f);
    CHECK(Pad::ReadValue<float>(s, PadButton::R2) == 0.5f);
    CHECK(Pad::ReadValue<float>(s, PadButton::L3) == 1.0f);     // no pressure: held as 0/1
    CHECK(Pad::ReadValue<float>(s, PadButton::Start) == 0.0f);
    CHECK(Pad::ReadValue<float>(s, PadButton::L1 | PadButton::R1) == 0.0f);   // not one button
    Luna::Vec2 l = Pad::ReadValue<Luna::Vec2>(s, PadButton::L3);
    CHECK(l.x == -0.5f && l.y == 0.25f);
    Luna::Vec2 r = Pad::ReadValue<Luna::Vec2>(s, Game::PadAxis::RightStick);
    CHECK(r.x == 1.0f && r.y == -1.0f);
    Luna::Vec2 none = Pad::ReadValue<Luna::Vec2>(s, PadButton::Cross);
    CHECK(none.x == 0.0f && none.y == 0.0f);
    Luna::Vec4 m = Pad::ReadValue<Luna::Vec4>(s, Game::PadAxis::Motion);
    CHECK(m.x == 0.1f && m.w == 0.4f);
    CHECK(Pad::ReadValue<Luna::Vec4>(s, PadButton::L3).x == 0.0f);

    CHECK(Game::Controllers[3] && Game::Controllers[3]->Index() == 3);
    CHECK(Game::Controllers[4] == nullptr);
    static_assert(Game::Pad::PressureIndex(PadButton::R2) == 11, "pressure order");
}

int main() {
    test_pad();
    test_reflect();
    test_json_values();
    test_json_writer();
    test_config();
    test_config_menu();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
