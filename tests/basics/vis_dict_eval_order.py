# requires: vis-profile
# Dictionary displays and comprehensions evaluate each key before its value.
a = [1, 2]
print({a.pop(): a.pop()})
a = [1, 2, 3, 4]
print(sorted({a.pop(): a.pop(), **{2: 0}, a.pop(): a.pop()}.items()))
a = [1, 2, 3, 4]
print(sorted({a.pop(): a.pop() for _ in range(2)}.items()))
