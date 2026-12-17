# requires: vis-profile

import inspect

P = inspect.Parameter
assert isinstance(P.KEYWORD_ONLY, inspect._ParameterKind)
sig = inspect.Signature(
    [
        P("a", P.POSITIONAL_ONLY),
        P("b", P.POSITIONAL_OR_KEYWORD, default=2),
        P("rest", P.VAR_POSITIONAL),
        P("c", P.KEYWORD_ONLY),
        P("more", P.VAR_KEYWORD),
    ]
)
assert str(sig) == "(a, /, b=2, *rest, c, **more)"
assert dict(sig.bind_partial(c=4).arguments) == {"c": 4}
b = sig.bind(1, 3, 5, a=6, c=4)
assert b.args == (1, 3, 5) and b.kwargs == {"a": 6, "c": 4}
b = sig.bind(1, c=4)
b.apply_defaults()
assert dict(b.arguments) == {"a": 1, "b": 2, "rest": (), "c": 4, "more": {}}


class Service:
    def run(self, value, count=2, *, verbose=False):
        pass

    @property
    def no_call(self):
        raise AssertionError


s = inspect.signature(Service().run)
assert str(s) == "(value, count=2, *, verbose=False)"
assert s.parameters["verbose"].kind.name == "KEYWORD_ONLY"
for args, kw in [((), {}), ((1, 2, 3), {}), ((1,), {"value": 2}), ((1,), {"x": 1})]:
    try:
        s.bind(*args, **kw)
    except TypeError:
        continue
    raise AssertionError
assert inspect.getattr_static(Service, "no_call") is Service.__dict__["no_call"]
assert inspect.isawaitable(1) is False


def closure(x):
    return lambda y=3: x + y


assert str(inspect.signature(closure(1))) == "(y=3)"
assert inspect.cleandoc("   title\n\tline\n\n") == "title\nline"


class Listener:
    async def listen(self, topic):
        return topic


listener = Listener()
assert inspect.iscoroutinefunction(listener.listen)
call = listener.listen("hello")
assert inspect.isawaitable(call)
call.close()
assert str(inspect.signature(listener.listen)) == "(topic)"
print("ok")
