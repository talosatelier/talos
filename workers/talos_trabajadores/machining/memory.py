"""How much memory a plan may take. A part can ask for more than there is (a very fine mesh, thousands of passes), and then it is not only
TALOS that falls: the computer is left without memory, and the programs of the person close.

It is what is really in memory that counts, looked at from a thread: a limit of the system (`RLIMIT_AS`) counts what is only set aside too,
and what fails when it gets there is a library in the middle of its work, each in its own way."""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

SHARE, MOST = 0.5, 4 << 30          # of the memory of the computer, and never more. The parts we have measured stay under 2 GB
EVERY = 0.1                         # s between two looks


def limit() -> int:
    """In bytes. Where the system does not say what it has (Windows has no `sysconf`), MOST."""
    try:
        return min(MOST, int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") * SHARE))
    except (AttributeError, OSError, ValueError):
        return MOST


def used() -> int | None:
    """Bytes in memory now, with those of the processes this one has started; on macOS, the most this one has had. None if there is no way
    to know: then there is no limit."""
    own = _in_memory("self")
    if own is not None:
        return own + sum(_in_memory(pid) or 0 for pid in children())
    try:
        import resource
    except ImportError:                                             # Windows
        return None
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def _in_memory(pid: str) -> int | None:
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):                       # not Linux, or a child that has just ended
        return None


def children() -> list:
    """The ids of the processes this one has started that are still there. Only Linux says it."""
    try:
        return [pid for t in Path("/proc/self/task").iterdir() for pid in (t / "children").read_text().split()]
    except OSError:
        return []


@contextmanager
def watched(stop, most: int | None = None):
    """While what is inside runs, `stop(used, most)` is called once if there is more than `most` bytes in memory. From another thread: the
    main one may be minutes inside a library that does not listen."""
    most, over = limit() if most is None else most, threading.Event()

    def look():
        while not over.wait(EVERY):
            now = used()
            if now is not None and now > most:
                stop(now, most)
                return
    thread = threading.Thread(target=look, name="memory", daemon=True)
    thread.start()
    try:
        yield
    finally:
        over.set()
        thread.join()
