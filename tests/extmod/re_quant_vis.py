# requires: vis-profile
# Exact repeats must apply to the whole preceding atom.
try:
    import re
except ImportError:
    print("SKIP")
    raise SystemExit

print(re.search(r"\d{4}-[a-z]{2}", "x2025-ab").group(0))
print(re.match(r"a{2}$", "a{2}"))
print(re.match(rb".{03}?x", b"abcx").group(0))
print(re.match(r"(?P<item>ab|c){2}d", "abcd").group("item"))
print(re.match(r"(a|ab){2}c", "aabc").group(1))
print(re.match(r"(?:(?:ab){2}c){2}", "ababcababc").group(0))
print(re.match(r"(a{50}){0}(b){1}", "b").groups())
print(re.match(r"x{0}|y", "y").group(0))
print(re.match(r"\{2\}[{}]{2}a{word}", "{2}{}a{word}").group(0))


def reject(pattern):
    try:
        re.compile(pattern)
    except Exception:
        return
    raise AssertionError(pattern)


for pattern in ("{2}", "^{2}", "a|{2}", "a+{2}", "a{2}{2}", "a{2}*", "a{99999999999999999999}"):
    reject(pattern)

import sys

if sys.implementation.name == "micropython":
    for pattern in ("a{2,3}", "a{2,}", "a{,3}", "a{,}", "a{2}+"):
        reject(pattern)
    # Count, nested expansion, cumulative expansion and signed jump limits.
    for pattern in ("a{1025}", "(?:a{100}){100}", "a{1024}b{1024}c{4}", "(?:a{64})?"):
        reject(pattern)
