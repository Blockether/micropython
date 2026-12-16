"""Import modules by name at runtime."""


def import_module(name, package=None):
    if not isinstance(name, str):
        raise TypeError("module name must be a string")
    if not name:
        raise ValueError("Empty module name")
    if name.startswith("."):
        if not isinstance(package, str) or not package:
            raise TypeError("relative import requires a package name")
        suffix = name.lstrip(".")
        for _ in range(len(name) - len(suffix) - 1):
            end = package.rfind(".")
            if end < 0:
                raise ImportError("attempted relative import beyond top-level package")
            package = package[:end]
        name = package + "." + suffix if suffix else package
    # A nonempty fromlist returns the leaf module, not its top-level package.
    return __import__(name, None, None, ("__name__",))
