# requires: vis-profile

import os
import sys

if sys.platform not in ("linux", "darwin", "freebsd"):
    print("SKIP")
    raise SystemExit

env = os.environ
key = "VIS_ENVIRON_TEST_2399"
old = env.pop(key, None)
try:
    print(env.copy().get("PATH") == os.getenv("PATH"))
    print(env.get(key, "missing"), key in env)
    try:
        env[key]
    except KeyError:
        print("KeyError")
    print(env.setdefault(key, "a=b"), os.getenv(key), env.setdefault(key, "other"))
    print(key in env, key in list(env), dict(env)[key], env.copy()[key])
    env.update({key: ""})
    print(env[key] == "", os.getenv(key) == "", env.pop(key) == "")
    print(os.getenv(key) is None, env.pop(key, "gone"))
    env[key] = "safe"
    for name, value in (
        (key, 1),
        (b"key", "bad"),
        (key + "=x", "bad"),
        (key + "\0x", "bad"),
        (key, "bad\0x"),
    ):
        try:
            env[name] = value
        except (TypeError, ValueError) as exc:
            print(type(exc).__name__)
    print(env[key], os.getenv(key))
    del env[key]
    print(key not in env, os.getenv(key) is None)
finally:
    if old is not None:
        env[key] = old
    else:
        env.pop(key, None)
