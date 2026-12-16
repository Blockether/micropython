# Experimental Vis session bindings

Call `session.bind(globals(), ctx, tools, revision, invoke)` once in a fresh
MicroPython session. Run later blocks in the same globals. The host supplies
trusted public Python names, for example:

```python
tools = {"demo.echo": ("example.echo", ("value",))}
```

`await demo.echo(3)` calls `await invoke(revision, "example.echo", {"value": 3})`.
The tuple lists positional parameter names. Keywords pass through. `ctx` is the
object supplied by the host. `await gather(a(), b())` runs distinct coroutines
concurrently and returns values or exceptions in input order. Direct awaits
raise. Child cancellation propagates after siblings finish. There is no wire
cancellation or drain protocol.

This is not a gateway runtime or a sandbox. The adapter installs no I/O tools.
Use trusted code only: the VM may expose imports, native I/O or JS. The host
must isolate the VM, authorize each call, validate names and arguments, and
handle serialization. The VM owns block execution and top-level await. No
checkpointing, schema discovery or binding refresh is implemented.

Run from the fork root with built ports (adjust build directories as needed):

```sh
ports/unix/build-standard/micropython examples/vis/test_session.py
node examples/vis/test_session.mjs ports/webassembly/build-vis-pyscript/micropython.mjs
```
