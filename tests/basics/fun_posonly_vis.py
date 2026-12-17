# requires: vis-profile
# Positional-only parameters share defaults and scope with normal parameters.
def f(a: int, b=2, /, c=3, *, d=4):
    return a, b, c, d


print(f(1, c=5))
print(f(1, 2, 3, d=6))
for kwargs in ({"a": 1}, {"b": 3}, {"/": 4}, {"*": 5}):
    try:
        print(f(1, **kwargs))
    except TypeError:
        print("TypeError")


def start_raw(func, /, *args, **kwargs):
    return func(*args, **kwargs)


print(start_raw(lambda func: func, func=42))
try:
    start_raw(func=print)
except TypeError:
    print("TypeError")


def outer(x):
    return lambda a=1, /, b=2, *args, **kw: (x, a, b, args, kw.get("a"))


g = outer(9)
print(g(a=4, b=3))
print(g(4, 5, 6, a=7))
try:
    print((lambda a, /: a)(a=1))
except TypeError:
    print("TypeError")

for params in ("/", "/, a", "a, /, /", "a, *, /", "a, *b, /", "a, **b, /", "a=1, /, b", "a, /, a"):
    for code in ("def f(%s): pass", "lambda %s: 1"):
        try:
            exec(code % params)
            print("accepted", params)
        except SyntaxError:
            pass
