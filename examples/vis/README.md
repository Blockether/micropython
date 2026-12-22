# Experimental Vis session bindings

See [requirements and fallback setup](requirements.md) for the Vis gateway trial.

Call `session.bind(globals(), ctx, tools, revision, invoke)` once in a fresh
MicroPython session. Run later blocks in the same globals. The host supplies
trusted public Python names, for example:

```python
tools = {"demo.echo": dict(id="example.echo", params=[dict(name="value", kind="positional_or_keyword", required=True)])}
```

`await demo.echo(3)` calls `await invoke(revision, "example.echo", {"value": 3})`.
The descriptor lists the parameters. Keywords pass through. `ctx` is the
object supplied by the host. `await gather(a(), b())` runs distinct coroutines
concurrently and returns values or exceptions in input order. Direct awaits
raise. Child cancellation propagates after siblings finish. There is no wire
cancellation or drain protocol.

This is not a gateway runtime or a sandbox. The adapter installs no I/O tools.
Use trusted code only: the VM may expose imports, native I/O or JS. The host
must isolate the VM, authorize each call, validate names and arguments, and
handle serialization. The VM owns block execution and top-level await. No
checkpointing, schema discovery or binding refresh is implemented.

Vis features need `MICROPY_VIS_PROFILE`, which only the `vis` port variants set.
Other variants build and behave as upstream. From the fork root, build both ports
with a Vis `mpy-cross`, then run the checks:

```sh
export MICROPY_MPYCROSS="$PWD/mpy-cross/build-vis/mpy-cross"
make -C mpy-cross BUILD=build-vis CFLAGS_EXTRA=-DMICROPY_VIS_PROFILE=1
make -C ports/unix VARIANT=vis
make -C ports/webassembly VARIANT=vis
ports/unix/build-vis/micropython examples/vis/test_session.py
node examples/vis/test_session.mjs ports/webassembly/build-vis/micropython.mjs
```

## Experimental Unix session package

`session.py` above supplies bindings only. `peer/` adds a native Vis session
peer. Build from the fork root with the Unix standard dependencies and
submodules installed. Use a new destination outside the source tree:

```sh
work=$(mktemp -d)
sh examples/vis/stage.sh "$work/package"
"$work/package/micropython" examples/vis/peer/test_peer.py
```

To test the package under the real launcher, change to the Vis root and set
`VIS_GATEWAY_RESOURCES` to an absolute resources directory with the pinned
`vis-jail` build for your host. Keep the same shell:

```sh
mkdir "$work/home"
VIS_HOME="$work/home" VIS_TEST_SESSION_PACKAGE="$work/package" \
VIS_GATEWAY_RESOURCES="${VIS_GATEWAY_RESOURCES:?set the resources path}" \
cargo test --locked -p vis-gateway-server --lib host::runtime::session_peer::tests::jailed \
  -- --ignored --test-threads=1
```

The package runs its own binary, not a system Python. The three gateway tests
cover context changes, concurrent calls, cancellation, JSON state transfer,
CPU deadlines and retirement on a blocking native call. Guest bytecode polls for interrupts even
after an await. A loop inside an imported module can still lose the worker.
The peer drains tracked asyncio tasks before reuse. Only the bound `print`
sends output events. A worker with live guest threads cannot be reused.
The main thread owns the protocol. Unix builds guard the wire descriptors against
reopening. Keep the launcher jail enabled and use trusted blocks only.
Checkpoints can carry data, `math` and `json` imports and simple arithmetic
helpers across engines. Put declarations in separate blocks. Unsupported
checkpoint declarations fail restore rather than running arbitrary source.

For Windows, install MSYS2 make and the compiler in `vis-platform.yml`.
Use MinGW GCC for `windows-x64` and CLANGARM64 for `windows-arm64`.
Run `python build-package.py TARGET NEW_DIRECTORY` on the target host.
Windows packages provide sessions only. Unix also provides the portable
extension worker for manifests that explicitly declare `micropython`.

To test the actual SDK, pass its source directory and the Vis greeter example:

```sh
"$work/package/micropython" -X heapsize=32m examples/vis/test_sdk.py \
  /path/to/vis-python-runtime/sdk/src /path/to/vis/apps/vis-docs/examples/vis-greeter
```

See [portable](portable/README.md) for a separate, limited extension example.
