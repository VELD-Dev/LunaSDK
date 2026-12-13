// Field metadata of the game classes, and reading them back from memory: the
// game-independent part of the RE helpers (docs/sdk.md, "Reverse-engineering
// helpers"). The tables are generated per game from the .fields
// (luna/games/<game>/classinfo.h); a game's re.h ties them to the running game.
//
// Everything here works on plain pointers to the object's bytes, so it is
// host-tested (tests/host/sdk). Values are read in the machine's byte order:
// big-endian in the game. Implementation: sdk/src/reflect.cpp (in every mod).

#ifndef LUNA_REFLECT_H
#define LUNA_REFLECT_H

#include <cstddef>
#include <cstdint>

namespace Luna::Reflect {

/// How a field's bytes are shown. The size is in Field::size.
enum class Kind : std::uint8_t {
    U8, U16, U32, S32, F32,
    Bool,      // 1 or 4 bytes
    Handle,    // a reference to a moby, path, volume... (Luna::Handle)
    RefList,   // a list of references (Luna::RefList)
    Ptr,       // a 4-byte game pointer
    Id,        // a text, sound, effect or moby class id
    Enum,      // 1, 2 or 4 bytes
    Bytes,     // shown as hex
};

/// One field of a class, at its offset in the object (not in the parent).
struct Field {
    std::uint32_t offset;
    std::uint32_t size;
    Kind kind;
    const char* name;   // the C++ member name in classes.h (component members: "component.member")
    const char* type;   // the type as the .fields spells it
};

/// One class of the .fields (or a skeleton): its own fields only. Parent and
/// size as the .fields / class table give them; a game's re.h reads the
/// running game's class table instead.
struct Class {
    std::uint32_t number;
    std::uint32_t parent;   // kNoClass: none
    std::uint32_t size;     // up to the last known field (the game's size can be larger)
    const char* name;       // as in ClassNumber
    std::uint32_t first;    // index of its first field in Table::fields
    std::uint32_t count;
};

inline constexpr std::uint32_t kNoClass = 0xFFFFFFFFu;

struct Table {
    const Class* classes;   // sorted by number
    std::size_t count;
    const Field* fields;
};

/// The class with this number, or null.
inline const Class* Find(const Table& t, std::uint32_t number) {
    std::size_t lo = 0, hi = t.count;
    while (lo < hi) {
        std::size_t mid = lo + (hi - lo) / 2;
        if (t.classes[mid].number < number)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < t.count && t.classes[lo].number == number ? &t.classes[lo] : nullptr;
}

/// The value of field `f` of the object at `object`, as text ("1.5",
/// "65538 (0x10002)", "true"; Bytes fields: their first 16 bytes in hex).
/// Writes at most n - 1 characters and a NUL; returns the text's length.
std::size_t FormatValue(const Field& f, const void* object, char* out, std::size_t n);

/// Receives the lines of a dump or a watch.
using Sink = void (*)(const char* line, void* user);

/// The fields of class `c` (its own, not its parents'), one line each:
/// "  +0x44 u32 handle = 65538 (0x10002)".
void DumpFields(const Table& t, const Class& c, const void* object, Sink sink, void* user);

/// Watches up to 256 bytes for changes, by polling: Poll() compares them with
/// the copy it took last time and reports each 4-byte word that changed.
/// Polling sees the bytes only when it runs (call it from LUNA_ON_FRAME: once
/// per frame); it misses a change undone before the next poll and cannot
/// tell who wrote. To catch the writer, use a memory breakpoint in RPCS3.
class Watch {
public:
    static constexpr std::uint32_t kMaxBytes = 256;

    Watch() = default;
    /// Watches [object + offset, object + offset + size), size rounded up to
    /// 4 and capped at kMaxBytes. `label` must outlive the watch.
    Watch(const void* object, std::uint32_t offset, std::uint32_t size, const char* label);

    /// Reports each changed word: "label +0x44: 0x10002 -> 0x30004 (float
    /// 9.18e-41 -> 2.76e-40)". Returns the number of changed words.
    int Poll(Sink sink, void* user);

    std::uint32_t size() const { return size_; }

private:
    const unsigned char* base_ = nullptr;
    std::uint32_t offset_ = 0;
    std::uint32_t size_ = 0;
    const char* label_ = nullptr;
    unsigned char copy_[kMaxBytes] = {};
};

}  // namespace Luna::Reflect

#endif  // LUNA_REFLECT_H
