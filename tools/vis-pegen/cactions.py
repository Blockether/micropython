"""C twins of the Actions helpers and of the string rule, for cparser.py.

`NATIVE` maps an Actions method to C; CACTIONS holds the C functions. The
strings rule follows Actions._strings and _FString in extmod/vis/ast_expressions.py
call for call, so both parsers place nodes and raise errors the same way.
"""

# Objects in ast_parser._OBJECTS that the C runtime uses, by index (the O_ names).
FIXED = (
    "_A.Name",
    "_A.Constant",
    "_Load",
    "_number",
    "_A.Tuple",
    "_A.List",
    "_A.Subscript",
    "_A.Attribute",
    "_A.Starred",
    "_A.arguments",
    "_A.Call",
    "_A.Module",
    "_A.alias",
    "_A.ImportFrom",
    "_A.JoinedStr",
    "_A.FormattedValue",
    "_DUMMY",
    "_decode",
    "_tokenize",
    "KEYWORDS",
    "Parser.named",
)

# Fields of the nodes that CACTIONS builds, checked against generate.FIELDS.
FIELDS = {
    "Name": ["id", "ctx"],
    "Constant": ["value", "kind"],
    "Tuple": ["elts", "ctx"],
    "List": ["elts", "ctx"],
    "Subscript": ["value", "slice", "ctx"],
    "Attribute": ["value", "attr", "ctx"],
    "Starred": ["value", "ctx"],
    "arguments": [
        "posonlyargs",
        "args",
        "vararg",
        "kwonlyargs",
        "kw_defaults",
        "kwarg",
        "defaults",
    ],
    "Call": ["func", "args", "keywords"],
    "Module": ["body", "type_ignores"],
    "alias": ["name", "asname"],
    "ImportFrom": ["module", "names", "level"],
    "JoinedStr": ["values"],
    "FormattedValue": ["value", "conversion", "format_spec"],
}

# Actions method: (argument count, C format). {0}, {1}... are the C arguments;
# {start} is the start of the alternative.
NATIVE = {
    "singleton_seq": (1, "singleton_seq({0})"),
    "seq_insert_in_front": (2, "seq_insert_in_front({0}, {1})"),
    "seq_append_to_end": (2, "seq_append_to_end({0}, {1})"),
    "cmpop_expr_pair": (2, "pair({0}, {1})"),
    "key_value_pair": (2, "pair({0}, {1})"),
    "key_pattern_pair": (2, "pair({0}, {1})"),
    "slash_with_default": (2, "pair({0}, {1})"),
    "keyword_or_starred": (2, "pair({0}, {1})"),
    "name_default_pair": (3, "pair({0}, {1})"),
    "star_etc": (3, "triple({0}, {1}, {2})"),
    "augoperator": (1, "{0}"),
    "add_type_comment_to_arg": (2, "{0}"),
    "interactive_exit": (0, "mp_const_none"),
    "dummy_name": (0, "OBJ(O_DUMMY)"),
    "seq_extract_starred_exprs": (1, "flagged({0}, false)"),
    "seq_delete_starred_exprs": (1, "flagged({0}, true)"),
    "get_cmpops": (1, "column({0}, 0)"),
    "get_keys": (1, "column({0}, 0)"),
    "get_pattern_keys": (1, "column({0}, 0)"),
    "get_exprs": (1, "column({0}, 1)"),
    "get_values": (1, "column({0}, 1)"),
    "get_patterns": (1, "column({0}, 1)"),
    "map_names_to_ids": (1, "ids({0})"),
    "seq_count_dots": (1, "count_dots(p, {0})"),
    "set_expr_context": (2, "set_ctx(p, {0}, {1})"),
    "join_sequences": (2, "cat({0}, {1})"),
    "seq_flatten": (1, "flatten({0})"),
    "join_names_with_dot": (2, "dotted(p, {0}, {1})"),
    "empty_arguments": (0, "empty_arguments(p)"),
    "make_arguments": (5, "make_arguments(p, {0}, {1}, {2}, {3}, {4})"),
    "collect_call_seqs": (3, "collect_call_seqs(p, {0}, {1}, {start})"),
    "make_module": (1, "make_module(p, {0})"),
    "ensure_real": (1, "ensure(p, {0}, false)"),
    "ensure_imaginary": (1, "ensure(p, {0}, true)"),
    "class_def_decorators": (2, "decorate({0}, {1})"),
    "function_def_decorators": (2, "decorate({0}, {1})"),
    "alias_for_star": (1, "alias_for_star(p, {start})"),
    "checked_future_import": (4, "import_from(p, {0}, {1}, {2}, {start})"),
}

CACTIONS = r"""enum {
    O_NAME, O_CONSTANT, O_LOAD, O_NUMBER, O_TUPLE, O_LIST, O_SUBSCRIPT, O_ATTRIBUTE,
    O_STARRED, O_ARGUMENTS, O_CALL, O_MODULE, O_ALIAS, O_IMPORTFROM, O_JOINEDSTR,
    O_FORMATTEDVALUE, O_DUMMY, O_DECODE, O_TOKENIZE, O_KEYWORDS, O_NAMED,
};

// The Actions helpers of ast_expressions.py.

#define IS(o, i) (mp_obj_get_type(o) == MP_OBJ_TO_PTR(OBJ(i)))
#define NEW_LIST() mp_obj_new_list(0, NULL)

static mp_obj_t pair(mp_obj_t a, mp_obj_t b) {
    mp_obj_t t[2] = {a, b};
    return mp_obj_new_tuple(2, t);
}

static mp_obj_t triple(mp_obj_t a, mp_obj_t b, mp_obj_t c) {
    mp_obj_t t[3] = {a, b, c};
    return mp_obj_new_tuple(3, t);
}

// The items of `seq or ()`.
static size_t seq_items(mp_obj_t seq, mp_obj_t **items) {
    size_t n = 0;
    *items = NULL;
    if (seq != mp_const_none) {
        mp_obj_get_array(seq, &n, items);
    }
    return n;
}

static mp_obj_t item(mp_obj_t seq, size_t i) {
    size_t n;
    mp_obj_t *xs;
    mp_obj_get_array(seq, &n, &xs);
    return xs[i];
}

// [x[i] for x in seq or ()]
static mp_obj_t column(mp_obj_t seq, size_t i) {
    mp_obj_t *xs;
    size_t n = seq_items(seq, &xs);
    mp_obj_t out = NEW_LIST();
    for (size_t j = 0; j < n; j++) {
        mp_obj_list_append(out, item(xs[j], i));
    }
    return out;
}

// [x[0] for x in seq or () if bool(x[1]) == keep]
static mp_obj_t flagged(mp_obj_t seq, bool keep) {
    mp_obj_t *xs;
    size_t n = seq_items(seq, &xs);
    mp_obj_t out = NEW_LIST();
    for (size_t j = 0; j < n; j++) {
        if (mp_obj_is_true(item(xs[j], 1)) == keep) {
            mp_obj_list_append(out, item(xs[j], 0));
        }
    }
    return out;
}

static mp_obj_t ids(mp_obj_t seq) {
    mp_obj_t *xs;
    size_t n = seq_items(seq, &xs);
    mp_obj_t out = NEW_LIST();
    for (size_t j = 0; j < n; j++) {
        mp_obj_list_append(out, mp_load_attr(xs[j], MP_QSTR_id));
    }
    return out;
}

static mp_obj_t count_dots(P *p, mp_obj_t seq) {
    mp_obj_t *xs;
    size_t n = seq_items(seq, &xs);
    mp_int_t dots = 0;
    for (size_t j = 0; j < n; j++) {
        size_t len;
        mp_obj_str_get_data(p->texts[MP_OBJ_SMALL_INT_VALUE(xs[j])], &len);
        dots += len;
    }
    return MP_OBJ_NEW_SMALL_INT(dots);
}

// (x or []) + (y or [])
static mp_obj_t cat(mp_obj_t x, mp_obj_t y) {
    return mp_binary_op(MP_BINARY_OP_ADD, or_list(x), or_list(y));
}

static mp_obj_t flatten(mp_obj_t seqs) {
    mp_obj_t *xs;
    size_t n = seq_items(seqs, &xs);
    mp_obj_t out = NEW_LIST();
    for (size_t j = 0; j < n; j++) {
        mp_obj_t *ys;
        size_t m = seq_items(xs[j], &ys);
        for (size_t k = 0; k < m; k++) {
            mp_obj_list_append(out, ys[k]);
        }
    }
    return out;
}

static void copy_location(mp_obj_t to, mp_obj_t from_start, mp_obj_t from_end) {
    put(to, MP_QSTR_lineno, mp_load_attr(from_start, MP_QSTR_lineno));
    put(to, MP_QSTR_col_offset, mp_load_attr(from_start, MP_QSTR_col_offset));
    put(to, MP_QSTR_end_lineno, mp_load_attr(from_end, MP_QSTR_end_lineno));
    put(to, MP_QSTR_end_col_offset, mp_load_attr(from_end, MP_QSTR_end_col_offset));
}

static mp_obj_t name_node(P *p, mp_obj_t id, mp_obj_t ctx) {
    return node(p, OBJ(O_NAME), 2, (const qstr[]){MP_QSTR_id, MP_QSTR_ctx}, (mp_obj_t[]){id, ctx});
}

static mp_obj_t dotted(P *p, mp_obj_t first, mp_obj_t second) {
    size_t a, b;
    const char *s = mp_obj_str_get_data(mp_load_attr(first, MP_QSTR_id), &a);
    const char *t = mp_obj_str_get_data(mp_load_attr(second, MP_QSTR_id), &b);
    vstr_t v;
    vstr_init(&v, a + b + 1);
    vstr_add_strn(&v, s, a);
    vstr_add_byte(&v, '.');
    vstr_add_strn(&v, t, b);
    mp_obj_t o = name_node(p, mp_obj_new_str_from_vstr(&v), OBJ(O_LOAD));
    copy_location(o, first, second);
    return o;
}

// Copy, never mutate: memoized nodes can be shared by other alternatives.
static mp_obj_t set_ctx(P *p, mp_obj_t n, mp_obj_t ctx) {
    MP_STACK_CHECK();
    mp_obj_t o;
    if (IS(n, O_NAME)) {
        o = name_node(p, mp_load_attr(n, MP_QSTR_id), ctx);
    } else if (IS(n, O_TUPLE) || IS(n, O_LIST)) {
        mp_obj_t *xs;
        size_t len = seq_items(mp_load_attr(n, MP_QSTR_elts), &xs);
        mp_obj_t elts = NEW_LIST();
        for (size_t j = 0; j < len; j++) {
            mp_obj_list_append(elts, set_ctx(p, xs[j], ctx));
        }
        o = node(p, MP_OBJ_FROM_PTR(mp_obj_get_type(n)), 2, (const qstr[]){MP_QSTR_elts, MP_QSTR_ctx},
            (mp_obj_t[]){elts, ctx});
    } else if (IS(n, O_SUBSCRIPT)) {
        o = node(p, OBJ(O_SUBSCRIPT), 3, (const qstr[]){MP_QSTR_value, MP_QSTR_slice, MP_QSTR_ctx},
            (mp_obj_t[]){mp_load_attr(n, MP_QSTR_value), mp_load_attr(n, MP_QSTR_slice), ctx});
    } else if (IS(n, O_ATTRIBUTE)) {
        o = node(p, OBJ(O_ATTRIBUTE), 3, (const qstr[]){MP_QSTR_value, MP_QSTR_attr, MP_QSTR_ctx},
            (mp_obj_t[]){mp_load_attr(n, MP_QSTR_value), mp_load_attr(n, MP_QSTR_attr), ctx});
    } else if (IS(n, O_STARRED)) {
        mp_obj_t value = set_ctx(p, mp_load_attr(n, MP_QSTR_value), ctx);
        o = node(p, OBJ(O_STARRED), 2, (const qstr[]){MP_QSTR_value, MP_QSTR_ctx},
            (mp_obj_t[]){value, ctx});
    } else {
        return n;
    }
    copy_location(o, n, n);
    return o;
}

static const qstr arguments_fields[] = {
    MP_QSTR_posonlyargs, MP_QSTR_args, MP_QSTR_vararg, MP_QSTR_kwonlyargs,
    MP_QSTR_kw_defaults, MP_QSTR_kwarg, MP_QSTR_defaults,
};

static mp_obj_t empty_arguments(P *p) {
    return node(p, OBJ(O_ARGUMENTS), 7, arguments_fields, (mp_obj_t[]){
        NEW_LIST(), NEW_LIST(), mp_const_none, NEW_LIST(), NEW_LIST(), mp_const_none, NEW_LIST(),
    });
}

static mp_obj_t make_arguments(P *p, mp_obj_t slash_plain, mp_obj_t slash_default,
    mp_obj_t plain, mp_obj_t defaults, mp_obj_t star) {
    mp_obj_t posonly;
    bool slash = mp_obj_is_true(slash_default);
    if (mp_obj_is_true(slash_plain)) {
        posonly = slash_plain;
    } else if (slash) {
        posonly = cat(item(slash_default, 0), column(item(slash_default, 1), 0));
    } else {
        posonly = NEW_LIST();
    }
    mp_obj_t args = cat(plain, column(defaults, 0));
    mp_obj_t values = column(defaults, 1);
    if (slash) {
        values = cat(column(item(slash_default, 1), 1), values);
    }
    mp_obj_t vararg = mp_const_none, kwarg = mp_const_none;
    mp_obj_t kwonly, kw_defaults;
    if (mp_obj_is_true(star)) {
        vararg = item(star, 0);
        kwonly = column(item(star, 1), 0);
        kw_defaults = column(item(star, 1), 1);
        kwarg = item(star, 2);
    } else {
        kwonly = NEW_LIST();
        kw_defaults = NEW_LIST();
    }
    return node(p, OBJ(O_ARGUMENTS), 7, arguments_fields,
        (mp_obj_t[]){posonly, args, vararg, kwonly, kw_defaults, kwarg, values});
}

static mp_obj_t collect_call_seqs(P *p, mp_obj_t args, mp_obj_t kwargs, int start) {
    mp_obj_t a, k;
    if (kwargs == mp_const_none) {
        a = args;
        k = NEW_LIST();
    } else {
        a = mp_binary_op(MP_BINARY_OP_ADD, args, flagged(kwargs, false));
        k = flagged(kwargs, true);
    }
    mp_obj_t o = node(p, OBJ(O_CALL), 3, (const qstr[]){MP_QSTR_func, MP_QSTR_args, MP_QSTR_keywords},
        (mp_obj_t[]){OBJ(O_DUMMY), a, k});
    return at(p, o, start);
}

static mp_obj_t make_module(P *p, mp_obj_t body) {
    return node(p, OBJ(O_MODULE), 2, (const qstr[]){MP_QSTR_body, MP_QSTR_type_ignores},
        (mp_obj_t[]){or_list(body), NEW_LIST()});
}

static mp_obj_t ensure(P *p, mp_obj_t n, bool imaginary) {
    (void)p;
    #if MICROPY_PY_BUILTINS_COMPLEX
    bool complex = mp_obj_is_type(mp_load_attr(n, MP_QSTR_value), &mp_type_complex);
    #else
    bool complex = false;
    #endif
    if (complex != imaginary) {
        syntax_error(imaginary ? "imaginary number required in complex literal"
            : "real number required in complex literal");
    }
    return n;
}

static mp_obj_t decorate(mp_obj_t decorators, mp_obj_t n) {
    put(n, MP_QSTR_decorator_list, decorators);
    return n;
}

static mp_obj_t alias_for_star(P *p, int start) {
    mp_obj_t o = node(p, OBJ(O_ALIAS), 2, (const qstr[]){MP_QSTR_name, MP_QSTR_asname},
        (mp_obj_t[]){mp_obj_new_str("*", 1), mp_const_none});
    return at(p, o, start);
}

static mp_obj_t import_from(P *p, mp_obj_t module, mp_obj_t names, mp_obj_t level, int start) {
    mp_obj_t o = node(p, OBJ(O_IMPORTFROM), 3, (const qstr[]){MP_QSTR_module, MP_QSTR_names, MP_QSTR_level},
        (mp_obj_t[]){module, names, level});
    return at(p, o, start);
}

static mp_obj_t raise_error(const char *msg) {
    syntax_error(msg);
}

// string_parser.c: Actions._strings and _FString of ast_expressions.py.

static mp_obj_t constant(P *p, mp_obj_t value, mp_obj_t kind) {
    return node(p, OBJ(O_CONSTANT), 2, (const qstr[]){MP_QSTR_value, MP_QSTR_kind}, (mp_obj_t[]){value, kind});
}

static void place(mp_obj_t o, mp_int_t line, mp_int_t col, mp_int_t end_line, mp_int_t end_col) {
    put(o, MP_QSTR_lineno, MP_OBJ_NEW_SMALL_INT(line));
    put(o, MP_QSTR_col_offset, MP_OBJ_NEW_SMALL_INT(col));
    put(o, MP_QSTR_end_lineno, MP_OBJ_NEW_SMALL_INT(end_line));
    put(o, MP_QSTR_end_col_offset, MP_OBJ_NEW_SMALL_INT(end_col));
}

static mp_obj_t decode(P *p, const byte *s, size_t n, bool raw, bool binary) {
    if (binary) {
        for (size_t i = 0; i < n; i++) {
            if (s[i] > 127) {
                syntax_error("non-ASCII bytes literal");
            }
        }
    }
    if (raw || memchr(s, '\\', n) == NULL) {
        return binary ? mp_obj_new_bytes(s, n) : mp_obj_new_str((const char *)s, n);
    }
    mp_obj_t args[3] = {mp_obj_new_str((const char *)s, n), mp_obj_new_bool(raw), mp_obj_new_bool(binary)};
    return mp_call_function_n_kw(OBJ(O_DECODE), 3, 0, args);
}

static mp_int_t find_byte(const byte *d, size_t i, size_t end, byte c) {
    if (i >= end) {
        return -1;
    }
    const byte *f = memchr(d + i, c, end - i);
    return f == NULL ? -1 : f - d;
}

// ast_tokens._string and _field, on data with three NUL bytes after size.
static size_t skip_string(const byte *d, size_t i, size_t size, bool formatted);

// Whether the quote at i opens a formatted string: data[lo:i].lower() ends
// with f or is fr.
static bool formatted_at(const byte *d, size_t lo, size_t i) {
    if (i <= lo) {
        return false;
    }
    if ((d[i - 1] | 32) == 'f') {
        return true;
    }
    return i - lo >= 2 && (d[i - 2] | 32) == 'f' && (d[i - 1] | 32) == 'r';
}

static size_t skip_field(const byte *d, size_t i, size_t size, byte q, size_t width) {
    mp_int_t depth = 0;
    while (i < size) {
        byte c = d[i];
        if (c == '\'' || c == '"') {
            i = skip_string(d, i, size, formatted_at(d, i >= 2 ? i - 2 : i, i));
            continue;
        }
        if (c == '#') {
            mp_int_t nl = find_byte(d, i, size + 3, '\n');
            if (nl < 0) {
                break;
            }
            i = nl;
        } else if (c == '(' || c == '[' || c == '{') {
            depth++;
        } else if (c == ')' || c == ']' || c == '}') {
            if (!depth && c == '}') {
                return i + 1;
            }
            depth--;
        } else if (c == ':' && !depth) {
            i++;
            while (i < size) {
                if (d[i] == '}') {
                    return i + 1;
                }
                if (d[i] == q) {
                    size_t j = 1;
                    while (j < width && d[i + j] == q) {
                        j++;
                    }
                    if (j == width) {
                        syntax_error("unterminated f-string");
                    }
                }
                if (d[i] == '\\' && (d[i + 1] == '\\' || d[i + 1] == q)) {
                    i += 2;
                } else if (d[i] == '{') {
                    i = skip_field(d, i + 1, size, q, width);
                } else {
                    i++;
                }
            }
            break;
        }
        i++;
    }
    syntax_error("unclosed f-string field");
}

static size_t skip_string(const byte *d, size_t i, size_t size, bool formatted) {
    byte quote = d[i];
    bool triple = quote == d[i + 1] && d[i + 1] == d[i + 2];
    size_t width = triple ? 3 : 1;
    i += width;
    if (!formatted) {
        // data.find(delimiter, i): the sentinels never match a quote.
        size_t end = i;
        while (end < size) {
            if (d[end] == quote && (!triple || (d[end + 1] == quote && d[end + 2] == quote))) {
                break;
            }
            end++;
        }
        if (end < size && find_byte(d, i, end, '\\') < 0 && (triple || find_byte(d, i, end, '\n') < 0)) {
            return end + width;
        }
    }
    while (i < size) {
        if (d[i] == quote) {
            if (!triple) {
                return i + 1;
            }
            if (d[i + 1] == quote && d[i + 2] == quote) {
                return i + 3;
            }
        } else if (formatted && d[i] == '{') {
            if (d[i + 1] == '{') {
                i += 2;
            } else {
                i = skip_field(d, i + 1, size, quote, width);
            }
            continue;
        } else if (d[i] == '\\' && !(formatted && d[i + 1] == '{')) {
            i++;
        } else if (d[i] == '\n' && !triple) {
            break;
        }
        i++;
    }
    syntax_error("unterminated string literal");
}

typedef struct {
    P *p;
    const byte *d;
    size_t size;
    bool raw;
    bool triple;
    mp_int_t line;
    mp_int_t col;
    size_t offset;
    size_t pos;
    size_t bang;
} fstr_t;

// _FString.location: fields and text are read in source order.
static void location(fstr_t *f, size_t offset, mp_int_t *line, mp_int_t *col) {
    size_t start = f->offset;
    f->offset = offset;
    if (offset > start) {
        mp_int_t nl = -1;
        mp_int_t lines = 0;
        for (size_t i = start; i < offset; i++) {
            if (f->d[i] == '\n') {
                nl = i;
                lines++;
            }
        }
        if (nl < 0) {
            f->col += offset - start;
        } else {
            f->line += lines;
            f->col = offset - nl - 1;
        }
    }
    *line = f->line;
    *col = f->col;
}

static mp_obj_t fmark(fstr_t *f, mp_obj_t o, mp_int_t line, mp_int_t col, size_t end) {
    mp_int_t end_line, end_col;
    location(f, end, &end_line, &end_col);
    place(o, line, col, end_line, end_col);
    return o;
}

static mp_obj_t literal(fstr_t *f, size_t start, size_t stop) {
    return decode(f->p, f->d + start, stop - start, f->raw, false);
}

// _joined: fold adjacent constants, then drop empty ones.
static mp_obj_t joined(P *p, mp_obj_t parts) {
    size_t n;
    mp_obj_t *xs;
    mp_obj_get_array(parts, &n, &xs);
    mp_obj_t out = NEW_LIST();
    size_t i = 0;
    while (i < n) {
        mp_obj_t o = xs[i++];
        if (IS(o, O_CONSTANT)) {
            size_t start = i - 1;
            while (i < n && IS(xs[i], O_CONSTANT)) {
                i++;
            }
            if (i > start + 1) {
                vstr_t v;
                vstr_init(&v, 16);
                for (size_t j = start; j < i; j++) {
                    size_t len;
                    const char *s = mp_obj_str_get_data(mp_load_attr(xs[j], MP_QSTR_value), &len);
                    vstr_add_strn(&v, s, len);
                }
                put(o, MP_QSTR_value, mp_obj_new_str_from_vstr(&v));
                put(o, MP_QSTR_end_lineno, mp_load_attr(xs[i - 1], MP_QSTR_end_lineno));
                put(o, MP_QSTR_end_col_offset, mp_load_attr(xs[i - 1], MP_QSTR_end_col_offset));
            }
            if (!mp_obj_is_true(mp_load_attr(o, MP_QSTR_value))) {
                continue;
            }
        }
        mp_obj_list_append(out, o);
    }
    return out;
}

static mp_obj_t joined_str(P *p, mp_obj_t values) {
    return node(p, OBJ(O_JOINEDSTR), 1, (const qstr[]){MP_QSTR_values}, &values);
}

static MP_NORETURN void missing_brace(void) {
    syntax_error("missing '}' in f-string");
}

static size_t separator(fstr_t *f, size_t i) {
    const byte *d = f->d;
    f->bang = 0;
    mp_int_t depth = 0;
    while (i < f->size) {
        byte c = d[i];
        if (c == '\'' || c == '"') {
            i = skip_string(d, i, f->size, formatted_at(d, i >= 2 ? i - 2 : 0, i));
            continue;
        }
        if (c == '#') {
            mp_int_t nl = find_byte(d, i, f->size + 3, '\n');
            if (nl < 0) {
                break;
            }
            i = nl;
            continue;
        }
        if (c == '!' || c == '=' || c == '<' || c == '>') {
            if (d[i + 1] == '=') {
                // CPython 3.12 remembers the last field-level bang for debug text.
                if (!depth && c == '!') {
                    f->bang = i;
                }
                i += 2;
                continue;
            }
            if (!depth && c != '<' && c != '>') {
                return i;
            }
            i++;
            continue;
        }
        if (!depth && (c == '}' || c == ':')) {
            return i;
        }
        if (c == '(' || c == '[' || c == '{') {
            depth++;
        } else if (c == ')' || c == ']' || c == '}') {
            if (!depth) {
                syntax_error("unmatched closing bracket in f-string");
            }
            depth--;
        }
        i++;
    }
    missing_brace();
}

static size_t skip_space(fstr_t *f, size_t i) {
    const byte *d = f->d;
    for (;;) {
        byte c = d[i];
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '\f') {
            i++;
        } else if (c == '#') {
            mp_int_t nl = find_byte(d, i, f->size + 3, '\n');
            if (nl < 0) {
                missing_brace();
            }
            i = nl;
        } else if (c == '\\' && d[i + 1] == '\n') {
            i += 2;
        } else {
            return i;
        }
    }
}

// An ASCII identifier that is not a keyword, as the whole field text.
static mp_obj_t plain_name(P *p, const byte *d, size_t start, size_t end) {
    if (start >= end || !(unichar_isalpha(d[start]) || d[start] == '_')) {
        return MP_OBJ_NULL;
    }
    for (size_t i = start; i < end; i++) {
        if (!(unichar_isalnum(d[i]) || d[i] == '_')) {
            return MP_OBJ_NULL;
        }
    }
    mp_obj_t text = mp_obj_new_str((const char *)d + start, end - start);
    if (mp_obj_is_true(mp_binary_op(MP_BINARY_OP_CONTAINS, OBJ(O_KEYWORDS), text))) {
        return MP_OBJ_NULL;
    }
    return name_node(p, text, OBJ(O_LOAD));
}

static mp_obj_t fparts(fstr_t *f, int depth);
static mp_obj_t r_star_expressions(P *p);
static mp_obj_t r_yield_expr(P *p);

static bool text_is(mp_obj_t text, const char *s) {
    size_t len;
    const char *t = mp_obj_str_get_data(text, &len);
    return len == strlen(s) && memcmp(t, s, len) == 0;
}

// ast_expressions._field_expr: one field in parentheses, which allow line
// breaks and indentation. Parses the tokens of the field without a Parser.
static mp_obj_t field_expr(P *p, mp_obj_t source, mp_int_t row, mp_int_t col) {
    mp_obj_t names = mp_obj_new_dict(0);
    mp_obj_t classes = NEW_LIST();
    mp_obj_t assigns = mp_obj_new_set(0, NULL);
    mp_obj_t args[7] = {
        source, names, classes, OBJ(O_NAMED), MP_OBJ_NEW_SMALL_INT(row), MP_OBJ_NEW_SMALL_INT(col), assigns,
    };
    mp_obj_t tokens = mp_call_function_n_kw(OBJ(O_TOKENIZE), 7, 0, args);
    size_t n, nc;
    mp_obj_t *toks, *cls;
    mp_obj_get_array(tokens, &n, &toks);
    mp_obj_get_array(classes, &nc, &cls);
    mp_obj_t *texts = m_new(mp_obj_t, n + 1);
    byte *k = m_new(byte, n + 2);
    for (size_t i = 0; i < n; i++) {
        size_t m;
        mp_obj_t *t;
        mp_obj_get_array(toks[i], &m, &t);
        texts[i] = t[0];
        k[i] = kind_of(cls[i]);
    }
    texts[n] = MP_OBJ_NEW_QSTR(MP_QSTR_);
    k[n] = k[n + 1] = K_END;
    P q = *p;
    q.self = MP_OBJ_NULL;
    q.toks = toks;
    q.texts = texts;
    q.names = mp_obj_is_true(names) ? mp_obj_dict_get_map(names) : NULL;
    q.assigns = assigns;
    q.k = k;
    q.leaf = m_new0(mp_obj_t, n + 2);
    q.head = m_new(int, n + 2);
    memset(q.head, 0xff, (n + 2) * sizeof(int));
    q.cap = 16;
    q.used = 0;
    q.pool = m_new(memo_t, q.cap);
    q.pos = 1;
    q.pp_m = -1;
    q.pp_end = 0;
    q.pp_v = mp_const_none;
    mp_obj_t value = mp_const_none;
    if (n > 1 && text_is(texts[0], "(")) {
        if (text_is(cls[1], "yield")) {
            value = r_yield_expr(&q);
        }
        if (value == mp_const_none) {
            q.pos = 1;
            value = r_star_expressions(&q);
        }
    }
    if (value == mp_const_none || !text_is(texts[q.pos], ")")) {
        syntax_error("invalid syntax");
    }
    m_del(mp_obj_t, q.leaf, n + 2);
    m_del(int, q.head, n + 2);
    m_del(memo_t, q.pool, q.cap);
    m_del(mp_obj_t, texts, n + 1);
    m_del(byte, k, n + 2);
    return value;
}

static void field(fstr_t *f, mp_obj_t result, int depth) {
    P *p = f->p;
    const byte *d = f->d;
    mp_int_t row, col;
    location(f, f->pos, &row, &col);
    size_t start = f->pos + 1;
    size_t end = separator(f, start);
    mp_obj_t value = plain_name(p, d, start, end);
    if (value != MP_OBJ_NULL) {
        // A lone name needs no parser; it covers the field text exactly.
        put(value, MP_QSTR_lineno, MP_OBJ_NEW_SMALL_INT(row));
        put(value, MP_QSTR_end_lineno, MP_OBJ_NEW_SMALL_INT(row));
        put(value, MP_QSTR_col_offset, MP_OBJ_NEW_SMALL_INT(col + 1));
        put(value, MP_QSTR_end_col_offset, MP_OBJ_NEW_SMALL_INT(col + 1 + end - start));
    } else {
        vstr_t v;
        vstr_init(&v, end - start + 2);
        vstr_add_byte(&v, '(');
        vstr_add_strn(&v, (const char *)d + start, end - start);
        vstr_add_byte(&v, ')');
        value = field_expr(p, mp_obj_new_bytes_from_vstr(&v), row, col);
    }
    bool debug = d[end] == '=';
    if (debug) {
        end = skip_space(f, end + 1);
        size_t text_end = f->bang && d[end] == ':' ? f->bang : end;
        vstr_t v;
        vstr_init(&v, text_end - start);
        bool comment = false;
        for (size_t i = start; i < text_end; i++) {
            if (d[i] == '\n') {
                comment = false;
            } else if (d[i] == '#') {
                comment = true;
            }
            if (!comment) {
                vstr_add_byte(&v, d[i]);
            }
        }
        mp_int_t line, c;
        location(f, start, &line, &c);
        mp_obj_t text = constant(p, mp_obj_new_str_from_vstr(&v), mp_const_none);
        mp_obj_list_append(result, fmark(f, text, line, c, end));
    }
    mp_int_t conversion = -1;
    if (d[end] == '!') {
        byte k = d[end + 1];
        if (k != 's' && k != 'r' && k != 'a') {
            syntax_error("invalid f-string conversion");
        }
        conversion = k;
        end = skip_space(f, end + 2);
    }
    mp_obj_t spec = mp_const_none;
    f->pos = end + 1;
    if (d[end] == ':') {
        mp_int_t line, c;
        location(f, end, &line, &c);
        mp_obj_t parts = fparts(f, depth + 1);
        size_t stop = f->pos - (!f->triple && d[f->pos - 1] == '\n');
        spec = fmark(f, joined_str(p, parts), line, c, stop);
        f->pos++;
    } else if (d[end] != '}') {
        syntax_error("expected '}' in f-string");
    } else if (debug && conversion == -1) {
        conversion = 'r';
    }
    mp_obj_t o = node(p, OBJ(O_FORMATTEDVALUE), 3,
        (const qstr[]){MP_QSTR_value, MP_QSTR_conversion, MP_QSTR_format_spec},
        (mp_obj_t[]){value, MP_OBJ_NEW_SMALL_INT(conversion), spec});
    mp_obj_list_append(result, fmark(f, o, row, col, f->pos));
}

static mp_obj_t fparts(fstr_t *f, int depth) {
    P *p = f->p;
    const byte *d = f->d;
    mp_obj_t result = NEW_LIST();
    size_t start = f->pos;
    while (f->pos < f->size) {
        // Jump to the next brace; literal text never needs a closer look.
        size_t i = f->pos;
        while (i < f->size && d[i] != '{' && d[i] != '}') {
            i++;
        }
        if (i == f->size) {
            f->pos = f->size;
            break;
        }
        f->pos = i;
        byte c = d[i];
        size_t stop = i;
        if (depth && !f->triple && c == '}' && stop > 0 && d[stop - 1] == '\n') {
            stop--;
        }
        mp_obj_t text = literal(f, start, stop);
        mp_int_t line, col;
        if (!depth && d[f->pos + 1] == c) {
            f->pos += 2;
            text = mp_binary_op(MP_BINARY_OP_ADD, text, mp_obj_new_str((const char *)&c, 1));
            location(f, start, &line, &col);
            mp_obj_list_append(result, fmark(f, constant(p, text, mp_const_none), line, col, f->pos));
        } else {
            if (mp_obj_is_true(text)) {
                location(f, start, &line, &col);
                mp_obj_list_append(result, fmark(f, constant(p, text, mp_const_none), line, col, stop));
            }
            if (c == '}') {
                if (depth) {
                    return joined(p, result);
                }
                syntax_error("single '}' in f-string");
            }
            if (depth >= 3) {
                syntax_error("f-string: expressions nested too deeply");
            }
            field(f, result, depth);
        }
        start = f->pos;
    }
    if (depth) {
        missing_brace();
    }
    if (start < f->pos) {
        mp_obj_t text = literal(f, start, f->pos);
        mp_int_t line, col;
        location(f, start, &line, &col);
        mp_obj_list_append(result, fmark(f, constant(p, text, mp_const_none), line, col, f->pos));
    }
    return joined(p, result);
}

// Actions._strings: adjacent literals form one node.
static mp_obj_t strings_body(P *p) {
    mp_obj_t parts = NEW_LIST();
    bool formatted = false;
    mp_obj_t kind = mp_const_none;
    int binary = -1;
    while (p->k[p->pos] == K_STRING || p->k[p->pos] == K_FSTRING) {
        size_t len;
        const byte *s = (const byte *)mp_obj_str_get_data(p->texts[p->pos], &len);
        size_t q = 0;
        while (q < 3 && q < len && s[q] != '\'' && s[q] != '"') {
            q++;
        }
        bool b = false, r = false, fs = false;
        for (size_t j = 0; j < q; j++) {
            byte c = s[j] | 32;
            b |= c == 'b';
            r |= c == 'r';
            fs |= c == 'f';
        }
        if (binary < 0) {
            binary = b;
        } else if (binary != b) {
            syntax_error("cannot mix bytes and nonbytes literals");
        }
        size_t width = len >= q + 3 && s[q + 1] == s[q] && s[q + 2] == s[q] ? 3 : 1;
        const byte *body = s + q + width;
        size_t size = len - q - 2 * width;
        if (fs) {
            formatted = true;
            mp_obj_t *tok;
            size_t n;
            mp_obj_get_array(p->toks[p->pos], &n, &tok);
            byte *data = m_new(byte, size + 3);
            memcpy(data, body, size);
            data[size] = data[size + 1] = data[size + 2] = 0;
            fstr_t f = {
                .p = p, .d = data, .size = size, .raw = r, .triple = width == 3,
                .line = MP_OBJ_SMALL_INT_VALUE(tok[1]),
                .col = MP_OBJ_SMALL_INT_VALUE(tok[2]) + q + width,
                .offset = 0, .pos = 0, .bang = 0,
            };
            mp_obj_t got = fparts(&f, 0);
            m_del(byte, data, size + 3);
            mp_obj_t *xs;
            size_t m = seq_items(got, &xs);
            for (size_t j = 0; j < m; j++) {
                mp_obj_list_append(parts, xs[j]);
            }
        } else {
            mp_obj_t value = decode(p, body, size, r, b);
            p->pos++;
            mp_obj_t part_kind = q == 1 && s[0] == 'u' ? MP_OBJ_NEW_QSTR(MP_QSTR_u) : mp_const_none;
            if (!formatted && !mp_obj_is_true(parts)) {
                kind = part_kind;
                if (p->k[p->pos] != K_STRING && p->k[p->pos] != K_FSTRING) {
                    return constant(p, value, kind);
                }
            }
            mp_obj_t o = constant(p, value, part_kind);
            locate(p, o, p->pos - 1, p->pos - 1);
            mp_obj_list_append(parts, o);
            continue;
        }
        p->pos++;
    }
    if (!formatted) {
        mp_obj_t *xs;
        size_t n = seq_items(parts, &xs);
        vstr_t v;
        vstr_init(&v, 16);
        for (size_t j = 0; j < n; j++) {
            mp_buffer_info_t buf;
            mp_get_buffer_raise(mp_load_attr(xs[j], MP_QSTR_value), &buf, MP_BUFFER_READ);
            vstr_add_strn(&v, buf.buf, buf.len);
        }
        mp_obj_t value = binary ? mp_obj_new_bytes_from_vstr(&v) : mp_obj_new_str_from_vstr(&v);
        return constant(p, value, kind);
    }
    return joined_str(p, joined(p, parts));
}

static mp_obj_t strings_rule(P *p) {
    int start = p->pos;
    if (p->k[start] != K_STRING && p->k[start] != K_FSTRING) {
        return mp_const_none;
    }
    mp_obj_t v;
    if (memo_get(p, start, STRINGS_MEMO, &v)) {
        return v;
    }
    v = strings_body(p);
    locate(p, v, start, p->pos - 1);
    memo_set(p, start, STRINGS_MEMO, v, p->pos);
    return v;
}
"""
