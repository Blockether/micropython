"""Generate extmod/vis/ast_parser.py from the pinned CPython 3.12.12 grammar."""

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
            if args and args[-1] == "EXTRA":
                return "self.at(_A.%s(%s), _m)" % (cls, ", ".join(args[:-1]))
            return "_A.%s(%s)" % (cls, ", ".join(args))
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
# Strings arrive as whole tokens. The runtime decodes them like CPython's
# string_parser.c, and f-string fields re-enter this parser.
_OVERRIDE = {"strings"}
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
    if k in ("loop1", "gather"):
        return item_nullable(it[1], null)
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
    elif k in ("opt", "loop0", "loop1", "gather"):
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


class Emitter:
    """Write one Python method per rule and per group, loop or gather."""

    def __init__(self, rules, memo, lead):
        self.rules, self.memo, self.lead = rules, memo, lead
        self.ids = {n: i for i, n in enumerate(rules)}
        self.out = []
        self.helpers = []
        self.count = 0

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

    def alts(self, alts, w, key=None):
        """Emit alternatives; each runs once inside `while True` and breaks on failure."""
        if key is None:
            w("        _m = self.pos")
        else:
            w("        _m = self.pos")
            w("        _k = _m * %d + %d" % key)
            w("        m = self.memo.get(_k)")
            w("        if m is not None:")
            w("            self.pos = m[1]")
            w("            return m[0]")
        fail = ["return None"] if key is None else ["self.memo[_k] = (None, _m)", "return None"]
        body = []
        for items, action in alts:
            self.alternative(items, action, key, fail, body.append)
        if any("t[self.pos]" in line for line in body):
            w("        t = self.text")
        for line in body:
            w(line)
        for line in fail:
            w("        " + line)

    def alternative(self, items, action, key, fail, w):
        cut = any(it[0] == "cut" for _, it in items)
        if cut:
            w("        _cut = 0")
        w("        while True:")
        value = CTrans(action).run() if action else None
        values = []
        for n, (label, it) in enumerate(items):
            var = "_%d" % n
            if label and (value is None or re.search(r"\bv_%s\b" % label, value)):
                var = "v_" + label
            self.item(var, it, w, values)
        if value is None:
            value = values[0] if len(values) == 1 else "True"
        w("            return " + (value if key is None else "self.memo_put(_k, %s)" % value))
        w("        self.pos = _m")
        if cut:
            w("        if _cut:")
            for line in fail:
                w("            " + line)

    def item(self, var, it, w, values):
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
            w("            _p = self.pos")
            w("            _ok = %s is None" % self.expr(inner))
            w("            self.pos = _p")
            w("            if %s_ok:" % ("" if k == "pos" else "not "))
            w("                break")
            return
        values.append(var)
        if k == "empty":
            w("            %s = None" % var)
            return
        if k == "opt":
            w("            %s = %s" % (var, self.expr(it[1])))
            return
        text = self.token(it)
        if text is not None:
            w("            if t[self.pos] != %r:" % text)
            w("                break")
            w("            %s = self.pos" % var)
            w("            self.pos += 1")
            return
        w("            %s = %s" % (var, self.expr(it)))
        w("            if %s is None:" % var)
        w("                break")

    def rule(self, name, alts, w):
        n = len(self.rules)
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
            if name in self.memo:
                self.alts(alts, w, (n, self.ids[name]))
                w("")
                return
        self.alts(alts, w)
        w("")

    def helper(self, name, it, w):
        w("    def %s(self):" % name)
        k = it[0]
        if k == "group":
            self.alts(it[1], w)
        elif k == "opt":
            w("        return " + self.expr(it[1]))
        elif k in ("loop0", "loop1"):
            w("        res = []")
            w("        while True:")
            w("            v = " + self.expr(it[1]))
            w("            if v is None:")
            w("                return res" + (" or None" if k == "loop1" else ""))
            w("            res.append(v)")
        elif k == "gather":
            w("        v = " + self.expr(it[2]))
            w("        if v is None:")
            w("            return None")
            w("        res = [v]")
            w("        while True:")
            w("            p = self.pos")
            w("            if %s is None:" % self.expr(it[1]))
            w("                return res")
            w("            v = " + self.expr(it[2]))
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
import ast as _A
from ast_expressions import Actions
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
    lines.append("\n\nclass Parser(Actions):")
    lines.append("    keywords = KEYWORDS\n")
    lines.append(code)
    lines.append(TRAILER)
    return "\n".join(lines)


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


if __name__ == "__main__":
    target = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1] / "extmod/vis/ast_parser.py"
    )
    target.write_text(ruff(generate()), encoding="utf-8")
