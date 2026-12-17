# Python session requirements

Goal: start a Python session on a clean machine without installing Python or downloading a runtime.
This is the acceptance plan, not a list of shipped features.

## Prototype and known gaps

Build the `vis` variant of both ports as in the [README](README.md). From the fork root run:

```sh
node tools/vis-check.mjs ports/unix/build-vis/micropython ports/webassembly/build-vis/micropython.mjs
```

Against `vis-python-runtime` commit `b4f2ea313c35c9224547609d5ff3f7909ed9df8b`, both ports compiled
all 131 sources in `resources/vis-python`, `package/session` and `sdk/src`. Both import `blockether.vis`.
The native SDK probe registers and calls the unchanged `vis-greeter` tool. The `ast` module parses
annotations, not arbitrary modules. The [extension worker](portable/README.md) runs the original
`vis-greeter` through a separate decorator, not the SDK.

The [Unix session package](README.md) passes all three Vis gateway jailed tests on macOS.
Interrupts work on guest bytecode even after an await. A blocking native call costs the worker.
The peer drains tracked tasks and captures bound `print` calls, not arbitrary writes.
Only the main thread handles control frames. Live guest threads force retirement. Keep the jail enabled.
Both engines exchange data, selected math and json imports, and simple arithmetic helpers.
Windows x64 and ARM64 CI build the session package and check its pipes. WebAssembly `asyncio.to_thread` uses a
separate interpreter per worker, without shared globals or closures. Regex capture names are ASCII.
Patterns do not cover complex literals or every user-defined sequence or mapping. Ordinary
dictionary entries retain MicroPython's value-before-key evaluation order.

## Test fallback with Vis

Use trusted test blocks only. On macOS arm64 or Linux x64/arm64,
run from the Vis root with the build tools installed. Use a fresh home:

```sh
trial=$(mktemp -d)
bin/stage-runtime-packages --repository vis-python-runtime \
  --repository micropython "$trial/home"
```

Use that home for the gateway. Start a session with the default `python` runtime. Leave the
extension directories empty or request `extensions: []`. Set `runtime_settings.python.fallback`
to `false` in the machine config to disable automatic fallback.
Omit `runtime_id` and `client_extensions`. A suitable system CPython wins. Only an unavailable
system interpreter without a configured override selects the staged package. Check the stored
runtime ID. A launch failure does not retry, and existing sessions never switch engines.

## Selection and packaging

- Put Python host integration in the Vis gateway. Keep one tool and one session contract.
  The proposed move of the Python package and SDK into Vis requires changing the
  runtime ownership rule first. Preserve the SDK distribution, license, local work, tests and
  release inputs. Do not retire the external package until consumers have switched.
- At gateway startup probe trusted system interpreters outside the project. Prefer CPython 3.12
  or newer. An explicit absolute machine setting wins. Reject a bad override, never silently
  replace it. Do not use project configuration to choose an executable outside the jail.
- Without a suitable interpreter use a bundled, pinned build of
  [Blockether/MicroPython](https://github.com/Blockether/micropython) for new sessions.
  Never switch engines in a live session. Report backend, version and missing capabilities.
- Target macOS, Linux (including small containers), Windows and browser workers, not boards.
  Track compressed and installed size, heap, cold start and tool latency. Aim for 2–5 MB or less
  for the portable engine; do not trade correctness for size.

## Same Python code on both engines

- Run top-level `await` in native and WebAssembly blocks. Keep globals, imports and helpers across
  blocks, including assignments before an exception. Keep stdout and stderr separate and bounded.
- Check `match`/`case` with guards, captures and nested patterns, mixed `{**a, **b}` with ordered
  evaluation and last value winning, comprehensions, dict union, assignment expressions and f-strings.
- Check `asyncio.gather`, real `asyncio.to_thread` with arguments, results and exceptions, Unicode
  `json.dumps` with both `ensure_ascii` values, round trips and named regex captures. A synchronous
  call on the event loop does not count as a worker thread.
- Exercise the actual APIs used by sessions and extensions, not just imports: `pathlib`, `inspect`,
  `base64`, `functools`, `types`, `weakref`, `shlex`, `dataclasses`, `typing`, `contextlib`,
  `traceback`, `linecache`, `ast`, `importlib`, `os`, `collections`, `struct`, `hashlib`,
  `threading`, `subprocess`, `tomllib` and `contextvars`. Respect the host's grants throughout.

## Host boundaries

- Keep native code in confined workers. In browsers use a worker and an async host bridge. Keep
  sockets, clocks, files, tasks and process control behind gateway ports. A Node smoke test does
  not prove browser support. A working interpreter does not imply the native server builds for WASM.
- Bind the current tool set and `ctx` atomically. Check revisions, arguments and grants on every call.
  Test parallel tool calls, ordered results with errors in their own slots, nested callbacks,
  cancellation acknowledgements, CPU loops, deadlines, memory limits, denied access and restart.
  Never reuse a worker with live calls after an interrupt.
- Preserve checkpoint data, standard imports and eligible helpers. Test restore on fresh workers in
  both directions. Report omissions and reject incompatible state before losing definitions.
- Select extension hosts independently. Keep discovery, permissions, locked dependencies, callbacks,
  UI and tools working with Python and Rust extensions. Test the actual SDK, including Pydantic,
  HTTPX and schema validation. Route CPython-only dependencies to a capable host or report the
  missing capability explicitly. Never silently omit an extension or relax the jail.

## Cutover gates

Run existing session and extension suites, simple and dependency-backed extensions, and a clean
no-Python launch on every target. Compare sanitized historical blocks and multi-agent tasks on both
backends, including small local models. Record first-pass success, retries, total tokens and time.
Check syntax, imports, execution and protocol behavior separately. Require no lost capabilities
before enabling automatic fallback. Keep the system interpreter path working throughout.
