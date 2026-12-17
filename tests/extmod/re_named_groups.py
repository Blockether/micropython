# requires: vis-profile
# Named captures use the same numbering as ordinary captures.
try:
    import re
except ImportError:
    print("SKIP")
    raise SystemExit

p = re.compile(r"(?:x)(a)(?P<outer>(?P<_b2>b)?c)(?P<empty>d*)")
m = p.search("-xabc")
print(m.group(1), m.group(2), m.group("outer"), m.group("_b2"))
print(sorted(m.groupdict().items()))
print(sorted(p.match("xac").groupdict("missing").items()))
print(p.match("xac").groupdict()["_b2"])
print(re.match("(?P<lhs>a)|(?P<rhs>b)", "b").group("rhs"))
print(re.match("(?P<item>.)+", "abc").group("item"))
print(re.match("(?P<a>.)(?P<b>.)(?P<c>.)(?P<d>.)(?P<e>.)", "12345").group("e"))
print(re.match("(a)", "a").groupdict())
print(re.match(rb"(?P<key>\w+)", b"foo").groupdict())
print(re.match(r"\(\?P<fake>(?P<real>.)", "(?P<fake>x").groupdict())
try:
    m.group("unknown")
except IndexError:
    print("IndexError")

for pattern in ("(?P<>a)", "(?P<1a>a)", "(?P<a-b>a)", "(?P<a", "(?P<a>a)(?P<a>b)"):
    try:
        re.compile(pattern)
        print("invalid pattern accepted")
    except Exception:
        print("invalid pattern")
