# Generated parser

`python.gram` is byte-for-byte `Grammar/python.gram` from CPython v3.12.12
(`4a5632fbf9bf59477c540e3f53fa7cdbeea3e3f5`). See the accompanying CPython
LICENSE. The generated module carries the notice to keep the input unchanged.

`generate.py` reads the grammar with the pegen metagrammar and writes
`extmod/vis/ast_parser.py`: one method per rule, memoized and left-recursive rules
as in pegen, C actions translated to Python. `cparser.py` writes the same rules
as C to `examples/vis/peer/pegen/ast_parser.c`, the `_vis_pegen` module of the
Vis package. Actions that only build nodes, lists and pairs become C; the rest
stay Python functions in `ast_parser._ACTIONS`. `ast_parser` uses the C rules
when the port has the module and its own Python rules otherwise. It drops `invalid_` rules, which
only shape CPython's error messages. Token access and the helpers from
`action_helpers.c` live in `extmod/vis/ast_expressions.py` (`Actions`).

From the fork root, with the ruff version that `.github/workflows/ruff.yml` pins
on `PATH` (it formats the output):

```sh
python3.12 tools/vis-pegen/generate.py
python3.12 tools/vis-pegen/check.py
sh build-package macos-arm64 /tmp/vis-package
python3.12 tools/vis-ast.py --locations --roundtrip /tmp/vis-package/micropython
python3.12 tools/vis-ast.py --fuzz 20000 --seed 312 /tmp/vis-package/micropython
```

Rebuild the port after regenerating: the AST modules are frozen and the C
parser is compiled in.
