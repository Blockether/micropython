"""Generate extmod/vis/ast_parser.py and its C twin from the pinned CPython 3.12.12 grammar.

With an argument, write both under that directory instead of the fork root.
"""

import hashlib
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SHA256 = "efc77bdaffa4816c7e98e44396679d97d19a3a357b61d20790806317343fa7e6"
_TOK = re.compile(
    r"""\s+|#[^\n]*|(?P<s>'[^']*'|"[^"]*")|(?P<n>\w+)|(?P<a>\{)|(?P<o>[()\[\]|:=~&!?*+.$])"""
)


def lex(text):
    out = []
    i = 0
    while i < len(text):
        m = _TOK.match(text, i)
        if not m:
            raise ValueError(text[i : i + 40])
        if m.group("a"):
            depth, j = 0, i
            while True:
                c = text[j]
                if c in '"' + "'":
                    j += 1
                    while text[j] != c:
                        j += 2 if text[j] == "\\" else 1
                elif c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                    if not depth:
                        break
                j += 1
            out.append(("a", " ".join(text[i + 1 : j].split())))
            i = j + 1
            continue
        i = m.end()
        for k in "sno":
            if m.group(k):
                out.append((k, m.group(k)))
    return out


class Meta:
    """Parse rule alternatives with the pegen metagrammar."""

    def __init__(self, toks):
        self.t, self.i = toks, 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self, v):
        if self.peek() == ("o", v):
            self.i += 1
            return True
        return False

    def alts(self):
        self.take("|")
        res = [self.alt()]
        while self.take("|"):
            res.append(self.alt())
        return res

    def alt(self):
        items = []
        while True:
            k, v = self.peek()
            if k is None or (k == "o" and v in "|)]"):
                return items, None
            if k == "a":
                self.i += 1
                return items, v
            if self.take("$"):
                items.append((None, ("ref", "ENDMARKER")))
            elif self.take("~"):
                items.append((None, ("cut",)))
            elif self.take("&"):
                kind = "forced" if self.take("&") else "pos"
                items.append((None, (kind, self.atom())))
            elif self.take("!"):
                items.append((None, ("neg", self.atom())))
            else:
                items.append((self.label(), self.item()))

    def label(self):
        k, v = self.peek()
        if k != "n" or self.i + 1 >= len(self.t):
            return None
        j = self.i + 1
        if self.t[j] == ("o", "["):
            while self.t[j] != ("o", "]"):
                j += 1
            j += 1
        if j < len(self.t) and self.t[j] == ("o", "="):
            self.i = j + 1
            return v
        return None

    def item(self):
        if self.take("["):
            alts = self.alts()
            assert self.take("]")
            return ("opt", ("group", alts))
        atom = self.atom()
        if self.take("?"):
            return ("opt", atom)
        if self.take("*"):
            return ("loop0", atom)
        if self.take("+"):
            return ("loop1", atom)
        if self.take("."):
            elem = self.atom()
            assert self.take("+")
            return ("gather", atom, elem)
        return atom

    def atom(self):
        k, v = self.peek()
        self.i += 1
        if (k, v) == ("o", "("):
            alts = self.alts()
            assert self.take(")")
            return ("group", alts)
        if k == "n":
            return ("ref", v)
        if k == "s":
            return ("soft" if v[0] == '"' else "tok", v[1:-1])
        raise ValueError((k, v, self.t[self.i - 5 : self.i + 5]))


def read_rules(text):
    """Return {name: (memo, alts)} in grammar order, without the C trailer."""
    body = re.sub(r"@trailer '{3}.*?'{3}", "", text, flags=re.S)
    rules = {}
    for block in re.split(r"\n(?=\w)", body):
        m = re.match(r"(\w+)(?:\[[^\]]*\])?( \(memo\))?:", block)
        if not m:
            continue
        p = Meta(lex(block[m.end() :]))
        alts = p.alts()
        assert p.i == len(p.t), (m.group(1), p.t[p.i : p.i + 5])
        rules[m.group(1)] = (bool(m.group(2)), alts)
    return rules


def uses_invalid(node):
    if isinstance(node, tuple):
        if node[:1] == ("ref",) and node[1].startswith("invalid_"):
            return True
        return any(uses_invalid(x) for x in node[1:])
    if isinstance(node, list):
        return any(uses_invalid(x) for x in node)
    return False


def prune(alts):
    """Drop alternatives that need invalid_ rules; recurse into groups."""
    out = []
    for items, action in alts:
        if any(uses_invalid(it) for _, it in items if it[0] not in ("group", "opt")):
            continue
        new = []
        ok = True
        for name, it in items:
            it = prune_item(it)
            if it is None:
                ok = False
                break
            new.append((name, it))
        if ok:
            out.append((new, action))
    return out


def prune_item(it):
    kind = it[0]
    if kind == "group":
        alts = prune(it[1])
        return ("group", alts) if alts else None
    if kind in ("opt", "loop0", "loop1", "pos", "neg", "forced"):
        inner = prune_item(it[1])
        if inner is None:
            # Optional/negative of something impossible: always empty / always true.
            return ("empty",) if kind in ("opt", "loop0", "neg") else None
        return (kind, inner)
    if kind == "gather":
        a, b = prune_item(it[1]), prune_item(it[2])
        return None if a is None or b is None else ("gather", a, b)
    # The tokenizer never produces TYPE_COMMENT.
    if kind == "ref" and (it[1].startswith("invalid_") or it[1] == "TYPE_COMMENT"):
        return None
    return it


def actions(alts, out):
    for items, action in alts:
        if action:
            out.append(action)
        for _, it in items:
            walk_actions(it, out)


def walk_actions(it, out):
    if it[0] == "group":
        actions(it[1], out)
    elif it[0] in ("opt", "loop0", "loop1", "pos", "neg", "forced"):
        walk_actions(it[1], out)
    elif it[0] == "gather":
        walk_actions(it[1], out)
        walk_actions(it[2], out)


_CTOK = re.compile(r'\s+|(?P<t>"(?:[^"\\]|\\.)*"|\w+|->|&&|\|\||==|!=|[()?:,!*.\[\]<>=+-])')
_SINGLETONS = set(
    """Load Store Del And Or Add Sub Mult MatMult Div Mod Pow LShift RShift BitOr BitXor
BitAnd FloorDiv Invert Not UAdd USub Eq NotEq Lt LtE Gt GtE Is IsNot In NotIn""".split()
)
_CONST = {
    "NULL": "None",
    "Py_None": "None",
    "Py_True": "True",
    "Py_False": "False",
    "Py_Ellipsis": "...",
}
_DROP = {"CHECK": 1, "CHECK_NULL_ALLOWED": 1, "CHECK_VERSION": 3}


def seq_fields():
    """Constructor positions of list fields, read from CPython's ASDL docstrings."""
    import ast

    out = {}
    for name in dir(ast):
        cls = getattr(ast, name)
        doc = getattr(cls, "__doc__", "") or ""
        if isinstance(cls, type) and issubclass(cls, ast.AST) and doc.startswith(name + "("):
            fields = doc[len(name) + 1 : -1].split(", ") if doc[len(name) + 1 : -1] else []
            out[name] = {i for i, f in enumerate(fields) if f.split()[0].endswith("*")}
    return out


SEQ = seq_fields()


def node_fields():
    """Constructor field names, read from CPython's ASDL docstrings."""
    import ast

    out = {}
    for name in dir(ast):
        cls = getattr(ast, name)
        doc = getattr(cls, "__doc__", "") or ""
        if isinstance(cls, type) and issubclass(cls, ast.AST) and doc.startswith(name + "("):
            inner = doc[len(name) + 1 : -1]
            out[name] = [f.split()[-1] for f in inner.split(", ")] if inner else []
    return out


FIELDS = node_fields()


class CTrans:
    """Translate one pegen C action into a Python expression."""

    def __init__(self, text):
        self.t = [m.group("t") for m in _CTOK.finditer(text) if m.group("t")]
        self.i = 0

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else None

    def next(self):
        self.i += 1
        return self.t[self.i - 1]

    def expect(self, v):
        if self.next() != v:
            raise ValueError((v, self.t[self.i - 3 : self.i + 3], self.t))

    def run(self):
        out = self.expr(False)
        if self.i != len(self.t):
            raise ValueError(self.t[self.i :])
        return out

    def expr(self, seq):
        cond = self.oror()
        if self.peek() != "?":
            return "[]" if seq and cond == "None" else cond
        self.next()
        yes = self.expr(seq)
        self.expect(":")
        no = self.expr(seq)
        if re.fullmatch(r"\(?\w+\)?", cond):
            cond = cond.strip("()") + " is not None"
        return "(%s if %s else %s)" % (yes, cond, no)

    def oror(self):
        parts = [self.andand()]
        while self.peek() == "||":
            self.next()
            parts.append(self.andand())
        return " or ".join(parts)

    def andand(self):
        parts = [self.eq()]
        while self.peek() == "&&":
            self.next()
            parts.append(self.eq())
        return " and ".join(parts)

    def eq(self):
        left = self.unary()
        if self.peek() in ("==", "!="):
            op = self.next()
            right = self.unary()
            if right.endswith("_kind"):
                test = "isinstance(%s, _A.%s)" % (left, right[:-5])
                return test if op == "==" else "not " + test
            return "%s %s %s" % (left, op, right)
        return left

    def unary(self):
        if self.peek() == "!":
            self.next()
            return "not " + self.unary()
        if self.peek() == "(" and re.fullmatch(r"\w+", self.peek(1) or ""):
            j = self.i + 2
            while self.t[j] == "*":
                j += 1
            if (
                self.t[j] == ")"
                and j + 1 < len(self.t)
                and (re.fullmatch(r"\w+", self.t[j + 1]) or self.t[j + 1] == "(")
                and j > self.i + 1
                and (
                    j > self.i + 2
                    or not re.fullmatch(r"[a-z]\w*", self.peek(1))
                    or "_" in self.peek(1)
                )
            ):
                self.i = j + 1
                return self.unary()
        return self.postfix()

    def postfix(self):
        out = self.primary()
        while True:
            if self.peek() == "->":
                self.next()
                field = self.next()
                if field == "v":
                    self.expect(".")
                    self.next()
                    self.expect(".")
                    out += "." + self.next()
                elif field in ("key", "value"):
                    out += "[%d]" % (field == "value")
                elif field != "kind":
                    out += "." + field
            elif self.peek() == ".":
                self.next()
                out += "." + self.next()
            else:
                return out

    def primary(self):
        tok = self.next()
        if tok == "(":
            inner = self.expr(False)
            self.expect(")")
            return "(" + inner + ")"
        if self.peek() == "(" and re.fullmatch(r"[A-Za-z_]\w*", tok):
            self.next()
            return self.call(tok)
        if tok in _CONST:
            return _CONST[tok]
        if tok in _SINGLETONS:
            return "_" + tok
        if tok in ("p", "EXTRA") or tok.endswith("_kind") or tok[0].isdigit() or tok[0] == '"':
            return tok
        return "v_" + tok

    def skip_arg(self):
        depth = 0
        while True:
            tok = self.next()
            if tok == "(":
                depth += 1
            elif tok == ")":
                depth -= 1
            elif tok == "," and not depth:
                return

    def args(self, seqs=()):
        out = []
        while self.peek() != ")":
            out.append(self.expr(len(out) in seqs))
            if self.peek() == ",":
                self.next()
        self.next()
        return out

    def call(self, name):
        if name in _DROP:
            for _ in range(_DROP[name]):
                self.skip_arg()
            out = self.expr(False)
            self.expect(")")
            return out
        if name == "NEW_TYPE_COMMENT":
            self.args()
            return "None"
        if name.startswith("RAISE_"):
            return "self.raise_error(%s)" % self.args()[-1]
        if name == "asdl_seq_LEN":
            return "len(%s)" % self.args()[0]
        if name == "asdl_seq_GET":
            seq, index = self.args()
            return "%s[%s]" % (seq, index)
        if name.startswith("_PyAST_"):
            cls = name[7:]
            seqs = SEQ.get(cls, ())
            args = [x for x in self.args(seqs) if x != "p.arena"]
            args = [
                "(%s or [])" % x if i in seqs and re.fullmatch(r"v_\w+", x) else x
                for i, x in enumerate(args)
            ]
            extra = bool(args) and args[-1] == "EXTRA"
            if extra:
                args = args[:-1]
            # A node class has no __init__ of its own, so setting the fields directly is the same.
            new = ("_new_" if cls in FIELDS and len(args) == len(FIELDS[cls]) else "_A.") + cls
            out = "%s(%s)" % (new, ", ".join(args))
            return "self.at(%s, _m)" % out if extra else out
        if name.startswith("_PyPegen_"):
            args = self.args()
            if args and args[0] == "p":
                args = args[1:]
            args = ["_m" if x == "EXTRA" else x for x in args]
            return "self.%s(%s)" % (name[9:], ", ".join(args))
        raise ValueError(name)


_TOKENS = {
    "NEWLINE": "\n",
    "INDENT": "<indent>",
    "DEDENT": "<dedent>",
    "ENDMARKER": "",
    "ASYNC": "async",
    "AWAIT": "await",
}
# Token classes that ast_tokens.tokenize writes to Parser.cls. Keywords, soft
# keywords and operators keep their text, so a NAME may also be a soft keyword.
_CLASSES = {"NAME": "N", "NUMBER": "0", "STRING": "S", "FSTRING_START": "F"}
# Strings arrive as whole tokens. The runtime decodes them like CPython's
# string_parser.c, and f-string fields re-enter this parser.
_OVERRIDE = {"strings"}
# Memo tables that cost more than they save: with left recursion as loops and
# shared alternative prefixes, they hit fewer than 1 in 100 lookups on CPython's
# Lib and the Vis asyncio sources. expression keeps its memo and bounds reparsing.
_NO_MEMO = {
    "disjunction",
    "conjunction",
    "inversion",
    "bitwise_or",
    "bitwise_xor",
    "bitwise_and",
    "shift_expr",
    "sum",
    "term",
    "factor",
    "await_primary",
    "primary",
    "star_expression",
    "star_target",
    "target_with_star_atom",
}
# Rules that try a lone NAME or NUMBER before the full descent. Elsewhere the
# check costs more than it saves: few entries there end at a lone name.
_FAST = {"expression", "star_expressions"}
_ROOTS = (
    "file",
    "interactive",
    "eval",
    "func_type",
    "star_expressions",
    "yield_expr",
    "with_item",
)


def refs(node, out):
    if isinstance(node, tuple):
        if node and isinstance(node[0], str):
            if node[0] == "ref":
                out.add(node[1])
            node = node[1:]
        for x in node:
            refs(x, out)
    elif isinstance(node, list):
        for x in node:
            refs(x, out)
    return out


def item_nullable(it, null):
    k = it[0]
    if k in ("opt", "loop0", "pos", "neg", "forced", "cut", "empty"):
        return True
    if k == "group":
        return any(all(item_nullable(x, null) for _, x in items) for items, _ in it[1])
    if k == "loop1":
        return item_nullable(it[1], null)
    if k == "gather":
        return item_nullable(it[2], null)
    return k == "ref" and it[1] in null


def nullable_rules(rules):
    null = set()
    changed = True
    while changed:
        changed = False
        for name, alts in rules.items():
            if name not in null and item_nullable(("group", alts), null):
                null.add(name)
                changed = True
    return null


def first(it, null, out):
    k = it[0]
    if k == "ref":
        out.add(it[1])
    elif k == "group":
        for items, _ in it[1]:
            for _, x in items:
                first(x, null, out)
                if not item_nullable(x, null):
                    break
    elif k == "gather":
        first(it[2], null, out)
    elif k in ("opt", "loop0", "loop1"):
        first(it[1], null, out)
    return out


def leaders(rules):
    """Pick left-recursion leaders, in grammar order, until no left cycle remains."""
    null = nullable_rules(rules)
    edges = {n: first(("group", alts), null, set()) & set(rules) for n, alts in rules.items()}
    chosen = []

    def cyclic(start):
        seen, todo = set(), [x for x in edges[start] if x not in chosen]
        while todo:
            n = todo.pop()
            if n == start:
                return True
            if n not in seen and n not in chosen:
                seen.add(n)
                todo.extend(edges[n])
        return False

    while True:
        found = [n for n in rules if n not in chosen and cyclic(n)]
        if not found:
            return chosen
        chosen.append(found[0])


ANY = object()


def negate(gate):
    """The opposite of a gate from Emitter.gate."""
    if gate.startswith("("):
        return "not " + gate
    if gate.startswith("c[self.pos] == "):
        return "c[self.pos] != " + gate[len("c[self.pos] == ") :]
    return "c[self.pos] not in " + gate[len("c[self.pos] in ") :]


def drop_unused_text(lines):
    """Drop `t = self.text` and `c = self.cls` from a method that never reads them."""
    for var, line in (("t", "        t = self.text"), ("c", "        c = self.cls")):
        if not any(re.search(r"\b%s\[" % var, x) for x in lines):
            lines = [x for x in lines if x != line]
    return lines


def var_name(label, n, value):
    """The variable for item n: v_<label> when the action uses it, else _<n>."""
    if label and (value is None or re.search(r"\bv_%s\b" % label, value)):
        return "v_" + label
    return "_%d" % n


class Emitter:
    """Write one Python method per rule and per group, loop or gather."""

    def __init__(self, rules, memo, lead):
        self.rules, self.memo, self.lead = rules, memo, lead
        self.ids = {n: i for i, n in enumerate(rules)}
        self.out = []
        self.helpers = []
        self.count = 0
        self.null = nullable_rules(rules)
        self.soft = set(re.findall(r"\('soft', '(\w+)'\)", repr(rules)))
        self.edges = {
            n: first(("group", alts), self.null, set()) & set(rules) for n, alts in rules.items()
        }
        self.fs = self.first_sets()
        self.pairs = {}
        for n, alts in rules.items():
            seconds = set()
            for items, _ in alts:
                if len(items) < 2 or items[0][1] != ("ref", "NAME"):
                    break
                if self.token(items[1][1]) is None:
                    break
                seconds.add(self.token(items[1][1]))
            else:
                self.pairs[n] = tuple(sorted(seconds))
        self.gates = {}
        self.fastpaths = {n: self.chain(n) for n in _FAST}
        assert None not in self.fastpaths.values()

    def first_sets(self):
        """Fixpoint of the token texts that can start each rule; ANY when a NAME-like token can."""
        fs = {n: set() for n in self.rules}
        self.fs = fs
        changed = True
        while changed:
            changed = False
            for name, alts in self.rules.items():
                new = self.alts_first(alts)
                if new != fs[name]:
                    fs[name] = new
                    changed = True
        return fs

    def alts_first(self, alts):
        out = set()
        for items, _ in alts:
            out |= self.seq_first([it for _, it in items])
        return out

    def seq_first(self, items):
        out = set()
        for it in items:
            if it[0] in ("neg", "pos", "cut", "empty"):
                continue
            out |= self.item_first(it)
            if ANY in out or not item_nullable(it, self.null):
                return out
        return out | {ANY}

    def item_first(self, it):
        k = it[0]
        if k == "ref" and it[1] in _CLASSES:
            return self.classes(it[1])
        if k == "ref" and it[1] == "strings":
            return {"S", "F"}
        text = self.token(it)
        if text is not None:
            return {text}
        if k == "ref" and it[1] in self.rules:
            return self.fs[it[1]]
        if k == "group":
            return self.alts_first(it[1])
        if k == "gather":
            return self.item_first(it[2])
        if k in ("opt", "loop0", "loop1"):
            return self.item_first(it[1])
        return {ANY}

    def gate(self, it):
        """Code for a test that the next token can start it, or None."""
        if item_nullable(it, self.null) or self.token(it) is not None:
            return None
        f = self.item_first(it)
        if ANY in f or not f:
            return None
        if it[0] == "ref" and it[1] in self.pairs:
            # Every alternative starts with NAME and a token: test both.
            return "(%s and t[self.pos + 1] in %r)" % (self.test(f), self.pairs[it[1]])
        return self.test(f)

    def classes(self, token):
        """The classes of a NAME, NUMBER, STRING or FSTRING_START token."""
        if token == "NAME":
            return {"N"} | self.soft
        return {_CLASSES[token]}

    def test(self, f):
        """Code for a test that the class of the next token is in f."""
        f = tuple(sorted(f))
        if len(f) == 1:
            return "c[self.pos] == %r" % f[0]
        if len(f) <= 3:
            return "c[self.pos] in %r" % (f,)
        return "c[self.pos] in %s" % self.gate_set(f)

    def exact(self, it):
        """A test equal to matching it at the next token, or None: tokens and classes only."""
        if it[0] == "ref" and it[1] in _CLASSES:
            return self.test(self.classes(it[1]))
        if it[0] == "group" and all(len(items) == 1 for items, _ in it[1]):
            f = set()
            for items, _ in it[1]:
                x = items[0][1]
                if x[0] == "ref" and x[1] in _CLASSES:
                    f |= self.classes(x[1])
                elif self.token(x) is not None:
                    f.add(self.token(x))
                else:
                    return None
            return self.test(f)
        return None

    def chain(self, top, bottom="primary"):
        """(prefix, stop) token sets for a fast path from top to bottom, or None.

        When the next token is not in prefix, every rule from top down calls the
        next one until bottom. When the token after bottom's result is not in stop,
        every rule on the way back returns that result unchanged.
        """
        prefix, stop, r, path = set(), set(), top, []
        while r != bottom:
            if r in path or r not in self.rules:
                return None
            path.append(r)
            alts = self.rules[r]
            split = self.direct_lr(r, alts) if r in self.lead else None
            if split:
                for items, _ in split[0]:
                    f = self.seq_first([it for _, it in items[1:]])
                    if ANY in f:
                        return None
                    stop |= f
                alts = split[1]
            plain = [
                items[0][1][1]
                for items, action in alts
                if len(items) == 1 and not action and items[0][1][0] == "ref"
            ]
            plain = [x for x in plain if x in self.rules and "N" in self.fs[x]]
            if len(plain) != 1:
                return None
            nxt = plain[0]
            for items, action in alts:
                if len(items) == 1 and not action and items[0][1] == ("ref", nxt):
                    continue
                if items[0][1] == ("ref", nxt):
                    f = self.seq_first([it for _, it in items[1:]])
                    if ANY in f:
                        return None
                    stop |= f
                    continue
                f = self.seq_first([it for _, it in items])
                if ANY in f:
                    return None
                prefix |= f
            r = nxt
        return prefix, stop

    def fast(self, name, w, key):
        """Emit the fast path of name, if it has one."""
        sets = self.fastpaths.get(name)
        if sets is None:
            return
        # A name or number followed by none of the trailers or operators is
        # the whole result: skip primary and atom.
        leaf = self.gate_set(set(sets[1]) | {"(", ".", "["})
        w("        _l = c[_m]")
        w('        if (_l == "N" or _l == "0") and c[_m + 1] not in %s:' % leaf)
        w('            v = self.NAME() if _l == "N" else self.NUMBER()')
        if key is not None:
            w("            self.memo[_k] = (v, self.pos)")
        w("            return v")
        w("        if c[_m] not in %s:" % self.gate_set(sets[0]))
        w("            v = self.r_primary()")
        w("            if v is None or c[self.pos] not in %s:" % self.gate_set(sets[1]))
        if key is not None:
            w("                self.memo[_k] = (v, self.pos)")
        w("                return v")
        w("            self._pp = (_m, v, self.pos)")
        w("            self.pos = _m")

    def gate_set(self, f):
        f = tuple(sorted(f))
        if f not in self.gates:
            self.gates[f] = "_F%d" % len(self.gates)
        return self.gates[f]

    def direct_lr(self, name, alts):
        """Split a directly left-recursive rule into (recursive, base) alternatives, or None."""
        rec, base = [], []
        for items, action in alts:
            if items and items[0][1] == ("ref", name):
                if base or any(it[0] == "cut" or name in refs(it, set()) for _, it in items[1:]):
                    return None
                rec.append((items, action))
            elif name in refs(items, set()):
                return None
            else:
                base.append((items, action))
        if not rec or not base:
            return None
        seen, todo = set(), list(first(("group", base), self.null, set()) & set(self.rules))
        while todo:
            n = todo.pop()
            if n == name:
                return None
            if n not in seen:
                seen.add(n)
                todo.extend(self.edges[n])
        return rec, base

    def lr_rule(self, name, rec, base, w):
        """Parse the base once, then extend it with recursive alternatives while they match."""
        memo = name not in _NO_MEMO
        w("    def r_%s(self):" % name)
        w("        _m = self.pos")
        if memo:
            w("        _k = _m * %d + %d" % (len(self.rules), self.ids[name]))
            w("        m = self.memo.get(_k)")
            w("        if m is not None:")
            w("            self.pos = m[1]")
            w("            return m[0]")
        w("        t = self.text")
        w("        c = self.cls")
        self.fast(name, w, True if memo else None)
        if name == "primary" and self.fastpaths:
            w("        pp = self._pp")
            w("        if pp[0] == _m:")
            w("            self.pos = pp[2]")
            w("            return pp[1]")
        w("        res = " + self.expr(("group", base)))
        w("        if res is None:")
        if memo:
            w("            self.memo[_k] = (None, _m)")
        w("            return None")
        w("        while True:")
        w("            _e = self.pos")
        gate = set()
        for items, _ in rec:
            gate |= self.seq_first([it for _, it in items[1:]])
        if gate and ANY not in gate:
            w("            if c[_e] not in %r:" % (tuple(sorted(gate)),))
            w("                break")
        w("            _d = 0")
        w("            nxt = None")
        sub = lambda s: w("        " + s)
        for n, (items, action) in enumerate(rec):
            if n:
                w("            if not _d:")
                w("                self.pos = _e")
            else:
                w("            if 1:")
            w("                while True:")
            value = CTrans(action).run() if action else None
            values = [var_name(items[0][0], 0, value)]
            sub("            %s = res" % values[0])
            for i, (lab, it) in enumerate(items[1:], 1):
                self.item(var_name(lab, i, value), it, sub, values)
            if value is None:
                value = values[0] if len(values) == 1 else "True"
            w("                    nxt = " + value)
            w("                    _d = 1")
            w("                    break")
        w("            if nxt is None:")
        w("                break")
        w("            res = nxt")
        w("        self.pos = _e")
        if memo:
            w("        self.memo[_k] = (res, _e)")
        w("        return res")
        w("")

    def expr(self, it):
        """Code that returns a value or None and keeps the position on failure."""
        k = it[0]
        if k in ("tok", "soft"):
            return "self.tok(%r)" % it[1]
        if k == "ref":
            if it[1] in _TOKENS:
                return "self.tok(%r)" % _TOKENS[it[1]]
            if it[1].isupper():
                return "self.%s()" % it[1]
            return "self.r_%s()" % it[1]
        if (
            k == "group"
            and len(it[1]) == 1
            and not it[1][0][1]
            and len(it[1][0][0]) == 1
            and it[1][0][0][0][1][0] not in ("pos", "neg", "forced", "cut")
        ):
            return self.expr(it[1][0][0][0][1])
        if k == "empty":
            return "None"
        self.count += 1
        name = "_h%d" % self.count
        self.helpers.append((name, it))
        return "self.%s()" % name

    def token(self, it):
        if it[0] in ("tok", "soft"):
            return it[1]
        if it[0] == "ref" and it[1] in _TOKENS:
            return _TOKENS[it[1]]
        return None

    def alts(self, alts, w, key=None, name=None):
        """Emit alternatives; each runs once inside `while True` and breaks on failure.

        Consecutive alternatives that start with the same rule share one call of it.
        """
        w("        _m = self.pos")
        if key is not None:
            w("        _k = _m * %d + %d" % key)
            w("        m = self.memo.get(_k)")
            w("        if m is not None:")
            w("            self.pos = m[1]")
            w("            return m[0]")
        fail = ["return None"] if key is None else ["self.memo[_k] = (None, _m)", "return None"]
        body = []
        if name:
            self.fast(name, body.append, key)
        i = 0
        while i < len(alts):
            j = i + 1
            head = alts[i][0][0][1] if alts[i][0] else None
            if head and head[0] == "ref" and head[1] in self.rules:
                while j < len(alts) and alts[j][0] and alts[j][0][0][1] == head:
                    j += 1
            group = alts[i:j]
            if len(group) > 1 and not any(it[0] == "cut" for items, _ in group for _, it in items):
                self.shared(head, group, body.append, key)
            else:
                for items, action in group:
                    self.alternative(items, action, key, fail, body.append)
            i = j
        if any(re.search(r"\bt\[", line) for line in body):
            w("        t = self.text")
        if any(re.search(r"\bc\[", line) for line in body):
            w("        c = self.cls")
        for line in body:
            w(line)
        for line in fail:
            w("        " + line)

    def success(self, value, values, w, key, pad=""):
        if value is None:
            value = values[0] if len(values) == 1 else "True"
        if key is None:
            w(pad + "            return " + value)
        else:
            w(pad + "            _v = " + value)
            w(pad + "            self.memo[_k] = (_v, self.pos)")
            w(pad + "            return _v")

    def alternative(self, items, action, key, fail, w):
        cut = any(it[0] == "cut" for _, it in items)
        if cut:
            w("        _cut = 0")
        w("        while True:")
        value = CTrans(action).run() if action else None
        values = []
        gated = False
        if len(items) > 1 and items[0][1] == ("ref", "NAME"):
            nxt = self.token(items[1][1])
            if nxt is not None:
                # NAME takes one token, so check the one after it first.
                w(
                    "            if %s or t[self.pos + 1] != %r:"
                    % (negate(self.test(self.classes("NAME"))), nxt)
                )
                w("                break")
                gated = True
        for n, (label, it) in enumerate(items):
            self.item(var_name(label, n, value), it, w, values, not (gated and n == 0))
        self.success(value, values, w, key)
        w("        self.pos = _m")
        if cut:
            w("        if _cut:")
            for line in fail:
                w("            " + line)

    def shared(self, head, group, w, key):
        """Alternatives with the same first rule: call it once, then try each rest."""
        sub = lambda s: w("    " + s)
        w("        while True:")
        values = []
        self.item("_f", head, w, values)
        w("            _e = self.pos")
        for n, (items, action) in enumerate(group):
            if n:
                w("            self.pos = _e")
            w("            while True:")
            value = CTrans(action).run() if action else None
            values = [var_name(items[0][0], 0, value)]
            w("                %s = _f" % values[0])
            for i, (lab, it) in enumerate(items[1:], 1):
                self.item(var_name(lab, i, value), it, sub, values)
            self.success(value, values, sub, key)
        w("            break")
        w("        self.pos = _m")

    def item(self, var, it, w, values, gated=True):
        k = it[0]
        if k == "cut":
            w("            _cut = 1")
            return
        if k in ("pos", "neg", "forced"):
            inner = it[1]
            text = self.token(inner)
            if k == "forced":
                code = "self.tok(%r)" % text if text is not None else self.expr(inner)
                w("            if %s is None:" % code)
                w(
                    '                raise SyntaxError("expected %s")'
                    % (text or "syntax").replace("\n", "newline")
                )
                return
            if text is not None:
                w("            if t[self.pos] %s %r:" % ("!=" if k == "pos" else "==", text))
                w("                break")
                return
            exact = self.exact(inner)
            if exact is not None:
                w("            if %s:" % (negate(exact) if k == "pos" else exact))
                w("                break")
                return
            w("            _p = self.pos")
            w("            _ok = %s is None" % self.guarded(inner))
            w("            self.pos = _p")
            w("            if %s_ok:" % ("" if k == "pos" else "not "))
            w("                break")
            return
        values.append(var)
        if k == "empty":
            w("            %s = None" % var)
            return
        if k == "opt":
            text = self.token(it[1])
            if text is None:
                w("            %s = %s" % (var, self.guarded(it[1])))
                return
            w("            %s = None" % var)
            w("            if t[self.pos] == %r:" % text)
            w("                %s = self.pos" % var)
            w("                self.pos += 1")
            return
        text = self.token(it)
        if text is not None:
            w("            %s = self.pos" % var)
            w("            if t[%s] != %r:" % (var, text))
            w("                break")
            w("            self.pos = %s + 1" % var)
            return
        g = self.gate(it) if gated else None
        if g:
            w("            if %s:" % negate(g))
            w("                break")
        w("            %s = %s" % (var, self.expr(it)))
        w("            if %s is None:" % var)
        w("                break")

    def guarded(self, it):
        """Code like expr(it) that skips the call when the next token cannot start it."""
        g = self.gate(it)
        return "(%s if %s else None)" % (self.expr(it), g) if g else self.expr(it)

    def rule(self, name, alts, w):
        body = []
        self.rule_body(name, alts, body.append)
        if name == "assignment":
            # Every alternative needs "=", ":" or an augmented assignment
            # outside brackets before the NEWLINE; the tokenizer lists those lines.
            at = body.index("        _m = self.pos") + 1
            body[at:at] = [
                "        a = self.assigns",
                '        if a is not None and self.cls.index("\\n", _m) not in a:',
                "            return None",
            ]
        for line in drop_unused_text(body):
            w(line)

    def rule_body(self, name, alts, w):
        n = len(self.rules)
        split = self.direct_lr(name, alts) if name in self.lead else None
        if split:
            self.lr_rule(name, split[0], split[1], w)
            return
        if name in self.lead:
            w("    def r_%s(self):" % name)
            w("        mark = self.pos")
            w("        key = mark * %d + %d" % (n, self.ids[name]))
            w("        m = self.memo.get(key)")
            w("        if m is not None:")
            w("            self.pos = m[1]")
            w("            return m[0]")
            w("        self.memo[key] = (None, mark)")
            w("        last, end = None, mark")
            w("        while True:")
            w("            self.pos = mark")
            w("            res = self._%s()" % name)
            w("            if res is None or self.pos <= end:")
            w("                break")
            w("            last, end = res, self.pos")
            w("            self.memo[key] = (res, end)")
            w("        self.pos = end")
            w("        return last")
            w("")
            w("    def _%s(self):" % name)
        else:
            w("    def r_%s(self):" % name)
            if name in self.memo and name not in _NO_MEMO:
                self.alts(alts, w, (n, self.ids[name]), name)
                w("")
                return
        self.alts(alts, w, name=name)
        w("")

    def helper(self, name, it, w):
        body = []
        self.helper_body(name, it, body.append)
        for line in drop_unused_text(body):
            w(line)

    def helper_body(self, name, it, w):
        w("    def %s(self):" % name)
        k = it[0]
        if k != "group":
            w("        t = self.text")
            w("        c = self.cls")
        if k == "group":
            self.alts(it[1], w)
        elif k == "opt":
            w("        return " + self.guarded(it[1]))
        elif k in ("loop0", "loop1"):
            w("        res = []")
            w("        while True:")
            w("            v = " + self.guarded(it[1]))
            w("            if v is None:")
            w("                return res" + (" or None" if k == "loop1" else ""))
            w("            res.append(v)")
        elif k == "gather":
            w("        v = " + self.guarded(it[2]))
            w("        if v is None:")
            w("            return None")
            w("        res = [v]")
            w("        while True:")
            w("            p = self.pos")
            sep = self.token(it[1])
            if sep is not None:
                w("            if t[p] != %r:" % sep)
                w("                return res")
                w("            self.pos = p + 1")
            else:
                w("            if %s is None:" % self.expr(it[1]))
                w("                return res")
            w("            v = " + self.guarded(it[2]))
            w("            if v is None:")
            w("                self.pos = p")
            w("                return res")
            w("            res.append(v)")
        else:
            raise ValueError(it)
        w("")


HEADER = """# Generated by tools/vis-pegen/generate.py from CPython v3.12.12 Grammar/python.gram.
# Do not edit. Copyright (c) 2001-2023 Python Software Foundation (PSF-2.0; see
# tools/vis-pegen/LICENSE). invalid_ rules only shape CPython's error messages
# and are left out.
# ruff: noqa: C901
import ast as _A
from ast_expressions import Actions, _DUMMY, _decode, _number
from ast_tokens import tokenize as _tokenize
"""


def generate():
    data = (HERE / "python.gram").read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("review the grammar and the action translation before changing the pin")
    parsed = read_rules(data.decode())
    rules = {n: prune(alts) for n, (_, alts) in parsed.items() if not n.startswith("invalid_")}
    keep, todo = set(), list(_ROOTS)
    while todo:
        n = todo.pop()
        if n in keep or n not in rules:
            continue
        keep.add(n)
        if n not in _OVERRIDE:
            todo.extend(refs(rules[n], set()))
    rules = {n: alts for n, alts in rules.items() if n in keep and n not in _OVERRIDE}
    memo = {n for n, (m, _) in parsed.items() if m} | {"strings"}
    em = Emitter(rules, memo, set(leaders(rules)))
    body = []
    w = body.append
    for name, alts in rules.items():
        em.rule(name, alts, w)
    done = 0
    while done < len(em.helpers):
        name, it = em.helpers[done]
        done += 1
        em.helper(name, it, w)
    code = "\n".join(body)
    used = sorted(set(re.findall(r"\b_(%s)\b" % "|".join(sorted(_SINGLETONS)), code)))
    keywords = sorted(
        {x for x in re.findall(r"\('tok', '(\w+)'\)", repr(parsed)) if x.isidentifier()}
        | {"async", "await"}
    )
    lines = [HEADER]
    lines += ["_%s = _A.%s()" % (s, s) for s in used]
    lines.append("KEYWORDS = frozenset(%r)" % (keywords,))
    lines.append("SOFT_KEYWORDS = frozenset(%r)" % (sorted(em.soft),))
    lines.append("_new = object.__new__")
    for cls in sorted(set(re.findall(r"\b_new_(\w+)\(", code))):
        fields = FIELDS[cls]
        lines.append("\n\ndef _new_%s(%s):" % (cls, ", ".join(fields)))
        lines.append("    n = _new(_A.%s)" % cls)
        lines += ["    n.%s = %s" % (f, f) for f in fields]
        lines.append("    return n")

    lines.append("")
    lines += ["%s = {%s}" % (v, ", ".join(map(repr, f))) for f, v in em.gates.items()]
    lines.append("\n\nclass Parser(Actions):")
    lines.append("    keywords = KEYWORDS")
    lines.append("    soft = SOFT_KEYWORDS")
    # Names that ast_tokens classes by their text.
    lines.append("    named = KEYWORDS | SOFT_KEYWORDS")
    # Last primary that a fast path parsed: (start, node, end).
    lines.append("    _pp = (-1, None, 0)\n")
    lines.append(code)
    from cparser import CEmitter

    cem = CEmitter(rules, memo, set(leaders(rules)))
    csource = cem.generate(_ROOTS)
    lines.append(cem.python_actions())
    lines.append(cem.python_objects())
    lines.append("\n_ROOTS = %r" % (_ROOTS,))
    lines.append(TRAILER)
    return "\n".join(lines), csource


TRAILER = """

_START = {'exec': 'r_file', 'eval': 'r_eval', 'single': 'r_interactive', 'func_type': 'r_func_type'}


def parse(source, mode='exec'):
    start = _START.get(mode)
    if start is None:
        raise ValueError('invalid mode')
    parser = Parser.from_source(source)
    tree = getattr(parser, start)()
    if tree is None:
        parser.fail()
    return tree


# The C twin of these rules, where the port builds it (examples/vis/peer/pegen).
try:
    from _vis_pegen import run as _run
except ImportError:
    _run = None


def _native(root):
    def rule(self):
        return _run(self, root, _TABLES)

    return rule


if _run is not None:
    _TABLES = (_ACTIONS, _OBJECTS)
    for _i, _n in enumerate(_ROOTS):
        setattr(Parser, 'r_' + _n, _native(_i))
"""


def ruff(text):
    """Format like CI, with the ruff version that .github/workflows/ruff.yml pins."""
    root = HERE.parents[1]
    pin = re.search(r"ruff==(\S+)", (root / ".github/workflows/ruff.yml").read_text()).group(1)
    version = subprocess.check_output(["ruff", "--version"], text=True).split()[1]
    if version != pin:
        raise SystemExit("ruff %s is required, found %s" % (pin, version))
    command = ["ruff", "format", "--stdin-filename", "extmod/vis/ast_parser.py", "-"]
    return subprocess.check_output(command, cwd=root, input=text, encoding="utf-8")


C_TARGET = "examples/vis/peer/pegen/ast_parser.c"

if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1]
    python, c = generate()
    (root / "extmod/vis/ast_parser.py").parent.mkdir(parents=True, exist_ok=True)
    (root / "extmod/vis/ast_parser.py").write_text(ruff(python), encoding="utf-8")
    (root / C_TARGET).parent.mkdir(parents=True, exist_ok=True)
    (root / C_TARGET).write_text(c, encoding="utf-8")
