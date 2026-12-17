# requires: vis-profile
# Parenthesised context managers, including expressions that start with '('.
class CM:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        print("enter", self.value)
        return self.value

    def __exit__(self, *exc):
        print("exit", self.value)

    async def __aenter__(self):
        return self.__enter__()

    async def __aexit__(self, *exc):
        self.__exit__(*exc)


with (
    CM(1),
    CM((2, 3)) as (x, y),
):
    print(x, y)
with (CM(4), CM(5)):
    print("body")
with (CM(6),):
    pass
with (CM)(7) as x:
    print(x)
with (CM(8), CM(9))[1] as x:
    print(x)
with (CM(10)) as x, CM(11) as y:
    print(x, y)
try:
    with (CM(12), CM(13)) as t:
        print("unexpected")
except (AttributeError, TypeError):
    print("tuple")


with (cm := CM(16)):
    print(cm.value)
for header in ("CM(1),", "(CM(1) as x,,)", "(CM(1) as x"):
    try:
        exec("with " + header + ": pass")
    except SyntaxError:
        print("invalid")


async def run():
    async with (CM(14) as x, CM(15) as y,):
        print(x, y)


try:
    run().send(None)
except StopIteration:
    pass
