// A small JSON reader for mod manifests: no allocation, no C library.
// Parses a mutable buffer in place (string escapes are decoded where they
// stand) into a caller-provided node array. Numbers are integers only.
// Accepts two extensions for hand-written files: comments (// and /* */)
// and a trailing comma after the last element of an array or object.
#ifndef LUNA_LOADER_CORE_JSON_H
#define LUNA_LOADER_CORE_JSON_H

#include <cstddef>
#include <cstdint>

#include "text.h"

namespace luna::json {

enum class Type : std::uint8_t { Null, Bool, Int, String, Array, Object };

struct Node {
    Type type = Type::Null;
    bool boolean = false;
    std::int64_t integer = 0;
    Str text;                 // String: the decoded value
    Str key;                  // member of an object: its decoded key
    std::int32_t first = -1;  // Array/Object: first child
    std::int32_t next = -1;   // next sibling
    std::int32_t count = 0;   // Array/Object: number of children
};

struct Error {
    std::size_t line = 0, column = 0;
    const char* message = nullptr;   // static string
};

class Document {
public:
    Document(Node* nodes, std::size_t capacity) : nodes_(nodes), cap_(capacity) {}

    // text is modified. On failure returns false and fills error.
    bool parse(char* text, std::size_t size, Error& error);

    const Node* root() const { return used_ ? &nodes_[0] : nullptr; }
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
