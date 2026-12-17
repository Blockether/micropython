# requires: vis-profile
# Dictionary displays unpack mappings, not arbitrary iterables of pairs.
a = {1: 'first', 'x': 'a'}
b = {'x': 'b', 2: 'last'}
print({**a} == a, {**a} is a)
print({**a, **b} == {1: 'first', 'x': 'b', 2: 'last'})
print({'x': 0, **a, 1: 'one', **{}, **b, 'x': 3,} == {1: 'one', 'x': 3, 2: 'last'})
print(a['x'], b['x'])


def trace(x):
    print(x)
    return x


class Mapping:
    def keys(self):
        return (3, 4)

    def __getitem__(self, k):
        return trace(k) * 2


print({1: trace(2), **Mapping(), **{5: trace(6)}} == {1: 2, 3: 6, 4: 8, 5: 6})
for bad in (None, [], [(1, 2)], 'x'):
    try:
        print({**bad})
    except TypeError:
        print('TypeError')

for bad in ('{**a for a in b}', '{**a, 1}', '{1, **a}'):
    try:
        print(eval(bad))
    except SyntaxError:
        print('SyntaxError')
