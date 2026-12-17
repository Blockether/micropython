"""Compile selected CPython 3.12.12 productions into a MicroPython parser."""

import hashlib
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
SHA256 = 'efc77bdaffa4816c7e98e44396679d97d19a3a357b61d20790806317343fa7e6'


def generate():
    data = (HERE / 'python.gram').read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('review grammar and action patterns before changing the pin')
    grammar = data.decode()
    # Follow the fallback alternative of each left-recursive rule. The existing
    # parser enters bitwise_or at 5 and disjunction at 1.
    rules = dict(re.findall(r'^(\w+)\[expr_ty\].*?:\n((?:    .*\n)+)', grammar, re.M))
    levels = {}
    name = 'bitwise_or'
    while name != 'await_primary':
        levels[name] = 5 + len(levels)
        name = rules[name].split()[-1]
    binary = {}
    unary = {}
    for name, level in levels.items():
        for token, rhs, op in re.findall(
            r"a=\w+ '([^']+)' b=(\w+) .*?_PyAST_BinOp\(a, (\w+),", rules[name]
        ):
            # power recurses into factor, not the next higher level.
            binary[token] = f'({level}, {levels[rhs]}, a.{op})'
        for token, op in re.findall(r"'(.)' a=factor .*?_PyAST_UnaryOp\((\w+),", rules[name]):
            unary[token] = f'a.{op}'
    pairs = re.findall(r"((?:'[^']+' ){1,2})(?:\{ .*?\) )?a=bitwise_or .*?_PyPegen_cmpop_expr_pair\(p, (\w+), a\)", grammar)
    comparisons = {' '.join(tokens.replace("'", '').split()): 'a.' + op for tokens, op in pairs}
    statements = dict(re.findall(r"'(\w+)' \{ _PyAST_(\w+)\(EXTRA\) \}", grammar))
    if (len(binary), len(unary), len(comparisons), len(statements)) != (13, 3, 10, 3):
        raise ValueError((binary, unary, comparisons, statements))
    tables = []
    for key, entries in [('_BINARY', binary), ('_UNARY', unary), ('_COMPARE', comparisons)]:
        tables.append(key + ' = {\n' + ''.join(f'    {k!r}: {v},\n' for k, v in entries.items()) + '}')
    branches = [f'        if self.take({word!r}):\n            return self.mark(a.{op}(), start)'
                for word, op in statements.items()]
    tails = re.findall(
        r"'(\w+)' a=expression b=\['([^']+)' z=expression \{ z \}\] \{ _PyAST_(\w+)\(a, b, EXTRA\)",
        grammar,
    )
    if len(tails) != 2:
        raise ValueError(tails)
    for word, separator, op in tails:
        branches.append(f'        if self.take({word!r}):')
        if f"'{word}' {{ _PyAST_{op}(NULL, NULL, EXTRA) }}" in grammar:
            branches.append(f'            if self.peek() in ast_statements._END:\n'
                            f'                return self.mark(a.{op}(None, None), start)')
        branches.append(f'            first = self.expression()\n'
                        f'            second = self.expression() if self.take({separator!r}) else None\n'
                        f'            return self.mark(a.{op}(first, second), start)')
    return (HERE / 'parser.in').read_text().replace('@tables', '\n'.join(tables)).replace(
        '@statements', '\n'.join(branches)).replace('@factor', str(levels['factor']))


if __name__ == '__main__':
    Path(sys.argv[1]).write_text(generate())
