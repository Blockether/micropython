# requires: vis-profile

try:
    import json
    from io import BytesIO, StringIO
except ImportError:
    print("SKIP")
    raise SystemExit

if len("é") != 1:
    print("SKIP")
    raise SystemExit

# The default encoding must round-trip even isolated escaped surrogates.
for text in (r'"\ud800"', r'"\udc00"', r'"\ud800\ud800\udc00"', r'{"\u00e9":"\ud83d\ude00"}'):
    value = json.loads(text)
    encoded = json.dumps(value, separators=(",", ":"))
    print(encoded == text)
    stream = StringIO()
    json.dump(value, stream)
    print(stream.getvalue() == json.dumps(value, ensure_ascii=True))
    try:
        print(json.loads(encoded) == value)
    except ValueError:
        print("invalid output")

# Only an initial UTF-8 BOM on binary input is an encoding signature.
bom = b"\xef\xbb\xbf"
data = bom + b' ["' + bom + b'"]'
for load, arg in (
    (json.loads, data),
    (json.loads, bytearray(data)),
    (json.load, BytesIO(data)),
    (json.loads, "\ufeff[]"),
    (json.load, StringIO("\ufeff[]")),
    (json.loads, bom + bom + b"[]"),
    (json.loads, b" " + bom + b"[]"),
    (json.loads, b"\xef\xbb"),
    (json.loads, bom + b'"\xf0\x80\x80\x80"'),
):
    try:
        print(load(arg) == ["\ufeff"])
    except ValueError:
        print("rejected")
