"""Generate JSONL fixtures from CPython 3.12 or compare a staged interpreter.

python3.12 tools/vis-ast.py --emit > /tmp/ast.jsonl
python3.12 tools/vis-ast.py /path/to/micropython [--locations] [--roundtrip]
python3.12 tools/vis-ast.py /path/to/micropython --fuzz 20000 --seed 312
No fixture source is executed. A failing input is printed with its first difference.
"""

import argparse
import ast
import json
import random
import re
from pathlib import Path
import subprocess
import sys
from itertools import product


def cases():
    for left, right in product("+ - * @ / // % ** << >> | ^ & and or == < in".split(), repeat=2):
        yield "eval", f"a {left} b {right} c"
    for expr in (
        "None",
        "True",
        "...",
        "π",
        '"α"',
        "0xCA_FE",
        "1.2e-6",
        "-3",
        "a[1:3:2]",
        "obj.method(x, *xs, key=y, **opts)",
        "[i for i in xs if i]",
        "{i:j for i,j in rows}",
        "(x := 1)",
        "lambda x, /, *, y=0: x+y",
        'f"{name!r:>10}"',
        "await f()",
        "a if b else c",
    ):
        yield "eval", expr
        yield "exec", "result = (" + expr + ")\n"
    for stmt in (
        "pass",
        "del a[1]",
        "raise E() from err",
        "assert ok, msg",
        "import a.b as c",
        "from ..x import y",
        "x: list[int] = []",
        "x, *y = values",
        "a @= b",
        "if x:\n    pass\nelse:\n    pass",
        "while x:\n    break",
        "for i in items:\n    continue",
        "with open(path) as f:\n    pass",
        "try:\n    x()\nexcept* E as e:\n    pass",
        "def f(x=1):\n    return x",
        "async def f():\n    await g()",
        "class A(B):\n    pass",
        "match x:\n    case [a, *rest] if a:\n        pass",
        "type Pair[T] = tuple[T, T]",
    ):
        yield "exec", stmt + "\n"
    for stmt in (
        "def g():\n    global a\n    yield from xs\n    yield 1",
        "def f():\n    nonlocal name\n    return",
        "async def f():\n    async for x in it:\n        async with x:\n            pass",
        "try:\n    pass\nexcept ValueError:\n    pass\nfinally:\n    pass",
        "def generic[T: int, *Ts, **P](x: T) -> T:\n    return x",
        "@deco(1)\nclass C[T](Base, metaclass=M):\n    pass",
    ):
        yield "exec", stmt + "\n"
    for pat in (
        "None",
        "True",
        "1 | 2",
        "Point(x, y=z)",
        '{"x": x, **rest}',
        "(a, b) as pair",
        "Colors.BLUE",
        "_",
    ):
        yield "exec", f"match obj:\n    case {pat}: pass\n"
    for expr in (
        "a != b",
        "a <= b",
        "a >= b",
        "a > b",
        "a is not b",
        "a not in b",
        "a is b",
        "+a",
        "~a",
        "not a",
        "{a,b}",
        "{x for x in it}",
        "(x for x in it)",
        'b"foo"',
        "lambda *a, **k: (a, k)",
        "a[1, ..., :]",
        'f"{x=}"',
    ):
        yield "eval", expr
    yield "eval", '{"x": 1, **rest}'
    yield "exec", "x = 1  # type: ignore[attr-defined]\n"
    for bad in ("1 +", "x =", "f(,)", "a if b", "class", "for x in : pass", "def f(:", "01"):
        yield "exec", bad
    yield "single", "x = 42\n"
    yield "func_type", "(int, str) -> bool"

    # Systematically exercise parentheses, precedence and UTF-8 byte offsets.
    operators = ("+", "-", "*", "/", "**", "and", "or", "==", "<", "is not", "<<", "|")
    for first, second in product(operators, repeat=2):
        yield "eval", f"(α {first} b) {second} c"
        yield "eval", f"a {first} (β {second} c)"
    for expr, wrapper in product(
        (
            "-x",
            "not x",
            "a + b",
            "a or b",
            "a if b else c",
            "(x := 2)",
            "lambda a: a",
            "f(x, *xs)",
            "obj[1:3]",
            "x < y < z",
            "π",
            "await g()",
        ),
        (
            "[{}]",
            "({})[0]",
            "f({})",
            "f(x={})",
            "lambda: {}",
            "({}) + 1",
            '{{"x": {}}}',
            "[{} for i in xs]",
            "({}).name",
            "({}) if x else y",
        ),
    ):
        yield "eval", wrapper.format(expr)
    for pat, guard in product(
        ("[a, *rest]", "C(x, z=y)", "1 | 2 | 3", '{"name": arg}', "True", "[]", "C() as obj"),
        ("", " if a", " if (x := f())"),
    ):
        yield "exec", f"match value:\n    case {pat}{guard}: pass\n"


def boundaries():
    for op in ("+", "**", "//", "or", "and", "is", "not in", "!=", "@", "^", "<=", ">>"):
        for x in (
            "(x := 2)",
            "(lambda: 5)",
            "(a and b)",
            "(val if c else x)",
            "(a,b)",
            "(await f())",
            "(α < β)",
            "(-a)",
            "(x ** y)",
        ):
            for s in (f"{x} {op} z", f"z {op} {x}"):
                yield "eval", s
    for pat in [
        "None",
        "A()",
        "A(x, z = [a,*b])",
        "A(x=1, y=2)",
        "[a] | [b]",
        "(1 | 2) as y",
        "[x,*others]",
        '{"key": x, **rest}',
        "-1+2j",
        "pkg.Name",
        "1, 2",
        "(a,)",
        "[_]",
        "A.B(C(1),y=2)",
    ]:
        for cond in ("", " if True", " if (z := ok)"):
            yield "exec", (f"match obj:\n case {pat}{cond}:\n  pass\n")
    for s in (
        "{n=}",
        "{n = !s}",
        '{d["x"]}',
        "{x:{w}.{p}f}",
        "{{x}}{x}",
        "{x!a}",
        "{x=:.2f}",
        "{x # comment\n}",
        "{1+2}",
        "{x!=3}",
        '{"x"}',
        "{val!r:>3}",
        "{a} {b}",
        "{x!z}",
        "{x)(y}",
        "{x:{w)(z}}",
        "{}",
        "{x:}",
        "{x:\n}",
        "{val:{n}}",
    ):
        for q in ['"', "'", '"""']:
            yield "eval", "f" + q + s + q
    for s in (
        "1__0",
        "1_",
        "00_1",
        "0b2",
        "1e",
        "0xz",
        "1 +",
        "0x_FF",
        "0b_10",
        "3j",
        "1e-300",
        "π",
        "K",
        "𝒳",
        "é",
        "a[::]",
        "f(a=1,2)",
        "f(a=1,a=2)",
        "f(*a, b=1, *c)",
        "f(**d,*a)",
        "[a, *b]",
        "a := 1",
        "(x for x in xs if x)",
        "{x async for x in xs}",
        "yield 3",
        "await await x",
        "a if b else lambda: x",
        "lambda a, /, b=3,*, c: a",
        "lambda x=1,y: x",
        "...",
        "True and False or None",
        'b"xyz" "a"',
        'u"é"',
        'r"abc"',
        '"α" "β"',
        "a[1, *xs]",
        "a[(*xs,)]",
        "obj.class",
        "[i for i in x, y]",
        "[*i for i in x]",
        "(x:=1,2)",
    ):
        yield "eval", s
    for s in [
        "type Alias[T] = list[T]",
        "type Fn[**P, T] = Callable[P,T]",
        "def f[T: (str, bytes)](a:T)->T: return a",
        "class C[T](list[T]): pass",
        "async def f():\n async with a as b, c as d: await g()",
        "try: pass\nexcept* Exception as e: pass",
        "try: pass\nexcept* X: pass\nexcept Y: pass",
        "@pkg.dec(1)\nasync def foo(x, /, *, y=1): return x",
        "global x, y",
        "del f()",
        "1 = 2",
        "a, *b, *c = seq",
        "for 3 in xs: pass",
        "def f(a=2,b): pass",
        "if 1: pass; else: pass",
        "with (a as x,b as y,): pass",
        "from ...pkg import (a, b as c,)",
        "x=1 # type: int",
        "x=1 # type: ignore[attr-defined]",
        "a=1; b=2\n",
        "if x:\n	pass\n",
        "x=(\n  42\n)\r\n",
        "x=1\\\n +2",
        "def f(a, # type: int\n b # type: str\n): pass",
    ]:
        yield "exec", s + "\n"

    # Exercise the same target under distinct binding and deletion rules.
    for target, stmt in product(
        (
            "(x)",
            "x, *y",
            "[x, [y, z]]",
            "obj[1:2]",
            "π.attr",
            "x + y",
            "f()",
            "None",
            "(x := 1)",
            "*x",
            "()",
        ),
        (
            "{} = value",
            "{} += value",
            "del {}",
            "for {} in items: pass",
            "with ctx as {}: pass",
            "[x for {} in xs]",
            "{}: T = x",
        ),
    ):
        yield "exec", stmt.format(target) + "\n"

    for params, form in product(
        (
            "x, /",
            "x=1, /, y",
            "x, /, y=2, *, z",
            "*args, y, **kw",
            "*, y=1, **kw",
            "x=(lambda: 1), /, *, y=None",
            "/, x",
            "x, /, /",
            "*, **kw",
            "**kw, y",
            "x, *",
        ),
        ("lambda {}: x", "def f({}): return x", "async def f({}): return x"),
    ):
        yield "eval" if form.startswith("lambda") else "exec", form.format(params)

    for element, clause, wrapper in product(
        ("x", "(y := x)", "x if p else y", "*xs", "x: y", "**d"),
        (
            "for x in xs",
            "async for x in xs if await p(x)",
            "for x, y in rows if x if y",
            "for x in xs if (z := x) for y in z",
            "for x in xs, ys",
            "for x in xs if",
        ),
        ("[{}]", "{{{}}}", "({})", "f({})", "f({}, y)"),
    ):
        yield "eval", wrapper.format(f"{element} {clause}")

    for field, conversion, spec in product(
        ("π", 'a["k"]', "(x := 42)", "x != 1", "x # comment\n"),
        ("", "=", "!r", " = !s", "!rr"),
        ("", ":>4", ":{w}.{p}f", ":{w:02}", ":{w:{p}}"),
    ):
        yield "eval", 'f"{' + field + conversion + spec + '}"'

    for pattern, wrapper in product(
        (
            "1 | 2",
            "pkg.C(x)",
            "[a, *rest]",
            "-1+2j",
            "x as alias",
            "x as _",
            "{**_}",
            "C(x=a, b)",
            "*rest",
            "1 |",
        ),
        ("{}", "[{}, tail]", "C(key={})", '{{"π": {}}}'),
    ):
        yield "exec", f"match obj:\n    case {wrapper.format(pattern)}: pass\n"

    for params, declaration in product(
        ("T", "T: (str, bytes)", "T, *Ts, **P", "T,", "", "*", "*Ts: int", "T = int"),
        ("type A[{}] = list[T]", "class A[{}](Base): pass", "def f[{}](x: T) -> T: return x"),
    ):
        yield "exec", declaration.format(params) + "\n"


_CLOSE = str.maketrans("([{", ")]}")


def limits():
    # CPython's limits: 200 open brackets in the tokenizer, MAXSTACK 6000 parser
    # levels. Compared by error or node count: deep trees are too deep to dump.
    for depth in (100, 150, 199, 200, 201):
        for left, right in (("(", ")"), ("[", "]"), ("{", "}"), ("f(", ")")):
            yield "eval", left * depth + "1" + right * depth
        mixed = "[{(" * 67
        yield "eval", mixed[:depth] + "1" + mixed[:depth].translate(_CLOSE)[::-1]
        yield "exec", "x = " + "[" * depth + "]" * depth + "\n"
        yield "exec", "x = " + "[\n" * depth + "]" * depth + "\n"
    for depth in (1000, 5000, 7000):
        for prefix in ("-", "~", "+", "not "):
            yield "eval", prefix * depth + "x"
        yield "eval", "a if b else " * depth + "c"
        yield "exec", "x = " + "-" * depth + "1\n"
    for depth in (1000, 2500, 3500):
        yield "eval", "lambda:" * depth + "1"
        yield "eval", "2" + "**2" * depth
    for depth in (1000, 5000):
        for item in ("+1", ".b", "()", "[0]", "(x)", "<y"):
            yield "eval", "a" + item * depth


def productions():
    # Read flat alternatives from the pinned grammar. Skip PEG predicates,
    # groups and gathers. Take one item for + and include trailing optionals.
    grammar = Path(__file__).with_name("vis-pegen").joinpath("python.gram").read_text()
    rules = {}
    active = False
    for line in grammar.splitlines():
        header = re.match(r"^(\w+)\[([^]]+)\](?: \(memo\))?:(.*)", line)
        if header:
            name, kind, line = header.groups()
            active = kind in ("expr_ty", "CmpopExprPair*", "stmt_ty")
        elif not line.startswith("    | "):
            continue
        if not active or name.startswith("invalid_"):
            continue
        rhs = re.sub(r" \{ [^{}]* \}", "", line.strip().removeprefix("|")).split(" {")[0].strip()
        rhs = re.sub(r"\b\w+=", "", rhs)
        rhs = rhs.replace("[lambda_params]", "").replace("[arguments]", "")
        rhs = re.sub(r" \[([^]]+)\]$", r" \1", rhs)
        tokens = rhs.split()
        if (
            tokens
            and "invalid_" not in rhs
            and all(re.fullmatch(r'''\w+\+?|'[^']+'|"\w+"''', t) for t in tokens)
        ):
            rules.setdefault(name, []).append([t.removesuffix("+") for t in tokens])
    return rules


def fuzz(count, seed, depth):
    rng = random.Random(seed)
    rules = productions()
    leaves = {
        "NAME": ("x", "abc", "π", "match"),
        "NUMBER": ("0", "42", "1j", "1.2e-6"),
        "AWAIT": ("await",),
    }
    atoms = ["x", "π", "1", "0xCA_FE", "True", "...", '"α"', "None", 'f"{x}"']
    roots = (
        "expression lambdef inversion comparison bitwise_or bitwise_xor bitwise_and "
        "shift_expr sum term factor power await_primary primary star_expressions"
    ).split()
    statements = ("assert_stmt", "raise_stmt", "return_stmt", "yield_expr")

    def expand(name, remaining):
        if name[0] in "'\"":
            return name[1:-1]
        if name in leaves:
            return rng.choice(leaves[name])
        if remaining == 0 or name not in rules:
            return rng.choice(atoms)
        alt = rng.choice(rules[name])
        return " ".join(expand(t, remaining - 1) for t in alt)

    seen = set()
    for _ in range(count * 50):
        if len(seen) == count:
            return
        mode = rng.choice(("eval", "eval", "exec"))
        source = expand(rng.choice(statements if mode == "exec" else roots), depth)
        if source in seen or reference(mode, source, False) is None:
            continue
        seen.add(source)
        yield mode, source
        if len(seen) == count:
            return
        parts = source.split()
        for attempt in range(16):
            mutated = parts.copy()
            i = rng.randrange(len(parts))
            if attempt == 15:
                mutated.append(")")
            elif rng.randrange(2):
                del mutated[i]
            else:
                mutated.insert(i, rng.choice(("=", "if", ":", "*", ",", "for", "(", ")")))
            bad = " ".join(mutated)
            if bad not in seen and reference(mode, bad, False) is None:
                seen.add(bad)
                yield mode, bad
                break
        else:
            raise ValueError(f"could not mutate {source!r}")
    raise ValueError("increase depth for more unique programs")


def reference(mode, source, locations):
    try:
        return ast.dump(
            ast.parse(source, mode=mode, type_comments=True), include_attributes=locations
        )
    except SyntaxError:
        return None


def measure(mode, source):
    try:
        return "nodes %d" % sum(1 for _ in ast.walk(ast.parse(source, mode=mode)))
    except SyntaxError as exc:
        return "SyntaxError: " + exc.args[0]
    except (MemoryError, RecursionError) as exc:
        return type(exc).__name__ + ": " + str(exc)


DRIVER = """
import ast, json, sys
for line in sys.stdin:
    mode, src, locations, roundtrip = json.loads(line)
    if locations is None:
        try:
            result = ["nodes %d" % sum(1 for _ in ast.walk(ast.parse(src, mode=mode)))]
        except SyntaxError as exc:
            result = ["SyntaxError: " + exc.args[0]]
        except Exception as exc:
            result = [type(exc).__name__ + ": " + str(exc)]
        print(json.dumps(result))
        continue
    try:
        tree = ast.parse(src, mode=mode, type_comments=True)
        result = [ast.dump(tree, include_attributes=locations)]
        if roundtrip:
            result.append(ast.unparse(tree))
    except SyntaxError:
        result = None if 'tree' not in globals() else ['unparse failed']
    except Exception as exc:
        result = [type(exc).__name__ + ': ' + str(exc)]
    if 'tree' in globals():
        del tree
    print(json.dumps(result))
"""


def unparse(mode, source):
    return ast.unparse(ast.parse(source, mode=mode, type_comments=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", nargs="?")
    parser.add_argument("--emit", action="store_true")
    parser.add_argument("--locations", action="store_true")
    parser.add_argument("--roundtrip", action="store_true")
    parser.add_argument(
        "--fuzz", type=int, help="generate N programs (half invalid) instead of fixtures"
    )
    parser.add_argument("--depth", type=int, choices=range(2, 10), default=5)
    parser.add_argument("--seed", type=int, default=312)
    args = parser.parse_args()
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        parser.error("generate the reference with CPython 3.12")
    if args.fuzz is not None:
        if args.fuzz < 1:
            parser.error("--fuzz must be positive")
        args.locations = args.roundtrip = True
        inputs = fuzz(args.fuzz, args.seed, args.depth)
    else:
        inputs = cases()
    rows = [(m, s, reference(m, s, args.locations)) for m, s in inputs]
    seen = {(m, s) for m, s, _ in rows}
    for key in () if args.fuzz else boundaries():
        if key not in seen:
            seen.add(key)
            rows.append((*key, reference(*key, args.locations)))
    measured = set()
    for key in () if args.fuzz else limits():
        if key not in seen:
            seen.add(key)
            measured.add(key)
            rows.append((*key, measure(*key)))
    if args.emit:
        for mode, source, expected in rows:
            row = dict(mode=mode, source=source, dump=expected)
            if (mode, source) in measured:
                row = dict(mode=mode, source=source, measure=expected)
            if args.fuzz:
                row["unparse"] = unparse(mode, source) if expected else None
            print(json.dumps(row))
        return
    if not args.exe:
        parser.error("pass the staged interpreter or --emit")
    requests = "".join(
        json.dumps([m, s, None if (m, s) in measured else args.locations, args.roundtrip]) + "\n"
        for m, s, _ in rows
    )
    output = subprocess.run(
        [args.exe, "-X", "heapsize=32m", "-c", DRIVER],
        input=requests,
        capture_output=True,
        encoding="utf-8",
        timeout=300 if args.fuzz else 60,
    )
    if output.returncode:
        sys.exit(output.stderr or output.stdout[-500:] or "interpreter failed")
    errors = 0
    samples = {}
    for (mode, source, expected), line in zip(rows, output.stdout.splitlines(), strict=True):
        response = json.loads(line)
        actual = response[0] if response is not None else None
        if (mode, source) in measured:
            pass
        elif actual == expected and expected is not None and args.fuzz:
            expected = unparse(mode, source)
            actual = response[1] if len(response) == 2 else None
        elif actual == expected and expected is not None and args.roundtrip:
            expected = reference(mode, source, False)
            actual = reference(mode, response[1], False) if len(response) == 2 else None
        if actual != expected:
            errors += 1
            if args.fuzz:
                if expected is None:
                    kind = "accepted invalid"
                elif response is None:
                    kind = "rejected valid"
                elif expected.startswith(("Module(", "Expression(")):
                    kind = "dump"
                elif reference(mode, source, False) != reference(mode, actual, False):
                    kind = "unparse changed tree"
                else:
                    kind = "unparse spelling"
                samples.setdefault(kind, []).append((len(source), mode, source, expected, actual))
            elif errors <= 15:
                print(repr(source[:60]), "expected", str(expected)[:180], "got", str(actual)[:180])
    for kind, examples in samples.items():
        print(kind, len(examples))
        for _, mode, source, expected, actual in sorted(examples)[:3]:
            print(mode, repr(source), "expected", str(expected)[:180], "got", str(actual)[:180])
    print(f"{len(rows) - errors}/{len(rows)} matched")
    if errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
