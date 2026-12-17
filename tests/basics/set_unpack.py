# requires: vis-profile
# Starred iterables in set displays.
a = {1, 2}
b = [2, 3]
set = None
print({*a} == a, {*a} is a, {*(),} == {0} - {0})
print(sorted({*a, *b}), sorted({0, *a, 2, *iter(b), 4,}))
print(sorted({*"aba", *{"c": 1}}))


def trace(x):
    print(x)
    return x


def items():
    yield trace(1)
    yield trace(2)


print(sorted({trace(0), *items(), trace(3)}))
for bad in (42, [[]]):
    try:
        print({*bad, trace(99)})
    except TypeError:
        print("TypeError")

for bad in ("{*a for a in b}", "{*a, **b}", "{**a, *b}", "{1: 2, *a}", "{*a, 1: 2}"):
    try:
        print(eval(bad))
    except SyntaxError:
        print("SyntaxError")
