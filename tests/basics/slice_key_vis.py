# requires: vis-profile

d = {}
d[1:4:2] = 7
print(d[1:4:2], slice(1, 4, 2) != slice(1, 4, 3))
try:
    d[[]:]
except TypeError:
    print("unhashable")
