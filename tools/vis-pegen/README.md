# Experimental grammar subset

`python.gram` is byte-for-byte `Grammar/python.gram` from CPython v3.12.12
(`4a5632fbf9bf59477c540e3f53fa7cdbeea3e3f5`). See the accompanying CPython
LICENSE. The generated module carries the notice to keep the input unchanged.

From the fork root:

```sh
python3.12 tools/vis-pegen/generate.py /tmp/candidate.py
python3.12 tools/vis-pegen/check.py ports/unix/build-vis-package/micropython
```

The generator lowers arithmetic precedence and associativity, unary arithmetic,
comparison operators and pass/break/continue/assert/raise. It matches selected
production shapes, not arbitrary PEG. The template handles boolean chains and
calls the existing MicroPython AST helpers for atoms and other statements.
`func_type` goes through `ast.parse`. The differential test measures this hybrid,
not independent coverage of the full grammar. Use a staged build with the AST
modules. Timing includes parsing and type comments, not imports or dumps.
