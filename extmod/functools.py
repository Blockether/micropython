from _functools import cache, lru_cache, partial, reduce, update_wrapper, wraps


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
