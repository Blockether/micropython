# requires: vis-profile
# Empty tuple targets must consume and check the iterable, even when nested.
try:
    exec("x, () = 1, iter([])\nprint(x)")
    exec("() = iter([1])")
except (ValueError, SyntaxError) as exc:
    print(type(exc).__name__)


class Iterator:
    def __init__(self, hint):
        self.values = iter([1, 2, 3])
        self.hint = hint

    def __iter__(self):
        return self

    def __next__(self):
        return next(self.values)

    def __length_hint__(self):
        print("hint")
        if self.hint is None:
            raise RuntimeError
        if self.hint == "ignore":
            raise TypeError
        return self.hint


class Sized(Iterator):
    def __len__(self):
        print("length")
        return 2


for it in (Iterator(0), Iterator(None), Iterator(-1), Iterator("bad"), Iterator("ignore"),
           Iterator(NotImplemented), Iterator(1 << 100), Sized(None)):
    try:
        first, *rest, last = it
        print(first, rest, last)
    except (RuntimeError, ValueError, TypeError, OverflowError) as exc:
        print(type(exc).__name__, next(it))
