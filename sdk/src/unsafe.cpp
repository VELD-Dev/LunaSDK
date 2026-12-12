// Luna::Unsafe (sdk/include/luna/unsafe.h): register dumps and call traces.
// Compiled into every mod's runtime; only unsafe mods can name it (the
// header refuses the others), and the loader refuses their raw hooks.
#ifndef LUNA_UNSAFE
#define LUNA_UNSAFE 1
#endif
#include <luna/unsafe.h>

#include "text.h"

namespace Luna::Unsafe {

namespace {

constexpr std::size_t kMaxTraces = 64;
detail::TraceSlot* g_traces[kMaxTraces];
std::uint32_t g_trace_count = 0;
char g_trace_text[12 * 1024];

void hex(Json::Writer& w, const char* key, std::uint64_t v) {
    char s[24];
    luna::Buf(s, sizeof s).fmt("%X", v);
    w.Key(key);
    w.String(s);
}

void sample(Json::Writer& w, const detail::TraceSample& t) {
    static const char* const kGpr[8] = {"r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10"};
    static const char* const kFpr[4] = {"f1", "f2", "f3", "f4"};
    w.BeginObject();
    for (int i = 0; i < 8; ++i) hex(w, kGpr[i], t.gpr[i]);
    for (int i = 0; i < 4; ++i) {
        w.Key(kFpr[i]);
        w.Float(t.fpr[i]);
    }
    hex(w, "ret", t.ret);
    w.Key("fret");
    w.Float(t.fret);
    w.EndObject();
}

void save(const detail::TraceSlot& s) {
    char name[48], path[64];
    luna::Buf n(name, sizeof name);
    if (s.name)
        n.add(s.name);
    else
        n.add("at_").add_hex(s.code, 8);
    luna::Buf(path, sizeof path).fmt("traces/%s.json", name);

    Json::Writer w(g_trace_text, sizeof g_trace_text);
    w.BeginObject();
    w.Comment("Luna::Unsafe trace: import with tools/ghidra/LunaTraceImport.java");
    w.Key("name");
    w.String(name);
    hex(w, "code", s.code);
    w.Key("title_id");
    w.String(GameInfo().title_id);
    w.Key("eboot_sha1");
    w.String(GameInfo().eboot_sha1);
    w.Key("calls");
    w.Int(s.calls);
    w.Key("first");
    w.BeginArray();
    for (std::uint32_t i = 0; i < s.first_count; ++i) sample(w, s.first[i]);
    w.EndArray();
    w.Key("last");   // oldest first
    w.BeginArray();
    std::uint32_t kept = s.calls > s.first_count ? s.calls - s.first_count : 0;
    if (kept > 8) kept = 8;
    for (std::uint32_t i = 0; i < kept; ++i) sample(w, s.last[(s.last_pos + 8 - kept + i) % 8]);
    w.EndArray();
    w.EndObject();
    std::int32_t r = w.Ok() ? Files::WriteText(path, g_trace_text) : LUNA_E_TOO_LARGE;
    if (r != LUNA_OK) Log("trace: cannot write %s: %s", path, Files::ErrorText(r));
}

}  // namespace

void Dump(const Context& c, const char* label) {
    Log("%s: r3=%X r4=%X r5=%X r6=%X r7=%X r8=%X r9=%X r10=%X", label ? label : "registers", c.gpr[0], c.gpr[1],
        c.gpr[2], c.gpr[3], c.gpr[4], c.gpr[5], c.gpr[6], c.gpr[7]);
    Log("  f1=%f f2=%f f3=%f f4=%f ret=%X fret=%f skip=%u", c.fpr[0], c.fpr[1], c.fpr[2], c.fpr[3], c.ret, c.fret,
        c.skip_original);
}

void SaveTraces() {
    for (std::uint32_t i = 0; i < g_trace_count; ++i) save(*g_traces[i]);
}

namespace detail {

void trace_postfix(LunaHookContext* ctx, void* user) {
    auto& s = *static_cast<TraceSlot*>(user);
    if (!s.listed) {
        s.listed = true;
        if (g_trace_count < kMaxTraces)
            g_traces[g_trace_count++] = &s;
        else
            Log("trace: more than %u traced functions; %s is not saved", unsigned(kMaxTraces), s.name ? s.name : "?");
    }
    TraceSample& t = s.first_count < 8 ? s.first[s.first_count++] : s.last[s.last_pos++ % 8];
    s.last_pos %= 8;
    for (int i = 0; i < 8; ++i) t.gpr[i] = ctx->gpr[i];
    for (int i = 0; i < 4; ++i) t.fpr[i] = ctx->fpr[i];
    t.ret = ctx->ret;
    t.fret = ctx->fret;
    std::uint32_t n = ++s.calls;
    // 1, 16, 256, 4096, 65536, then every 65536.
    if (n == 1 || n == 16 || n == 256 || n == 4096 || n % 65536 == 0) save(s);
}

}  // namespace detail

}  // namespace Luna::Unsafe
