# Generated parser

`python.gram` is byte-for-byte `Grammar/python.gram` from CPython v3.12.12
(`4a5632fbf9bf59477c540e3f53fa7cdbeea3e3f5`). See the accompanying CPython
LICENSE. The generated module carries the notice to keep the input unchanged.

`generate.py` reads the grammar with the pegen metagrammar and writes
`extmod/vis/ast_parser.py`: one method per rule, memoized and left-recursive rules
as in pegen, C actions translated to Python. It drops `invalid_` rules, which
only shape CPython's error messages. Token access and the helpers from
`action_helpers.c` live in `extmod/vis/ast_expressions.py` (`Actions`).

From the fork root, with the ruff version that `.github/workflows/ruff.yml` pins
on `PATH` (it formats the output):

```sh
python3.12 tools/vis-pegen/generate.py
python3.12 tools/vis-pegen/check.py
python3.12 tools/vis-ast.py --locations --roundtrip ports/unix/build-vis-package/micropython
python3.12 tools/vis-ast.py --fuzz 20000 --seed 312 ports/unix/build-vis-package/micropython
```

Rebuild the port after regenerating: the AST modules are frozen.
