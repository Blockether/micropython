# requires: vis-profile

try:
    from typing import TYPE_CHECKING, assert_never, assert_type, cast
except ImportError:
    print("SKIP")
    raise SystemExit

assert TYPE_CHECKING is False
obj = []
assert cast(str, obj) is obj
assert assert_type(obj, int) is obj
try:
    assert_never(obj)
except AssertionError:
    pass
else:
    raise AssertionError
print("ok")
