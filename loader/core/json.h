// A small JSON reader for mod manifests: no allocation, no C library.
// Parses a mutable buffer in place (string escapes are decoded where they
// stand) into a caller-provided node array. Integers are exact (Int);
// numbers with a fraction or an exponent are doubles (Float).
// Accepts two extensions for hand-written files: comments (// and /* */)
// and a trailing comma after the last element of an array or object.
#ifndef LUNA_LOADER_CORE_JSON_H
#define LUNA_LOADER_CORE_JSON_H

#include <cstddef>
#include <cstdint>

#include "text.h"

namespace luna::json {

// Same values as LUNA_JSON_* (loader_api.h).
enum class Type : std::uint8_t { Null, Bool, Int, String, Array, Object, Float };

struct Node {
    Type type = Type::Null;
    bool boolean = false;
    std::int64_t integer = 0;  // Int; Float: truncated
    double number = 0;         // Int and Float
    Str text;                 // String: the decoded value
    Str key;                  // member of an object: its decoded key
    std::int32_t first = -1;  // Array/Object: first child
    std::int32_t next = -1;   // next sibling
    std::int32_t count = 0;   // Array/Object: number of children
};

struct Error {
    std::size_t line = 0, column = 0;
    const char* message = nullptr;   // static string
    bool too_many = false;           // the node array is full
};

class Document {
public:
    Document(Node* nodes, std::size_t capacity) : nodes_(nodes), cap_(capacity) {}

    // text is modified. On failure returns false and fills error.
    bool parse(char* text, std::size_t size, Error& error);

    const Node* root() const { return used_ ? &nodes_[0] : nullptr; }
    std::size_t size() const { return used_; }
    const Node* child(const Node* n) const { return at(n->first); }
    const Node* next(const Node* n) const { return at(n->next); }
    // Member of an object by key, or nullptr.
    const Node* get(const Node* object, Str key) const;

private:
    const Node* at(std::int32_t i) const { return i < 0 ? nullptr : &nodes_[i]; }
    Node* nodes_;
    std::size_t cap_;
    std::size_t used_ = 0;
    friend class Parser;
};

}  // namespace luna::json

#endif  // LUNA_LOADER_CORE_JSON_H
