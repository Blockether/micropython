# requires: vis-profile
# Starred iterables in list and tuple displays.
a = [1, 2]
b = (3, 4)
print([*a], [*a] is a, [*(),], [0, *a, *b, 5])
print((*a,), (*a, *b), (0, *a, 3, *range(4, 6)))
x, y = *[1], 2
print(x, y)


def trace(x):
    print(x)
    return x


def items():
    yield trace(1)
    yield trace(2)


print([trace(0), *items(), trace(3), *'ab'])
print((*items(), trace(3), *iter(a)))
tuple = None
print((*a,))
for bad in (None, 42):
    try:
        print([*bad, trace(99)])
    except TypeError:
        print('TypeError')
    try:
        print((0, *bad))
    except TypeError:
        print('TypeError')

for bad in ('(*a)', '[*a for a in b]'):
    try:
        print(eval(bad))
    except SyntaxError:
        print('SyntaxError')
