// Reverse-engineering helpers for ACIT (hand-written over the generated
// headers; docs/sdk.md, "Reverse-engineering helpers"): class info from the
// running game's class table, the live objects of a class, object dumps with
// the known fields named, and polled watches. Read-only: nothing here writes
// game memory.
//
//   using namespace Luna::Games::ACIT;
//   Re::Describe(0x337);                         // number, name, size, vtable, parent chain
//   Re::ForEach<SimplePathFollowerSettings>([](auto obj, auto moby) { Re::Dump(obj); });
//   Re::Watch w(hero, 0x40, 0x10, "hero");       // then w.Poll() in LUNA_ON_FRAME

#ifndef LUNA_GAMES_ACIT_RE_H
#define LUNA_GAMES_ACIT_RE_H

#include <cstdint>
#include <type_traits>

#include <luna/luna.h>
#include <luna/reflect.h>
#include <luna/games/acit/classes.h>
#include <luna/games/acit/classinfo.h>
#include <luna/games/acit/globals.h>
#include <luna/games/acit/types.h>

namespace Luna::Games::ACIT::Re {

using Luna::Reflect::kNoClass;

/// Number of entries in the game's class table.
inline constexpr std::uint32_t kClassCount = std::extent<Globals::ClassTable_Sizes::Type>::value;

namespace detail {
inline void log_line(const char* line, void*) { ::Luna::Log("%s", line); }
template <class T>
Ptr32<T> ptr(std::uint32_t address) {
    return ::Luna::detail::PtrAccess::make<T>(address);
}
template <class T>
std::uint32_t address(Ptr32<T> p) {
    return p.address();
}
}  // namespace detail

/// The class number of a class object (its classNumber field at +4), or
/// kNoClass for null.
inline std::uint32_t ClassOf(Ptr32<IGGGameObjectUpdateSettings> object) {
    return object ? static_cast<std::uint32_t>(object->classNumber) : kNoClass;
}

/// The class's name in ClassNumber (classes.h), or null if it is not there.
inline const char* NameOf(std::uint32_t number) {
    const Luna::Reflect::Class* c = Luna::Reflect::Find(ClassInfo::kTable, number);
    return c ? c->name : nullptr;
}

/// Size of an object of the class, from the game's class table (verified
/// global ClassTable_Sizes); 0 if not registered or out of range.
inline std::uint32_t SizeOf(std::uint32_t number) {
    return number < kClassCount ? Global<Globals::ClassTable_Sizes>()[number] : 0;
}

/// Parent class number from the game's class table (verified global
/// ClassTable_Parents); kNoClass if none or out of range.
inline std::uint32_t ParentOf(std::uint32_t number) {
    return number < kClassCount ? Global<Globals::ClassTable_Parents>()[number] : kNoClass;
}

/// Address of the class's vtable from the game's class table
/// (ClassTable_Vtables, *named*: not yet checked in game); 0 if none.
inline std::uint32_t VtableOf(std::uint32_t number) {
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wdeprecated-declarations"
    return number < kClassCount ? Global<Globals::ClassTable_Vtables>()[number] : 0;
#pragma GCC diagnostic pop
}

/// True if the class is `ancestor` or inherits from it (walks ParentOf).
inline bool IsA(std::uint32_t number, std::uint32_t ancestor) {
    for (std::uint32_t i = 0; number < kClassCount && i < kClassCount; ++i) {
        if (number == ancestor) return true;
        number = ParentOf(number);
    }
    return false;
}

/// The parent chain, the class first: writes up to `max` numbers, returns
/// how many.
inline int ParentChain(std::uint32_t number, std::uint32_t* out, int max) {
    int n = 0;
    while (number < kClassCount && n < max) {
        out[n++] = number;
        number = ParentOf(number);
    }
    return n;
}

/// Logs the class (number, name, size, vtable), then one line per parent:
///   class 0x337 SimplePathFollower: size 0x158, vtable 0xC45230
///     parent 0x47 MobyBaseUpdate
inline void Describe(std::uint32_t number) {
    const char* name = NameOf(number);
    ::Luna::Log("class %x %s: size %x, vtable %x", unsigned(number), name ? name : "?", unsigned(SizeOf(number)),
                unsigned(VtableOf(number)));
    std::uint32_t chain[32];
    int n = ParentChain(number, chain, 32);
    for (int i = 1; i < n; ++i) {
        const char* p = NameOf(chain[i]);
        ::Luna::Log("  parent %x %s", unsigned(chain[i]), p ? p : "?");
    }
}

/// Calls f(moby, index) for every moby of the current level: the entries
/// 0..lastIndex of Moby_Table whose update object is set and whose handle
/// carries their index. Whether a freed entry always fails that test is not
/// established yet; Moby_FromHandle(&moby->handle) is the game's own check.
template <class F>
void ForEachMoby(F&& f) {
    MobyTable& table = Global<Globals::Moby_Table>();
    if (!table.mobies) return;
    for (std::int32_t i = 0; i <= table.lastIndex; ++i) {
        MobyInstance& m = table.mobies.get()[i];
        if (!m.settings || (m.handle & 0xFFFFu) != static_cast<std::uint32_t>(i)) continue;
        f(AddressOf(m), static_cast<std::uint32_t>(i));
    }
}

/// Calls f(object, moby) for every moby whose update object is of class
/// `number` or a subclass; returns how many. Only mobies are found: class
/// objects that are not a moby's update object are not listed anywhere known.
template <class F>
int ForEachObject(std::uint32_t number, F&& f) {
    int n = 0;
    ForEachMoby([&](Ptr32<MobyInstance> m, std::uint32_t) {
        if (IsA(ClassOf(m->settings), number)) {
            ++n;
            f(m->settings, m);
        }
    });
    return n;
}

/// The same with the class's struct: f(Ptr32<T> object, Ptr32<MobyInstance>).
template <class T, class F>
int ForEach(F&& f) {
    return ForEachObject(T::kClassNumber, [&](Ptr32<IGGGameObjectUpdateSettings> o, Ptr32<MobyInstance> m) {
        f(detail::ptr<T>(detail::address(o)), m);
    });
}

/// Logs a class object: its class (Describe), then the known fields of each
/// class of its chain, root first, with their values. Bytes no class names
/// are not shown: Luna::Unsafe::Dump or the RPCS3 memory viewer show those.
inline void Dump(Ptr32<IGGGameObjectUpdateSettings> object, const char* label = nullptr) {
    if (!object) {
        ::Luna::Log("%s: null", label ? label : "object");
        return;
    }
    std::uint32_t number = ClassOf(object);
    ::Luna::Log("%s at %x:", label ? label : "object", unsigned(detail::address(object)));
    Describe(number);
    std::uint32_t chain[32];
    int n = ParentChain(number, chain, 32);
    for (int i = n - 1; i >= 0; --i) {
        const Luna::Reflect::Class* c = Luna::Reflect::Find(ClassInfo::kTable, chain[i]);
        if (!c || c->count == 0) continue;
        ::Luna::Log(" %s (%x):", c->name, unsigned(c->number));
        Luna::Reflect::DumpFields(ClassInfo::kTable, *c, object.get(), detail::log_line, nullptr);
    }
}
template <class T, class = std::enable_if_t<std::is_base_of<IGGGameObjectUpdateSettings, T>::value>>
void Dump(Ptr32<T> object, const char* label = nullptr) {
    Dump(Ptr32<IGGGameObjectUpdateSettings>(object), label);
}

/// A polled watch on game memory (Luna::Reflect::Watch): logs the words that
/// changed since the last Poll(). Keep it alive (a global or a static) and
/// poll it from LUNA_ON_FRAME. Polling sees the bytes once per frame only:
/// it misses a change undone within the frame and cannot tell who wrote. The
/// object must stay alive while watched (a moby can be freed: re-check its
/// handle with Moby_FromHandle).
class Watch {
public:
    Watch() = default;
    template <class T>
    Watch(Ptr32<T> object, std::uint32_t offset, std::uint32_t size, const char* label)
        : w_(object.get(), offset, size, label) {}

    int Poll() { return w_.Poll(detail::log_line, nullptr); }

private:
    Luna::Reflect::Watch w_;
};

}  // namespace Luna::Games::ACIT::Re

#endif  // LUNA_GAMES_ACIT_RE_H
