"""One sync at a time: two at once would stop, install and start the same servers over each other."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from .errors import SyncError


if sys.platform == 'win32':
    import msvcrt

    def _claim(held: IO[bytes]) -> None:
        msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl

    def _claim(held: IO[bytes]) -> None:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)


__all__ = ['one_run']

WAIT_SECONDS = 180.0
POLL_SECONDS = 0.25


@contextmanager
def one_run(state: Path) -> Iterator[None]:
    """Hold the sync lock, waiting for another run. The system frees it if this process dies."""
    state.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + WAIT_SECONDS
    with open(state / 'config-sync.lock', 'ab') as held:
        held.seek(0)
        while True:
            try:
                _claim(held)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise SyncError(f'another sync has been running for over {WAIT_SECONDS:.0f}s') from exc
                time.sleep(POLL_SECONDS)
        yield
