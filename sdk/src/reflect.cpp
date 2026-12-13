// Luna::Reflect (sdk/include/luna/reflect.h): formatting fields and polled
// watches. Portable: host-tested by tests/host/sdk.

#include <luna/reflect.h>

#include <cstring>

#include "text.h"

namespace Luna::Reflect {

namespace {

template <class T>
T load(const void* p) {
    T v;
    std::memcpy(&v, p, sizeof v);
    return v;
}

std::uint32_t load_uint(const unsigned char* p, std::uint32_t size) {
    switch (size) {
        case 1: return p[0];
        case 2: return load<std::uint16_t>(p);
        default: return load<std::uint32_t>(p);
    }
}

void format(luna::Buf& b, const Field& f, const unsigned char* p) {
    switch (f.kind) {
        case Kind::U8:
        case Kind::U16:
        case Kind::U32: {
            std::uint32_t v = load_uint(p, f.size);
            b.add_dec(v).add(" (0x").add_hex(v).add(')');
            return;
        }
        case Kind::S32: b.add_dec(load<std::int32_t>(p)); return;
        case Kind::F32: b.add_float(load<float>(p)); return;
        case Kind::Bool: b.add(load_uint(p, f.size) ? "true" : "false"); return;
        case Kind::Enum: b.add_dec(load_uint(p, f.size)); return;
        case Kind::Handle:
        case Kind::RefList:
        case Kind::Ptr:
        case Kind::Id: b.add("0x").add_hex(load_uint(p, 4), 8); return;
        case Kind::Bytes: break;
    }
    std::uint32_t shown = f.size < 16 ? f.size : 16;
    for (std::uint32_t i = 0; i < shown; ++i) {
        if (i && i % 4 == 0) b.add(' ');
        b.add_hex(p[i], 2);
    }
    if (shown < f.size) b.add(" ...");
}

}  // namespace

std::size_t FormatValue(const Field& f, const void* object, char* out, std::size_t n) {
    if (n == 0) return 0;
    luna::Buf b(out, n);
    format(b, f, static_cast<const unsigned char*>(object) + f.offset);
    return b.size();
}

void DumpFields(const Table& t, const Class& c, const void* object, Sink sink, void* user) {
    char line[256];
    for (std::uint32_t i = 0; i < c.count; ++i) {
        const Field& f = t.fields[c.first + i];
        luna::Buf b(line, sizeof line);
        b.add("  +0x").add_hex(f.offset).add(' ').add(luna::Str(f.type)).add(' ').add(luna::Str(f.name)).add(" = ");
        format(b, f, static_cast<const unsigned char*>(object) + f.offset);
        sink(b.c_str(), user);
    }
}

Watch::Watch(const void* object, std::uint32_t offset, std::uint32_t size, const char* label)
    : base_(static_cast<const unsigned char*>(object) + offset), offset_(offset), label_(label) {
    size = (size + 3) & ~3u;
    size_ = size < kMaxBytes ? size : kMaxBytes;
    std::memcpy(copy_, base_, size_);
}

int Watch::Poll(Sink sink, void* user) {
    if (!base_) return 0;
    int changed = 0;
    for (std::uint32_t i = 0; i < size_; i += 4) {
        std::uint32_t before = load<std::uint32_t>(copy_ + i);
        std::uint32_t now = load<std::uint32_t>(base_ + i);
        if (before == now) continue;
        ++changed;
        char line[192];
        luna::Buf b(line, sizeof line);
        b.add(luna::Str(label_ ? label_ : "watch")).add(" +0x").add_hex(offset_ + i).add(": 0x").add_hex(before);
        b.add(" -> 0x").add_hex(now).add(" (float ").add_float(load<float>(copy_ + i)).add(" -> ");
        b.add_float(load<float>(base_ + i)).add(')');
        sink(b.c_str(), user);
        std::memcpy(copy_ + i, base_ + i, 4);
    }
    return changed;
}

}  // namespace Luna::Reflect
