# requires: vis-profile
# Structural pattern matching: order, guards, captures and contextual names.
match = lambda x: x
case = 42
print(match(case))


class Point:
    __match_args__ = ("x", "y")
    origin = 0

    def __init__(self, x, y):
        self.x, self.y = x, y


def describe(value):
    match value:
        case None | True | False:
            return "singleton", value
        case -2 | 4 as x if x > 0:
            return "positive", x
        case Point.origin:
            return "origin"
        case {"point": Point(x, y=2), **rest} if x > 0:
            return "point", x, rest
        case ["go", a, *middle, b]:
            return a, middle, b
        case (1, a) | (a, 1):
            return "pair", a
        case int(x) if x < 0:
            return "negative", x
        case []:
            return "empty"
        case _:
            return "other"


for v in (None, True, False, 0, 1, -2, 4, "", (), ["go", 2, 3, 4, 5], (1, 2), (3, 1), {"point": Point(4, 2), "k": 1}, {"point": Point(-1, 2)}):
    print(describe(v))


def subject():
    print("subject")
    return 3


for i in range(3):
    match subject(), i:
        case 3, 0:
            continue
        case 3, 1:
            match i:
                case 1:
                    print("nested")
        case 3, 2:
            break

for pat in ("[x, x]", "[x] | [y]", "[*x, *y]", "_ | 2", "1 as _", "{**_}"):
    try:
        exec("match 0:\n case " + pat + ": pass")
    except SyntaxError:
        print("invalid", pat)


# A failed pattern skips its guard, a failed guard continues with the next case.
def guard(v):
    print("guard", v)
    return v > 1


for v in ([1], [1, 2], [2], (1,), b"a", range(3), {}, {"a": 1}):
    match v:
        case [x] if guard(x):
            print("guarded", x)
        case [*head, 2]:
            print("star", head)
        case {"a": 1} as mapping:
            print("mapping", mapping)
        case {}:
            print("empty mapping")
        case _:
            print("fallback")

match (1, 2):
    case ((0, x) | (1, x)) as pair:
        print("or", x, pair)
match 10:
    case 11:
        print("not reached")
print("done")
