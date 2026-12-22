// Host unit tests for loader/hook: chains, ordering, skipping, removal, and
// what is written to the game's memory. The platform is faked: memory is a
// map, the "original" is a C++ function.
#include <cstdio>
#include <cstring>
#include <algorithm>
#include <map>
#include <string>
#include <vector>

#include "detect.h"
#include "hook.h"

using namespace luna;

static int g_failures = 0;
static int g_checks = 0;

#define CHECK(cond)                                                                       \
    do {                                                                                  \
        ++g_checks;                                                                       \
        if (!(cond)) {                                                                    \
            ++g_failures;                                                                 \
            std::fprintf(stderr, "%s:%d: CHECK failed: %s\n", __FILE__, __LINE__, #cond); \
        }                                                                                 \
    } while (0)

// ---- fake platform -----------------------------------------------------------

static std::map<std::uint32_t, std::uint32_t> g_mem;
static std::vector<std::pair<std::uint32_t, std::uint32_t>> g_writes;
static std::vector<std::string> g_events;
static std::uint32_t g_original_calls = 0;
static LunaHookContext g_seen;   // the context the original was called with

constexpr std::uint32_t kCodeEntry = 0x01230000, kTableEntry = 0x01230100;

namespace luna::hook::platform {
std::uint32_t read32(std::uint32_t a) { return g_mem.count(a) ? g_mem[a] : 0; }
void write32(std::uint32_t a, std::uint32_t v) {
    g_mem[a] = v;
    g_writes.push_back({a, v});
}
void call(LunaHookContext* ctx) {
    ++g_original_calls;
    g_events.push_back("original");
    g_seen = *ctx;
    ctx->ret = ctx->gpr[0] * 2;   // the "game function": doubles its argument
    ctx->fret = 1.5;
}
std::uint32_t code_entry() { return kCodeEntry; }
std::uint32_t table_entry() { return kTableEntry; }
std::uint32_t address_of(const void* p) { return static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(p)); }
}  // namespace luna::hook::platform

// ---- a fake game --------------------------------------------------------------

constexpr std::uint32_t kTable = 0x0FFF0000;
constexpr std::uint32_t kFuncA = 0x00100000, kFuncB = 0x00200000, kFuncNoStub = 0x00300000;
constexpr std::uint32_t kVtable = 0x00C30818, kOrigDesc = 0x00CC5790;

static FunctionEntry g_functions[3];
static const VtableEntry kVtables[] = {{0x47, 58, kVtable}};
static GameVersion g_game;
static const std::uint32_t kDirectory[] = {hook::kDirectoryMagic, hook::kDirectoryVersion, kTable, 2, kFuncB, kFuncA};

static std::uint64_t h(const char* s) { return hash_name(s, std::strlen(s)); }

static void setup() {
    hook::reset();
    g_mem.clear();
    g_writes.clear();
    g_events.clear();
    g_original_calls = 0;
    FunctionEntry f[] = {{h("FuncA"), kFuncA, 0}, {h("FuncB"), kFuncB, 0}, {h("NoStub"), kFuncNoStub, 0}};
    std::sort(f, f + 3, [](const FunctionEntry& x, const FunctionEntry& y) { return x.hash < y.hash; });
    std::memcpy(g_functions, f, sizeof f);
    g_game = GameVersion{"test", "Test", "NPXX00000", "01.00", "", nullptr, 0, g_functions, 3, kVtables, 1};
    g_mem[kVtable + 4 * 6] = kOrigDesc;
    g_mem[kOrigDesc] = 0x001705C4;
    g_mem[kOrigDesc + 4] = 0x00D34770;
    CHECK(hook::init(&g_game, kDirectory) == 2);
}

// A call of a code-hooked function in slot `slot`, as the stub and
// luna_code_hook_entry would make it.
static LunaHookContext call_code(std::uint32_t slot, std::uint64_t arg) {
    LunaHookContext ctx{};
    ctx.gpr[0] = arg;
    ctx._site = kTable + 4 * slot;
    ctx._orig_code = 0x02000008;   // stub + 8
    ctx._orig_toc = 0x00D34770;
    luna_hook_dispatch(&ctx, 0);
    return ctx;
}

// ---- hooks ---------------------------------------------------------------------

struct Tag {
    const char* name;
    bool skip = false;
    bool call_original = false;
    std::uint64_t set_arg = 0;
    std::uint64_t add_ret = 0;
};

static void prefix(LunaHookContext* ctx, void* user) {
    Tag* t = static_cast<Tag*>(user);
    g_events.push_back(std::string("pre:") + t->name);
    if (t->set_arg) ctx->gpr[0] = t->set_arg;
    if (t->call_original) hook::call_original(ctx);
    if (t->skip) {
        ctx->skip_original = 1;
        ctx->ret = 7;
    }
}

static void postfix(LunaHookContext* ctx, void* user) {
    Tag* t = static_cast<Tag*>(user);
    g_events.push_back(std::string("post:") + t->name);
    ctx->ret += t->add_ret;
}

static std::string events() {
    std::string s;
    for (auto& e : g_events) s += (s.empty() ? "" : " ") + e;
    return s;
}

static LunaMod* const kMod1 = reinterpret_cast<LunaMod*>(0x10);
static LunaMod* const kMod2 = reinterpret_cast<LunaMod*>(0x20);

static void test_code_hook_activation() {
    setup();
    Tag a{"a"};
    LunaHook* hk = nullptr;
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &a, 0, &hk) == LUNA_OK);
    // FuncA is the directory's second entry: slot 1.
    CHECK(g_writes.size() == 1 && g_writes[0].first == kTable + 4 && g_writes[0].second == kCodeEntry);
    CHECK(hook::owner(hk) == kMod1);
    LunaHookContext ctx = call_code(1, 21);
    CHECK(events() == "pre:a original");
    CHECK(ctx.ret == 42 && ctx.fret == 1.5);
    CHECK(g_seen._orig_code == 0x02000008 + hook::kR11ToOriginal);   // the stub's original
    CHECK(g_seen._orig_toc == 0x00D34770);
    // Removing the last hook clears the slot.
    CHECK(hook::unhook(hk) == LUNA_OK);
    CHECK(g_mem[kTable + 4] == 0);
    CHECK(hook::unhook(hk) == LUNA_E_ARGS);   // twice
}

static void test_errors() {
    setup();
    Tag a{"a"};
    CHECK(hook::hook_function(kMod1, "NoStub", prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_STUB);
    CHECK(hook::hook_function(kMod1, "Missing", prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_SYMBOL);
    CHECK(hook::hook_function(kMod1, "FuncA", nullptr, nullptr, &a, 0, nullptr) == LUNA_E_ARGS);
    CHECK(hook::hook_vtable(kMod1, 0x47, 58, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_vtable(kMod1, 0x48, 0, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_vtable(kMod1, 0x47, 7, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);   // empty slot
    CHECK(g_writes.empty());
    // Without a directory (older patch), no code hook.
    hook::reset();
    CHECK(hook::init(&g_game, nullptr) == -1);
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_STUB);
    const std::uint32_t bad[] = {0x12345678, 1, kTable, 0};
    CHECK(hook::init(&g_game, bad) == -1);
}

static void test_skip_and_postfix() {
    setup();
    Tag skip{"skip", true}, post{"post"};
    post.add_ret = 100;
    CHECK(hook::hook_function(kMod1, "FuncB", prefix, nullptr, &skip, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncB", nullptr, postfix, &post, 0, nullptr) == LUNA_OK);
    CHECK(g_writes.size() == 1);   // the second hook reuses the site
    LunaHookContext ctx = call_code(0, 5);
    CHECK(events() == "pre:skip post:post");
    CHECK(g_original_calls == 0);
    CHECK(ctx.ret == 107);   // the prefix's 7, then the postfix's +100
}

static void test_order_by_priority_then_installation() {
    setup();
    Tag a{"a"}, b{"b"}, c{"c"}, d{"d"};
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, postfix, &a, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncA", prefix, postfix, &b, -5, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncA", prefix, postfix, &c, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, postfix, &d, 10, nullptr) == LUNA_OK);
    call_code(1, 1);
    CHECK(events() == "pre:b pre:a pre:c pre:d original post:b post:a post:c post:d");
}

static void test_prefix_changes_arguments_and_calls_original() {
    setup();
    Tag a{"a"}, b{"b"};
    a.set_arg = 50;
    b.call_original = true;
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &a, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &b, 1, nullptr) == LUNA_OK);
    LunaHookContext ctx = call_code(1, 1);
    CHECK(events() == "pre:a pre:b original");   // run once, by b
    CHECK(g_original_calls == 1);
    CHECK(g_seen.gpr[0] == 50);
    CHECK(ctx.ret == 100);
}

// LUNA_HOOK-style wrappers: a prefix that runs the rest of the chain with
// changed arguments, then changes the result, and skips the original after.
struct Wrap {
    const char* name;
    std::uint64_t mul;   // argument multiplier before the rest
    std::uint64_t add;   // added to the result after
};

static void wrap(LunaHookContext* ctx, void* user) {
    Wrap* w = static_cast<Wrap*>(user);
    g_events.push_back(std::string("in:") + w->name);
    ctx->gpr[0] *= w->mul;
    hook::call_original(ctx);
    hook::call_original(ctx);   // a second call does nothing
    ctx->ret += w->add;
    ctx->skip_original = 1;
    g_events.push_back(std::string("out:") + w->name);
}

static void test_wrappers_run_the_rest_of_the_chain() {
    setup();
    Wrap a{"a", 2, 1}, b{"b", 3, 10};
    Tag p{"p"}, q{"q"};
    q.add_ret = 100;
    // Order by priority: a (0), p (5, plain prefix), b (10), then the postfix q.
    CHECK(hook::hook_function(kMod1, "FuncA", wrap, nullptr, &a, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncA", wrap, nullptr, &b, 10, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncA", prefix, postfix, &p, 5, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod1, "FuncA", nullptr, postfix, &q, 20, nullptr) == LUNA_OK);
    LunaHookContext ctx = call_code(1, 1);
    CHECK(events() == "in:a pre:p in:b original out:b out:a post:p post:q");
    CHECK(g_original_calls == 1);
    CHECK(g_seen.gpr[0] == 6);                  // 1 * 2 (a) * 3 (b)
    CHECK(ctx.ret == 6 * 2 + 10 + 1 + 100);     // original, then b, a, q
}

static void test_skip_stops_original_not_later_prefixes() {
    setup();
    Tag s{"s", true}, p{"p"};
    Wrap w{"w", 1, 5};
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &s, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod1, "FuncA", wrap, nullptr, &w, 1, nullptr) == LUNA_OK);
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &p, 2, nullptr) == LUNA_OK);
    LunaHookContext ctx = call_code(1, 1);
    CHECK(events() == "pre:s in:w pre:p out:w");
    CHECK(g_original_calls == 0);
    CHECK(ctx.ret == 12);   // s's 7, then w's +5
}

static void test_unhook_middle_keeps_site() {
    setup();
    Tag a{"a"}, b{"b"};
    LunaHook *ha = nullptr, *hb = nullptr;
    CHECK(hook::hook_function(kMod1, "FuncA", prefix, nullptr, &a, 0, &ha) == LUNA_OK);
    CHECK(hook::hook_function(kMod2, "FuncA", prefix, nullptr, &b, 0, &hb) == LUNA_OK);
    CHECK(hook::unhook(ha) == LUNA_OK);
    CHECK(g_mem[kTable + 4] == kCodeEntry);
    call_code(1, 1);
    CHECK(events() == "pre:b original");
    CHECK(hook::unhook(hb) == LUNA_OK);
    CHECK(g_mem[kTable + 4] == 0);
    // An unhooked slot still calls the original if a call was in flight.
    g_events.clear();
    call_code(1, 3);
    CHECK(events() == "original");
}

static void test_table_hook() {
    setup();
    Tag a{"a"};
    a.add_ret = 1;
    LunaHook* hk = nullptr;
    CHECK(hook::hook_vtable(kMod1, 0x47, 6, nullptr, postfix, &a, 0, &hk) == LUNA_OK);
    std::uint32_t entry = kVtable + 4 * 6;
    CHECK(g_writes.size() == 1 && g_writes[0].first == entry);
    // The vtable now holds a descriptor {table entry, site number}.
    const std::uint32_t* desc = reinterpret_cast<const std::uint32_t*>(static_cast<std::uintptr_t>(g_mem[entry]));
    (void)desc;   // host pointers are 64-bit: check through the dispatch instead
    LunaHookContext ctx{};
    ctx.gpr[0] = 4;
    ctx._site = 0;   // first site: what the descriptor's "toc" gives in r2
    luna_hook_dispatch(&ctx, 1);
    CHECK(events() == "original post:a");
    CHECK(g_seen._orig_code == 0x001705C4 && g_seen._orig_toc == 0x00D34770);
    CHECK(ctx.ret == 9);
    CHECK(hook::unhook(hk) == LUNA_OK);
    CHECK(g_mem[entry] == kOrigDesc);
}

static void test_table_restore_only_if_ours() {
    setup();
    Tag a{"a"};
    LunaHook* hk = nullptr;
    CHECK(hook::hook_vtable(kMod1, 0x47, 6, prefix, nullptr, &a, 0, &hk) == LUNA_OK);
    std::uint32_t entry = kVtable + 4 * 6;
    g_mem[entry] = 0x00ABCDEF;   // someone else replaced it since
    CHECK(hook::unhook(hk) == LUNA_OK);
    CHECK(g_mem[entry] == 0x00ABCDEF);
}

static void test_capacity() {
    setup();
    static Tag t{"t"};
    int ok = 0;
    for (std::size_t i = 0; i < hook::kMaxHooks + 3; ++i)
        if (hook::hook_function(kMod1, "FuncA", prefix, nullptr, &t, 0, nullptr) == LUNA_OK) ++ok;
    CHECK(ok == static_cast<int>(hook::kMaxHooks));
    CHECK(hook::hook_function(kMod1, "FuncB", prefix, nullptr, &t, 0, nullptr) == LUNA_E_FULL);
    CHECK(g_mem[kTable] == 0);   // the failed site was not activated
}

static void test_hash_name() {
    // Same reference values as tests/host/test_gamestable.py.
    CHECK(hash_name("", 0) == 0xCBF29CE484222325ull);
    CHECK(hash_name("a", 1) == 0xAF63DC4C8601EC8Cull);
    CHECK(hash_name("foobar", 6) == 0x85944171F73967E8ull);
}

static void test_resolve() {
    setup();
    g_functions[0].opd = 0x00CC0000;
    CHECK(hook::resolve("Missing") == 0);
    CHECK(hook::resolve(nullptr) == 0);
    std::uint32_t found = 0;
    for (const char* n : {"FuncA", "FuncB", "NoStub"}) found |= hook::resolve(n);
    CHECK(found == 0x00CC0000);
}

static void test_globals_and_memory_writes() {
    setup();
    GlobalEntry g[] = {{h("Level_Current"), 0x00EF7D90}};
    g_game.globals = g;
    g_game.global_count = 1;
    CHECK(hook::resolve_global("Level_Current") == 0x00EF7D90);
    CHECK(hook::resolve_global("Nope") == 0);
    // Unaligned, across two words: bytes merged into the words around them.
    g_mem[0x1000] = 0x11223344;
    g_mem[0x1004] = 0x55667788;
    const std::uint8_t data[] = {0xAA, 0xBB, 0xCC};
    hook::write_memory(0x1002, data, 3);
    CHECK(g_mem[0x1000] == 0x1122AABB);
    CHECK(g_mem[0x1004] == 0xCC667788);
    const std::uint8_t word[] = {1, 2, 3, 4};
    hook::write_memory(0x1004, word, 4);
    CHECK(g_mem[0x1004] == 0x01020304);
}

static void test_hook_code_by_address() {
    setup();
    Tag p{"p"};
    CHECK(hook::hook_code(kMod1, kFuncA, prefix, nullptr, &p, 0, nullptr) == LUNA_OK);
    CHECK(hook::hook_code(kMod1, kFuncNoStub, prefix, nullptr, &p, 0, nullptr) == LUNA_E_NO_STUB);
    CHECK(hook::hook_code(kMod1, 0, prefix, nullptr, &p, 0, nullptr) == LUNA_E_ARGS);
    LunaHookContext ctx = call_code(1, 3);   // FuncA is slot 1 in kDirectory
    CHECK(events() == "pre:p original");
    CHECK(ctx.ret == 6);
}

// hook_table: a vtable declared as a global (engine objects outside the class table).
static void test_table_hook_on_a_declared_vtable() {
    setup();
    constexpr std::uint32_t kUiVtable = 0x00C53600, kCallbackDesc = 0x00D19570;
    GlobalEntry g[] = {{h("UIFSCommandHandler_Vtable"), kUiVtable}, {h("Level_Current"), 0x00EF7D90}};
    std::sort(g, g + 2, [](const GlobalEntry& x, const GlobalEntry& y) { return x.hash < y.hash; });
    g_game.globals = g;
    g_game.global_count = 2;
    g_mem[kUiVtable + 8] = kCallbackDesc;
    g_mem[kCallbackDesc] = 0x00690C14;
    g_mem[kCallbackDesc + 4] = 0x00D34770;
    Tag a{"a"};
    LunaHook* hk = nullptr;
    CHECK(hook::hook_table(kMod1, "UIFSCommandHandler_Vtable", 2, nullptr, postfix, &a, 0, &hk) == LUNA_OK);
    CHECK(g_writes.size() == 1 && g_writes[0].first == kUiVtable + 8);
    LunaHookContext ctx{};
    ctx._site = 0;
    luna_hook_dispatch(&ctx, 1);
    CHECK(events() == "original post:a");
    CHECK(g_seen._orig_code == 0x00690C14);
    CHECK(hook::unhook(hk) == LUNA_OK);
    CHECK(g_mem[kUiVtable + 8] == kCallbackDesc);
    // Refused: not a "_Vtable" global, unknown, empty slot, slot out of range, no function.
    CHECK(hook::hook_table(kMod1, "Level_Current", 0, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_table(kMod1, "Nope_Vtable", 0, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_table(kMod1, "UIFSCommandHandler_Vtable", 3, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_table(kMod1, "UIFSCommandHandler_Vtable", hook::kMaxTableSlots, prefix, nullptr, &a, 0, nullptr) ==
          LUNA_E_NO_VTABLE);
    CHECK(hook::hook_table(kMod1, nullptr, 2, prefix, nullptr, &a, 0, nullptr) == LUNA_E_NO_VTABLE);
    CHECK(hook::hook_table(kMod1, "UIFSCommandHandler_Vtable", 2, nullptr, nullptr, &a, 0, nullptr) == LUNA_E_ARGS);
}

int main() {
    test_resolve();
    test_globals_and_memory_writes();
    test_hook_code_by_address();
    test_hash_name();
    test_code_hook_activation();
    test_errors();
    test_skip_and_postfix();
    test_order_by_priority_then_installation();
    test_prefix_changes_arguments_and_calls_original();
    test_unhook_middle_keeps_site();
    test_wrappers_run_the_rest_of_the_chain();
    test_skip_stops_original_not_later_prefixes();
    test_table_hook();
    test_table_restore_only_if_ours();
    test_table_hook_on_a_declared_vtable();
    test_capacity();
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures ? 1 : 0;
}
