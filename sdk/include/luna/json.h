// LunaSDK: JSON for mods (docs/sdk.md, "JSON"). Included by <luna/luna.h>.
//
//   char text[2048];
//   Luna::Files::ReadText("data.json", text, sizeof text);
//   Luna::Json::Document<64> doc;
//   if (doc.Parse(text)) {
//       int speed = doc.Root().Get("speed").AsInt(10);
//   }
//
// The loader parses (the text is modified in place, and the strings point
// into it: keep it alive with the document). Comments and trailing commas
// are accepted. Writer builds JSON text in a buffer.
//
// Hand-written on purpose: SDK API, not game declarations (rule 9).

#ifndef LUNA_JSON_H
#define LUNA_JSON_H

#include <cstddef>
#include <cstdint>

#include <luna/loader_api.h>

namespace Luna::Json {

/// A string of a document: not NUL-terminated.
struct Text {
    const char* data = nullptr;
    std::size_t size = 0;

    bool operator==(const char* s) const;
    /// Copies into buffer, NUL-terminated; false if it was cut.
    bool CopyTo(char* buffer, std::size_t capacity) const;
};

enum class Type : std::uint8_t {
    Missing = 0xFF,   ///< Get/At found nothing
    Null = LUNA_JSON_NULL,
    Bool = LUNA_JSON_BOOL,
    Int = LUNA_JSON_INT,
    String = LUNA_JSON_STRING,
    Array = LUNA_JSON_ARRAY,
    Object = LUNA_JSON_OBJECT,
    Float = LUNA_JSON_FLOAT,
};

/// A value in a document, or Missing. Every accessor is safe on any value.
class Value {
public:
    Value() = default;
    Value(const LunaJsonNode* nodes, std::int32_t index) : nodes_(nodes), index_(index) {}

    Type GetType() const { return node() ? static_cast<Type>(node()->type) : Type::Missing; }
    bool IsMissing() const { return !node(); }
    bool IsNumber() const { return GetType() == Type::Int || GetType() == Type::Float; }

    bool AsBool(bool fallback = false) const;
    std::int64_t AsInt(std::int64_t fallback = 0) const;   ///< Int only
    double AsFloat(double fallback = 0) const;             ///< Int or Float
    Text AsText() const;                                   ///< String; empty otherwise

    /// Object member by key / array element by index, or Missing.
    Value Get(const char* key) const;
    Value At(std::size_t index) const;
    std::size_t Size() const;                              ///< children of an array or object
    /// Iteration: First() then Next() until IsMissing(); Key() in objects.
    Value First() const;
    Value Next() const;
    Text Key() const;

private:
    const LunaJsonNode* node() const { return nodes_ && index_ >= 0 ? &nodes_[index_] : nullptr; }
    const LunaJsonNode* nodes_ = nullptr;
    std::int32_t index_ = -1;
};

namespace detail {
std::int32_t parse(char* text, std::size_t size, LunaJsonNode* nodes, std::size_t capacity, LunaJsonError& error);
}

/// Up to N values (every array, object, string, number... counts as one).
template <std::size_t N>
class Document {
public:
    /// Parses text in place (it is modified; keep it alive). false on an
    /// error: Error() and ErrorLine() say what and where.
    bool Parse(char* text, std::size_t size) {
        count_ = detail::parse(text, size, nodes_, N, error_);
        return count_ > 0;
    }
    bool Parse(char* text) {
        std::size_t n = 0;
        while (text[n]) ++n;
        return Parse(text, n);
    }
    Value Root() const { return count_ > 0 ? Value(nodes_, 0) : Value(); }
    const char* Error() const { return count_ == LUNA_E_TOO_LARGE ? "more values than the document holds" : error_.message; }
    std::uint32_t ErrorLine() const { return error_.line; }
    std::uint32_t ErrorColumn() const { return error_.column; }

private:
    LunaJsonNode nodes_[N];
    std::int32_t count_ = 0;
    LunaJsonError error_{};
};

/// Writes JSON into a caller's buffer, indented by two spaces:
///   Luna::Json::Writer w(buffer, sizeof buffer);
///   w.BeginObject(); w.Key("speed"); w.Int(10); w.EndObject();
///   if (w.Ok()) Luna::Files::WriteText("data.json", buffer);
class Writer {
public:
    Writer(char* buffer, std::size_t capacity);

    void BeginObject();
    void EndObject();
    void BeginArray();
    void EndArray();
    void Key(const char* key);
    void Null();
    void Bool(bool v);
    void Int(std::int64_t v);
    void Float(double v);   ///< six decimals at most
    void String(const char* s);
    void String(Text s);
    /// A `// text` line before the next key (read back by the loader's
    /// parser; not standard JSON).
    void Comment(const char* text);

    bool Ok() const { return !truncated_; }   ///< false if the buffer was too small
    const char* Data() const { return data_; }
    std::size_t Size() const { return size_; }

private:
    void put(char c);
    void put(const char* s);
    void put(const char* s, std::size_t n);
    void value_start();
    void newline();
    void quoted(const char* s, std::size_t n);

    char* data_;
    std::size_t cap_;
    std::size_t size_ = 0;
    bool truncated_ = false;
    int depth_ = 0;
    bool first_ = true;       // no element yet at this depth
    bool comma_done_ = false; // a Comment already wrote the comma
    bool after_key_ = false;
};

}  // namespace Luna::Json

#endif  // LUNA_JSON_H
