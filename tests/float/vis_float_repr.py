# requires: vis-profile
# Vis: float repr/str/json must match CPython 3.12 (shortest round-trip).
try:
    import struct
except ImportError:
    print("SKIP")
    raise SystemExit

if struct.unpack("<d", struct.pack("<d", 0.1))[0] != 0.1 or float("1e300") == float("inf"):
    print("SKIP")
    raise SystemExit
if repr(2.0**60 + 2**8) == repr(2.0**60):
    print("SKIP")  # single precision build
    raise SystemExit

cases = [
    0.56,
    0.1,
    0.2,
    0.3,
    0.1 + 0.2,
    1 / 3,
    2 / 3,
    0.5,
    1.5,
    100.0,
    1e15,
    1e16,
    1e17,
    123456789012345678.0,
    9007199254740993.0,
    1e-4,
    1e-5,
    0.00012345,
    1.2345e-5,
    1e22,
    1e23,
    5e-324,
    1e-323,
    2.2250738585072014e-308,
    2.225073858507201e-308,
    1.7976931348623157e308,
    4.35,
    2.675,
    1.1,
    3.14159,
    2.0**60,
    2.0**-1074 * 3,
    0.0,
    -0.0,
    -0.56,
    -1e100,
    1e100,
    9.999999999999999e22,
    1234567890123456.7,
    12345678901234567.0,
    0.000123,
    123.456,
    1e-7,
    5e-5,
    0.1 * 3,
    7.0e-10,
    4.0e16,
]
for x in cases:
    print(repr(x), str(x), float(repr(x)) == x)

for z in [0.56j, 1 + 0.56j, 0.1 + 0.2j, 1e16j, 1 + 1e-5j, 1e22 + 1e23j, -2.675 - 0.56j]:
    print(repr(z))

x = 0.56
print("{}".format(x), "%s" % x, "%r" % x, "{!r}".format(x), str([x, 1 / 3]))
# explicit format specs keep their own precision
print("{:g}".format(x), "%.3f" % x, "{:e}".format(x), "{:.2f}".format(1 / 3), "%.5g" % 1e-7)

# 20k pseudo-random doubles from raw bits: round trip + exact text vs CPython
state = 0x2545F4914F6CDD1D
mask = (1 << 64) - 1
bad = 0
h = 0
count = 0
first = []
while count < 20000:
    state ^= (state << 13) & mask
    state ^= state >> 7
    state ^= (state << 17) & mask
    bits = state
    if (bits >> 52) & 0x7FF == 0x7FF:
        continue
    v = struct.unpack("<d", struct.pack("<Q", bits))[0]
    r = repr(v)
    if float(r) != v:
        bad += 1
    for c in r:
        h = (h * 131 + ord(c)) & 0xFFFFFFFF
    if count < 50:
        first.append(r)
    count += 1
print(first)
print("random", count, "bad", bad, "hash", h)

# decimal-looking numbers stress shortest output
bad = 0
h = 0
for i in range(5000):
    v = (i * 7919 % 100003) / 1000.0
    r = repr(v)
    if float(r) != v:
        bad += 1
    for c in r:
        h = (h * 131 + ord(c)) & 0xFFFFFFFF
print("decimal", bad, h)
