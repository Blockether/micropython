from _functools import cache, lru_cache, reduce, update_wrapper, wraps


class partial:
    """CPython-compatible partial: exposes func, args and keywords."""

    def __init__(self, func, *args, **keywords):
        if not callable(func):
            raise TypeError("the first argument must be callable")
        if isinstance(func, partial):
            args = func.args + args
            keywords = dict(func.keywords, **keywords)
            func = func.func
        self.func = func
        self.args = args
        self.keywords = keywords

    def __call__(self, *args, **keywords):
        merged = dict(self.keywords)
        merged.update(keywords)
        return self.func(*self.args, *args, **merged)

    def __repr__(self):
        parts = [repr(self.func)] + [repr(a) for a in self.args]
        parts += [k + "=" + repr(v) for k, v in self.keywords.items()]
        return "functools.partial(" + ", ".join(parts) + ")"


class cached_property:
    """Store the first successful result on the instance, not the class."""

    def __init__(self, func):
        self.func = func
        self.name = None

    def __set_name__(self, owner, name):
        if self.name is not None and self.name != name:
            raise TypeError("cached_property cannot have two names")
        self.name = name

    def __get__(self, instance, owner=None):
        if instance is None:
            return self
        if self.name is None:
            raise TypeError("cached_property needs __set_name__")
        value = self.func(instance)
        # MicroPython exposes a read-only __dict__. Write directly past __setattr__.
        object.__setattr__(instance, self.name, value)
        return value
