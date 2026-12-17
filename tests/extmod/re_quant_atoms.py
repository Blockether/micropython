# requires: vis-profile
# Compare repeated atoms and line boundaries with CPython.
try:
    import re
except ImportError:
    print("SKIP")
    raise SystemExit

for pattern, text in (
    (r"[]a]{2}", "]a"),
    (r"[^]]{2}", "ab]"),
    (r"[a-]{2}", "a-"),
    (b"[a-\xff]{2}", b"z\xff"),
    (r"[A-\]]{2}", "Z]"),
    (r"[\]]{2}", "]]"),
    (r".{2}", "a\nbc"),
    (rb".{2}", b"a\nbc"),
    (r".{2}$", "ab\n"),
    (r"a{2}$", "aa\n"),
    (r"a{2}$", "aa\n\n"),
    (r"a{2}$", "aa\r\n"),
    (r".{2}$", "a\r"),
    (r"[\s\S]{2}", "a\n"),
):
    m = re.search(pattern, text)
    print(repr(m.group(0)) if m else None)

for pattern in ("[]", "[^]", "[a-", "[z-a]{2}", r"[a-\d]", r"[\w-z]"):
    try:
        re.compile(pattern)
        print("accepted")
    except Exception:
        print("invalid")
