# requires: vis-profile
# Unix must wait for non-daemon workers before running exit callbacks.
import sys
import threading

if sys.platform not in ("linux", "darwin", "freebsd"):
    print("SKIP")
    raise SystemExit


def check_daemon(thread):
    try:
        thread.daemon = True
    except RuntimeError:
        print("locked")
    else:
        print("mutable")


worker = threading.Thread(target=lambda: None, daemon=True)
worker.daemon = False
worker.start()
worker.join()
check_daemon(worker)


def finish():
    threading.main_thread().join(2)
    print("finished", threading.main_thread().is_alive())


# A daemon must not hold up exit. Bound its wait even on a broken runtime.
def background():
    threading.main_thread().join(2)
    threading.Event().wait(2)
    print("unexpected daemon join")


threading.Thread(target=background, daemon=True).start()
worker = threading.Thread(target=finish)
worker.start()
check_daemon(worker)
