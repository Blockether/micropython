"""Runtime helpers for type-checked code. Type hints are not evaluated here."""

TYPE_CHECKING = False


def cast(typ, val):
    return val


def assert_type(val, typ):
    return val


def assert_never(arg):
    raise AssertionError("Expected code to be unreachable, but got: %r" % (arg,))
