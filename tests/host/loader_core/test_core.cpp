// Host unit tests for loader/core (text, JSON, manifest, load order, detection).
#include <cstdio>
#include <cstring>
#include <string>

#include "detect.h"
#include "json.h"
#include "manifest.h"
#include "order.h"
#include "text.h"
#include "version.h"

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

    CHECK(compare(Str("a"), Str("b")) < 0);
    CHECK(compare(Str("ab"), Str("a")) > 0);
    CHECK(compare(Str("B"), Str("a")) < 0);   // byte order, not case-folded
    CHECK(Str("mod.sprx").ends_with(".sprx"));

    char fb[64];
    auto f = [&](double v) {
        Buf x(fb, sizeof fb);
        x.add_float(v);
        return std::string(x.c_str());
    };
    CHECK(f(2.0) == "2.0");
    CHECK(f(-0.25) == "-0.25");
    CHECK(f(1.0 / 3) == "0.333333");
    CHECK(f(0.9999999) == "1.0");
    CHECK(f(1.5e20) == "1.5e20");
    CHECK(f(2.5e-7) == "2.5e-7");
    CHECK(f(0.0) == "0.0");
    CHECK(f(123456.5) == "123456.5");
    Buf fm(fb, sizeof fb);
    fm.fmt("%f", 0.5);
    CHECK_STR(fb, "0.5");

    char small[4];
    CHECK(!copy(small, sizeof small, Str("abcd")));
    CHECK_STR(small, "abc");
}

// ---- versions --------------------------------------------------------------

static SemVer sv(const char* text) {
    SemVer v;
    const char* e;
    CHECK(parse_semver(text, v, e));
    return v;
}

static AppVersion av(const char* text) {
    AppVersion v;
    CHECK(parse_app_version(text, v));
    return v;
}

static void test_versions() {
    const char* e;
    SemVer v;
    CHECK(parse_semver("1.4.2", v, e) && v.major == 1 && v.minor == 4 && v.patch == 2 && v.pre[0] == 0);
    CHECK(parse_semver("2.0.0-beta.1+build.5", v, e));
    CHECK_STR(v.pre, "beta.1");
    for (const char* bad : {"1", "1.2", "1.2.3.4", "01.2.3", "1.2.3-", "1.2.3-a..b", "1.2.3-01", "1.2.3+", "v1.2.3",
                            "1.2.3-a_b", ""})
        CHECK(!parse_semver(bad, v, e));
    CHECK(parse_semver("1.2.3-0a", v, e));   // alphanumeric, not a leading zero

    // semver.org 11.4: 1.0.0-alpha < -alpha.1 < -alpha.beta < -beta < -beta.2 < -beta.11 < -rc.1 < 1.0.0
    const char* order[] = {"1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
                           "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1", "1.1.0", "2.0.0"};
    for (std::size_t i = 0; i + 1 < sizeof order / sizeof *order; ++i) {
        CHECK(compare(sv(order[i]), sv(order[i + 1])) < 0);
        CHECK(compare(sv(order[i + 1]), sv(order[i])) > 0);
    }
    CHECK(compare(sv("1.0.0+a"), sv("1.0.0+b")) == 0);

    CHECK(compare(av("01.20"), av("1.2")) > 0);   // 20 > 2
    CHECK(compare(av("01.20"), av("1.20")) == 0);
    CHECK(compare(av("01.00"), av("01.01")) < 0);
    AppVersion a;
    CHECK(!parse_app_version("01.", a) && !parse_app_version("a1", a) && !parse_app_version("1.2.3.4.5", a));

    // The ranges of the manifest examples.
    Range<AppVersion> r;
    CHECK(parse_range("[01.00,)", r, e));
    CHECK(r.contains(av("01.00")) && r.contains(av("01.20")) && !r.contains(av("00.99")));
    CHECK(parse_range("(,01.20]", r, e));
    CHECK(r.contains(av("01.20")) && r.contains(av("01.00")) && !r.contains(av("01.21")));
    CHECK(parse_range("(01.00,)", r, e));
    CHECK(!r.contains(av("01.00")) && r.contains(av("01.01")));
    CHECK(parse_range("(,01.20)", r, e));
    CHECK(!r.contains(av("01.20")) && r.contains(av("01.19")));
    CHECK(parse_range("01.20", r, e));
    CHECK(r.contains(av("01.20")) && !r.contains(av("01.21")) && !r.contains(av("01.19")));
    CHECK(parse_range("", r, e) && r.contains(av("99.99")));
    CHECK(parse_range("[ 01.00 , 01.20 ]", r, e) && r.contains(av("01.10")));

    CHECK(!parse_range("[,01.20]", r, e));
    CHECK_STR(e, "an open end takes '(' or ')'");
    CHECK(!parse_range("[01.20,01.00]", r, e));
    CHECK_STR(e, "the range is empty");
    CHECK(!parse_range("[01.00,01.00)", r, e));
    CHECK(parse_range("[01.00,01.00]", r, e));
    CHECK(!parse_range("(,)", r, e));
    CHECK(!parse_range("[01.00", r, e));
    CHECK(!parse_range("[01.00;01.20]", r, e));
    CHECK(!parse_range("[1,2,3]", r, e));

    Range<SemVer> s;
    CHECK(parse_range("[1.0.0,2.0.0)", s, e));
    CHECK(s.contains(sv("1.9.9")) && !s.contains(sv("2.0.0")) && !s.contains(sv("1.0.0-rc.1")));
    CHECK(s.contains(sv("2.0.0-beta")));   // 2.0.0-beta < 2.0.0 in semver order, so it is inside
    CHECK(!parse_range("[1.0,)", s, e));   // semver bounds are full versions

    // Caret.
    CHECK(parse_range("^1.2.0", s, e));
    CHECK(s.contains(sv("1.2.0")) && s.contains(sv("1.9.0")) && s.contains(sv("1.3.0-beta.1")));
    CHECK(!s.contains(sv("1.2.0-beta")) && !s.contains(sv("1.1.9")));
    CHECK(!s.contains(sv("2.0.0-alpha")) && !s.contains(sv("2.0.0")));
    CHECK(parse_range(" ^1.2.0-beta ", s, e) && s.contains(sv("1.2.0-beta")) && s.contains(sv("1.2.0-rc.1")));
    CHECK(parse_range("^0.2.3", s, e));
    CHECK(s.contains(sv("0.2.9")) && !s.contains(sv("0.3.0-0")) && !s.contains(sv("0.3.0")));
    CHECK(parse_range("^0.0.3", s, e));
    CHECK(s.contains(sv("0.0.3")) && !s.contains(sv("0.0.4-beta")) && !s.contains(sv("0.0.4")));
    CHECK(!parse_range("^1.2", s, e));
    CHECK(!parse_range("^4294967295.0.0", s, e));
    CHECK_STR(e, "version too large for '^'");
    CHECK(!parse_range("^[1.0.0,)", s, e));
    CHECK(parse_range("^1.4294967295.0", s, e));   // only the major is raised: 2.0.0-0
    CHECK(!parse_range("^0.4294967295.0", s, e));
    CHECK(!parse_range("^0.0.4294967295", s, e));

    // Tilde.
    CHECK(parse_range("~1.2.0", s, e));
    CHECK(s.contains(sv("1.2.0")) && s.contains(sv("1.2.9")) && s.contains(sv("1.2.10-beta")));
    CHECK(!s.contains(sv("1.3.0-alpha")) && !s.contains(sv("1.3.0")) && !s.contains(sv("1.1.9")));
    CHECK(parse_range("~0.2.3", s, e) && s.contains(sv("0.2.5")) && !s.contains(sv("0.3.0")));
    CHECK(parse_range("~0.0.3", s, e) && s.contains(sv("0.0.7")) && !s.contains(sv("0.1.0")));
    CHECK(!parse_range("~1.2", s, e));
    CHECK(!parse_range("~1.4294967295.0", s, e));
    CHECK_STR(e, "version too large for '~'");
    Range<AppVersion> ga;
    CHECK(!parse_range("^01.20", ga, e));   // not for game versions
    CHECK(!parse_range("~01.20", ga, e));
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

    // Extensions: comments and trailing commas.
    CHECK(parse("{\"a\": [1, 2,], // note\n /* block */ \"b\": 1,}", doc, e, t));
    CHECK(doc.get(doc.root(), "a")->count == 2 && doc.get(doc.root(), "b")->integer == 1);
    CHECK(!parse("[1 /* open", doc, e, t));
    CHECK(!parse("{} /* open", doc, e, t));
    CHECK(std::strcmp(e.message, "unterminated comment") == 0);
    CHECK(!parse("[1,,]", doc, e, t));
    CHECK(!parse("{,}", doc, e, t));
    CHECK(!parse("{\"a\": 1 \"b\": 2}", doc, e, t));
    CHECK(e.line == 1 && e.column == 9);
    CHECK(!parse("{\n  \"a\" 1\n}", doc, e, t));
    CHECK(e.line == 2 && std::strcmp(e.message, "':' expected") == 0);
    CHECK(!parse("[1.]", doc, e, t));
    CHECK(!parse("[1e]", doc, e, t));
    CHECK(!parse("[99999999999999999999]", doc, e, t));   // integer out of range
    CHECK(!parse("[01]", doc, e, t));
    CHECK(!parse("\"abc", doc, e, t));
    CHECK(!parse("{} x", doc, e, t));
    CHECK(!parse("\"\\ud800\"", doc, e, t));
    CHECK(!parse("", doc, e, t));

    // Numbers with a fraction or an exponent: Float.
    CHECK(parse("[1.5, -0.25, 2e3, 1E-2, 7, 12345678901234567890123.0, 0.000001]", doc, e, t));
    n = doc.child(doc.root());
    CHECK(n->type == json::Type::Float && n->number == 1.5 && n->integer == 1);
    n = doc.next(n);
    CHECK(n->type == json::Type::Float && n->number == -0.25);
    n = doc.next(n);
    CHECK(n->type == json::Type::Float && n->number == 2000.0);
    n = doc.next(n);
    CHECK(n->type == json::Type::Float && n->number > 0.00999999 && n->number < 0.01000001);
    n = doc.next(n);
    CHECK(n->type == json::Type::Int && n->integer == 7 && n->number == 7.0);
    n = doc.next(n);
    CHECK(n->type == json::Type::Float && n->number > 1.2345678e22 && n->number < 1.2345679e22);
    n = doc.next(n);
    CHECK(n->number > 0.00000099999 && n->number < 0.00000100001);

    json::Node few[3];
    json::Document small(few, 3);
    CHECK(!parse("[1, 2, 3]", small, e, t));
    CHECK(std::strcmp(e.message, "too many values") == 0 && e.too_many);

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
    // "hooks" (read by tools/luna, docs/hooks.md) is not the loader's: ignored.
    CHECK(manifest(R"j({"name": "h", "guid": "h", "version": "1.0.0", "api": 1, "games": ["NPUA80966"],
                        "hooks": ["Class_SizeOf", "Hero_Get"]})j", m, err));
    CHECK(err.empty());
    // The documented example, comments and trailing commas included.
    CHECK(manifest(R"j({
        "name": "Mod Name",
        "description": "Description of my mod",
        "guid": "me.mymod",
        "version": "1.4.2-beta.1",
        "api": 1,
        "priority": -5,
        "unsafe": true,  // uses unsafe features
        "eboot_sha1": "aaaaaaaaaabbbbbbbbbbccccccccccdddddddddd",
        "games": [
            "NPUA80966:[01.00,)",
            "NPEA00453:(,01.20]",
            "BCUS98124:(01.00,)",
            "BCES00748:(,01.20)",
            "BCES00726:01.20",
            "NPUA00001",
        ],
        "icon": "assets/icons/icon.png",
        "dependencies": [
            "me.lib:[1.0.0,2.0.0)",
            "other.mod",
            "third.mod:^2.1.0",
            "fourth.mod:~1.4.0",
        ],
    })j", m, err));
    CHECK_STR(err, "");
    CHECK_STR(m.guid, "me.mymod");
    CHECK_STR(m.name, "Mod Name");
    CHECK_STR(m.version_text, "1.4.2-beta.1");
    CHECK(m.version.minor == 4);
    CHECK(m.api == 1 && m.priority == -5 && m.unsafe);
    CHECK_STR(m.eboot_sha1, "aaaaaaaaaabbbbbbbbbbccccccccccdddddddddd");
    CHECK(m.game_count == 6);
    CHECK_STR(m.games[1].title_id, "NPEA00453");
    CHECK(m.dependency_count == 4);
    CHECK(m.dependencies[3].versions.contains(sv("1.4.7")) && !m.dependencies[3].versions.contains(sv("1.5.0")));
    CHECK(m.dependencies[2].versions.contains(sv("2.5.0")) && !m.dependencies[2].versions.contains(sv("3.0.0-rc.1")));
    CHECK_STR(m.dependencies[0].guid, "me.lib");
    CHECK_STR(m.dependencies[0].range_text, "[1.0.0,2.0.0)");
    CHECK(m.dependencies[0].versions.contains(sv("1.5.0")) && !m.dependencies[0].versions.contains(sv("2.0.0")));
    CHECK_STR(m.dependencies[1].guid, "other.mod");
    CHECK(m.dependencies[1].versions.contains(sv("0.0.1")));
    CHECK_STR(m.module, "me.mymod.sprx");   // default
    CHECK_STR(m.icon, "assets/icons/icon.png");

    CHECK(targets(m, "NPUA80966", av("01.20")));
    CHECK(targets(m, "NPEA00453", av("01.20")));
    CHECK(!targets(m, "NPEA00453", av("01.21")));
    CHECK(!targets(m, "BCUS98124", av("01.00")));
    CHECK(!targets(m, "BCES00748", av("01.20")));
    CHECK(targets(m, "BCES00726", av("01.20")) && !targets(m, "BCES00726", av("01.10")));
    CHECK(targets(m, "NPUA00001", av("09.99")));
    CHECK(!targets(m, "NPUA80967", av("01.20")));

    const char* base = R"("guid": "a", "name": "A", "version": "1.0.0", "api": 1)";
    auto with = [&](const char* extra) {
        return std::string("{") + base + ", \"games\": [\"NPUA80966\"]" + extra + "}";
    };
    CHECK(manifest(with("").c_str(), m, err) && !m.unsafe && m.priority == 0);
    CHECK(manifest(with(R"(, "module": "y.sprx")").c_str(), m, err));
    CHECK_STR(m.module, "y.sprx");
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0.0", "api": 1, "games": ["NPUA80966"], "unsafe": true})", m, err));
    CHECK(err.find("eboot_sha1") != std::string::npos);
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0.0", "api": 1, "games": ["NPUA80966"], "eboot_sha1": "ABC"})", m, err));
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0.0", "api": 1.5, "games": ["NPUA80966"]})", m, err));

    CHECK(!manifest(R"({"name": "A", "version": "1.0.0", "api": 1, "games": ["NPUA80966"]})", m, err));
    CHECK_STR(err, "'guid': missing");
    CHECK(!manifest(R"({"guid": "a", "version": "1.0.0", "api": 1, "games": ["NPUA80966"]})", m, err));
    CHECK_STR(err, "'name': missing");
    CHECK(!manifest(R"({"guid": "a/b", "name": "A", "version": "1.0.0", "api": 1, "games": ["NPUA80966"]})", m, err));
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0", "api": 1, "games": ["NPUA80966"]})", m, err));
    CHECK(err.find("'version': must be semver") == 0);
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0.0", "api": "1", "games": ["NPUA80966"]})", m, err));
    CHECK_STR(err, "'api': must be an integer");
    CHECK(!manifest(R"({"guid": "a", "name": "A", "version": "1.0.0", "api": 1, "games": []})", m, err));
    CHECK(!manifest(with(R"(, "unsafe": 1)").c_str(), m, err));
    CHECK_STR(err, "'unsafe': must be true or false");
    CHECK(!manifest(with(R"(, "description": 3)").c_str(), m, err));
    CHECK(manifest(with("").c_str(), m, err) && m.author[0] == '\0');   // optional
    CHECK(manifest(with(R"(, "author": "Veld, Clank")").c_str(), m, err));
    CHECK_STR(m.author, "Veld, Clank");
    CHECK(!manifest(with(R"(, "author": ["Veld"])").c_str(), m, err));
    CHECK_STR(err, "'author': must be a string");
    const std::string long_author = R"(, "author": ")" + std::string(200, 'a') + "\"";
    CHECK(!manifest(with(long_author.c_str()).c_str(), m, err));   // too long

    std::string g = std::string("{") + base + R"(, "games": ["acit"]})";
    CHECK(!manifest(g.c_str(), m, err));
    CHECK_STR(err, "'games': \"acit\": not a title ID (e.g. NPUA80966)");
    g = std::string("{") + base + R"(, "games": ["NPUA80966:[,01.20]"]})";
    CHECK(!manifest(g.c_str(), m, err));
    CHECK_STR(err, "'games': \"NPUA80966:[,01.20]\": an open end takes '(' or ')'");

    CHECK(!manifest(with(R"(, "dependencies": ["a:1.0.0"])").c_str(), m, err));
    CHECK_STR(err, "'dependencies': \"a:1.0.0\": a mod cannot depend on itself");
    CHECK(!manifest(with(R"(, "dependencies": ["b", "b:1.0.0"])").c_str(), m, err));
    CHECK(!manifest(with(R"j(, "dependencies": ["b:[1.0,)"])j").c_str(), m, err));
    CHECK(!manifest(with(R"(, "dependencies": {"b": "1.0.0"})").c_str(), m, err));
    CHECK_STR(err, "'dependencies': must be an array");
    CHECK(!manifest(with(R"(, "module": "a.elf")").c_str(), m, err));
    CHECK(!manifest(with(R"(, "icon": "../x.png")").c_str(), m, err));
    CHECK(!manifest(with(R"(, "icon": "/x.png")").c_str(), m, err));
    CHECK(!manifest(with(R"(, "icon": "a//x.png")").c_str(), m, err));
    CHECK(manifest(with(R"(, "icon": "icon")").c_str(), m, err));
    // Description: kept for the Mods screen.
    CHECK(manifest(with(R"(, "description": "Adds a MODS entry.")").c_str(), m, err));
    CHECK_STR(m.description, "Adds a MODS entry.");
    CHECK(!manifest(with((", \"description\": \"" + std::string(300, 'd') + "\"").c_str()).c_str(), m, err));

    // "ui" block (UI patches): a UI-only mod has no module.
    const char* ui_ok = R"(, "ui": {"version": 1, "inject": [{"screen": "MainMenu", "movie": "ui/luna_mods.swf"}],
        "lang": "ui/lang", "override": {"/scaleform/mainmenu.swf": "ui/mainmenu.swf"}})";
    CHECK(manifest(with(ui_ok).c_str(), m, err));
    CHECK(m.ui.present && m.ui.inject_count == 1 && m.ui.override_count == 1);
    CHECK_STR(m.ui.injects[0].screen, "MainMenu");
    CHECK_STR(m.ui.injects[0].movie, "ui/luna_mods.swf");
    CHECK_STR(m.ui.overrides[0].game_file, "/scaleform/mainmenu.swf");
    CHECK_STR(m.ui.overrides[0].path, "ui/mainmenu.swf");
    CHECK_STR(m.ui.lang, "ui/lang");
    CHECK_STR(m.module, "");   // UI-only
    CHECK(manifest(with(R"(, "module": "a.sprx", "ui": {"version": 1})").c_str(), m, err));
    CHECK_STR(m.module, "a.sprx");   // UI and code
    CHECK(manifest(with("").c_str(), m, err) && !m.ui.present);
    CHECK_STR(m.module, "a.sprx");   // no "ui": default module
    CHECK(!manifest(with(R"(, "ui": {})").c_str(), m, err));   // version required
    CHECK(err.find("version") != std::string::npos);
    CHECK(!manifest(with(R"(, "ui": {"version": 2})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "depth": 3})").c_str(), m, err));   // unknown key
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "inject": [{"screen": "MainMenu"}]})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "inject": [{"screen": "MainMenu", "movie": "ui/x.gfx"}]})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "inject": [{"screen": "Main Menu", "movie": "ui/x.swf"}]})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "inject": [{"screen": "MainMenu", "movie": "../x.swf"}]})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "inject": [{"screen": "MainMenu", "movie": "x.swf", "depth": 1}]})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "override": {"scaleform/mainmenu.swf": "ui/m.swf"}})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "override": {"/scaleform/../x.swf": "ui/m.swf"}})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "override": {"/scaleform/mainmenu.swf": 1}})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": {"version": 1, "lang": "/abs"})").c_str(), m, err));
    CHECK(!manifest(with(R"(, "ui": [1])").c_str(), m, err));
    std::string many = R"(, "ui": {"version": 1, "inject": [)";
    for (int i = 0; i < 5; ++i) many += std::string(i ? "," : "") + R"({"screen": "MainMenu", "movie": "x.swf"})";
    CHECK(!manifest(with((many + "]}").c_str()).c_str(), m, err));

    CHECK(!manifest(R"([1])", m, err));
    CHECK(!manifest(R"({"guid": "a",)", m, err));
    CHECK(err.find("line 1, column") == 0);

    CHECK(valid_title_id("BCES00726") && !valid_title_id("bces00726") && !valid_title_id("BCES0072"));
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

static std::string mf(const char* guid, int priority, const char* deps = "[]",
                      const char* games = "[\"NPUA80966:[01.00,)\"]", int api = 1, const char* version = "1.0.0") {
    char b[512];
    std::snprintf(b, sizeof b,
                  R"({"guid": "%s", "name": "%s", "version": "%s", "api": %d, "games": %s, "priority": %d, )"
                  R"("dependencies": %s})",
                  guid, guid, version, api, games, priority, deps);
    return b;
}

static std::string plan(std::size_t* order, std::size_t& n) {
    Target t{"NPUA80966", av("01.20"), 1, Str("aaaaaaaaaabbbbbbbbbbccccccccccdddddddddd")};
    n = plan_load_order(g_mods, g_count, t, order);
    std::string s;
    for (std::size_t i = 0; i < n; ++i) s += std::string(s.empty() ? "" : " ") + g_mods[order[i]].manifest.guid;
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
    add("a", mf("app", -10, R"j(["lib:[1.0.0,)"])j").c_str());
    add("l", mf("lib", 10).c_str());
    add("o", mf("other", 0).c_str());
    CHECK_STR(plan(order, n), "other lib app");

    // Missing, too old, wrong game, newer API, duplicate id, invalid manifest.
    g_count = 0;
    add("a", mf("needs-missing", 0, R"(["ghost"])").c_str());
    add("b", mf("needs-new", 0, R"j(["lib:[2.0.0,)"])j").c_str());
    add("c", mf("lib", 0).c_str());
    add("d", mf("tod-only", 0, "[]", R"(["NPUA80965"])").c_str());
    add("e", mf("future", 0, "[]", R"(["NPUA80966"])", 2).c_str());
    add("f", mf("lib", 0).c_str());
    add("g", "{ broken");
    add("h", mf("chained", 0, R"(["needs-missing"])").c_str());
    add("i", mf("old-only", 0, "[]", R"j(["NPUA80966:(,01.20)"])j").c_str());
    CHECK_STR(plan(order, n), "lib");
    CHECK_STR(by_folder("a")->reason, "dependency 'ghost' is not installed");
    CHECK_STR(by_folder("b")->reason, "dependency 'lib' is version 1.0.0, outside the required range [2.0.0,)");
    CHECK_STR(by_folder("d")->reason, "made for another game or version (manifest 'games')");
    CHECK_STR(by_folder("i")->reason, "made for another game or version (manifest 'games')");
    CHECK_STR(by_folder("e")->reason, "needs loader API 2; this loader has API 1");
    CHECK_STR(by_folder("f")->reason, "guid already used by the mod in folder 'c'");
    CHECK(by_folder("g")->skipped && std::string(by_folder("g")->reason).find("line 1") == 0);
    CHECK_STR(by_folder("h")->reason, "dependency 'needs-missing' is skipped");

    // Cycle.
    g_count = 0;
    add("a", mf("x", 0, R"(["y"])").c_str());
    add("b", mf("y", 0, R"(["x"])").c_str());
    add("c", mf("free", 0).c_str());
    CHECK_STR(plan(order, n), "free");
    CHECK_STR(by_folder("a")->reason, "dependency cycle");
    CHECK_STR(by_folder("b")->reason, "dependency cycle");

    // A load failure takes its dependents with it, not the others.
    g_count = 0;
    add("a", mf("base", 0).c_str());
    add("b", mf("plugin", 0, R"(["base:1.0.0"])").c_str());
    add("c", mf("plugin2", 0, R"(["plugin"])").c_str());
    add("d", mf("solo", 1).c_str());
    CHECK_STR(plan(order, n), "base plugin plugin2 solo");
    g_mods[order[0]].skipped = true;
    CHECK(skip_dependents(g_mods, g_count, order, 1, n, order[0]) == 2);
    CHECK_STR(by_folder("b")->reason, "dependency 'base' failed to load");
    CHECK_STR(by_folder("c")->reason, "dependency 'plugin' failed to load");
    CHECK(!by_folder("d")->skipped);

    // Unsafe mods load only on the EBOOT they were built against.
    g_count = 0;
    const char* unsafe_ok = R"({"guid": "u1", "name": "u", "version": "1.0.0", "api": 1, "games": ["NPUA80966"], )"
                            R"("unsafe": true, "eboot_sha1": "aaaaaaaaaabbbbbbbbbbccccccccccdddddddddd"})";
    const char* unsafe_other = R"({"guid": "u2", "name": "u", "version": "1.0.0", "api": 1, "games": ["NPUA80966"], )"
                               R"("unsafe": true, "eboot_sha1": "0000000000bbbbbbbbbbccccccccccdddddddddd"})";
    add("a", unsafe_ok);
    add("b", unsafe_other);
    CHECK_STR(plan(order, n), "u1");
    CHECK(std::strncmp(by_folder("b")->reason, "unsafe mod built against another EBOOT", 38) == 0);
}

// ---- detection -------------------------------------------------------------

static const CheckWord kA[] = {{0x10000, 0x11111111}, {0x10004, 0x22222222}};
static const CheckWord kB[] = {{0x10000, 0x11111111}, {0x10004, 0x33333333}};
static const GameVersion kTable[] = {
    {"g", "Game", "NPUA00001", "01.00", "", kA, 2, nullptr, 0, nullptr, 0},
    {"g", "Game", "NPUA00001", "01.01", "", kB, 2, nullptr, 0, nullptr, 0},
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
    test_versions();
    test_json();
    test_manifest();
    test_order();
    test_detect();
    std::printf("%d checks, %d failed\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
