#include "json.h"

namespace luna::json {

namespace {
constexpr int kMaxDepth = 32;
}

class Parser {
public:
    Parser(Document& d, char* s, std::size_t n, Error& e) : d_(d), s_(s), n_(n), e_(e) {}

    bool run() {
        ws();
        if (value(0) < 0) return false;
        ws();
        if (e_.message) return false;   // an unterminated comment
        if (i_ != n_) return fail("unexpected text after the value");
        return true;
    }

private:
    bool fail(const char* m) {
        if (e_.message) return false;   // keep the first error
        e_.message = m;
        e_.line = 1;
        e_.column = 1;
        for (std::size_t k = 0; k < i_ && k < n_; ++k) {
            if (s_[k] == '\n') {
                ++e_.line;
                e_.column = 1;
            } else {
                ++e_.column;
            }
        }
        return false;
    }

    // Whitespace and comments (// to the end of the line, /* ... */).
    void ws() {
        while (i_ < n_) {
            char c = s_[i_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                ++i_;
            } else if (c == '/' && i_ + 1 < n_ && s_[i_ + 1] == '/') {
                while (i_ < n_ && s_[i_] != '\n') ++i_;
            } else if (c == '/' && i_ + 1 < n_ && s_[i_ + 1] == '*') {
                std::size_t start = i_;
                i_ += 2;
                while (i_ + 1 < n_ && !(s_[i_] == '*' && s_[i_ + 1] == '/')) ++i_;
                if (i_ + 1 >= n_) {
                    i_ = start;
                    fail("unterminated comment");
                    i_ = n_;
                    return;
                }
                i_ += 2;
            } else {
                return;
            }
        }
    }

    std::int32_t alloc() {
        if (d_.used_ == d_.cap_) {
            fail("too many values");
            return -1;
        }
        d_.nodes_[d_.used_] = Node{};
        return static_cast<std::int32_t>(d_.used_++);
    }

    bool literal(const char* w) {
        std::size_t k = 0;
        for (; w[k]; ++k)
            if (i_ + k >= n_ || s_[i_ + k] != w[k]) return fail("invalid literal");
        i_ += k;
        return true;
    }

    static int hex(char c) {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    }

    bool u4(std::uint32_t& out) {
        out = 0;
        for (int k = 0; k < 4; ++k) {
            if (i_ >= n_ || hex(s_[i_]) < 0) return fail("invalid \\u escape");
            out = out * 16 + static_cast<std::uint32_t>(hex(s_[i_++]));
        }
        return true;
    }

    // At the opening quote. Decodes in place; out is the decoded value.
    bool string(Str& out) {
        ++i_;
        char* w = s_ + i_;
        char* start = w;
        while (true) {
            if (i_ >= n_) return fail("unterminated string");
            char c = s_[i_++];
            if (c == '"') break;
            if (static_cast<unsigned char>(c) < 0x20) return fail("control character in a string");
            if (c != '\\') {
                *w++ = c;
                continue;
            }
            if (i_ >= n_) return fail("unterminated string");
            char e = s_[i_++];
            switch (e) {
            case '"': *w++ = '"'; break;
            case '\\': *w++ = '\\'; break;
            case '/': *w++ = '/'; break;
            case 'b': *w++ = '\b'; break;
            case 'f': *w++ = '\f'; break;
            case 'n': *w++ = '\n'; break;
            case 'r': *w++ = '\r'; break;
            case 't': *w++ = '\t'; break;
            case 'u': {
                std::uint32_t cp;
                if (!u4(cp)) return false;
                if (cp >= 0xD800 && cp < 0xDC00) {
                    std::uint32_t lo;
                    if (i_ + 1 >= n_ || s_[i_] != '\\' || s_[i_ + 1] != 'u') return fail("unpaired surrogate");
                    i_ += 2;
                    if (!u4(lo)) return false;
                    if (lo < 0xDC00 || lo >= 0xE000) return fail("unpaired surrogate");
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                } else if (cp >= 0xDC00 && cp < 0xE000) {
                    return fail("unpaired surrogate");
                }
                // The escape is at least 6 bytes; UTF-8 needs at most 4.
                if (cp < 0x80) {
                    *w++ = static_cast<char>(cp);
                } else if (cp < 0x800) {
                    *w++ = static_cast<char>(0xC0 | (cp >> 6));
                    *w++ = static_cast<char>(0x80 | (cp & 0x3F));
                } else if (cp < 0x10000) {
                    *w++ = static_cast<char>(0xE0 | (cp >> 12));
                    *w++ = static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
                    *w++ = static_cast<char>(0x80 | (cp & 0x3F));
                } else {
                    *w++ = static_cast<char>(0xF0 | (cp >> 18));
                    *w++ = static_cast<char>(0x80 | ((cp >> 12) & 0x3F));
                    *w++ = static_cast<char>(0x80 | ((cp >> 6) & 0x3F));
                    *w++ = static_cast<char>(0x80 | (cp & 0x3F));
                }
                break;
            }
            default: return fail("invalid escape");
            }
        }
        out = Str(start, static_cast<std::size_t>(w - start));
        return true;
    }

    bool number(std::int64_t& out) {
        bool neg = false;
        if (s_[i_] == '-') {
            neg = true;
            ++i_;
        }
        if (i_ >= n_ || s_[i_] < '0' || s_[i_] > '9') return fail("invalid number");
        if (s_[i_] == '0' && i_ + 1 < n_ && s_[i_ + 1] >= '0' && s_[i_ + 1] <= '9')
            return fail("invalid number (leading zero)");
        std::uint64_t v = 0;
        while (i_ < n_ && s_[i_] >= '0' && s_[i_] <= '9') {
            v = v * 10 + static_cast<std::uint64_t>(s_[i_++] - '0');
            if (v > 0x7FFFFFFFFFFFFFFFull) return fail("number out of range");
        }
        if (i_ < n_ && (s_[i_] == '.' || s_[i_] == 'e' || s_[i_] == 'E'))
            return fail("only integers are supported");
        out = neg ? -static_cast<std::int64_t>(v) : static_cast<std::int64_t>(v);
        return true;
    }

    // Returns the node index, or -1.
    std::int32_t value(int depth) {
        if (depth > kMaxDepth) {
            fail("nested too deeply");
            return -1;
        }
        if (i_ >= n_) {
            fail("value expected");
            return -1;
        }
        std::int32_t me = alloc();
        if (me < 0) return -1;
        char c = s_[i_];
        Node* n = &d_.nodes_[me];
        if (c == '{' || c == '[') {
            bool obj = c == '{';
            n->type = obj ? Type::Object : Type::Array;
            ++i_;
            ws();
            std::int32_t prev = -1;
            if (i_ < n_ && s_[i_] == (obj ? '}' : ']')) {
                ++i_;
                return me;
            }
            while (true) {
                Str key;
                if (obj) {
                    if (i_ >= n_ || s_[i_] != '"') {
                        fail("member name expected");
                        return -1;
                    }
                    if (!string(key)) return -1;
                    ws();
                    if (i_ >= n_ || s_[i_] != ':') {
                        fail("':' expected");
                        return -1;
                    }
                    ++i_;
                    ws();
                }
                std::int32_t ch = value(depth + 1);
                if (ch < 0) return -1;
                d_.nodes_[ch].key = key;
                if (prev < 0)
                    d_.nodes_[me].first = ch;
                else
                    d_.nodes_[prev].next = ch;
                prev = ch;
                ++d_.nodes_[me].count;
                ws();
                if (i_ < n_ && s_[i_] == ',') {
                    ++i_;
                    ws();
                    if (i_ < n_ && s_[i_] == (obj ? '}' : ']')) {   // trailing comma
                        ++i_;
                        return me;
                    }
                    continue;
                }
                if (i_ < n_ && s_[i_] == (obj ? '}' : ']')) {
                    ++i_;
                    return me;
                }
                fail(obj ? "',' or '}' expected" : "',' or ']' expected");
                return -1;
            }
        }
        if (c == '"') {
            n->type = Type::String;
            Str t;
            if (!string(t)) return -1;
            d_.nodes_[me].text = t;
            return me;
        }
        if (c == 't' || c == 'f') {
            n->type = Type::Bool;
            n->boolean = c == 't';
            return literal(c == 't' ? "true" : "false") ? me : -1;
        }
        if (c == 'n') return literal("null") ? me : -1;
        if (c == '-' || (c >= '0' && c <= '9')) {
            n->type = Type::Int;
            std::int64_t v;
            if (!number(v)) return -1;
            d_.nodes_[me].integer = v;
            return me;
        }
        fail("value expected");
        return -1;
    }

    Document& d_;
    char* s_;
    std::size_t n_;
    std::size_t i_ = 0;
    Error& e_;
};

bool Document::parse(char* text, std::size_t size, Error& error) {
    used_ = 0;
    error = Error{};
    // A UTF-8 byte order mark is accepted and skipped.
    if (size >= 3 && static_cast<unsigned char>(text[0]) == 0xEF && static_cast<unsigned char>(text[1]) == 0xBB &&
        static_cast<unsigned char>(text[2]) == 0xBF) {
        text += 3;
        size -= 3;
    }
    Parser p(*this, text, size, error);
    if (!p.run()) {
        used_ = 0;
        return false;
    }
    return true;
}

const Node* Document::get(const Node* object, Str key) const {
    if (!object || object->type != Type::Object) return nullptr;
    for (const Node* c = child(object); c; c = next(c))
        if (c->key == key) return c;
    return nullptr;
}

}  // namespace luna::json
