"""Emit the C twin of extmod/vis/ast_parser.py: examples/vis/peer/pegen/ast_parser.c.

It walks the same grammar with the same decisions as generate.Emitter: first
sets, fast paths, shared first items, left recursion as loops and the same memo
tables. Values follow the Python parser: None fails, a token is its index.
Actions stay Python: each one is a function in ast_parser._ACTIONS, and the C
rules call it with the values it names. So both parsers give the same trees.
"""

import ast as pyast
import re

import cactions as C
import generate as G

ANY = G.ANY
# Rules that the C runtime implements by hand.
_RULE_CALLS = {"strings": "strings_rule(p)"}
# Objects that the C runtime uses, first in _OBJECTS.
_FIXED = C.FIXED


class _Python(Exception):
    """An action that stays a Python function."""


def cname(text):
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class CEmitter(G.Emitter):
    """Write one C function per rule and per group, loop or gather."""

    def __init__(self, rules, memo, lead):
        super().__init__(rules, memo, lead)
        kinds = set(G._CLASSES.values()) | set(G._TOKENS.values()) | self.soft
        kinds |= set(re.findall(r"\('(?:tok|soft)', '([^']*)'\)", repr(rules)))
        # 0 is any other token text: it matches nothing.
        self.kinds = {k: i for i, k in enumerate(sorted(kinds), 1)}
        assert len(self.kinds) < 128
        self.sets = {}
        self.objects = {name: i for i, name in enumerate(_FIXED)}
        for cls, fields in C.FIELDS.items():
            assert G.FIELDS[cls] == fields, cls
        self.acts = {}
        self.count = 0
        self.helpers = []

    # Tests on the kind of a token.

    def kid(self, text):
        return "%d /* %s */" % (self.kinds[text], cname(text)[1:-1].replace("*/", "* /"))

    def ctest(self, f, at="p->pos"):
        f = tuple(sorted(f))
        if len(f) == 1:
            return "(p->k[%s] == %s)" % (at, self.kid(f[0]))
        if len(f) <= 3:
            return "(%s)" % " || ".join("p->k[%s] == %s" % (at, self.kid(x)) for x in f)
        return "IN(%s, p->k[%s])" % (self.cset(f), at)

    def cset(self, f):
        f = tuple(sorted(f))
        if f not in self.sets:
            self.sets[f] = "S%d" % len(self.sets)
        return self.sets[f]

    def cgate(self, it):
        if G.item_nullable(it, self.null) or self.token(it) is not None:
            return None
        f = self.item_first(it)
        if ANY in f or not f:
            return None
        if it[0] == "ref" and it[1] in self.pairs:
            return "(%s && %s)" % (self.ctest(f), self.ctest(self.pairs[it[1]], "p->pos + 1"))
        return self.ctest(f)

    def cexact(self, it):
        if it[0] == "ref" and it[1] in G._CLASSES:
            return self.ctest(self.classes(it[1]))
        if it[0] == "group" and all(len(items) == 1 for items, _ in it[1]):
            f = set()
            for items, _ in it[1]:
                x = items[0][1]
                if x[0] == "ref" and x[1] in G._CLASSES:
                    f |= self.classes(x[1])
                elif self.token(x) is not None:
                    f.add(self.token(x))
                else:
                    return None
            return self.ctest(f)
        return None

    # Calls.

    def cexpr(self, it):
        k = it[0]
        if k in ("tok", "soft"):
            return "tok(p, %s)" % self.kid(it[1])
        if k == "ref":
            name = it[1]
            if name in G._TOKENS:
                return "tok(p, %s)" % self.kid(G._TOKENS[name])
            if name in ("NAME", "NUMBER"):
                return "%s_(p)" % name
            if name in ("STRING", "FSTRING_START"):
                return "tok(p, %s)" % self.kid(G._CLASSES[name])
            if name in _RULE_CALLS:
                return _RULE_CALLS[name]
            assert name in self.rules, name
            return "r_%s(p)" % name
        if (
            k == "group"
            and len(it[1]) == 1
            and not it[1][0][1]
            and len(it[1][0][0]) == 1
            and it[1][0][0][0][1][0] not in ("pos", "neg", "forced", "cut")
        ):
            return self.cexpr(it[1][0][0][0][1])
        if k == "empty":
            return "mp_const_none"
        self.count += 1
        name = "h%d" % self.count
        self.helpers.append((name, it))
        return "%s(p)" % name

    def cguarded(self, it):
        g = self.cgate(it)
        return "(%s ? %s : mp_const_none)" % (g, self.cexpr(it)) if g else self.cexpr(it)

    def action(self, value, values):
        """C for the value of an alternative; registers a Python action when needed."""
        if value is None:
            return values[0] if len(values) == 1 else "mp_const_true"
        if value in values:
            return value
        if value == "None":
            return "mp_const_none"
        args = [v for v in values if re.search(r"\b%s\b" % re.escape(v), value)]
        native = self.native(value, args)
        if native is not None:
            return native
        key = (value, tuple(args))
        if key not in self.acts:
            self.acts[key] = len(self.acts)
        i = self.acts[key]
        if not args:
            return "act(p, %d, _m, 0, NULL)" % i
        return "act(p, %d, _m, %d, (mp_obj_t[]){%s})" % (i, len(args), ", ".join(args))

    def obj(self, name):
        """Index of a Python object the C rules need, in ast_parser._OBJECTS."""
        if name not in self.objects:
            self.objects[name] = len(self.objects)
        return "OBJ(%d)" % self.objects[name]

    def native(self, value, args):
        """C for an action that only builds nodes, lists and pairs, or None."""
        try:
            return self.cnode(pyast.parse(value, mode="eval").body, set(args))
        except _Python:
            return None

    def cnode(self, e, args):
        A = pyast
        if isinstance(e, A.Name):
            if e.id in args:
                return e.id
            if e.id == "_m":
                return "MP_OBJ_NEW_SMALL_INT(_m)"
            if e.id[1:] in G._SINGLETONS:
                return self.obj(e.id)
            raise _Python
        if isinstance(e, A.Constant):
            if e.value is None:
                return "mp_const_none"
            if e.value is True or e.value is False:
                return "mp_const_%s" % str(e.value).lower()
            if e.value is Ellipsis:
                return "MP_OBJ_FROM_PTR(&mp_const_ellipsis_obj)"
            if type(e.value) is int and 0 <= e.value < 1 << 20:
                return "MP_OBJ_NEW_SMALL_INT(%d)" % e.value
            raise _Python
        if isinstance(e, A.List) and not e.elts:
            return "mp_obj_new_list(0, NULL)"
        if isinstance(e, A.BoolOp) and isinstance(e.op, A.Or) and len(e.values) == 2:
            x, y = e.values
            if isinstance(y, A.List) and not y.elts:
                return "or_list(%s)" % self.cnode(x, args)
            raise _Python
        if isinstance(e, A.Attribute) and isinstance(e.value, A.Name) and e.value.id in args:
            return "mp_load_attr(%s, MP_QSTR_%s)" % (e.value.id, e.attr)
        if (
            isinstance(e, A.Subscript)
            and isinstance(e.slice, A.Constant)
            and type(e.slice.value) is int
            and 0 <= e.slice.value < 16
        ):
            return "mp_obj_subscr(%s, MP_OBJ_NEW_SMALL_INT(%d), MP_OBJ_SENTINEL)" % (
                self.cnode(e.value, args),
                e.slice.value,
            )
        if isinstance(e, A.IfExp):
            return "(%s ? %s : %s)" % (
                self.cbool(e.test, args),
                self.cnode(e.body, args),
                self.cnode(e.orelse, args),
            )
        if isinstance(e, A.Call) and not e.keywords:
            f = e.func
            if isinstance(f, A.Attribute) and isinstance(f.value, A.Name) and f.value.id == "self":
                return self.cself(f.attr, e.args, args)
            sub = [self.cnode(x, args) for x in e.args]
            cls = None
            if isinstance(f, A.Name) and f.id.startswith("_new_"):
                cls = f.id[5:]
            elif isinstance(f, A.Attribute) and isinstance(f.value, A.Name) and f.value.id == "_A":
                cls = f.attr
            if cls is not None:
                fields = G.FIELDS.get(cls, [])
                if len(fields) != len(sub):
                    raise _Python
                if not sub:
                    return "node(p, %s, 0, NULL, NULL)" % self.obj("_A." + cls)
                return "node(p, %s, %d, (const qstr[]){%s}, (mp_obj_t[]){%s})" % (
                    self.obj("_A." + cls),
                    len(sub),
                    ", ".join("MP_QSTR_" + x for x in fields),
                    ", ".join(sub),
                )
        raise _Python

    def cself(self, name, pargs, args):
        """C for a call of an Actions method in an action, or _Python."""
        A = pyast
        if name == "raise_error" and len(pargs) == 1:
            return "raise_error(%s)" % self.cmessage(pargs[0], args)
        if name == "check_barry_as_flufl":
            return "mp_const_false"
        if name == "at" and len(pargs) == 2:
            start = pargs[1]
            if isinstance(start, A.Name) and start.id == "_m":
                return "at(p, %s, _m)" % self.cnode(pargs[0], args)
            raise _Python
        if name not in C.NATIVE:
            raise _Python
        count, template = C.NATIVE[name]
        if len(pargs) != count:
            raise _Python
        if "{start}" in template:
            *pargs, start = pargs
            if not (isinstance(start, A.Name) and start.id == "_m"):
                raise _Python
        sub = [self.cnode(x, args) for x in pargs]
        # Python evaluates every argument; C evaluates the ones the template drops too.
        dropped = ["(void)%s" % x for i, x in enumerate(sub) if "{%d}" % i not in template]
        code = template.format(*sub, start="_m")
        return "(%s)" % ", ".join(dropped + [code]) if dropped else code

    def cmessage(self, e, args):
        """A C string for a constant message, or a choice between two."""
        A = pyast
        if isinstance(e, A.Constant) and isinstance(e.value, str):
            return cname(e.value)
        if isinstance(e, A.IfExp):
            return "(%s ? %s : %s)" % (
                self.cbool(e.test, args),
                self.cmessage(e.body, args),
                self.cmessage(e.orelse, args),
            )
        raise _Python

    def cbool(self, e, args):
        """A C condition for the test of a conditional expression."""
        A = pyast
        if isinstance(e, A.Compare) and len(e.ops) == 1:
            left, right = e.left, e.comparators[0]
            op = e.ops[0]
            if (
                isinstance(op, (A.Is, A.IsNot))
                and isinstance(right, A.Constant)
                and right.value is None
            ):
                eq = "!=" if isinstance(op, A.IsNot) else "=="
                return "(%s %s mp_const_none)" % (self.cnode(left, args), eq)
            if (
                isinstance(op, A.Eq)
                and isinstance(left, A.Call)
                and isinstance(left.func, A.Name)
                and left.func.id == "len"
                and len(left.args) == 1
                and isinstance(right, A.Constant)
                and type(right.value) is int
            ):
                return "(mp_obj_get_int(mp_obj_len(%s)) == %d)" % (
                    self.cnode(left.args[0], args),
                    right.value,
                )
        if (
            isinstance(e, A.Call)
            and isinstance(e.func, A.Name)
            and e.func.id == "isinstance"
            and len(e.args) == 2
        ):
            cls = e.args[1]
            if (
                isinstance(cls, A.Attribute)
                and isinstance(cls.value, A.Name)
                and cls.value.id == "_A"
            ):
                return "mp_obj_is_type(%s, MP_OBJ_TO_PTR(%s))" % (
                    self.cnode(e.args[0], args),
                    self.obj("_A." + cls.attr),
                )
        if (
            isinstance(e, A.Call)
            and isinstance(e.func, A.Attribute)
            and e.func.attr == "check_barry_as_flufl"
        ):
            return "false"
        raise _Python

    def python_objects(self):
        """Python source of _OBJECTS: the classes and singletons the C rules use."""
        names = sorted(self.objects, key=self.objects.get)
        return "\n_OBJECTS = (%s,)" % ", ".join(names)

    def python_actions(self):
        """Python source of the action functions and the _ACTIONS table."""
        out = []
        for (value, args), i in sorted(self.acts.items(), key=lambda x: x[1]):
            out.append("\n\ndef _a%d(%s):" % (i, ", ".join(("self", "_m") + args)))
            out.append("    return " + value)
        names = ["_a%d" % i for i in range(len(self.acts))]
        out.append("\n\n_ACTIONS = (%s)" % "".join(n + ", " for n in names).rstrip())
        return "\n".join(out)

    # Items. Each alternative runs in `do { ... } while (0)`; break fails it.

    def used_vars(self, items, value, first=0):
        names = [G.var_name(lab, n, value) for n, (lab, it) in enumerate(items, first)]
        kept = [
            nm for nm, (_, it) in zip(names, items) if it[0] not in ("cut", "pos", "neg", "forced")
        ]
        return names, kept

    def needed(self, value, kept):
        if value is None:
            return set(kept[:1]) if len(kept) == 1 else set()
        return {v for v in kept if re.search(r"\b%s\b" % re.escape(v), value)}

    def citem(self, var, it, w, use, gated=True, ind="        "):
        k = it[0]
        if k == "cut":
            w(ind + "_cut = 1;")
            return
        if k in ("pos", "neg", "forced"):
            inner = it[1]
            text = self.token(inner)
            if k == "forced":
                code = "tok(p, %s)" % self.kid(text) if text is not None else self.cexpr(inner)
                msg = "expected %s" % (text or "syntax").replace("\n", "newline")
                w(ind + "if (%s == mp_const_none) {" % code)
                w(ind + "    syntax_error(%s);" % cname(msg))
                w(ind + "}")
                return
            if text is not None:
                op = "!=" if k == "pos" else "=="
                w(ind + "if (p->k[p->pos] %s %s) {" % (op, self.kid(text)))
                w(ind + "    break;")
                w(ind + "}")
                return
            exact = self.cexact(inner)
            if exact is not None:
                w(ind + "if (%s(%s)) {" % ("!" if k == "pos" else "", exact))
                w(ind + "    break;")
                w(ind + "}")
                return
            w(ind + "{")
            w(ind + "    int _p = p->pos;")
            w(ind + "    bool _ok = %s == mp_const_none;" % self.cguarded(inner))
            w(ind + "    p->pos = _p;")
            w(ind + "    if (%s_ok) {" % ("" if k == "pos" else "!"))
            w(ind + "        break;")
            w(ind + "    }")
            w(ind + "}")
            return
        if k == "empty":
            if use:
                w(ind + "mp_obj_t %s = mp_const_none;" % var)
            return
        if k == "opt":
            text = self.token(it[1])
            if text is None:
                if use:
                    w(ind + "mp_obj_t %s = %s;" % (var, self.cguarded(it[1])))
                else:
                    g = self.cgate(it[1])
                    call = self.cexpr(it[1])
                    w(ind + ("if (%s) {" % g if g else "{"))
                    w(ind + "    %s;" % call)
                    w(ind + "}")
                return
            if use:
                w(ind + "mp_obj_t %s = mp_const_none;" % var)
            w(ind + "if (p->k[p->pos] == %s) {" % self.kid(text))
            if use:
                w(ind + "    %s = MP_OBJ_NEW_SMALL_INT(p->pos);" % var)
            w(ind + "    p->pos++;")
            w(ind + "}")
            return
        text = self.token(it)
        if text is not None:
            if use:
                w(ind + "mp_obj_t %s = MP_OBJ_NEW_SMALL_INT(p->pos);" % var)
            w(ind + "if (p->k[p->pos] != %s) {" % self.kid(text))
            w(ind + "    break;")
            w(ind + "}")
            w(ind + "p->pos++;")
            return
        g = self.cgate(it) if gated else None
        if g:
            w(ind + "if (!%s) {" % g)
            w(ind + "    break;")
            w(ind + "}")
        if use:
            w(ind + "mp_obj_t %s = %s;" % (var, self.cexpr(it)))
            w(ind + "if (%s == mp_const_none) {" % var)
        else:
            w(ind + "if (%s == mp_const_none) {" % self.cexpr(it))
        w(ind + "    break;")
        w(ind + "}")

    def csuccess(self, value, values, w, key, ind):
        v = self.action(value, values)
        if key is None:
            w(ind + "return %s;" % v)
        else:
            w(ind + "{")
            w(ind + "    mp_obj_t _v = %s;" % v)
            w(ind + "    memo_set(p, _m, %d, _v, p->pos);" % key)
            w(ind + "    return _v;")
            w(ind + "}")

    def calternative(self, items, action, key, fail, w):
        cut = any(it[0] == "cut" for _, it in items)
        value = G.CTrans(action).run() if action else None
        names, kept = self.used_vars(items, value)
        need = self.needed(value, kept)
        w("    {")
        if cut:
            w("        int _cut = 0;")
        w("        do {")
        gated = False
        if len(items) > 1 and items[0][1] == ("ref", "NAME"):
            nxt = self.token(items[1][1])
            if nxt is not None:
                w(
                    "            if (!%s || p->k[p->pos + 1] != %s) {"
                    % (self.ctest(self.classes("NAME")), self.kid(nxt))
                )
                w("                break;")
                w("            }")
                gated = True
        for n, (label, it) in enumerate(items):
            var = names[n]
            self.citem(var, it, w, var in need, not (gated and n == 0), "            ")
        self.csuccess(value, kept, w, key, "            ")
        w("        } while (0);")
        w("        p->pos = _m;")
        if cut:
            w("        if (_cut) {")
            for line in fail:
                w("            " + line)
            w("        }")
        w("    }")

    def cshared(self, head, group, w, key):
        w("    do {")
        self.citem("_f", head, w, True, True, "        ")
        w("        int _e = p->pos;")
        for n, (items, action) in enumerate(group):
            if n:
                w("        p->pos = _e;")
            value = G.CTrans(action).run() if action else None
            names, kept = self.used_vars(items, value)
            need = self.needed(value, kept)
            w("        do {")
            if names[0] in need:
                w("            mp_obj_t %s = _f;" % names[0])
            for i, (lab, it) in enumerate(items[1:], 1):
                self.citem(names[i], it, w, names[i] in need, True, "            ")
            self.csuccess(value, kept, w, key, "            ")
            w("        } while (0);")
        w("        (void)_e;")
        w("    } while (0);")
        w("    p->pos = _m;")

    def cfast(self, name, w, key):
        sets = self.fastpaths.get(name)
        if sets is None:
            return
        leaf = set(sets[1]) | {"(", ".", "["}
        n, z = self.kid("N"), self.kid("0")
        w("    {")
        w("        int _l = p->k[_m];")
        w(
            "        if ((_l == %s || _l == %s) && !IN(%s, p->k[_m + 1])) {"
            % (n, z, self.cset(leaf))
        )
        w("            mp_obj_t v = _l == %s ? NAME_(p) : NUMBER_(p);" % n)
        if key is not None:
            w("            memo_set(p, _m, %d, v, p->pos);" % key)
        w("            return v;")
        w("        }")
        w("        if (!IN(%s, p->k[_m])) {" % self.cset(sets[0]))
        w("            mp_obj_t v = r_primary(p);")
        w("            if (v == mp_const_none || !IN(%s, p->k[p->pos])) {" % self.cset(sets[1]))
        if key is not None:
            w("                memo_set(p, _m, %d, v, p->pos);" % key)
        w("                return v;")
        w("            }")
        w("            p->pp_m = _m;")
        w("            p->pp_v = v;")
        w("            p->pp_end = p->pos;")
        w("            p->pos = _m;")
        w("        }")
        w("    }")

    def memo_get(self, key, w):
        w("    {")
        w("        mp_obj_t _v;")
        w("        if (memo_get(p, _m, %d, &_v)) {" % key)
        w("            return _v;")
        w("        }")
        w("    }")

    def calts(self, alts, w, key=None, name=None):
        w("    int _m = p->pos;")
        w("    (void)_m;")
        if name == "assignment":
            w("    if (!assign_line(p, _m)) {")
            w("        return mp_const_none;")
            w("    }")
        if key is not None:
            self.memo_get(key, w)
        fail = (
            ["return mp_const_none;"]
            if key is None
            else ["memo_set(p, _m, %d, mp_const_none, _m);" % key, "return mp_const_none;"]
        )
        if name:
            self.cfast(name, w, key)
        i = 0
        while i < len(alts):
            j = i + 1
            head = alts[i][0][0][1] if alts[i][0] else None
            if head and head[0] == "ref" and head[1] in self.rules:
                while j < len(alts) and alts[j][0] and alts[j][0][0][1] == head:
                    j += 1
            group = alts[i:j]
            if len(group) > 1 and not any(it[0] == "cut" for items, _ in group for _, it in items):
                self.cshared(head, group, w, key)
            else:
                for items, action in group:
                    self.calternative(items, action, key, fail, w)
            i = j
        for line in fail:
            w("    " + line)

    def clr_rule(self, name, rec, base, w):
        memo = name not in G._NO_MEMO
        key = self.ids[name] if memo else None
        w("static mp_obj_t b_%s(P *p) {" % name)
        w("    int _m = p->pos;")
        if memo:
            self.memo_get(key, w)
        self.cfast(name, w, key)
        if name == "primary" and self.fastpaths:
            w("    if (p->pp_m == _m) {")
            w("        p->pos = p->pp_end;")
            w("        return p->pp_v;")
            w("    }")
        w("    mp_obj_t res = %s;" % self.cexpr(("group", base)))
        w("    if (res == mp_const_none) {")
        if memo:
            w("        memo_set(p, _m, %d, mp_const_none, _m);" % key)
        w("        return mp_const_none;")
        w("    }")
        w("    int _e;")
        w("    for (;;) {")
        w("        _e = p->pos;")
        gate = set()
        for items, _ in rec:
            gate |= self.seq_first([it for _, it in items[1:]])
        if gate and ANY not in gate:
            w("        if (!%s) {" % self.ctest(gate, "_e"))
            w("            break;")
            w("        }")
        w("        int _d = 0;")
        w("        mp_obj_t nxt = mp_const_none;")
        for n, (items, action) in enumerate(rec):
            ind = "            "
            if n:
                w("        if (!_d) {")
                w("            p->pos = _e;")
                ind = "                "
            value = G.CTrans(action).run() if action else None
            names, kept = self.used_vars(items, value)
            need = self.needed(value, kept)
            w(ind[:-4] + "do {")
            if names[0] in need:
                w(ind + "mp_obj_t %s = res;" % names[0])
            for i, (lab, it) in enumerate(items[1:], 1):
                self.citem(names[i], it, w, names[i] in need, True, ind)
            w(ind + "nxt = %s;" % self.action(value, kept))
            w(ind + "_d = 1;")
            w(ind[:-4] + "} while (0);")
            if n:
                w("        }")
        w("        (void)_d;")
        w("        if (nxt == mp_const_none) {")
        w("            break;")
        w("        }")
        w("        res = nxt;")
        w("    }")
        w("    p->pos = _e;")
        if memo:
            w("    memo_set(p, _m, %d, res, _e);" % key)
        w("    return res;")
        w("}")
        w("")

    def crule(self, name, alts, w):
        self.cbody(name, alts, w)
        # CPython's pegen counts each rule call against MAXSTACK; a left-recursive
        # rule counts twice, for the rule and its _raw function.
        n = 2 if name in self.lead else 1
        w("static mp_obj_t r_%s(P *p) {" % name)
        w("    enter(p, %d);" % n)
        w("    mp_obj_t v = b_%s(p);" % name)
        w("    p->level -= %d;" % n)
        w("    return v;")
        w("}")
        w("")

    def cbody(self, name, alts, w):
        split = self.direct_lr(name, alts) if name in self.lead else None
        if split:
            self.clr_rule(name, split[0], split[1], w)
            return
        if name in self.lead:
            key = self.ids[name]
            w("static mp_obj_t b_%s(P *p) {" % name)
            w("    int mark = p->pos;")
            w("    mp_obj_t last = mp_const_none;")
            w("    if (memo_get(p, mark, %d, &last)) {" % key)
            w("        return last;")
            w("    }")
            w("    memo_set(p, mark, %d, mp_const_none, mark);" % key)
            w("    int end = mark;")
            w("    for (;;) {")
            w("        p->pos = mark;")
            w("        mp_obj_t res = l_%s(p);" % name)
            w("        if (res == mp_const_none || p->pos <= end) {")
            w("            break;")
            w("        }")
            w("        last = res;")
            w("        end = p->pos;")
            w("        memo_set(p, mark, %d, res, end);" % key)
            w("    }")
            w("    p->pos = end;")
            w("    return last;")
            w("}")
            w("")
            w("static mp_obj_t l_%s(P *p) {" % name)
            self.calts(alts, w, name=name)
        else:
            w("static mp_obj_t b_%s(P *p) {" % name)
            key = self.ids[name] if name in self.memo and name not in G._NO_MEMO else None
            self.calts(alts, w, key, name)
        w("}")
        w("")

    def chelper(self, name, it, w):
        w("static mp_obj_t %s(P *p) {" % name)
        k = it[0]
        if k == "group":
            self.calts(it[1], w)
        elif k == "opt":
            w("    return %s;" % self.cguarded(it[1]))
        elif k in ("loop0", "loop1"):
            w("    mp_obj_t res = MP_OBJ_NULL;")
            w("    for (;;) {")
            w("        mp_obj_t v = %s;" % self.cguarded(it[1]))
            w("        if (v == mp_const_none) {")
            if k == "loop1":
                w("            return res == MP_OBJ_NULL ? mp_const_none : res;")
            else:
                w("            return res == MP_OBJ_NULL ? mp_obj_new_list(0, NULL) : res;")
            w("        }")
            w("        res = append(res, v);")
            w("    }")
        elif k == "gather":
            w("    mp_obj_t v = %s;" % self.cguarded(it[2]))
            w("    if (v == mp_const_none) {")
            w("        return mp_const_none;")
            w("    }")
            w("    mp_obj_t res = append(MP_OBJ_NULL, v);")
            w("    for (;;) {")
            w("        int q = p->pos;")
            sep = self.token(it[1])
            if sep is not None:
                w("        if (p->k[q] != %s) {" % self.kid(sep))
                w("            return res;")
                w("        }")
                w("        p->pos = q + 1;")
            else:
                w("        if (%s == mp_const_none) {" % self.cexpr(it[1]))
                w("            return res;")
                w("        }")
            w("        v = %s;" % self.cguarded(it[2]))
            w("        if (v == mp_const_none) {")
            w("            p->pos = q;")
            w("            return res;")
            w("        }")
            w("        res = append(res, v);")
            w("    }")
        else:
            raise ValueError(it)
        w("}")
        w("")

    def generate(self, roots):
        body = []
        w = body.append
        for name, alts in self.rules.items():
            self.crule(name, alts, w)
        done = 0
        while done < len(self.helpers):
            name, it = self.helpers[done]
            done += 1
            self.chelper(name, it, w)
        protos = ["static mp_obj_t r_%s(P *p);" % n for n in self.rules]
        protos += ["static mp_obj_t l_%s(P *p);" % n for n in self.rules if self.is_leader(n)]
        protos += ["static mp_obj_t %s(P *p);" % n for n, _ in self.helpers]
        sets = []
        for f, v in sorted(self.sets.items(), key=lambda x: int(x[1][1:])):
            words = [0, 0, 0, 0]
            for x in f:
                i = self.kinds[x]
                words[i >> 5] |= 1 << (i & 31)
            sets.append(
                "static const uint32_t %s[4] = {%s};"
                % (v, ", ".join("0x%08xu" % x for x in words))
            )
        kinds = ["    %s," % cname(k) for k in sorted(self.kinds, key=self.kinds.get)]
        soft = sorted(self.kinds[s] for s in self.soft)
        out = [CHEADER]
        out.append("#define KIND_COUNT %d" % (len(self.kinds) + 1))
        out.append("#define K_NAME %d" % self.kinds["N"])
        out.append("#define K_NUMBER %d" % self.kinds["0"])
        out.append("#define K_NEWLINE %d" % self.kinds["\n"])
        out.append("#define K_END %d" % self.kinds[""])
        out.append("#define K_INDENT %d" % self.kinds["<indent>"])
        out.append("#define K_DEDENT %d" % self.kinds["<dedent>"])
        out.append("#define K_STRING %d" % self.kinds["S"])
        out.append("#define K_FSTRING %d" % self.kinds["F"])
        out.append("#define STRINGS_MEMO %d" % (max(self.ids.values()) + 1))
        out.append("#define IS_SOFT(k) (%s)" % " || ".join("(k) == %d" % s for s in soft))
        out.append('static const char *const kind_text[] = {\n    "\\x7f<other>",')
        out += kinds
        out.append("};")
        out.append("")
        out += sets
        out.append("")
        out.append(CRUNTIME)
        out.append(C.CACTIONS)
        if self.acts:
            out.append(CACT)
        out += protos
        out.append("")
        out += body
        out.append(
            "static mp_obj_t (*const roots[])(P *p) = {%s};" % ", ".join("r_%s" % r for r in roots)
        )
        out.append(CFOOTER)
        return "\n".join(out)

    def is_leader(self, name):
        return name in self.lead and not self.direct_lr(name, self.rules[name])


CHEADER = """// Generated by tools/vis-pegen/generate.py from CPython v3.12.12 Grammar/python.gram.
// Do not edit. Copyright (c) 2001-2023 Python Software Foundation (PSF-2.0; see
// tools/vis-pegen/LICENSE). The C twin of extmod/vis/ast_parser.py: the same
// rules, with the actions left in Python (ast_parser._ACTIONS).

#include <string.h>

#include "py/objlist.h"
#include "py/objtype.h"
#include "py/parsenum.h"
#include "py/runtime.h"
#include "py/stackctrl.h"
"""

CRUNTIME = r"""typedef struct {
    int rule;
    int end;
    int next;
    mp_obj_t value;
} memo_t;

typedef struct {
    mp_obj_t self;
    const mp_obj_t *acts;
    const mp_obj_t *objs;
    const mp_obj_t *toks;
    const mp_obj_t *texts;
    mp_map_t *names;
    mp_obj_t assigns;
    const uint8_t *k;
    mp_obj_t *leaf;
    int *head;
    memo_t *pool;
    int used;
    int cap;
    int pos;
    int level;
    int pp_m;
    int pp_end;
    mp_obj_t pp_v;
} P;

#define IN(set, k) (((set)[(k) >> 5] >> ((k) & 31)) & 1)
#define OBJ(i) (p->objs[i])
#define IS_WS(k) ((k) == K_NEWLINE || (k) == K_INDENT || (k) == K_DEDENT || (k) == K_END)

static bool memo_get(P *p, int pos, int rule, mp_obj_t *value) {
    for (int i = p->head[pos]; i >= 0; i = p->pool[i].next) {
        if (p->pool[i].rule == rule) {
            p->pos = p->pool[i].end;
            *value = p->pool[i].value;
            return true;
        }
    }
    return false;
}

static void memo_set(P *p, int pos, int rule, mp_obj_t value, int end) {
    for (int i = p->head[pos]; i >= 0; i = p->pool[i].next) {
        if (p->pool[i].rule == rule) {
            p->pool[i].value = value;
            p->pool[i].end = end;
            return;
        }
    }
    if (p->used == p->cap) {
        p->pool = m_renew(memo_t, p->pool, p->cap, p->cap * 2);
        p->cap *= 2;
    }
    memo_t *m = &p->pool[p->used];
    m->rule = rule;
    m->end = end;
    m->value = value;
    m->next = p->head[pos];
    p->head[pos] = p->used++;
}

static mp_obj_t append(mp_obj_t list, mp_obj_t value) {
    if (list == MP_OBJ_NULL) {
        return mp_obj_new_list(1, &value);
    }
    mp_obj_list_append(list, value);
    return list;
}

// CPython's pegen MAXSTACK, with its error. The C stack check stays for
// threads with small stacks.
#define MAXSTACK 6000

static void enter(P *p, int n) {
    MP_STACK_CHECK();
    p->level += n;
    if (p->level > MAXSTACK) {
        mp_raise_msg(&mp_type_MemoryError,
            MP_ERROR_TEXT("Parser stack overflowed - Python source too complex to parse"));
    }
}

static MP_NORETURN void syntax_error(const char *msg) {
    nlr_raise(mp_obj_new_exception_arg1(&mp_type_SyntaxError,
        mp_obj_new_str(msg, strlen(msg))));
}

static void sync_pos(P *p) {
    // An f-string field has no Python parser.
    if (p->self != MP_OBJ_NULL) {
        mp_store_attr(p->self, MP_QSTR_pos, MP_OBJ_NEW_SMALL_INT(p->pos));
    }
}

static mp_obj_t tok(P *p, int kind) {
    int pos = p->pos;
    if (p->k[pos] != kind) {
        return mp_const_none;
    }
    p->pos = pos + 1;
    return MP_OBJ_NEW_SMALL_INT(pos);
}

// Nodes. AST classes have no __setattr__ or field descriptors, so setting a
// member is `node.field = value`, in the same order as the Python parser.
static void put(mp_obj_t node, qstr field, mp_obj_t value) {
    mp_obj_instance_t *o = MP_OBJ_TO_PTR(node);
    mp_map_lookup(&o->members, MP_OBJ_NEW_QSTR(field), MP_MAP_LOOKUP_ADD_IF_NOT_FOUND)->value = value;
}

static mp_obj_t node(P *p, mp_obj_t cls, size_t n, const qstr *fields, const mp_obj_t *values) {
    (void)p;
    const mp_obj_type_t *native_base;
    mp_obj_t o = MP_OBJ_FROM_PTR(mp_obj_new_instance(MP_OBJ_TO_PTR(cls), &native_base));
    for (size_t i = 0; i < n; i++) {
        put(o, fields[i], values[i]);
    }
    return o;
}

static void locate(P *p, mp_obj_t o, int first, int last) {
    size_t n;
    mp_obj_t *a, *b;
    mp_obj_get_array(p->toks[first], &n, &a);
    mp_obj_get_array(p->toks[last], &n, &b);
    put(o, MP_QSTR_lineno, a[1]);
    put(o, MP_QSTR_col_offset, a[2]);
    put(o, MP_QSTR_end_lineno, b[3]);
    put(o, MP_QSTR_end_col_offset, b[4]);
}

// Actions.at: from start to the last token before p->pos that is not layout.
static mp_obj_t at(P *p, mp_obj_t o, int start) {
    int end = p->pos - 1;
    while (end > 0 && IS_WS(p->k[end])) {
        end--;
    }
    locate(p, o, start, end);
    return o;
}

static mp_obj_t or_list(mp_obj_t x) {
    return x == mp_const_none ? mp_obj_new_list(0, NULL) : x;
}

static mp_obj_t singleton_seq(mp_obj_t x) {
    return mp_obj_new_list(1, &x);
}

static mp_obj_t seq_insert_in_front(mp_obj_t x, mp_obj_t seq) {
    mp_obj_t out = mp_obj_new_list(1, &x);
    if (mp_obj_is_true(seq)) {
        out = mp_binary_op(MP_BINARY_OP_ADD, out, seq);
    }
    return out;
}

static mp_obj_t seq_append_to_end(mp_obj_t seq, mp_obj_t x) {
    mp_obj_t one = mp_obj_new_list(1, &x);
    return mp_obj_is_true(seq) ? mp_binary_op(MP_BINARY_OP_ADD, seq, one) : one;
}

// Leaves, made once per token like Actions.NAME and Actions.NUMBER.
static mp_obj_t NAME_(P *p) {
    int pos = p->pos;
    int k = p->k[pos];
    if (k != K_NAME && !IS_SOFT(k)) {
        return mp_const_none;
    }
    mp_obj_t o = p->leaf[pos];
    if (o == MP_OBJ_NULL) {
        mp_obj_t text = p->texts[pos];
        if (p->names != NULL) {
            mp_map_elem_t *e = mp_map_lookup(p->names, text, MP_MAP_LOOKUP);
            if (e != NULL) {
                text = e->value;
            }
        }
        mp_obj_t values[2] = {text, OBJ(2)};
        o = p->leaf[pos] = node(p, OBJ(0), 2, (const qstr[]){MP_QSTR_id, MP_QSTR_ctx}, values);
        locate(p, o, pos, pos);
    }
    p->pos = pos + 1;
    return o;
}

static mp_obj_t NUMBER_(P *p) {
    int pos = p->pos;
    if (p->k[pos] != K_NUMBER) {
        return mp_const_none;
    }
    mp_obj_t o = p->leaf[pos];
    if (o == MP_OBJ_NULL) {
        size_t len;
        const char *s = mp_obj_str_get_data(p->texts[pos], &len);
        bool plain = len == 1 || s[0] != '0';
        for (size_t i = 0; i < len && plain; i++) {
            plain = s[i] >= '0' && s[i] <= '9';
        }
        mp_obj_t values[2] = {
            plain ? mp_parse_num_integer(s, len, 10, NULL) : mp_call_function_1(OBJ(3), p->texts[pos]),
            mp_const_none,
        };
        o = p->leaf[pos] = node(p, OBJ(1), 2, (const qstr[]){MP_QSTR_value, MP_QSTR_kind}, values);
        locate(p, o, pos, pos);
    }
    p->pos = pos + 1;
    return o;
}

// The tokenizer lists the NEWLINEs of lines that can hold an assignment.
static bool assign_line(P *p, int start) {
    if (p->assigns == mp_const_none) {
        return true;
    }
    int i = start;
    while (p->k[i] != K_NEWLINE) {
        if (p->k[i] == K_END) {
            mp_raise_ValueError(NULL);
        }
        i++;
    }
    return mp_obj_is_true(mp_binary_op(MP_BINARY_OP_CONTAINS, p->assigns, MP_OBJ_NEW_SMALL_INT(i)));
}

static uint8_t kind_of(mp_obj_t text) {
    size_t len;
    const char *s = mp_obj_str_get_data(text, &len);
    for (size_t i = 1; i < KIND_COUNT; i++) {
        if (strlen(kind_text[i]) == len && memcmp(kind_text[i], s, len) == 0) {
            return i;
        }
    }
    return 0;
}
"""

CACT = r"""// A Python action, for an action without a C twin.
static mp_obj_t act(P *p, int i, int start, size_t n, const mp_obj_t *values) {
    mp_obj_t args[2 + 8];
    assert(n <= 8);
    args[0] = p->self;
    args[1] = MP_OBJ_NEW_SMALL_INT(start);
    for (size_t j = 0; j < n; j++) {
        args[2 + j] = values[j];
    }
    sync_pos(p);
    return mp_call_function_n_kw(p->acts[i], 2 + n, 0, args);
}
"""

CFOOTER = r"""
// Token kinds of a parser, computed once and kept on it as bytes.
static const uint8_t *kinds(mp_obj_t self) {
    mp_obj_t dest[2];
    mp_load_method_maybe(self, MP_QSTR__kinds, dest);
    if (dest[0] == MP_OBJ_NULL) {
        size_t n;
        mp_obj_t *items;
        mp_obj_list_get(mp_load_attr(self, MP_QSTR_cls), &n, &items);
        vstr_t v;
        vstr_init_len(&v, n + 2);
        for (size_t i = 0; i < n; i++) {
            v.buf[i] = kind_of(items[i]);
        }
        v.buf[n] = v.buf[n + 1] = K_END;
        dest[0] = mp_obj_new_bytes_from_vstr(&v);
        mp_store_attr(self, MP_QSTR__kinds, dest[0]);
    }
    mp_buffer_info_t buf;
    mp_get_buffer_raise(dest[0], &buf, MP_BUFFER_READ);
    return buf.buf;
}

static const mp_obj_t *items(mp_obj_t seq) {
    size_t n;
    mp_obj_t *out;
    mp_obj_get_array(seq, &n, &out);
    return out;
}

// run(parser, root, (actions, objects)): parse one start rule from parser.pos.
static mp_obj_t vis_pegen_run(mp_obj_t self, mp_obj_t root, mp_obj_t tables) {
    P p;
    const mp_obj_t *t = items(tables);
    size_t n = mp_obj_get_int(mp_obj_len(mp_load_attr(self, MP_QSTR_cls)));
    p.self = self;
    p.acts = items(t[0]);
    p.objs = items(t[1]);
    p.toks = items(mp_load_attr(self, MP_QSTR_tokens));
    p.texts = items(mp_load_attr(self, MP_QSTR_text));
    mp_obj_t names = mp_load_attr(self, MP_QSTR_names);
    p.names = mp_obj_is_true(names) ? mp_obj_dict_get_map(names) : NULL;
    p.assigns = mp_load_attr(self, MP_QSTR_assigns);
    p.k = kinds(self);
    p.leaf = m_new0(mp_obj_t, n + 2);
    p.head = m_new(int, n + 2);
    memset(p.head, 0xff, (n + 2) * sizeof(int));
    p.cap = 64;
    p.used = 0;
    p.pool = m_new(memo_t, p.cap);
    p.pos = mp_obj_get_int(mp_load_attr(self, MP_QSTR_pos));
    p.level = 0;
    p.pp_m = -1;
    p.pp_end = 0;
    p.pp_v = mp_const_none;
    mp_obj_t value = roots[mp_obj_get_int(root)](&p);
    sync_pos(&p);
    m_del(mp_obj_t, p.leaf, n + 2);
    m_del(int, p.head, n + 2);
    m_del(memo_t, p.pool, p.cap);
    return value;
}
static MP_DEFINE_CONST_FUN_OBJ_3(vis_pegen_run_obj, vis_pegen_run);

static const mp_rom_map_elem_t vis_pegen_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__vis_pegen) },
    { MP_ROM_QSTR(MP_QSTR_run), MP_ROM_PTR(&vis_pegen_run_obj) },
};
static MP_DEFINE_CONST_DICT(vis_pegen_globals, vis_pegen_globals_table);

const mp_obj_module_t vis_pegen_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&vis_pegen_globals,
};

MP_REGISTER_MODULE(MP_QSTR__vis_pegen, vis_pegen_module);
"""
