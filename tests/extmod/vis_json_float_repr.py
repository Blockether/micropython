# requires: vis-profile
# Vis: json floats use the shortest round-trip repr, like CPython 3.12.
try:
    import json
except ImportError:
    print("SKIP")
    raise SystemExit

if repr(2.0**60 + 2**8) == repr(2.0**60):
    print("SKIP")  # single precision build
    raise SystemExit

print(json.dumps([0.56, 0.1 + 0.2, 1e16, 1e-5, -0.0, 1 / 3, 1e22, 123.456]))
print(json.dumps({"a": 0.56}))
