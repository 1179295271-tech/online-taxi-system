"""Bounded, process-local provider cache. Failures are never cached."""

from collections import OrderedDict
from threading import Lock
from time import monotonic

_lock = Lock()
_values = OrderedDict()
_bytes = 0
MAX_BYTES = 32 * 1024 * 1024


def remember(key, ttl, load):
    global _bytes
    now = monotonic()
    with _lock:
        cached = _values.get(key)
        if cached and cached[0] > now:
            _values.move_to_end(key)
            return cached[1]
        if cached:
            _bytes -= len(cached[1])
            del _values[key]
    value = load()
    with _lock:
        previous = _values.pop(key, None)
        if previous:
            _bytes -= len(previous[1])
        _values[key] = (monotonic() + ttl, value)
        _bytes += len(value)
        while len(_values) > 256 or _bytes > MAX_BYTES:
            _, (_, removed) = _values.popitem(last=False)
            _bytes -= len(removed)
    return value


def clear():
    global _bytes
    with _lock:
        _values.clear()
        _bytes = 0
