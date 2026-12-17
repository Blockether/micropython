# requires: vis-profile

try:
    import json
    from io import StringIO
except ImportError:
    print("SKIP")
    raise SystemExit

if len("é") != 1:
    print("SKIP")
    raise SystemExit

value = {"ż": ["é漢😀", "\x7f\x80\u07ff\u0800\uffff\U00010000\U0010ffff", '\\u1234"\n\x00']}
for ascii_only in (False, True):
    text = json.dumps(value, ensure_ascii=ascii_only)
    print(text)
    print(json.loads(text) == value)
    stream = StringIO()
    print(json.dump(value, stream, ensure_ascii=ascii_only))
    print(stream.getvalue() == text)
    print(json.dumps(value, separators=(",", ":"), ensure_ascii=ascii_only))
