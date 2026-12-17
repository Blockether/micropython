# requires: vis-profile

for s, part in (("abcabc", "abc"), ("ść", "ść"), (b"abcabc", b"ab"), ("", "")):
    for value in (part, part + part, s[:0], s + part):
        print(s.removeprefix(value), s.removesuffix(value))
try:
    "hello".removeprefix(b"h")
except TypeError:
    print("type")
for name in ("", "_", "a1", "1a", "a.b", "for", "Świt"):
    print(name.isidentifier())


class Source(str):
    def __repr__(self):
        return str.__str__(self)


print(repr(Source("value")))
