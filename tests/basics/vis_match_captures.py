# requires: vis-profile
# A failed alternative must not overwrite the class used by the next one.
x = int
match [1, 2]:
    case [x, 0] | [1, x() as x] if x == 2:
        print(x)


# Alternatives may capture the same names in a different order.
def nested(value):
    a, b = 10, 20
    match value:
        case [[a, b, 0] | [b, a, 1], 2] if a < b:
            print("matched", a, b)
        case _:
            print("fallback", a, b)


nested([[3, 4, 0], 2])
nested([[4, 3, 1], 2])
nested([[4, 3, 1], 0])
nested([[3, 4, 1], 2])
