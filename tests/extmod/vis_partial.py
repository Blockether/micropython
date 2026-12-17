# requires: vis-profile

import functools


def f(a, b, c=0):
    return a + b + c


p = functools.partial(f, 1, c=3)
print(p(2), p.func is f, p.args, p.keywords)
q = functools.partial(p, 10)
print(q(), q.func is f, q.args, q.keywords)
print(functools.partial(f, 1)(2, c=5))
try:
    functools.partial(1)
except TypeError:
    print("TypeError")
