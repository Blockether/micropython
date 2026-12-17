# requires: vis-profile

try:
    import json
except ImportError:
    print("SKIP")
    raise SystemExit


for base, arg in (
    (dict, {}),
    (list, [1]),
    (tuple, [1]),
    (set, [1]),
    (int, 42),
    (str, "text"),
    (Exception, "message"),
):

    class Masked(base):
        def __repr__(self):
            return "<masked>"

    class Child(Masked):
        pass

    obj = Child(arg)
    print(obj, str(obj), repr(obj))


class Record(dict):
    def __repr__(self):
        return repr({k: v for k, v in self.items() if v is not None})

    def __str__(self):
        return "summary"


record = Record(id=42, ip=True, optional=None)
print(str(record), "optional" in repr(record))
encoded = json.dumps([record])
try:
    print(json.loads(encoded) == [{"id": 42, "ip": True, "optional": None}])
except ValueError:
    print("invalid JSON")


class Bad(dict):
    def __repr__(self):
        return 42

    def __str__(self):
        return None


for convert in (repr, str):
    try:
        print(convert(Bad()))
    except TypeError:
        print("TypeError")


class Label(str):
    def __str__(self):
        return "not the label"


class Value:
    def __repr__(self):
        return Label("label")


print([Value()])
try:
    print(json.dumps(Value()))
except TypeError:
    print("TypeError")
