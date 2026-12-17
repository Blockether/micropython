# requires: vis-profile
# Listing a module should never resolve its lazy attributes.
import __main__ as module

calls = []


def __getattr__(name):
    calls.append(name)
    raise AttributeError(name)


def __dir__():
    return ("zebra", "alpha")


print(dir(module))
print(len(calls))
del __dir__
names = dir(module)
print("calls" in names, "__getattr__" in names, len(calls))
