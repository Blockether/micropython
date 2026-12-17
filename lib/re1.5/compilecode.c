// Copyright 2014 Paul Sokolovsky.
// Use of this source code is governed by a BSD-style
// license that can be found in the LICENSE file.

#include "re1.5.h"

// Matches: DSWdsw
#define MATCH_NAMED_CLASS_CHAR(c) (((c) | 0x20) == 'd' || ((c) | 0x24) == 'w')

#define INSERT_CODE(at, num, pc) \
    ((code ? memmove(code + at + num, code + at, pc - at) : 0), pc += num)
#define REL(at, to) (to - at - 2)
#define EMIT(at, byte) (code ? (code[at] = byte) : (at))
#define EMIT_CHECKED(at, byte) (_emit_checked(at, code, byte, &err))
#define PC (prog->bytelen)

static void _emit_checked(int at, char *code, int val, bool *err) {
    *err |= val != (int8_t)val;
    if (code) {
        code[at] = val;
    }
}

#if MICROPY_VIS_PROFILE
// Bound both individual counts and total copying, including nested groups.
#define RE15_MAX_REPEAT 1024
#define RE15_MAX_EXTRA_BYTES 4096

typedef struct {
    int extra;
    int peak;
} RepeatLimits;

// Return the closing brace, NULL for a literal, or a negative count for a range.
static const char *exact_repeat(const char *p, int *count) {
    const char *digits = ++p;
    *count = 0;
    while ('0' <= *p && *p <= '9') {
        if (*count <= RE15_MAX_REPEAT) {
            *count = *count * 10 + (*p - '0');
        }
        p++;
    }
    if (*p == ',') {
        *count = -1;
        do {
            p++;
        } while ('0' <= *p && *p <= '9');
    }
    return p != digits && *p == '}' ? p : NULL;
}

static const char *_compilecode(const char *re, ByteProg *prog, int sizecode, RepeatLimits *limits)
#else
static const char *_compilecode(const char *re, ByteProg *prog, int sizecode)
#endif
{
    char *code = sizecode ? NULL : prog->insts;
    bool err = false;
    int start = PC;
    int term = PC;
    #if MICROPY_VIS_PROFILE
    int term_len = 0;
    bool atom = false;
    #endif
    int alt_label = 0;

    re1_5_stack_chk();

    for (; *re && *re != ')'; re++) {
        #if MICROPY_VIS_PROFILE
        if (*re == '{') {
            int count;
            const char *end = exact_repeat(re, &count);
            if (end) {
                if (!atom || count < 0 || count > RE15_MAX_REPEAT) return NULL;
                if (count == 0) {
                    // Reserve space for the discarded atom during emission. Keep capture numbers.
                    if (PC > limits->peak) limits->peak = PC;
                    PC = term;
                    prog->len = term_len;
                } else if (count > 1) {
                    // All jumps in an atom are relative, and copies reuse the capture slots.
                    int width = PC - term;
                    if (width > (RE15_MAX_EXTRA_BYTES - limits->extra) / (count - 1)) return NULL;
                    int extra = width * (count - 1);
                    limits->extra += extra;
                    if (code) {
                        for (int i = 0; i < extra; i += width) {
                            memcpy(code + PC + i, code + term, width);
                        }
                    }
                    PC += extra;
                    prog->len += (prog->len - term_len) * (count - 1);
                }
                re = end;
                if (re[1] == '?') re++;
                term = PC;
                atom = false;
                continue;
            }
        }
        term_len = prog->len;
        atom = false;
        #endif
        switch (*re) {
        case '\\':
            re++;
            if (!*re) return NULL; // Trailing backslash
            if (MATCH_NAMED_CLASS_CHAR(*re)) {
                #if MICROPY_VIS_PROFILE
                atom = true;
                #endif
                term = PC;
                EMIT(PC++, NamedClass);
                EMIT(PC++, *re);
                prog->len++;
                break;
            }
            MP_FALLTHROUGH
        default:
            #if MICROPY_VIS_PROFILE
            atom = true;
            #endif
            term = PC;
            EMIT(PC++, Char);
            EMIT(PC++, *re);
            prog->len++;
            break;
        case '.':
            #if MICROPY_VIS_PROFILE
            atom = true;
            term = PC;
            EMIT(PC++, AnyExceptLF);
            #else
            term = PC;
            EMIT(PC++, Any);
            #endif
            prog->len++;
            break;
        case '[': {
            int cnt;
            #if MICROPY_VIS_PROFILE
            atom = true;
            #endif
            term = PC;
            re++;
            if (*re == '^') {
                EMIT(PC++, ClassNot);
                re++;
            } else {
                EMIT(PC++, Class);
            }
            PC++; // Skip # of pair byte
            prog->len++;
            #if MICROPY_VIS_PROFILE
            // A leading ']' is a literal, also after '^'.
            for (cnt = 0; cnt == 0 || *re != ']'; re++, cnt++) {
            #else
            for (cnt = 0; *re != ']'; re++, cnt++) {
            #endif
                char c = *re;
                if (c == '\\') {
                    ++re;
                    c = *re;
                    if (MATCH_NAMED_CLASS_CHAR(c)) {
                        #if MICROPY_VIS_PROFILE
                        if (re[1] == '-' && re[2] != ']') return NULL;
                        #endif
                        c = RE15_CLASS_NAMED_CLASS_INDICATOR;
                        goto emit_char_pair;
                    }
                }
                if (!c) return NULL;
                if (re[1] == '-' && re[2] != ']') {
                    re += 2;
                    #if MICROPY_VIS_PROFILE
                    if (*re == '\\') {
                        re++;
                        if (MATCH_NAMED_CLASS_CHAR(*re)) return NULL;
                    }
                    if (!*re || (unsigned char)c > (unsigned char)*re) return NULL;
                    #endif
                }
            emit_char_pair:
                EMIT(PC++, c);
                EMIT(PC++, *re);
            }
            EMIT_CHECKED(term + 1, cnt);
            break;
        }
        case '(': {
            #if MICROPY_VIS_PROFILE
            atom = true;
            #endif
            term = PC;
            int sub = 0;
            int capture = re[1] != '?' || re[2] != ':';

            if (capture) {
                sub = ++prog->sub;
                #if MICROPY_VIS_PROFILE && defined(re1_5_named_group)
                if (re[1] == '?' && re[2] == 'P' && re[3] == '<') {
                    const char *name = re + 4;
                    for (re = name; *re != '>'; re++) {
                        if (*re != '_' && !('a' <= *re && *re <= 'z') && !('A' <= *re && *re <= 'Z')
                            && !(re != name && '0' <= *re && *re <= '9')) {
                            return NULL;
                        }
                    }
                    if (re == name || (!sizecode && !re1_5_named_group(prog, name, re - name))) {
                        return NULL;
                    }
                }
                #endif
                EMIT(PC++, Save);
                EMIT_CHECKED(PC++, 2 * sub);
                prog->len++;
            } else {
                    re += 2;
            }

            #if MICROPY_VIS_PROFILE
            re = _compilecode(re + 1, prog, sizecode, limits);
            #else
            re = _compilecode(re + 1, prog, sizecode);
            #endif
            if (re == NULL || *re != ')') return NULL; // error, or no matching paren

            if (capture) {
                EMIT(PC++, Save);
                EMIT_CHECKED(PC++, 2 * sub + 1);
                prog->len++;
            }

            break;
        }
        case '?':
            if (PC == term) return NULL; // nothing to repeat
            INSERT_CODE(term, 2, PC);
            if (re[1] == '?') {
                EMIT(term, RSplit);
                re++;
            } else {
                EMIT(term, Split);
            }
            EMIT_CHECKED(term + 1, REL(term, PC));
            prog->len++;
            term = PC;
            break;
        case '*':
            if (PC == term) return NULL; // nothing to repeat
            INSERT_CODE(term, 2, PC);
            EMIT(PC, Jmp);
            EMIT_CHECKED(PC + 1, REL(PC, term));
            PC += 2;
            if (re[1] == '?') {
                EMIT(term, RSplit);
                re++;
            } else {
                EMIT(term, Split);
            }
            EMIT_CHECKED(term + 1, REL(term, PC));
            prog->len += 2;
            term = PC;
            break;
        case '+':
            if (PC == term) return NULL; // nothing to repeat
            if (re[1] == '?') {
                EMIT(PC, Split);
                re++;
            } else {
                EMIT(PC, RSplit);
            }
            EMIT_CHECKED(PC + 1, REL(PC, term));
            PC += 2;
            prog->len++;
            term = PC;
            break;
        case '|':
            if (alt_label) {
                EMIT_CHECKED(alt_label, REL(alt_label, PC) + 1);
            }
            INSERT_CODE(start, 2, PC);
            EMIT(PC++, Jmp);
            alt_label = PC++;
            EMIT(start, Split);
            EMIT_CHECKED(start + 1, REL(start, PC));
            prog->len += 2;
            term = PC;
            break;
        case '^':
            EMIT(PC++, Bol);
            prog->len++;
            term = PC;
            break;
        case '$':
            EMIT(PC++, Eol);
            prog->len++;
            term = PC;
            break;
        }
    }

    if (alt_label) {
        EMIT_CHECKED(alt_label, REL(alt_label, PC) + 1);
    }
    return err ? NULL : re;
}

int re1_5_sizecode(const char *re)
{
    ByteProg dummyprog = {
         // Save 0, Save 1, Match; more bytes for "search" (vs "match") prefix code
        .bytelen = 5 + NON_ANCHORED_PREFIX
    };

    #if MICROPY_VIS_PROFILE
    RepeatLimits limits = {0};
    if (_compilecode(re, &dummyprog, /*sizecode*/1, &limits) == NULL) return -1;

    return limits.peak > dummyprog.bytelen ? limits.peak : dummyprog.bytelen;
    #else
    if (_compilecode(re, &dummyprog, /*sizecode*/1) == NULL) return -1;

    return dummyprog.bytelen;
    #endif
}

int re1_5_compilecode(ByteProg *prog, const char *re)
{
    prog->len = 0;
    prog->bytelen = 0;
    prog->sub = 0;

    // Add code to implement non-anchored operation ("search"),
    // for anchored operation ("match"), this code will be just skipped.
    // TODO: Implement search in much more efficient manner
    prog->insts[prog->bytelen++] = RSplit;
    prog->insts[prog->bytelen++] = 3;
    prog->insts[prog->bytelen++] = Any;
    prog->insts[prog->bytelen++] = Jmp;
    prog->insts[prog->bytelen++] = -5;
    prog->len += 3;

    prog->insts[prog->bytelen++] = Save;
    prog->insts[prog->bytelen++] = 0;
    prog->len++;

    #if MICROPY_VIS_PROFILE
    RepeatLimits limits = {0};
    re = _compilecode(re, prog, /*sizecode*/0, &limits);
    #else
    re = _compilecode(re, prog, /*sizecode*/0);
    #endif
    if (re == NULL || *re) return 1;

    prog->insts[prog->bytelen++] = Save;
    prog->insts[prog->bytelen++] = 1;
    prog->len++;

    prog->insts[prog->bytelen++] = Match;
    prog->len++;

    return 0;
}

#if 0
int main(int argc, char *argv[])
{
    int pc = 0;
    ByteProg *code = re1_5_compilecode(argv[1]);
    re1_5_dumpcode(code);
}
#endif
