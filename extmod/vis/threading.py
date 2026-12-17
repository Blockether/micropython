"""Thread primitives for the Vis SDK. Without _thread only the main thread exists."""

import time

try:
    import _thread
except ImportError:
    _thread = None

    def get_ident():
        return 1
else:
    get_ident = _thread.get_ident


def _wait(check, timeout):
    # Native lock.acquire ignores timeouts. Yield the GIL between attempts.
    start = time.ticks_ms()
    while not check():
        if timeout is not None and time.ticks_diff(time.ticks_ms(), start) >= timeout * 1000:
            return False
        if _thread is None:
            raise NotImplementedError("blocking waits require _thread")
        time.sleep_ms(1)
    return True


class Lock:
    def __init__(self):
        # Unix mutexes must be unlocked by their owner. A Python Lock can be
        # released by any thread, so only hold the mutex for state changes.
        self._guard = _thread.allocate_lock() if _thread else None
        self._held = False

    def locked(self):
        return self._held

    def _exchange(self, value):
        if self._guard:
            self._guard.acquire()
        try:
            previous = self._held
            self._held = value
            return previous
        finally:
            if self._guard:
                self._guard.release()

    def _take(self):
        return not self._exchange(True)

    def acquire(self, blocking=True, timeout=-1):
        if timeout != -1 and (not blocking or timeout < 0):
            raise ValueError("invalid lock timeout")
        if not blocking:
            return self._take()
        return _wait(self._take, None if timeout == -1 else timeout)

    def release(self):
        if not self._exchange(False):
            raise RuntimeError("release unlocked lock")

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


class RLock(Lock):
    def __init__(self):
        super().__init__()
        self._owner = None
        self._depth = 0

    def _is_owned(self):
        return self._owner == get_ident()

    def _take(self):
        if not self._is_owned():
            if not super()._take():
                return False
            self._owner = get_ident()
        self._depth += 1
        return True

    def release(self):
        if not self._is_owned():
            raise RuntimeError("not lock owner")
        self._depth -= 1
        if not self._depth:
            self._owner = None
            super().release()

    def _release_save(self):
        if not self._is_owned():
            raise RuntimeError("not lock owner")
        state = self._depth, self._owner
        self._depth = 1
        self.release()
        return state

    def _acquire_restore(self, state):
        self.acquire()
        self._depth, self._owner = state


class Condition:
    def __init__(self, lock=None):
        self._lock = RLock() if lock is None else lock
        self.acquire = self._lock.acquire
        self.release = self._lock.release
        self._waiters = []

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()

    def _check_owner(self):
        if hasattr(self._lock, "_is_owned"):
            if self._lock._is_owned():
                return
        elif not self.acquire(False):
            return
        else:
            self.release()
        raise RuntimeError("condition lock not held")

    def wait(self, timeout=None):
        self._check_owner()
        recursive = hasattr(self._lock, "_release_save")
        waiter = Lock()
        waiter.acquire()
        self._waiters.append(waiter)
        if recursive:
            state = self._lock._release_save()
        else:
            self.release()
        try:
            return waiter.acquire(timeout=-1 if timeout is None else max(timeout, 0))
        finally:
            if recursive:
                self._lock._acquire_restore(state)
            else:
                self.acquire()
            if waiter in self._waiters:
                self._waiters.remove(waiter)

    def wait_for(self, predicate, timeout=None):
        start = time.ticks_ms()
        result = predicate()
        while not result:
            remaining = None
            if timeout is not None:
                remaining = timeout - time.ticks_diff(time.ticks_ms(), start) / 1000
                if remaining <= 0:
                    break
            self.wait(remaining)
            result = predicate()
        return result

    def notify(self, n=1):
        self._check_owner()
        for _ in range(min(n, len(self._waiters))):
            self._waiters.pop(0).release()

    def notify_all(self):
        self.notify(len(self._waiters))


class Event:
    def __init__(self):
        self._cond = Condition()
        self._flag = False

    def is_set(self):
        return self._flag

    def set(self):
        with self._cond:
            self._flag = True
            self._cond.notify_all()

    def clear(self):
        with self._cond:
            self._flag = False

    def wait(self, timeout=None):
        with self._cond:
            return self._flag or self._cond.wait(timeout)


_active = {}
_registry = Lock()


class Thread:
    def __init__(self, group=None, target=None, name=None, args=(), kwargs=None, *, daemon=None):
        if group is not None:
            raise ValueError("group must be None")
        self._target = target
        self._args = args
        self._kwargs = {} if kwargs is None else kwargs
        self.name = name or "Thread-%s" % id(self)
        self._daemon = current_thread().daemon if daemon is None else daemon
        self.ident = None
        self._done = False
        self._locals = {}

    @property
    def daemon(self):
        return self._daemon

    @daemon.setter
    def daemon(self, value):
        with _registry:
            if self.ident is not None:
                raise RuntimeError("cannot set daemon status of active thread")
            self._daemon = value

    def start(self):
        if _thread is None:
            raise NotImplementedError("Thread.start requires _thread")
        with _registry:
            if self.ident is not None:
                raise RuntimeError("thread already started")
            self.ident = _thread.start_new_thread(self._bootstrap, ())
            _active[self.ident] = self

    def _bootstrap(self):
        # Do not expose a worker to its target before start publishes ident.
        with _registry:
            assert self.ident == get_ident()
        try:
            self.run()
        finally:
            self._target = self._args = self._kwargs = None
            self._locals.clear()
            with _registry:
                del _active[self.ident]
                self._done = True

    def run(self):
        if self._target is not None:
            self._target(*self._args, **self._kwargs)

    def is_alive(self):
        return self.ident is not None and not self._done

    def join(self, timeout=None):
        if self.ident is None or self is current_thread():
            raise RuntimeError("cannot join unstarted or current thread")
        _wait(lambda: self._done, timeout)


_main = Thread(name="MainThread", daemon=False)
_main.ident = get_ident()
_active[_main.ident] = _main


def _shutdown():
    # Workers may join the main thread or start more workers as they finish.
    _main._done = True
    while True:
        workers = [t for t in enumerate() if t is not _main and not t.daemon]
        if not workers:
            return
        for worker in workers:
            worker.join()


def main_thread():
    return _main


def current_thread():
    ident = get_ident()
    with _registry:
        if ident not in _active:
            # As on CPython, raw _thread workers have no exit notification.
            thread = Thread(name="Dummy-%s" % ident, daemon=True)
            thread.ident = ident
            _active[ident] = thread
        return _active[ident]


def enumerate():
    with _registry:
        return list(_active.values())


def active_count():
    return len(_active)


class local:
    def __getattr__(self, name):
        try:
            return current_thread()._locals[self][name]
        except KeyError:
            raise AttributeError(name)

    def __setattr__(self, name, value):
        current_thread()._locals.setdefault(self, {})[name] = value

    def __delattr__(self, name):
        try:
            del current_thread()._locals[self][name]
        except KeyError:
            raise AttributeError(name)


class Timer(Thread):
    def __init__(self, interval, function, args=None, kwargs=None):
        super().__init__(target=function, args=args or (), kwargs=kwargs)
        self.interval = interval
        self.finished = Event()

    def cancel(self):
        self.finished.set()

    def run(self):
        if not self.finished.wait(self.interval):
            super().run()
        self.finished.set()
