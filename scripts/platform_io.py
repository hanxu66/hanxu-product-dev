"""Local file operations for project review records."""
import os
from contextlib import contextmanager


@contextmanager
def exclusive_lock(path):
    # Lock one fixed byte on Windows, including when the file is empty.
    # The OS releases the lock when the handle closes, even on failure.
    with path.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def publish_once(source, target):
    # Both names are in one directory. Windows rename refuses replacement.
    # POSIX rename would replace an existing record, so use a hard link there.
    if os.name == "nt":
        os.rename(source, target)
    else:
        os.link(source, target)
