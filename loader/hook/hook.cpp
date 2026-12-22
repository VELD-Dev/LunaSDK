#include "hook.h"

#include <cstddef>

struct LunaHook {
    std::uint16_t site;
    bool used;
    LunaMod* mod;
    LunaHookFn prefix;
    LunaHookFn postfix;
    void* user;
    std::int32_t priority;
    std::uint32_t seq;
    LunaHook* next;
};

namespace luna::hook {

static_assert(offsetof(LunaHookContext, gpr) == 0x00);
static_assert(offsetof(LunaHookContext, fpr) == 0x40);
static_assert(offsetof(LunaHookContext, ret) == 0xA8);
static_assert(offsetof(LunaHookContext, fret) == 0xB0);
static_assert(offsetof(LunaHookContext, skip_original) == 0xB8);
static_assert(offsetof(LunaHookContext, _ran_from) == 0xBC);
static_assert(offsetof(LunaHookContext, _site) == 0xC0);
static_assert(offsetof(LunaHookContext, _orig_code) == 0xC4);
static_assert(offsetof(LunaHookContext, _orig_toc) == 0xC8);
static_assert(offsetof(LunaHookContext, _pos) == 0xCC);
static_assert(sizeof(LunaHookContext) == 0xD0);


namespace {

enum class Kind : std::uint8_t { Code, Table };

struct Site {
    bool used;
    Kind kind;
    std::uint32_t key;        // code: the function's code address; table: the vtable entry's address
    std::uint32_t slot;       // code: slot number
    std::uint32_t orig;       // table: the descriptor the vtable entry held
    LunaHook* chain;
};

const GameVersion* g_game = nullptr;
const std::uint32_t* g_dir = nullptr;   // directory: magic, version, table, count, codes...
std::uint32_t g_table = 0;
std::uint32_t g_slots = 0;
Site g_sites[kMaxSites];
LunaHook g_hooks[kMaxHooks];
// Table hooks: the 8-byte descriptor {code, toc} written into the vtable.
// Its "toc" is the site number, which the entry passes on in r2.
alignas(8) std::uint32_t g_desc[kMaxSites][2];
std::uint16_t g_slot_site[kMaxSlots];   // code: slot -> site number + 1
std::uint32_t g_seq = 0;

std::size_t cstrlen(const char* s) {
    std::size_t n = 0;
    while (s[n]) ++n;
    return n;
}

Site* find_site(Kind kind, std::uint32_t key) {
    for (Site& s : g_sites)
        if (s.used && s.kind == kind && s.key == key) return &s;
    return nullptr;
}

Site* new_site(Kind kind, std::uint32_t key) {
    for (Site& s : g_sites)
        if (!s.used) {
            s = Site{true, kind, key, 0, 0, nullptr};
            return &s;
        }
    return nullptr;
}

std::uint16_t site_number(const Site* s) { return static_cast<std::uint16_t>(s - g_sites); }

// Starts calling the loader for this site: the slot or vtable entry is
// written last, once the site is ready.
void activate(Site& s) {
    if (s.kind == Kind::Code) {
        g_slot_site[s.slot] = static_cast<std::uint16_t>(site_number(&s) + 1);
        platform::write32(g_table + 4 * s.slot, platform::code_entry());
    } else {
        std::uint32_t* d = g_desc[site_number(&s)];
        d[0] = platform::table_entry();
        d[1] = site_number(&s);
        platform::write32(s.key, platform::address_of(d));
    }
}

// Back to the game's own code; the site is freed.
void deactivate(Site& s) {
    if (s.kind == Kind::Code) {
        platform::write32(g_table + 4 * s.slot, 0);
        g_slot_site[s.slot] = 0;
    } else if (platform::read32(s.key) == platform::address_of(g_desc[site_number(&s)])) {
        platform::write32(s.key, s.orig);
    }
    s.used = false;
}

std::int32_t add(Site* s, bool created, LunaMod* mod, LunaHookFn prefix, LunaHookFn postfix, void* user,
                 std::int32_t priority, LunaHook** out) {
    LunaHook* h = nullptr;
    for (LunaHook& c : g_hooks)
        if (!c.used) {
            h = &c;
            break;
        }
    if (!h) {
        if (created) s->used = false;
        return LUNA_E_FULL;
    }
    *h = LunaHook{site_number(s), true, mod, prefix, postfix, user, priority, g_seq++, nullptr};
    // Sorted by priority, then installation order: insert after every hook
    // of the same or lower priority.
    LunaHook** at = &s->chain;
    while (*at && (*at)->priority <= priority) at = &(*at)->next;
    h->next = *at;
    *at = h;
    if (created) activate(*s);
    if (out) *out = h;
    return LUNA_OK;
}

}  // namespace

int init(const GameVersion* game, const std::uint32_t* directory) {
    g_game = game;
    g_dir = nullptr;
    g_table = g_slots = 0;
    if (!directory || directory[0] != kDirectoryMagic || directory[1] != kDirectoryVersion) return -1;
    if (directory[3] > kMaxSlots || (directory[3] && !directory[2])) return -1;
    g_dir = directory;
    g_table = directory[2];
    g_slots = directory[3];
    return static_cast<int>(g_slots);
}

void reset() {
    for (Site& s : g_sites) s = Site{};
    for (LunaHook& h : g_hooks) h = LunaHook{};
    for (std::uint16_t& v : g_slot_site) v = 0;
    g_game = nullptr;
    g_dir = nullptr;
    g_table = g_slots = g_seq = 0;
}

std::int32_t hook_function(LunaMod* mod, const char* name, LunaHookFn prefix, LunaHookFn postfix,
                           void* user, std::int32_t priority, LunaHook** out) {
    if (!name || (!prefix && !postfix)) return LUNA_E_ARGS;
    const FunctionEntry* f = g_game ? find_function(*g_game, hash_name(name, cstrlen(name))) : nullptr;
    if (!f) return LUNA_E_NO_SYMBOL;
    return hook_code(mod, f->code, prefix, postfix, user, priority, out);
}

std::int32_t hook_code(LunaMod* mod, std::uint32_t code, LunaHookFn prefix, LunaHookFn postfix, void* user,
                       std::int32_t priority, LunaHook** out) {
    if (!code || (!prefix && !postfix)) return LUNA_E_ARGS;
    std::uint32_t slot = g_slots;
    for (std::uint32_t i = 0; i < g_slots; ++i)
        if (g_dir[4 + i] == code) {
            slot = i;
            break;
        }
    if (slot == g_slots) return LUNA_E_NO_STUB;
    Site* s = find_site(Kind::Code, code);
    bool created = !s;
    if (created) {
        s = new_site(Kind::Code, code);
        if (!s) return LUNA_E_FULL;
        s->slot = slot;
    }
    return add(s, created, mod, prefix, postfix, user, priority, out);
}

std::int32_t hook_vtable(LunaMod* mod, std::uint32_t class_id, std::uint32_t slot, LunaHookFn prefix,
                         LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out) {
    if (!prefix && !postfix) return LUNA_E_ARGS;
    const VtableEntry* v = g_game ? find_vtable(*g_game, class_id) : nullptr;
    if (!v || slot >= v->slots) return LUNA_E_NO_VTABLE;
    std::uint32_t entry = v->address + 4 * slot;
    Site* s = find_site(Kind::Table, entry);
    bool created = !s;
    if (created) {
        std::uint32_t orig = platform::read32(entry);
        if (!orig) return LUNA_E_NO_VTABLE;   // an empty slot: nothing to call
        s = new_site(Kind::Table, entry);
        if (!s) return LUNA_E_FULL;
        s->orig = orig;
    }
    return add(s, created, mod, prefix, postfix, user, priority, out);
}

std::int32_t hook_table(LunaMod* mod, const char* vtable_global, std::uint32_t slot, LunaHookFn prefix,
                        LunaHookFn postfix, void* user, std::int32_t priority, LunaHook** out) {
    if (!prefix && !postfix) return LUNA_E_ARGS;
    if (!vtable_global || slot >= kMaxTableSlots) return LUNA_E_NO_VTABLE;
    std::size_t n = cstrlen(vtable_global);
    const char* suffix = "_Vtable";
    if (n < 7) return LUNA_E_NO_VTABLE;
    for (std::size_t i = 0; i < 7; ++i)
        if (vtable_global[n - 7 + i] != suffix[i]) return LUNA_E_NO_VTABLE;
    std::uint32_t base = resolve_global(vtable_global);
    if (!base) return LUNA_E_NO_VTABLE;
    std::uint32_t entry = base + 4 * slot;
    Site* s = find_site(Kind::Table, entry);
    bool created = !s;
    if (created) {
        std::uint32_t orig = platform::read32(entry);
        if (!orig) return LUNA_E_NO_VTABLE;   // an empty slot: nothing to call
        s = new_site(Kind::Table, entry);
        if (!s) return LUNA_E_FULL;
        s->orig = orig;
    }
    return add(s, created, mod, prefix, postfix, user, priority, out);
}

std::int32_t unhook(LunaHook* hook) {
    if (!hook || hook < g_hooks || hook >= g_hooks + kMaxHooks || !hook->used) return LUNA_E_ARGS;
    Site& s = g_sites[hook->site];
    for (LunaHook** at = &s.chain; *at; at = &(*at)->next)
        if (*at == hook) {
            *at = hook->next;
            break;
        }
    // A dispatch running on another thread may still hold the hook: it is
    // only marked unused, its fields (and `next`) stay valid until reused.
    hook->used = false;
    if (!s.chain) deactivate(s);
    return LUNA_OK;
}

namespace {

// The chain of the call being dispatched (ctx->_site), as seen at its start.
LunaHook* chain_of(const LunaHookContext* ctx);

// Runs the prefixes from position `from`, then the original.
// ctx->_ran_from is the deepest position the rest of the chain was run from
// (0: none). Each position's prefix runs at most once per call and nested
// runs start deeper, so once the prefix at `pos` returns, _ran_from > pos
// means the rest after it has run: the walk stops.
void walk(LunaHookContext* ctx, std::uint32_t from) {
    std::uint32_t pos = 0;
    for (LunaHook* h = chain_of(ctx); h; h = h->next, ++pos) {
        if (pos < from || !h->prefix) continue;
        ctx->_pos = pos;
        h->prefix(ctx, h->user);
        if (ctx->_ran_from > pos) return;
    }
    if (!ctx->skip_original) platform::call(ctx);
}

}  // namespace

void call_original(LunaHookContext* ctx) {
    std::uint32_t from = ctx->_pos + 1;
    if (ctx->_ran_from >= from) return;   // already run from here
    std::uint32_t pos = ctx->_pos;
    ctx->_ran_from = from;
    walk(ctx, from);
    ctx->_pos = pos;
}

std::uint32_t resolve(const char* name) {
    if (!name || !g_game) return 0;
    const FunctionEntry* f = find_function(*g_game, hash_name(name, cstrlen(name)));
    return f ? f->opd : 0;
}

std::uint32_t resolve_global(const char* name) {
    if (!name || !g_game) return 0;
    const GlobalEntry* g = find_global(*g_game, hash_name(name, cstrlen(name)));
    return g ? g->address : 0;
}

void write_memory(std::uint32_t address, const void* data, std::uint32_t size) {
    const auto* src = static_cast<const std::uint8_t*>(data);
    while (size) {
        std::uint32_t word = address & ~3u, at = address & 3u;
        std::uint32_t n = 4 - at < size ? 4 - at : size;
        std::uint32_t v = n == 4 ? 0 : platform::read32(word);
        for (std::uint32_t k = 0; k < n; ++k) {
            std::uint32_t shift = 8 * (3 - (at + k));   // big-endian
            v = (v & ~(0xFFu << shift)) | (static_cast<std::uint32_t>(src[k]) << shift);
        }
        platform::write32(word, v);
        address += n;
        src += n;
        size -= n;
    }
}

LunaMod* owner(const LunaHook* hook) { return hook ? hook->mod : nullptr; }

}  // namespace luna::hook

using namespace luna::hook;

namespace luna::hook {
namespace {
LunaHook* chain_of(const LunaHookContext* ctx) {
    if (ctx->_site >= kMaxSites) return nullptr;
    return g_sites[ctx->_site].used ? g_sites[ctx->_site].chain : nullptr;
}
}  // namespace
}  // namespace luna::hook

extern "C" void luna_hook_dispatch(LunaHookContext* ctx, std::uint32_t kind) {
    Site* s = nullptr;
    if (kind == 0) {
        ctx->_orig_code += kR11ToOriginal;
        std::uint32_t slot = (ctx->_site - g_table) / 4;
        if (slot < g_slots && g_slot_site[slot]) s = &g_sites[g_slot_site[slot] - 1];
    } else if (ctx->_site < kMaxSites) {
        s = &g_sites[ctx->_site];
        ctx->_orig_code = platform::read32(s->orig);
        ctx->_orig_toc = platform::read32(s->orig + 4);
    }
    ctx->ret = 0;
    ctx->fret = 0;
    ctx->skip_original = 0;
    ctx->_ran_from = 0;
    ctx->_pos = 0;
    // From here on _site is the site number (the walk finds the chain by it).
    ctx->_site = s ? site_number(s) : kMaxSites;
    walk(ctx, 0);
    for (LunaHook* h = s ? s->chain : nullptr; h; h = h->next)
        if (h->postfix) h->postfix(ctx, h->user);
}
