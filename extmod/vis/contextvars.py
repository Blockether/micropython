"""Context-local values for threads and asyncio tasks."""

import sys
import threading
from weakref import WeakKeyDictionary

_local = threading.local()
_missing = object()


def _task():
    core = sys.modules.get("asyncio.core")
    return (
        getattr(core, "cur_task", None)
        if threading.current_thread() is threading.main_thread()
        else None
    )


def _contexts():
    if not hasattr(_local, "contexts"):
        _local.contexts = WeakKeyDictionary()
    return _local.contexts


def _current():
    task = _task()
    if task is None:
        if not hasattr(_local, "root"):
            _local.root = Context()
        return _local.root
    contexts = _contexts()
    ctx = contexts.get(task)
    if ctx is None:
        ctx = contexts[task] = Context()
    return ctx


def _inherit(task):
    _contexts()[task] = copy_context()


def copy_context():
    return _current().copy()


class Context:
    def __init__(self):
        self._data = {}
        self._running = False

    def copy(self):
        ctx = Context()
        ctx._data = self._data.copy()
        return ctx

    def run(self, fn, /, *args, **kwargs):
        if self._running:
            raise RuntimeError("context is already active")
        previous = _current()
        task = _task()
        if task is None:
            _local.root = self
        else:
            _contexts()[task] = self
        self._running = True
        try:
            return fn(*args, **kwargs)
        finally:
            self._running = False
            if task is None:
                _local.root = previous
            else:
                _contexts()[task] = previous

    def __getitem__(self, var):
        return self._data[var]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def get(self, var, default=None):
        return self._data.get(var, default)

    def items(self):
        return self._data.items()

    def keys(self):
        return self._data.keys()

    def values(self):
        return self._data.values()


class Token:
    MISSING = object()

    def __init__(self, var, ctx):
        self.var = var
        self.old_value = ctx.get(var, self.MISSING)
        self._ctx = ctx


class ContextVar:
    def __init__(self, name, *, default=_missing):
        self.name = name
        self._default = default

    def get(self, default=_missing):
        value = _current().get(self, self._default if default is _missing else default)
        if value is _missing:
            raise LookupError(self.name)
        return value

    def set(self, value):
        ctx = _current()
        token = Token(self, ctx)
        ctx._data[self] = value
        return token

    def reset(self, token):
        if not isinstance(token, Token):
            raise TypeError("expected a token")
        if token._ctx is None:
            raise RuntimeError("token already used")
        if token.var is not self or token._ctx is not _current():
            raise ValueError("different context or variable")
        if token.old_value is Token.MISSING:
            token._ctx._data.pop(self, None)
        else:
            token._ctx._data[self] = token.old_value
        token._ctx = None
