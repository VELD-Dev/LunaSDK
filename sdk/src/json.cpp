// Luna::Json (sdk/include/luna/json.h): values over the loader's parser,
// and the writer. Portable: host-tested (tests/host/sdk).
#include <luna/json.h>

#include "text.h"

namespace Luna::Json {

bool Text::operator==(const char* s) const {
    std::size_t k = 0;
    for (; s[k]; ++k)
        if (k >= size || data[k] != s[k]) return false;
    return k == size;
}

bool Text::CopyTo(char* buffer, std::size_t capacity) const {
    if (!capacity) return false;
    std::size_t n = size < capacity - 1 ? size : capacity - 1;
    for (std::size_t k = 0; k < n; ++k) buffer[k] = data[k];
    buffer[n] = '\0';
    return n == size;
}

bool Value::AsBool(bool fallback) const { return GetType() == Type::Bool ? node()->boolean != 0 : fallback; }
std::int64_t Value::AsInt(std::int64_t fallback) const { return GetType() == Type::Int ? node()->integer : fallback; }
double Value::AsFloat(double fallback) const { return IsNumber() ? node()->number : fallback; }
Text Value::AsText() const {
    return GetType() == Type::String ? Text{node()->text, static_cast<std::size_t>(node()->text_size)} : Text{};
}

Value Value::Get(const char* key) const {
    if (GetType() != Type::Object) return {};
    for (Value v = First(); !v.IsMissing(); v = v.Next())
        if (v.Key() == key) return v;
    return {};
}

Value Value::At(std::size_t index) const {
    if (GetType() != Type::Array) return {};
    Value v = First();
    for (std::size_t k = 0; k < index && !v.IsMissing(); ++k) v = v.Next();
    return v;
}

std::size_t Value::Size() const {
    Type t = GetType();
    return t == Type::Array || t == Type::Object ? static_cast<std::size_t>(node()->count) : 0;
}

Value Value::First() const {
    Type t = GetType();
    return t == Type::Array || t == Type::Object ? Value(nodes_, node()->first) : Value();
}

Value Value::Next() const { return node() ? Value(nodes_, node()->next) : Value(); }

Text Value::Key() const { return node() ? Text{node()->key, static_cast<std::size_t>(node()->key_size)} : Text{}; }

// ---- Writer -----------------------------------------------------------------

Writer::Writer(char* buffer, std::size_t capacity) : data_(buffer), cap_(capacity) {
    if (cap_) data_[0] = '\0';
    else truncated_ = true;
}

void Writer::put(char c) {
    if (size_ + 1 >= cap_) {
        truncated_ = true;
        return;
    }
    data_[size_++] = c;
    data_[size_] = '\0';
}
void Writer::put(const char* s) {
    while (*s) put(*s++);
}
void Writer::put(const char* s, std::size_t n) {
    for (std::size_t k = 0; k < n; ++k) put(s[k]);
}

void Writer::newline() {
    put('\n');
    for (int k = 0; k < depth_; ++k) put("  ");
}

// Before a value or a key: the comma after the previous element, and a new
// line, unless the value follows its key.
void Writer::value_start() {
    if (after_key_) {
        after_key_ = false;
        return;
    }
    if (depth_ == 0) return;
    if (!first_ && !comma_done_) put(',');
    comma_done_ = false;
    first_ = false;
    newline();
}

void Writer::BeginObject() {
    value_start();
    put('{');
    ++depth_;
    first_ = true;
}
void Writer::EndObject() {
    --depth_;
    if (!first_) newline();
    put('}');
    first_ = false;
    comma_done_ = false;
    if (depth_ == 0) put('\n');
}
void Writer::BeginArray() {
    value_start();
    put('[');
    ++depth_;
    first_ = true;
}
void Writer::EndArray() {
    --depth_;
    if (!first_) newline();
    put(']');
    first_ = false;
    comma_done_ = false;
    if (depth_ == 0) put('\n');
}

void Writer::Key(const char* key) {
    value_start();
    quoted(key, luna::cstrlen(key));
    put(": ");
    after_key_ = true;
}

void Writer::Comment(const char* text) {
    if (depth_ == 0) return;
    if (!first_ && !comma_done_) {
        put(',');
        comma_done_ = true;
    }
    newline();
    put("// ");
    for (; *text; ++text) put(*text == '\n' || *text == '\r' ? ' ' : *text);
}

void Writer::Null() {
    value_start();
    put("null");
}
void Writer::Bool(bool v) {
    value_start();
    put(v ? "true" : "false");
}
void Writer::Int(std::int64_t v) {
    value_start();
    char tmp[24];
    luna::Buf b(tmp, sizeof tmp);
    b.add_dec(v);
    put(b.c_str());
}
void Writer::Float(double v) {
    value_start();
    char tmp[40];
    luna::Buf b(tmp, sizeof tmp);
    b.add_float(v);
    put(b.c_str());
}
void Writer::String(const char* s) {
    value_start();
    quoted(s, luna::cstrlen(s));
}
void Writer::String(Text s) {
    value_start();
    quoted(s.data, s.size);
}

void Writer::quoted(const char* s, std::size_t n) {
    put('"');
    for (std::size_t k = 0; k < n; ++k) {
        char c = s[k];
        if (c == '"' || c == '\\') {
            put('\\');
            put(c);
        } else if (c == '\n') {
            put("\\n");
        } else if (c == '\t') {
            put("\\t");
        } else if (static_cast<unsigned char>(c) < 0x20) {
            put("\\u00");
            put("0123456789abcdef"[(c >> 4) & 15]);
            put("0123456789abcdef"[c & 15]);
        } else {
            put(c);
        }
    }
    put('"');
}

}  // namespace Luna::Json
