# requires: vis-profile
# Duplicate names are a call error, even for builtins accepting **kwargs.
class Mapping:
    def keys(self):
        return ["x", "x"]

    def __getitem__(self, key):
        print("read", key)
        return 2


for call in (
    lambda: dict(x=1, **{"x": 2}),
    lambda: dict(**{"x": 1}, x=2),
    lambda: dict(**{"x": 1}, **{"x": 2}),
    lambda: dict(**Mapping()),
    lambda: dict(x=1, **Mapping()),
):
    try:
        call()
    except TypeError:
        print("TypeError")
    else:
        print("accepted duplicate")

print(dict(x=1, **{"y": 2}) == {"x": 1, "y": 2})
print(dict({"x": 1}, **{"x": 2})["x"])
