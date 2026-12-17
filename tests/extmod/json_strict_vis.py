# requires: float vis-profile

try:
    import json
    from io import StringIO
except ImportError:
    print("SKIP")
    raise SystemExit


for text in (
    ",1",
    ":null",
    "1,",
    "true false",
    "null\x00junk",
    "0\v",
    "[]\f",
    "[1 2]",
    "[truefalse]",
    "[,1]",
    "[1,,2]",
    "[1,]",
    "[1:2]",
    "[}",
    "{]",
    "[{} []]",
    '{"x":[1}}',
    '{"x":[] "y":2}',
    '{"x":{}:0}',
    '{"count" 42}',
    '{"k"}',
    '{"k":}',
    '{"k"::1}',
    '{"k":1,}',
    '{,"k":1}',
    "{1:2}",
    "{true:1}",
    "{null:[]}",
    "{[]:1}",
    "-",
    "+1",
    "01",
    "-00",
    "00.1",
    "-.1",
    "1.",
    "1.e2",
    "1e",
    "1e+",
    "1e--1",
    '"a\nb"',
    '"\x1f"',
    r'"\q"',
    r'"\x20"',
    r'"\u1Z23"',
    r'"\u123"',
    b'"\xff"',
    b'"\xc0\x80"',
    b'"\xe2\x82"',
    b'"\xf4\x90\x80\x80"',
):
    try:
        json.loads(text)
    except ValueError:
        continue
    print("accepted", repr(text))

try:
    json.load(StringIO('[{"k":1},]'))
except ValueError:
    print("rejected trailing comma")

print(json.loads(' \t[{"a" : [[], {}, -0, -1.25E+2]}, 0e-1]\r\n') == [{"a": [[], {}, 0, -125]}, 0])
print(json.loads(r'"\"\\\/\b\f\n\r\t\u0000"') == '"\\/\b\f\n\r\t\x00')
print(
    json.loads(b'"\xc2\xa2\xe2\x82\xac\xf0\x9f\x98\x80"')
    == json.loads(r'"\u00a2\u20AC\ud83d\ude00"')
)
