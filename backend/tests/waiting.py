"""For work that the app does in the background."""

import time
from collections.abc import Callable


def wait_for[T](read: Callable[[], T], done: Callable[[T], bool]) -> T:
    """Read something again and again until it's done, and return it."""
    for _ in range(200):
        value = read()
        if done(value):
            return value
        time.sleep(0.05)
    raise AssertionError("It never finished.")
