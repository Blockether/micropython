# requires: vis-profile

print(list(zip(strict=True)))
for a, b in (([], []), ([1], [2]), ([1], []), ([], [1]), ([1], [1, 2])):
    print(list(zip(a, b, strict=False)))
    try:
        print(list(zip(a, b, strict=True)))
    except ValueError:
        print("different")
try:
    zip([], bad=True)
except TypeError:
    print("bad")
