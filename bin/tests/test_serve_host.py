"""The Windows host of a shared server: restart after a crash, and nothing left behind."""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest


if sys.platform != 'win32':
    pytest.skip('Windows only', allow_module_level=True)

import serve_host


HOST = Path(serve_host.__file__)


def _until(check: Callable[[], bool], seconds: float = 20.0) -> bool:
    deadline = time.monotonic() + seconds
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _alive(pid: int) -> bool:
    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x100000, False, pid)
    if not handle:
        return False
    waiting = kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102
    kernel32.CloseHandle(ctypes.c_void_p(handle))
    return waiting


def _job(tmp_path: Path, script: str) -> Path:
    job = {
        'name': f'test-{tmp_path.name}',
        'command': [sys.executable, '-c', script],
        'cwd': str(tmp_path),
        'env': {'GREETING': 'hi'},
        'log': str(tmp_path / 'log.txt'),
    }
    path = tmp_path / 'job.json'
    path.write_text(json.dumps(job), encoding='utf-8')
    return path


def test_crashed_server_is_started_again(tmp_path: Path) -> None:
    job = _job(tmp_path, "import os; open('runs', 'a').write(os.environ['GREETING'] + ' '); os._exit(3)")
    with subprocess.Popen([sys.executable, str(HOST), str(job)]) as host:
        runs = tmp_path / 'runs'
        assert _until(lambda: runs.exists() and runs.read_text().startswith('hi hi'))
        host.kill()
    assert 'exited with 3' in (tmp_path / 'log.txt').read_text(encoding='utf-8')


def test_second_host_leaves_and_the_server_dies_with_the_first(tmp_path: Path) -> None:
    job = _job(tmp_path, "import os, time; open('pid', 'w').write(str(os.getpid())); time.sleep(60)")
    with subprocess.Popen([sys.executable, str(HOST), str(job)]) as host:
        pid_file = tmp_path / 'pid'
        assert _until(lambda: pid_file.exists() and bool(pid_file.read_text()))
        assert subprocess.run([sys.executable, str(HOST), str(job)], timeout=20, check=False).returncode == 0
        server = int(pid_file.read_text())
        assert _alive(server)
        host.kill()
    assert _until(lambda: not _alive(server))


def test_delay_grows_then_resets_after_a_healthy_run() -> None:
    assert serve_host.next_delay(1.0, 0.1) == 2.0
    assert serve_host.next_delay(30.0, 0.1) == 30.0
    assert serve_host.next_delay(30.0, 61.0) == 1.0
