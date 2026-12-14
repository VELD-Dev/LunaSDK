// LunaSDK: value types used by the generated game headers.
//
// The games use 4-byte pointers (LV2 ABI) while PSL1GHT's ppu-gcc uses 8-byte
// ones, so nothing in a game structure is a C++ pointer: references, ids and
// addresses are 4-byte wrappers. Every type here is standard-layout and has the
// size and alignment of the value it wraps, so the generated structs keep the
// game's layout on any compiler (checked by static_assert below and in each
// generated header).
//
// Hand-written on purpose: these are SDK types, not game declarations (rule 9).

#ifndef LUNA_TYPES_H
#define LUNA_TYPES_H

#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace Luna {

namespace detail {
struct PtrAccess;   // luna.h: builds Ptr32s from addresses (AddressOf, Luna::Unsafe)
template <class T> struct Deref { using type = T&; };
template <> struct Deref<void> { using type = void; };
template <> struct Deref<const void> { using type = void; };
}  // namespace detail

/// A field the game writes at run time ("runtime" in the .fields). Mods read
/// it; writing it would race with the game, so there is no assignment.
template <class T>
struct ReadOnly {
    T get() const { return value_; }
    operator T() const { return value_; }

    ReadOnly() = default;
    ReadOnly(const ReadOnly&) = delete;
    ReadOnly& operator=(const ReadOnly&) = delete;

private:
    T value_;
};

/// Kinds of references a settings field can hold (ReLunacy's reference kinds).
namespace Ref {
struct Any;
struct Moby;
struct Path;
struct Volume;
struct Clue;
struct Controller;
struct Scent;
struct Area;
struct Pod;
}  // namespace Ref

/// A 4-byte reference to a level object of kind `Kind`. In level data it is
/// an id; the class's FixUp converts it in place when the level loads.
/// Resolving it is the runtime API's job (phase 4 onwards).
template <class Kind>
struct Handle {
    std::uint32_t raw() const { return raw_; }

private:
    std::uint32_t raw_;
};

/// A 4-byte pointer to a list of references, read-only.
template <class Kind>
struct RefList {
    std::uint32_t address() const { return address_; }

private:
    std::uint32_t address_;
};

/// A 4-byte game pointer to `T`. Mods run in the game's process, so it is
/// used like a C++ pointer: `hero->classNumber`, `*p`, `p[i]`, `if (p)`.
/// Like a C++ pointer, it converts implicitly to a pointer to any base class
/// of `T` (a class's parents, classes.h): single, non-virtual inheritance puts
/// the base at offset 0, so the address is the same.
template <class T>
struct Ptr32 {
    Ptr32() = default;
    template <class U, class = typename std::enable_if<std::is_base_of<T, U>::value>::type>
    Ptr32(Ptr32<U> other) : address_(other.address()) {}

    std::uint32_t address() const { return address_; }

    T* get() const { return reinterpret_cast<T*>(static_cast<std::uintptr_t>(address_)); }
    T* operator->() const { return get(); }
    template <class U = T>
    typename detail::Deref<U>::type operator*() const { return *get(); }
    template <class U = T>
    typename detail::Deref<U>::type operator[](std::size_t i) const { return get()[i]; }
    explicit operator bool() const { return address_ != 0; }
    bool operator==(Ptr32 o) const { return address_ == o.address_; }
    bool operator!=(Ptr32 o) const { return address_ != o.address_; }

private:
    friend struct detail::PtrAccess;
    std::uint32_t address_;
};

/// A 4-byte id into one of the game's tables.
template <class Tag>
struct Id {
    std::uint32_t value() const { return value_; }

private:
    std::uint32_t value_;
};

namespace Tag {
struct Text;
struct Sound;
struct Effect;
struct MobyClass;
}  // namespace Tag

using TextId = Id<Tag::Text>;
using SoundId = Id<Tag::Sound>;
using EffectId = Id<Tag::Effect>;
using MobyClassId = Id<Tag::MobyClass>;

static_assert(sizeof(ReadOnly<std::uint8_t>) == 1 && alignof(ReadOnly<std::uint8_t>) == 1, "ReadOnly layout");
static_assert(sizeof(ReadOnly<float>) == 4 && alignof(ReadOnly<float>) == 4, "ReadOnly layout");
static_assert(sizeof(Handle<Ref::Any>) == 4 && alignof(Handle<Ref::Any>) == 4, "Handle layout");
static_assert(sizeof(RefList<Ref::Any>) == 4 && alignof(RefList<Ref::Any>) == 4, "RefList layout");
/// Plain float vectors, laid out as the game stores consecutive floats
/// (a stick's X then Y; a Sixaxis X, Y, Z, G).
struct Vec2 {
    float x, y;
};
struct Vec4 {
    float x, y, z, w;
};

static_assert(sizeof(Vec2) == 8 && sizeof(Vec4) == 16, "Vec layout");
static_assert(sizeof(Ptr32<void>) == 4 && alignof(Ptr32<void>) == 4, "Ptr32 layout");
static_assert(std::is_trivially_copyable<Ptr32<void>>::value, "Ptr32 copies as 4 bytes");
static_assert(sizeof(TextId) == 4 && alignof(TextId) == 4, "Id layout");

}  // namespace Luna

/// Bitwise operators for a generated `flags` enum class (use at namespace scope).
#define LUNA_FLAGS(E)                                                                    \
    constexpr E operator|(E a, E b) {                                                    \
        using U = std::underlying_type_t<E>;                                             \
        return static_cast<E>(static_cast<U>(a) | static_cast<U>(b));                    \
    }                                                                                    \
    constexpr E operator&(E a, E b) {                                                    \
        using U = std::underlying_type_t<E>;                                             \
        return static_cast<E>(static_cast<U>(a) & static_cast<U>(b));                    \
    }                                                                                    \
    constexpr E operator~(E a) {                                                         \
        using U = std::underlying_type_t<E>;                                             \
        return static_cast<E>(~static_cast<U>(a));                                       \
    }                                                                                    \
    constexpr bool any(E a) { return static_cast<std::underlying_type_t<E>>(a) != 0; }

#endif  // LUNA_TYPES_H
