// LunaSDK: the C++ API for mods (docs/sdk.md).
//
//   #include <luna/luna.h>
//   #include <luna/games/acit/functions.h>
//   using namespace Luna::Games::ACIT::Functions;
//
//   void Luna::OnLoad() { Luna::Log("hello from %s", "my mod"); }
//
//   LUNA_HOOK(Class_SizeOf, std::uint32_t, (std::uint32_t c)) {
//       return original(c) + 0x10;
//   }
//
// Game functions are named by their generated descriptor (functions.h), never
// by address: the loader resolves the descriptor's kName in the running
// game's symbol table.
//
// Hand-written on purpose: SDK API, not game declarations (rule 9).

#ifndef LUNA_LUNA_H
#define LUNA_LUNA_H

#include <cstddef>
#include <cstdint>
#include <type_traits>
#include <utility>

#include <luna/decl.h>
#include <luna/loader_api.h>
#include <luna/types.h>

namespace Luna {

/// The loader's C API and this mod's handle (valid from OnLoad on).
const LunaApi& Api();
LunaMod* Self();

/// Writes "[Luna] [<guid>] <text>" to the TTY and luna.log. Conversions:
/// %s (const char*), %d (int), %u (unsigned), %x (unsigned, as 0x...),
/// %X (std::uint64_t, as 0x...), %%. At most 255 characters.
void Log(const char* format, ...) __attribute__((format(printf, 1, 2)));

/// Defined by the mod if it needs it: runs once when the mod is loaded,
/// after its hooks are installed, before the game starts.
void OnLoad();

/// The running game (title, version, EBOOT hash).
const LunaGameInfo& GameInfo();

namespace detail {

struct PtrAccess {
    template <class T>
    static Ptr32<T> make(std::uint32_t address) {
        Ptr32<T> p;
        p.address_ = address;
        return p;
    }
};

std::uint32_t resolve_global(const char* name);   // runtime.cpp; logs failures

template <class G> inline std::uint32_t g_global = 0;

// ---- ABI ------------------------------------------------------------------
//
// Game functions take and return their arguments in registers: integers,
// enums and 4-byte Luna wrappers (Ptr32, Handle, Id, RefList) in GPRs,
// floats in FPRs. A 4-byte struct would be returned through memory by the
// mod's compiler, so the wrappers cross the boundary as std::uint32_t.
//
// Generated value types (the Lua usertypes moby_handle, event_handle...):
// a 4- or 8-byte one is passed in one GPR holding its bytes (big-endian, so
// the bytes in memory order), and any one is returned through memory (the
// caller passes a buffer in r3, the arguments move up one register). That
// is what the game's tolua++ glues do (Lua_glue_on_enter_1, Lua_glue_get_hero;
// Lua_glue_get_num_in_pod loads its 8-byte pod_handle with one ld r3) and
// what ppu-g++ does for a plain struct. One larger than 8 bytes (a
// multiple of 4) crosses as itself: both compilers pass it left-justified
// in consecutive doublewords (the 12-byte lua_vector in r3:r4, bytes 8-11
// in r4's high word: Lua_glue_camera_shake_1 0x2898D8, and ppu-g++,
// 2026-12-13). Other sizes: refused. Hooks take neither (they map one
// argument to one register).

template <class T> struct IsWord : std::false_type {};
template <class T> struct IsWord<Ptr32<T>> : std::true_type {};
template <class T> struct IsWord<Handle<T>> : std::true_type {};
template <class T> struct IsWord<RefList<T>> : std::true_type {};
template <class T> struct IsWord<Id<T>> : std::true_type {};

// A generated 4- or 8-byte value type (not a Luna wrapper): one GPR.
template <class T>
inline constexpr bool kStructReg = std::is_class_v<T> && !IsWord<T>::value &&
                                   (sizeof(T) == 4 || sizeof(T) == 8) && std::is_trivially_copyable_v<T> &&
                                   std::is_standard_layout_v<T>;
// A generated value type larger than 8 bytes: passed as itself (see above).
template <class T>
inline constexpr bool kStructWide = std::is_class_v<T> && !IsWord<T>::value && sizeof(T) > 8 &&
                                    sizeof(T) % 4 == 0 && std::is_trivially_copyable_v<T> &&
                                    std::is_standard_layout_v<T>;
// A result the game returns through memory (a buffer the caller passes in r3).
template <class T>
inline constexpr bool kMemoryResult = std::is_class_v<T> && !IsWord<T>::value;

template <class T, class = void>
struct Abi {
    static_assert(std::is_arithmetic_v<T> || std::is_enum_v<T> || std::is_pointer_v<T>,
                  "this type cannot cross a game function boundary as an argument (supported: integers, "
                  "enums, floats, pointers, Luna::Ptr32/Handle/Id/RefList, generated value types of 4, 8 "
                  "or a multiple of 4 above 8 bytes)");
    using type = T;
    static type to(T v) { return v; }
    static T from(type v) { return v; }
};

template <class T>
struct Abi<T, std::enable_if_t<kStructWide<T>>> {
    using type = T;
    static type to(T v) { return v; }
    static T from(type v) { return v; }
};

template <class T>
struct Abi<T, std::enable_if_t<IsWord<T>::value || kStructReg<T>>> {
    using type = std::conditional_t<sizeof(T) == 8, std::uint64_t, std::uint32_t>;
    static type to(T v) {
        type r;
        __builtin_memcpy(&r, &v, sizeof(r));
        return r;
    }
    static T from(type v) {
        static_assert(sizeof(T) == sizeof(type) && std::is_trivially_copyable_v<T>, "a 4- or 8-byte value");
        T r;
        __builtin_memcpy(static_cast<void*>(&r), &v, sizeof(r));   // void*: the wrapper is a plain word
        return r;
    }
};

template <class T> using AbiT = typename Abi<std::remove_cv_t<std::remove_reference_t<T>>>::type;

// The result as the call declares it: memory results as themselves (the
// mod's compiler passes the buffer), the others lowered like arguments.
template <class R, class = void>
struct AbiResult {
    using type = AbiT<R>;
    static R from(type v) { return Abi<R>::from(v); }
};
template <>
struct AbiResult<void> {
    using type = void;
};
template <class R>
struct AbiResult<R, std::enable_if_t<kMemoryResult<R>>> {
    static_assert(std::is_trivially_copyable_v<R>, "a value type");
    using type = R;
    static R from(R v) { return v; }
};
template <class T> using Plain = std::remove_cv_t<std::remove_reference_t<T>>;

// Register of each argument (64-bit ELFv1, checked with ppu-g++): argument i
// uses GPR r3+i if it is an integer, else the next free FPR (f1, f2, ...).
// Past r10 (or f13) an argument is in the caller's frame at 48 + 8*i(r1)
// (a float in the doubleword's low word). Calls pass those like the game
// (the mod's compiler follows the same ABI: checked against the game's Lua
// glues, 2026-12-13); hooks read registers only, hence fits().
template <class... A>
struct Layout {
    static constexpr std::size_t count = sizeof...(A);
    static constexpr bool fp[count + 1] = {std::is_floating_point_v<AbiT<A>>..., false};
    static constexpr int fpr(std::size_t i) {
        int n = 0;
        for (std::size_t j = 0; j < i; ++j) n += fp[j] ? 1 : 0;
        return n;
    }
    static constexpr bool fits() {
        for (std::size_t i = 0; i < count; ++i)
            if (fp[i] ? fpr(i) >= 13 : i >= 8) return false;
        return true;
    }
};

template <class T>
T read_reg(const LunaHookContext* ctx, bool fp, std::size_t gpr, int fpr) {
    using A = AbiT<T>;
    A v;
    if constexpr (std::is_floating_point_v<A>) {
        (void)gpr;
        (void)fp;
        v = static_cast<A>(ctx->fpr[fpr]);
    } else if constexpr (std::is_pointer_v<A>) {
        v = reinterpret_cast<A>(static_cast<std::uintptr_t>(ctx->gpr[gpr]));
    } else if constexpr (std::is_same_v<A, bool>) {
        v = (ctx->gpr[gpr] & 0xFF) != 0;
    } else if constexpr (std::is_enum_v<A>) {
        v = static_cast<A>(static_cast<std::underlying_type_t<A>>(ctx->gpr[gpr]));
    } else {
        v = static_cast<A>(ctx->gpr[gpr]);
    }
    return Abi<T>::from(v);
}

template <class T>
void write_reg(LunaHookContext* ctx, std::size_t gpr, int fpr, const T& value) {
    auto v = Abi<T>::to(value);
    using A = decltype(v);
    if constexpr (std::is_floating_point_v<A>) {
        ctx->fpr[fpr] = static_cast<double>(v);
    } else if constexpr (std::is_pointer_v<A>) {
        ctx->gpr[gpr] = static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(v));
    } else if constexpr (std::is_enum_v<A>) {
        ctx->gpr[gpr] = static_cast<std::uint64_t>(static_cast<std::underlying_type_t<A>>(v));
    } else if constexpr (std::is_signed_v<A>) {
        ctx->gpr[gpr] = static_cast<std::uint64_t>(static_cast<std::int64_t>(v));
    } else {
        ctx->gpr[gpr] = static_cast<std::uint64_t>(v);
    }
}

template <class R>
R read_result(const LunaHookContext* ctx) {
    using A = AbiT<R>;
    if constexpr (std::is_floating_point_v<A>) {
        return Abi<R>::from(static_cast<A>(ctx->fret));
    } else {
        LunaHookContext tmp;
        tmp.gpr[0] = ctx->ret;
        return read_reg<R>(&tmp, false, 0, 0);
    }
}

template <class R>
void write_result(LunaHookContext* ctx, const R& value) {
    using A = AbiT<R>;
    if constexpr (std::is_floating_point_v<A>) {
        ctx->fret = static_cast<double>(Abi<R>::to(value));
    } else {
        LunaHookContext tmp;
        write_reg<R>(&tmp, 0, 0, value);
        ctx->ret = tmp.gpr[0];
    }
}

template <class Sig> struct SigTraits;
template <class R, class... A>
struct SigTraits<R(A...)> {
    using Ret = R;
    using Args = Layout<A...>;
};

// ---- Calls ----------------------------------------------------------------

// A 64-bit ELFv1 descriptor built from the game's 8-byte one: the mod's
// compiler calls through it with r2 = the game's TOC.
struct GameDescriptor {
    std::uint64_t code;
    std::uint64_t toc;
    std::uint64_t env;
};

bool resolve(const char* name, GameDescriptor& out);   // runtime.cpp; logs failures

// A descriptor built on the stack must be stored before the call reads it:
// the compiler does not see that an indirect call through &d reads d (it
// dropped the stores and called through uninitialized stack, ppu-g++
// 2026-12-13). This barrier makes d escape.
inline void publish(const GameDescriptor& d) { asm volatile("" : : "r"(&d) : "memory"); }

template <class Fn> inline GameDescriptor g_descriptor{};

template <class Fn, class Sig = typename Fn::Signature> struct Function;
template <class Fn, class R, class... A>
struct Function<Fn, R(A...)> {
    using Lowered = typename AbiResult<R>::type(AbiT<A>...);

    static R call(A... args) {
        GameDescriptor& d = g_descriptor<Fn>;
        if (!d.code && !resolve(Fn::kName, d)) {
            if constexpr (std::is_void_v<R>)
                return;
            else
                return R{};
        }
        auto* fn = reinterpret_cast<Lowered*>(&d);
        if constexpr (std::is_void_v<R>)
            fn(Abi<A>::to(args)...);
        else
            return AbiResult<R>::from(fn(Abi<A>::to(args)...));
    }
};

// A word of game memory (big-endian, the machine's order on the PPU).
inline std::uint32_t read_word(std::uint32_t address) {
    return *reinterpret_cast<const volatile std::uint32_t*>(static_cast<std::uintptr_t>(address));
}

// A call through a game vtable: entry `slot` of the vtable at `vtable` is the
// address of the function's 8-byte .opd descriptor {code, toc}, as the game
// itself reads it (MobyList_Update, 0x2A1EF8 in ACIT 01.20). Members of the
// generated classes use it (classes.h, members.h): a virtual call reads the
// object's own vtable (+0), a call of one class's implementation reads that
// class's vtable from the class table. A null vtable or entry calls nothing
// and returns a zero value.
template <class Sig> struct SlotCall;
template <class R, class... A>
struct SlotCall<R(A...)> {
    using Lowered = typename AbiResult<R>::type(AbiT<A>...);

    static R at(std::uint32_t vtable, std::uint32_t slot, A... args) {
        const std::uint32_t opd = vtable ? read_word(vtable + 4 * slot) : 0;
        if (!opd) {
            if constexpr (std::is_void_v<R>)
                return;
            else
                return R{};
        }
        GameDescriptor d{read_word(opd), read_word(opd + 4), 0};
        publish(d);
        auto* fn = reinterpret_cast<Lowered*>(&d);
        if constexpr (std::is_void_v<R>)
            fn(Abi<A>::to(args)...);
        else
            return AbiResult<R>::from(fn(Abi<A>::to(args)...));
    }
};

// ---- Hooks ----------------------------------------------------------------

struct HookRecord {
    const char* name;
    LunaHookFn prefix;
    LunaHookFn postfix;
    std::int32_t priority;
    std::uint32_t code;   // Luna::Unsafe: hooked by code address (hook_address); 0: by name
    void* user;
    std::int32_t slot = -1;   // >= 0: a table hook on this slot of the vtable global `name` (hook_table)
};

// The hook's target name in .luna.hooks (non-allocated: read by the build,
// tools/luna/luna.py hooks-from-elf, never loaded).
constexpr std::size_t length(const char* s) {
    std::size_t n = 0;
    while (s[n]) ++n;
    return n;
}
template <std::size_t N>
struct Name {
    char text[N];
};
template <class Fn>
constexpr Name<length(Fn::kName) + 1> hook_name() {
    Name<length(Fn::kName) + 1> n{};
    for (std::size_t i = 0; i <= length(Fn::kName); ++i) n.text[i] = Fn::kName[i];
    return n;
}
#define LUNA_DETAIL_HOOKS_SECTION ".luna.hooks,\"\",@progbits\n#"

template <class M> struct Method;
template <class C, class R, class... P>
struct Method<R (C::*)(P...)> {
    using Ret = R;
    using Layout = detail::Layout<P...>;
    template <class... A>
    static constexpr bool matches = (std::is_same_v<Plain<P>, A> && ...) && sizeof...(P) == sizeof...(A);

    // Calls (self.*m)(args from ctx...) with each argument in a local, then
    // writes the locals back to ctx (a prefix may take them by reference).
    template <class Self, std::size_t... I>
    static R invoke_locals(R (C::*m)(P...), Self& self, LunaHookContext* ctx, std::index_sequence<I...>) {
        using L = detail::Layout<P...>;
        Box<Plain<P>...> locals{read_reg<Plain<P>>(ctx, L::fp[I], I, L::fpr(I))...};
        if constexpr (std::is_void_v<R>) {
            (self.*m)(locals.template get<I>()...);
            (write_back<P, I>(ctx, locals.template get<I>()), ...);
        } else {
            R r = (self.*m)(locals.template get<I>()...);
            (write_back<P, I>(ctx, locals.template get<I>()), ...);
            return r;
        }
    }

    // Only a parameter taken by non-const reference is passed on changed;
    // the others keep what is in ctx (in a LUNA_HOOK body, what original()
    // passed on).
    template <class Param, std::size_t I>
    static void write_back(LunaHookContext* ctx, const Plain<Param>& v) {
        if constexpr (std::is_lvalue_reference_v<Param> && !std::is_const_v<std::remove_reference_t<Param>>)
            write_reg<Plain<Param>>(ctx, I, detail::Layout<P...>::fpr(I), v);
    }

    // A minimal tuple (no <tuple> in a freestanding mod).
    template <class... T> struct Box;
};

template <class C, class R, class... P>
template <class... T>
struct Method<R (C::*)(P...)>::Box {
    template <std::size_t I, class... U> struct At;
    template <class U, class... Rest> struct At<0, U, Rest...> { using type = U; };
    template <std::size_t I, class U, class... Rest> struct At<I, U, Rest...> : At<I - 1, Rest...> {};

    template <std::size_t I, class U> struct Leaf { U value; };
    template <class Seq> struct Impl;
    template <std::size_t... I> struct Impl<std::index_sequence<I...>> : Leaf<I, T>... {
        Impl(T... v) : Leaf<I, T>{v}... {}
    };
    Impl<std::index_sequence_for<T...>> impl;

    Box(T... v) : impl(v...) {}
    template <std::size_t I> typename At<I, T...>::type& get() {
        return static_cast<Leaf<I, typename At<I, T...>::type>&>(impl).value;
    }
};

/// Prefix results: `return Luna::Continue;`, or `return Luna::Skip(value);`
/// (`Luna::Skip()` for a void function) to set the result and not run the
/// game function.
struct ContinueTag {};
template <class T> struct SkipWith { T value; };
struct SkipVoid {};

template <class R>
struct PrefixResult {
    PrefixResult(ContinueTag) {}
    template <class T, class = std::enable_if_t<std::is_convertible_v<T, R>>>
    PrefixResult(SkipWith<T> s) : skip(true), value(static_cast<R>(s.value)) {}
    bool skip = false;
    R value{};
};
template <>
struct PrefixResult<void> {
    PrefixResult(ContinueTag) {}
    PrefixResult(SkipVoid) : skip(true) {}
    bool skip = false;
};

template <class Fn, class Self, class Sig = typename Fn::Signature> struct Hook;
template <class Fn, class Self, class R, class... A>
struct Hook<Fn, Self, R(A...)> {
    static_assert(Fn::kHookable, "this function is not hookable (kHookable is false in functions.h)");
    static_assert(Layout<A...>::fits(), "too many register arguments to hook this function");
    static_assert(!(kStructWide<Plain<A>> || ...), "hooks on a function that takes a value type larger than "
                                                   "8 bytes are not supported (it spans several registers)");
    static_assert(!kMemoryResult<R>, "hooks on a function that returns a value type are not supported yet "
                                     "(its result goes through memory); use a LUNA_UNSAFE_ raw hook");
    using Sig = R(A...);

    LunaHookContext* luna_ctx_;

    /// In a LUNA_HOOK body: runs the rest of the chain (the next mods'
    /// hooks, then the game function) with these arguments, once.
    R original(A... args) {
        write_args(std::index_sequence_for<A...>{}, args...);
        Api().call_original(luna_ctx_);
        if constexpr (!std::is_void_v<R>) return read_result<R>(luna_ctx_);
    }

    template <std::size_t... I>
    void write_args(std::index_sequence<I...>, A... args) {
        using L = Layout<A...>;
        (write_reg<A>(luna_ctx_, I, L::fpr(I), args), ...);
    }

    template <class Body>
    static void check_body() {
        static_assert(Method<Body>::template matches<A...>,
                      "the hook's parameters must have the function's types (Signature in functions.h)");
    }

    // LUNA_HOOK: the body wraps the call. If it did not call original(),
    // nothing after it runs (not the next hooks, not the game function).
    static void around_glue(LunaHookContext* ctx, void*) {
        using M = Method<decltype(&Self::body)>;
        check_body<decltype(&Self::body)>();
        static_assert(std::is_same_v<typename M::Ret, R>, "LUNA_HOOK: wrong return type");
        Self self{{ctx}};
        std::uint32_t pos = ctx->_pos;
        if constexpr (std::is_void_v<R>) {
            M::invoke_locals(&Self::body, self, ctx, std::index_sequence_for<A...>{});
        } else {
            R r = M::invoke_locals(&Self::body, self, ctx, std::index_sequence_for<A...>{});
            write_result<R>(ctx, r);
        }
        if (ctx->_ran_from <= pos) {   // original() was not called
            ctx->skip_original = 1;
            ctx->_ran_from = pos + 1;
        }
    }

    // LUNA_PREFIX: runs before; may change its (reference) arguments, or skip.
    static void prefix_glue(LunaHookContext* ctx, void*) {
        using M = Method<decltype(&Self::body)>;
        check_body<decltype(&Self::body)>();
        static_assert(std::is_same_v<typename M::Ret, PrefixResult<R>>,
                      "LUNA_PREFIX: the body returns Luna::Continue or Luna::Skip(...)");
        Self self{{ctx}};
        PrefixResult<R> r = M::invoke_locals(&Self::body, self, ctx, std::index_sequence_for<A...>{});
        if (r.skip) {
            ctx->skip_original = 1;
            if constexpr (!std::is_void_v<R>) write_result<R>(ctx, r.value);
        }
    }

    // LUNA_POSTFIX: runs after; sees and may change the result.
    static void postfix_glue(LunaHookContext* ctx, void*) {
        using M = Method<decltype(&Self::body)>;
        check_body<decltype(&Self::body)>();
        static_assert(std::is_void_v<typename M::Ret>, "LUNA_POSTFIX: the body returns nothing");
        if constexpr (std::is_void_v<R>) {
            Self self{{ctx}};
            M::invoke_locals(&Self::body, self, ctx, std::index_sequence_for<A...>{});
        } else {
            R result = read_result<R>(ctx);
            Self self{{ctx}, result};
            M::invoke_locals(&Self::body, self, ctx, std::index_sequence_for<A...>{});
            write_result<R>(ctx, result);
        }
    }
};

}  // namespace detail

/// A pointer the game can use to an object of the mod (its stack or data),
/// to pass to a game function that takes one: `Luna::AddressOf(handle)`.
template <class T>
Ptr32<T> AddressOf(T& object) {
    return detail::PtrAccess::make<T>(static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(&object)));
}

/// A game global, by its generated descriptor (globals.h):
/// `Luna::Global<Level_Current>()` is a reference to the variable. Null
/// (and logged) if the name cannot be resolved; check with GlobalPtr.
template <class G>
Ptr32<typename G::Type> GlobalPtr() {
    std::uint32_t& a = detail::g_global<G>;
    if (!a) a = detail::resolve_global(G::kName);
    return detail::PtrAccess::make<typename G::Type>(a);
}
template <class G>
typename G::Type& Global() {
    return *GlobalPtr<G>().get();
}

/// Calls a game function: `Luna::Call<Hero_Get>(0)`. A hookable function
/// runs through its hooks, this mod's included.
template <class Fn, class... Args>
decltype(auto) Call(Args&&... args) {
    return detail::Function<Fn>::call(std::forward<Args>(args)...);
}

inline constexpr detail::ContinueTag Continue{};
inline detail::SkipVoid Skip() { return {}; }
template <class T>
detail::SkipWith<T> Skip(T value) {
    return {value};
}

}  // namespace Luna

#define LUNA_DETAIL_CAT_(a, b) a##b
#define LUNA_DETAIL_CAT(a, b) LUNA_DETAIL_CAT_(a, b)

#define LUNA_DETAIL_REGISTER(Id, Fn, Prio, Prefix, Postfix)                                          \
    [[gnu::used, gnu::section(".luna.hookreg")]] const ::Luna::detail::HookRecord Id##_record{       \
        Fn::kName, Prefix, Postfix, Prio, 0, nullptr};                                                           \
    [[gnu::used, gnu::section(LUNA_DETAIL_HOOKS_SECTION)]] constexpr auto Id##_target =              \
        ::Luna::detail::hook_name<Fn>();

#define LUNA_DETAIL_HOOK(Id, Fn, Prio, Ret, Params)                                                  \
    namespace {                                                                                      \
    struct Id : ::Luna::detail::Hook<Fn, Id> {                                                       \
        Ret body Params;                                                                             \
    };                                                                                               \
    LUNA_DETAIL_REGISTER(Id, Fn, Prio, &Id::around_glue, nullptr)                                    \
    }                                                                                                \
    Ret Id::body Params

#define LUNA_DETAIL_PREFIX(Id, Fn, Prio, Params)                                                     \
    namespace {                                                                                      \
    struct Id : ::Luna::detail::Hook<Fn, Id> {                                                       \
        ::Luna::detail::PrefixResult<::Luna::detail::SigTraits<Fn::Signature>::Ret> body Params;     \
    };                                                                                               \
    LUNA_DETAIL_REGISTER(Id, Fn, Prio, &Id::prefix_glue, nullptr)                                    \
    }                                                                                                \
    ::Luna::detail::PrefixResult<::Luna::detail::SigTraits<Fn::Signature>::Ret> Id::body Params

#define LUNA_DETAIL_POSTFIX(Id, Fn, Prio, Params, ...)                                               \
    namespace {                                                                                      \
    struct Id : ::Luna::detail::Hook<Fn, Id> {                                                       \
        __VA_ARGS__;                                                                                 \
        void body Params;                                                                            \
    };                                                                                               \
    LUNA_DETAIL_REGISTER(Id, Fn, Prio, nullptr, &Id::postfix_glue)                                   \
    }                                                                                                \
    void Id::body Params

/// A hook that wraps every call of the game function `Fn`:
///   LUNA_HOOK(Fn, ReturnType, (parameters)) { ... original(args) ... }
/// The parameters have the function's types (its Signature); the body
/// returns the call's result. original(...) runs the rest of the chain.
#define LUNA_HOOK(Fn, Ret, Params) LUNA_HOOK_PRIO(Fn, 0, Ret, Params)
#define LUNA_HOOK_PRIO(Fn, Prio, Ret, Params) \
    LUNA_DETAIL_HOOK(LUNA_DETAIL_CAT(luna_hook_, __COUNTER__), Fn, Prio, Ret, Params)

/// Runs before the game function. Parameters may be references (changes
/// are passed on). Returns Luna::Continue or Luna::Skip(result).
///   LUNA_PREFIX(Fn, (parameters)) { ... return Luna::Continue; }
#define LUNA_PREFIX(Fn, Params) LUNA_PREFIX_PRIO(Fn, 0, Params)
#define LUNA_PREFIX_PRIO(Fn, Prio, Params) \
    LUNA_DETAIL_PREFIX(LUNA_DETAIL_CAT(luna_hook_, __COUNTER__), Fn, Prio, Params)

/// Runs after the game function; the optional last argument declares a
/// reference to the result, which the body may change:
///   LUNA_POSTFIX(Fn, (parameters), ReturnType& result) { result += 1; }
#define LUNA_POSTFIX(Fn, Params, ...) LUNA_POSTFIX_PRIO(Fn, 0, Params, __VA_ARGS__)
#define LUNA_POSTFIX_PRIO(Fn, Prio, Params, ...) \
    LUNA_DETAIL_POSTFIX(LUNA_DETAIL_CAT(luna_hook_, __COUNTER__), Fn, Prio, Params, __VA_ARGS__)

#include <luna/config.h>
#include <luna/files.h>
#include <luna/json.h>

#endif  // LUNA_LUNA_H
