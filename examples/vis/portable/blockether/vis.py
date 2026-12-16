"""Decorator used only by the standalone portable worker."""


class Extension:
    def __init__(self, *, declaration=None):
        self.declaration = declaration
        self.handlers = {}
        self.groups = {}

    def expose(self, obj, *, name):
        if name in self.groups:
            raise ValueError("Duplicate group: " + name)
        self.groups[name] = obj

    def tool(self, handler=None, *, name=None):
        def register(fn):
            target = fn.__name__ if name is None else name
            if target in self.handlers:
                raise ValueError("Duplicate tool: " + target)
            self.handlers[target] = fn
            return fn

        return register if handler is None else register(handler)
