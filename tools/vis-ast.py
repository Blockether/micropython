"""Generate JSONL fixtures from CPython 3.12 or compare a staged interpreter.

python3.12 tools/vis-ast.py --emit > /tmp/ast.jsonl
python3.12 tools/vis-ast.py /path/to/micropython [--locations] [--roundtrip]
No fixture source is executed. A failing input is printed with its first difference.
"""

import argparse
import ast
import json
import subprocess
import sys
from itertools import product


def cases():
    for left, right in product('+ - * @ / // % ** << >> | ^ & and or == < in'.split(), repeat=2):
        yield 'eval', f'a {left} b {right} c'
    for expr in ('None', 'True', '...', 'π', '"α"', '0xCA_FE', '1.2e-6', '-3', 'a[1:3:2]',
                 'obj.method(x, *xs, key=y, **opts)', '[i for i in xs if i]', '{i:j for i,j in rows}',
                 '(x := 1)', 'lambda x, /, *, y=0: x+y', 'f"{name!r:>10}"', 'await f()', 'a if b else c'):
        yield 'eval', expr
        yield 'exec', 'result = (' + expr + ')\n'
    for stmt in ('pass', 'del a[1]', 'raise E() from err', 'assert ok, msg', 'import a.b as c',
                 'from ..x import y', 'x: list[int] = []', 'x, *y = values', 'a @= b',
                 'if x:\n    pass\nelse:\n    pass', 'while x:\n    break', 'for i in items:\n    continue',
                 'with open(path) as f:\n    pass', 'try:\n    x()\nexcept* E as e:\n    pass',
                 'def f(x=1):\n    return x', 'async def f():\n    await g()', 'class A(B):\n    pass',
                 'match x:\n    case [a, *rest] if a:\n        pass', 'type Pair[T] = tuple[T, T]'):
        yield 'exec', stmt + '\n'
    for stmt in ('def g():\n    global a\n    yield from xs\n    yield 1',
                 'def f():\n    nonlocal name\n    return',
                 'async def f():\n    async for x in it:\n        async with x:\n            pass',
                 'try:\n    pass\nexcept ValueError:\n    pass\nfinally:\n    pass',
                 'def generic[T: int, *Ts, **P](x: T) -> T:\n    return x',
                 '@deco(1)\nclass C[T](Base, metaclass=M):\n    pass'):
        yield 'exec', stmt + '\n'
    for pat in ('None', 'True', '1 | 2', 'Point(x, y=z)', '{"x": x, **rest}',
                '(a, b) as pair', 'Colors.BLUE', '_'):
        yield 'exec', f'match obj:\n    case {pat}: pass\n'
    for expr in ('a != b', 'a <= b', 'a >= b', 'a > b', 'a is not b', 'a not in b',
                 'a is b', '+a', '~a', 'not a', '{a,b}', '{x for x in it}', '(x for x in it)',
                 'b"foo"', 'lambda *a, **k: (a, k)', 'a[1, ..., :]', 'f"{x=}"'):
        yield 'eval', expr
    yield 'eval', '{"x": 1, **rest}'
    yield 'exec', 'x = 1  # type: ignore[attr-defined]\n'
    for bad in ('1 +', 'x =', 'f(,)', 'a if b', 'class', 'for x in : pass', 'def f(:', '01'):
        yield 'exec', bad
    yield 'single', 'x = 42\n'
    yield 'func_type', '(int, str) -> bool'


    # Systematically exercise parentheses, precedence and UTF-8 byte offsets.
    operators = ('+', '-', '*', '/', '**', 'and', 'or', '==', '<', 'is not', '<<', '|')
    for first, second in product(operators, repeat=2):
        yield 'eval', f'(α {first} b) {second} c'
        yield 'eval', f'a {first} (β {second} c)'
    for expr, wrapper in product(
        ('-x', 'not x', 'a + b', 'a or b', 'a if b else c', '(x := 2)',
         'lambda a: a', 'f(x, *xs)', 'obj[1:3]', 'x < y < z', 'π', 'await g()'),
        ('[{}]', '({})[0]', 'f({})', 'f(x={})', 'lambda: {}', '({}) + 1',
         '{{"x": {}}}', '[{} for i in xs]', '({}).name', '({}) if x else y'),
    ):
        yield 'eval', wrapper.format(expr)
    for pat, guard in product(
        ('[a, *rest]', 'C(x, z=y)', '1 | 2 | 3', '{"name": arg}', 'True', '[]', 'C() as obj'),
        ('', ' if a', ' if (x := f())'),
    ):
        yield 'exec', f'match value:\n    case {pat}{guard}: pass\n'


def reference(mode, source, locations):
    try:
        return ast.dump(ast.parse(source, mode=mode, type_comments=True), include_attributes=locations)
    except SyntaxError:
        return None


DRIVER = """
import ast, json, sys
for line in sys.stdin:
    mode, src, locations, roundtrip = json.loads(line)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', nargs='?')
    parser.add_argument('--emit', action='store_true')
    parser.add_argument('--locations', action='store_true')
    parser.add_argument('--roundtrip', action='store_true')
    args = parser.parse_args()
    if sys.implementation.name != 'cpython' or sys.version_info[:2] != (3, 12):
        parser.error('generate the reference with CPython 3.12')
    rows = [(m, s, reference(m, s, args.locations)) for m, s in cases()]
    if args.emit:
        for mode, source, expected in rows:
            print(json.dumps(dict(mode=mode, source=source, dump=expected)))
        return
    if not args.exe:
        parser.error('pass the staged interpreter or --emit')
    requests = ''.join(json.dumps([m, s, args.locations, args.roundtrip]) + '\n' for m, s, _ in rows)
    output = subprocess.run([args.exe, '-X', 'heapsize=32m', '-c', DRIVER], input=requests,
                            capture_output=True, encoding='utf-8', timeout=60)
    if output.returncode:
        sys.exit(output.stderr or output.stdout[-500:] or 'interpreter failed')
    errors = 0
    for (mode, source, expected), line in zip(rows, output.stdout.splitlines(), strict=True):
        response = json.loads(line)
        actual = response[0] if response is not None else None
        if actual == expected and expected is not None and args.roundtrip:
            expected = reference(mode, source, False)
            actual = reference(mode, response[1], False) if len(response) == 2 else None
        if actual != expected:
            errors += 1
            if errors <= 15:
                print(repr(source), 'expected', str(expected)[:180], 'got', str(actual)[:180])
    print(f'{len(rows) - errors}/{len(rows)} matched')
    if errors:
        sys.exit(1)


if __name__ == '__main__':
    main()
