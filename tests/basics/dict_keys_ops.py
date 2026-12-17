# requires: vis-profile

d = {1: None, 2: None}
keys = d.keys()
print(sorted(keys - {1}))
print(sorted(keys & [2, 3]))
print(sorted(keys | {3: None}.keys()))
d[4] = None
print(sorted(keys ^ {2}))
