# requires: vis-profile

class Mapping(dict):
    def get(self, key, default):
        print("get", key)
        if key == "x":
            return 42
        if key == "y":
            return None
        return default


m = Mapping(x=1, y=2, z=3)
match m:
    case {"x": x, "y": y, **rest}:
        print(x, y, rest["z"], len(rest))
match m:
    case {"z": z}:
        print("unexpected", z)
    case _:
        print("missing")
match Mapping():
    case {"x": x}:
        print("unexpected", x)
    case _:
        print("empty")


class Items(list):
    pass


class Named(Items):
    __match_args__ = ("label",)
    label = "named"


for obj in (Items([1]), Named([2])):
    try:
        match obj:
            case Named(label):
                print(label)
            case Items(value):
                print(value is obj)
    except TypeError:
        print("unexpected TypeError")
