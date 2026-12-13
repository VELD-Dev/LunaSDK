// Luna::Unsafe: raw addresses, unknown declarations, raw memory (phase 6).
//
// Opt-in: only mods built with luna_add_mod(... UNSAFE) can include this
// header. Their mod.json says "unsafe": true with the EBOOT's SHA-1; the
// loader lists them at startup and loads them only on that exact EBOOT
// (docs/mod-manifest.md). Everything here is for reverse engineering and
// one-version mods: an address that is right for one EBOOT is wrong for any
// other.
//
//   #include <luna/unsafe.h>
//   #include <luna/games/acit/unsafe.h>    // the unknown sub_<address> descriptors
//   using namespace Luna::Unsafe::Games::ACIT::Functions;
//
//   std::uint64_t r = Luna::Unsafe::Call<sub_4FB5C>(L);          // r3, as a raw word
//   float f = Luna::Unsafe::CallAt<float(std::uint32_t)>(0x123450, 7u);
//   LUNA_UNSAFE_PREFIX(sub_4FB5C, ctx) { Luna::Unsafe::Dump(ctx, "sub_4FB5C"); }
//   LUNA_UNSAFE_POSTFIX_AT(0x669840, ctx) { ... ctx.ret ... }
//   LUNA_UNSAFE_TRACE(sub_4FB5C);   // arguments, results, call count -> traces/
#ifndef LUNA_UNSAFE_H
#define LUNA_UNSAFE_H

#if !defined(LUNA_UNSAFE)
#error "<luna/unsafe.h> is for unsafe mods only: build the mod with luna_add_mod(... UNSAFE)"
#endif

#include <luna/luna.h>

namespace Luna::Unsafe {

/// The registers of a hooked call: gpr[0..7] = r3..r10, fpr[0..12] =
/// f1..f13, ret / fret on return (postfixes), skip_original (prefixes).
using Context = LunaHookContext;

// ---- Memory ---------------------------------------------------------------

/// A game pointer to an address.
template <class T>
Ptr32<T> PtrAt(std::uint32_t address) {
    return ::Luna::detail::PtrAccess::make<T>(address);
}

/// Reads a T at an address (any alignment).
template <class T>
T Read(std::uint32_t address) {
    static_assert(std::is_trivially_copyable_v<T>, "Read copies bytes: T must be trivially copyable");
    T v;
    __builtin_memcpy(static_cast<void*>(&v), reinterpret_cast<const void*>(static_cast<std::uintptr_t>(address)),
                     sizeof v);
    return v;
}

/// Writes bytes at an address through the loader (code included: RPCS3 may
/// already have compiled it, so patched code is not guaranteed to run).
/// LUNA_OK or a negative LUNA_E_*.
inline std::int32_t Write(std::uint32_t address, const void* data, std::uint32_t size) {
    return Api().write_memory(Self(), address, data, size);
}
template <class T>
std::int32_t Write(std::uint32_t address, const T& value) {
    static_assert(std::is_trivially_copyable_v<T>, "Write copies bytes: T must be trivially copyable");
    return Write(address, &value, sizeof value);
}

/// The T at `offset` bytes into an object: for fields the declarations do
/// not have yet. `View<float>(hero, 0x1A0) = 2.0f;`
template <class T, class U>
T& View(Ptr32<U> object, std::uint32_t offset) {
    return *reinterpret_cast<T*>(static_cast<std::uintptr_t>(object.address() + offset));
}
template <class T>
T& View(std::uint32_t address) {
    return *reinterpret_cast<T*>(static_cast<std::uintptr_t>(address));
}

// ---- Code addresses ---------------------------------------------------------

namespace detail {
constexpr bool is_sub_name(const char* s) {
    return s[0] == 's' && s[1] == 'u' && s[2] == 'b' && s[3] == '_' && s[4] != '\0';
}
constexpr std::uint32_t hex_digit(char c) {
    return c >= '0' && c <= '9' ? std::uint32_t(c - '0')
           : c >= 'A' && c <= 'F' ? std::uint32_t(c - 'A' + 10)
           : c >= 'a' && c <= 'f' ? std::uint32_t(c - 'a' + 10)
                                  : 0xFFFFFFFFu;
}
constexpr std::uint32_t parse_sub(const char* s) {
    std::uint32_t v = 0;
    for (std::size_t i = 4; s[i]; ++i) {
        if (hex_digit(s[i]) > 15 || v > 0x0FFFFFFFu) return 0;
        v = v * 16 + hex_digit(s[i]);
    }
    return v;
}
}  // namespace detail

/// Code address of a descriptor whose name is generated (`sub_<address>`:
/// every unknown function; tests/host/test_symboldb.py checks the symbol
/// file agrees), else 0.
template <class Fn>
constexpr std::uint32_t CodeOf() {
    return detail::is_sub_name(Fn::kName) ? detail::parse_sub(Fn::kName) : 0;
}

// ---- Calls ------------------------------------------------------------------

namespace detail {
template <class Sig> struct CallAt;
template <class R, class... A>
struct CallAt<R(A...)> {
    static_assert(::Luna::detail::Layout<A...>::fits(), "too many register arguments for a game function call");
    static R call(std::uint32_t code, A... args) {
        using namespace ::Luna::detail;
        // The game's functions all run with the game's TOC (one r2 per EBOOT).
        GameDescriptor d{code, GameInfo().toc, 0};
        publish(d);
        auto* fn = reinterpret_cast<typename AbiResult<R>::type (*)(AbiT<A>...)>(&d);
        if constexpr (std::is_void_v<R>)
            fn(Abi<A>::to(args)...);
        else
            return AbiResult<R>::from(fn(Abi<A>::to(args)...));
    }
};
}  // namespace detail

/// Calls the function at a code address with the signature you give:
/// `CallAt<float(std::uint32_t)>(0x123450, 7u)`. Same argument rules as
/// Luna::Call (docs/sdk.md). Hooks on that function run.
template <class Sig, class... A>
decltype(auto) CallAt(std::uint32_t code, A&&... args) {
    return detail::CallAt<Sig>::call(code, std::forward<A>(args)...);
}

/// Calls an unknown descriptor (`sub_<address>`). The argument types are
/// those you pass; the result is R (default: r3 as a raw 64-bit word).
template <class Fn, class R = std::uint64_t, class... A>
R Call(A... args) {
    static_assert(CodeOf<Fn>() != 0, "Luna::Unsafe::Call takes a sub_<address> descriptor; use Luna::Call for the others");
    return detail::CallAt<R(A...)>::call(CodeOf<Fn>(), args...);
}

// ---- Debugging --------------------------------------------------------------

/// Logs the registers of a hooked call (r3-r10, f1-f4, and ret / fret).
void Dump(const Context& ctx, const char* label = nullptr);

/// Writes every trace (LUNA_UNSAFE_TRACE) to traces/<name>.json in the
/// mod's folder now. Traces are also written at their 1st, 16th, 256th,
/// 4096th... call.
void SaveTraces();

namespace detail {
template <std::uint32_t A>
constexpr ::Luna::detail::Name<11> address_name() {
    static_assert(A != 0 && A % 4 == 0, "a code address (non-zero, 4-aligned)");
    ::Luna::detail::Name<11> n{};
    n.text[0] = '0';
    n.text[1] = 'x';
    for (int i = 0; i < 8; ++i) n.text[2 + i] = "0123456789ABCDEF"[(A >> (28 - 4 * i)) & 15];
    return n;
}

struct TraceSample {
    std::uint64_t gpr[8];
    double fpr[4];
    std::uint64_t ret;
    double fret;
};
struct TraceSlot {
    const char* name;   // descriptor name, or null (traced by address)
    std::uint32_t code;
    std::uint32_t calls;
    std::uint32_t first_count;   // samples in first
    std::uint32_t last_pos;      // next index in last (a ring)
    bool listed;
    TraceSample first[8];        // the first 8 calls
    TraceSample last[8];         // the 8 most recent after those
};
void trace_postfix(LunaHookContext* ctx, void* slot);   // sdk/src/unsafe.cpp
}  // namespace detail

}  // namespace Luna::Unsafe

// One more expansion step, so that Id (LUNA_DETAIL_CAT(...)) is expanded before ##.
#define LUNA_UNSAFE_DETAIL_RAW(...) LUNA_UNSAFE_DETAIL_RAW_(__VA_ARGS__)
#define LUNA_UNSAFE_DETAIL_RAW_(Id, Code, Name, Target, Prio, IsPrefix, Ctx)                          \
    namespace {                                                                                      \
    struct Id {                                                                                      \
        static void body(::Luna::Unsafe::Context& Ctx);                                              \
        static void glue(LunaHookContext* c, void*) { body(*c); }                                    \
    };                                                                                               \
    [[gnu::used, gnu::section(".luna.hookreg")]] const ::Luna::detail::HookRecord Id##_record{       \
        Name, (IsPrefix) ? &Id::glue : nullptr, (IsPrefix) ? nullptr : &Id::glue, Prio, Code, nullptr}; \
    [[gnu::used, gnu::section(LUNA_DETAIL_HOOKS_SECTION)]] constexpr auto Id##_target = Target;      \
    }                                                                                                \
    void Id::body(::Luna::Unsafe::Context& Ctx)

#define LUNA_UNSAFE_DETAIL_FN(Fn, Prio, IsPrefix, Ctx)                                               \
    LUNA_UNSAFE_DETAIL_RAW(LUNA_DETAIL_CAT(luna_uhook_, __COUNTER__), ::Luna::Unsafe::CodeOf<Fn>(),  \
                           Fn::kName, ::Luna::detail::hook_name<Fn>(), Prio, IsPrefix, Ctx)
#define LUNA_UNSAFE_DETAIL_AT(Address, Prio, IsPrefix, Ctx)                                          \
    LUNA_UNSAFE_DETAIL_RAW(LUNA_DETAIL_CAT(luna_uhook_, __COUNTER__), std::uint32_t(Address), nullptr, \
                           ::Luna::Unsafe::detail::address_name<std::uint32_t(Address)>(), Prio, IsPrefix, Ctx)

/// Raw hooks: the body gets the call's registers (Luna::Unsafe::Context&).
/// The target is any descriptor (unknown ones included; hooked by its code
/// address if its name is sub_<address>, else by name) or, with _AT, a code
/// address. A prefix may set ctx.skip_original (and ctx.ret / ctx.fret);
/// a postfix sees and may change ctx.ret / ctx.fret.
///   LUNA_UNSAFE_PREFIX(sub_4FB5C, ctx) { ctx.gpr[0] = 0; }
#define LUNA_UNSAFE_PREFIX(Fn, Ctx) LUNA_UNSAFE_DETAIL_FN(Fn, 0, true, Ctx)
#define LUNA_UNSAFE_POSTFIX(Fn, Ctx) LUNA_UNSAFE_DETAIL_FN(Fn, 0, false, Ctx)
#define LUNA_UNSAFE_PREFIX_PRIO(Fn, Prio, Ctx) LUNA_UNSAFE_DETAIL_FN(Fn, Prio, true, Ctx)
#define LUNA_UNSAFE_POSTFIX_PRIO(Fn, Prio, Ctx) LUNA_UNSAFE_DETAIL_FN(Fn, Prio, false, Ctx)
#define LUNA_UNSAFE_PREFIX_AT(Address, Ctx) LUNA_UNSAFE_DETAIL_AT(Address, 0, true, Ctx)
#define LUNA_UNSAFE_POSTFIX_AT(Address, Ctx) LUNA_UNSAFE_DETAIL_AT(Address, 0, false, Ctx)

#define LUNA_UNSAFE_DETAIL_TRACE(...) LUNA_UNSAFE_DETAIL_TRACE_(__VA_ARGS__)
#define LUNA_UNSAFE_DETAIL_TRACE_(Id, Code, Name, Target)                                            \
    namespace {                                                                                      \
    ::Luna::Unsafe::detail::TraceSlot Id##_slot{Name, Code, 0, 0, 0, false, {}, {}};                 \
    [[gnu::used, gnu::section(".luna.hookreg")]] const ::Luna::detail::HookRecord Id##_record{       \
        Name, nullptr, &::Luna::Unsafe::detail::trace_postfix, 0x7FFFFFFF, Code, &Id##_slot};        \
    [[gnu::used, gnu::section(LUNA_DETAIL_HOOKS_SECTION)]] constexpr auto Id##_target = Target;      \
    }                                                                                                \
    static_assert(true, "")

/// Records the calls of a function: count, and the registers and results of
/// the first 8 and the 8 most recent calls (a postfix that runs last, so
/// arguments are as the prefixes left them). Written to
/// traces/<name>.json (traces/at_<address>.json for _AT); import them in
/// Ghidra with tools/ghidra/LunaTraceImport.java. Counts are approximate if
/// several threads call the function at once.
#define LUNA_UNSAFE_TRACE(Fn)                                                                        \
    LUNA_UNSAFE_DETAIL_TRACE(LUNA_DETAIL_CAT(luna_trace_, __COUNTER__), ::Luna::Unsafe::CodeOf<Fn>(), \
                             Fn::kName, ::Luna::detail::hook_name<Fn>())
#define LUNA_UNSAFE_TRACE_AT(Address)                                                                \
    LUNA_UNSAFE_DETAIL_TRACE(LUNA_DETAIL_CAT(luna_trace_, __COUNTER__), std::uint32_t(Address), nullptr, \
                             ::Luna::Unsafe::detail::address_name<std::uint32_t(Address)>())

#endif  // LUNA_UNSAFE_H
