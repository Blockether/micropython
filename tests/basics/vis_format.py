# requires: fstring vis-profile
# Custom specs reach __format__ before the built-in spec parser.


class Value:
    def __repr__(self):
        return "REPR"

    def __str__(self):
        return "STR"

    def __format__(self, spec):
        return "FMT:" + spec


class Child(Value):
    pass


x = Child()
print(f"{x}", f"{x=}", f"{x=!s}", f"{x=!r}")
print(f"{x:tag}", f"{x=:tag}", f"{x=:}", f"{x = }")
print("{} {:} {:tag} {:{}}".format(x, x, x, x, "nested"))
print("{!s:>5} {!r}".format(x, x))


class Bad:
    def __format__(self, spec):
        return 42


try:
    print(f"{Bad()}")
except TypeError:
    print("TypeError")


class Fallback:
    def __getattr__(self, name):
        raise AssertionError(name)

    def __str__(self):
        return "fallback"


print("{}".format(Fallback()))
