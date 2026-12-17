# CPython AST cases

`cases.jsonl` adapts [CPython v3.12.12](https://github.com/python/cpython/tree/v3.12.12/Lib/test)
under the [PSF license](LICENSE). `origin` is relative to `Lib/test`, with a one-based line number.

`extract.py` takes the exec, single and eval inputs from `test_ast/snippets.py`,
the test functions (dedented, without outer decorators) and valid underscore literals
from `test_grammar.py`, and direct string inputs to `ast.parse`, `eval`, `exec` and
`compile` in these files and `test_ast/test_ast.py`. It keeps unique mode/source pairs
accepted by `ast.parse` with type comments enabled. Parse success does not imply
that a snippet compiles or runs. Neither script executes the snippets.

From the fork root, use a staged Vis MicroPython build:

```sh
python3.12 tests/vis_cpython/compare.py ports/unix/build-vis-package/micropython
python3.12 tests/vis_cpython/compare.py ports/unix/build-vis-package/micropython --locations
```

The runner compares `ast.dump` strings, including numeric representations. It returns
nonzero on differences. To regenerate from a local Git repository containing the tag:

```sh
python3.12 tests/vis_cpython/extract.py /path/to/cpython
```
