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


def _vis_gather(*aws, return_exceptions=False):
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

    def remove(task):
        # Task.cancel removes the waiter before rescheduling it. Cancel children
        # now, unless a child called us (Task.cancel cannot cancel itself).
        waiters.remove(task)
        if core.cur_task is None or core.cur_task.state is not done:
            cancel()

    def wait(group):
        nonlocal finished
        # Only cancellation of the group must join all children's cleanup.
        while remaining and (error is None or cancelling):
            waiters.push(core.cur_task)
            core.cur_task.data = group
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
                elif (
                    return_exceptions
                    and isinstance(t.data, core.CancelledError)
                    and not t.data.args
                ):
                    # CPython supplies an empty message for a cancelled child.
                    ts[i] = core.CancelledError("")
                else:
                    ts[i] = t.data
        if error is not None:
            raise error
        return ts

    return _Group(wait, cancel, remove)


class _Group:
    def __init__(self, wait, cancel, remove):
        self.wait = wait
        self.cancel = cancel
        self.remove = remove

    def __iter__(self):
        return self.wait(self)


# Keep upstream scheduling for non-Vis ports.
class _Remove:
    @staticmethod
    def remove(t, /):
        pass


# async
def gather(*aws, return_exceptions=False):
    def done(t, er, /):
        # Sub-task "t" has finished, with exception "er".
        nonlocal state
        if gather_task.data is not _Remove:
            # The main gather task has already been scheduled, so do nothing.
            # This happens if another sub-task already raised an exception and
            # woke the main gather task (via this done function), or if the main
            # gather task was cancelled externally.
            return
        elif not return_exceptions and not isinstance(er, StopIteration):
            # A sub-task raised an exception, indicate that to the gather task.
            state = er
        else:
            state -= 1
            if state:
                # Still some sub-tasks running.
                return
        # Gather waiting is done, schedule the main gather task.
        core._task_queue.push(gather_task)

    # Prepare the sub-tasks for the gather.
    # The `state` variable counts the number of tasks to wait for, and can be negative
    # if the gather should not run at all (because a task already had an exception).
    ts = [core._promote_to_task(aw) for aw in aws]
    state = 0
    for i in range(len(ts)):
        if ts[i].state is True:
            # Task is running, register the callback to call when the task is done.
            ts[i].state = done
            state += 1
        elif not ts[i].state:
            # Task finished already.
            if not isinstance(ts[i].data, StopIteration):
                # Task finished by raising an exception.
                if not return_exceptions:
                    # Do not run this gather at all.
                    state = -len(ts)
        else:
            # Task being waited on, gather not currently supported for this case.
            raise RuntimeError("can't gather")

    # Set the state for execution of the gather.
    gather_task = core.cur_task
    cancel_all = False

    # Wait for a sub-task to need attention (if there are any to wait for).
    if state > 0:
        gather_task.data = _Remove
        try:
            yield
        except core.CancelledError as er:
            cancel_all = True
            state = er

    # Clean up tasks.
    for i in range(len(ts)):
        if ts[i].state is done:
            # Sub-task is still running, deregister the callback and cancel if needed.
            ts[i].state = True
            if cancel_all:
                ts[i].cancel()
        elif isinstance(ts[i].data, StopIteration):
            # Sub-task ran to completion, get its return value.
            ts[i] = ts[i].data.value
        else:
            # Sub-task had an exception.
            if return_exceptions:
                # Get the sub-task exception to return in the list of return values.
                ts[i] = ts[i].data
            elif isinstance(state, int):
                # Raise the sub-task exception, if there is not already an exception to raise.
                state = ts[i].data

    # Either this gather was cancelled, or one of the sub-tasks raised an exception with
    # return_exceptions==False, so reraise the exception here.
    if state:
        raise state

    # Return the list of return values of each sub-task.
    return ts


if getattr(__import__("sys"), "_vis_profile", False):
    gather = _vis_gather
