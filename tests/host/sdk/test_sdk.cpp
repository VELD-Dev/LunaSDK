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

static LunaApi make_api() {
    LunaApi a{};
    a.size = sizeof a;
    a.mod_guid = fake_guid;
    a.file_read = fake_read;
    a.file_write = fake_write;
    a.json_parse = fake_parse;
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

int main() {
    test_json_values();
    test_json_writer();
    test_config();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
