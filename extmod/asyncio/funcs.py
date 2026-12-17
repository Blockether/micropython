# MicroPython asyncio module
# MIT license; Copyright (c) 2019-2022 Damien P. George

from . import core


async def to_thread(func, *args, **kwargs):
    try:
        import _thread
    except ImportError:
        if hasattr(core, "_to_thread"):
            return await core._to_thread(func, args, kwargs)
        raise NotImplementedError("asyncio.to_thread requires _thread")
    from .event import ThreadSafeFlag

    done = ThreadSafeFlag()
    result = error = None

    def run():
        nonlocal result, error
        try:
            result = func(*args, **kwargs)
        except BaseException as exc:
            error = exc
        finally:
            done.set()

    _thread.start_new_thread(run, ())
    await done.wait()
    if error is not None:
        raise error
    return result


async def _run(waiter, aw, /):
    try:
        result = await aw
        status = True
    except BaseException as er:
        result = None
        status = er
    if waiter.data is None:
        # The waiter is still waiting, cancel it.
        if waiter.cancel():
            # Waiter was cancelled by us, change its CancelledError to an instance of
            # CancelledError that contains the status and result of waiting on aw.
            # If the wait_for task subsequently gets cancelled externally then this
            # instance will be reset to a CancelledError instance without arguments.
            waiter.data = core.CancelledError(status, result)


async def wait_for(aw, /, timeout, sleep=core.sleep):
    aw = core._promote_to_task(aw)
    if timeout is None:
        return await aw

    # Run aw in a separate runner task that manages its exceptions.
    runner_task = core.create_task(_run(core.cur_task, aw))

    try:
        # Wait for the timeout to elapse.
        await sleep(timeout)
    except core.CancelledError as er:
        status = er.value
        if status is None:
            # This wait_for was cancelled externally, so cancel aw and re-raise.
            runner_task.cancel()
            raise er
        elif status is True:
            # aw completed successfully and cancelled the sleep, so return aw's result.
            return er.args[1]
        else:
            # aw raised an exception, propagate it out to the caller.
            raise status

    if aw.done():
        er = aw.data
        await runner_task
        if isinstance(er, StopIteration):
            return er.value
        raise er

    # The sleep finished before aw, so cancel aw and raise TimeoutError.
    runner_task.cancel()
    await runner_task
    raise core.TimeoutError


def wait_for_ms(aw, /, timeout):
    return wait_for(aw, timeout, core.sleep_ms)


def gather(*aws, return_exceptions=False):
    # Register callbacks now, even if the caller waits later.
    ts = [core._promote_to_task(aw) for aw in aws]
    waiters = core.TaskQueue()
    remaining = 0
    error = None
    cancelling = False

    def done(t, er, /):
        nonlocal remaining, error
        remaining -= 1
        if error is None and not return_exceptions and not isinstance(er, StopIteration):
            error = er
        elif remaining:
            return
        while waiters.peek():
            core._task_queue.push(waiters.pop())

    for t in ts:
        if t.state is True:
            t.state = done
            remaining += 1
        elif not t.state:
            if error is None and not return_exceptions and not isinstance(t.data, StopIteration):
                error = t.data
        else:
            raise RuntimeError("can't gather")

    finished = False

    def cancel():
        nonlocal error, cancelling
        if error is not None or not remaining:
            return False
        error = core.CancelledError()
        cancelling = True
        for t in ts:
            if t.state is done:
                t.cancel()
        return True

    def wait():
        nonlocal finished
        # Only cancellation of the group must join all children's cleanup.
        while remaining and (error is None or cancelling):
            waiters.push(core.cur_task)
            core.cur_task.data = waiters
            try:
                yield
            except core.CancelledError:
                if not cancel() and not cancelling:
                    raise

        if not finished:
            finished = True
            for i in range(len(ts)):
                t = ts[i]
                if t.state is done:
                    # An exception woke us early. Let the other children keep running.
                    t.state = True
                elif isinstance(t.data, StopIteration):
                    ts[i] = t.data.value
                else:
                    ts[i] = t.data
        if error is not None:
            raise error
        return ts

    return _Group(wait, cancel)


class _Group:
    def __init__(self, wait, cancel):
        self.wait = wait
        self.cancel = cancel

    def __iter__(self):
        return self.wait()
