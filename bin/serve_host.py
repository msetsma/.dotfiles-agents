"""Keep one served MCP server running on Windows, hidden, until this process ends.

Task Scheduler runs ``pythonw serve_host.py <job.json>`` at logon. It cannot give a
program an environment, a log file or a prompt restart after a crash, so this does.
launchd does the same work on macOS. Standard library only: it runs outside any venv.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import IO, Any


ERROR_ALREADY_EXISTS = 183
JOB_EXTENDED_LIMITS = 9
KILL_ON_JOB_CLOSE = 0x2000
LOG_LIMIT = 5_000_000
LOG_CHECK_SECONDS = 15.0
FIRST_DELAY, LONGEST_DELAY, HEALTHY_AFTER = 1.0, 30.0, 60.0


class _BasicLimits(ctypes.Structure):
    _fields_ = (
        ('process_time', wintypes.LARGE_INTEGER),
        ('job_time', wintypes.LARGE_INTEGER),
        ('flags', wintypes.DWORD),
        ('min_working_set', ctypes.c_size_t),
        ('max_working_set', ctypes.c_size_t),
        ('active_processes', wintypes.DWORD),
        ('affinity', ctypes.c_size_t),
        ('priority', wintypes.DWORD),
        ('scheduling', wintypes.DWORD),
    )


class _ExtendedLimits(ctypes.Structure):
    _fields_ = (
        ('basic', _BasicLimits),
        ('io_counters', ctypes.c_ulonglong * 6),
        ('process_memory', ctypes.c_size_t),
        ('job_memory', ctypes.c_size_t),
        ('peak_process_memory', ctypes.c_size_t),
        ('peak_job_memory', ctypes.c_size_t),
    )


def _kernel32() -> Any:
    lib = ctypes.WinDLL('kernel32', use_last_error=True)
    lib.CreateMutexW.restype = lib.CreateJobObjectW.restype = lib.GetCurrentProcess.restype = wintypes.HANDLE
    lib.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    lib.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    return lib


def only_copy(name: str) -> bool:
    """Claim ``name`` for the life of this process; False when another host has it."""
    # The handle is never closed: Windows releases it when this process ends.
    claimed = _kernel32().CreateMutexW(None, False, f'Local\\agentkit.{name}')
    return bool(claimed) and ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def tie_children_to_this_process() -> None:
    """Make Windows end the server, and all it started, when this process ends for any reason."""
    lib = _kernel32()
    job = lib.CreateJobObjectW(None, None)
    limits = _ExtendedLimits()
    limits.basic.flags = KILL_ON_JOB_CLOSE
    ok = lib.SetInformationJobObject(job, JOB_EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
    if not ok or not lib.AssignProcessToJobObject(job, lib.GetCurrentProcess()):
        raise ctypes.WinError(ctypes.get_last_error())


def open_log(path: Path) -> IO[str]:
    """The log to append to, starting a new one when the last grew large."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size > LOG_LIMIT:
        path.replace(path.with_suffix('.old.log'))
    return open(path, 'a', encoding='utf-8', buffering=1)


def trim_log(out: IO[str]) -> None:
    """Move the log's newest part aside once it is large. The server runs for weeks, and Windows
    will not rename a file it has open, so the open file is copied and emptied instead."""
    size = os.fstat(out.fileno()).st_size
    if size <= LOG_LIMIT:
        return
    path = Path(out.name)
    with open(path, 'rb') as full, open(path.with_suffix('.old.log'), 'wb') as old:
        full.seek(size - LOG_LIMIT)
        shutil.copyfileobj(full, old)
    # The server writes through a copy of this handle, so it follows the position back to 0.
    out.seek(0)
    out.truncate(0)


def _wait(proc: subprocess.Popen[bytes], out: IO[str]) -> int:
    while True:
        try:
            return proc.wait(timeout=LOG_CHECK_SECONDS)
        except subprocess.TimeoutExpired:
            trim_log(out)


def _note(out: IO[str], text: str) -> None:
    out.write(f'{datetime.now().astimezone():%F %T} serve_host: {text}\n')


def next_delay(delay: float, lived: float) -> float:
    """Seconds to wait after the next crash: doubling, and back to the start after a healthy run."""
    return FIRST_DELAY if lived >= HEALTHY_AFTER else min(delay * 2, LONGEST_DELAY)


def keep_running(job: dict[str, Any], out: IO[str]) -> None:
    """Start the server, and start it again whenever it exits."""
    delay = FIRST_DELAY
    while True:
        started = time.monotonic()
        proc = subprocess.Popen(
            job['command'],
            cwd=job['cwd'],
            env={**os.environ, **job['env']},
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _note(out, f'started pid {proc.pid}')
        code = _wait(proc, out)
        lived = time.monotonic() - started
        if lived >= HEALTHY_AFTER:
            delay = FIRST_DELAY
        _note(out, f'exited with {code} after {lived:.0f}s; again in {delay:.0f}s')
        time.sleep(delay)
        delay = next_delay(delay, lived)


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    if not only_copy(job['name']):
        return 0
    with open_log(Path(job['log'])) as out:
        try:
            tie_children_to_this_process()
            keep_running(job, out)
        except OSError as exc:
            _note(out, f'stopping: {exc}')
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
