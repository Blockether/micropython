"""Decorator used only by the standalone portable worker."""


class Extension:
    def __init__(self):
        self.handlers = {}

    def tool(self, handler):
        name = handler.__name__
        if name in self.handlers:
            raise ValueError("Duplicate tool: " + name)
        self.handlers[name] = handler
        return handler
