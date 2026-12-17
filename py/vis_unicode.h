// Vis identifier normalization. Only the lexer includes this file.
#include "py/vis_unicode_data.h"

// Each range starts at the code point in the high bits. The low ten bits
// encode XID (2 = start, 1 = continue only) and canonical combining class.
static uint32_t vis_property(uint32_t cp) {
    size_t lo = 0, hi = MP_ARRAY_SIZE(vis_properties);
    while (lo + 1 < hi) {
        size_t mid = (lo + hi) / 2;
        if ((vis_properties[mid] >> 10) <= cp) {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    return vis_properties[lo] & 0x3ff;
}

// Decode within the token bounds. Overlong encodings, surrogates and
// out-of-range values must not alias valid identifiers.
static uint32_t vis_decode(const byte **src, const byte *end) {
    uint32_t cp = *(*src)++;
    if (cp < 0x80) {
        return cp;
    }
    if (cp < 0xc2 || cp > 0xf4) {
        return 0;
    }
    unsigned n = cp < 0xe0 ? 1 : cp < 0xf0 ? 2 : 3;
    cp &= 0x3f >> n;
    for (unsigned i = 0; i < n; ++i) {
        if (*src == end || !UTF8_IS_CONT(**src)) {
            return 0;
        }
        cp = cp << 6 | (*(*src)++ & 0x3f);
    }
    if ((n == 2 && cp < 0x800) || (n == 3 && cp < 0x10000) || cp >= 0x110000) {
        return 0;
    }
    return cp; // Surrogates fail the XID check.
}

static void vis_append(vstr_t *buf, uint32_t cp) {
    uint32_t cls = cp < 0x300 ? 0 : vis_property(cp) & 0xff;
    *(uint32_t *)vstr_add_len(buf, sizeof(uint32_t)) = cls << 24 | cp;
}

static void vis_decompose(vstr_t *buf, uint32_t cp) {
    if (cp < 0x80) {
        vis_append(buf, cp);
        return;
    }
    // Hangul syllables decompose to leading, vowel and optional trailing Jamo.
    if (cp >= 0xac00 && cp <= 0xd7a3) {
        cp -= 0xac00;
        vis_append(buf, 0x1100 + cp / (21 * 28));
        vis_append(buf, 0x1161 + cp / 28 % 21);
        if (cp % 28) {
            vis_append(buf, 0x11a7 + cp % 28);
        }
        return;
    }
    size_t lo = 0, hi = MP_ARRAY_SIZE(vis_mappings);
    while (lo + 1 < hi) {
        size_t mid = (lo + hi) / 2;
        if ((vis_mappings[mid] >> 32) <= cp) {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    uint32_t mapping = (uint32_t)vis_mappings[lo];
    if (mapping < 0x110000) {
        vis_append(buf, (cp + mapping) % 0x110000);
    } else {
        const uint32_t *seq = vis_expansions + (mapping - 0x110000);
        for (size_t i = 1; i <= seq[0]; ++i) {
            vis_append(buf, seq[i]);
        }
    }
}

// Stable counting sort only for out-of-order runs. Avoid quadratic work
// on long runs of combining marks supplied by the source.
static void vis_sort_marks(uint32_t *marks, size_t n) {
    size_t *offset = m_new0(size_t, 256);
    uint32_t *tmp = m_new(uint32_t, n);
    for (size_t i = 0; i < n; ++i) {
        ++offset[marks[i] >> 24];
    }
    for (size_t i = 1; i < 256; ++i) {
        offset[i] += offset[i - 1];
    }
    for (size_t i = n; i > 0; --i) {
        uint32_t mark = marks[i - 1];
        tmp[--offset[mark >> 24]] = mark;
    }
    memcpy(marks, tmp, n * sizeof(uint32_t));
    m_del(uint32_t, tmp, n);
    m_del(size_t, offset, 256);
}

static uint32_t vis_pair(uint32_t a, uint32_t b) {
    if (a >= 0x1100 && a < 0x1113 && b >= 0x1161 && b < 0x1176) {
        return 0xac00 + ((a - 0x1100) * 21 + b - 0x1161) * 28;
    }
    if (a >= 0xac00 && a <= 0xd7a3 && (a - 0xac00) % 28 == 0 && b > 0x11a7 && b < 0x11c3) {
        return a + b - 0x11a7;
    }
    // Each entry holds three 21-bit code points: first, second, result.
    uint64_t key = (uint64_t)a << 21 | b;
    size_t lo = 0, hi = MP_ARRAY_SIZE(vis_pairs);
    while (lo < hi) {
        size_t mid = (lo + hi) / 2;
        uint64_t pair = vis_pairs[mid] >> 21;
        if (pair == key) {
            return vis_pairs[mid] & 0x1fffff;
        } else if (pair < key) {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    return 0;
}

static bool vis_normalize_name(vstr_t *name) {
    vstr_t buf;
    vstr_init(&buf, name->len);
    const byte *src = (const byte *)name->buf;
    const byte *end = src + name->len;
    while (src < end) {
        uint32_t cp = vis_decode(&src, end);
        if ((vis_property(cp) >> 8) < (buf.len ? 1u : 2u)) {
            vstr_clear(&buf);
            return false;
        }
        vis_decompose(&buf, cp);
    }

    uint32_t *chars = (uint32_t *)buf.buf;
    size_t n = buf.len / sizeof(uint32_t);
    for (size_t i = 0; i < n;) {
        size_t start = ++i;
        bool sorted = true;
        while (i < n && chars[i] >> 24) {
            if ((chars[i] >> 24) < (chars[i - 1] >> 24)) {
                sorted = false;
            }
            ++i;
        }
        if (!sorted) {
            vis_sort_marks(chars + start, i - start);
        }
    }

    // Compose in place. A retained mark blocks composition with later
    // marks of the same class. A consumed mark does not.
    size_t starter = 0, count = 0;
    uint32_t last = 0;
    for (size_t i = 0; i < n; ++i) {
        uint32_t cp = chars[i] & 0x1fffff;
        uint32_t cls = chars[i] >> 24;
        if (cp >= 0x300 && count && (!last || last < cls)) {
            uint32_t composed = vis_pair(chars[starter], cp);
            if (composed) {
                chars[starter] = composed;
                continue;
            }
        }
        if (!cls) {
            starter = count;
        }
        chars[count++] = cp;
        last = cls;
    }
    vstr_reset(name);
    for (size_t i = 0; i < count; ++i) {
        vstr_add_char(name, chars[i]);
    }
    vstr_clear(&buf);
    return count != 0;
}
