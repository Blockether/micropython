# requires: vis-profile
# CPython 3.12 semantics, independent of the upstream Python 3.4 fixtures.
for code in ("del ()", "del []", "x = 1; del [x]", "a = b = 1; del [a, (b,)]"):
    scope = {}
    try:
        exec(code, scope)
        print(all(key not in scope for key in ("x", "a", "b")))
    except SyntaxError:
        print("invalid", code)

print(repr(IndexError("foo")), repr(ValueError((1,))), repr(KeyError(1, 2)))
a = [1, 2]
print({a.pop(): a.pop()})
print(list(dict.fromkeys("zabc")))
print({slice(1, 5): 42}[1:5])
