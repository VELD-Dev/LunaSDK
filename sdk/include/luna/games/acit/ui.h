// A Crack in Time: C++ behind a mod's movies (Scaleform GFx 2.x; docs/sdk.md
// "Menus", docs/ui-patches.md). Hand-written over the generated declarations:
// no address here, only descriptors.
//
//   #include <luna/games/acit/ui.h>
//   using namespace Luna::Games::ACIT;
//
//   // fscommand("Luna.<this mod's guid>.buy", "wrench|3") in the movie
//   LUNA_UI_COMMAND("buy", movie, args) {
//       Luna::Log("%s x%d", args[0], args.AsInt(1));
//   }
//
//   // From anywhere on the main thread, LUNA_ON_FRAME for example:
//   if (UI::Clip menu = UI::FindClip("MainMenu")) menu.Invoke("setBolts", 1200);
//
// The game runs its movies on the main thread, inside its update: call this
// only from a command, LUNA_ON_FRAME and the like, never from another thread.
#ifndef LUNA_GAMES_ACIT_UI_H
#define LUNA_GAMES_ACIT_UI_H

#include <cstdint>
#include <type_traits>

#include <luna/luna.h>
#include <luna/ui.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/types.h>

// The GFx declarations are *named* (docs/procedures/acit-mods-screen.md ran
// them in game); using this header is the opt-in.
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"

namespace Luna::Games::ACIT::UI {

using Luna::UICommon::Args;

namespace detail {
using namespace Luna::UICommon::detail;

inline constexpr const char* kHandlerTable = Globals::UIFSCommandHandler_Vtable::kName;
inline constexpr std::int32_t kOnCommand = 2;   // UIFSCommandHandler_Vtable
// GFxMovieRoot_Vtable
inline constexpr std::uint32_t kGetDef = 2, kSetVariable = 12, kGetVariable = 13, kInvoke = 18;
inline constexpr std::uint32_t kMaxTableEntries = 100;   // UI_LiveMovies, UI_MovieDefs

inline std::uint32_t address(const void* p) {
    return static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(p));
}
}  // namespace detail

/// An ActionScript value: undefined, null, a Boolean, a number or a string.
/// C++ values convert to it by themselves.
class Value {
public:
    Value() : raw_{} {}   // undefined
    Value(std::nullptr_t) : raw_{} { raw_.type = 1; }
    template <class T, std::enable_if_t<std::is_arithmetic_v<T>, int> = 0>
    Value(T v) : raw_{} {
        if constexpr (std::is_same_v<T, bool>) {
            raw_.type = 2;
            raw_.value = static_cast<std::uint64_t>(v) << 56;   // the first byte
        } else {
            const double d = static_cast<double>(v);
            raw_.type = 3;
            __builtin_memcpy(&raw_.value, &d, sizeof d);
        }
    }
    /// The text is not copied: it must live until the call is over. Null: null.
    Value(const char* s) : raw_{} {
        raw_.type = s ? 4 : 1;
        raw_.value = static_cast<std::uint64_t>(detail::address(s)) << 32;   // the first word
    }

    bool IsUndefined() const { return raw_.type == 0; }
    bool IsNull() const { return raw_.type == 1; }
    bool IsBool() const { return raw_.type == 2; }
    bool IsNumber() const { return raw_.type == 3; }
    bool IsString() const { return raw_.type == 4; }

    /// The value if it has that type, else the fallback: nothing is converted.
    bool AsBool(bool fallback = false) const { return IsBool() ? (raw_.value >> 56) != 0 : fallback; }
    double AsNumber(double fallback = 0) const {
        if (!IsNumber()) return fallback;
        double d;
        __builtin_memcpy(&d, &raw_.value, sizeof d);
        return d;
    }
    /// For a value read from a movie, the text belongs to the movie: it is
    /// valid until the next call to that movie. Copy it to keep it.
    const char* AsString(const char* fallback = "") const {
        if (!IsString() || !(raw_.value >> 32)) return fallback;
        return reinterpret_cast<const char*>(static_cast<std::uintptr_t>(raw_.value >> 32));
    }

private:
    GFxValue raw_;
};
static_assert(sizeof(Value) == sizeof(GFxValue), "an array of Value is the game's array of arguments");

/// A movie that is loaded now. Never keep one: the game deletes its movies
/// when the screen or the level changes. Find it again on each use.
/// Paths are ActionScript's: "_root.menu.title.text". What a path names must
/// exist; a call that does not find it returns false and does nothing.
class Movie {
public:
    Movie() = default;
    /// The movie at an address of the game; empty if there is none there.
    explicit Movie(std::uint32_t address) {
        const std::uint32_t vtable = Luna::GlobalPtr<Globals::GFxMovieRoot_Vtable>().address();
        if (address && vtable && Luna::detail::read_word(address) == vtable) movie_ = address, vtable_ = vtable;
    }
    explicit operator bool() const { return movie_ != 0; }
    std::uint32_t Address() const { return movie_; }

    /// Calls an ActionScript function: movie.Invoke("_root.menu.show", "A", 3).
    template <class... V>
    bool Invoke(const char* function, V... args) const {
        Value ignored;
        return InvokeResult(ignored, function, args...);
    }
    /// Same, and gives what the function returned.
    template <class... V>
    bool InvokeResult(Value& result, const char* function, V... args) const {
        result = Value();
        if (!movie_) return false;
        const Value list[sizeof...(V) + 1] = {Value(args)...};
        return call(detail::kInvoke, movie_, detail::address(function), detail::address(&result),
                    detail::address(list), static_cast<std::uint32_t>(sizeof...(V)));
    }

    /// Sets a variable. If the clip that holds it is not there yet, the game
    /// keeps the value and sets it when the clip appears ("sticky").
    bool Set(const char* path, Value value) const {
        return movie_ && call(detail::kSetVariable, movie_, detail::address(path), detail::address(&value), 1u);
    }
    /// Reads a variable; undefined if there is none. An object, a function
    /// or a clip reads as a string.
    Value Get(const char* path) const {
        Value v;
        if (movie_) call(detail::kGetVariable, movie_, detail::address(&v), detail::address(path));
        return v;
    }
    bool Has(const char* path) const {
        Value v;
        return movie_ && call(detail::kGetVariable, movie_, detail::address(&v), detail::address(path));
    }

    /// Hash of the file the movie was made from, 0 if unknown.
    std::uint32_t FileHash() const {
        if (!movie_) return 0;
        const std::uint32_t def = Luna::detail::SlotCall<std::uint32_t(std::uint32_t)>::at(vtable_, detail::kGetDef,
                                                                                         movie_);
        std::uint32_t count = Luna::Global<Globals::UI_MovieDefCount>();
        if (count > detail::kMaxTableEntries) count = detail::kMaxTableEntries;
        for (std::uint32_t i = 0; i < count; ++i)
            if (Luna::Global<Globals::UI_MovieDefs>()[i] == def)
                return Luna::Global<Globals::UI_MovieDefHashes>()[i];
        return 0;
    }

private:
    // Every argument of these slots is a word; the result is a Boolean (r3's
    // low byte). The game reads and writes the values behind the addresses.
    template <class... A>
    bool call(std::uint32_t slot, A... args) const {
        asm volatile("" : : : "memory");
        const auto r = Luna::detail::SlotCall<std::uint32_t(A...)>::at(vtable_, slot, args...);
        asm volatile("" : : : "memory");
        return (r & 0xFF) != 0;
    }
    std::uint32_t movie_ = 0, vtable_ = 0;
};

/// Hash of the file of a screen ("MainMenu", "PauseMenu"...: the names of the
/// game's UI file list, any case), 0 if there is no such screen or the UI is
/// not loaded.
inline std::uint32_t ScreenHash(const char* screen) {
    const auto list = Luna::GlobalPtr<Globals::UI_FileList>();
    if (!list || !*list || !(*list)->files) return 0;
    const auto files = (*list)->files;
    const std::uint32_t count = Luna::detail::read_word(files.address() - 4);
    if (count > 1000) return 0;
    for (std::uint32_t i = 0; i < count; ++i)
        if (files.get()[i].name && files.get()[i].path && detail::equal_no_case(files.get()[i].name.get(), screen))
            return detail::hash(files.get()[i].path.get());
    return 0;
}

/// Calls fn(movie) for each movie loaded now, until it returns true.
template <class F>
void ForEachMovie(F fn) {
    std::uint32_t count = Luna::Global<Globals::UI_LiveMovieCount>();
    if (count > detail::kMaxTableEntries) count = detail::kMaxTableEntries;
    for (std::uint32_t i = 0; i < count; ++i) {
        const Movie movie(Luna::Global<Globals::UI_LiveMovies>()[i]);
        if (movie && fn(movie)) return;
    }
}

/// The movie of a screen, empty if it is not loaded now. A loaded screen may
/// be hidden.
inline Movie FindMovie(const char* screen) {
    Movie found;
    if (const std::uint32_t hash = ScreenHash(screen))
        ForEachMovie([&](const Movie& movie) {
            if (movie.FileHash() != hash) return false;
            found = movie;
            return true;
        });
    return found;
}

/// This mod's clip in a screen: the names given to it are inside the clip.
/// Like Movie, never keep one.
class Clip {
public:
    Clip() = default;
    Clip(const Movie& movie, const char* path) : movie_(movie) { path_.add(path); }
    explicit operator bool() const { return movie_ && path_.ok(); }
    const Movie& GetMovie() const { return movie_; }
    /// "_root.luna_<guid>"
    const char* Path() const { return path_.c_str(); }

    /// clip.Invoke("setBolts", 1200) calls the clip's function setBolts.
    template <class... V>
    bool Invoke(const char* function, V... args) const {
        Name name;
        return full(name, function) && movie_.Invoke(name.c_str(), args...);
    }
    template <class... V>
    bool InvokeResult(Value& result, const char* function, V... args) const {
        Name name;
        result = Value();
        return full(name, function) && movie_.InvokeResult(result, name.c_str(), args...);
    }
    bool Set(const char* variable, Value value) const {
        Name name;
        return full(name, variable) && movie_.Set(name.c_str(), value);
    }
    Value Get(const char* variable) const {
        Name name;
        return full(name, variable) ? movie_.Get(name.c_str()) : Value();
    }

private:
    using Name = detail::Text<256>;
    bool full(Name& out, const char* name) const {
        return *this && out.add(path_.c_str()).add(".").add(name).ok();
    }
    Movie movie_;
    detail::Text<128> path_;
};

/// This mod's clip in a screen, empty if the screen is not loaded now. If the
/// mod injects several movies into that screen, nth is the one wanted (1, 2...
/// in the order of the "ui" block). The clip exists a moment before its script
/// has run: until then Invoke returns false (the movie's "ready" command,
/// docs/sdk.md, tells when).
inline Clip FindClip(const char* screen, std::uint32_t nth = 1) {
    const Movie movie = FindMovie(screen);
    if (!movie) return {};
    detail::Text<128> path;
    path.add("_root.");
    detail::clip_name(path, Luna::Api().mod_guid(Luna::Self()), nth);
    return path.ok() ? Clip(movie, path.c_str()) : Clip();
}

namespace detail {

struct Command {
    const char* name;
    void (*run)(const Movie&, const Args&);
};

// Prefix of the FSCommand handler: callback(this, movie, command, args). The
// game never sees the command; luna.ui also keeps it from it.
inline void on_command(LunaHookContext* ctx, void* user) {
    const auto* c = static_cast<const Command*>(user);
    const auto text = [ctx](int i) {
        const auto* s = reinterpret_cast<const char*>(static_cast<std::uintptr_t>(ctx->gpr[i] & 0xFFFFFFFFu));
        return s ? s : "";
    };
    if (!is_command(text(2), Luna::Api().mod_guid(Luna::Self()), c->name)) return;
    ctx->skip_original = 1;
    const Movie movie(static_cast<std::uint32_t>(ctx->gpr[1]));
    if (!movie) return;
    const Args args(text(3));
    if (args.IsCut()) Luna::Log("UI command %s: arguments longer than 1023 characters, the end is cut", c->name);
    c->run(movie, args);
}

}  // namespace detail
}  // namespace Luna::Games::ACIT::UI

#pragma GCC diagnostic pop

/// Runs when one of this mod's movies sends the command, that is, for
///   fscommand("Luna.<this mod's guid>.<Name>", "a|b|c");
/// Name is a string of letters, digits and '_'. `movie` (UI::Movie) is the
/// movie that sent it, `args` (UI::Args) its second parameter split at '|'.
///   LUNA_UI_COMMAND("getBolts", movie, args) { movie.Invoke(args[0], 1200); }
/// The mod needs no stub for it (no `luna sync`).
#define LUNA_UI_COMMAND(Name, MovieName, ArgsName) \
    LUNA_DETAIL_UI_COMMAND(LUNA_DETAIL_CAT(luna_ui_command_, __COUNTER__), Name, MovieName, ArgsName)
#define LUNA_DETAIL_UI_COMMAND(...) LUNA_DETAIL_UI_COMMAND_(__VA_ARGS__)
#define LUNA_DETAIL_UI_COMMAND_(Id, Name, MovieName, ArgsName)                                       \
    static_assert(::Luna::UICommon::detail::valid_command(Name),                                           \
                  "LUNA_UI_COMMAND: the name is letters, digits and '_' only");                      \
    static void Id(const ::Luna::Games::ACIT::UI::Movie&, const ::Luna::Games::ACIT::UI::Args&);     \
    static constexpr ::Luna::Games::ACIT::UI::detail::Command Id##_command{Name, &Id};               \
    [[gnu::used, gnu::section(".luna.hookreg")]] static const ::Luna::detail::HookRecord Id##_record{ \
        ::Luna::Games::ACIT::UI::detail::kHandlerTable, &::Luna::Games::ACIT::UI::detail::on_command, \
        nullptr, 0, 0, const_cast<::Luna::Games::ACIT::UI::detail::Command*>(&Id##_command),         \
        ::Luna::Games::ACIT::UI::detail::kOnCommand};                                                \
    static void Id([[maybe_unused]] const ::Luna::Games::ACIT::UI::Movie& MovieName,                 \
                   [[maybe_unused]] const ::Luna::Games::ACIT::UI::Args& ArgsName)

#endif  // LUNA_GAMES_ACIT_UI_H
