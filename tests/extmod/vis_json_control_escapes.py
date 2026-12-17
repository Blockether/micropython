# requires: vis-profile

try:
    import json
except ImportError:
    print("SKIP")
    raise SystemExit

# Checkpoints compare re-encoded JSON byte for byte.
for text in (r'"\b"', r'"\f"', r'{"a\bb":"\u0007\b\t\n\u000b\f\r\u000e"}'):
    print(json.dumps(json.loads(text), separators=(",", ":")))
