"""Served MCP servers on Windows: one per-user scheduled task per server.

Each task runs ``bin/serve_host.py``, which keeps the server running. The task
starts it at logon, and tries again every minute in case the host itself ended;
Task Scheduler drops a start while a copy is running. The job file next to the
task's XML holds ``MCP_BEARER_TOKEN``, so it lives in the user's own profile.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from .errors import SyncError
from .files import write_atomic
from .mcp import Server, load_servers
from .ownership import Record, save_record
from .report import Diff, log_diff
from .source import Source


__all__ = ['KIND', 'TASK_FOLDER', 'Job', 'job_path', 'render_job', 'sync_serve_windows']

KIND = 'serve'
TASK_FOLDER = '\\agentkit\\'
LOG_DIR = Path('~/.cache/mcp').expanduser()
SCHTASKS = Path(os.environ.get('SYSTEMROOT', 'C:/Windows')) / 'System32' / 'schtasks.exe'
STOP_SECONDS = 15.0
START_SECONDS = 60.0

log = logging.getLogger('agentkit')

TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{description}</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><UserId>{user}</UserId></LogonTrigger>
    <TimeTrigger>
      <Repetition><Interval>PT1M</Interval></Repetition>
      <StartBoundary>2026-01-01T00:00:00</StartBoundary>
    </TimeTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd></IdleSettings>
    <Hidden>true</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{python}</Command><Arguments>{arguments}</Arguments></Exec>
  </Actions>
</Task>
"""


@dataclass(frozen=True)
class Job:
    """What Windows needs to run one served server."""

    name: str
    port: int
    spec: str
    task: str
    setup: tuple[tuple[str, ...], ...]


def job_path(state: Path, name: str) -> Path:
    """The file ``serve_host.py`` and ``mcp_bridge.py`` read for server ``name``."""
    return state / 'serve' / f'{name}.json'


def _user() -> str:
    return f'{os.environ.get("USERDOMAIN", "")}\\{os.environ.get("USERNAME", "")}'.lstrip('\\')


def render_job(srv: Server, state: Path, log_dir: Path) -> Job:
    """The job file and task XML for a served server."""
    serve = srv.serve
    if serve is None or serve.windows is None:
        raise SyncError(f'{srv.name}: not served on Windows')
    spec = {
        'name': srv.name,
        'command': [*serve.windows.launch, *serve.args],
        'cwd': serve.windows.cwd,
        'env': dict(serve.env),
        'log': (log_dir / f'{srv.name}.log').as_posix(),
        'url': serve.url,
        'headers': dict(serve.headers),
    }
    task = TASK_XML.format(
        description=escape(f'Shared MCP server {srv.name} on 127.0.0.1:{serve.port} (.dotfiles-agents)'),
        user=escape(_user()),
        python=escape(serve.windows.python),
        arguments=escape(subprocess.list2cmdline([serve.windows.host, str(job_path(state, srv.name))])),
    )
    return Job(srv.name, serve.port, json.dumps(spec, indent=2) + '\n', task, serve.windows.setup)


def _schtasks(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(SCHTASKS), *args], capture_output=True, text=True, check=False)


def _registered(name: str) -> bool:
    return _schtasks('/Query', '/TN', TASK_FOLDER + name).returncode == 0


def _enabled(name: str) -> bool:
    """Whether the task exists and will start at the next logon."""
    found = _schtasks('/Query', '/TN', TASK_FOLDER + name, '/XML')
    return found.returncode == 0 and '<Enabled>false</Enabled>' not in found.stdout


def _listening(port: int) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=1):
            return True
    except OSError:
        return False


def _wait(port: int, *, up: bool, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while _listening(port) is not up:
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)
    return True


def _text(path: Path, encoding: str) -> str | None:
    return path.read_text(encoding=encoding) if path.exists() else None


def _current(job: Job, folder: Path) -> bool:
    """Whether ``job`` is installed exactly as wanted and answering."""
    return (
        _text(folder / f'{job.name}.json', 'utf-8') == job.spec
        and _text(folder / f'{job.name}.xml', 'utf-16') == job.task
        and _enabled(job.name)
        and _listening(job.port)
    )


def _run_setup(job: Job) -> None:
    for step in job.setup:
        try:
            done = subprocess.run(step, capture_output=True, text=True, check=False)
        except OSError as exc:
            raise SyncError(f'{job.name}: could not run {step[0]}: {exc}') from exc
        if done.returncode != 0:
            raise SyncError(f'{job.name}: {subprocess.list2cmdline(step)} failed: {done.stderr.strip()}')


def _install(job: Job, folder: Path, log_dir: Path) -> None:
    """Stop any running copy, bring the server's own install up to date, and start it."""
    task = TASK_FOLDER + job.name
    try:
        _stop(job.name)
        _replace(job, folder)
    finally:
        # Whatever went wrong, Ctrl+C included: a disabled task would stay down after a restart too.
        _schtasks('/Change', '/TN', task, '/ENABLE')
    _schtasks('/Run', '/TN', task)
    if not _wait(job.port, up=True, seconds=START_SECONDS):
        raise SyncError(f'{job.name}: not answering on port {job.port}; see {log_dir / f"{job.name}.log"}')


def _stop(name: str) -> None:
    # Disabled first, or the every-minute trigger could start the old copy again meanwhile.
    _schtasks('/Change', '/TN', TASK_FOLDER + name, '/DISABLE')
    _schtasks('/End', '/TN', TASK_FOLDER + name)


def _replace(job: Job, folder: Path) -> None:
    if not _wait(job.port, up=False, seconds=STOP_SECONDS):
        raise SyncError(f'{job.name}: port {job.port} is still in use by another process')
    _run_setup(job)
    write_atomic(folder / f'{job.name}.json', job.spec)
    xml = folder / f'{job.name}.xml'
    xml.write_text(job.task, encoding='utf-16', newline='\n')
    created = _schtasks('/Create', '/F', '/TN', TASK_FOLDER + job.name, '/XML', str(xml))
    if created.returncode != 0:
        xml.unlink()
        raise SyncError(f'{job.name}: could not register its scheduled task: {created.stderr.strip()}')


def _uninstall(name: str, folder: Path) -> None:
    _stop(name)
    if _registered(name):
        deleted = _schtasks('/Delete', '/F', '/TN', TASK_FOLDER + name)
        if deleted.returncode != 0:
            raise SyncError(f'{name}: could not delete its scheduled task: {deleted.stderr.strip()}')
    for suffix in ('.json', '.xml'):
        (folder / f'{name}{suffix}').unlink(missing_ok=True)


def _diff(jobs: Mapping[str, Job], installed: Iterable[str], folder: Path, *, restart: bool) -> Diff:
    here = set(installed)
    return Diff(
        added=tuple(sorted(set(jobs) - here)),
        changed=tuple(sorted(n for n in set(jobs) & here if restart or not _current(jobs[n], folder))),
        removed=tuple(sorted(here - set(jobs))),
    )


def sync_serve_windows(
    source: Source, record: Record, record_path: Path, *, dry_run: bool, restart: bool = False, log_dir: Path = LOG_DIR
) -> tuple[bool, Record]:
    """Reconcile the scheduled tasks of served servers. An unchanged one is left running."""
    state = record_path.parent
    folder = job_path(state, '').parent
    jobs = {s.name: render_job(s, state, log_dir) for s in load_servers(source) if s.serve is not None}
    diff = _diff(jobs, (p.stem for p in folder.glob('*.json')), folder, restart=restart)
    log_diff(log, 'task-scheduler', KIND, folder, diff, dry_run=dry_run)
    if dry_run:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(folder, KIND, sorted(set(jobs) | set(diff.removed))))
        for name in diff.removed:
            _uninstall(name, folder)
        for name in diff.added + diff.changed:
            _install(jobs[name], folder, log_dir)
    if diff.dirty or not record.has_seen(folder, KIND):
        record = record.finished(folder, KIND, sorted(jobs))
        save_record(record_path, record)
    return diff.dirty, record
