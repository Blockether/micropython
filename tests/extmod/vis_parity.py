# requires: vis-profile

"""Compare common Vis data transformations against CPython on every native port."""

import json
import re

row = {"id": 1, "name": 2, "email": 3, "age": 4}
print(list(row.values()))
for i in range(40):
    row[str(i)] = i
for i in range(0, 40, 2):
    del row[str(i)]
    row[str(i)] = i
print(list(row.values()))
print(list(json.loads(json.dumps(row)).keys()) == list(row.keys()))
for date in ("2026-03-16", "123-01-02", "1{4}-2{2}-3{2}"):
    print(bool(re.match(r"^\d{4}-\d{2}-\d{2}$", date)))
for text in ('{"count" 42}', "[1 2]", "[1,]", '{"a":1,"b":[2,3]}'):
    try:
        print(json.loads(text))
    except ValueError:
        print("invalid")
