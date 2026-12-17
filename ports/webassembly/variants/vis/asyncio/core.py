# MicroPython asyncio module, for use with webassembly port
# MIT license; Copyright (c) 2019-2024 Damien P. George

from time import ticks_ms as ticks, ticks_diff, ticks_add
import sys, js, jsffi

# Import TaskQueue and Task from built-in C code.
from _asyncio import TaskQueue, Task


################################################################################
# Exceptions


class CancelledError(BaseException):
    pass


class TimeoutError(Exception):
    pass


################################################################################
# Sleep functions


# "Yield" once, then raise StopIteration
class SingletonGenerator:
    def __init__(self):
        self.state = None
        self.exc = StopIteration()

    def __iter__(self):
        return self

    def __next__(self):
        if self.state is not None:
            _task_queue.push(cur_task, self.state)
            self.state = None
            return None
        else:
            self.exc.__traceback__ = None
            raise self.exc


# Pause task execution for the given time (integer in milliseconds, MicroPython extension)
# Use a SingletonGenerator to do it without allocating on the heap
def sleep_ms(t, sgen=SingletonGenerator()):
    assert sgen.state is None
    sgen.state = ticks_add(ticks(), max(0, t))
    return sgen


# Pause task execution for the given time (in seconds)
async def sleep(delay, result=None):
    await sleep_ms(int(delay * 1000))
    return result


################################################################################
# Main run loop

asyncio_timer = None


class TopLevelCoro:
    @staticmethod
    def set(resolve, reject):
        TopLevelCoro.resolve = resolve
        TopLevelCoro.reject = reject

    @staticmethod
    def send(value):
        TopLevelCoro.resolve()


class ThenableEvent:
    def __init__(self, thenable):
        self.waiting = None  # Task waiting on completion of this thenable
        thenable.then(self.set, self.cancel)

    def set(self, value=None):
        # Thenable/Promise is fulfilled, set result and schedule any waiting task.
        self.result = value
        if self.waiting:
            _task_queue.push(self.waiting)
            self.waiting = None

    def cancel(self, value=None):
        # Thenable/Promise is rejected, set error and schedule any waiting task.
        self.error = jsffi.JsException(
            value, getattr(value, "name", None), getattr(value, "message", None)
        )
        if self.waiting:
            _task_queue.push(self.waiting)
            self.waiting = None

    def remove(self, task):
        self.waiting = None

    # async
    def wait(self):
        # Set the calling task as the task waiting on this thenable.
        self.waiting = cur_task
        # Set calling task's data to this object so it can be removed if needed.
        cur_task.data = self
        # Wait for the thenable to fulfill.
        yield
        # Raise the error, or return the result, of the thenable.
        if hasattr(self, "error"):
            raise self.error
        return self.result


# Ensure the awaitable is a task
def _promote_to_task(aw):
    return aw if isinstance(aw, Task) else create_task(aw)


def _schedule_run_iter(dt):
    global asyncio_timer
    if asyncio_timer is not None:
        js.clearTimeout(asyncio_timer)
    asyncio_timer = js.setTimeout(_run_iter, dt)


# True while _run_iter is running, including while it is suspended in
# jsffi.run_sync().
_run_iter_active = False


# This is "async def" so that the timer's call returns a coroutine, which
# the port then resumes through proxy_c_to_js_resume.  On a jspi build
# that entry allows jsffi.run_sync() to suspend, so tasks may use it.
async def _run_iter():
    global _run_iter_active
    if _run_iter_active:
        # A suspended _run_iter will run the queued tasks when it resumes.
        return
    _run_iter_active = True
    try:
        _run_iter_body()
    finally:
        _run_iter_active = False


def _run_iter_body():
    global cur_task
    excs_all = (CancelledError, Exception)  # To prevent heap allocation in loop
    excs_stop = (CancelledError, StopIteration)  # To prevent heap allocation in loop
    while True:
        # Wait until the head of _task_queue is ready to run
        t = _task_queue.peek()
        if t:
            # A task waiting on _task_queue; "ph_key" is time to schedule task at
            dt = max(0, ticks_diff(t.ph_key, ticks()))
        else:
            # No tasks can be woken so finished running
            cur_task = _top_level_task
            return

        if dt > 0:
            # schedule to call again later
            cur_task = _top_level_task
            _schedule_run_iter(dt)
            return

        # Get next task to run and continue it
        t = _task_queue.pop()
        cur_task = t
        try:
            # Continue running the coroutine, it's responsible for rescheduling itself
            exc = t.data
            if not exc:
                t.coro.send(None)
            else:
                # If the task is finished and on the run queue and gets here, then it
                # had an exception and was not await'ed on.  Throwing into it now will
                # raise StopIteration and the code below will catch this and run the
                # call_exception_handler function.
                t.data = None
                t.coro.throw(exc)
        except excs_all as er:
            # Check the task is not on any event queue
            assert t.data is None
            # Release self-referencing contexts once the coroutine cannot resume.
            contexts = sys.modules.get("contextvars")
            if contexts is not None and hasattr(contexts, "_contexts"):
                contexts._contexts().pop(t, None)
            # This task is done.
            if t.state:
                # Task was running but is now finished.
                waiting = False
                if t.state is True:
                    # "None" indicates that the task is complete and not await'ed on (yet).
                    t.state = None
                elif callable(t.state):
                    # The task has a callback registered to be called on completion.
                    t.state(t, er)
                    t.state = False
                    waiting = True
                else:
                    # Schedule any other tasks waiting on the completion of this task.
                    while t.state.peek():
                        _task_queue.push(t.state.pop())
                        waiting = True
                    # "False" indicates that the task is complete and has been await'ed on.
                    t.state = False
                if not waiting and not isinstance(er, excs_stop):
                    # An exception ended this detached task, so queue it for later
                    # execution to handle the uncaught exception if no other task retrieves
                    # the exception in the meantime (this is handled by Task.throw).
                    _task_queue.push(t)
                # Save return value of coro to pass up to caller.
                t.data = er
            elif t.state is None:
                # Task is already finished and nothing await'ed on the task,
                # so call the exception handler.

                # Save exception raised by the coro for later use.
                t.data = exc

                # Create exception context and call the exception handler.
                Loop.call_exception_handler(
                    {"message": "Task exception wasn't retrieved", "exception": exc, "future": t}
                )


# Create and schedule a new task from a coroutine.
def create_task(coro):
    if not hasattr(coro, "send"):
        raise TypeError("coroutine expected")
    t = Task(coro, globals())
    contexts = sys.modules.get("contextvars")
    if contexts is not None and hasattr(contexts, "_inherit"):
        contexts._inherit(t)
    _task_queue.push(t)
    return t


# Task used to suspend and resume top-level await.
_top_level_task = Task(TopLevelCoro, globals())

################################################################################
# Event loop wrapper


cur_task = _top_level_task


class Loop:
    _exc_handler = None

    def create_task(coro):
        return create_task(coro)

    def close():
        pass

    def set_exception_handler(handler):
        Loop._exc_handler = handler

    def get_exception_handler():
        return Loop._exc_handler

    def default_exception_handler(loop, context):
        print(context["message"], file=sys.stderr)
        print("future:", context["future"], "coro=", context["future"].coro, file=sys.stderr)
        sys.print_exception(context["exception"], sys.stderr)

    def call_exception_handler(context):
        (Loop._exc_handler or Loop.default_exception_handler)(Loop, context)


def get_event_loop():
    return Loop


def current_task():
    assert cur_task is not None
    return cur_task


def new_event_loop():
    global _task_queue
    _task_queue = TaskQueue(_schedule_run_iter)  # TaskQueue of Task instances.
    return Loop


# Workers receive values, not proxies. Tag containers so tuples, bytes and
# non-string dictionary keys survive the JSON round trip in both directions.
def _pack(value, memo=None):
    import binascii

    t = type(value)
    # Small integers are immediate values on the 32-bit WASM port.
    if value is None or t is bool or (t is int and -(1 << 30) <= value < (1 << 30)):
        return value
    # Number objects in traversal order. Only completed objects can be reused.
    if memo is None:
        memo = {}
    key = id(value)
    if key in memo:
        if memo[key] is None:
            raise TypeError("cannot transfer cyclic values to or from a worker")
        return ["ref", memo[key]]
    index = len(memo)
    memo[key] = None
    if t in (int, str):
        data = value
    elif t is float:
        data = repr(value)
    elif t is bytes:
        data = binascii.hexlify(value).decode()
    elif t in (tuple, list):
        data = [_pack(x, memo) for x in value]
    elif t is dict:
        data = [[_pack(k, memo), _pack(v, memo)] for k, v in value.items()]
    else:
        raise TypeError("cannot transfer " + t.__name__ + " to or from a worker")
    memo[key] = index
    return [t.__name__, data]


def _unpack(value, memo=None):
    import binascii

    if type(value) is not list:
        return value
    tag, data = value
    if tag == "ref":
        return memo[data]
    if memo is None:
        memo = []
    index = len(memo)
    memo.append(None)
    if tag in ("int", "str"):
        result = data
    elif tag == "float":
        result = float(data)
    elif tag == "bytes":
        result = binascii.unhexlify(data)
    elif tag == "dict":
        result = {_unpack(k, memo): _unpack(v, memo) for k, v in data}
    else:
        items = [_unpack(x, memo) for x in data]
        result = tuple(items) if tag == "tuple" else items
    memo[index] = result
    return result


def _worker_call(request):
    import json, marshal

    try:
        code, name, args, kwargs = _unpack(json.loads(request))
        namespace = {"__name__": "__main__"}
        func = type(_worker_call)(marshal.loads(code), namespace)
        namespace[name] = func
        return json.dumps([None, _pack(func(*args, **kwargs))])
    except BaseException as exc:
        try:
            return json.dumps([type(exc).__name__, _pack(exc.args)])
        except TypeError:
            return json.dumps(["RuntimeError", str(exc)])


async def _to_thread(func, args, kwargs):
    import builtins, json, marshal

    code = marshal.dumps(jsffi._worker_code(func))
    job = js.Module._startPythonWorker(json.dumps(_pack((code, func.__name__, args, kwargs))))
    try:
        error, data = json.loads(await job.result)
    finally:
        job.close()
    value = _unpack(data)
    if error is None:
        return value
    cls = getattr(builtins, error, None)
    if isinstance(cls, type) and issubclass(cls, Exception) and type(value) is tuple:
        raise cls(*value)
    raise RuntimeError(error + ": " + str(value))


# Initialise default event loop.
new_event_loop()
