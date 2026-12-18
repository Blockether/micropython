// The C twin of tokenize() in extmod/vis/ast_tokens.py: the same tokens,
// classes, positions and errors. ast_tokens uses it when the port builds
// this module (_vis_tokens) and its own Python loop otherwise.

#include <string.h>

#include "py/objlist.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stackctrl.h"

// Byte classes: 1 continues a name, 2 starts one (including non-ASCII),
// 3 quote, 4 blank, 5 line boundary (newline, backslash, comment, NUL).
static uint8_t kind_of[256];

static void init_kinds(void) {
    if (kind_of['a']) {
        return;
    }
    for (int c = 0; c < 256; c++) {
        kind_of[c] = c >= 128 || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || c == '_' ? 2
            : c >= '0' && c <= '9' ? 1 : 0;
    }
    kind_of['\''] = kind_of['"'] = 3;
    kind_of[' '] = kind_of['\t'] = kind_of['\f'] = 4;
    kind_of['\n'] = kind_of['\\'] = kind_of['#'] = kind_of[0] = 5;
}

#define NAMECH(c) (kind_of[(uint8_t)(c)] == 1 || kind_of[(uint8_t)(c)] == 2)

typedef struct {
    const uint8_t *d;
    size_t size;
} src_t;

static MP_NORETURN void syntax(const char *msg) {
    mp_raise_msg_varg(&mp_type_SyntaxError, MP_ERROR_TEXT("%s"), msg);
}

static MP_NORETURN void indentation(const char *msg) {
    mp_raise_msg_varg(&mp_type_IndentationError, MP_ERROR_TEXT("%s"), msg);
}

static bool any(uint8_t c, const char *set) {
    return c && strchr(set, c) != NULL;
}

// Index of byte c at or after i and before end, else -1.
static mp_int_t find_byte(const src_t *s, size_t i, size_t end, uint8_t c) {
    const uint8_t *p = i < end ? memchr(s->d + i, c, end - i) : NULL;
    return p ? p - s->d : -1;
}

static mp_int_t find_delim(const src_t *s, size_t i, const uint8_t *delim, size_t width) {
    size_t end = s->size + 3;
    while (i + width <= end) {
        const uint8_t *p = memchr(s->d + i, delim[0], end - i);
        if (p == NULL) {
            return -1;
        }
        i = p - s->d;
        if (i + width <= end && memcmp(p, delim, width) == 0) {
            return i;
        }
        i++;
    }
    return -1;
}

static size_t digits(const uint8_t *d, size_t i) {
    while (any(d[i], "0123456789_")) {
        i++;
    }
    return i;
}

static size_t number(const uint8_t *d, size_t i) {
    if (d[i] == '0' && any(d[i + 1], "xXbBoO")) {
        int r = d[i + 1] | 32;
        const char *set = r == 'x' ? "0123456789abcdefABCDEF_" : r == 'b' ? "01_" : "01234567_";
        i += 2;
        while (any(d[i], set)) {
            i++;
        }
        return i;
    }
    size_t start = i;
    i = digits(d, i);
    // CPython 3.12 limits decimal integer conversion, not floats or imaginaries.
    if (i - start > 4300 && d[start] != '0' && !any(d[i], ".jJ")) {
        bool exponent = any(d[i], "eE") && any(d[i + 1], "0123456789+-");
        if (!exponent) {
            size_t n = i - start;
            for (size_t j = start; j < i; j++) {
                n -= d[j] == '_';
            }
            if (n > 4300) {
                syntax("decimal integer exceeds 4300 digits");
            }
        }
    }
    if (d[i] == '.') {
        i = digits(d, i + 1);
    }
    if (any(d[i], "eE") && any(d[i + 1], "0123456789+-")) {
        i++;
        if (any(d[i], "+-")) {
            i++;
        }
        i = digits(d, i);
    }
    if (any(d[i], "jJ")) {
        i++;
    }
    return i;
}

static size_t string(const src_t *s, size_t i, bool formatted);

static uint8_t lower(uint8_t c) {
    return c >= 'A' && c <= 'Z' ? c | 32 : c;
}

static size_t field(const src_t *s, size_t i, const uint8_t *delim, size_t width) {
    // PEP 701: a replacement expression can reuse the outer quote,
    // include comments and contain further formatted strings.
    MP_STACK_CHECK();
    const uint8_t *d = s->d;
    size_t size = s->size;
    int depth = 0;
    while (i < size) {
        uint8_t c = d[i];
        if (c == '\'' || c == '"') {
            uint8_t a = lower(d[i - 2]), b = lower(d[i - 1]);
            i = string(s, i, b == 'f' || (a == 'f' && b == 'r'));
            continue;
        }
        if (c == '#') {
            mp_int_t n = find_byte(s, i, size + 3, '\n');
            if (n < 0) {
                break;
            }
            i = n;
        } else if (c == '(' || c == '[' || c == '{') {
            depth++;
        } else if (c == ')' || c == ']' || c == '}') {
            if (!depth && c == '}') {
                return i + 1;
            }
            depth--;
        } else if (c == ':' && !depth) {
            // Format text still ends at the outer string delimiter.
            i++;
            while (i < size) {
                if (d[i] == '}') {
                    return i + 1;
                }
                if (d[i] == delim[0] && memcmp(d + i, delim, width) == 0) {
                    syntax("unterminated f-string");
                }
                if (d[i] == '\\' && (d[i + 1] == '\\' || d[i + 1] == delim[0])) {
                    i += 2;
                } else if (d[i] == '{') {
                    i = field(s, i + 1, delim, width);
                } else {
                    i++;
                }
            }
            break;
        }
        i++;
    }
    syntax("unclosed f-string field");
}

static size_t string(const src_t *s, size_t i, bool formatted) {
    MP_STACK_CHECK();
    const uint8_t *d = s->d;
    size_t size = s->size;
    uint8_t quote = d[i];
    bool triple = quote == d[i + 1] && d[i + 1] == d[i + 2];
    size_t width = triple ? 3 : 1;
    const uint8_t *delim = d + i;
    i += width;
    if (!formatted) {
        mp_int_t end = find_delim(s, i, delim, width);
        if (end >= 0 && find_byte(s, i, end, '\\') < 0 && (triple || find_byte(s, i, end, '\n') < 0)) {
            return end + width;
        }
    }
    while (i < size) {
        uint8_t c = d[i];
        if (c == quote) {
            if (!triple) {
                return i + 1;
            }
            if (d[i + 1] == quote && d[i + 2] == quote) {
                return i + 3;
            }
        } else if (formatted && c == '{') {
            if (d[i + 1] == '{') {
                i += 2;
            } else {
                i = field(s, i + 1, delim, width);
            }
            continue;
        } else if (c == '\\' && !(formatted && d[i + 1] == '{')) {
            i++;
        } else if (c == '\n' && !triple) {
            break;
        }
        i++;
    }
    syntax("unterminated string literal");
}

typedef struct {
    mp_obj_t tokens;
    mp_obj_t classes;
    mp_obj_t q_indent;
    mp_obj_t q_dedent;
} out_t;

static void emit(out_t *o, mp_obj_t text, mp_int_t row, mp_int_t col, mp_int_t end_row, mp_int_t end_col) {
    mp_obj_t items[5] = {
        text, MP_OBJ_NEW_SMALL_INT(row), MP_OBJ_NEW_SMALL_INT(col),
        MP_OBJ_NEW_SMALL_INT(end_row), MP_OBJ_NEW_SMALL_INT(end_col),
    };
    mp_obj_list_append(o->tokens, mp_obj_new_tuple(5, items));
}

static void add_class(out_t *o, mp_obj_t cls) {
    mp_obj_list_append(o->classes, cls);
}

static mp_obj_t text_of(const uint8_t *d, size_t start, size_t end) {
    return mp_obj_new_str((const char *)d + start, end - start);
}

#define MAX_INDENTS 101

// tokenize(source, unicode_names, classes, keywords, line, column, assigns, identifier)
static mp_obj_t vis_tokens_tokenize(size_t n_args, const mp_obj_t *args) {
    init_kinds();
    size_t len;
    const uint8_t *in;
    if (mp_obj_is_str_or_bytes(args[0])) {
        in = (const uint8_t *)mp_obj_str_get_data(args[0], &len);
    } else {
        mp_buffer_info_t buf;
        mp_get_buffer_raise(args[0], &buf, MP_BUFFER_READ);
        in = buf.buf;
        len = buf.len;
    }
    if (memchr(in, 0, len) != NULL) {
        syntax("source contains null bytes");
    }
    // Normalize line ends into a private copy; three NUL sentinels allow
    // lookahead even at the last byte.
    uint8_t *data = m_new(uint8_t, len + 3);
    size_t size = 0;
    for (size_t j = 0; j < len; j++) {
        if (in[j] == '\r') {
            data[size++] = '\n';
            if (j + 1 < len && in[j + 1] == '\n') {
                j++;
            }
        } else {
            data[size++] = in[j];
        }
    }
    data[size] = data[size + 1] = data[size + 2] = 0;
    src_t s = {data, size};
    const uint8_t *d = data;

    mp_obj_t names = args[1] == mp_const_none ? mp_obj_new_dict(0) : args[1];
    out_t o;
    o.tokens = mp_obj_new_list(0, NULL);
    o.classes = args[2] == mp_const_none ? mp_obj_new_list(0, NULL) : args[2];
    o.q_indent = MP_OBJ_NEW_QSTR(qstr_from_str("<indent>"));
    o.q_dedent = MP_OBJ_NEW_QSTR(qstr_from_str("<dedent>"));
    mp_obj_t q_name = MP_OBJ_NEW_QSTR(qstr_from_str("N"));
    mp_obj_t q_number = MP_OBJ_NEW_QSTR(qstr_from_str("0"));
    mp_obj_t q_string = MP_OBJ_NEW_QSTR(qstr_from_str("S"));
    mp_obj_t q_fstring = MP_OBJ_NEW_QSTR(qstr_from_str("F"));
    mp_obj_t q_newline = MP_OBJ_NEW_QSTR(qstr_from_str("\n"));
    mp_obj_t q_empty = MP_OBJ_NEW_QSTR(MP_QSTR_);
    mp_obj_t keywords = args[3];
    mp_int_t line = mp_obj_get_int(args[4]);
    mp_int_t column = mp_obj_get_int(args[5]);
    mp_obj_t assigns = args[6] == mp_const_none ? mp_obj_new_set(0, NULL) : args[6];
    mp_obj_t identifier = args[7];

    uint8_t stack[200];
    size_t depth = 0;
    mp_int_t indents[MAX_INDENTS][2] = {{0, 0}};
    size_t levels = 1;
    size_t i = 0;
    mp_int_t base = -column;
    bool logical_start = true;
    bool assigned = false;

    while (i < size) {
        if (logical_start) {
            // Compare both tab widths (8 and 1) to catch ambiguous indentation.
            mp_int_t width = 0, alt = 0, continued = 0;
            while (any(d[i], " \t\f\\")) {
                uint8_t c = d[i];
                if (c == '\\') {
                    if (d[i + 1] != '\n' || i + 2 == size) {
                        syntax("invalid line continuation");
                    }
                    continued = continued ? continued : width;
                    i += 2;
                    base = i;
                    line++;
                    continue;
                }
                if (c == '\f') {
                    width = alt = 0;
                } else {
                    width += c == '\t' ? 8 - width % 8 : 1;
                    alt++;
                }
                i++;
            }
            if (any(d[i], "#\n") || d[i] == 0) {
                logical_start = true;
            } else {
                if (continued) {
                    width = alt = continued;
                }
                if (width > indents[levels - 1][0]) {
                    if (alt <= indents[levels - 1][1]) {
                        indentation("inconsistent use of tabs and spaces");
                    }
                    if (levels >= 100) {
                        indentation("too many levels of indentation");
                    }
                    indents[levels][0] = width;
                    indents[levels][1] = alt;
                    levels++;
                    emit(&o, o.q_indent, line, 0, line, i - base);
                    add_class(&o, o.q_indent);
                }
                while (width < indents[levels - 1][0]) {
                    levels--;
                    emit(&o, o.q_dedent, line, i - base, line, i - base);
                    add_class(&o, o.q_dedent);
                }
                if (width != indents[levels - 1][0]) {
                    indentation("unindent does not match outer indentation");
                }
                if (alt != indents[levels - 1][1]) {
                    indentation("inconsistent use of tabs and spaces");
                }
                logical_start = false;
            }
        }
        uint8_t c = d[i];
        uint8_t kind = kind_of[c];
        while (kind == 4) {
            c = d[++i];
            kind = kind_of[c];
        }
        if (kind == 5) {
            if (!c) {
                break;
            }
            if (c == '#') {
                mp_int_t n = find_byte(&s, i, size + 3, '\n');
                i = n < 0 ? size : (size_t)n;
                continue;
            }
            if (c == '\\') {
                i++;
                if (d[i] != '\n' || i + 1 == size) {
                    syntax("invalid line continuation");
                }
            } else if (!depth && !logical_start) {
                if (assigned) {
                    mp_obj_set_store(assigns, MP_OBJ_NEW_SMALL_INT(((mp_obj_list_t *)MP_OBJ_TO_PTR(o.tokens))->len));
                    assigned = false;
                }
                emit(&o, q_newline, line, i - base, line, i - base + 1);
                add_class(&o, q_newline);
                logical_start = true;
            }
            line++;
            i++;
            base = i;
            continue;
        }
        size_t start = i;
        mp_int_t row = line, col = i - base;
        if (kind == 2) {
            i++;
            while (NAMECH(d[i])) {
                i++;
            }
            size_t n = i - start;
            bool prefix = false;
            bool formatted = false;
            if ((d[i] == '\'' || d[i] == '"') && n <= 2) {
                uint8_t a = lower(d[start]), b = n == 2 ? lower(d[start + 1]) : 0;
                if (n == 1) {
                    prefix = a == 'r' || a == 'b' || a == 'f' || a == 'u';
                } else {
                    prefix = (a == 'b' && b == 'r') || (a == 'r' && b == 'b')
                        || (a == 'f' && b == 'r') || (a == 'r' && b == 'f');
                }
                formatted = a == 'f' || b == 'f';
            }
            if (prefix) {
                i = string(&s, i, formatted);
                add_class(&o, formatted ? q_fstring : q_string);
            } else {
                mp_obj_t name = text_of(d, start, i);
                bool ascii = true;
                for (size_t j = start; j < i && ascii; j++) {
                    ascii = d[j] < 128;
                }
                if (!ascii && mp_obj_dict_get_map(names) != NULL
                    && mp_map_lookup(mp_obj_dict_get_map(names), name, MP_MAP_LOOKUP) == NULL) {
                    // Grammar checks use the original spelling, even for names like ｉｆ.
                    mp_obj_dict_store(names, name, mp_call_function_1(identifier, name));
                }
                emit(&o, name, row, col, row, i - base);
                add_class(&o, mp_obj_is_true(mp_binary_op(MP_BINARY_OP_IN, name, keywords)) ? name : q_name);
                continue;
            }
        } else if (kind == 3) {
            i = string(&s, i, false);
            add_class(&o, q_string);
        } else if (kind == 1 || (c == '.' && d[i + 1] >= '0' && d[i + 1] <= '9')) {
            i = number(d, i);
            emit(&o, text_of(d, start, i), row, col, row, i - base);
            add_class(&o, q_number);
            continue;
        } else {
            i++;
            if (c == '(' || c == '[' || c == '{') {
                if (depth >= 200) {
                    syntax("too many nested parentheses");
                }
                stack[depth++] = c == '(' ? ')' : c + 2;
            } else if (c == ')' || c == ']' || c == '}') {
                if (!depth || stack[--depth] != c) {
                    syntax("unmatched closing bracket");
                }
            } else if (c == '.' && d[i] == '.' && d[i + 1] == '.') {
                i += 2;
            } else if (d[i] == '=' && any(c, "-:=!<>*/+@%&|^")) {
                i++;
            } else if (d[i] == c && any(c, "*/<>")) {
                i += d[i + 1] == '=' ? 2 : 1;
            } else if (c == '-' && d[i] == '>') {
                i++;
            }
            mp_obj_t text = text_of(d, start, i);
            if (!depth && (c == ':' || d[i - 1] == '=')) {
                bool compare = i - start == 2 && d[start + 1] == '='
                    && (c == '=' || c == '!' || c == '<' || c == '>');
                if (!compare) {
                    assigned = true;
                }
            }
            emit(&o, text, row, col, row, i - base);
            add_class(&o, text);
            continue;
        }
        // A string token; it may span lines.
        const uint8_t *nl = NULL;
        for (const uint8_t *p = d + i; p > d + start;) {
            if (*--p == '\n') {
                nl = p;
                break;
            }
        }
        if (nl != NULL) {
            for (const uint8_t *p = d + start; p <= nl; p++) {
                line += *p == '\n';
            }
            base = nl - d + 1;
        }
        emit(&o, text_of(d, start, i), row, col, line, i - base);
    }
    if (depth) {
        syntax("unclosed bracket");
    }
    mp_int_t end = size - base;
    if (!logical_start) {
        if (assigned) {
            mp_obj_set_store(assigns, MP_OBJ_NEW_SMALL_INT(((mp_obj_list_t *)MP_OBJ_TO_PTR(o.tokens))->len));
        }
        emit(&o, q_newline, line, end, line, end);
        add_class(&o, q_newline);
    }
    for (size_t j = 1; j < levels; j++) {
        emit(&o, o.q_dedent, line, end, line, end);
        add_class(&o, o.q_dedent);
    }
    emit(&o, q_empty, line, end, line, end);
    add_class(&o, q_empty);
    m_del(uint8_t, data, len + 3);
    return o.tokens;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(vis_tokens_tokenize_obj, 8, 8, vis_tokens_tokenize);

static const mp_rom_map_elem_t vis_tokens_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis_tokens) },
    { MP_ROM_QSTR(MP_QSTR_tokenize), MP_ROM_PTR(&vis_tokens_tokenize_obj) },
};
static MP_DEFINE_CONST_DICT(vis_tokens_globals, vis_tokens_globals_table);

const mp_obj_module_t vis_tokens_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&vis_tokens_globals,
};

MP_REGISTER_MODULE(MP_QSTR__vis_tokens, vis_tokens_module);
