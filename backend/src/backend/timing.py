import logging
import time
from contextlib import contextmanager

log = logging.getLogger("timing")


@contextmanager
def timed(label: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        log.info("%s: %.0f ms", label, (time.perf_counter() - started) * 1000)
