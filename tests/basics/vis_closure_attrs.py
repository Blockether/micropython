# requires: vis-profile
# Decorated SDK operations store metadata on each returned closure.
def make(value):
    def run():
        return value

    return run


a, b = make(1), make(2)
op = object()
a.__vis_operation__ = op
print(a.__vis_operation__ is op, hasattr(b, "__vis_operation__"))
b.__vis_operation__ = 2
a.__vis_operation__ = 3
print(a.__dict__["__vis_operation__"], b.__vis_operation__)
del a.__vis_operation__
print(hasattr(a, "__vis_operation__"), b.__vis_operation__)
try:
    del a.__vis_operation__
except AttributeError:
    print("missing")
print(a.__name__, a(), b())
