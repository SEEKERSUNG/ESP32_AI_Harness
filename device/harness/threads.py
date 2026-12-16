"""Shared thread creation with bounded stack retries.

MicroPython's ``_thread.stack_size`` is process-wide. Two callers that set it
and then start a thread can otherwise interleave, so the size change and the
start happen under one module lock.
"""

import time

try:
    import _thread
except ImportError:
    _thread = None


THREAD_LOCK = _thread.allocate_lock() if _thread is not None else None


def start_thread(func, stacks):
    """Start ``func`` with the first stack size (KB) that succeeds.

    Returns the stack size in KB that was actually used.
    """
    if _thread is None:
        raise RuntimeError("_thread is unavailable")
    last_error = None
    for stack_kb in stacks:
        try:
            stack_kb = int(stack_kb)
        except (TypeError, ValueError):
            continue
        if stack_kb < 4:
            continue
        if THREAD_LOCK is not None:
            THREAD_LOCK.acquire()
        try:
            try:
                if hasattr(_thread, "stack_size"):
                    _thread.stack_size(stack_kb * 1024)
            except Exception:
                pass
            _thread.start_new_thread(func, ())
            return stack_kb
        except Exception as exc:
            last_error = exc
        finally:
            if THREAD_LOCK is not None:
                THREAD_LOCK.release()
        try:
            if hasattr(time, "sleep_ms"):
                time.sleep_ms(50)
            else:
                time.sleep(0.05)
        except Exception:
            pass
    raise RuntimeError("can't create thread after retries (%s)" % last_error)
