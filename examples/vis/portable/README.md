# Portable extension experiment

Use a fresh VM with **trusted source only**. This standalone example provides
its own `blockether.vis` decorator, not the Vis SDK. Do not put this directory
on the SDK import path. The worker advertises no capabilities and supplies no
host services. It is not a sandbox: native imports, files and JS may be
available through the VM. The host must isolate the VM and verify both source
and declaration before use.

From the fork root, point the test at the actual Vis example directory:

```sh
greeter=/path/to/vis/apps/vis-docs/examples/vis-greeter
node examples/vis/portable/test.mjs ports/unix/build-standard/micropython "$greeter"
node examples/vis/portable/test.mjs ports/webassembly/build-vis-pyscript/micropython.mjs "$greeter"
```

`native.py /path/to/extension.py` reads JSON lines on stdin and writes replies
on stdout. Reserve stdout for the protocol. In a browser, `web.mjs` exports
`install(mp, read, source)`. Supply a fresh MicroPython instance, a synchronous
reader for the adapter files relative to this directory, and the extension
source string. Await each request with a JSON string before sending the next.

The host selects one `extension.py`, never a path from a request. Send `hello`
with the extension role, `bind` with the manifest and implementation, then
`call` frames and `stop` as in `test.mjs`. Only flat async tools registered on
`ext = Extension()` with required string parameters and a string result are
supported. No discovery, dependencies, callbacks, cancellation or gateway
control pipes.
