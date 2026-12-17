# requires: vis-profile
# Two-character keys look like valid pairs if a mapping is treated as an iterable.
class Record(dict):
    pass


class Mapping:
    def keys(self):
        return ["id", "ip"]

    def __getitem__(self, key):
        return record[key]

    def __iter__(self):
        raise AssertionError


record = Record(id=42, ip=True)
for source in (record, Mapping()):
    print(dict(source) == {"id": 42, "ip": True})
    result = {"old": 1}
    result.update(source, id=7)
    print(result == {"old": 1, "id": 7, "ip": True})
    print({**source} == record)


class Pairs:
    def __getattr__(self, name):
        raise AttributeError(name)

    def __iter__(self):
        return iter([("id", 42)])


print(dict(Pairs()) == {"id": 42})
try:
    print({**Pairs()})
except TypeError:
    print("TypeError")
