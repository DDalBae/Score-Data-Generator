"""Process-lifetime advisory locks for explicit maintenance and resumed export.

The one-byte lock file is deliberately retained: unlinking it on unlock would
allow different processes to lock different inodes at the same pathname. This
coordinates cooperating current-version commands, not older unpatched writers.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import stat
import threading

from .safety import PathSafetyError, check_chain

_HELD = threading.local()


def held_operation_lock(output, kind):
    """Current thread's acquired OS lock, checked against its live pathname."""
    key = (str(Path(output)), kind)
    held = getattr(_HELD, 'locks', {}).get(key)
    if held is None:
        raise OperationBusyError('Required writer lock is not held: ' + str(output))
    fd, path, identity = held
    actual, current = os.fstat(fd), checked_regular(path)
    if (actual.st_dev, actual.st_ino) != identity or (current.st_dev, current.st_ino) != identity:
        raise PathSafetyError('Held operation lock identity changed')
    return {'path': str(path), 'inode': list(identity), 'worker_pid': os.getpid(), 'kind': kind}


class OperationBusyError(RuntimeError):
    """Another cooperating operation owns this exact output."""


def checked_regular(path, *, allow_missing=False):
    path = Path(path)
    check_chain(path.parent, "operation file parent")
    try:
        value = path.lstat()
    except FileNotFoundError:
        if allow_missing:
            return None
        raise
    if (not stat.S_ISREG(value.st_mode) or value.st_nlink != 1
            or getattr(value, "st_file_attributes", 0) & 0x400):
        raise PathSafetyError(f"Expected a singly linked regular file: {path}")
    return value


def file_identity(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns,
            value.st_ctime_ns, value.st_nlink)


def sync_directory(path):
    """Flush rename metadata where directory fsync is supported."""
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


@contextmanager
def operation_lock(output, kind, *, protected=()):
    if kind not in {"capture", "export", "run"}:
        raise ValueError("Unsupported operation lock kind")
    output = Path(output)
    if not output.is_absolute():
        raise PathSafetyError("Operation output must be absolute")
    check_chain(output.parent, "operation output parent")
    if output.exists() or output.is_symlink():
        check_chain(output, "operation output")
    parent = output.parent
    if not parent.is_dir():
        raise PathSafetyError("Operation parent must already exist")
    lock = output.with_name(output.name + f".{kind}.lock")
    # A source may itself be a sibling file. Do not create/open that path as a lock.
    for value in protected:
        root = Path(value).resolve()
        if lock == root or lock.is_relative_to(root) or root.is_relative_to(lock):
            raise PathSafetyError("Operation lock overlaps a protected root")
    checked_regular(lock, allow_missing=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0), 0o600)
    acquired = False
    try:
        before = os.fstat(fd)
        current = checked_regular(lock)
        if (before.st_nlink != 1 or not stat.S_ISREG(before.st_mode)
                or (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino)):
            raise PathSafetyError("Operation lock identity changed")
        if os.name == "nt":
            import msvcrt
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise OperationBusyError(f"Output is busy: {output}") from exc
        else:
            import fcntl
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise OperationBusyError(f"Output is busy: {output}") from exc
        acquired = True
        before = os.fstat(fd)
        os.lseek(fd, 0, os.SEEK_SET)
        if before.st_size == 0:
            if os.write(fd, b"\0") != 1:
                raise PathSafetyError("Could not initialize operation lock")
            os.fsync(fd)
        elif before.st_size != 1 or os.read(fd, 2) != b"\0":
            raise PathSafetyError("Unknown operation lock content")
        # A path swap during acquisition must not turn this into a false lock.
        current = checked_regular(lock)
        if (current.st_dev, current.st_ino) != (before.st_dev, before.st_ino):
            raise PathSafetyError("Operation lock replaced during acquisition")
        key = (str(output), kind)
        if not hasattr(_HELD, 'locks'):
            _HELD.locks = {}
        if key in _HELD.locks:
            raise OperationBusyError('Nested operation lock: ' + str(output))
        _HELD.locks[key] = (fd, lock, (before.st_dev, before.st_ino))
        try:
            yield
        finally:
            del _HELD.locks[key]
    finally:
        try:
            if acquired:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
