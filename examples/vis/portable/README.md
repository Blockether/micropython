# Portable Vis extension worker

Run one reviewed, immutable package in a fresh, isolated VM. This worker
speaks the Vis extension wire protocol, not the session protocol. By default
it supplies its own `blockether.vis` decorator. Unix can instead load a
pinned SDK. Neither the VM nor the decorator is a security boundary.

## Unix

Build from the fork root with the native `_vis` module. Test against the
unchanged example from Vis:

```sh
make -C mpy-cross
make -C ports/unix BUILD=build-portable USER_C_MODULES="$PWD/examples/vis/peer"
mp="$PWD/ports/unix/build-portable/micropython"
greeter=/path/to/vis/apps/vis-docs/examples/vis-greeter
node examples/vis/portable/test.mjs "$mp" "$greeter"
python3 examples/vis/portable/test_native.py "$mp" "$greeter"
```

Run `"$mp" -X heapsize=64m examples/vis/portable/native.py "$greeter"` to
pin the absolute directory at launch. This reads the entry and declaration
once, before the first frame. Use `--gateway` instead of the directory only
on **trusted gateway pipes**. In that mode the gateway selects an absolute
snapshot directory at bind. The launcher must check the package and schema,
exclude symlinks, grant read-only access to the snapshot and worker, and
isolate the process. Do not expose this mode to arbitrary clients.

Append `--sdk /absolute/path/to/sdk/src` to use the real SDK's package
bindings, signature checks and tool dispatch. Supply a trusted, read-only
SDK tree. Import failures do not fall back to the portable decorator.
Test the greeter through the pipes and check registration and argument
validation for two more packages that require host services:

```sh
runtime=/path/to/vis-python-runtime
sdk=/path/to/staged/extension/sdk  # includes blockether/vis/_data/schema
python3 examples/vis/portable/test_native.py "$mp" "$greeter" "$sdk" "$runtime/test/fixtures"
"$mp" -X heapsize=32m examples/vis/test_sdk.py "$sdk" "$greeter" "$runtime/test/fixtures"
```

Stdin and stdout carry newline-delimited JSON. The worker duplicates them
before loading the package. Extension stdin reads EOF; stdout goes to stderr.
Pinned mode reads only `vis-extension.json` (128 KiB) and `extension.py`
(1 MiB). Gateway snapshots may also include flat `src/*.py` modules. To
include them, use exactly this `pyproject.toml`:

```toml
[tool.vis]
source_paths = ["src"]
```

Other project metadata, wheels, lock files and compiled modules in `src`
are rejected. Package inspection still requires an explicit `micropython`
implementation. Use `-` instead of the SDK path above to test the default
worker against the same fixtures, including `sdk-greeter`.

The worker compares the full declaration before executing code. Prepared data must be empty. Invalid frame IDs or oversized input close
the connection. The frame limit is at most 20 MiB, subject to available heap.

## WebAssembly

```sh
node examples/vis/portable/test.mjs ports/webassembly/build-vis-pyscript/micropython.mjs "$greeter"
```

Call `install(mp, read, source, declaration, packageDir)` from `web.mjs` with
a fresh VM, a synchronous reader for worker files, the approved source string,
the reviewed manifest object and the exact directory label. The installer
pins a copy of the manifest. Await each JSON line request before the next.
Use an isolated Web Worker and terminate it to interrupt a running call.

## Scope

Send `hello`, `bind`, `call` and `stop` as in `test.mjs`. The worker advertises
no optional capabilities. Use `ext = Extension()` with `@ext.tool`,
`@ext.tool(name="quantity")` or `ext.expose(obj, name="group")` for public
instance methods. Handlers can be synchronous or async. Parameters accept
`string`, `integer`, `boolean`, nullable scalars and arrays. The host resolves
aliases; omitted optional arguments use the handler defaults. Results must be
non-null scalars or closed records of required non-null scalars, returned as
dicts or dataclasses. Registration must match the declared tool names
exactly. Declare `python`, `micropython` or both, each pointing to
`extension.py`. Neither mode provides discovery, sharing, dependency
installation, host services or callbacks.

Unix accepts up to 64 concurrent calls and `cancel` for cooperative async
handlers. CPU loops and blocking native calls require the gateway to retire
the worker. Guest tasks, threads, imports and file descriptors are not
isolated within the VM. Do not use this as a transparent CPython fallback.
