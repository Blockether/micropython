# requires: vis-profile

try:
    import json
    from io import BytesIO
except ImportError:
    print("SKIP")
    raise SystemExit

if len("é") != 1:
    print("SKIP")
    raise SystemExit

# A non-ASCII second character distinguishes UTF-16LE from UTF-32LE.
for bom, raw in (
    (b"\xff\xfe", b'"\x00\x00\x4e\x3d\xd8\x00\xde"\x00'),
    (b"\xfe\xff", b'\x00"\x4e\x00\xd8\x3d\xde\x00\x00"'),
    (b"\xff\xfe\x00\x00", b'"\x00\x00\x00\x00\x4e\x00\x00\x00\xf6\x01\x00"\x00\x00\x00'),
    (b"\x00\x00\xfe\xff", b'\x00\x00\x00"\x00\x00\x4e\x00\x00\x01\xf6\x00\x00\x00\x00"'),
):
    for data in (raw, bom + raw):
        for load, arg in (
            (json.loads, data),
            (json.loads, bytearray(data)),
            (json.load, BytesIO(data)),
        ):
            try:
                print(load(arg) == "一😀")
            except ValueError:
                print("rejected valid input")

for data in (b"0\x00", b"\x000", b"0\x00\x00\x00", b"\x00\x00\x000"):
    try:
        print(json.loads(data) == 0)
    except ValueError:
        print("rejected valid number")

# Truncated code units, out-of-range scalar, trailing NUL and repeated BOM.
for data in (
    b"\xff\xfe0\x00\x00",
    b"\x00\x00\x000\x00\x00",
    b'\x00\x00\x00"\x00\x11\x00\x00\x00\x00\x00"',
    b"\xfe\xff\x000\x00\x00",
    b"\xff\xfe\xff\xfe0\x00",
    b"\x00\x00\xfe\xff\x00\x00\xfe\xff\x00\x00\x000",
):
    try:
        json.loads(data)
    except ValueError:
        continue
    print("accepted invalid data", data)
