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
            e_.too_many = true;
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

    bool digit() const { return i_ < n_ && s_[i_] >= '0' && s_[i_] <= '9'; }

    // An integer (is_float false: `out`, exact) or a number with a fraction
    // or an exponent (is_float true: `real`, to about 15 digits).
    bool number(std::int64_t& out, double& real, bool& is_float) {
        bool neg = false;
        if (s_[i_] == '-') {
            neg = true;
            ++i_;
        }
        if (!digit()) return fail("invalid number");
        if (s_[i_] == '0' && i_ + 1 < n_ && s_[i_ + 1] >= '0' && s_[i_ + 1] <= '9')
            return fail("invalid number (leading zero)");
        std::uint64_t m = 0;       // the first 19 significant digits
        int exp10 = 0;             // value = m * 10^exp10
        bool overflow = false;     // more than 19 digits before the point
        int kept = 0;
        while (digit()) {
            if (kept < 19) {
                m = m * 10 + static_cast<std::uint64_t>(s_[i_] - '0');
                if (m) ++kept;
            } else {
                ++exp10;
                overflow = true;
            }
            ++i_;
        }
        is_float = false;
        if (i_ < n_ && s_[i_] == '.') {
            ++i_;
            if (!digit()) return fail("invalid number (digit expected after '.')");
            while (digit()) {
                if (kept < 19) {
                    m = m * 10 + static_cast<std::uint64_t>(s_[i_] - '0');
                    if (m) ++kept;
                    --exp10;
                }
                ++i_;
            }
            is_float = true;
        }
        if (i_ < n_ && (s_[i_] == 'e' || s_[i_] == 'E')) {
            ++i_;
            bool eneg = false;
            if (i_ < n_ && (s_[i_] == '+' || s_[i_] == '-')) eneg = s_[i_++] == '-';
            if (!digit()) return fail("invalid number (digit expected in the exponent)");
            int e = 0;
            while (digit()) {
                if (e < 10000) e = e * 10 + (s_[i_] - '0');
                ++i_;
            }
            exp10 += eneg ? -e : e;
            is_float = true;
        }
        if (!is_float) {
            if (overflow || m > 0x7FFFFFFFFFFFFFFFull) return fail("number out of range");
            out = neg ? -static_cast<std::int64_t>(m) : static_cast<std::int64_t>(m);
            return true;
        }
        double v = static_cast<double>(m);
        static const double kPow[] = {1e1, 1e2, 1e4, 1e8, 1e16, 1e32, 1e64, 1e128, 1e256};
        int e = exp10 < 0 ? -exp10 : exp10;
        if (e > 511) e = 511;   // beyond: 0 or inf either way
        for (int k = 0; k < 9 && e; ++k, e >>= 1)
            if (e & 1) v = exp10 < 0 ? v / kPow[k] : v * kPow[k];
        real = neg ? -v : v;
        out = static_cast<std::int64_t>(real > 9.2e18 ? 0 : real < -9.2e18 ? 0 : real);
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
            std::int64_t v = 0;
            double real = 0;
            bool is_float = false;
            if (!number(v, real, is_float)) return -1;
            Node& node = d_.nodes_[me];
            node.type = is_float ? Type::Float : Type::Int;
            node.integer = v;
            node.number = is_float ? real : static_cast<double>(v);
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
