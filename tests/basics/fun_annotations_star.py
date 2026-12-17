# requires: vis-profile
# Starred annotations are only allowed on the variadic positional parameter.
def call(fn: Callable[[*Ts], R], *args: *Ts) -> R:
    return fn(*args)


print(call(lambda a, b: a + b, 2, 3))
for params in ("x: *Ts", "**kwargs: *Ts", "*args: *"):
    try:
        compile("def f(" + params + "): pass", "<test>", "exec")
    except SyntaxError:
        print("SyntaxError")
