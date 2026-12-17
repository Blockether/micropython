# requires: vis-profile

class DomainError(Exception):
    pass


class TransportError(DomainError, RuntimeError):
    pass


class Deadline(TransportError, TimeoutError):
    pass


class Denied(DomainError, PermissionError):
    pass


for cls, category in ((TransportError, RuntimeError), (Deadline, TimeoutError), (Denied, OSError)):
    try:
        raise cls("reason")
    except category as err:
        assert isinstance(err, DomainError)
        print(err.args)

try:
    class Bad(list, dict):
        pass
except TypeError:
    print("conflict")
