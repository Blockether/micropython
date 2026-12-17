# requires: vis-profile

import os
import sys

if not hasattr(os, "environ") or not hasattr(os, "putenv"):
    print("SKIP")
    raise SystemExit


def rejects(error, fn, *args):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError("invalid environment entry accepted")


env = os.environ
key = "VIS_ENV_PARITY_2452"
old = env.pop(key, None)
try:
    missing = object()
    assert os.getenv(key, missing) is missing
    value = "caf\u00e9=\u2603=\U0001f600"
    env.update([(key, value)])
    assert os.getenv(key) == value
    assert dict(env)[key] == value
    snapshot = env.copy()
    env[key] = ""
    assert env.setdefault(key, "fallback") == ""
    assert os.getenv(key, missing) == ""
    assert snapshot[key] == value
    rejects(ValueError, os.putenv, key + "\0suffix", "bad")
    rejects(ValueError, os.putenv, key, "bad\0suffix")
    rejects(ValueError, os.putenv, key + "=suffix", "bad")
    rejects(ValueError, os.unsetenv, key + "\0suffix")
    if sys.implementation.name == "micropython":
        # Vis reads through the native environment, unlike CPython's cached mapping.
        rejects(ValueError, os.getenv, key + "\0suffix")
        rejects(ValueError, os.putenv, "", "bad")
        rejects(ValueError, os.unsetenv, key + "=suffix")
        assert os.getenv(key) == ""
        os.putenv(key, value)
        assert env[key] == value
        os.unsetenv(key)
        os.unsetenv(key)
        assert key not in env and key not in env.copy()
    else:
        del env[key]
    assert os.getenv(key, missing) is missing
finally:
    if old is None:
        env.pop(key, None)
    else:
        env[key] = old
print("ok")
