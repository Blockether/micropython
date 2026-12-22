import asyncio
import sys
from session import bind


completed = []
ready = asyncio.Event()


async def invoke(revision, tool_id, payload):
    assert revision == 7
    value = payload["value"]
    if tool_id == "example.fail":
        raise ValueError(value)
    assert tool_id == "example.echo"
    if payload.get("wait"):
        await ready.wait()
    completed.append(value)
    ready.set()
    return value


params = [dict(name="value", kind="positional_or_keyword", required=True)]
tools = {
    "echo": dict(id="example.echo", params=params, doc="Echo a value."),
    "example.fail": dict(id="example.fail", params=params),
}
bind(globals(), {"label": "żółw"}, tools, 7, invoke)
# bind() adds these names to the module.
ctx, echo, example, gather = (globals()[name] for name in ("ctx", "echo", "example", "gather"))


async def check():
    import inspect
    assert inspect.getdoc(echo) == "Echo a value."
    assert str(inspect.signature(echo)) == "(value)"
    assert "async def echo(value):" in inspect.getsource(echo)
    assert await gather() == []
    results = await gather(echo(ctx["label"], wait=True), example.fail(2), echo(value=3))
    assert completed == [3, "żółw"]
    assert results[0] == "żółw" and results[2] == 3
    assert isinstance(results[1], ValueError) and results[1].args == (2,)
    try:
        await example.fail(4)
    except ValueError as error:
        assert error.args == (4,)
    else:
        raise AssertionError("missing host error")

    async def cancel():
        raise asyncio.CancelledError()

    try:
        await gather(cancel())
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("swallowed cancellation")

    errors = await gather(echo(1, value=2), echo(1, 2))
    assert all(isinstance(error, TypeError) for error in errors)
    for name in ("ctx.x", "gather", "__name__", "taken"):
        target = {"taken": 1}
        try:
            bind(target, {}, {"first": tools["echo"], name: tools["echo"]}, 7, invoke)
        except ValueError:
            assert target == {"taken": 1}
        else:
            raise AssertionError("binding collision")
    exec("saved = echo(ctx['label'])", globals())
    exec("async def later():\n    return await saved", globals())
    assert await globals()["later"]() == "żółw"
    print("session ok")


if sys.platform != "webassembly":
    asyncio.run(check())
