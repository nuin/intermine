import fcntl
import os
from contextlib import contextmanager


@contextmanager
def locked(paths):
    descriptors = []
    try:
        for path in sorted(paths):
            descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
            descriptors.append(descriptor)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError("Build target is locked: " + str(path)) from error
        yield tuple(descriptors)
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)
