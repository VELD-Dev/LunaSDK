// Host unit tests for loader/core (text, JSON, manifest, load order, detection).
#include <cstdio>
#include <cstring>
#include <string>

#include "detect.h"
#include "json.h"
#include "manifest.h"
#include "order.h"
#include "text.h"

using namespace luna;

static int g_failures = 0;
static int g_checks = 0;

#define CHECK(cond)                                                                   \
    do {                                                                              \
        ++g_checks;                                                                   \
        if (!(cond)) {                                                                \
            ++g_failures;                                                             \
            std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
        }                                                                             \
    } while (0)

#define CHECK_STR(a, b)                                                                        \
    do {                                                                                       \
        ++g_checks;                                                                            \
        std::string x_(a), y_(b);                                                              \
        if (x_ != y_) {                                                                        \
            ++g_failures;                                                                      \
            std::fprintf(stderr, "%s:%d: \"%s\" != \"%s\"\n", __FILE__, __LINE__, x_.c_str(), y_.c_str()); \
        }                                                                                      \
    } while (0)

// ---- text ------------------------------------------------------------------

static void test_text() {
    char storage[16];
    Buf b(storage, sizeof storage);
    Str s("ab");
    b.fmt("%s=%d %x %S", "k", -42, 0x1Fu, &s);
    CHECK_STR(b.c_str(), "k=-42 0x1F ab");
    CHECK(!b.truncated());
    b.add("0123456789");
    CHECK(b.truncated());
    CHECK(b.size() == 15);

    Version v;
    CHECK(parse_version("1.2.10", v) && v.part[0] == 1 && v.part[1] == 2 && v.part[2] == 10 && v.part[3] == 0);
    Version w;
    CHECK(parse_version("1.2.9", w) && compare(v, w) > 0);
    CHECK(parse_version("1.2", w) && compare(w, v) < 0);
    CHECK(!parse_version("", w));
    CHECK(!parse_version("1..2", w));
    CHECK(!parse_version("1.2.", w));
    CHECK(!parse_version("v1", w));
    CHECK(!parse_version("1.2.3.4.5", w));

    CHECK(compare(Str("a"), Str("b")) < 0);
    CHECK(compare(Str("ab"), Str("a")) > 0);
    CHECK(compare(Str("B"), Str("a")) < 0);   // byte order, not case-folded
    CHECK(Str("mod.sprx").ends_with(".sprx"));

    char small[4];
    CHECK(!copy(small, sizeof small, Str("abcd")));
    CHECK_STR(small, "abc");
}

// ---- JSON ------------------------------------------------------------------

static bool parse(const char* text, json::Document& doc, json::Error& e, std::string& keep) {
    keep = text;
    return doc.parse(&keep[0], keep.size(), e);
}

static void test_json() {
    json::Node nodes[64];
    json::Document doc(nodes, 64);
    json::Error e;
    std::string t;

    CHECK(parse(R"( {"a": [1, -2, true, null, "x\u00e9\n\"y"], "b": {}} )", doc, e, t));
    const json::Node* a = doc.get(doc.root(), "a");
    CHECK(a && a->type == json::Type::Array && a->count == 5);
    const json::Node* n = doc.child(a);
    CHECK(n->type == json::Type::Int && n->integer == 1);
    n = doc.next(n);
    CHECK(n->integer == -2);
    n = doc.next(n);
    CHECK(n->type == json::Type::Bool && n->boolean);
    n = doc.next(n);
    CHECK(n->type == json::Type::Null);
    n = doc.next(n);
    CHECK(n->type == json::Type::String && n->text == Str("x\xC3\xA9\n\"y"));
    CHECK(!doc.next(n));
    CHECK(doc.get(doc.root(), "b")->type == json::Type::Object);
    CHECK(!doc.get(doc.root(), "c"));

    CHECK(parse("\xEF\xBB\xBF{}", doc, e, t));   // BOM
    CHECK(parse("\"\\ud83d\\ude00\"", doc, e, t) && doc.root()->text == Str("\xF0\x9F\x98\x80"));

    CHECK(!parse("{\"a\": 1,}", doc, e, t));
    CHECK(e.line == 1 && e.column == 9);
    CHECK(!parse("{\n  \"a\" 1\n}", doc, e, t));
    CHECK(e.line == 2 && std::strcmp(e.message, "':' expected") == 0);
    CHECK(!parse("[1.5]", doc, e, t));
    CHECK(!parse("[01]", doc, e, t));
    CHECK(!parse("\"abc", doc, e, t));
    CHECK(!parse("{} x", doc, e, t));
    CHECK(!parse("\"\\ud800\"", doc, e, t));
    CHECK(!parse("", doc, e, t));

    json::Node few[3];
    json::Document small(few, 3);
    CHECK(!parse("[1, 2, 3]", small, e, t));
    CHECK(std::strcmp(e.message, "too many values") == 0);

    std::string deep(40, '[');
    deep += std::string(40, ']');
    CHECK(!parse(deep.c_str(), doc, e, t));
}

// ---- manifest --------------------------------------------------------------

static bool manifest(const char* text, Manifest& m, std::string& error) {
    std::string t(text);
    char eb[256];
    Buf b(eb, sizeof eb);
    bool ok = parse_manifest(&t[0], t.size(), m, b);
    error = b.c_str();
    return ok;
}

static void test_manifest() {
    Manifest m;
    std::string err;
    CHECK(manifest(R"({
        "id": "better-camera", "name": "Better Camera", "version": "1.4.2", "api": 1,
        "games": ["acit"], "priority": -5,
        "dependencies": {"luna-utils": "2.0"}, "icon": "icon.png"
    })", m, err));
    CHECK_STR(err, "");
    CHECK_STR(m.id, "better-camera");
    CHECK_STR(m.name, "Better Camera");
    CHECK_STR(m.version_text, "1.4.2");
    CHECK(m.api == 1 && m.priority == -5 && m.game_count == 1);
    CHECK(m.dependency_count == 1 && m.dependencies[0].min.part[0] == 2);
    CHECK_STR(m.dependencies[0].id, "luna-utils");
    CHECK_STR(m.module, "better-camera.sprx");   // default
    CHECK_STR(m.icon, "icon.png");

    CHECK(manifest(R"({"id": "x", "version": "1", "api": 1, "games": ["NPUA80966-01.20"], "module": "y.sprx"})", m, err));
    CHECK_STR(m.name, "x");
    CHECK_STR(m.module, "y.sprx");
    CHECK(m.priority == 0);

    CHECK(!manifest(R"({"version": "1", "api": 1, "games": ["acit"]})", m, err));
    CHECK_STR(err, "'id': missing");
    CHECK(!manifest(R"({"id": "a/b", "version": "1", "api": 1, "games": ["acit"]})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "one", "api": 1, "games": ["acit"]})", m, err));
    CHECK(err.find("'version'") == 0);
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": "1", "games": ["acit"]})", m, err));
    CHECK_STR(err, "'api': must be an integer");
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": []})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": ["acit"], "dependencies": {"a": "1"}})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": ["acit"], "dependencies": {"b": 1}})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": ["acit"], "module": "a.elf"})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": ["acit"], "icon": "../x.png"})", m, err));
    CHECK(!manifest(R"({"id": "a", "version": "1", "api": 1, "games": ["acit"], "icon": "x.jpg"})", m, err));
    CHECK(!manifest(R"([1])", m, err));
    CHECK(!manifest(R"({"id": "a",)", m, err));
    CHECK(err.find("line 1, column") == 0);

    CHECK(game_matches("acit", "acit", "NPUA80966", "01.20"));
    CHECK(game_matches("NPUA80966-01.20", "acit", "NPUA80966", "01.20"));
    CHECK(!game_matches("NPUA80966-01.00", "acit", "NPUA80966", "01.20"));
    CHECK(!game_matches("tod", "acit", "NPUA80966", "01.20"));
}

// ---- load order ------------------------------------------------------------

static Mod g_mods[kMaxMods];
static std::size_t g_count;

static void add(const char* folder, const char* json) {
    Mod& m = g_mods[g_count++];
    m = Mod{};
    copy(m.folder, sizeof m.folder, Str(folder));
    std::string t(json), err;
    char eb[160];
    Buf b(eb, sizeof eb);
    m.has_manifest = parse_manifest(&t[0], t.size(), m.manifest, b);
    if (!m.has_manifest) copy(m.reason, sizeof m.reason, b.str());
}

static std::string mf(const char* id, int priority, const char* deps = "{}", const char* games = "[\"acit\"]",
                      int api = 1, const char* version = "1.0") {
    char b[512];
    std::snprintf(b, sizeof b,
                  R"({"id": "%s", "version": "%s", "api": %d, "games": %s, "priority": %d, "dependencies": %s})", id,
                  version, api, games, priority, deps);
    return b;
}

static std::string plan(std::size_t* order, std::size_t& n) {
    Target t{"acit", "NPUA80966", "01.20", 1};
    n = plan_load_order(g_mods, g_count, t, order);
    std::string s;
    for (std::size_t i = 0; i < n; ++i) s += std::string(s.empty() ? "" : " ") + g_mods[order[i]].manifest.id;
    return s;
}

static const Mod* by_folder(const char* folder) {
    for (std::size_t i = 0; i < g_count; ++i)
        if (std::strcmp(g_mods[i].folder, folder) == 0) return &g_mods[i];
    return nullptr;
}

static void test_order() {
    std::size_t order[kMaxMods], n;

    g_count = 0;
    add("z", mf("zeta", 0).c_str());
    add("a", mf("alpha", 0).c_str());
    add("m", mf("mid", -1).c_str());
    add("b", mf("beta", 5).c_str());
    sort_by_folder(g_mods, g_count);
    CHECK_STR(g_mods[0].folder, "a");
    CHECK_STR(g_mods[3].folder, "z");
    CHECK_STR(plan(order, n), "mid alpha zeta beta");

    // Dependencies come first even against priority.
    g_count = 0;
    add("a", mf("app", -10, R"({"lib": "1.0"})").c_str());
    add("l", mf("lib", 10).c_str());
    add("o", mf("other", 0).c_str());
    CHECK_STR(plan(order, n), "other lib app");

    // Missing, too old, wrong game, newer API, duplicate id, invalid manifest.
    g_count = 0;
    add("a", mf("needs-missing", 0, R"({"ghost": "1"})").c_str());
    add("b", mf("needs-new", 0, R"({"lib": "2.0"})").c_str());
    add("c", mf("lib", 0).c_str());
    add("d", mf("tod-only", 0, "{}", R"(["tod"])").c_str());
    add("e", mf("future", 0, "{}", R"(["acit"])", 2).c_str());
    add("f", mf("lib", 0).c_str());
    add("g", "{ broken");
    add("h", mf("chained", 0, R"({"needs-missing": "1"})").c_str());
    CHECK_STR(plan(order, n), "lib");
    CHECK_STR(by_folder("a")->reason, "dependency 'ghost' is not installed");
    CHECK_STR(by_folder("b")->reason, "dependency 'lib' is version 1.0, older than required");
    CHECK_STR(by_folder("d")->reason, "made for another game (manifest 'games')");
    CHECK_STR(by_folder("e")->reason, "needs loader API 2; this loader has API 1");
    CHECK_STR(by_folder("f")->reason, "id already used by the mod in folder 'c'");
    CHECK(by_folder("g")->skipped && std::string(by_folder("g")->reason).find("line 1") == 0);
    CHECK_STR(by_folder("h")->reason, "dependency 'needs-missing' is skipped");

    // Cycle.
    g_count = 0;
    add("a", mf("x", 0, R"({"y": "1"})").c_str());
    add("b", mf("y", 0, R"({"x": "1"})").c_str());
    add("c", mf("free", 0).c_str());
    CHECK_STR(plan(order, n), "free");
    CHECK_STR(by_folder("a")->reason, "dependency cycle");
    CHECK_STR(by_folder("b")->reason, "dependency cycle");

    // A load failure takes its dependents with it, not the others.
    g_count = 0;
    add("a", mf("base", 0).c_str());
    add("b", mf("plugin", 0, R"({"base": "1"})").c_str());
    add("c", mf("plugin2", 0, R"({"plugin": "1"})").c_str());
    add("d", mf("solo", 1).c_str());
    CHECK_STR(plan(order, n), "base plugin plugin2 solo");
    g_mods[order[0]].skipped = true;
    CHECK(skip_dependents(g_mods, g_count, order, 1, n, order[0]) == 2);
    CHECK_STR(by_folder("b")->reason, "dependency 'base' failed to load");
    CHECK_STR(by_folder("c")->reason, "dependency 'plugin' failed to load");
    CHECK(!by_folder("d")->skipped);
}

// ---- detection -------------------------------------------------------------

static const CheckWord kA[] = {{0x10000, 0x11111111}, {0x10004, 0x22222222}};
static const CheckWord kB[] = {{0x10000, 0x11111111}, {0x10004, 0x33333333}};
static const GameVersion kTable[] = {
    {"g", "Game", "NPUA00001", "01.00", "", kA, 2},
    {"g", "Game", "NPUA00001", "01.01", "", kB, 2},
};

static std::uint32_t g_mem_10004;
static bool read32(std::uint32_t address, std::uint32_t& w) {
    if (address == 0x10000) { w = 0x11111111; return true; }
    if (address == 0x10004) { w = g_mem_10004; return true; }
    return false;
}

static void test_detect() {
    g_mem_10004 = 0x33333333;
    Detection d = detect(kTable, 2, read32);
    CHECK(d.game == &kTable[1]);
    g_mem_10004 = 0x44444444;
    d = detect(kTable, 2, read32);
    CHECK(!d.game && d.closest && d.closest_matched == 1);
}

int main() {
    test_text();
    test_json();
    test_manifest();
    test_order();
    test_detect();
    std::printf("%d checks, %d failed\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
